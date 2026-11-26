"""
design/track.py —— 人像裁切曲线（PIP 跟随）

为什么不用人脸检测：
  这条素材没有绿幕，背景里相框、木色贴纸、彩色玩具全是暖色，肤色判据误判率极高
  （实测 12 个时间点，质心在 x 轴上漂 34% 画幅、y 轴上漂 52%，比真实运动还大）。
  而且裁切框需要的是「头在哪、身子占多宽」，人脸框本身不够用。

实际用了什么：
  机位固定、人物穿纯黑上衣、背景是浅色墙面 —— 这是条口播素材的典型条件，
  用**暗部剪影**（luma 阈值 + 行/列剖面）就能稳定拿到头顶 y 与身体中心 x，
  代价极低（108x192 灰度，2256 帧几秒算完），且不引入任何模型依赖。

产出是**曲线**不是常量：口播时人会前倾、低头、换手势，头位纵向能差 1/5 画幅，
固定框一定会切脸。曲线同时落盘成 track.json，属于可编辑产物 —— 工作台里能看、能改。
"""

import json
import os
import subprocess
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))

# 低分辨率分析尺寸（源 540x960，缩 5 倍）
AW, AH = 108, 192
DARK_TH = 92          # 暗部阈值（0-255）。人物黑上衣 ≈ 20-60，浅墙 ≈ 190-240
MIN_ROW_FRAC = 0.055  # 某行暗像素占该行宽度超过此比例，才认为"有身子"
SMOOTH_WIN = 15       # 中值滤波窗口（帧），去抖动
EMA_A = 0.18          # 指数平滑，让曲线不随单帧噪声跳


def _log(m):
    print(f"[{time.strftime('%H:%M:%S')}] {m}", flush=True)


def decode_gray(video: str, w: int = AW, h: int = AH):
    p = subprocess.Popen(
        ["ffmpeg", "-v", "error", "-i", video,
         "-vf", f"scale={w}:{h}:flags=area,format=gray",
         "-f", "rawvideo", "-pix_fmt", "gray", "-"],
        stdout=subprocess.PIPE, bufsize=10**8)
    n = w * h
    frames = []
    while True:
        buf = p.stdout.read(n)
        if len(buf) < n:
            break
        frames.append(np.frombuffer(buf, np.uint8).reshape(h, w))
    p.wait()
    return np.stack(frames) if frames else np.zeros((0, h, w), np.uint8)


def _row_has_run(mask: np.ndarray, length: int) -> np.ndarray:
    """逐行判断「是否存在长度 ≥ length 的连续暗段」。

    mask: (H, W) bool。返回 (H,) bool。

    为什么不用「某行暗像素占比」：墙上那些黑色相框很窄（约占 10% 宽），
    占比判据会把它们算成"有人"，导致头顶 y 被拉到 0（实测就栽在这）。
    口播者的头/肩在横向上是一段连续的长暗段，相框是断开的短段 ——
    用「最长连续段」区分，比任何占比阈值都稳。
    """
    cs = np.cumsum(np.pad(mask.astype(np.int16), ((0, 0), (1, 0))), axis=1)
    # 起点 s 的窗口和 = cs[s+length] - cs[s]
    win = cs[:, length:] - cs[:, :-length]
    return (win >= length).any(axis=1)


def raw_metrics(frames: np.ndarray) -> dict:
    """逐帧提取原始指标：头顶 y、身体中心 x、暗部占比、底边 y。"""
    n, h, w = frames.shape
    run_len = max(9, int(w * 0.14))          # 连续暗段阈值 ≈ 14% 宽
    top = np.zeros(n, np.float32)
    cx = np.zeros(n, np.float32)
    bot = np.zeros(n, np.float32)
    frac = np.zeros(n, np.float32)

    for i in range(n):
        m = frames[i] < DARK_TH
        # 列方向先做一次水平闭运算，把衣服上的高光孔洞补上
        m = m | np.roll(m, 1, axis=1) | np.roll(m, -1, axis=1)
        rows_ok = _row_has_run(m, run_len)
        rows = np.nonzero(rows_ok)[0]
        # 只保留最长的连续行段 —— 人是一个整体，被桌面分开的下半截不算
        if len(rows) == 0:
            top[i], bot[i], cx[i], frac[i] = np.nan, np.nan, np.nan, 0.0
            continue
        splits = np.nonzero(np.diff(rows) > 3)[0]
        runs = np.split(rows, splits + 1)
        # 人脸是亮的（肤色），会把暗部切成「头发」和「上衣」两块。
        # 头顶必须取**最上面**那块（头发），不能取最大那块（上衣）——
        # 取最大块会让头顶 y 落在脖子甚至裤子上，实测能差出半屏。
        solid = [g for g in runs if len(g) >= 6]
        if not solid:
            top[i], bot[i], cx[i], frac[i] = np.nan, np.nan, np.nan, 0.0
            continue
        top[i] = solid[0][0]
        widest = max(solid, key=len)
        bot[i] = widest[-1]

        band = m[widest[0]: widest[0] + max(8, int(0.45 * (widest[-1] - widest[0])))]
        colprofile = band.mean(axis=0)
        cols = np.nonzero(colprofile > colprofile.max() * 0.35)[0]
        cx[i] = cols.mean() if len(cols) else w / 2
        frac[i] = m.mean()

    # 离群值：与中位数差太远的帧当作检测失败（墙面装饰、手势遮挡等）
    for name, arr, lim in (("top", top, 0.30), ("cx", cx, 0.35), ("bot", bot, 0.30)):
        med = np.nanmedian(arr)
        bad = (~np.isnan(arr)) & (np.abs(arr - med) > lim * (h if name != "cx" else w))
        arr[bad] = np.nan

    # 填补 NaN（首尾或极暗帧）
    for arr in (top, cx, bot):
        bad = np.isnan(arr)
        if bad.all():
            arr[:] = h * 0.3 if arr is top else w / 2
        elif bad.any():
            good = np.nonzero(~bad)[0]
            arr[bad] = np.interp(np.nonzero(bad)[0], good, arr[good])
    return {"top": top, "cx": cx, "bot": bot, "frac": frac}


