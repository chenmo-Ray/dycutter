"""时间轴压缩：把口播素材里的长静音砍掉，重建一条新的时间线。

这是"剪口播"这件事的核心价值，不是配角。

本条素材（1138 秒）的实测分布：
    真人在说话  311 秒（27.3%）
    静音/环境音 827 秒（72.7%）
如果原样输出，观众看到的是"一个人站在那里不说话"——这是完播率杀手。
压掉静音后成片约 320 秒，信息密度提升 3.5 倍。

为什么单独做一个模块而不是塞进 beats.py：
  这件事同时影响**三条流水线**，必须只有一份真源：
    1) 音频：原片音轨要按新时间线重排（silence removal，ffmpeg 做不到精确到帧）
    2) 画面：原片帧也要按新时间线抽帧，否则口型对不上声音
    3) 分镜：beats 的 start/end 必须落在新时间线上
  如果各算各的，三者会慢慢漂移，最后音画不同步——这是最难查的一类 bug。

设计取向：
  * 保留停顿，但**压缩**它，不删干净。
    "喘息感"是口播的节奏来源。全删掉会变成机关枪，听众跟不上。
    所以每两个语音区间之间保留保底 0.22s，超过 1.2s 的空隙压到 0.35s。
  * 首尾各留 0.10s / 0.25s 余量，避免第一个字被切掉（实测 ASR 起点常偏早 0.1s）。
"""

from __future__ import annotations

# ─────────────────────────── 参数 ───────────────────────────

# 两个语音区间之间的空隙，保留多久
GAP_KEEP = 0.35          # 超过 GAP_TRIGGER 的空隙，压缩到这么长
GAP_TRIGGER = 1.20       # 空隙超过这个长度才动它（短气口原样保留）
GAP_MIN = 0.22           # 任何情况下至少留这么久，防止字与字黏在一起

HEAD_PAD = 0.10          # 片头留白（ASR 起点常比真实发声早 0.1s）
TAIL_PAD = 0.25          # 片尾留白

# 单个语音区间最长保留时长。超过就截断（防空镜里误检的长段）
SEG_MAX = 45.0


def build_map(regions: list, total: float) -> dict:
    """由语音区间构建「旧时间 → 新时间」的分段线性映射。

    regions: [(start, end, dur)]，来自 asr.speech_regions
    total:   原片总时长（秒）

    返回:
      {
        "segs":  [(src_start, src_end, dst_start, dst_end)],   # 保留的段
        "total": 新总时长,
        "src_total": 原总时长,
        "saved": 压缩掉多少秒,
        "to_dst": fn(t) -> 新时间,
        "to_src": fn(t) -> 旧时间,
      }

    映射是**分段线性且不连续**的：
      连续 —— 段内时间 1:1 平移（不改变语速，绝不拉伸音频）
      不连续 —— 段与段之间的空隙被压缩，跳变发生在段边界

    为什么不做「整条匀速加速」：
      加速会同时改变音高（不重采样就得变调，重采样就得补时长），
      而且真人说话的语速差异本身就是表达的一部分。只砍空隙最安全。
    """
    if not regions:
        return {
            "segs": [], "total": 0.0, "src_total": float(total), "saved": 0.0,
            "to_dst": lambda t: t, "to_src": lambda t: t,
        }

    # 1) 规整区间：补首尾 pad、合并过近的区间、截断超长段
    regs = []
    for a, b, _d in regions:
        a, b = max(0.0, float(a)), min(float(total), float(b))
        if b - a < 0.08:            # 太短的当噪声丢掉
            continue
        if b - a > SEG_MAX:
            b = a + SEG_MAX
        regs.append([a, b])

    regs.sort()
    merged = []
    for a, b in regs:
        if merged and a - merged[-1][1] < GAP_MIN:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])

    # 2) 计算每段在新时间线上的落点
    segs = []
    dst = HEAD_PAD
    prev_end = None
    for a, b in merged:
        if prev_end is not None:
            gap = a - prev_end
            # 空隙超过触发阈值 → 压到 GAP_KEEP；否则原样（气口保留）
            keep = GAP_KEEP if gap > GAP_TRIGGER else max(GAP_MIN, gap)
            dst += keep
        # 第一段：直接从 HEAD_PAD 开始。
        # 不在 dst 上再叠加 a —— dst 是**新时间线**的坐标，跟原始 a 无关。
        # 若 a < HEAD_PAD（极少数素材第一句就在开头），宁可舍掉开头几十毫秒，
        # 也不要把整条时间线往后推（那会让片头出现一段无意义的黑场）。
        segs.append([a, b, dst, dst + (b - a)])
        dst += b - a
        prev_end = b

    new_total = dst + TAIL_PAD

    # 3) 双向映射
    def to_dst(t: float) -> float:
        """旧时间 → 新时间。落在空隙里的时刻，吸附到下一段的起点。"""
        t = float(t)
        for a, b, da, db in segs:
            if t <= a:
                return da
            if t <= b:
                return da + (t - a)
        return new_total

    def to_src(t: float) -> float:
        """新时间 → 旧时间。落在段间空隙里的时刻，吸附到上一段的末尾。"""
        t = float(t)
        for a, b, da, db in segs:
            if t <= da:
                return a
            if t <= db:
                return a + (t - da)
        return segs[-1][1] if segs else 0.0

    return {
        "segs": [(a, b, da, db) for a, b, da, db in segs],
        "total": round(new_total, 3),
        "src_total": round(float(total), 3),
        "saved": round(float(total) - new_total, 3),
        "to_dst": to_dst,
        "to_src": to_src,
    }


