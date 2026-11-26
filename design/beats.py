"""
design/beats.py —— 口播稿 → beats（分镜表）

这是整个工具台最需要判断力的一步：把连续口播切成「一条只说一件事」的 beats，
并决定每条用什么场景类型。

★ 关键教训（实测得出，不是理论）：
  ASR 输出**没有标点**（faster-whisper 中文 small 模型只在少数位置给逗号）。
  所以「按句末标点切」这条路是错的：整段 1875 字被当成一句，
  只能按字数硬切，切出「五千多个收藏累计到现在26万多播 / 放和8300多个收藏」
  这种从词中间断开的碎片 —— 画面和口播完全脱节，这是廉价感的头号来源。

  正确的切分锚点是**语音停顿**：
  ASR 已经把音频按停顿切成了 segments（实测 03 号 233 段 / 463s，平均 2.0s/段），
  每段本身就是一个完整语义单元。直接用它，不要自作聪明重新切。
  只在段太长（> MAX_CHARS）时才二次切，且必须切在标点或空格上。

场景类型判定（从文本特征推断，不依赖模型调用）：
  含 % / 金额 / 倍数 → stat      （13 号最常用）
  代码特征明显       → code
  含对比词           → compare
  并列项密集         → list
  其余               → statement（兜底，最安全）
"""

import json
import os
import re

SENT_END = "。！？；…?!"
TURNS = ("但是", "所以", "因此", "然而", "其实", "结果", "不过",
         "关键是", "重点是", "问题在于", "换句话说", "也就是说")

MAX_CHARS = 30
MIN_CHARS = 4


def _squash(s: str) -> str:
    return re.sub(r"\s+", "", s or "")


# ─────────────────────── 读取 ASR ───────────────────────

def load_asr_segments(path: str) -> list:
    """读 faster-whisper 的 segments.json，返回 [{start,end,text}]。"""
    with open(path, encoding="utf-8") as f:
        d = json.load(f)
    segs = d.get("segments") if isinstance(d, dict) else d
    out = []
    for s in segs or []:
        out.append({
            "start": float(s.get("start") or 0.0),
            "end": float(s.get("end") or 0.0),
            "text": (s.get("text") or "").strip(),
        })
    return [s for s in out if s["text"]]


# ─────────────────────── 二次切分（只在太长时） ───────────────────────

def _cut_points(s: str) -> list:
    """可切的字符位置：标点之后，或标点本身。绝不切在汉字中间。"""
    return [i + 1 for i, ch in enumerate(s) if ch in "，,、。！？；:：!?;"]


def _split_long(s: str, max_chars: int = MAX_CHARS) -> list:
    """长段按标点切；没标点就不切（宁可画面长一点，也不要切碎半句话）。"""
    s = s.strip()
    if len(_squash(s)) <= max_chars:
        return [s]

    pts = _cut_points(s)
    if not pts:
        return [s]      # ★ 没有可靠切点 → 不切。这是刻意的选择。

    out, cur, last = [], "", 0
    for p in pts:
        seg = s[last:p]
        if len(_squash(cur) + _squash(seg)) > max_chars and len(_squash(cur)) >= MIN_CHARS:
            out.append(cur)
            cur = seg
        else:
            cur += seg
        last = p
    cur += s[last:]
    if cur:
        out.append(cur)
    return [x for x in out if _squash(x)]


# ─────────────────────── 场景类型判定 ───────────────────────

NUM_RE = re.compile(
    r"(\d+\.?\d*\s*[%％]|[¥$]\s?\d|\d+\.?\d*\s*(元|块|倍|万|亿|秒|分钟|小时|天|刀|个))"
)
CODE_KEYS = ("def ", "const ", "return", "()", "→", "//", "import", "function", "=>")
COMPARE_KEYS = ("对比", "相比", "前者", "后者", "而", "却是", "不如", "比" )
LIST_KEYS = ("第一", "第二", "第三", "一是", "二是", "首先", "其次", "最后", "三个", "四点")


def classify(text: str) -> str:
    s = _squash(text)

    if NUM_RE.search(s):
        return "stat"

    if sum(s.count(k) for k in CODE_KEYS) >= 2:
        return "code"

    if any(k in s for k in COMPARE_KEYS) and len(s) >= 12:
        return "compare"

    if any(k in s for k in LIST_KEYS) and s.count("，") >= 2:
        return "list"
    if s.count("，") >= 3 and len(s) >= 18:
        return "list"

    return "statement"


# ─────────────────────── 画面文案清洗 ───────────────────────

