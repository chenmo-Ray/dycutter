"""
design/asr.py —— 语音转文字（口播稿的第一道工序）

为什么必须用 ASR 而不是让用户贴文案：
  口播视频的真实节奏由**说话**决定，不由文字决定。
  只有 ASR 的 segments 时间戳能告诉我们"这句话从 4.12 秒说到 7.16 秒"，
  分镜表（beats）才有可对齐的骨架。手写文案再准也无法提供时间轴。

★★ 长音频必须分片转写 + 关掉 condition_on_previous_text —— 血泪教训：

  第一版直接整条 19 分钟音频喂给 faster-whisper small/int8，结果：
    151 段覆盖 1125 秒，看起来"有结果"，但里面烂了：
      · 一段 318.10→541.06 长达 **223 秒**，内容全是「还可以连接小程序」重复
      · 「只要你的指纹不对」出现 5 次，「还可以连接小程序」出现 6 次
      · 前面 30 秒被反复重述（3.44s / 10.44s / 25.89s 三次几乎同样的话）
    这是 whisper 家族在长音频上的经典 **repetition loop**：
      上一段的输出被当作下一段的 prompt 上下文（condition_on_previous_text=True），
      一旦进入重复状态就自我强化，几分钟都走不出来。

  两条修复，缺一不可：
    1) condition_on_previous_text=False
       —— 每段独立解码，不继承上一段文本。这是 GitHub 上公认最有效的止血参数。
    2) 物理分片（默认 240 秒一片，重叠 3 秒）
       —— 把长音频切成独立文件分别转写，再按偏移拼回去。
          即使某一片还是退化了，污染也只困在这一片里，不会蔓延到全片。
          分片还带来一个额外好处：可以并行，也可以中断续跑。

  还有三道保险（都是 whisper 官方推荐的 hallucination 抑制）：
    · compression_ratio_threshold=2.2  压缩比过高 = 文本在自我重复，直接丢
    · log_prob_threshold=-1.0          置信度过低 = 丢弃
    · no_speech_threshold=0.6          静音段不硬编出文字
    以及重复段后处理（_dedup）：同一句话在短时间内密集重复 → 只留第一句。

模型选择的实测依据：
  faster-whisper small / CPU int8 —— 中文口播这种单人清晰语音已足够
  （错字主要是专有名词，如"米卡布"应为品牌名）。
  用 large-v3 准确率高但要 40+ 分钟，对"先跑通链路"不划算。

★ 已知局限（不要假装没有）：
  中文 small 模型几乎**不输出标点**。所以 beats 的切分必须靠
  语音停顿（segments）而不是靠句号 —— 详见 beats.py 的说明。

产物格式（和 douyin_samples 里已有的 segments.json 完全一致）：
  {"model":"...","duration":1138.4,"language":"zh",
   "chunked":true,"chunk_sec":240,"segments":[{start,end,text}]}
  这样 beats.load_asr_segments 可以直接吃，两套素材格式统一。
"""

import json
import os
import re
import subprocess

SAMPLE_RATE = 16000

# 分片长度（秒）。240 秒是权衡结果：
#   · 太长（>300s）单片的 repetition 风险回升
#   · 太短（<120s）切片太多，每片都要重新加载模型上下文，边际收益下降
#   · 实测 240s 片 + 3s 重叠，边界几乎不丢词
CHUNK_SEC = 240
CHUNK_OVERLAP = 3.0


def extract_audio(video: str, out_wav: str) -> str:
    """视频 → 16kHz 单声道 wav。ASR 只认这个规格，别用 48k 立体声浪费算力。"""
    os.makedirs(os.path.dirname(os.path.abspath(out_wav)) or ".", exist_ok=True)
    subprocess.run(
        ["ffmpeg", "-v", "error", "-i", video, "-vn",
         "-ac", "1", "-ar", str(SAMPLE_RATE), "-c:a", "pcm_s16le", "-y", out_wav],
        check=True,
    )
    return out_wav


