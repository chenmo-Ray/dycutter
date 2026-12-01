"""
design/roughcut.py —— 粗剪：把「说错重来」的那几秒从源素材里剔掉

为什么有这个文件（2026-11-25）：
  他问「按落剪现有的逻辑，拍口播是不是必须一稿过、不能出错」。
  答案是不需要 —— 但前提是先做这一步粗剪。不做，就只有整条重录一条路。

  底层能力其实早就有了：design/cutlist.py 能吃任意 in/out 的区间列表，
  拼出剪定版代理（cut_proxy.mp4）和它自己的时间坐标。缺的只是「谁来给区间」。

  口播的重来信号非常统一：**一段长停顿 + 重新开口**。
  所以不搞波形界面也能先跑：用 ffmpeg silencedetect 把长停顿找出来当候选，
  人只需要说「第 2、4 个停顿是重来，删掉」。

用法：
    python -m design.roughcut 素材.mp4 --scan
        只扫描，列出所有 ≥0.6s 的停顿（候选重来点），不动任何文件

    python -m design.roughcut 素材.mp4 --drop 2,4 -o _tasks/task_xxx
        删掉第 2、4 个停顿区间，生成剪定版代理 + cut.json 到指定目录

    python -m design.roughcut 素材.mp4 --keep 0-12.5,13.2-40.0 -o 目录
        显式给保留区间（跳过自动扫描，直接按你划的来）

为什么不删「说话」只删「停顿」：
  删掉停顿 = 跳剪，画面在切口处会轻微一跳，这正是口播的标准手感；
  而说话内容一句不动，所以不会出现「字幕和嘴对不上」—— 那是删错区间才会有的后果。
"""

import json
import os
import re
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

# 默认参数是从口播素材的实际情况反推的，不是拍的：
#   -30dB：正常说话的底噪在 -45 以下，口误后的叹气/环境声也能被算作「非静音」，
#          所以门槛不能太高，否则一段沉默里夹一声吸气就断成两段。
#   0.6s：句子之间换气的停顿通常 0.2-0.4s，超过 0.6s 基本就是「重来前的沉默」。
#          这个值宁大勿小 —— 漏掉一个重来点只是少删一段，误删一段换气会让语气变赶。
DEFAULT_NOISE_DB = -30.0
DEFAULT_MIN_SIL = 0.6


def _log(m: str):
    print(f"[{time.strftime('%H:%M:%S')}] {m}", flush=True)


def probe_duration(path: str) -> float:
    r = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "csv=p=0", path], capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except ValueError:
        raise RuntimeError(f"读不到时长，文件可能不是视频/音频：{path}")


def has_audio(path: str) -> bool:
    r = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "a:0",
         "-show_entries", "stream=codec_type", "-of", "csv=p=0", path],
        capture_output=True, text=True)
    return "audio" in (r.stdout or "")


def scan_pauses(src: str, noise_db: float = DEFAULT_NOISE_DB,
                min_sil: float = DEFAULT_MIN_SIL) -> list:
    """扫出所有长停顿。返回 [{i, start, end, dur}]，i 从 1 开始（给人念的序号）。"""
    if not has_audio(src):
        raise RuntimeError("这个文件没有音轨，扫不出停顿。先确认素材带声音。")

    cmd = ["ffmpeg", "-hide_banner", "-nostats", "-i", src,
           "-af", f"silencedetect=noise={noise_db}dB:d={min_sil}",
           "-f", "null", "-"]
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                       errors="replace")
    out = (r.stderr or "") + (r.stdout or "")

    starts = [float(m) for m in re.findall(r"silence_start:\s*(-?[\d.]+)", out)]
    ends = [float(m) for m in re.findall(r"silence_end:\s*(-?[\d.]+)", out)]
    total = probe_duration(src)

    pauses = []
    for k, s in enumerate(starts):
        e = ends[k] if k < len(ends) else total
        s = max(0.0, s)
        e = min(total, e)
        if e - s <= 0.05:
            continue
        pauses.append({"i": len(pauses) + 1,
                       "start": round(s, 3), "end": round(e, 3),
                       "dur": round(e - s, 3)})
    return pauses


def _complement(total: float, drops: list, pad: float = 0.12,
                min_keep: float = 0.35) -> list:
    """把「要删的静音区间」翻成「要保留的区间」。

    pad：删的时候往里多切一点。静音区间的两端其实已经没字了，
         但检测有几十毫秒误差，不往里咬一点会切掉字尾（听众听得出「半口气」）。
    """
    cuts, cur = [], 0.0
    for d in sorted(drops, key=lambda x: x["start"]):
        end_keep = max(cur, d["start"] + pad)
        if end_keep - cur >= min_keep:
            cuts.append((cur, end_keep))
        cur = max(cur, d["end"] - pad)
    if total - cur >= min_keep:
        cuts.append((cur, total))
    return cuts