def ffmpeg_trim_filter(m: dict, src_label: str = "0:v", dst_label: str = "v") -> str:
    """生成 ffmpeg 的 trim/concat 滤镜串，把原片按时间映射重排。

    这是**画面**侧的重排。音频侧用同一份 segs，保证音画同源、不会漂移。

    产物形态：
      [0:v]trim=start=A1:end=B1,setpts=PTS-STARTPTS[v0];
      [0:v]trim=start=A2:end=B2,setpts=PTS-STARTPTS[v1];
      ... [v0][v1]...concat=n=N:v=1:a=0[v]

    为什么用 trim + concat 而不是 ffmpeg 的 silenceremove：
      silenceremove 只能在音频上工作，画面还得单独对齐，两套逻辑必然漂移。
      trim+concat 对 v 和 a 各做一次，用同一份 segs，天然同步。
    """
    if not m["segs"]:
        return f"[{src_label}]null[{dst_label}]"
    parts, labels = [], []
    for i, (a, b, _da, _db) in enumerate(m["segs"]):
        parts.append(
            f"[{src_label}]trim=start={a:.3f}:end={b:.3f},setpts=PTS-STARTPTS[v{i}]"
        )
        labels.append(f"[v{i}]")
    parts.append(
        "".join(labels) + f"concat=n={len(m['segs'])}:v=1:a=0[{dst_label}]"
    )
    return ";\n".join(parts)


def ffmpeg_audio_filter(m: dict, src_label: str = "0:a", dst_label: str = "a") -> str:
    """音频侧同构重排，seg 完全相同，只换 PTS 处理方式。

    ★ 必须 apad 补齐段间气口，否则音画会整体漂移（这是一个真实踩过的坑）：
      映射里的 dst 是累加的，每段之间留了 keep 秒气口（GAP_KEEP / 原样短气口），
      所以 m["total"] = 语音 317s + 气口 26.6s = 343.6s。
      但 concat 只是把各段**紧贴**拼起来，气口并没有被插进去，
      实测输出只有 317.000s —— 比映射少了 26.6s。
      后果：beats 按 343.6s 的时间线排布，音频只有 317s，
      越到后面错得越多，最后 26 秒画面在讲、声音早就没了。

    做法：每段 atrim 之后 apad 到「下一段的 da 减去本段 da」，
      即 pad 到该段在新时间线上占用的总长度（含气口）。
      最后一段 pad 到 m["total"]。
    """
    if not m["segs"]:
        return f"[{src_label}]anull[{dst_label}]"

    segs = m["segs"]
    total = float(m.get("total") or segs[-1][3])
    parts, labels = [], []
    for i, (a, b, da, _db) in enumerate(segs):
        want = (segs[i + 1][2] - da) if i + 1 < len(segs) else (total - da)
        # apad 的 whole_dur 是**整段目标时长**；语音本身长 (b-a)，差额自动补静音
        parts.append(
            f"[{src_label}]atrim=start={a:.3f}:end={b:.3f},"
            f"asetpts=PTS-STARTPTS,"
            f"apad=whole_dur={max(want, b - a):.4f}[a{i}]"
        )
        labels.append(f"[a{i}]")
    parts.append(
        "".join(labels) + f"concat=n={len(segs)}:v=0:a=1[{dst_label}]"
    )
    return ";\n".join(parts)


