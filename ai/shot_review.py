# -*- coding: utf-8 -*-
"""分镜级评审-修复循环（段级质量闭环）。

用户工作流定调（2026-11-26 口述）：成片不是一下出来的，是"每个分镜头
单独执行、逐个评审调整"。本模块补两个既有闭环之间的空档：
  check_cut      —— 规则自检（整片，无视觉判断）
  spec_refine_loop —— 组件级 spec 补参（库里共享 spec）
这里是段级：逐段独立渲染 → VLM 评审 → 自动修复 → 复渲，直到达标。

自动修复只做保守两类（"AI 不动时间轴"红线不碰）：
1. 文字类（截断/溢出/过长）→ 按首句拆重排 headline/sub
2. 白屏/黑屏兜底 → 非中性形态回落 neutral
其余问题（构图/风格/组件缺陷）只产出"建议"——组件缺陷交给
spec_refine_loop，改共享 spec 必须走它的落库门槛。
"""
import base64
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PASS_SCORE = 8          # 单段达标线（0-10）
SCORE_ROUNDS = 2        # VLM 打分轮数（压单轮噪声，取中位）
FRAME_AT = (0.25, 0.5, 0.75)   # 段内抽帧位置


def _b64(p):
    return base64.b64encode(open(p, "rb").read()).decode()


def _parse_json(txt):
    m = re.search(r"\{.*\}", txt or "", re.S)
    return json.loads(m.group(0)) if m else {}


def render_seg(proj, s, out_mp4, voice=None):
    """渲染单段（复用增量渲染链路，独立输出不碰主成片）。"""
    cmd = [sys.executable, "-m", "design.render", "--project", proj,
           "--t0", str(s["cut_in"]), "--t1", str(s["cut_out"]),
           "--out", out_mp4, "--style", "auto"]
    if voice and os.path.isfile(voice):
        cmd += ["--voice", voice]
    r = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True,
                       timeout=600)
    if not os.path.isfile(out_mp4):
        raise RuntimeError("段渲染失败: %s" % (r.stderr or r.stdout)[-400:])


def extract_frames(mp4, out_dir, n=3):
    """段内均匀抽 n 帧（25%/50%/75%），返回帧路径列表。"""
    dur = float(subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "csv=p=0", mp4], capture_output=True, text=True).stdout.strip() or 0)
    paths = []
    for k, at in enumerate(FRAME_AT[:n]):
        fp = os.path.join(out_dir, "f%d.jpg" % k)
        subprocess.run(["ffmpeg", "-y", "-v", "error",
                        "-ss", str(max(0.0, dur * at - 0.05)), "-i", mp4,
                        "-frames:v", "1", "-q:v", "3", fp],
                       capture_output=True, timeout=60)
        if os.path.isfile(fp):
            paths.append(fp)
    return paths


JUDGE_PROMPT = """这是 %s口播视频里**一个分镜段**的 %d 张帧（按时间顺序）。画幅本身由用户拍板，不要扣分。
该段信息：角色=%s（hook开场/twist反转/context背景/feature卖点/proof实证/cta收尾），
大字标题="%s"，副题="%s"，强调="%s"，口播文本="%s"。
评审标准（对标视频同级质量）：
1. 文字：大字/副题/字幕完整可读，不截断、不溢出、不与其他元素重叠
2. 画面：无白屏/黑屏/花屏/半渲染色块；有内容且与该段角色匹配
3. 构图：元素不贴边、不拥挤，画面安全区内视觉重心稳
4. 观感：整体像一条精心制作的短视频，不是草稿
只输出 JSON：{"score":0-10总分,"issues":["具体问题1","问题2"],"gap":"一句话修改意见"}"""



def _choreo_context(seg):
    """S9：编排模式时把承诺动效+配方卡「已知坑」喂进评审——
    VLM 评审的依据从"通用质量分"升级为"承诺对版+踩坑检查"。"""
    ch = seg.get("_choreo")
    if not ch:
        return ""
    acts = "；".join((a.get("动效") or a.get("motion") or "")[:50]
                     for a in (ch.get("actions") or [])[:3])
    rec = ch.get("recipe") or {}
    pits = rec.get("_pits") or rec.get("已知坑") or ""
    out = "\n【编排承诺（评审要对版）】动效：%s" % acts
    if pits:
        out += "\n【配方已知坑（踩了=扣分）】%s" % str(pits)[:200]
    return out

