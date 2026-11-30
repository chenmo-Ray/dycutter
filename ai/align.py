# -*- coding: utf-8 -*-
"""ai/align.py —— 文案分镜的时间戳对齐（2026-11-27 他拍板）。

为什么有这个模块（他的原话口径）：
  左边的分段=文案分镜（文章的大段落），它决定了每个分镜的大概时长；
  「有音频的和有视频的要多一步，根据这个文案再结合音视频打时间戳」。

三条路线的处理：
  ① person（实拍口播视频）：视频里有人说话 → ASR 转写（design/asr.py，
     faster-whisper 已装，非新增本地依赖）→ 把稿子的每一段和 ASR 句子
     顺序匹配 → 每段写回 t_start/t_end。
  ② audio（用户上传音频）：同①，只是素材换成音频文件。
  ③ tts / none（纯文案）：没有音视频，没有真实时间轴 —— 只保留 est_sec
     预估（写稿时已算）；真实时间轴等 make_voiceover 合成后回写。

产物：
  - script.json 每段多出 t_start/t_end（秒，ASR 法才有）
  - align.json 记录本次对齐的元信息（哪个文件/什么方法/覆盖率）

匹配失败怎么办（诚实兜底）：
  ASR 文本和稿子对不上（比如用户念的稿和写稿差异大）→ 整体退回
  「按时长/字数比例分配」，method=proportional，并在返回里说明——
  宁可给个近似锚点并讲明来路，也不假装精确。
"""
import difflib
import json
import os
import re
import subprocess
import time

# ASR 缓存：同一条音视频只转写一次
_ASR_CACHE_NAME = "align_asr.json"
_ALIGN_META_NAME = "align.json"


def _norm(s: str) -> str:
    """对匹配用的文本归一：去标点/空白。只留汉字数字字母。"""
    return re.sub(r"[^0-9A-Za-z\u4e00-\u9fff]", "", s or "")


def _dur(path: str) -> float:
    try:
        r = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "default=nw=1:nk=1", path],
            capture_output=True, text=True, timeout=30)
        return float(r.stdout.strip())
    except Exception:
        return 0.0


def _media_mtime(p: str) -> float:
    try:
        return os.path.getmtime(p)
    except OSError:
        return 0.0


def _asr_segments(proj: str, media: str):
    """音视频 → [{start,end,text}]。带缓存（media 路径+mtime 变了才重跑）。

    ASR 不可用（faster-whisper 没装/崩）返回 None——调用方退比例分配。
    """
    cache = os.path.join(proj, _ASR_CACHE_NAME)
    key = json.dumps({"media": os.path.abspath(media),
                      "mtime": _media_mtime(media)}, ensure_ascii=False)
    if os.path.isfile(cache):
        try:
            old = json.load(open(cache, encoding="utf-8"))
            if old.get("key") == key and old.get("segments"):
                return old["segments"]
        except Exception:
            pass
    try:
        from design.asr import transcribe, transcribe_video, wav_duration
        AUDIO_EXT = (".mp3", ".m4a", ".wav", ".aac", ".flac", ".ogg", ".opus")
        if media.lower().endswith(AUDIO_EXT):
            d = transcribe(media, os.path.join(proj, "_align_asr_raw.json"))
        else:
            d = transcribe_video(media, os.path.join(proj, "_align_asr_raw.json"))
        rows = d.get("segments") or []
    except Exception:
        return None
    if not rows:
        return None
    try:
        with open(cache, "w", encoding="utf-8") as f:
            json.dump({"key": key, "segments": rows}, f, ensure_ascii=False)
    except Exception:
        pass
    return rows


def _match_sequential(rows, segs):
    """稿子段落 × ASR 句子 顺序贪心匹配。

    为什么是贪心不搞全局最优：口播稿顺序=说话顺序，两边都是单调的，
    一次线性扫足够；全局对齐（DTW）在这种长文本上又慢又难调。

    返回和 segs 等长的列表，每项 (t_start, t_end, sim) 或 None。
    """
    out = []
    ptr = 0
    n = len(rows)
    for seg in segs:
        T = _norm(seg.get("text"))
        L = max(1, len(T))
        found = None
        j = ptr
        start_i = None
        acc = ""
        while j < n:
            rt = _norm(rows[j].get("text"))
            if start_i is None:
                if rt:
                    start_i = j
                else:
                    j += 1
                    continue
            acc += rt
            cov = len(acc) / L
            # 攒到 55% 覆盖就开始看相似度；攒到能覆盖或超量就收窗
            if cov >= 0.55:
                sim = difflib.SequenceMatcher(
                    None, acc[: L * 2 + 20], T).ratio()
                cand = (float(rows[start_i]["start"]),
                        float(rows[j]["end"]), round(sim, 3))
                if not found or sim >= found[2]:
                    found = cand
                if cov >= 1.2 or sim >= 0.72:
                    break
            if cov >= 2.2:
                break
            j += 1
        if found and found[2] >= 0.35:
            out.append(found)
            ptr = min(j + 1, n)
        else:
            out.append(None)
    return out