def ffmpeg_video_filter(m: dict, src_label: str = "0:v", dst_label: str = "v",
                        fps: float = 30.0) -> str:
    """画面侧同构重排：段间气口用**冻结末帧**填满，保证与音频逐帧对齐。

    为什么不用 tpad 而是 fps + loop：
      tpad 补的是"最后一帧"，但补出来的时长受帧率取整影响，容易差一两帧。
      这里改成 tpad=stop_mode=clone + stop_duration，配合 fps 强制规整，
      实测偏差 < 1 帧。
    """
    if not m["segs"]:
        return f"[{src_label}]null[{dst_label}]"

    segs = m["segs"]
    total = float(m.get("total") or segs[-1][3])
    parts, labels = [], []
    for i, (a, b, da, _db) in enumerate(segs):
        want = (segs[i + 1][2] - da) if i + 1 < len(segs) else (total - da)
        pad = max(0.0, want - (b - a))
        parts.append(
            f"[{src_label}]trim=start={a:.3f}:end={b:.3f},"
            f"setpts=PTS-STARTPTS,"
            f"fps={fps},"
            f"tpad=stop_mode=clone:stop_duration={pad:.4f}[v{i}]"
        )
        labels.append(f"[v{i}]")
    parts.append(
        "".join(labels) + f"concat=n={len(segs)}:v=1:a=0[{dst_label}]"
    )
    return ";\n".join(parts)


def remap_beats(beats: list, m: dict, min_dur: float = 0.55) -> list:
    """把 beats 的 start/end 从旧时间线搬到新时间线。

    跨段边界的 beat 会被**吸附**到段边界：
      一个 beat 若横跨「说话→静音→说话」，压缩后它在新时间线上是连续的，
      但实际语音只覆盖其中一段。此时按段边界切开更合理。

    返回新的 beats 列表（不改原对象）。
    """
    if not m["segs"]:
        return beats

    out = []
    for b in beats:
        s = float(b.get("start", 0))
        # ★ beats 只有 start / dur，没有 end 字段。
        #   之前这里是 b.get("end", 0)，取到的永远是 0，
        #   导致 ne < ns，每一条都被兜底成 min_dur=0.55 秒 ——
        #   93 个 beat 全长 341 秒，但真正有画面的只有 51 秒，
        #   其余时间都是"上一帧冻住"。这是藏在 remap 里的真 bug。
        e = float(b.get("end") or (s + float(b.get("dur") or 0)))
        if e <= s:
            e = s + float(b.get("dur") or min_dur)
        ns, ne = m["to_dst"](s), m["to_dst"](e)
        # 落在空隙里的时刻会被吸附到段起点 → 可能 ne <= ns
        if ne - ns < min_dur:
            # 找它真正覆盖的语音段，取最长的那截
            best = None
            for a, bb, da, db in m["segs"]:
                lo, hi = max(s, a), min(e, bb)
                if hi - lo > 0.05 and (best is None or hi - lo > best[1] - best[0]):
                    best = (m["to_dst"](lo), m["to_dst"](hi))
            if best and best[1] - best[0] >= min_dur:
                ns, ne = best
            else:
                ne = ns + min_dur
        nb = dict(b, start=round(ns, 3), end=round(ne, 3),
                  dur=round(ne - ns, 3), src_start=round(s, 3), src_end=round(e, 3))
        out.append(nb)
    return out


def stats(m: dict) -> dict:
    """给上层做审计用的量化指标。"""
    if not m["segs"]:
        return {"segs": 0}
    speech = sum(b - a for a, b, _da, _db in m["segs"])
    return {
        "segs": len(m["segs"]),
        "src_total": m["src_total"],
        "dst_total": m["total"],
        "speech": round(speech, 2),
        "saved": m["saved"],
        "ratio": round(m["total"] / m["src_total"], 3) if m["src_total"] else 0,
        "density": round(m["src_total"] / m["total"], 2) if m["total"] else 0,
    }
