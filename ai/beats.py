# -*- coding: utf-8 -*-
"""ai/beats.py — BGM 节拍网格分析（阶段1 声音层零件，方案原#1 / 五批V2 S1）

病根对应：画面/口播/音乐没有共同时间基准（2026-11-29 根因1）。
本模块让音乐第一次被"听见"：真实 BPM/相位/鼓点三分类/RMS/段落。

方法论出处：方案文档 1.2 节 music-beat-sync 摘要——
- 音乐先行：节拍网格没验收通过之前不设计分镜；
- 网格残差 ≤±15ms 才可信（最小二乘拟合 BPM+相位）；
- 0.5x/1x/2x 倍频歧义用鼓点覆盖率裁决；
- 三分类鼓点：kick(40-160Hz)→冲击动作许可 / snare→替换切换 / hihat(6-14kHz)→动效密度许可。

实测校准（2026-11-30，三首测试曲）：严格量化曲（Wallpaper）联合最小二乘残差 1.7ms；
带演奏成分的曲（Electrodoodle/Pamgaea）网格成立但装饰音峰不贴格，残差 22-26ms。
因此设两档：grid_pass=残差≤15ms（方案铁杠）；grid_usable=残差≤50ms（工程可用，
为声画对位主判据 ±0.3s 容差的 1/6）。残差>50ms 的曲子标记不可信。

求解链：onset 包络强峰(top45%) → 圆形统计扫周期(0.5ms步)取初值 → (T,t0) 联合最小二乘
（迭代+粗差剔除）→ 倍频族 {T/2,T,2T} 各自 LSQ 精修 → 按残差/支撑率/槽利用率裁决。

产物 beat_data.json（每曲一份，落在音频同目录 <stem>.beat_data.json）：
{
  file, duration, bpm, t0, beat_interval, residual_ms, grid_pass, grid_usable,
  grid_confidence(槽利用率), grid_support(强峰支撑率), beats: [...],
  hits: {kick, snare, hihat}, rms: {t, v}, sections: [{start,end,level}], meta
}

用法：
  python -m ai.beats bgm/Electrodoodle.mp3        # 分析单曲，打印摘要+写缓存
  python -m ai.beats --scan                       # 扫 bgm/*.mp3 全部分析（跳过已有缓存）
  python -m ai.beats --scan --force               # 强制重算
  python -m ai.beats bgm/xxx.mp3 --kicks          # 额外打印鼓点落点明细（人工核对用）
"""
import json
import os
import sys
import datetime

import numpy as np

BGM_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "bgm")
GRID_RESIDUAL_TOLERANCE_MS = 15.0   # 方案铁杠：残差≤15ms 才算可信网格
GRID_USABLE_MS = 50.0               # 工程可用：≤50ms（对位容差 ±0.3s 的 1/6）
SR = 22050
HOP = 128                            # 包络分辨率 5.8ms

# 鼓点三分类频段（Hz）
BAND_KICK = (40, 160)
BAND_SNARE = (200, 2000)
BAND_HIHAT = (6000, 14000)


# ---------- 包络与强峰 ----------

def _env_peaks(y, sr):
    """onset 包络（hop=128）+ 显著峰提取。返回 (env, env_t, 峰时刻数组)。"""
    import librosa
    env = librosa.onset.onset_strength(y=y, sr=sr, hop_length=HOP, aggregate=np.median)
    env = env / (np.quantile(env, 0.95) + 1e-9)
    env_t = np.arange(len(env)) * HOP / sr
    pk = librosa.util.peak_pick(env, pre_max=6, post_max=6, pre_avg=12,
                                post_avg=12, delta=0.35, wait=12)
    pt, pv = env_t[pk], env[pk]
    thr = np.quantile(pv, 0.55) if len(pv) else 1.0  # 保留 top45% 强峰（滤装饰弱音）
    return env, env_t, pt[pv >= thr]


# ---------- 网格求解 ----------