def judge(frames, seg, lm, ori="landscape"):
    """VLM 评审单段（SCORE_ROUNDS 轮取中位分，gap 取最苛刻轮）。

    画幅随用户（2026-11-26 拍板）：ori 取 cut.json 的 orientation，
    横版"1920×1080 横屏"、竖版"1080×1920 竖屏"，评审按用户口径不扣画幅分。
    """
    aspect = ("1080×1920 竖屏" if str(ori).startswith("portrait")
              else "1920×1080 横屏")
    content = [{"type": "text", "text": JUDGE_PROMPT % (
        aspect, len(frames), seg.get("role", ""), seg.get("headline", ""),
        seg.get("accent", ""), seg.get("kicker", ""),
        (seg.get("text") or "")[:80])
        + _choreo_context(seg)}]
    for fp in frames:
        content.append({"type": "image_url",
                        "image_url": {"url": "data:image/jpeg;base64," + _b64(fp)}})
    rounds = []
    for _ in range(SCORE_ROUNDS):
        out = lm.chat([{"role": "user", "content": content}],
                      json_mode=True, temperature=0.2)
        d = _parse_json(out.get("text") if isinstance(out, dict) else out)
        if d.get("score") is not None:
            rounds.append(d)
    if not rounds:
        return {"score": -1, "issues": ["VLM 评审无返回"], "gap": ""}
    rounds.sort(key=lambda x: x.get("score", 0))
    mid = rounds[len(rounds) // 2]
    return {"score": mid.get("score", -1),
            "issues": mid.get("issues") or [],
            "gap": (rounds[0].get("gap") or "") or (mid.get("gap") or "")}


def _sents(t):
    """按句切分（保留标点）。"""
    return [x.strip() for x in re.split(r"(?<=[。！？!?；;])", t or "")
            if x.strip()]


def _pack(sents, limit):
    """整句贪心装进 limit 字，绝不切半句。"""
    buf = ""
    for x in sents:
        cand = buf + x
        if len(cand) > limit and buf:
            break
        buf = cand
    return buf.strip("。，,；;、 ")


def fix_segment(seg, jd):
    """按评审结果做保守自动修复。返回 (修复动作列表, 建议列表)。"""
    fixed, advise = [], []
    txt = " ".join(jd.get("issues") or []) + " " + (jd.get("gap") or "")

    # 1 文字类：截断/溢出/重叠/过长 → 整句重排（原有短标题保留）
    if any(k in txt for k in ("截断", "溢出", "重叠", "过长", "太长", "挤", "看不清", "残缺")):
        sents = _sents(seg.get("text"))
        hl = (seg.get("headline") or "").strip()
        if hl and len(hl) <= 14:
            head = hl                      # 短标题是写稿岗的心血，不动
            rest = _pack(sents[1:], 40)    # 副行吃后面的整句
        else:
            first = sents[0] if sents else ""
            # 首句超长 → 取首个逗号小句（"打开九宫格，把主体放交叉点"→"打开九宫格"）
            clause = re.split(r"[，,]", first)[0].strip("。，,；; ")
            head = clause if 0 < len(clause) <= 14 else clause[:12]
            rest = _pack(sents[1:], 40)
        if head and seg.get("headline") != head:
            seg["headline"] = head
            fixed.append("标题=%s" % head)
        if rest and seg.get("sub") != rest:
            seg["sub"] = rest
            fixed.append("副行=%s" % rest[:20] + ("…" if len(rest) > 20 else ""))

    # 2 白屏/黑屏兜底：非中性形态回落 neutral（cover 满幅必有画面）
    if any(k in txt for k in ("白屏", "黑屏", "空白", "无内容", "花屏", "色块")):
        if seg.get("form") not in ("full", "neutral", None, ""):
            old = seg.get("form")
            seg["form"] = "neutral"
            fixed.append("形态兜底：%s → neutral" % old)
        else:
            advise.append("中性形态仍空白，多半是设计层/组件缺陷，"
                          "建议跑 spec_refine_loop 或检查素材")

    # 其余问题 → 建议
    for it in jd.get("issues") or []:
        if not any(k in it for k in ("截断", "溢出", "重叠", "过长", "太长",
                                     "白屏", "黑屏", "空白", "花屏", "色块")):
            advise.append(it)
    return fixed, advise


def run(proj, max_rounds=2, lm=None):
    """全片分镜评审-修复循环。返回报告 dict（也落 proj/_review/report.json）。"""
    from ai import llm as L  # noqa: E402
    lm = lm or L.get("reverse")          # vision 岗
    cut_path = os.path.join(proj, "cut.json")
    cut = json.load(open(cut_path, encoding="utf-8"))
    segs = cut["segments"]
    # 过程文件根随用户（2026-11-26 拍板）：work_dir 设了，评审产物
    # （分段渲染 mp4/帧/报告）落 <work_dir>/<任务名>/_review；没设在任务目录内。
    rev_dir = None
    try:
        from workbench import store as _S
        _w = _S.dir_setting("work_dir", os.path.basename(proj), "_review")
        if _w:
            os.makedirs(_w, exist_ok=True)
            rev_dir = _w
    except Exception:
        rev_dir = None
    if not rev_dir:
        rev_dir = os.path.join(proj, "_review")
    os.makedirs(rev_dir, exist_ok=True)
    voice = os.path.join(proj, "voice", "voiceover.mp3")

    # S9：编排模式 → resolved 镜信息喂进评审（动效承诺+配方卡已知坑）
    try:
        from ai import pagegen as _PG
        _res = _PG.load_resolved(proj)
        if _res:
            for s2 in segs:
                ci = s2.get("cut_in")
                for sh in _res.get("shots") or []:
                    ti, to = sh.get("t_in"), sh.get("t_out")
                    if ti is not None and to is not None and ti <= (ci or 0) < to:
                        _sh = dict(sh)
                        _rec = dict(_sh.get("recipe") or {})
                        try:    # 配方卡「已知坑」段（read_full 返回全文，正则抽段）
                            import re as _re
                            from ai import recipes as _R
                            _card = _R.read_full(_rec.get("卡名") or "")
                            if _card and _card.get("text"):
                                _m = _re.search(r"##\s*已知坑(.*?)(?=\n## |\Z)",
                                                _card["text"], _re.S)
                                if _m:
                                    _rec["_pits"] = _m.group(1).strip()[:300]
                        except Exception:
                            pass
                        _sh["recipe"] = _rec
                        s2["_choreo"] = _sh
                        break
    except Exception:
        pass

    report = {"project": proj, "pass_score": PASS_SCORE,
              "orientation": cut.get("orientation") or "landscape",
              "segments": [], "changed": False}
    for s in segs:
        entry = {"i": s.get("i"), "role": s.get("role"),
                 "dur": round(s["cut_out"] - s["cut_in"], 1),
                 "rounds": [], "fixed": [], "advise": [], "score": None}
        for r in range(1, max_rounds + 1):
            mp4 = os.path.join(rev_dir, "seg_%02d_r%d.mp4" % (s.get("i", 0), r))
            render_seg(proj, s, mp4, voice)
            frames = extract_frames(mp4, rev_dir)
            if not frames:
                entry["rounds"].append({"r": r, "error": "抽帧失败"})
                break
            jd = judge(frames, s, lm, cut.get("orientation") or "landscape")
            entry["rounds"].append({"r": r, "score": jd["score"],
                                    "issues": jd["issues"][:4],
                                    "gap": jd["gap"][:120]})
            entry["score"] = jd["score"]
            if jd["score"] >= PASS_SCORE:
                entry["rounds"][-1]["verdict"] = "达标"
                break
            fixed, advise = fix_segment(s, jd)
            entry["fixed"] += fixed
            entry["advise"] += advise
            if not fixed:               # 没有可自动修复的点，别浪费轮次
                entry["rounds"][-1]["verdict"] = "无自动修复点，转建议"
                break
        else:
            entry["rounds"][-1]["verdict"] = "轮次用尽，转建议"
        report["segments"].append(entry)
        if entry["fixed"]:
            report["changed"] = True

    # 有修复 → 备份并回写 cut.json，重渲整片
    if report["changed"]:
        bak = os.path.join(rev_dir, "_backup_cut.json")
        if not os.path.exists(bak):
            import shutil
            shutil.copy2(cut_path, bak)
            report["backup"] = bak
        json.dump(cut, open(cut_path, "w", encoding="utf-8"),
                  ensure_ascii=False, indent=1)
        total = max(s["cut_out"] for s in segs)
        main_mp4 = os.path.join(proj, "film_0_%d.mp4" % int(round(total)))
        render_seg(proj, {"cut_in": 0.0, "cut_out": total}, main_mp4, voice)
        report["film"] = main_mp4

    ok_n = sum(1 for e in report["segments"]
               if (e["score"] or 0) >= PASS_SCORE)
    report["pass_n"] = ok_n
    report["seg_n"] = len(report["segments"])
    json.dump(report, open(os.path.join(rev_dir, "report.json"), "w",
                           encoding="utf-8"), ensure_ascii=False, indent=1)
    return report


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description="分镜级评审-修复循环")
    ap.add_argument("--project", required=True)
    ap.add_argument("--max-rounds", type=int, default=2)
    a = ap.parse_args()
    rep = run(a.project, a.max_rounds)
    for e in rep["segments"]:
        print("段%s(%s %.0fs) 终分=%s 修复=%s 建议=%s" % (
            e["i"], e["role"], e["dur"], e["score"],
            e["fixed"] or "-", e["advise"][:2] or "-"))
    print("达标 %d/%d" % (rep["pass_n"], rep["seg_n"]),
          "| 有修复重渲整片" if rep["changed"] else "| 无修复")