def wav_duration(wav: str) -> float:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=nw=1:nk=1", wav],
        capture_output=True, text=True).stdout.strip()
    try:
        return float(out)
    except ValueError:
        return 0.0


def _slice_wav(src: str, dst: str, start: float, dur: float) -> str:
    """切出 [start, start+dur) 的片段。

    ★ 必须重编码而不是 -c copy：
      wav 是 PCM，理论上能 copy，但 -ss 精确到样本用重编码最稳。
      16k 单声道 PCM 重编码几乎零成本（19 分钟 36MB，切 5 片不到 1 秒）。
    """
    subprocess.run(
        ["ffmpeg", "-v", "error", "-ss", f"{start:.3f}", "-t", f"{dur:.3f}",
         "-i", src, "-ac", "1", "-ar", str(SAMPLE_RATE),
         "-c:a", "pcm_s16le", "-y", dst],
        check=True,
    )
    return dst


def _model_dir(model_size: str = "small") -> str:
    """优先用本地已缓存的模型（离线可用），找不到就交给 faster-whisper 自己下。"""
    import glob as _g
    hits = _g.glob(os.path.expanduser(
        f"~/.cache/huggingface/hub/models--Systran--faster-whisper-{model_size}/snapshots/*"))
    if hits:
        return sorted(hits)[-1]
    hits = _g.glob(os.path.expanduser(
        "~/.cache/huggingface/hub/models--Systran--faster-whisper-*/snapshots/*"))
    return sorted(hits)[-1] if hits else model_size


# ─────────────────────── 幻觉/重复后处理 ───────────────────────
#
# ★★ 这里有一个救命级的实测教训，不改就会把素材剪废：
#
#   第一版的两条"清理"规则都是错的，它们把**真实口播**当成了噪声删掉：
#
#   错法一：_fix_long 把 >12s 的长段截断到 12s。
#     现象：一段 80.60→99.73 的 19 秒段被砍到 92.6 秒结束，
#           后面 7 秒的真实口播直接消失。
#     真相：这一段前 3 秒是正常说话（"只要你的指纹不对，盖子是打不开的"），
#           后 16 秒是 whisper 的 loop（同一句重复）。
#           正确做法是**在段内部按句子切开**，保留真实部分、丢掉重复部分，
#           而不是把整段砍掉。
#
#   错法二：_dedup 把 6 秒内文本相似度 >0.86 的段判为重复丢弃。
#     现象：184→205 秒三次"米卡布的这个爆款指纹水杯"全被删了。
#     真相：那是**真实的重复口播**。抖音带货的惯用手法就是
#           核心卖点连说三遍、一遍比一遍重。删掉它，片子就没了打动力。
#     修正：只在**同一时刻附近密集出现 3 次以上**时才判 loop，
#           且必须确认这几段时长极短（<2.5s）—— 真人强调会说得更用力更长。
#
#   错法三（最根本的）：把"ASR 覆盖率低"当成 bug。
#     实测这条素材 1138 秒里只有 **311 秒是真人在说话（27.3%）**，
#     828 秒是静音/环境音。ASR 只覆盖 24.8% 是**正确的**。
#     真正的任务不是"提高覆盖率"，而是**把 828 秒静音压掉** ——
#     这就是剪口播的核心价值。谁不压，观众就看人站着不说话。

_PUNCT = "，,、。！？；:：!?;. "


def _norm(s: str) -> str:
    return re.sub(rf"[{_PUNCT}]+", "", s or "")