def _lsq_grid(pt, T0, t00=None):
    """(T, t0) 联合最小二乘 + 粗差剔除迭代。返回 (T, t0, residual_ms, support)。"""
    T, t0 = float(T0), float(t00 if t00 is not None else np.mod(pt, T0).mean())
    keep = np.ones(len(pt), dtype=bool)
    k = np.round((pt - t0) / T)
    for _ in range(12):
        if keep.sum() < 10:
            break
        A = np.vstack([np.ones(int(keep.sum())), k[keep]]).T
        (t0, T), *_ = np.linalg.lstsq(A, pt[keep], rcond=None)
        err = pt - (t0 + k * T)
        keep = np.abs(err - np.median(err)) < 0.05
        k = np.round((pt - t0) / T)
    err = np.abs(pt[keep] - (t0 + k[keep] * T))
    residual = float(np.median(err) * 1000) if len(err) else 999.0
    support = float(keep.mean()) if len(pt) else 0.0
    return T, float(t0 % T if t0 else 0.0), residual, support


def _circular_init(pt, Tlo=0.28, Thi=0.72):
    """圆形统计扫周期（0.5ms 步）：相位集中度最高处作为 LSQ 初值。"""
    best = None
    for T0 in np.arange(Tlo, Thi, 0.0005):
        c = np.mean(np.exp(1j * 2 * np.pi * np.mod(pt, T0) / T0))
        if best is None or abs(c) > best[0]:
            best = (abs(c), float(T0), (np.angle(c) / (2 * np.pi)) % 1 * T0)
    return best[1], best[2]


def _slot_utilization(perc_times, t0, T, dur, tol=0.04):
    """槽利用率：网格槽位中有打击 onset 的比例（方案拍板的倍频裁决依据）。"""
    if len(perc_times) == 0:
        return 0.0
    grid = np.arange(t0 % T, max(dur, T), T)
    if len(grid) == 0:
        return 0.0
    hit = 0
    for g in grid:
        if np.any(np.abs(perc_times - g) < tol):
            hit += 1
    return hit / len(grid)


def _resolve_grid(pt, perc_times, dur):
    """完整求解链。返回 best dict（含 octave_candidates 审计）。"""
    T_init, t0_init = _circular_init(pt)
    _t, _p, _r, _s = _lsq_grid(pt, T_init, t0_init)

    family = []
    for name, Tf in (("half", _t / 2), ("base", _t), ("double", _t * 2)):
        if not (0.24 <= Tf <= 1.2):
            continue
        ti, pi = _circular_init(pt, Tf * 0.9, Tf * 1.1)  # 每档窄带重定初值
        T, t0, res, sup = _lsq_grid(pt, ti, pi)
        c = {"mult": name, "T": T, "t0": t0 % T, "residual_ms": res,
             "support": sup,
             "util": _slot_utilization(perc_times, t0 % T, T, dur)}
        c["pass15"] = res <= GRID_RESIDUAL_TOLERANCE_MS
        c["usable"] = res <= GRID_USABLE_MS
        # 复合分：残差/支撑率 —— 残差只算保留子集，支撑率不同时不可直接比
        c["score"] = res / max(sup, 0.15)
        family.append(c)

    # 裁决：可用+支撑达标的候选里取复合分最优；同分取更细（方案倍频裁决口径）
    ok = [c for c in family if c["usable"] and c["support"] >= 0.55]
    pool = ok if ok else family
    pass15 = [c for c in pool if c["pass15"]]
    cand_pool = pass15 if pass15 else pool
    best = min(cand_pool, key=lambda c: (round(c["score"], 1), c["T"]))
    best["octave_candidates"] = [
        {k: (round(v, 4) if isinstance(v, float) else v) for k, v in c.items()}
        for c in family]
    return best


# ---------- 鼓点三分类 ----------

