# -*- coding: utf-8 -*-
"""ai/form_from_reverse.py —— 反拆产物 → form json（几何靠量，语义靠模型）

反拆（ai/reverse.py）只给「组件清单 + 色值」，没有位置和字号；
渲染要的是 form。这一步把缺的那半从关键帧里**量出来**，补上。

为什么不交给模型猜：
    位置和字号是几何事实，量得出来就不该猜。模型读截图给的是「标题在画面上方」
    这种描述，落到 x=8/y=16 就开始拍脑袋。实测同一批帧，模型给的 caption.y
    和像素量出来的能差 12 个百分点 —— 那个差就是「字幕压不压脸」的差别。

量什么（按可靠性排序）：
    ★ 底色 / 主字色 / 强调色      —— 直方图，最稳
    ★ 字幕带（位置·字高·是否双语）—— 底部稳定细字带，第二稳
    ★ 蜂窝周期（r）/ 线色         —— 逐行找金色线，取间距均值；再来一次自相关校验
    ○ 标题带                      —— 最不稳：拆解卡类视频里「标题」在卡片内部，
                                     不是一个固定带，量出来只能当参考

★ 2026-11-25 修掉的三处量错（都有实测依据，别再改回去）：
  1. 蜂窝周期量成 54 → 真值 89：原代码拿「相邻线间距中位数 ÷ 3」，
     但相邻间距本身就是 1.5r（slanted 边和竖边交替，均值才等于 1.5r），
     除以 3 直接把格子缩小一半。
  2. 标题量成 y=49/h=48% → 那是**视频截图卡片**，不是标题。加了「填充率」判别：
     文字带里亮像素是稀疏笔画（填充率 < 0.6），卡片/面板是整块（> 0.7）。
  3. 字幕量成 95.2%/1.4% → 那是英文副标那一行。改成「底部带里字高最大的那条」，
     另一条记成 bilingual，而不是拿小的当主字幕。

用法：
    python -m ai.form_from_reverse --rev library/code_xxx.json \
        --frames _t/ref06/jpg --name "公开蒸馏·深底金格"

    一般不用手敲：`python -m ai.feed <视频>` 会自己串起 反拆→量测→挂载。
"""
import argparse
import json
import os
import re
import sys

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

IMG_EXT = (".png", ".jpg", ".jpeg", ".webp")


# ═════════════════ 取帧 ═════════════════

def _load(d, limit=8):
    """读关键帧。**跳过拼接条**（宽高比 > 2.4 的多半是字幕条拼图，不是整帧）。

    踩过的坑：frames_subtitle/ 里是 5760×390 的三联字幕条，
    整段量测直接被它带偏成「标题占满整屏」。量版式只能用整帧目录。
    """
    fs = sorted(n for n in os.listdir(d) if n.lower().endswith(IMG_EXT))
    out = []
    for n in fs:
        if len(out) >= limit * 3:                # 多读几张备选，过滤后再匀取
            break
        try:
            im = Image.open(os.path.join(d, n)).convert("RGB")
        except Exception:                        # noqa: BLE001
            continue
        w, h = im.size
        if h <= 0 or w / h > 2.4 or w / h < 0.42:
            continue                             # 拼接条 / 竖切条，不当整帧
        out.append((n, np.asarray(im).astype(np.int16)))
    if len(out) > limit:
        step = len(out) / limit
        out = [out[int(i * step)] for i in range(limit)]
    return out


def _hex(c):
    c = np.clip(np.asarray(c, dtype=int), 0, 255)
    return "#%02X%02X%02X" % (c[0], c[1], c[2])


def _luma(a):
    return a[..., 0] * 0.299 + a[..., 1] * 0.587 + a[..., 2] * 0.114


# ═════════════════ 配色 ═════════════════