def screen_text(t: str) -> str:
    """画面上要显示的短句：去句末标点、去首尾逗号、压缩多余空格。

    注意：不是删字，只是去标点 —— 画面文案必须和口播**逐字一致**，
    否则观众看到字幕和听到的话不一样，信任立刻崩。
    """
    s = (t or "").strip()
    s = re.sub(rf"[{SENT_END}]+$", "", s)
    s = re.sub(r"^[，,、]+", "", s)
    s = re.sub(r"[，,、]+$", "", s)
    return s.strip()


def hint_plan(text: str) -> dict:
    """给 stat / list / compare 补上结构化的展示字段（缺字段时降级）。"""
    s = _squash(text)
    kind = classify(text)
    out = {"text": screen_text(text)}

    if kind == "stat":
        m = NUM_RE.search(s)
        if m:
            out["value"] = m.group(1).replace(" ", "")
            out["kicker"] = screen_text(s[:m.start()])[:22] or "DATA"
            out["note"] = screen_text(s[m.end():])[:40]
        else:
            out["kind"] = "statement"

    elif kind == "list":
        items = [x for x in re.split(r"[，,、；]", screen_text(s)) if len(_squash(x)) >= 3]
        if len(items) >= 3:
            out["items"] = [screen_text(x) for x in items[:4]]
            out["kicker"] = "CHECKLIST"
        else:
            out["kind"] = "statement"

    return out


# ─────────────────────── 主入口 ───────────────────────

def beats_from_asr(segments: list, merge_gap: float = 0.06,
                   min_dur: float = 0.9) -> list:
    """ASR segments → beats。

    merge_gap：段间空隙小于这个值就合并（避免一句话被切成两个画面闪一下）
    min_dur  ：画面最短存活时间。低于 0.9s，观众来不及读完就要换页 = 廉价感
    """
    base = []
    for s in segments:
        for piece in _split_long(s["text"], MAX_CHARS):
            base.append(piece)

    # 合并/拆分的时长按字数比例分摊，保证总时长与原片一致
    beats, si = [], 0
    for s in segments:
        pieces = _split_long(s["text"], MAX_CHARS)
        d = max(0.0, s["end"] - s["start"])
        if d <= 0:
            continue
        weights = [max(2, len(_squash(p))) for p in pieces]
        wsum = sum(weights)
        cur = s["start"]
        for p, w in zip(pieces, weights):
            pd = d * w / wsum
            vis = p if len(pieces) > 1 else p
            h = hint_plan(vis)
            b = {
                "kind": h.get("kind") or classify(vis),
                "text": h["text"],
                "dur": pd,
                "start": cur,
            }
            for k in ("value", "items", "kicker", "note"):
                if k in h:
                    b[k] = h[k]
            beats.append(b)
            cur += pd
        si += 1

    # 太短的 beat 与后一条合并（时长累加，文案用较长的那条）
    merged = []
    for b in beats:
        if merged and b["dur"] < min_dur:
            prev = merged[-1]
            prev["dur"] += b["dur"]
            if len(_squash(b["text"])) > len(_squash(prev["text"])):
                prev.update({k: b[k] for k in b if k != "start"})
            continue
        merged.append(dict(b))
    return merged


def beats_from_timeline(tl: dict, asr_file: str = None) -> list:
    """三种输入都支持：
       A) ASR 文件（最准，优先）
       B) {scenes:[{slot,start,dur_s,text}]}  T1-T8 骨架
       C) {meta,cover,lines[],tail}           手写稿
    """
    if asr_file and os.path.exists(asr_file):
        return beats_from_asr(load_asr_segments(asr_file))

    segs = []
    if tl.get("scenes"):
        for s in tl["scenes"]:
            segs.append({"start": float(s.get("start") or 0),
                         "end": float(s.get("start") or 0) + float(s.get("dur_s") or 0),
                         "text": s.get("text", "")})
        return beats_from_asr(segs)

    t = 0.0
    c = tl.get("cover")
    if c:
        d = float(c.get("dur") or 0) or 2.5
        segs.append({"start": t, "end": t + d, "text": c.get("text", "")})
        t += d
    for li in tl.get("lines", []) or []:
        d = float(li.get("dur") or 0) or max(1.2, len(_squash(li.get("text", ""))) / 5.5)
        segs.append({"start": t, "end": t + d, "text": li.get("text", "")})
        t += d
    ta = tl.get("tail")
    if ta:
        d = float(ta.get("dur") or 0) or 2.5
        segs.append({"start": t, "end": t + d, "text": ta.get("text", "")})
    return beats_from_asr(segs)