def _classify_hits(y_perc, sr, hit_times):
    """对打击分量的每个 onset 按频段占比三分类。"""
    import librosa
    if len(hit_times) == 0:
        return {"kick": [], "snare": [], "hihat": []}
    S = np.abs(librosa.stft(y_perc, n_fft=2048, hop_length=512)) ** 2
    freqs = librosa.fft_frequencies(sr=sr, n_fft=2048)

    def band(lo, hi):
        idx = (freqs >= lo) & (freqs < hi)
        return S[idx, :].sum(axis=0)

    e_kick, e_snare, e_hihat = band(40, 160), band(200, 2000), band(6000, 14000)
    total = e_kick + e_snare + e_hihat + 1e-9
    e_kick, e_snare, e_hihat = e_kick / total, e_snare / total, e_hihat / total

    out = {"kick": [], "snare": [], "hihat": []}
    for t in hit_times:
        f = int(np.clip(t * sr / 512, 0, e_kick.shape[0] - 1))
        lo, mid, hi = e_kick[f], e_snare[f], e_hihat[f]
        if hi > 0.4 and hi > lo * 1.5:
            out["hihat"].append(round(float(t), 3))
        elif lo > 0.4:
            out["kick"].append(round(float(t), 3))
        else:
            out["snare"].append(round(float(t), 3))
    return out


# ---------- RMS 与段落 ----------