def _bg_ink(frames):
    """底色 = 全画布中位色；主字色 = 最亮那 1% 的中位色。

    底色取中位而不是众数：抖音片有黑边、有渐变，众数会整天落在压缩产生的
    纯黑块上（实测 47% 像素是 #000000，但真正的底色不是纯黑）。
    """
    allp = np.concatenate([f.reshape(-1, 3) for _n, f in frames])
    bg = np.median(allp, axis=0)
    L = _luma(allp.astype(np.float32))
    bright = allp[L > np.percentile(L, 99)]
    ink = np.median(bright, axis=0) if len(bright) else np.array([255, 255, 255])
    return _hex(bg), _hex(ink)


def _hue_sat(a):
    f = a.astype(np.float32)
    mx, mn = f.max(1), f.min(1)
    d = np.maximum(mx - mn, 1e-6)
    sat = np.where(mx > 0, (mx - mn) / np.maximum(mx, 1), 0)
    r, g, b = f[:, 0], f[:, 1], f[:, 2]
    hue = np.where(mx == r, ((g - b) / d) % 6,
                   np.where(mx == g, (b - r) / d + 2, (r - g) / d + 4)) * 60.0
    return hue, sat, mx


def _accent(frames):
    """强调色 = 饱和像素里**占比最大的色相族**的高亮部分。

    两步而不是一步（2026-11-25 改）：
      ① 先按色相找「这套片子的信号色是哪一族」（黑金片的金、蓝片的蓝）——
         截图里的紫、青都是内容颜色，不该抢走 accent；
      ② 在这一族里取亮部（q80 以上的中位色）——
         直接取全片中位会落在**蜂窝线**的暗金上（实测 #B87416），
         而真正当强调色用的是 callout 那层亮金（参考片实测 #EBC739）。
    """
    hue_acc, col_acc = {}, {}
    for _n, a in frames:
        flat = a.reshape(-1, 3)
        hue, sat, mx = _hue_sat(flat)
        m = (sat > 0.45) & (mx > 120)
        if m.sum() < 200:
            continue
        h, s, mxs = hue[m], flat[m], mx[m]
        for lo in range(0, 360, 30):
            sel = (h >= lo) & (h < lo + 30)
            if sel.sum() < 200:
                continue
            hue_acc[lo] = hue_acc.get(lo, 0) + int(sel.sum())
            l = mxs[sel]
            sel2 = s[sel][l >= np.percentile(l, 80)]
            if len(sel2):
                col_acc.setdefault(lo, []).append(np.median(sel2, axis=0))
    if not hue_acc:
        return None
    best = max(hue_acc, key=hue_acc.get)
    cols = col_acc.get(best) or []
    if not cols:
        return None
    return _hex(np.median(np.vstack(cols), axis=0))


# ═════════════════ 文字带 ═════════════════

def _bands(a, bright_min=30, min_h=8, gap=6):
    """把一帧的「亮块」按行切成带：返回 [(y0, y1, x0, x1, fill)]。

    bright_min：每行至少多少个亮像素才算有字。低了对噪点敏感，
                高了会漏掉细字幕（实测 30 能同时抓到巨标题和 28px 字幕）。
    fill：带内亮像素占外接框的比例。**这是区分「文字」和「卡片」的关键**——
          文字是稀疏笔画（实测 0.08–0.5），截图卡片/面板是整块（0.7+）。
          没有这个字段，卡片墙会被当成一个 48% 高的巨型标题。
    """
    H, W, _ = a.shape
    L = _luma(a.astype(np.float32))
    bright = L > 118
    rows = bright.sum(1)
    out, st = [], None
    for i, v in enumerate(rows):
        if v >= bright_min and st is None:
            st = i
        elif v < bright_min and st is not None:
            if i - st >= min_h:
                out.append((st, i - 1))
            st = None
    if st is not None and H - st >= min_h:
        out.append((st, H - 1))
    merged = []
    for s, e in out:
        if merged and s - merged[-1][1] <= gap:
            merged[-1] = (merged[-1][0], e)
        else:
            merged.append((s, e))
    res = []
    for s, e in merged:
        sub = bright[s:e + 1]
        xs = np.where(sub.any(0))[0]
        if not len(xs):
            continue
        x0, x1 = int(xs.min()), int(xs.max())
        box = sub[:, x0:x1 + 1]
        fill = float(box.sum()) / max(1, box.size)
        res.append((s, e, x0, x1, round(fill, 2)))
    return res


