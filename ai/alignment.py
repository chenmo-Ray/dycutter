# -*- coding: utf-8 -*-
"""ai/alignment.py —— 声画对位率主判据（S9 闸门换血，2026-12-01）。

方案 8.16 B 项 / 9.3 S9：**声画对位率（关键事件 vs 词时间戳 ±0.3s）是新主判据**；
旧指标（fast_ratio 等）全部降为否决项，"设计目标"身份废除——
**指标只用来否决，不用来设计**（2026-11-29 频闪扫光事故宪法）。

测什么（编排模式 resolved 在场才有主判据）：
  画面侧  切镜事件：10fps 抽帧 → 帧差分变化率 → 大峰=切镜时刻，
          与 resolved 镜窗边界（t_in/t_out）±0.3s 配对。
          切镜是编排表承诺的硬事件、帧差最大最好测——它是"画面真的
          在承诺的时刻换了"的机械证据。
  声音侧  SFX 回测：成片音轨能量窗检测，SFX 事件（编译 t_hit）±0.5s 内
          找能量突起，命中窗 ±0.1s（30fps 下 3 帧）——验证 mux adelay
          链没漂、SFX 真的钉在承诺拍上。
  镜内动作 组件动效幅度小，10fps 帧差分测不准——**不冒充能测**，
          交给 VLM 逐镜自检（方案 VLM 位置②③）。method 字段如实标注
          每侧用的方法和覆盖的事件类别。

对位率 rate = 命中事件数 / 期望事件数。阈值 ≥ALIGN_PASS 起步（验收校准）。
"""
import json
import os
import subprocess

import numpy as np

from ai import pagegen as PG

ALIGN_PASS = 0.75        # 主判据合格线（低于 = 重排级失败）
MATCH_SEC = 0.3          # 画面事件匹配窗（方案口径 ±0.3s）
SFX_MATCH_SEC = 0.1      # SFX 回测命中窗（30fps 下 3 帧）
PROBE_FPS = 10           # 画面探针帧率（±0.1s 精度，够切镜事件用）


def _events(resolved):
    """resolved → 期望事件清单 [{kind, t, desc}]。"""
    evs = []
    shots = [s for s in resolved.get("shots") or []
             if s.get("t_in") is not None]
    for k, sh in enumerate(shots):
        last = (k == len(shots) - 1)
        evs.append({"kind": "cut_in", "t": round(sh["t_in"], 3),
                    "desc": "镜%s 开场" % sh.get("no")})
        if not last and sh.get("t_out") is not None:
            evs.append({"kind": "cut_out", "t": round(sh["t_out"], 3),
                        "desc": "镜%s 收尾" % sh.get("no")})
        for a in sh.get("actions") or []:
            sx = a.get("sfx")
            if sx and sx.get("t_hit") is not None:
                evs.append({"kind": "sfx", "t": round(sx["t_hit"], 3),
                            "stype": sx.get("type"),
                            "desc": "SFX %s" % sx.get("type")})
    return evs


def _frames_diff(mp4, fps=PROBE_FPS):
    """抽帧 → 相邻帧差分变化率曲线 (times, diffs)。灰度 64x36 下采样。"""
    W, H = 64, 36
    cmd = ["ffmpeg", "-v", "error", "-i", mp4,
           "-vf", "fps=%d,scale=%d:%d,format=gray" % (fps, W, H),
           "-f", "rawvideo", "-"]
    raw = subprocess.run(cmd, capture_output=True).stdout
    n = len(raw) // (W * H)
    if n < 4:
        return None, None
    fr = np.frombuffer(raw[: n * W * H], dtype=np.uint8).reshape(n, H, W)
    fr = fr.astype(np.float32) / 255.0
    d = np.abs(np.diff(fr, axis=0)).mean(axis=(1, 2))   # 每对相邻帧的平均差
    t = (np.arange(1, n) + 0.5) / fps                    # 帧对中点时刻
    return t, d


def _peaks(t, d, min_gap=0.35):
    """变化率曲线 → 切镜候选峰时刻。自适应阈：median + 3×MAD。"""
    med = float(np.median(d))
    mad = float(np.median(np.abs(d - med))) or 1e-6
    thr = med + 3 * mad
    cand = []
    for i in range(1, len(d) - 1):
        if d[i] >= thr and d[i] >= d[i - 1] and d[i] >= d[i + 1]:
            if not cand or t[i] - cand[-1] >= min_gap:
                cand.append(round(float(t[i]), 3))
    return cand