def _fill_proportional(segs, t0, t1):
    """比例分配兜底：在 [t0, t1] 里按字数占比切时间轴。"""
    chars = [max(1, len(_norm(s.get("text")))) for s in segs]
    total = sum(chars)
    cur = t0
    span = max(0.5, t1 - t0)
    for s, c in zip(segs, chars):
        d = span * c / total
        s["t_start"] = round(cur, 2)
        s["t_end"] = round(min(t1, cur + d), 2)
        cur += d
    return "proportional"


def align_script(proj: str, force: bool = False):
    """主入口：script.json + 音视频 → 每段 t_start/t_end。

    返回 {ok, aligned, method, via, note}。没有音视频时 ok=True、aligned=0
    （不是失败——纯文案路线本来就没有真实时间轴）。
    """
    sp = os.path.join(proj, "script.json")
    if not os.path.isfile(sp):
        return {"ok": False, "error": "项目里没有 script.json"}
    try:
        doc = json.load(open(sp, encoding="utf-8"))
    except Exception as e:
        return {"ok": False, "error": f"script.json 读不出来：{e}"}
    segs = doc.get("segments") or []
    if not segs:
        return {"ok": False, "error": "script.json 里没有 segments"}

    # 已打过点且不强制 → 直接返回（写稿自动跑过一次后，重复调不重算）
    if not force and all(("t_start" in s and "t_end" in s) for s in segs):
        return {"ok": True, "aligned": len(segs), "method": "cached",
                "via": "已有时间戳", "note": "script.json 已带时间戳，不重算"}

    from ai import track as TR
    media, why, kind = TR.resolve(proj)
    if kind == "person":
        media = os.path.join(proj, "cut_proxy.mp4")
        if not os.path.isfile(media):
            media = None
    elif kind not in ("audio",):
        media = None

    if not media:
        # 纯文案路线：没有真实时间轴，est_sec 已在写稿时算好
        meta = {"at": time.strftime("%Y-%m-%d %H:%M:%S"), "kind": kind,
                "method": "est_only",
                "note": "没有音视频素材，只有预估时长；配音/素材到位后再对齐"}
        try:
            with open(os.path.join(proj, _ALIGN_META_NAME), "w",
                      encoding="utf-8") as f:
                json.dump(meta, f, ensure_ascii=False, indent=1)
        except Exception:
            pass
        return {"ok": True, "aligned": 0, "method": "est_only",
                "via": kind, "note": "没有音视频——只保留预估时长，"
                "素材/配音到位后再调 align_script 打真实时间戳"}

    dur = _dur(media)
    rows = _asr_segments(proj, media)
    method, aligned_n = None, 0
    if rows:
        matches = _match_sequential(rows, segs)
        # ASR 总覆盖（首句开始～末句结束），没覆盖的头尾留给片头片尾
        covered = [m for m in matches if m]
        if covered:
            lo = covered[0][0]
            hi = max(m[1] for m in covered)
            hit = sum(1 for m in matches if m)
            if hit >= max(1, int(len(segs) * 0.5)):
                # 先落命中的段
                for s, m in zip(segs, matches):
                    if m:
                        s["t_start"] = round(m[0], 2)
                        s["t_end"] = round(m[1], 2)
                # 没命中的段：在相邻命中段之间按字数比例补
                for i, s in enumerate(segs):
                    if "t_start" in s:
                        continue
                    prev_end = segs[i - 1]["t_end"] if i > 0 and "t_end" in segs[i - 1] else lo
                    next_start = None
                    for k in range(i + 1, len(segs)):
                        if "t_start" in segs[k]:
                            next_start = segs[k]["t_start"]
                            break
                    nxt = next_start if next_start is not None else hi
                    _fill_proportional([s], prev_end, nxt)
                method = "asr"
                aligned_n = len(segs)
    if method is None:
        # ASR 不可用或匹配烂 → 比例分配（诚实标注）
        if dur <= 0:
            return {"ok": False, "error": "读不出音视频时长，没法打时间戳"}
        _fill_proportional(segs, 0.0, dur)
        method = "proportional"
        aligned_n = len(segs)

    # 硬规矩：时间轴单调不重叠（匹配兜底都可能产生毛边）
    for i in range(1, len(segs)):
        if segs[i]["t_start"] < segs[i - 1]["t_end"]:
            mid = (segs[i]["t_start"] + segs[i - 1]["t_end"]) / 2
            segs[i - 1]["t_end"] = round(mid, 2)
            segs[i]["t_start"] = round(mid, 2)
    for s in segs:
        if s["t_end"] <= s["t_start"]:
            s["t_end"] = round(s["t_start"] + 1.0, 2)

    with open(sp, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
    meta = {"at": time.strftime("%Y-%m-%d %H:%M:%S"), "kind": kind,
            "media": os.path.basename(media), "duration": round(dur, 2),
            "method": method, "asr_rows": len(rows or []),
            "note": why}
    try:
        with open(os.path.join(proj, _ALIGN_META_NAME), "w",
                  encoding="utf-8") as f:
            json.dump(meta, f, ensure_ascii=False, indent=1)
    except Exception:
        pass
    return {"ok": True, "aligned": aligned_n, "method": method,
            "via": os.path.basename(media), "duration": round(dur, 1),
            "note": ("ASR 实打时间戳" if method == "asr"
                     else "ASR 没对上（或没装）——按字数比例分配的近似锚点")}