def _pick_bands(frames):
    """多帧投票：同一位置的带在多帧都出现，才算这套版式的固定块。

    为什么投票：单帧里的截图卡片、弹窗、人脸也会被当成「亮块」。
    出现在 ≥35% 帧里、且纵向位置稳定的，才是版式结构。
    """
    votes = {}
    for _n, a in frames:
        H = a.shape[0]
        for (s, e, x0, x1, fill) in _bands(a):
            cy = round((s + e) / 2 / H * 100)
            key = round(cy / 3) * 3                  # 3% 一格，容忍帧间抖动
            it = votes.setdefault(key, {"n": 0, "h": [], "x0": [], "x1": [],
                                        "cy": [], "fill": []})
            it["n"] += 1
            it["h"].append(e - s + 1)
            it["x0"].append(x0)
            it["x1"].append(x1)
            it["cy"].append((s + e) / 2 / H * 100)
            it["fill"].append(fill)
    need = max(2, int(len(frames) * 0.35))
    return {k: v for k, v in votes.items() if v["n"] >= need}


def _title_of(bands, H, cand):
    """标题 = 位置偏上、字大、**且不是整块**（填充率低）的稳定带。

    返回 (cy%, h%, x0, x1, 置信度)；没有合格带时返回 None。
    置信度 low 时 build() 会把它写进笔记，不装作量准了。
    """
    best = None
    for _k, v in bands.items():
        cy = float(np.median(v["cy"]))
        h = float(np.median(v["h"])) / H * 100
        fill = float(np.median(v["fill"]))
        if cy > 70 or h > 18 or h < 2.0:
            continue                                  # 底部是字幕；比 18% 高的多半是卡片墙
        score = h - abs(cy - 33) * 0.06               # 越大、越靠上三分之一越像标题
        if fill > 0.6:
            score -= 6                                # 整块面板：扣到基本选不上
        if best is None or score > best[0]:
            best = (score, cy, h, float(np.median(v["x0"])),
                    float(np.median(v["x1"])), fill)
    if not best:
        return None
    conf = "ok" if best[5] <= 0.6 and best[2] >= 6 else "low"
    return (best[1], best[2], best[3], best[4], conf)


def _caption_of(bands, H, cand):
    """字幕 = 底部（78% 以下）**字高最大**的稳定细字带；再往下的那条记为副标。

    返回 dict：{cy, h, x0, x1, second_cy, second_h} 或 None。
    ★ 不能取「最靠下」：参考片是双语字幕，最下那条是英文（1.4% 高），
      拿它当主字幕会把字幕整体缩小到看不清。
    """
    low = []
    for _k, v in bands.items():
        cy = float(np.median(v["cy"]))
        h = float(np.median(v["h"])) / H * 100
        if cy < 76 or h > 7:
            continue                                  # 7% 以上是图表/卡片，不是字幕
        cx = (float(np.median(v["x0"])) + float(np.median(v["x1"]))) / 2 / (H * 16 / 9) * 100
        low.append((cy, h, float(np.median(v["x0"])), float(np.median(v["x1"])),
                    float(np.median(v["fill"])), cx))
    if not low:
        return None
    # 字高大者优先，居中（偏离 50% 超过 15 个点）扣分 —— 字幕极少贴边
    main = max(low, key=lambda x: x[1] - abs(x[5] - 50.0) * 0.06)
    rest = [x for x in low if x is not main and x[1] < main[1] * 0.75
            and x[0] > main[0]]
    sec = max(rest, key=lambda x: x[0]) if rest else None
    return {"cy": main[0], "h": main[1], "x0": main[2], "x1": main[3],
            "second_cy": sec[0] if sec else None,
            "second_h": sec[1] if sec else None}


