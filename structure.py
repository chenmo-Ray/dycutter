"""
结构蒸馏器 —— 从对标样本的时间轴里抽出"可复用的骨架"。

核心原则（来自方案定调）：
  **蒸馏结构，不蒸馏话术。**
  要抄的是"第几秒该干什么"，不是"他原话怎么说的"。

固化依据：2026-11-21 对标测量
  - 02 号样本用「01 想 / 02 听 / 03 剪 / 04 动」四个字做章节锚点，
    每章约 26 秒，顶部有章节进度条。
  - 这是长视频"不让观众迷路"的最有效手法：
    不靠转场特效，靠**贯穿全片的编号锚点**。
  - 03 号样本 7m42s，正好是我们的 8 分钟基准量级。

产出（每个样本一份 structure.json）：
  - 语速曲线（字/分钟，逐 10 秒）
  - 停顿分布（>0.8s 的静默，判断"留白"还是"卡顿"）
  - 句长分布（每句字数，判断口播节奏）
  - 章节锚点候选（检测"第一/第二/第一个字"这类序号词）
  - beat 骨架（把全片切成可复用的段）

用法：
    python structure.py <sample_dir> [-o structure.json]
"""

import json
import os
import re
import sys
import statistics


# ---------- 章节锚点检测 ----------

# 强序号词：真正的章节锚点（"第一个字""第二点""一、"）
# 注意：不把"首先/然后/接下来"放进来——它们是转折词，不是章节序号，
# 混进来会把 beat 切碎（实测 02 号曾把"然后再给A-Row调色"误切一章）。
ORDINAL_PATTERNS = [
    r"第[一二三四五六七八九十]+[个点步层条字部章节]",
    r"第[一二三四五六七八九十]+",
    r"^[一二三四五六七八九十]、",
    r"[一二三四五六七八九][、．.]",
]

# 结构转折词：标志"这段完了，要换话题"（弱信号，只在没有强序号时用来切 beat）
TRANSITION_PATTERNS = [
    r"首先|其次|然后|接着|最后|再来说|接下来|下面",
    r"所以你看", r"简单来说", r"换句话说", r"总的来说", r"说到这里",
    r"问题(是|在于)", r"关键(是|在于)", r"重点(是|在于)",
    r"但(是)?", r"不过", r"然而",
]

# 开场与收尾的特征词
OPEN_PATTERNS = [r"你(还在|是不是)", r"今天", r"这[个条]", r"你有没有", r"如果"]
CLOSE_PATTERNS = [r"我是", r"关注", r"评论区", r"下期", r"记得", r"总结"]


def detect_markers(segments: list) -> dict:
    """在句子里找章节锚点/转折/开场/收尾，返回带时间戳的命中列表。"""
    hits = {"ordinal": [], "transition": [], "open": [], "close": []}
    for seg in segments:
        text = seg.get("text", "")
        t = seg.get("start", 0)
        for pat in ORDINAL_PATTERNS:
            m = re.search(pat, text)
            if m:
                hits["ordinal"].append({"t": round(t, 2), "word": m.group(0), "text": text})
                break
        for pat in TRANSITION_PATTERNS:
            m = re.search(pat, text)
            if m:
                hits["transition"].append({"t": round(t, 2), "word": m.group(0), "text": text})
                break
        for pat in OPEN_PATTERNS:
            if re.search(pat, text):
                hits["open"].append({"t": round(t, 2), "text": text})
                break
        for pat in CLOSE_PATTERNS:
            if re.search(pat, text):
                hits["close"].append({"t": round(t, 2), "text": text})
                break
    return hits


