# -*- coding: utf-8 -*-
"""ai/timeline.py — 统一时间线（五批V2 S2，方案第 2 节阶段1落位）

一句话：把"每个字几点说出"（ASR）和"每个鼓点几点响"（S1 beat_data）合成一份
对好表的总时刻表 unified_timeline.json —— 治"画面/口播/音乐没有共同时间基准"
的病根。之后编排层安排任何动效，都指总时刻表说话（第几个鼓点、哪个字出口），
不再手写绝对秒。

数据口径（全程浮点秒）：
  sentences[]  ASR 逐句 {text, t0, t1}          —— 火山 ASR 实测给出，可信
  words[]      字级 {text, t0, t1, si}           —— ASR 只给句级（2026-11-30 实测），
                                                   句内按非标点字符数均匀分摊；
                                                   精度如实标 meta.word_precision
  beats/hits   S1 节拍网格原样并入（bpm/t0/T/beats/kick/snare/hihat/sections/rms）
  energy       BGM 能量段落（S1 sections）+ 口播 RMS（供"话密/停顿"参考）

长口播（>120s，超出聊天 ASR 单次上限）：按 115s 硬切分段转写再偏移拼接。
边界可能切在词中间——精度降级如实写进 meta，不编。

TTS 配音路径：同样走本模块（TTS 只出音频不出时间，统一过 ASR 收编）。

用法：
  python -m ai.timeline 口播.mp3 --bgm bgm/xxx.mp3 --out _work/task1
"""
import json
import os
import re
import subprocess
import sys
import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ASR_CHUNK_SECONDS = 115  # < MAX_SECONDS(120)，留余量

PUNCT = set("，。！？；：、,.!?;:~～—…《》\"'（）()[]{}【】 ")


def _ffmpeg_to_wav_bytes(path):
    r = subprocess.run(
        ["ffmpeg", "-v", "quiet", "-y", "-i", path,
         "-acodec", "pcm_s16le", "-ac", "1", "-ar", "16000", "-f", "wav", "pipe:1"],
        capture_output=True)
    if r.returncode != 0 or not r.stdout:
        raise RuntimeError("音频转码失败：" + r.stderr[-300:].decode("utf-8", "replace"))
    return r.stdout


def _wav_seconds(wav):
    return max(0.0, (len(wav) - 44) / (16000 * 2))


def _split_wav(wav, sec=ASR_CHUNK_SECONDS):
    """wav bytes 按 sec 硬切成块（s16le 16k 单声道，头 44B 只在第一块）。"""
    block = int(sec * 16000 * 2)
    body = wav[44:]
    chunks, pos = [], 0
    while pos < len(body):
        chunks.append(body[pos:pos + block])
        pos += block
    return chunks


def _transcribe_wav(wav, offset=0.0):
    """wav bytes（或块+偏移）→ 句级条目，时间加回全局偏移。"""
    from ai import asr
    res = asr.transcribe(wav)
    if not res.get("ok"):
        raise RuntimeError("ASR 失败：" + res.get("error", "?"))
    out = []
    for u in res.get("utterances", []):
        if u.get("t1") is None:
            continue
        out.append({"text": u["text"],
                    "t0": round(u["t0"] + offset, 3),
                    "t1": round(u["t1"] + offset, 3)})
    return out


def transcribe_audio(path):
    """音频文件 → 句级时间（长音频自动分段拼接）。"""
    from ai import asr
    wav = _ffmpeg_to_wav_bytes(path)
    secs = _wav_seconds(wav)
    if secs <= asr.MAX_SECONDS:
        sents = _transcribe_wav(wav)
        precision = "asr-sentence"
    else:
        sents, off = [], 0.0
        for chunk in _split_wav(wav):
            sents += _transcribe_wav(chunk, off)
            off += ASR_CHUNK_SECONDS
        precision = "asr-sentence+hardcut"  # >120s 硬切，边界可能伤词，如实标注
    return sents, secs, precision


