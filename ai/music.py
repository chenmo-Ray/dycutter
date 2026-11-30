# -*- coding: utf-8 -*-
"""ai/music.py —— 音乐音效岗（2026-11-27 新立，第 8 岗）。

职责（他 2026-11-27 拍板「音乐音效都要」）：
  1. 扫曲库（bgm/ 目录下的 mp3/wav/m4a）拿候选（文件名+时长）
  2. LLM 按稿子情绪/结构选一首最贴的（选曲是轻推理活 → doubao-seed-2-0-mini）
  3. ffmpeg 解码 PCM + numpy 能量自相关测 BPM、给节拍时间戳 → music.json
  4. arrange 编排时读 music.json 把段边界往节拍上贴（卡点）；渲染时
     design.render 本就支持 --bgm（压到 18% 垫人声下），render() 自动带上。

诚实口径：BPM/节拍是音频信号机械估计，不是权威乐谱；匹配不上就只给
均匀铺底（不做卡点），并如实标注 method。
"""
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BGM_DIR = os.path.join(ROOT, "bgm")          # 曲库：dycutter/bgm/*.mp3
AUDIO_EXTS = (".mp3", ".wav", ".m4a", ".flac", ".ogg")


def path_for(proj):
    return os.path.join(proj, "music.json")


def load(proj):
    p = path_for(proj)
    if os.path.isfile(p):
        try:
            return json.load(open(p, encoding="utf-8"))
        except Exception:
            return None
    return None