def _audio_rms(mp4, sr=48000):
    """成片音轨 → (times, rms) 20ms 滑窗能量曲线。"""
    cmd = ["ffmpeg", "-v", "error", "-i", mp4, "-vn",
           "-f", "f32le", "-ac", "1", "-ar", str(sr), "-"]
    raw = subprocess.run(cmd, capture_output=True).stdout
    x = np.frombuffer(raw, dtype=np.float32)
    if len(x) < sr // 10:
        return None, None
    win = sr // 50                                       # 20ms
    n = len(x) // win
    rms = np.sqrt((x[: n * win].reshape(n, win) ** 2).mean(axis=1))
    t = (np.arange(n) + 0.5) * win / sr
    return t, rms


def _sfx_hit(t_a, rms, t_expect):
    """SFX 回测：t_expect±0.1s 窗内能量是否相对两侧邻域显著抬升。

    不取窗内 argmax——tick 类小脉冲叠在 BGM 上时，argmax 常被窗里
    其他鼓点抢走（实测 5.19 峰抢了 5.375 的 tick）。改判据：承诺时刻
    的能量 > 邻域基线 1.3× 即算命中（SFX 在场就有抬升，不管别的鼓多响）。
    返回 (t_peak, verdict)；verdict: hit / miss / weak。"""
    ci = np.searchsorted(t_a, t_expect - SFX_MATCH_SEC)
    cj = np.searchsorted(t_a, t_expect + SFX_MATCH_SEC)
    bi = np.searchsorted(t_a, t_expect - 0.5)
    bj = np.searchsorted(t_a, t_expect + 0.5)
    if cj - ci < 2 or bj - bi < 6:
        return None, "窗太短"
    core = rms[ci:cj]
    # 邻域基线：±0.1~0.5s 环带（排除 core 自身）
    ring = np.concatenate([rms[bi:ci], rms[cj:bj]])
    base = float(np.median(ring)) or 1e-6
    peak_i = ci + int(np.argmax(core))
    if float(core.max()) >= base * 1.3:
        return float(t_a[peak_i]), "hit"
    if float(core.max()) >= base * 1.1:
        return float(t_a[peak_i]), "weak"   # 有抬升但不显著——可能被 BGM 盖住
    return float(t_a[peak_i]), "miss"