def _voice_rms_fine(path, hop_sec=0.02):
    """口播音轨精细 RMS（50Hz），供句内有声窗检测。返回 (t_list, v_list) 归一化。"""
    import numpy as np
    import librosa
    y, sr = librosa.load(path, sr=16000, mono=True)
    hop = int(sr * hop_sec)
    rms = librosa.feature.rms(y=y, frame_length=1024, hop_length=hop)[0]
    rms = rms / (rms.max() + 1e-9)
    return np.arange(len(rms)) * hop_sec, rms


def _speech_windows(t, v, t0, t1, thr):
    """[t0,t1] 内的有声窗 [(a,b),...]：RMS>thr 的连续段，短间隙(<0.08s)合并。"""
    import numpy as np
    m = (t >= t0) & (t <= t1) & (v > thr)
    idx = np.where(m)[0]
    if len(idx) < 3:
        return []
    gaps, runs, start = 0.08, [], idx[0]
    prev = idx[0]
    for i in idx[1:]:
        if t[i] - t[prev] > gaps:
            runs.append((float(t[start]), float(t[prev])))
            start = i
        prev = i
    runs.append((float(t[start]), float(t[prev])))
    return runs


def _split_words(sentence, si, windows=None):
    """句 → 字级条目。
    windows 给了（有声窗）：字时长 = 有声总长/字数，字只落在有声时间里
    （逗号停顿被跳过——修正均匀分摊在停顿处漂移的实测问题）；
    没给或算不出：句内均匀分摊兜底。标点挂前一字尾。"""
    chars = list(sentence["text"])
    speak_n = sum(1 for c in chars if c not in PUNCT)
    if not speak_n:
        return []
    spans = []
    if windows:
        total = sum(b - a for a, b in windows)
        if total > 0.05 * (sentence["t1"] - sentence["t0"]):
            per = total / speak_n

            def st2wall(s):
                """有声时间坐标 s → 墙钟（沿有声窗累计映射）。"""
                acc = 0.0
                for a, b in windows:
                    L = b - a
                    if s <= acc + L:
                        return a + (s - acc)
                    acc += L
                return windows[-1][1]

            def window_of(t):
                for a, b in windows:
                    if a <= t <= b:
                        return a, b
                return min(windows, key=lambda w: min(abs(w[0] - t), abs(w[1] - t)))

            for i in range(speak_n):
                mid = st2wall((i + 0.5) * per)      # 字中心：声时坐标→墙钟
                a, b = window_of(mid)               # 吸附到中心所在有声窗
                t0 = max(a, mid - per / 2)
                t1 = min(b, mid + per / 2)
                if t1 <= t0:
                    t0 = t1 = min(max(mid, a), b)
                spans.append((t0, t1))
            spans = None if len(spans) != speak_n else spans
    if spans:  # 有声窗分配成功：字只落在有声时间里
        words = [{"text": c, "t0": round(a, 3), "t1": round(b, 3), "si": si}
                 for c, (a, b) in zip([c for c in chars if c not in PUNCT], spans)]
        return _attach_punct(words, chars, si)
    # 兜底：均匀分摊
    dur = (sentence["t1"] - sentence["t0"]) / speak_n
    words, t = [], sentence["t0"]
    for c in chars:
        if c in PUNCT:
            continue
        words.append({"text": c, "t0": round(t, 3), "t1": round(t + dur, 3), "si": si})
        t += dur
    return _attach_punct(words, chars, si)


def _attach_punct(words, chars, si):
    """标点归并到前一字（句尾标点挂最后一字）。"""
    out, pending, wi = [], "", 0
    for c in chars:
        if c in PUNCT:
            pending += c
            continue
        w = dict(words[wi])
        if pending:
            w["text"] += pending
        pending = ""
        out.append(w)
        wi += 1
    if pending and out:
        out[-1]["text"] += pending
    return out


def load_beats(bgm_path):
    """bgm 曲子 → beat_data（S1 缓存优先，缺则现算并落缓存）。"""
    from ai import beats
    data, _, _ = beats.analyze_and_cache(bgm_path, force=False)
    return data



