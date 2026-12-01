# -*- coding: utf-8 -*-
"""ai/roughcut_ai.py — 粗剪工（S11，2026-12-01 他定口径，当晚三次修正）

口径演进（全是他亲述，记牢）：
  1. 粗剪直喂 arrange——剪映导出已砍（22:19），粗剪产物=剪定版
     cut_proxy.mp4，之后 ingest/storyboard/arrange/render 全链不变。
  2. 重拍信号不是打板子，是**口令重拍**：录错了 → 停顿 → 喊「321开始」
     之类口令 → 停顿 → 重新读。口令会出现在 ASR 转写里=铁证。
  3. 话术稿就是落剪自己写的（同任务产物区 script.json）——素材丢回
     同一任务，零上传；没有稿=如实拒（先稿后拍的流程约束）。
  4. **23:14 修正：拍摄说的话≠稿子**——可能长可能短、可能没说、可能
     即兴加了新的。所以 ASR 句↔稿子句不是一对一，si 只是辅助标记。
  5. **23:16 修正（根本基准）**：剪辑与后期的一切真值=素材里实际说的话
     （ASR），稿子只是参考——「照原稿剪」才是全错的根源，永远不照稿硬剪。
     稿子的用途只有两个：帮 worker 分辨口令/废话/重复拍摄；给拍板人
     看「拍摄 vs 原稿」改了什么。

分工（他定的模型：AI 决定怎么剪，ffmpeg 只执行）：
  worker 只做**语义标签**——每个 ASR 句 keep/drop（实义表达 keep，
  口令/废话/口误/重复中较差的 drop），**不写任何时间戳**；
  切点坐标由代码从停顿边界合成（切在停顿正中，不切字尾）。
  roughcut_plan.json = 统一 JSON 时间线，keeps 绑 ASR 原文（实际说的），
  下游字幕/编排吃剪定版重新转写的时间线，天然与实际语音对齐。

用户拍板卡点：plan 只出建议（人话总结），对话里用户点头后才 build。
"""
import json
import os
import re
import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# 口令特征（辅助信号；最终判定在 worker——「开始」也可能出现在正文里）
CMD_HINT = re.compile(r"(3\s*[，、,.]?2\s*[，、,.]?1|三[，、,]?二[，、,]?一|"
                      r"再来一?次|重来|再录|action|take\s*\d)", re.I)

PROMPT = """你是口播粗剪的剪辑决策工。一段口播素材的 ASR 逐句转写给你了，
话术稿（拍摄前的稿子）作为参考一起给你。你的活：给每个 ASR 句打 keep/drop 标签。

【话术稿】（仅供参考——现场常与稿子有出入，一切以素材实际内容为准）：
%s

【ASR 逐句转写】（编号 | 起秒-止秒 | 文本）——这是唯一真值：
%s

【机械扫到的长停顿】（≥%.1fs，一般就是重来前后的沉默）：
%s

【取舍原则】（按重要性排序）：
1. 素材说了什么就剪什么。实义表达（把一个意思说完整的话）→ keep，
   **不管它和稿子是否一字不差**——比稿长、比稿短、换了说法、即兴新增，都照 keep；
2. 口令句（「321开始」「三二一」「再来一次」之类重拍口令）→ 永远 drop；
3. 同一个意思拍了多条（口令前后的重复段落），只 keep 最好的一条
   （更完整、口误少、语气顺），其余 drop 并在 why 写明「重复，此条较差」；
4. 口误半句、说到一半放弃的、与内容无关的闲话 → drop；
5. si 字段：这句 ASR 对应稿子第几句就填几（可多句对应一句稿，填各自 si
   或只填最贴近的那句）；稿子里根本没有的即兴内容 → si=0；
6. 拿不准 → drop（宁少勿错，错剪比少剪伤）。

【输出 JSON】（只输出 JSON；不输出任何时间戳——切点坐标由代码按停顿算）：
{"labels": [
   {"ai": <ASR句号int>, "si": <对应稿子句号int，没有填0>,
    "tag": "keep"|"drop", "why": "<=20字理由>"} ],
 "notes": "<全片取舍一句话，<=60字>"}
labels 必须覆盖每一个 ASR 句（一句一个条目，不许漏）。"""


def _fmt_sents(sents):
    return "\n".join("%d | %.2f-%.2f | %s" % (i + 1, s["t0"], s["t1"],
                                              (s.get("text") or "")[:60])
                     for i, s in enumerate(sents))


def _fmt_script(segs):
    return "\n".join("%d | %s" % (i + 1, (s.get("text") or s.get("line") or "")
                                  .strip()[:80])
                     for i, s in enumerate(segs))