def _rms_sections(y, sr, duration):
    """RMS 能量曲线（~10Hz 降采样）+ 三档能量粗分段。"""
    import librosa
    rms = librosa.feature.rms(y=y, frame_length=2048, hop_length=2205)[0]
    rms_t_np = np.arange(len(rms)) * 2205 / sr
    rms = rms / (rms.max() + 1e-9)
    step = max(1, len(rms) // max(int(duration * 10), 1))
    rms_v = [round(float(v), 4) for v in rms[::step]]
    rms_t = [round(float(t), 3) for t in rms_t_np[::step]]

    sm = np.convolve(rms, np.ones(30) / 30, mode="same")
    q1, q2 = np.quantile(sm, 0.33), np.quantile(sm, 0.66)
    levels = np.digitize(sm, [q1, q2])  # 0 低 1 中 2 高
    sections = []
    start, cur = 0, int(levels[0])
    for i in range(1, len(levels)):
        if levels[i] != cur:
            sections.append({"start": round(float(rms_t_np[start]), 2),
                             "end": round(float(rms_t_np[i]), 2), "level": int(cur)})
            start, cur = i, int(levels[i])
    sections.append({"start": round(float(rms_t_np[start]), 2),
                     "end": round(duration, 2), "level": int(cur)})
    sections = [s for s in sections if s["end"] - s["start"] >= 1.0] or \
               [{"start": 0.0, "end": round(duration, 2), "level": 1}]
    return {"t": rms_t, "v": rms_v}, sections


# ---------- 对外主入口 ----------

def analyze(path, sr=SR):
    """分析一首曲子 → beat_data dict（不落盘）。"""
    import librosa
    y, sr = librosa.load(path, sr=sr, mono=True)
    duration = float(len(y) / sr)

    env, env_t, pt = _env_peaks(y, sr)

    # 打击分量与打击 onset（75 分位阈值防过度检测）
    y_harm, y_perc = librosa.effects.hpss(y)
    perc_env = librosa.onset.onset_strength(y=y_perc, sr=sr, hop_length=HOP, aggregate=np.median)
    perc_times = librosa.onset.onset_detect(
        onset_envelope=perc_env, sr=sr, hop_length=HOP, units="time",
        backtrack=False, delta=float(np.percentile(perc_env, 75)))
    perc_times = np.asarray(perc_times, dtype=float)

    grid = _resolve_grid(pt, perc_times, duration)
    hits = _classify_hits(y_perc, sr, perc_times)
    rms, sections = _rms_sections(y, sr, duration)

    data = {
        "file": os.path.basename(path),
        "duration": round(duration, 3),
        "bpm": round(60.0 / grid["T"], 2),
        "t0": round(grid["t0"], 4),
        "beat_interval": round(grid["T"], 4),
        "residual_ms": round(grid["residual_ms"], 2),
        "grid_pass": bool(grid["pass15"]),
        "grid_usable": bool(grid["usable"]),
        "grid_confidence": round(grid["util"], 3),
        "grid_support": round(grid["support"], 3),
        "octave_choice": grid["mult"],
        "beats": [round(float(t), 3) for t in
                  np.arange(grid["t0"], duration, grid["T"])],
        "hits": hits,
        "rms": rms,
        "sections": sections,
        "meta": {
            "generated_at": datetime.datetime.now().isoformat(timespec="seconds"),
            "librosa_version": librosa.__version__,
            "sr": sr,
            "grid_residual_tolerance_ms": GRID_RESIDUAL_TOLERANCE_MS,
            "grid_usable_ms": GRID_USABLE_MS,
            "peak_times_used": int(len(pt)),
        },
    }
    return data


def cache_path(path):
    """缓存落音频同目录：<stem>.beat_data.json。"""
    base, _ = os.path.splitext(path)
    return base + ".beat_data.json"


def analyze_and_cache(path, force=False):
    """分析+落缓存；已有缓存且非 force 则跳过。返回 (data, cache_file, skipped)。"""
    cf = cache_path(path)
    if os.path.exists(cf) and not force:
        with open(cf, encoding="utf-8") as f:
            return json.load(f), cf, True
    data = analyze(path)
    with open(cf, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    return data, cf, False


def scan(bgm_dir=BGM_DIR, force=False):
    """扫目录全部 mp3。返回 [data...]。"""
    out = []
    if not os.path.isdir(bgm_dir):
        return out
    for name in sorted(os.listdir(bgm_dir)):
        if name.lower().endswith(".mp3"):
            data, _, skipped = analyze_and_cache(os.path.join(bgm_dir, name), force)
            data["_cache"] = os.path.splitext(name)[0] + ".beat_data.json"
            data["_skipped"] = skipped
            out.append(data)
    return out


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    flags = {a for a in sys.argv[1:] if a.startswith("--")}
    force = "--force" in flags
    show_kicks = "--kicks" in flags

    if "--scan" in flags or not args:
        results = scan(force=force)
        print(f"扫描 {BGM_DIR}：{len(results)} 首")
        for d in results:
            tag = "✓达标" if d["grid_pass"] else ("●可用" if d["grid_usable"] else "✗不可信")
            print(f"  [{tag}] {d['file']}  bpm={d['bpm']}({d['octave_choice']})  T={d['beat_interval']}s  "
                  f"残差={d['residual_ms']}ms  支撑率={d['grid_support']}  槽利用率={d['grid_confidence']}")
            h = d["hits"]
            print(f"        kick={len(h['kick'])} snare={len(h['snare'])} "
                  f"hihat={len(h['hihat'])}  段落={len(d['sections'])}")
        sys.exit(0)

    path = args[0]
    data, cf, skipped = analyze_and_cache(path, force)
    print(f"文件: {data['file']}  时长: {data['duration']}s  缓存: {cf}")
    print(f"BPM: {data['bpm']} ({data['octave_choice']})  拍距T: {data['beat_interval']}s  "
          f"相位t0: {data['t0']}s")
    print(f"网格残差: {data['residual_ms']}ms  "
          f"({'✓达标(≤15ms)' if data['grid_pass'] else ('●可用(≤50ms)' if data['grid_usable'] else '✗不可信')})  "
          f"支撑率: {data['grid_support']}  槽利用率: {data['grid_confidence']}")
    h = data["hits"]
    print(f"鼓点: kick={len(h['kick'])}  snare={len(h['snare'])}  hihat={len(h['hihat'])}")
    print(f"段落: {len(data['sections'])} 段")
    if show_kicks:
        print("kick 落点:", h["kick"][:40])
        print("snare 落点:", h["snare"][:40])
        print("hihat 落点:", h["hihat"][:40])