def build(audio_path, bgm_path=None, out_dir=None):
    """合成统一时间线。返回 dict；out_dir 给了就落 unified_timeline.json。"""
    sents, dur, precision = transcribe_audio(audio_path)
    try:
        vt, vv = _voice_rms_fine(audio_path)
    except Exception:
        vt = vv = None
    words = []
    for i, s in enumerate(sents):
        windows = None
        if vt is not None:
            import numpy as np
            m = (vt >= s["t0"]) & (vt <= s["t1"])
            if m.any():
                thr = max(0.05, 0.30 * float(np.quantile(vv[m], 0.95)))
                windows = _speech_windows(vt, vv, s["t0"], s["t1"], thr)
        words += _split_words(s, i, windows)

    tl = {
        "schema": "unified_timeline.v1",
        "generated_at": datetime.datetime.now().isoformat(timespec="seconds"),
        "meta": {
            "audio": os.path.basename(audio_path),
            "audio_duration": round(dur, 3),
            "word_precision": precision + "+char-energy" if vt is not None
                              else precision + "+char-uniform",
            # ↑ 诚实标注：句级 ASR + 字级有声窗分摊（对位容差 ±0.3s，够用）
            "bgm": os.path.basename(bgm_path) if bgm_path else None,
        },
        "sentences": sents,
        "words": words,
    }

    if bgm_path:
        bd = load_beats(bgm_path)
        tl["beats"] = {
            "bpm": bd["bpm"], "t0": bd["t0"], "beat_interval": bd["beat_interval"],
            "beats": bd["beats"],
            "grid_pass": bd["grid_pass"], "grid_usable": bd.get("grid_usable", False),
            "residual_ms": bd["residual_ms"],
        }
        tl["hits"] = bd["hits"]
        tl["sections"] = bd.get("sections", [])
        tl["energy_bgm"] = bd.get("rms")
    if vt is not None:
        # 能量曲线降采样到 10Hz 存档（精细版只在 build 内部用完即弃）
        step = 5
        tl["energy_voice"] = {"t": [round(float(t), 2) for t in vt[::step]],
                              "v": [round(float(v), 3) for v in vv[::step]],
                              "hop_sec": 0.1}
    else:
        tl["energy_voice"] = None
        tl["meta"]["voice_rms_error"] = "精细 RMS 计算失败"

    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
        p = os.path.join(out_dir, "unified_timeline.json")
        with open(p, "w", encoding="utf-8") as f:
            json.dump(tl, f, ensure_ascii=False, indent=1)
        tl["_file"] = p
    return tl


def kick_near(tl, t, window=0.15):
    """工具：给定时刻附近的 kick 鼓点（编排层落点查询的最小原型）。"""
    for k in tl.get("hits", {}).get("kick", []):
        if abs(k - t) <= window:
            return k
    return None


# ---------- CLI ----------

if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description="统一时间线合成")
    ap.add_argument("audio", help="口播音轨（任意 ffmpeg 可读格式）")
    ap.add_argument("--bgm", help="BGM 曲子路径（beat_data 缺则现算）")
    ap.add_argument("--out", help="落盘目录（unified_timeline.json）")
    a = ap.parse_args()
    tl = build(a.audio, a.bgm, a.out)
    print("句数:", len(tl["sentences"]), " 字数:", len(tl["words"]),
          " 精度:", tl["meta"]["word_precision"])
    if tl.get("beats"):
        print("BGM:", tl["beats"]["bpm"], "bpm  grid_usable:", tl["beats"]["grid_usable"],
              " kick:", len(tl["hits"]["kick"]), " snare:", len(tl["hits"]["snare"]))
    for s in tl["sentences"][:4]:
        print(f"  [{s['t0']:>6.2f}-{s['t1']:>6.2f}] {s['text'][:36]}")
    if tl.get("_file"):
        print("落盘:", tl["_file"])
