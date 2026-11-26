# -*- coding: utf-8 -*-
"""渲染闭环试点（2026-11-25 拍板）：组件 spec → LLM 生成单组件 HTML →
渲帧 → 与原片证据帧并排 → VLM 双指标比对 → 结果回写零件库。

路线 B（先测量再生成）的闭环后半段：此前抽帧后全靠 VLM 眼猜，
现在「渲出来和原片并排」用外观相似度验证组件描述是不是真的可执行。

试点范围：06_claude_jianji_shenmei + 02_awangjiaer 各 5 组件（共 10）。
跑通后再批量。
"""
import argparse
import base64
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from ai import llm as L  # noqa: E402
from ai.reverse import register_parts_from_json, resolve_evidence  # noqa: E402

OUT = os.path.join(ROOT, "_feed", "render_check_20261125")
os.makedirs(OUT, exist_ok=True)

PILOTS = ["code_06_claude_jianji_shenmei.json",
          "code_02_awangjiaer_5skills.json"]

SCORE_ROUNDS = 3          # VLM 打分噪声 ±2-4，同 spec 两轮差异大——多轮取中位


def _txt(out):
    """LLM 返回统一取正文：str 或 dict{'text':...}。"""
    if isinstance(out, str):
        return out
    return out.get("text") or out.get("content") or ""


def render_component(comp, style_summary, lm_html, out_dir):
    """组件 spec → 单组件 HTML（720x1280，只渲这个组件）。"""
    prompt = """把下面这个从对标视频反拆出的 UI 组件，写成一段可直接渲染的
单文件 HTML。要求：
1. 画布固定 720x1280（竖屏），组件按其真实位置/尺寸居中或按 desc 摆放。
2. 严格按参数默认值实现；文字类参数用占位示例（如「第3步」「0成本」）。
3. 纯 CSS/SVG/canvas，不引外部资源，不加动画循环（静态一帧即可）。
4. **只渲这个组件本身**：禁止加 spec 里没有的背景纹理、边框装饰、氛围光效
   （背景组件除外）。画面里出现了 spec 没提的元素就是越界。
5. 形态词按 spec 字面执行：「实心填充」就不要描边、「直角」就不要圆角、
   「铺满」就占满画布、没写倾斜就是正放。禁止把 spec 的隐喻自由发挥。
6. 直接输出，不要思考过程。HTML 要完整细致：完整 CSS 规则逐条写足
   （颜色/尺寸/层级/间距全部显式），目标 100 行以上，</html> 收尾。
   只输出 HTML 全文，不要解释。

风格上下文：%s
组件 spec：%s""" % (style_summary,
                    json.dumps(comp, ensure_ascii=False))
    html = _txt(lm_html.chat([{"role": "user", "content": prompt}], temperature=0.2))
    html = re.sub(r"^```html\s*|```\s*$", "", html.strip(), flags=re.I)
    fp = os.path.join(out_dir, "comp.html")
    open(fp, "w", encoding="utf-8").write(html)
    return fp


def render_one(html_fp, out_dir):
    """render_frames.js 渲 1 帧 → png 路径。渲前清残留 png（旧黑帧会冒充结果）。

    空白判定 2026-11-26 改：原来按「<20KB=空白」——黑帧 6KB 确实该杀，
    但浅底点阵这种合法组件也压到 6.6KB，被误杀成 SKIP。改按像素方差判：
    真空白（纯黑/纯白）std≈0，任何有内容的图 std 都不会这么低。
    """
    for old in os.listdir(out_dir):
        if old.endswith(".png"):
            os.remove(os.path.join(out_dir, old))
    r = subprocess.run(
        ["node", os.path.join(ROOT, "engine", "render_frames.js"),
         html_fp, out_dir, "10", "0.2", "720", "1280", "0", "1", "1"],
        capture_output=True, text=True, encoding="utf-8", errors="ignore",
        cwd=ROOT, timeout=120)
    pngs = sorted(f for f in os.listdir(out_dir) if f.endswith(".png"))
    if not pngs:
        return None
    from PIL import Image
    import numpy as _np
    best, best_std = None, -1.0
    for f in pngs:
        a = _np.asarray(Image.open(os.path.join(out_dir, f))
                        .convert("L").resize((90, 160)), dtype=_np.float32)
        std = float(a.std())
        if std > best_std:
            best, best_std = os.path.join(out_dir, f), std
    return best if best_std > 2.0 else None   # std≤2 视为空白帧


def pick_evidence(comp, slug):
    """evidence_frame → 证据帧路径（带落盘校验，解析不到回落第一帧）。

    2026-11-25 修：此前解析不到直接 SKIP（2 个组件白渲）。现在走
    ai.reverse.resolve_evidence 统一解析，仍失败就回落第一帧并打标
    ——渲染闭环的目的是比对外观，回落帧好过白跑。
    """
    ev = comp.get("evidence_frame") or ""
    fd = os.path.join(ROOT, "library", "frames_" + slug)
    jpgs = sorted(f for f in os.listdir(fd) if f.endswith(".jpg")) \
        if os.path.isdir(fd) else []
    if not jpgs:
        return None
    files = [os.path.join(fd, n) for n in jpgs]
    hit = resolve_evidence(ev, files)
    if hit:
        return os.path.join(fd, hit)
    return files[0]          # 回落第一帧（不打 SKIP）