def _median(a: np.ndarray, win: int) -> np.ndarray:
    if win <= 1 or len(a) < 3:
        return a
    half = win // 2
    pad = np.pad(a, (half, half), mode="edge")
    out = np.empty_like(a)
    for i in range(len(a)):
        out[i] = np.median(pad[i:i + win])
    return out


def _ema(a: np.ndarray, alpha: float) -> np.ndarray:
    out = np.empty_like(a)
    out[0] = a[0]
    for i in range(1, len(a)):
        out[i] = out[i - 1] + alpha * (a[i] - out[i - 1])
    return out


def build_track(video: str, out_json: str = None, crop_w: int = 760,
                crop_h: int = 1240, head_room: float = 0.10,
                min_move_px: int = 3) -> dict:
    """生成裁切曲线。

    crop_w/crop_h 以**源分辨率（1080x1920）**计。
    head_room = 头顶距裁切框上沿占框高的比例（0.10 ≈ 留一成头顶空间，符合人像构图）。
    """
    t0 = time.time()
    frames = decode_gray(video)
    if not len(frames):
        raise RuntimeError("解不出帧：" + video)
    n, h, w = frames.shape
    _log(f"解码 {n} 帧 @ {w}x{h}（{time.time() - t0:.1f}s）")

    m = raw_metrics(frames)
    sx, sy = 1080 / w, 1920 / h   # 低分辨率 → 源坐标

    top_s = _ema(_median(m["top"], SMOOTH_WIN), EMA_A) * sy
    cx_s = _ema(_median(m["cx"], SMOOTH_WIN), EMA_A) * sx
    bot_s = _ema(_median(m["bot"], SMOOTH_WIN), EMA_A) * sy

    # 裁切框：横向以身体中心为准（夹在画幅内），纵向让头顶落在 head_room 处
    half = crop_w / 2
    keys = []
    for i in range(n):
        x0 = float(np.clip(cx_s[i] - half, 0, 1080 - crop_w))
        y0 = float(np.clip(top_s[i] - crop_h * head_room, 0, 1920 - crop_h))
        keys.append([round(i / 30.0, 4), round(x0, 1), round(y0, 1)])

    # 稀疏化：位移小于 min_move_px 的点丢掉，时间轴只留真正变化的点
    slim = [keys[0]]
    for k in keys[1:]:
        if abs(k[1] - slim[-1][1]) >= min_move_px or abs(k[2] - slim[-1][2]) >= min_move_px:
            slim.append(k)
    if slim[-1] != keys[-1]:
        slim.append(keys[-1])

    out = {
        "video": os.path.abspath(video),
        "fps": 30,
        "src_w": 1080, "src_h": 1920,
        "crop_w": crop_w, "crop_h": crop_h,
        "head_room": head_room,
        "frames": n,
        "keys_count": len(slim),
        "stats": {
            "top_min": round(float(top_s.min()), 1),
            "top_max": round(float(top_s.max()), 1),
            "top_range": round(float(top_s.max() - top_s.min()), 1),
            "cx_min": round(float(cx_s.min()), 1),
            "cx_max": round(float(cx_s.max()), 1),
            "bot_max": round(float(bot_s.max()), 1),
        },
        # keys: [t, x0, y0]，x0/y0 是裁切框左上角在源画面中的位置（源分辨率）
        "keys": slim,
    }
    if out_json:
        with open(out_json, "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=1)

    st = out["stats"]
    _log(f"头顶 y: {st['top_min']:.0f} ~ {st['top_max']:.0f}（跨度 {st['top_range']:.0f}px "
         f"= {100 * st['top_range'] / 1920:.1f}% 画幅）")
    _log(f"身体中心 x: {st['cx_min']:.0f} ~ {st['cx_max']:.0f}")
    _log(f"曲线 {len(keys)} 点 → 稀疏化 {len(slim)} 点（{time.time() - t0:.1f}s）")
    return out


def build_track_from_cut(video: str, cut_json: str, out_json: str = None,
                         crop_w: int = 760, crop_h: int = 1240,
                         head_room: float = 0.10) -> dict:
    """按 cut.json 的镜头类型，逐段给裁切方案。

    为什么必须分段：
      这条素材 15 段里有 7 段是**俯拍产品特写**（倒水、双口、甩动测漏水），
      画面主体就是产品本身，套人类裁切会把它切残。还有 1 段是全身远景，
      760 宽的紧框会把他挤成半个身子。
      所以「裁切」不是全片一个参数，是**每段一个决定**。

    输出每段：
      shot   talking | broll | wide
      crop   {x0,y0,w,h} 源坐标下的裁切框（broll/wide 用整幅）
      keys   [t,x0,y0] 曲线，仅 talking 段有（相对**全片**时间）
    """
    with open(cut_json, encoding="utf-8") as f:
        cut = json.load(f)
    segs = cut["segments"]

    t0 = time.time()
    frames = decode_gray(video)
    if not len(frames):
        raise RuntimeError("解不出帧：" + video)
    n, h, w = frames.shape
    _log(f"解码 {n} 帧 @ {w}x{h}（{time.time() - t0:.1f}s）")

    m = raw_metrics(frames)
    sx, sy = 1080 / w, 1920 / h

    out_segs = []
    for s in segs:
        a = int(round(s["cut_in"] * 30))
        b = int(round(s["cut_out"] * 30))
        b = min(b, n)
        shot = s.get("shot", "talking")

        if shot != "talking" or b - a < 6:
            out_segs.append({
                "i": s["i"], "shot": shot,
                "cut_in": s["cut_in"], "cut_out": s["cut_out"],
                "crop": {"x0": 0.0, "y0": 0.0, "w": 1080.0, "h": 1920.0},
                "keys": [[round(s["cut_in"], 3), 0.0, 0.0],
                         [round(s["cut_out"], 3), 0.0, 0.0]],
                "note": "整幅使用（%s）" % shot,
            })
            continue

        # 只在这段自己的时间范围内做平滑，避免跨段把边界帧拉偏
        top = _ema(_median(m["top"][a:b], SMOOTH_WIN), EMA_A) * sy
        cx = _ema(_median(m["cx"][a:b], SMOOTH_WIN), EMA_A) * sx
        half = crop_w / 2
        keys = []
        for k in range(b - a):
            x0 = float(np.clip(cx[k] - half, 0, 1080 - crop_w))
            y0 = float(np.clip(top[k] - crop_h * head_room, 0, 1920 - crop_h))
            keys.append([round(s["cut_in"] + k / 30.0, 3), round(x0, 1), round(y0, 1)])
        out_segs.append({
            "i": s["i"], "shot": shot,
            "cut_in": s["cut_in"], "cut_out": s["cut_out"],
            "crop": {"x0": 0.0, "y0": 0.0, "w": float(crop_w), "h": float(crop_h)},
            "keys": keys,
            "note": "跟随裁切，头顶 y %.0f~%.0f，中心 x %.0f~%.0f"
                    % (top.min(), top.max(), cx.min(), cx.max()),
        })

    talking = [x for x in out_segs if x["shot"] == "talking"]
    allt = np.concatenate([np.array([k[2] for k in x["keys"]]) for x in talking]) if talking else np.array([0])
    out = {
        "video": os.path.abspath(video),
        "cut_json": os.path.abspath(cut_json),
        "fps": 30, "src_w": 1080, "src_h": 1920,
        "crop_w": crop_w, "crop_h": crop_h, "head_room": head_room,
        "frames": n,
        "segments": out_segs,
        "stats": {
            "talking_segments": len(talking),
            "crop_y_range": [round(float(allt.min()), 1), round(float(allt.max()), 1)],
        },
    }
    if out_json:
        with open(out_json, "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=1)

    for x in out_segs:
        _log(f"#{x['i']:2d} {x['shot']:8s} {x['cut_in']:6.2f}-{x['cut_out']:6.2f}  {x['note']}")
    _log(f"裁切框 y 范围 {out['stats']['crop_y_range']}（{time.time() - t0:.1f}s）")
    return out


def main():
    import argparse
    ap = argparse.ArgumentParser(description="人像裁切曲线（支持按镜头类型分段）")
    ap.add_argument("video")
    ap.add_argument("--cut", default=None, help="cut.json（给了就按段处理）")
    ap.add_argument("--out", default=None)
    ap.add_argument("--crop-w", type=int, default=760)
    ap.add_argument("--crop-h", type=int, default=1240)
    ap.add_argument("--head-room", type=float, default=0.10)
    a = ap.parse_args()
    out = a.out or os.path.join(os.path.dirname(os.path.abspath(a.video)), "track.json")

    if a.cut:
        r = build_track_from_cut(a.video, a.cut, out, a.crop_w, a.crop_h, a.head_room)
        print(json.dumps({"out": out, "segments": len(r["segments"]),
                          "stats": r["stats"]}, ensure_ascii=False, indent=1))
    else:
        r = build_track(a.video, out, a.crop_w, a.crop_h, a.head_room)
        print(json.dumps({"out": out, "keys": r["keys_count"], "stats": r["stats"]},
                         ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