def measure(proj, mp4):
    """主判据测量。返回 {ok, rate, n_expect, n_hit, events, method}。

    resolved 不在（非编排模式/旧任务）→ ok=False + reason，调用方
    如实跳过主判据（不是失败，是判据不适用）。"""
    resolved = PG.load_resolved(proj)
    if resolved is None:
        return {"ok": False, "reason": "编排编译表不在场（非编排模式），主判据不适用"}
    if not os.path.isfile(mp4):
        return {"ok": False, "reason": "成片文件不存在"}

    evs = _events(resolved)
    if not evs:
        return {"ok": False, "reason": "编排表没有任何可测事件"}

    t_f, d_f = _frames_diff(mp4)
    t_a, rms = _audio_rms(mp4)
    peaks = _peaks(t_f, d_f) if t_f is not None else []

    # 片头边界：cut_in ≤ 0.3s 的镜 1 开场没有"前参照帧"，帧差分天生测不到
    # ——跳测并从期望集剔除（不冒充能测）。
    evs = [e for e in evs if not (e["kind"] == "cut_in" and e["t"] <= 0.3)]

    n_hit, n_warn = 0, 0
    detail = []
    for e in evs:
        if e["kind"] in ("cut_in", "cut_out"):
            near = [p for p in peaks if abs(p - e["t"]) <= MATCH_SEC]
            got = min(near, key=lambda p: abs(p - e["t"])) if near else None
            hit = got is not None
            detail.append({**e, "t_got": got, "dt": (round(got - e["t"], 3)
                          if got is not None else None), "hit": hit})
            n_hit += 1 if hit else 0
        elif e["kind"] == "sfx":
            if t_a is None:
                detail.append({**e, "t_got": None, "hit": False,
                               "verdict": "no_audio", "note": "成片无音轨"})
                continue
            got, verdict = _sfx_hit(t_a, rms, e["t"])
            # SFX miss 不扣主对位率：adelay 链是确定性映射（编译秒→毫秒），
            # miss 多半是小脉冲被 BGM 盖住（weak）——记警示；只有 ≥2 个
            # SFX 同向偏移 >0.15s 才升级为系统性漂移（drift），那时才扣。
            hit = verdict == "hit"
            n_warn += 0 if hit else 1
            n_hit += 1 if hit else 0
            detail.append({**e, "t_got": round(got, 3) if got is not None else None,
                           "dt": (round(got - e["t"], 3) if got is not None else None),
                           "hit": hit, "verdict": verdict})
    # 漂移判定（组合证据）：SFX hard miss ≥2 **且** 画面切镜全命中
    # → 画面证明渲染端没漂，声音全丢只能是混音链漂了。
    # 只看偏移方向不可靠：hard miss 时 t_got 是窗内 argmax，峰位不定。
    n_sfx_hard_miss = sum(1 for d in detail
                          if d["kind"] == "sfx" and d.get("verdict") == "miss")
    n_cut = sum(1 for d in detail if d["kind"] in ("cut_in", "cut_out"))
    n_cut_hit = sum(1 for d in detail
                    if d["kind"] in ("cut_in", "cut_out") and d["hit"])
    drift = n_sfx_hard_miss >= 2 and n_cut_hit == n_cut

    # ── 口径定案（2026-12-01 实测校准）──
    # SFX 能量回测在人声密集区会"假命中"：SFX 偏移 0.6s 后落进口播字，
    # 字的能量突起冒充 SFX（实测 kick/tick 假 hit、whoosh 正确 miss）。
    # SFX 和人声都是宽带能量，机械分不开——**不冒充能测**。
    # 主判据 = 画面切镜对位率（唯一独立机械证据）；SFX 回测降为纯警示
    # （hit 记"钉拍验证通过"，hard miss ≥2 且画面全中 → drift 提示）；
    # SFX 时刻正确性的真正保障 = 编译锚点闸（±0.05s，S5 已有）+ mux 确定性。
    cut_evs = [d for d in detail if d["kind"] in ("cut_in", "cut_out")]
    n_expect = len(cut_evs)
    n_hit_c = sum(1 for d in cut_evs if d["hit"])
    rate = n_hit_c / n_expect if n_expect else 0.0
    n_sfx_hard_miss = sum(1 for d in detail
                          if d["kind"] == "sfx" and d.get("verdict") == "miss")
    n_cut_hit = sum(1 for d in cut_evs if d["hit"])
    drift = n_sfx_hard_miss >= 2 and n_cut_hit == n_expect
    miss_main = [e for e in detail
                 if e["kind"] in ("cut_in", "cut_out") and not e["hit"]]
    return {"ok": True, "rate": round(rate, 3), "n_expect": n_expect,
            "n_hit": n_hit_c, "pass": rate >= ALIGN_PASS and not drift,
            "drift": drift,
            "sfx_warn": n_warn,
            "events": detail,
            "method": ("主判据=10fps 帧差分切镜对位±0.3s（唯一独立机械证据）；"
                       "SFX 能量回测只作警示（人声区会假命中，不冒充主判据）；"
                       "SFX 时刻真值保障=编译锚点闸±0.05s+mux 确定性；"
                       "镜内组件动效由 VLM 自检覆盖"),
            "misses": [{k: e.get(k) for k in ("kind", "t", "desc", "note")}
                       for e in miss_main]}


def text(m):
    """对位率报告的一行人话（进流水日志）。"""
    if not m.get("ok"):
        return "声画对位率未测：%s" % m.get("reason")
    s = "声画对位率 %.0f%%（%d/%d，合格线 %.0f%%）" % (
        m["rate"] * 100, m["n_hit"], m["n_expect"], ALIGN_PASS * 100)
    if m.get("drift"):
        s += "；⚠SFX 系统性漂移（同向偏移）"
    elif m.get("sfx_warn"):
        s += "；SFX 回测 %d 声特征弱（疑被 BGM 盖住，仅提示）" % m["sfx_warn"]
    bad = m.get("misses") or []
    if bad:
        s += "；未对上：" + "、".join(
            "%s@%.2fs(%s)" % (b["kind"], b["t"], b.get("desc") or "")
            for b in bad[:4])
    return s
