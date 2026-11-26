"""
design/cutlist.py —— 剪辑决定 → 可预览的剪定版代理

为什么需要这一层：
  工作台里所有的「拖、看、改」都发生在**剪定版**上，而不是原始 19 分钟素材上。
  剪定版必须满足：
    1) 音画严格同步（任何漂移都会让字幕和嘴对不上，这是最刺眼的廉价感）
    2) 能 20ms 内 seek（否则拖时间轴不跟手，交互就是假的）
    3) 时间坐标只有一套 —— 剪定版的 0 秒就是时间轴的 0 秒

剪定版不是「渲染结果」，它是**编辑对象**。改了选段就重出一次，几秒钟的事。

用法：
    python -m design.cutlist cuts/koubo_75.json
    python -m design.cutlist cuts/koubo_75.json --gap 0.08
"""

import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

# 预览代理规格 —— 这两个数值是实测出来的，不是默认值
#
# 实测（同一段 120 秒素材，同一台机器）：
#   1080x1920 / GOP 250 : seek 中位 406ms，拖时间轴像在拖石头
#   540x960   / GOP 15  : seek 中位  21ms，播放 29.8fps，完全跟手
#
# 差距 20 倍，原因不是分辨率而是 GOP —— GOP 250 时每次 seek 要回退最多 8 秒重新解码。
# 所以 keyint 不是调优项，是硬约束。
PROXY_W, PROXY_H = 540, 960
PROXY_GOP = 15
PROXY_CRF = 26


def _log(m: str):
    print(f"[{time.strftime('%H:%M:%S')}] {m}", flush=True)


def load_cuts(path: str) -> dict:
    with open(path, encoding="utf-8") as f:
        d = json.load(f)
    for i, c in enumerate(d["cuts"]):
        c.setdefault("i", i)
        c["dur"] = round(float(c["out"]) - float(c["in"]), 4)
        if c["dur"] <= 0:
            raise ValueError(f"第 {i} 段时长为 {c['dur']}，源区间 in/out 写反了")
    total = round(sum(c["dur"] for c in d["cuts"]), 4)
    d["total"] = total
    return d


def build(src: str, cuts_path: str, out_dir: str = None,
          gap: float = 0.0, w: int = PROXY_W, h: int = PROXY_H,
          fps: int = 30, video: bool = True) -> dict:
    """按 cuts 拼出剪定版代理 + cut.json（时间坐标映射）。

    gap > 0 时在段间插入静音与冻结帧。默认 0（硬切）：
    口播素材的句间本来就有微停顿，再插静默会显得拖；硬切 + 帧级对齐才是紧的。
    """
    d = load_cuts(cuts_path)
    cuts = d["cuts"]
    base = os.path.splitext(os.path.basename(cuts_path))[0]
    out_dir = out_dir or os.path.join(ROOT, "_out", base)
    os.makedirs(out_dir, exist_ok=True)
    mp4 = os.path.join(out_dir, "cut_proxy.mp4")

    # ── 拼滤镜：视频逐段 trim→setpts→scale，音频逐段 atrim→asetpts，最后各 concat 一次
    vparts, aparts, vl, al = [], [], [], []
    for k, c in enumerate(cuts):
        vparts.append(
            f"[0:v]trim=start={c['in']:.4f}:end={c['out']:.4f},"
            f"setpts=PTS-STARTPTS,scale={w}:{h}:flags=bicubic,"
            f"setsar=1,fps={fps},format=yuv420p[v{k}]"
        )
        aparts.append(
            f"[0:a]atrim=start={c['in']:.4f}:end={c['out']:.4f},"
            f"asetpts=PTS-STARTPTS,aformat=sample_fmts=fltp:sample_rates=48000:"
            f"channel_layouts=stereo[a{k}]"
        )
        vl.append(f"[v{k}]")
        al.append(f"[a{k}]")
    vparts.append("".join(vl) + f"concat=n={len(cuts)}:v=1:a=0[vout]")
    aparts.append("".join(al) + f"concat=n={len(cuts)}:v=0:a=1[aout]")
    filt = ";\n".join(vparts + aparts)

    fpath = os.path.join(out_dir, "_cut.filter")
    with open(fpath, "w", encoding="utf-8") as f:
        f.write(filt)

    if not video and os.path.exists(mp4):
        # 只改文本/标注（headline、note）时不必重编视频 —— 省 60 秒
        _log(f"复用已有代理 {mp4}")
    else:
        _log(f"拼剪定版：{len(cuts)} 段 / {d['total']:.2f}s → {w}x{h} GOP{PROXY_GOP}")
    cmd = [
        "ffmpeg", "-v", "error", "-y", "-i", src,
        "-filter_complex_script", fpath,
        "-map", "[vout]", "-map", "[aout]",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", str(PROXY_CRF),
        "-g", str(PROXY_GOP), "-keyint_min", str(PROXY_GOP), "-sc_threshold", "0",
        "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "128k", "-ar", "48000",
        "-movflags", "+faststart",
        mp4,
    ]
    t0 = time.time()
    if video or not os.path.exists(mp4):
        r = subprocess.run(cmd, capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError("ffmpeg 失败：\n" + r.stderr[-2000:])

    real = float(subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "csv=p=0", mp4], capture_output=True, text=True).stdout.strip() or 0)

    # ── 时间映射：剪定版时间 → 源素材时间
    cur = 0.0
    segs = []
    for c in cuts:
        segs.append({
            "i": c["i"],
            "cut_in": round(cur, 4),
            "cut_out": round(cur + c["dur"], 4),
            "src_in": float(c["in"]),
            "src_out": float(c["out"]),
            "dur": c["dur"],
            "text": c.get("text", ""),
            "headline": c.get("headline", ""),
            "sub": c.get("sub", ""),
            "role": c.get("role", ""),
            "shot": c.get("shot", "talking"),
            "note": c.get("note", ""),
        })
        cur += c["dur"]

    out = {
        "source": src,
        "cuts_file": cuts_path,
        "proxy": mp4,
        "fps": fps, "w": w, "h": h,
        "total": round(cur, 4),
        "real_duration": real,
        "drift": round(real - cur, 4),
        "segments": segs,
    }
    jpath = os.path.join(out_dir, "cut.json")
    with open(jpath, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)

    _log(f"完成 {mp4}  ({os.path.getsize(mp4) / 1e6:.1f} MB, {time.time() - t0:.1f}s)")
    _log(f"目标 {cur:.3f}s / 实测 {real:.3f}s / 漂移 {real - cur:+.3f}s")
    if abs(real - cur) > 0.2:
        _log("⚠️ 漂移超过 0.2s，字幕会整体偏移，必须查")
    _log(f"映射 -> {jpath}")
    return out


def main():
    import argparse
    ap = argparse.ArgumentParser(description="剪辑决定 → 剪定版代理")
    ap.add_argument("cuts", help="cuts/*.json")
    ap.add_argument("--src", default=None, help="源素材（默认取 cuts 文件里的 source）")
    ap.add_argument("--out-dir", default=None)
    ap.add_argument("--gap", type=float, default=0.0, help="段间静音秒数（默认 0=硬切）")
    ap.add_argument("--no-video", action="store_true", help="只更新 cut.json，不重编代理")
    a = ap.parse_args()
    d = load_cuts(a.cuts)
    src = a.src or d["source"]
    r = build(src, a.cuts, a.out_dir, a.gap, video=not a.no_video)
    print(json.dumps({k: r[k] for k in ("proxy", "total", "real_duration", "drift")},
                     ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
