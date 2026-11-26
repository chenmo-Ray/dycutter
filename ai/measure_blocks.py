# -*- coding: utf-8 -*-
"""ai/measure_blocks.py —— 大色块确定性量测（反拆的兜底真相）

为什么要有这个：
    VLM 看帧会把「铺满画面的直角红色块」看成「小贴纸」（2026-11-25 渲染闭环
    redStickerTag 实测两轮全错，3/3 分）。prompt 加「形态锚定」铁律治不了
    —— 这是模型的视觉解读偏差，不是理解偏差。几何事实，量得出来就不该猜。

量什么（每帧扫描，跨帧投票）：
    - 饱和色块（红/黄/蓝…按色相族）  —— redStickerTag / calloutBadge 这类
    - 亮色卡块（近白高亮度）          —— floatingContentCard 这类白卡
    - 暗色底块（近黑低饱和）          —— 深底面板（占满 90%+ 的当背景丢弃）

每块给 6 个硬数：
    coverage_pct  占画布百分比
    bbox_pct      外接矩形 x0/y0/x1/y1（占画布 %）—— 铺满还是角上一小块，量得出
    rect_fill     色块像素 ÷ 外接矩形面积（>0.9 实心矩形，<0.5 散点/文字/描边）
    corner_r_pct  圆角半径 ÷ 短边（<0.05 直角，>0.3 明显圆角）
    frames_with   跨帧出现率（6/8 = 稳定结构；1/8 = 偶现元素）

用法：
    python -m ai.measure_blocks --frames _feed/xxx/frames
    （一般不手动跑：ai/feed.py / ai/reverse.py 会自动量了喂给反拆模型）
"""
import argparse
import json
import os
import sys

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from ai.form_from_reverse import _hex, _hue_sat, _luma, _load  # noqa: E402

MIN_COVER = 0.04          # 单帧里 <4% 画布的块不看（文字笔画量不到，交给模型）
MIN_VOTES = 2             # 跨帧 <2 帧不算稳定结构（单帧噪声直接淘汰）
HUE_BINS = 12             # 色相 30° 一族


def _blocks_of_frame(f):
    """一帧 → 候选色块列表。f 是 HxWx3 int16。"""
    H, W, _ = f.shape
    total = H * W
    px = f.reshape(-1, 3).astype(np.float32)
    hue, sat, val = _hue_sat(px)
    luma = _luma(f.astype(np.float32)).reshape(-1)

    # 三路掩码：饱和彩色 / 亮卡 / 暗底
    sat_m = (sat > 0.35) & (val > 60)
    val3 = val.reshape(H, W)
    light_m = (luma > 225) & (sat < 0.20)
    dark_m = (luma < 28) & (sat < 0.25)

    out = []
    masks = []
    # 饱和彩色按色相分族
    hb = (hue[HUE_BINS // 2 >= 0] * 0)  # placeholder, computed below
    hb = np.floor(hue / (360.0 / HUE_BINS)).astype(int) % HUE_BINS
    for b in range(HUE_BINS):
        if (sat_m & (hb == b)).sum() / total >= MIN_COVER:
            masks.append(("hue%d" % b, sat_m & (hb == b)))
    for tag, m in (("light", light_m.reshape(-1)), ("dark", dark_m.reshape(-1))):
        cov = m.sum() / total
        if MIN_COVER <= cov <= 0.92:          # 占满 92%+ 的暗底就是背景，不报
            masks.append((tag, m.reshape(H, W)))

    for tag, m in masks:
        mm = (m.reshape(H, W).astype(np.uint8)) * 255
        n, lab, stats, _ = cv2.connectedComponentsWithStats(mm, connectivity=4)
        for i in range(1, n):
            x, y, w, h, area = stats[i]
            if area / total < MIN_COVER:
                continue
            sub = (lab == i)
            rect_fill = area / float(w * h)
            # 圆角半径反解：实心圆角矩形面积 = w*h - (4-π)r²
            missing = w * h - area
            r = np.sqrt(max(0.0, missing) / (4 - np.pi)) if missing > 0 else 0.0
            color = np.median(f[sub], axis=0)
            cov = area / float(total)
            out.append({
                "tag": tag,
                "hue_bin": tag if tag.startswith("hue") else "",
                "hex": _hex(color),
                "coverage_pct": round(cov * 100, 1),
                "bbox_pct": {"x0": round(x / W * 100, 1),
                             "y0": round(y / H * 100, 1),
                             "x1": round((x + w) / W * 100, 1),
                             "y1": round((y + h) / H * 100, 1)},
                "rect_fill": round(float(rect_fill), 2),
                "corner_r_pct": round(float(r / max(1, min(w, h))), 3),
            })
    return out


def _block_key(b):
    """跨帧投票的 key：同族 = 同一路 + 同色相/明暗 + 位置大小接近。"""
    bb = b["bbox_pct"]
    # 位置量化到 10% 网格，容许帧间小幅位移
    return (b["tag"],
            round(bb["x0"] / 10), round(bb["y0"] / 10),
            round(bb["x1"] / 10), round(bb["y1"] / 10))


def measure_blocks(frames_dir, limit=8):
    """关键帧目录 → 稳定大色块清单（跨帧投票后的 ground truth）。"""
    frames = _load(frames_dir, limit)
    if not frames:
        return {"blocks": [], "note": "没有可用帧"}
    H, W = frames[0][1].shape[:2]

    votes = {}
    for name, f in frames:
        for b in _blocks_of_frame(f):
            k = _block_key(b)
            votes.setdefault(k, []).append(b)

    blocks = []
    for k, vs in votes.items():
        if len(vs) < MIN_VOTES:
            # 单帧超大块也保留（决定性元素可能只出现在部分画面）
            if vs[0]["coverage_pct"] >= 30.0:
                pass
            else:
                continue
        def med(field):
            return float(np.median([v[field] for v in vs]))

        bb = {c: float(np.median([v["bbox_pct"][c] for v in vs]))
              for c in ("x0", "y0", "x1", "y1")}
        b0 = vs[0]
        full_bleed = bb["x0"] <= 3 and bb["y0"] <= 3 and \
            bb["x1"] >= 97 and bb["y1"] >= 97
        blocks.append({
            "hex": b0["hex"],
            "coverage_pct": round(med("coverage_pct"), 1),
            "bbox_pct": {c: round(bb[c], 1) for c in bb},
            "rect_fill": round(med("rect_fill"), 2),
            "corner_r_pct": round(med("corner_r_pct"), 3),
            "full_bleed": full_bleed,
            "frames_with": "%d/%d" % (len(vs), len(frames)),
        })
    blocks.sort(key=lambda b: -b["coverage_pct"])
    blocks = blocks[:8]                    # 只报最大的 8 块，别把 prompt 撑爆
    return {
        "canvas": {"w": W, "h": H},
        "blocks": blocks,
        "note": ("像素量测是 ground truth，模型目测与它冲突时以它为准。"
                 "bbox_pct=外接矩形占画布%；rect_fill=块内像素÷外接矩形"
                 "（>0.9 实心矩形，<0.5 文字/散点/描边）；corner_r_pct=圆角"
                 "半径÷短边（<0.05 直角）；full_bleed=true 表示铺满画布。"),
    }


def main():
    ap = argparse.ArgumentParser(description="大色块确定性量测")
    ap.add_argument("--frames", required=True, help="关键帧目录")
    ap.add_argument("--limit", type=int, default=8)
    a = ap.parse_args()
    print(json.dumps(measure_blocks(a.frames, a.limit), ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