def parse_ranges(text: str) -> list:
    """'0-12.5,13.2-40' → [(0,12.5),(13.2,40)]"""
    out = []
    for part in str(text).replace("，", ",").split(","):
        part = part.strip()
        if not part:
            continue
        if "-" not in part:
            raise SystemExit(f"区间写成 a-b 的形式，收到的是：{part}")
        a, b = part.split("-", 1)
        a, b = float(a), float(b)
        if b <= a:
            raise SystemExit(f"区间 {part} 的结尾不大于开头")
        out.append((a, b))
    return out


def build(src: str, keeps: list, out_dir: str, fps: int = 30) -> dict:
    """按保留区间出剪定版。复用 cutlist 的滤镜链，不另写一套编码逻辑。"""
    from design import cutlist

    os.makedirs(out_dir, exist_ok=True)
    cuts_path = os.path.join(out_dir, "cuts_rough.json")
    cuts = [{"i": k, "in": round(a, 4), "out": round(b, 4)}
            for k, (a, b) in enumerate(keeps)]
    with open(cuts_path, "w", encoding="utf-8") as f:
        json.dump({"source": os.path.abspath(src), "cuts": cuts}, f,
                  ensure_ascii=False, indent=1)

    _log(f"保留 {len(cuts)} 段 / 共 {sum(b - a for a, b in keeps):.2f}s → {out_dir}")
    return cutlist.build(src, cuts_path, out_dir, fps=fps)


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(
        description="粗剪：删掉说错重来的那几秒，出剪定版代理")
    ap.add_argument("src", help="原始素材（一条拍下来的整段）")
    ap.add_argument("--scan", action="store_true", help="只扫描停顿，不动文件")
    ap.add_argument("--drop", default="", help="删掉第几个停顿，逗号分隔：2,4,7")
    ap.add_argument("--keep", default="", help="显式保留区间：0-12.5,13.2-40")
    ap.add_argument("-o", "--out-dir", default="", help="输出目录（一般是任务目录）")
    ap.add_argument("--noise", type=float, default=DEFAULT_NOISE_DB,
                    help=f"静音门槛 dB（默认 {DEFAULT_NOISE_DB}）")
    ap.add_argument("--min-sil", type=float, default=DEFAULT_MIN_SIL,
                    help=f"多长的停顿才算候选（默认 {DEFAULT_MIN_SIL}s）")
    ap.add_argument("--pad", type=float, default=0.12,
                    help="删停顿的时候往里多切多少秒，防止切掉字尾（默认 0.12）")
    a = ap.parse_args(argv)

    total = probe_duration(a.src)
    _log(f"源：{a.src}  时长 {total:.2f}s")

    if a.keep:
        keeps = parse_ranges(a.keep)
        if not a.out_dir:
            raise SystemExit("用 --keep 时必须给 -o 输出目录")
        r = build(a.src, keeps, a.out_dir)
        print(json.dumps({k: r[k] for k in ("proxy", "total", "real_duration", "drift")},
                         ensure_ascii=False))
        return 0

    pauses = scan_pauses(a.src, a.noise, a.min_sil)
    if not pauses:
        _log(f"没扫到 ≥{a.min_sil}s 的停顿。素材很连贯，或者门槛太高"
             f"（试试 --min-sil 0.4 / --noise -35）")
        return 0

    print()
    print(f"  找到 {len(pauses)} 处 ≥{a.min_sil}s 的停顿 —— 通常就是「说错了，重来」的位置：")
    print(f"  {'#':>3}  {'开始':>9}  {'结束':>9}  {'时长':>6}   位置")
    for p in pauses:
        mark = "开头" if p["start"] < 0.3 else ("结尾" if p["end"] > total - 0.3 else "")
        print(f"  {p['i']:>3}  {p['start']:>9.2f}  {p['end']:>9.2f}  "
              f"{p['dur']:>5.2f}s   {mark}")
    print()

    if a.scan or not a.drop:
        print("  下一步：看清楚哪几处是重来，然后")
        print(f"    python -m design.roughcut \"{a.src}\" --drop 2,4 -o <任务目录>")
        return 0

    ids = [int(x) for x in str(a.drop).replace("，", ",").split(",") if x.strip()]
    chosen = [p for p in pauses if p["i"] in ids]
    miss = [i for i in ids if i not in [p["i"] for p in pauses]]
    if miss:
        raise SystemExit(f"没有第 {miss} 个停顿（一共 {len(pauses)} 个）")
    if not chosen:
        raise SystemExit("没选任何要删的停顿")

    if not a.out_dir:
        raise SystemExit("用 --drop 时必须给 -o 输出目录")

    keeps = _complement(total, chosen, pad=a.pad)
    removed = sum(p["dur"] for p in chosen)
    _log(f"删掉 {len(chosen)} 处停顿 / 共 {removed:.2f}s → "
         f"成片预计 {total - removed:.2f}s")
    r = build(a.src, keeps, a.out_dir)
    print(json.dumps({k: r[k] for k in ("proxy", "total", "real_duration", "drift")},
                     ensure_ascii=False))
    print("  剪定版已出。接着跑摄取（抠像/人像曲线）和 M3 编排，")
    print("  微调在对话里说改哪里：总调度改完重新渲染（剪映导出已砍，2026-12-01）。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