def save(proj, doc):
    with open(path_for(proj), "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)


# ─────────────── 曲库 ───────────────

def list_library():
    """扫曲库 → [{name, path, dur}]。曲库目录没有就返回空（工具会如实告知）。"""
    out = []
    if not os.path.isdir(BGM_DIR):
        return out
    for f in sorted(os.listdir(BGM_DIR)):
        if not f.lower().endswith(AUDIO_EXTS):
            continue
        p = os.path.join(BGM_DIR, f)
        try:
            r = subprocess.run(
                ["ffprobe", "-v", "error", "-show_entries", "format=duration",
                 "-of", "default=nw=1:nk=1", p],
                capture_output=True, text=True, timeout=15)
            dur = float(r.stdout.strip() or 0)
        except Exception:
            dur = 0.0
        out.append({"name": f, "path": p, "dur": round(dur, 1)})
    return out


# ─────────────── LLM 选曲 ───────────────

def _pick(llm, proj, tracks):
    """LLM 按稿子标题+段落职责选一首。选不了就 None（留纯人声）。"""
    script_p = os.path.join(proj, "script.json")
    brief = ""
    if os.path.isfile(script_p):
        try:
            doc = json.load(open(script_p, encoding="utf-8"))
            roles = [s.get("role", "") for s in doc.get("segments") or []]
            brief = "标题：%s；段落构成：%s" % (
                doc.get("title", ""), "→".join(roles))
        except Exception:
            pass
    menu = "\n".join("%d. %s（%.0fs）" % (i + 1, t["name"], t["dur"])
                     for i, t in enumerate(tracks))
    r = llm.chat([{"role": "user", "content":
        "你是短视频配乐师。从曲库里给这条口播视频选一首背景音乐"
        "（垫在人声下面约 0.18 音量，要能撑满全片情绪节奏，优先时长够覆盖全片的）。\n"
        "视频信息：" + _total_sec(proj) + "；" + brief[:600] + "\n曲库：\n" + menu +
        "\n\n只输出 JSON："
        '{"pick": 序号, "why": "一句话理由", "mood": "这条片的情绪关键词"}'}],
        json_mode=True)
    try:
        d = json.loads(r)
        i = int(d.get("pick", 0)) - 1
        if 0 <= i < len(tracks):
            return tracks[i], str(d.get("why", ""))[:120], str(d.get("mood", ""))[:30]
    except Exception:
        pass
    return None, "", ""


def _total_sec(proj):
    cut_p = os.path.join(proj, "cut.json")
    if os.path.isfile(cut_p):
        try:
            return "%.0fs" % float(json.load(open(cut_p, encoding="utf-8")).get("total") or 0)
        except Exception:
            pass
    return "未知片长"


# ─────────────── BPM / 节拍（纯信号，无新依赖） ───────────────

def _decode_pcm(path, sr=22050):
    """ffmpeg 解成单声道 PCM → numpy 数组。ffmpeg 解不动返回 None。"""
    try:
        import numpy as np
    except ImportError:
        return None
    cmd = ["ffmpeg", "-v", "error", "-i", path, "-ac", "1", "-ar", str(sr),
           "-f", "s16le", "-"]
    try:
        raw = subprocess.run(cmd, capture_output=True, timeout=120).stdout
    except Exception:
        return None
    if len(raw) < sr * 2:                     # 不足 1 秒
        return None
    return np.frombuffer(raw, dtype=np.int16).astype("float32") / 32768.0


def _beats(path, total):
    """能量包络归一化自相关估 BPM + 节拍。失手返回 (None, [], method)。

    2026-11-27 实测教训：diff-onset 法被帧量化坑出倍周期错位（120BPM 报 60），
    换标准做法——对包络直接算 Pearson 自相关，峰值 lag=周期，再倍频收敛。"""
    import numpy as np
    sr = 22050
    x = _decode_pcm(path, sr)
    if x is None:
        return None, [], "信号解码失败"
    win = int(sr * 0.02)
    n = len(x) // win
    if n < 50:
        return None, [], "音频太短"
    e = np.sqrt((x[:n * win].reshape(n, win) ** 2).mean(axis=1))   # 20ms 能量包络
    z = e - e.mean()
    sd = float(z.std())
    if sd < 1e-9:
        return None, [], "包络无起伏"
    z = z / sd
    lag_min, lag_max = int(0.333 / 0.02), int(1.0 / 0.02)          # 60~180 BPM
    lag_max = min(lag_max, n - 10)
    if lag_max <= lag_min:
        return None, [], "音频太短"
    # Pearson 自相关（全程同长度窗口，不受首尾影响）
    best_lag, best_r = 0, -2.0
    for lag in range(lag_min, lag_max + 1):
        r = float(np.dot(z[:-lag], z[lag:]) / (len(z) - lag))
        if r > best_r:
            best_r, best_lag = r, lag
    if best_r < 0.15:
        return None, [], "无明显节拍周期"
    # 倍频收敛：脉冲序列自相关在整数倍周期上都等高（120BPM 实测报 60），
    # 从峰值往小走，取第一个仍 ≥70% 峰值的 lag = 真基频周期
    lag = best_lag
    for cand in range(lag_min, best_lag + 1):
        r = float(np.dot(z[:-cand], z[cand:]) / (len(z) - cand))
        if r >= best_r * 0.7:
            lag = cand
            break
    period = lag * 0.02
    bpm = round(60.0 / period, 1)
    # 相位：找第一个能量峰的偏移，节拍 = 相位 + k*周期
    head = e[:min(lag, n)]
    phase = int(np.argmax(head)) * 0.02
    beats = [round(phase + k * period, 2) for k in range(int((total - phase) / period) + 1)]
    return bpm, [b for b in beats if 0 <= b <= total], "包络自相关(机械估计)"


# ─────────────── 主入口 ───────────────

def select_bgm(proj, llm, total=None):
    """选曲+测节拍+落盘。返回 dict 给工具层直接回话。"""
    tracks = list_library()
    if not tracks:
        return {"ok": False,
                "error": "曲库是空的（dycutter/bgm/ 下没有音频文件）。"
                         "丢几首 mp3 进去再说「选配乐」，或告诉我想要的情绪我自己联网找。"}
    if total is None:
        cut_p = os.path.join(proj, "cut.json")
        total = 0.0
        if os.path.isfile(cut_p):
            try:
                total = float(json.load(open(cut_p, encoding="utf-8")).get("total") or 0)
            except Exception:
                pass
    t, why, mood = _pick(llm, proj, tracks)
    if t is None:
        return {"ok": False, "error": "选曲没成（LLM 没给出有效序号），曲库已在，重试一次"}
    bpm, beats, method = (None, [], "跳过")
    if total > 5:
        bpm, beats, method = _beats(t["path"], total)
    doc = {"track": t["name"], "path": t["path"], "dur": t["dur"],
           "why": why, "mood": mood,
           "bpm": bpm, "beats": beats[:400], "beat_method": method,
           "gain": 0.18, "n_beats": len(beats)}
    save(proj, doc)
    return {"ok": True, "track": t["name"], "mood": mood, "why": why,
            "bpm": bpm, "n_beats": len(beats), "beat_method": method,
            "path": path_for(proj)}


def beats_hint(proj):
    """给 arrange 的卡点提示串。没有 music.json / 节拍可信 → 空串。"""
    doc = load(proj)
    if not doc:
        return ""
    beats = doc.get("beats") or []
    if not beats or doc.get("bpm") in (None, 0):
        return ""
    marks = ", ".join("%.1f" % b for b in beats[:40])
    return ("\n★★ 卡点（music 岗测的节拍，BPM≈%s，%s）：\n"
            "段的 cut_in/cut_out 允许在 ±0.4s 内往最近节拍贴（%s），"
            "贴了更带感；贴不上就保持原值，别为卡点牺牲内容完整性。"
            % (doc["bpm"], doc.get("beat_method", ""), marks[:900]))