def _fmt_pauses(pauses):
    if not pauses:
        return "（没扫到 ≥阈值的长停顿）"
    return "\n".join("#%d %.2f-%.2f (%.2fs)" % (p["i"], p["start"], p["end"],
                                                p["dur"]) for p in pauses[:200])


def _expand_boundaries(spans, pauses, total):
    """把句级 keep 区间外扩到停顿正中——切点落在沉默里，不切字尾。

    spans = [(t0, t1, si, text)] 已按时间排序、互不重叠。"""
    out = []
    for (t0, t1, si, text) in spans:
        left = max(0.0, t0 - 0.15)
        for p in pauses:
            if p["start"] <= t0 <= p["end"]:
                left = max(0.0, (p["start"] + p["end"]) / 2.0)
                break
        right = min(total, t1 + 0.15)
        for p in pauses:
            if p["start"] <= t1 <= p["end"]:
                right = min(total, (p["start"] + p["end"]) / 2.0)
                break
        if out and left < out[-1][1]:
            left = out[-1][1]
        if right - left < 0.2:
            continue
        out.append([round(left, 3), round(right, 3), si, text])
    return out


def plan(task_dir, source, lm=None, noise_db=-30.0, min_sil=0.6):
    """粗剪计划：ASR 真值 × 稿子参考 × 口令/停顿信号 → 统一 JSON 时间线。

    产出 roughcut_plan.json（status=pending，等用户拍板）。
    keeps 绑 ASR 原文（实际说的），si 对得上稿子才标——后期文案真值
    是剪定版的 ASR 转写，不是稿子（23:16 修正）。"""
    sp = os.path.join(task_dir, "script.json")
    if not os.path.isfile(sp):
        return {"ok": False,
                "error": ("任务目录没有 script.json——先在对话里写稿（write_script）"
                          "再丢素材。稿子虽不锁剪辑，但它是拍板人看「拍摄 vs 原稿」"
                          "差异的参照，也是先稿后拍的流程起点。")}
    script = json.load(open(sp, encoding="utf-8"))
    segs = script.get("segments") or []
    if not source or not os.path.isfile(source):
        return {"ok": False, "error": "源素材不存在：%s" % source}

    # ── 信号采集（机械层，只采集不决策）──
    from ai.timeline import transcribe_audio
    sents, total, precision = transcribe_audio(source)
    if not sents:
        return {"ok": False, "error": "素材没识别出语音（可能全是静音或无声段）"}
    from design.roughcut import scan_pauses
    pauses = scan_pauses(source, noise_db, min_sil)

    # ── 剪辑决策（worker 大模型，只打标签）──
    if lm is None:
        return {"ok": False, "error": "粗剪需要 worker 大模型（岗位复用 arrange）"}
    r = lm.chat([{"role": "user", "content": PROMPT % (
        _fmt_script(segs), _fmt_sents(sents), min_sil, _fmt_pauses(pauses))}],
        json_mode=True)
    txt = (r.get("text") or "").strip()
    txt = re.sub(r"^```(?:json)?\s*|\s*```$", "", txt, flags=re.S)
    try:
        doc = json.loads(txt)
    except Exception as e:
        return {"ok": False, "error": "worker 输出不是合法 JSON：%s" % str(e)[:120]}
    labels = doc.get("labels") or []
    if not labels:
        return {"ok": False, "error": "worker 没给 labels"}

    # ── 坐标合成（代码算，LLM 不碰数字）──
    by_idx = {}
    for lb in labels:
        try:
            by_idx[int(lb.get("ai"))] = lb
        except (TypeError, ValueError):
            continue
    keep_sents, drop_bits, cmd_n, junk_n = [], [], 0, 0
    for i, s in enumerate(sents, 1):
        lb = by_idx.get(i)
        tag = (lb or {}).get("tag") or "drop"
        try:
            si = int((lb or {}).get("si") or 0)
        except (TypeError, ValueError):
            si = 0
        why = ((lb or {}).get("why") or "").strip()[:40]
        if tag == "keep":
            keep_sents.append((s["t0"], s["t1"], si, s.get("text") or "", why))
        else:
            if CMD_HINT.search(s.get("text") or ""):
                cmd_n += 1
            else:
                junk_n += 1
            drop_bits.append((s["t0"], s["t1"], why or "worker 判弃"))

    # 同一意图 worker 只应 keep 一条；它失手标了两条重叠的 → 代码兜底后让位
    keep_sents.sort(key=lambda x: x[0])
    merged = []
    for t0, t1, si, text, why in keep_sents:
        if merged and t0 < merged[-1][1]:
            t0 = merged[-1][1]
        if t1 - t0 < 0.3:
            continue
        merged.append((t0, t1, si, text, why))
    spans = _expand_boundaries([(a, b, si, text) for a, b, si, text, _ in merged],
                               pauses, total)
    keeps = [{"src_in": a, "src_out": b, "si": si, "text": text, "why": why}
             for (a, b, si, text), (_, _, _, _, why) in zip(spans, merged)]

    # drops = 全素材补集（口令/废段/被弃重复全收，剪定版=keeps 首尾对拼）
    drops, cur = [], 0.0
    for k in keeps:
        if k["src_in"] - cur > 0.05:
            drops.append({"src_in": round(cur, 3),
                          "src_out": round(k["src_in"], 3), "why": "弃段"})
        cur = k["src_out"]
    if total - cur > 0.05:
        drops.append({"src_in": round(cur, 3), "src_out": round(total, 3),
                      "why": "尾段"})

    # ── 双向差异审计（稿子≠真值，差异只是给拍板人看的事实）──
    covered = {k["si"] for k in keeps if k["si"]}
    missing_script = [(i + 1, (segs[i].get("text") or
                               segs[i].get("line") or "").strip()[:50])
                      for i in range(len(segs)) if (i + 1) not in covered]
    extra_content = [(k["src_in"], k["text"][:40]) for k in keeps if not k["si"]]
    align_rate = (len(covered) / len(segs)) if segs else 0.0
    script_deviation = bool(segs) and align_rate < 0.3   # 拍摄大幅跑偏

    plan_doc = {
        "status": "pending",
        "created": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "source": os.path.abspath(source),
        "source_total": round(total, 3),
        "asr_precision": precision,
        "keeps": keeps, "drops": drops,
        "audit": {"missing_script": missing_script,
                  "extra_content": extra_content,
                  "align_rate": round(align_rate, 2),
                  "script_deviation": script_deviation},
        "notes": (doc.get("notes") or "").strip()[:120],
        "stats": {"sent_n": len(sents), "pause_n": len(pauses),
                  "cmd_n": cmd_n, "junk_n": junk_n,
                  "dur_after": round(sum(k["src_out"] - k["src_in"]
                                         for k in keeps), 3)},
    }
    pp = os.path.join(task_dir, "roughcut_plan.json")
    with open(pp, "w", encoding="utf-8") as f:
        json.dump(plan_doc, f, ensure_ascii=False, indent=1)

    return {"ok": True, "plan": pp, "status": "pending",
            "keep_n": len(keeps), "drop_n": len(drops),
            "dur_before": round(total, 2),
            "dur_after": plan_doc["stats"]["dur_after"],
            "align_rate": plan_doc["audit"]["align_rate"],
            "missing_script_n": len(missing_script),
            "missing_script": missing_script[:5],
            "extra_content_n": len(extra_content),
            "extra_content": extra_content[:5],
            "script_deviation": script_deviation,
            "notes": plan_doc["notes"],
            "preview": ["%.1f-%.1fs「%s…」%s" %
                        (k["src_in"], k["src_out"], k["text"][:16], k["why"])
                        for k in keeps[:8]]}