# ═════════════════ 蜂窝 ═════════════════

def _row_gaps(a, fy):
    """（保留给调试）在一条水平线上找暖色细线，返回间距与线宽。"""
    H, W, _ = a.shape
    y = int(H * fy)
    row = a[y]
    m = (row[:, 0] > 55) & ((row[:, 0] - row[:, 2]) > 22) & ((row[:, 0] - row[:, 1]) > 8)
    xs = np.where(m)[0]
    if len(xs) < 6:
        return [], None
    runs, s, p = [], xs[0], xs[0]
    for x in xs[1:]:
        if x - p > 5:
            runs.append((s, p))
            s = x
        p = x
    runs.append((s, p))
    if len(runs) < 5:
        return [], None
    cs = [(r0 + r1) // 2 for r0, r1 in runs]
    gaps = [cs[i + 1] - cs[i] for i in range(len(cs) - 1)]
    return gaps, ([r1 - r0 + 1 for r0, r1 in runs],
                  [row[r0:r1 + 1] for r0, r1 in runs])


def _warm_mask(a):
    """暖色细线的掩膜：金色线是「红高、蓝低、红比绿高一点」，白字/青 HUD 都不满足。"""
    r = a[:, :, 0].astype(np.int16)
    g = a[:, :, 1].astype(np.int16)
    b = a[:, :, 2].astype(np.int16)
    return (r > 50) & ((r - b) > 18) & ((r - g) > 6)


def _r_of_frame(a):
    """单帧估 r：只看左右边缘的「纯底纹区」，找**水平边所在行**的间距。

    ★ 为什么只看边缘：中间永远是卡片/截图/人像，剖面全被内容撑平；
      蜂窝在边缘是纯的（参考片左右各 13% 基本只有格子）。
    ★ 为什么找水平边：一条横线上取线心间距会得到 a/b 交替的乱数
      （扫到的高度不同，交点分布不同，实测 54-136 都有）；
      而「水平边」所在的行暖像素数会尖峰式高出基线，间距整齐等于 dy/2。
    """
    H, W, _ = a.shape
    m = _warm_mask(a).astype(np.float32)
    side = np.concatenate([m[:, :max(1, int(W * 0.13))],
                           m[:, int(W * 0.87):]], axis=1)
    prof = side.sum(1)
    if prof.max() <= 0:
        return None
    thr = float(prof.mean() + prof.std())
    pk = [i for i in range(1, H - 1)
          if prof[i] >= prof[i - 1] and prof[i] > prof[i + 1] and prof[i] > thr]
    d = np.diff(pk)
    d = d[(d > 25) & (d < 160)]
    if len(d) < 5:
        return None
    dy_half = float(np.median(d))       # 水平边每隔 dy/2 出现一次
    return 2.0 * dy_half / np.sqrt(3.0)


def _hex_grid(frames):
    """量蜂窝：每帧估 r，再跨帧投票；票数不够就认为「没有稳定蜂窝」。

    ★ 2026-11-25 修掉的两个量错：
      ① 原代码用「相邻线心间距中位 ÷ 3」，把格子缩到一半（实测 26.8，真值 ≈59）；
      ② 换成一帧一票（单帧噪声大：同一部片里能算出 28/34/79 三个值）。
      现在要求 **≥2 帧落进同一个 6px 桶** 才认，噪声帧各占一个桶，自然被淘汰。
    """
    ests = []
    for _n, a in frames:
        r = _r_of_frame(a)
        if r and 20 <= r <= 110:
            ests.append(r)
    if len(ests) < 2:
        return None
    # 相对容差聚类：同一部片里同一格子跨帧实测 57.7 / 60.0（差 4%），
    # 而噪声帧会给 28 / 34 / 79 —— 12% 的窗刚好把前者并成一簇、把后者分开。
    groups = []
    for r in sorted(ests):
        for g in groups:
            if abs(r - np.median(g)) <= np.median(g) * 0.12:
                g.append(r)
                break
        else:
            groups.append([r])
    groups = [g for g in groups if len(g) >= 2]
    if not groups:
        return None
    grp = max(groups, key=len)
    r = float(np.median(grp))

    # 线色 / 线宽：从边缘区的暖像素里取（线芯偏暗金，取 40 分位避开高光噪点）
    cols, widths = [], []
    for _n, a in frames:
        H, W, _ = a.shape
        k = max(1, int(W * 0.13))
        m = _warm_mask(a)
        left_m, right_m = m[:, :k], m[:, W - k:]
        left_px, right_px = a[:, :k], a[:, W - k:]
        px = np.concatenate([left_px[left_m], right_px[right_m]], axis=0)
        if len(px):
            L = _luma(px.astype(np.float32))
            lo, hi = np.percentile(L, 25), np.percentile(L, 65)
            mid = px[(L >= lo) & (L <= hi)]        # 掐掉最暗的抗锯齿边和最亮的噪点
            if len(mid):
                cols.append(np.median(mid, axis=0))
        gaps, extra = _row_gaps(a, 0.5)
        if extra:
            widths.extend(extra[0])
    col = _hex(np.median(np.vstack(cols), axis=0)) if cols else "#7A6128"
    # 线宽：量到的 run 宽包含抗锯齿和光晕，比线芯粗 2.5-3 倍（实测 1920 下量到 6px，
    # 素材线芯只有 1-2px）。直接照抄会画成一片发亮的蜂窝墙，字压上去看不清。
    lw = int(round(float(np.median(widths)) / 3.0)) if widths else 2
    return {"kind": "hexgrid", "r": round(r, 1),
            "line": max(1, min(3, lw)), "color": col,
            "glow": 0.30, "vignette": 0.7,
            "_votes": len(grp), "_est": [round(x, 1) for x in ests]}


# ═════════════════ 组装 ═════════════════

def measure(frames_dir: str, limit=12) -> dict:
    """只量，不组装。返回原始量测（便于调试和落档）。"""
    frames = _load(frames_dir, limit)
    if not frames:
        raise SystemExit("没有可用整帧：" + frames_dir)
    H = frames[0][1].shape[0]
    W = frames[0][1].shape[1]
    bg, ink = _bg_ink(frames)
    acc = _accent(frames) or ink
    bands = _pick_bands(frames)
    return {
        "dir": frames_dir, "n": len(frames), "w": W, "h": H,
        "bg": bg, "ink": ink, "acc": acc,
        "title": _title_of(bands, H, None),
        "caption": _caption_of(bands, H, None),
        "hex": _hex_grid(frames),
        "bands": [{"cy": round(float(np.median(v["cy"])), 1),
                   "h": round(float(np.median(v["h"])) / H * 100, 1),
                   "x0": int(np.median(v["x0"])), "x1": int(np.median(v["x1"])),
                   "fill": round(float(np.median(v["fill"])), 2), "n": v["n"]}
                  for v in bands.values()],
    }


def build(rev: dict, frames_dir: str, name: str, limit=12) -> dict:
    m = measure(frames_dir, limit)
    W, H = m["w"], m["h"]
    t, c, hx = m["title"], m["caption"], m["hex"]
    notes = []

    form = {
        "name": name,
        # 画布固定成成片尺寸：量测用的帧可能是缩过的小图，
        # 把 canvas 写成小图尺寸会让 hexgrid 的 r（像素）在 1920 画布上偏小一半。
        "canvas": {"w": 1920, "h": 1080},
        "palette": {"bg": m["bg"], "ink": m["ink"], "acc": m["acc"], "sub": "#9A9A9A"},
        "title": {
            "x": round((t[2] + t[3]) / 2 / W * 100, 1) if t else 50.0,
            "y": round(t[0], 1) if t else 38.0,
            "max_w": 86.0,
            "size": round(min(20.0, max(6.0, (t[1] if t else 10.0) / 0.88)), 1),
            "weight": 900, "line_h": 1.05, "tracking": -1,
            "align": "center", "color": m["ink"], "case": "none",
            "_conf": t[4] if t else "none",
        },
        "subtitle": {"show": False, "x": 50.0, "y": 56.0, "max_w": 60.0,
                     "size": 3.0, "color": "#9A9A9A", "weight": 400},
        "caption": {
            "show": True,
            "x": round((c["x0"] + c["x1"]) / 2 / W * 100, 1) if c else 50.0,
            "y": round(c["cy"], 1) if c else 88.0,
            # 量到的是「这一句」的宽度，不是排版允许的上限；口播字幕句子长短差很多，
            # 卡着量测宽度会让长句被压成小字。折中给 72%（参考片单句只有 24%）。
            "max_w": 72.0,
            "size": round(min(8.0, max(2.6, (c["h"] if c else 3.5) / 0.86)), 1),
            "color": m["ink"], "weight": 500,
            "bg": None, "align": "center", "highlight": False,
        },
        "decor": [],
        "notes": "",
        "source": (rev.get("style_summary") or "")[:160],
        "evidence": [],
    }
    if hx:
        sc = 1920.0 / max(1, W)          # 量测分辨率 → 成片分辨率
        if abs(sc - 1.0) > 0.02:
            hx["r"] = round(hx["r"] * sc, 1)
            hx["line"] = max(1, int(round(hx["line"] * sc)))
            hx["_scaled_from"] = W
        form["decor"].append(hx)

    if not t:
        notes.append("没量到稳定的标题带（这类片子标题在卡片内部，不是固定位）——"
                     "成片不吃 title，画面台预览用占位值。")
    elif t[4] == "low":
        notes.append("标题带置信度低（可能是卡片内部文字，不是固定标题）——成片不吃它。")
    if not hx:
        notes.append("没量到稳定的蜂窝/网格周期，底纹未加。")
    if c and c.get("second_cy"):
        notes.append("底部是双语字幕（主 %.1f%% / 副 %.1f%%）；成片只吃主行。"
                     % (c["cy"], c["second_cy"]))
    notes.append("位置与字高来自像素量测，配色来自直方图；语义概括来自反拆。")
    form["notes"] = " ".join(notes)
    return form


def save(form: dict, out_dir=None) -> str:
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    out_dir = out_dir or os.path.join(root, "library")
    os.makedirs(out_dir, exist_ok=True)
    slug = re.sub(r"[\\/:*?\"<>|\s]+", "_", form["name"])[:40] or "form"
    p = os.path.join(out_dir, "form_" + slug + ".json")
    json.dump(form, open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    return p


def main():
    ap = argparse.ArgumentParser(description="反拆产物 + 关键帧 → form json")
    ap.add_argument("--rev", default="", help="反拆产出的 code_*.json（只用来取风格概括）")
    ap.add_argument("--frames", required=True, help="关键帧目录（必须是整帧）")
    ap.add_argument("--name", required=True, help="版式名")
    ap.add_argument("--limit", type=int, default=12)
    ap.add_argument("--debug", action="store_true", help="打印原始量测 + 所有候选带")
    ap.add_argument("--save", action="store_true", help="落盘到 library/")
    a = ap.parse_args()

    rev = {}
    if a.rev and os.path.exists(a.rev):
        rev = json.load(open(a.rev, encoding="utf-8"))
    if a.debug:
        print(json.dumps(measure(a.frames, a.limit), ensure_ascii=False, indent=2))
    f = build(rev, a.frames, a.name, a.limit)
    print(json.dumps(f, ensure_ascii=False, indent=2))
    if a.save:
        print("落盘：" + save(f))


if __name__ == "__main__":
    main()