def _split_repeats(text: str, window: int = 3, min_len: int = 4) -> str:
    """段内去 loop：识别"同一片段在紧邻位置重复出现"，只保留最完整的一遍。

    ★ 为什么不能简单按出现次数删（第一版就是这么错的）：
      真实口播里"这个杯子"、"指纹"这种词本来就会多次出现，
      按全局词频删会删掉正常内容。

    whisper loop 的真实形态（实测两种，都要治）：
      形态 A 前缀重复： '指纹识别,指纹识别,指纹识别用的是智能门锁同款...'
               → 前两遍是短的残片，第三遍才是完整句。正确结果应保留完整句。
      形态 B 隔句重复： '只要你的指纹不对,盖子是打不开的,只要你的指纹不对'
               → 第二遍是 loop 把前半句又吐了一次。应删掉末尾那遍。

    判据（只处理 >= min_len 字的片段，且在 window 个位置内）：
      · 当前片段与之前某片段**完全相同**        → 删当前（保留先出现的）
      · 之前片段是当前片段的**前缀**（当前更全） → 用当前替换之前
      · 当前片段是之前片段的**前缀**（当前更短） → 删当前
    这样两种形态都能收敛，且不会碰真正有意义的词频重复。
    """
    parts = [p.strip() for p in re.split(r"[，,、。；;]", text or "") if p.strip()]
    if len(parts) < 3:
        return text

    kept: list = []
    for p in parts:
        n = _norm(p)
        if len(n) < min_len:
            kept.append(p)
            continue

        action, idx = None, -1
        # 只看最后 window 个已保留片段
        base = len(kept) - window
        for k in range(len(kept) - 1, max(-1, base - 1), -1):
            nq = _norm(kept[k])
            if len(nq) < min_len:
                continue
            if nq == n:
                action, idx = "dup", k
                break
            if n.startswith(nq):          # 之前的更短 → 被当前覆盖
                action, idx = "grow", k
                break
            if nq.startswith(n):          # 当前的更短 → 丢弃当前
                action, idx = "drop", k
                break

        if action is None:
            kept.append(p)
        elif action == "grow":
            kept[idx] = p
        # dup / drop → 丢弃当前

    return "，".join(kept)


def _dedup(rows: list, window: float = 6.0, sim: float = 0.90,
           min_hits: int = 3, max_dur: float = 2.5) -> list:
    """去掉 whisper 的 loop 产物 —— 判据极严格，宁放过不误杀。

    只在一组相似文本满足**全部三条**时才判为 loop：
      1) 6 秒窗口内出现 >= 3 次（真人连说三遍是带货话术，但那是**跨 20 秒**
         慢慢说、一遍比一遍重的；loop 是 6 秒内机械重复）
      2) 这些段的时长都 <= 2.5s（loop 段短促，真人强调会说得更长）
      3) 归一化文本相似度 >= 0.90

    任何一条不满足 → 保留。宁可留一点重复，也不要删掉真实卖点。
    """
    import difflib
    kept: list = []
    for r in rows:
        n = _norm(r["text"])
        if not n:
            continue
        # 找出窗口内与它相似的已保留段
        near = [k for k in kept
                if abs(r["start"] - k["start"]) <= window
                and difflib.SequenceMatcher(None, n, _norm(k["text"]).split("，")[0]).ratio() >= sim]
        d = r["end"] - r["start"]
        if len(near) >= min_hits and d <= max_dur and all(
                (k["end"] - k["start"]) <= max_dur for k in near):
            continue          # 命中三条 → 判 loop，丢弃
        kept.append(r)
    return kept