def speech_curve(segments: list, window: float = 10.0, duration: float = 0.0) -> list:
    """逐窗口语速（字/分钟）。用于判断"哪里在加速、哪里在放慢"。"""
    if not segments:
        return []
    end = duration or max(s.get("end", 0) for s in segments)
    n = max(1, int(end // window) + 1)
    buckets = [[] for _ in range(n)]
    for s in segments:
        mid = (s.get("start", 0) + s.get("end", 0)) / 2
        i = min(n - 1, int(mid // window))
        buckets[i].append(len(s.get("text", "")))
    out = []
    for i, b in enumerate(buckets):
        cps = sum(b) / window * 60
        out.append({"t0": round(i * window, 1), "t1": round((i + 1) * window, 1),
                    "chars": sum(b), "cpm": round(cps)})
    return out


def pause_profile(segments: list, threshold: float = 0.8) -> dict:
    """句间静默。>threshold 记为"停顿"（可能是留白，也可能是剪过的接缝）。"""
    gaps = []
    for a, b in zip(segments, segments[1:]):
        g = b.get("start", 0) - a.get("end", 0)
        if g >= threshold:
            gaps.append({"t": round(a.get("end", 0), 2), "gap_s": round(g, 1),
                         "after": a.get("text", "")[-18:]})
    total = sum(x["gap_s"] for x in gaps)
    return {"count": len(gaps), "total_s": round(total, 1), "items": gaps}


def sentence_profile(segments: list) -> dict:
    """句长分布。实测是单行字幕，句长直接决定字幕换行策略。"""
    if not segments:
        return {}
    lens = [len(s.get("text", "")) for s in segments if s.get("text")]
    lens_sorted = sorted(lens)
    n = len(lens_sorted)
    return {
        "count": n,
        "min": lens_sorted[0],
        "p25": lens_sorted[n // 4],
        "median": statistics.median(lens_sorted),
        "p75": lens_sorted[3 * n // 4],
        "max": lens_sorted[-1],
        "mean": round(statistics.mean(lens_sorted), 1),
    }


def beat_skeleton(segments: list, markers: dict, duration: float) -> list:
    """
    把全片切成 beat。
    优先用 ordinal（章节锚点）切，因为它是最强的结构信号；
    没有 ordinal 就用 transition 切；都没有就按等时长切。
    """
    cut_points = []
    if markers["ordinal"]:
        cut_points = [h["t"] for h in markers["ordinal"] if 2 < h["t"] < duration - 2]
    if not cut_points and markers["transition"]:
        cut_points = [h["t"] for h in markers["transition"] if 2 < h["t"] < duration - 2]
    if not cut_points:
        # 均分 4 段（对齐方案的 8 段结构的粗粒度）
        cut_points = [duration * i / 4 for i in range(1, 4)]

    cut_points = sorted(set(round(c, 1) for c in cut_points))
    bounds = [0.0] + cut_points + [round(duration, 1)]
    beats = []
    for i in range(len(bounds) - 1):
        t0, t1 = bounds[i], bounds[i + 1]
        segs = [s for s in segments if t0 <= s.get("start", 0) < t1]
        chars = sum(len(s.get("text", "")) for s in segs)
        beats.append({
            "index": i + 1,
            "t0": t0, "t1": t1, "dur_s": round(t1 - t0, 1),
            "sentence_count": len(segs),
            "chars": chars,
            "cpm": round(chars / max(0.1, t1 - t0) * 60) if t1 > t0 else 0,
            "opening": (segs[0].get("text", "")[:26] if segs else ""),
            "closing": (segs[-1].get("text", "")[-26:] if segs else ""),
        })
    return beats


def analyze(sample_dir: str) -> dict:
    seg_path = os.path.join(sample_dir, "segments.json")
    if not os.path.exists(seg_path):
        raise FileNotFoundError(f"缺 segments.json：{sample_dir}")
    with open(seg_path, encoding="utf-8") as f:
        data = json.load(f)
    segments = data.get("segments", []) if isinstance(data, dict) else data
    duration = float(data.get("duration") or 0) if isinstance(data, dict) else 0
    if not duration and segments:
        duration = max(s.get("end", 0) for s in segments)

    markers = detect_markers(segments)
    return {
        "sample_dir": sample_dir.replace("\\", "/"),
        "duration_s": round(duration, 1),
        "sentence_profile": sentence_profile(segments),
        "speech_curve": speech_curve(segments, 10.0, duration),
        "pause": pause_profile(segments),
        "markers": {
            "ordinal_count": len(markers["ordinal"]),
            "transition_count": len(markers["transition"]),
            "open_count": len(markers["open"]),
            "close_count": len(markers["close"]),
            "ordinals": markers["ordinal"],
            "transitions": markers["transition"][:6],
        },
        "beats": beat_skeleton(segments, markers, duration),
    }


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    sample = sys.argv[2] if len(sys.argv) > 2 and sys.argv[1] == "-o" else sys.argv[1]
    out = None
    if "-o" in sys.argv:
        out = sys.argv[sys.argv.index("-o") + 1]
    res = analyze(sample)
    out = out or os.path.join(sample, "structure.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=1)
    print(json.dumps({k: v for k, v in res.items() if k != "speech_curve"},
                     ensure_ascii=False, indent=1))
    print(f"\n已写入 {out}")


if __name__ == "__main__":
    main()