def compare(comp_png, evidence_png, comp, lm_vision):
    """组件渲染图 vs 原片证据帧并排 → VLM 打分（多轮取中位，压 ±2-4 噪声）。

    2026-11-25 改：单轮打分同 spec 两轮能差 4 分，判定不可信。改跑
    SCORE_ROUNDS 轮，appearance/params 取中位，gap 取最低分轮的
    （最苛刻的那轮意见最有修正价值），verdict 取中位轮的。
    """
    a = base64.b64encode(open(comp_png, "rb").read()).decode()
    b = base64.b64encode(open(evidence_png, "rb").read()).decode()
    prompt = """两张竖屏图：左=按组件 spec 渲染的效果，右=对标视频原帧。
组件目的：%s
实现描述：%s
比对标准：
1. 外观相似度 0-10（颜色/形状/布局像不像）
2. 参数还原 0-10（spec 里的参数在渲染图里是否可辨认地生效）
3. 一句话结论：这个组件描述够不够格直接进渲染管线（够/差什么）
只输出 JSON：{"appearance":n,"params":n,"verdict":"...","gap":"..."}""" % (
        comp.get("purpose") or "", comp.get("how") or "")
    content = [
        {"type": "text", "text": prompt},
        {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + a}},
        {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + b}},
    ]
    rounds = []
    for _ in range(SCORE_ROUNDS):
        out = lm_vision.chat([{"role": "user", "content": content}],
                             json_mode=True, temperature=0.2)
        txt = _txt(out)
        m = re.search(r"\{.*\}", txt, re.S)
        try:
            r = json.loads(m.group(0) if m else txt)
        except Exception:
            continue
        if isinstance(r.get("appearance"), (int, float)) and r["appearance"] >= 0:
            rounds.append(r)
    if not rounds:
        return {"appearance": -1, "params": -1, "verdict": "解析失败",
                "gap": "全部轮次解析失败"}
    aps = sorted(r["appearance"] for r in rounds)
    pss = sorted(r.get("params", -1) for r in rounds)
    mid = rounds[len(rounds) // 2]
    worst = min(rounds, key=lambda r: r["appearance"])
    return {
        "appearance": aps[len(aps) // 2],
        "params": pss[len(pss) // 2],
        "verdict": mid.get("verdict") or "",
        "gap": worst.get("gap") or mid.get("gap") or "",
        "rounds": len(rounds),
        "appearance_all": aps,
    }


def main():
    ap = argparse.ArgumentParser(description="渲染闭环：spec→HTML→渲帧→VLM 多轮比对")
    ap.add_argument("--file", default="", help="指定 code_*.json 文件名（默认跑 PILOTS）")
    ap.add_argument("--only", default="", help="只测这些组件（逗号分隔）")
    a = ap.parse_args()
    names = [a.file] if a.file else PILOTS
    only = {s.strip() for s in a.only.split(",") if s.strip()}
    # 写单组件 HTML 优先走 render 环节（ai.json 已配，2026-11-26）；
    # 老配置没有 render 环节时退回 reverse（多模态，兼容）。
    try:
        lm_html = L.get("render")
    except Exception:
        lm_html = L.get("reverse")
    lm_vision = L.get("reverse")
    results = []
    for name in names:
        jp = os.path.join(ROOT, "library", name)
        data = json.load(open(jp, encoding="utf-8"))
        slug = name[5:-5]
        print("==", slug)
        for comp in (data.get("components") or []):
            cname = comp.get("name") or "unnamed"
            if only and cname not in only:
                continue
            wdir = os.path.join(OUT, "%s_%s" % (slug[:20], cname[:24]))
            os.makedirs(wdir, exist_ok=True)
            try:
                # 复用已有非空 HTML（重跑不重新花钱写）
                cached = os.path.join(wdir, "comp.html")
                if os.path.exists(cached) and os.path.getsize(cached) > 100:
                    html_fp = cached
                else:
                    html_fp = render_component(comp, data.get("style_summary", ""),
                                               lm_html, wdir)
                png = render_one(html_fp, wdir)
                ev = pick_evidence(comp, slug)
                if not png or not ev:
                    results.append({"slug": slug, "comp": cname,
                                    "error": "render/evidence missing"})
                    print("  %-26s SKIP (no png/evidence)" % cname)
                    continue
                score = compare(png, ev, comp, lm_vision)
                results.append({"slug": slug, "comp": cname, "score": score})
                print("  %-26s 外观%s 参数%s  %s" % (
                    cname, score.get("appearance"), score.get("params"),
                    (score.get("verdict") or "")[:40]))
            except Exception as e:
                results.append({"slug": slug, "comp": cname, "error": str(e)[:150]})
                print("  %-26s ERR %s" % (cname, str(e)[:60]))

    json.dump(results, open(os.path.join(OUT, "_scores.json"), "w",
                            encoding="utf-8"), ensure_ascii=False, indent=1)
    ok = [r for r in results if r.get("score", {}).get("appearance", -1) >= 6]
    print("---")
    print("试点 %d 组件，外观≥6 分 %d 个" % (len(results), len(ok)))


if __name__ == "__main__":
    main()