def build(task_dir):
    """拍板后执行：keeps → cutlist 拼剪定版 cut_proxy.mp4。

    plan 必须 status=pending（built 过就拒，重新 plan 才能重剪）。
    产物：cut_proxy.mp4 + cuts_rough.json + cut.json（旧式段真值，
    arrange 之后会重写为编排件——两个时代各管各的，不冲突）。"""
    pp = os.path.join(task_dir, "roughcut_plan.json")
    if not os.path.isfile(pp):
        return {"ok": False, "error": "没有 roughcut_plan.json——先跑 plan"}
    doc = json.load(open(pp, encoding="utf-8"))
    if doc.get("status") == "built":
        return {"ok": False,
                "error": ("这份粗剪计划已经建过了（status=built）。要改取舍就重新"
                          "跑 roughcut plan（会重新对齐+出新建议）再 build")}
    keeps = [(float(k["src_in"]), float(k["src_out"])) for k in doc.get("keeps")]
    if not keeps:
        return {"ok": False, "error": "计划里没有保留段，没得建"}
    from design.roughcut import build as _build
    r = _build(doc["source"], keeps, task_dir)
    if not r.get("proxy") or not os.path.isfile(r["proxy"]):
        return {"ok": False, "error": "剪定版构建失败：%s" % r.get("error", "?")}
    doc["status"] = "built"
    doc["built_at"] = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    doc["proxy"] = {"path": r["proxy"], "total": r["total"],
                    "real_duration": r["real_duration"],
                    "drift": r["drift"]}
    with open(pp, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
    return {"ok": True, "proxy": r["proxy"], "total": r["total"],
            "real_duration": r["real_duration"], "drift": r["drift"],
            "keep_n": len(keeps),
            "next": "ingest（抠像）→ align_script（ASR 跑剪定版=文案真值与实际"
                    "语音对齐）→ storyboard/arrange/render 全链不变"}