def speech_regions(wav: str, thr_ratio: float = 0.18) -> list:
    """检测真正有人说话的区间（秒）。

    为什么 ASR 之外还要单独做这一层（这是本条素材逼出来的）：

      1138 秒的素材里，ASR 只覆盖 282 秒。一开始以为转写崩了，
      逐段查才发现 **828 秒是静音/环境音**（RMS 中位数 = 0，纯数字静音）。

      静音必须单独检测，因为：
        a) beats 的时间轴必须来自**说话时刻**，不能来自"整条视频时长"，
           否则会生成一堆"空气页面"（画面有内容但没人说话 → 观众划走）
        b) 成片要做**时间压缩**：把 828 秒静音压成 0（或极短），
           1138 秒 → 约 320 秒。这是剪口播最核心的价值，不做等于没剪
        c) whisper 的 VAD 只是在段内跳过静音，它不会告诉你"这段 300 秒没人说话"

    判据：1 秒窗 RMS > 全长中位数 × thr_ratio（且绝对值 > 80，
         避免整条片子都很轻时阈值失效）。

    返回 [(start, end, dur)]，已合并短间隙（< 0.6s 的气口不切）。
    """
    import array
    import math
    import wave as _w

    wf = _w.open(wav, "rb")
    sr = wf.getframerate()
    a = array.array("h", wf.readframes(wf.getnframes()))
    wf.close()

    sec = []
    for i in range(0, len(a), sr):
        ch = a[i:i + sr]
        if not ch:
            break
        sec.append(math.sqrt(sum(x * x for x in ch) / len(ch)))

    if not sec:
        return []
    med = sorted(sec)[len(sec) // 2]
    thr = max(80.0, med * thr_ratio * 4)

    runs, st = [], None
    for i, v in enumerate(sec):
        on = v > thr
        if on and st is None:
            st = i
        elif not on and st is not None:
            runs.append([st, i])
            st = None
    if st is not None:
        runs.append([st, len(sec)])

    # 合并间隔 < 0.6s 的相邻区间（气口不该把一句话切成两段画面）
    merged = []
    for a0, b0 in runs:
        if merged and a0 - merged[-1][1] < 0.6:
            merged[-1][1] = b0
        else:
            merged.append([a0, b0])
    return [(float(x), float(y), float(y - x)) for x, y in merged if y - x >= 0.5]


def _clean(rows: list) -> list:
    """清理 + 排序 + 去重叠。返回可直接喂给 beats 的段落表。"""
    rows = [r for r in rows if _norm(r["text"])]
    # 段内去 loop（不砍尾巴，只去重复部分）
    for r in rows:
        r["text"] = _split_repeats(r["text"])
    rows = _dedup(rows)
    rows.sort(key=lambda x: x["start"])
    # 相邻段重叠时，前一段结束时间让给后一段（否则画面会重叠显示两句话）
    for i in range(len(rows) - 1):
        if rows[i]["end"] > rows[i + 1]["start"]:
            rows[i]["end"] = rows[i + 1]["start"]
    return [r for r in rows if r["end"] > r["start"] + 0.2]


# ─────────────────────── 单片转写 ───────────────────────

def _load_audio(path: str):
    """wav → (16k 单声道 float32, 采样率)。

    ★ 为什么不把路径直接交给 model.transcribe（2026-11-25 实测踩到）：
      faster-whisper 1.2.1 内部用 PyAV 解码，调用 av.open(..., metadata_errors=...)；
      本机 av 已经是 19.0.2，这个参数被删了，于是整条 ASR 直接
      TypeError: open() got an unexpected keyword argument 'metadata_errors'。
      wav 本来就是我们自己用 ffmpeg 转好的 16k 单声道，读成 numpy 传进去
      既绕开这个版本冲突，还少一次解码。
    """
    import numpy as np
    try:
        import soundfile as sf
        data, sr = sf.read(path, dtype="float32", always_2d=False)
    except Exception:
        # soundfile 缺失时用标准库兜底：PCM16 是 ffmpeg 固定输出格式
        import array
        import wave
        with wave.open(path, "rb") as w:
            sr, ch, n = w.getframerate(), w.getnchannels(), w.getnframes()
            a = array.array("h")
            a.frombytes(w.readframes(n))
        data = np.array(a, dtype=np.float32) / 32768.0
        if ch > 1:
            data = data.reshape(-1, ch).mean(axis=1)
    data = np.asarray(data, dtype=np.float32)
    if data.ndim > 1:
        data = data.mean(axis=1)
    return np.ascontiguousarray(data), int(sr)


def _transcribe_one(model, wav: str, language: str, beam_size: int,
                    vad: bool, word_ts: bool) -> list:
    """一个音频文件 → [{start,end,text}]（时间从 0 起）。"""
    audio, sr = _load_audio(wav)
    if sr != SAMPLE_RATE:
        # 采样率不对会让时间轴整体缩放，后面所有 cut_in 全错，宁可直接报
        raise RuntimeError(f"音频采样率 {sr} ≠ {SAMPLE_RATE}，先重转一遍 wav")
    segs, _info = model.transcribe(
        audio,
        language=language,
        beam_size=beam_size,
        # ★★ 止血第一参数：不继承上一段文本作为上下文
        condition_on_previous_text=False,
        # 三道幻觉保险
        compression_ratio_threshold=2.2,
        log_prob_threshold=-1.0,
        no_speech_threshold=0.6,
        temperature=[0.0, 0.2, 0.4, 0.6, 0.8, 1.0],
        vad_filter=vad,
        vad_parameters={"min_silence_duration_ms": 300},
        word_timestamps=word_ts,
    )
    rows = []
    for s in segs:
        txt = (s.text or "").strip()
        if not txt:
            continue
        rows.append({"start": round(float(s.start), 3),
                     "end": round(float(s.end), 3),
                     "text": txt})
    return rows


def transcribe(wav: str, out_json: str = None, model_size: str = "small",
               language: str = "zh", beam_size: int = 5,
               vad: bool = True, chunk_sec: float = CHUNK_SEC,
               progress=None) -> dict:
    """wav → segments.json。长音频自动分片，每片独立解码。"""
    from faster_whisper import WhisperModel

    total = wav_duration(wav)
    src = _model_dir(model_size)
    model = WhisperModel(src, device="cpu", compute_type="int8")

    # 分片
    if total and total > chunk_sec * 1.2:
        tmpdir = os.path.join(os.path.dirname(os.path.abspath(out_json or wav)) or ".",
                              "_chunks")
        os.makedirs(tmpdir, exist_ok=True)
        rows, n = [], 0
        t = 0.0
        while t < total - 1.0:
            d = min(chunk_sec + CHUNK_OVERLAP, total - t)
            piece = os.path.join(tmpdir, f"c{len(rows):05d}.wav")
            _slice_wav(wav, piece, t, d)
            n += 1
            part = _transcribe_one(model, piece, language, beam_size, vad, False)
            for r in part:
                rows.append({"start": round(r["start"] + t, 3),
                             "end": round(r["end"] + t, 3),
                             "text": r["text"]})
            if progress:
                progress(len(rows), t + d)
            t += chunk_sec
            if t >= total - 1.0:
                break
        chunked, nchunk = True, n
    else:
        rows = _transcribe_one(model, wav, language, beam_size, vad, False)
        chunked, nchunk = False, 1

    rows = _clean(rows)

    # ★ 有声区间：这是剪辑压缩的依据，不是诊断信息
    speech = speech_regions(wav)
    speech_total = sum(d for _, _, d in speech)

    # 补缝：段与段之间如果有大空隙（分片边界或长静音），
    # 不强行填内容 —— 记录在 gaps 里供上层决策（比如跳过这段）
    gaps = []
    prev_end = 0.0
    for r in rows:
        if r["start"] - prev_end > 1.2:
            gaps.append({"start": round(prev_end, 3), "end": r["start"]})
        prev_end = max(prev_end, r["end"])

    d = {
        "model": os.path.basename(src) if os.path.isdir(src) else str(src),
        "duration": round(total, 3),
        "language": language,
        "chunked": chunked,
        "chunk_sec": chunk_sec if chunked else None,
        "segments": rows,
        "speech": [{"start": round(a, 3), "end": round(b, 3)} for a, b, _ in speech],
        "speech_total": round(speech_total, 3),
        "speech_ratio": round(speech_total / total, 3) if total else 0.0,
        "gaps": gaps,
    }
    if out_json:
        os.makedirs(os.path.dirname(os.path.abspath(out_json)) or ".", exist_ok=True)
        with open(out_json, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=1)
    return d


def transcribe_video(video: str, out_json: str, tmp_wav: str = None,
                     model_size: str = "small", progress=None) -> dict:
    """一步到位：视频 → segments.json。"""
    tmp_wav = tmp_wav or os.path.join(os.path.dirname(os.path.abspath(out_json)), "voice.wav")
    extract_audio(video, tmp_wav)
    return transcribe(tmp_wav, out_json, model_size=model_size, progress=progress)


def audit(seg_json: str) -> dict:
    """给 ASR 结果做体检。

    ★ 判据的核心是「转写有没有吞掉真实语音」，而不是「覆盖了多长时间」。
      因为实测这条素材 1138 秒里只有 311 秒有人说话 —— 覆盖率 25% 是正常的。

      真正要看的三个数：
        got_speech   ：转写出来的段落覆盖了多少"有声时长"（应该 ~90%+）
        orphan       ：有声区间里有多长时间**没有被任何 segment 覆盖**（真的漏了）
        longest_seg  ：最长段（>15s 基本是 loop，因为中文一口气说不完 15 秒）
        loop_hits    ：段内仍有重复的比例
    """
    d = json.load(open(seg_json, encoding="utf-8"))
    s = d["segments"]
    if not s:
        return {"ok": False, "reason": "no segments"}

    dur = d.get("duration") or 0
    speech = d.get("speech") or []
    speech_total = sum(x["end"] - x["start"] for x in speech) or d.get("speech_total") or 0

    # 有声区间里没被 segment 覆盖的时长（真的漏词）
    covered_in_speech = 0.0
    for sp in speech:
        a, b = sp["start"], sp["end"]
        for r in s:
            lo, hi = max(a, r["start"]), min(b, r["end"])
            if hi > lo:
                covered_in_speech += hi - lo
    orphan = max(0.0, speech_total - covered_in_speech)

    longest = max(x["end"] - x["start"] for x in s)
    durs = sorted(x["end"] - x["start"] for x in s)
    med = durs[len(durs) // 2]

    # 段内重复率：文本里同一 6 字以上片段出现 >=3 次
    loop_like = 0
    for r in s:
        t = _norm(r["text"])
        if len(t) < 10:
            continue
        grams = [t[i:i + 6] for i in range(0, len(t) - 6, 3)]
        if grams and max(grams.count(g) for g in set(grams)) >= 3:
            loop_like += 1

    chars = sum(len(_norm(x["text"])) for x in s)
    return {
        "segments": len(s),
        "duration": dur,
        "speech_total": round(speech_total, 1),
        "speech_ratio": round(speech_total / dur, 3) if dur else 0,
        "speech_covered": round(covered_in_speech / speech_total, 3) if speech_total else 0,
        "orphan_sec": round(orphan, 1),
        "longest_seg": round(longest, 2),
        "median_seg": round(med, 2),
        "loop_segs": loop_like,
        "chars": chars,
        "chars_per_sec": round(chars / speech_total, 2) if speech_total else 0,
        "ok": (covered_in_speech / speech_total >= 0.85 if speech_total else False)
              and longest <= 15.0 and loop_like <= max(2, len(s) * 0.05),
    }


def main():
    import argparse
    ap = argparse.ArgumentParser(description="口播视频 → ASR segments.json")
    ap.add_argument("video")
    ap.add_argument("-o", "--out", default=None)
    ap.add_argument("--model", default="small")
    ap.add_argument("--wav", default=None, help="复用已抽好的 wav，跳过抽取")
    ap.add_argument("--chunk", type=float, default=CHUNK_SEC)
    a = ap.parse_args()

    out = a.out or os.path.splitext(a.video)[0] + ".segments.json"
    if a.wav and os.path.exists(a.wav):
        d = transcribe(a.wav, out, model_size=a.model, chunk_sec=a.chunk,
                       progress=lambda n, t: print(f"  {n} segs @ {t:.0f}s", flush=True))
    else:
        d = transcribe_video(a.video, out, model_size=a.model,
                             progress=lambda n, t: print(f"  {n} segs @ {t:.0f}s", flush=True))
    print(f"done: {len(d['segments'])} segments / {d['duration']}s -> {out}")
    print("audit:", json.dumps(audit(out), ensure_ascii=False))


if __name__ == "__main__":
    main()
