#!/usr/bin/env python3
"""frame_lint —— 拿渲染出来的**帧**判"简单/空/单薄"（page_lint 是静态扫源码，判不了这个）。

为什么需要它：2026-11-29 他判靶子 20 分（要 80），原话是「过于简单、不够炫酷、不抓眼球」。
拆下来是三件可量的事，静态源码都测不出，只能量像素：

    coverage   画面有多少地方"有东西"（元素占画布比例）
    empty_max  最大的一块连续空白占多少（画布填不满）
    blocks     画面里有几块互相独立的视觉主体（只有主语、没有陪衬层）

算法（只用 PIL，不引 numpy/scipy）：
    1. 缩到 192×108 当工作画布
    2. 用"缩到 12×7 再放大回来"当**背景估计**（慢变渐变会被抹平，文字/图形会留下）
    3. |原图 − 背景| > DIFF 的像素算"有东西"
    4. 内容图降到 48×27 的格子上做连通块统计

字幕安全带（底部 SUB_BAND=250px）不计入，否则字幕会被当成"内容"把空屏救活。
"""
import sys, json, os
from PIL import Image, ImageFilter

# ── 阈值（先按"旧片 vs 新片"实测分布定，见文件尾 calibrate）─────────────
COVER_MIN   = 0.34    # 低于此判"半空"     ← 旧靶子实测 ~0.12-0.25
EMPTY_MAX   = 0.26    # 最大空白块上限     ← 旧靶子实测 0.35-0.62
BLOCKS_MIN  = 7       # 视觉主体最少块数   ← 旧靶子实测 3-6

E_TH        = 7.0     # 格子的"边缘能量"门限（FIND_EDGES 均值）
EW, EH      = 480, 270  # 边缘检测工作分辨率（太粗会把细线抹没）
SUB_BAND    = 250     # 底部字幕安全带（当年片 1080 高时）

GW, GH = 192, 108


def _edge_grid(img, content_rows):
    """把画面变成"有没有东西"的格子图。

    用**边缘能量**而不是亮度差：深背景下的大面积黑不是"空"，
    空是没有结构（纯色），有结构就有边。FIND_EDGES 直接量结构。
    """
    g = img.convert("L").resize((EW, EH), Image.LANCZOS)
    e = g.filter(ImageFilter.FIND_EDGES)
    ep = e.load()
    cw, ch = 48, content_rows
    sx, sy = EW / cw, EH / ch
    grid = [[0] * cw for _ in range(ch)]
    energy = 0.0
    for cy in range(ch):
        for cx in range(cw):
            x0, x1 = int(cx * sx), int((cx + 1) * sx)
            y0, y1 = int(cy * sy), int((cy + 1) * sy)
            tot = 0.0; n = 0
            for y in range(y0, y1):
                for x in range(x0, x1):
                    tot += ep[x, y]; n += 1
            m = tot / n if n else 0.0
            energy += m
            grid[cy][cx] = 1 if m >= E_TH else 0
    return cw, ch, grid


def _largest_empty(grid, cw, ch):
    """最大空白连通块（8 连通，只在内容区里算）。"""
    seen = [[0] * cw for _ in range(ch)]
    best = 0
    for y in range(ch):
        for x in range(cw):
            if grid[y][x] or seen[y][x]:
                continue
            stack = [(y, x)]
            seen[y][x] = 1
            n = 0
            while stack:
                cy, cx = stack.pop()
                n += 1
                for dy in (-1, 0, 1):
                    for dx in (-1, 0, 1):
                        ny, nx = cy + dy, cx + dx
                        if 0 <= ny < ch and 0 <= nx < cw and not grid[ny][nx] and not seen[ny][nx]:
                            seen[ny][nx] = 1
                            stack.append((ny, nx))
            best = max(best, n)
    return best / (cw * ch)


def _blocks(grid, cw, ch, min_cells=2):
    """视觉主体块数（8 连通，太小的当噪点丢掉）。"""
    seen = [[0] * cw for _ in range(ch)]
    sizes = []
    for y in range(ch):
        for x in range(cw):
            if not grid[y][x] or seen[y][x]:
                continue
            stack = [(y, x)]
            seen[y][x] = 1
            n = 0
            while stack:
                cy, cx = stack.pop()
                n += 1
                for dy in (-1, 0, 1):
                    for dx in (-1, 0, 1):
                        ny, nx = cy + dy, cx + dx
                        if 0 <= ny < ch and 0 <= nx < cw and grid[ny][nx] and not seen[ny][nx]:
                            seen[ny][nx] = 1
                            stack.append((ny, nx))
            if n >= min_cells:
                sizes.append(n)
    return len(sizes), sum(sizes)


def analyze(path):
    img = Image.open(path).convert("RGB")
    W, H = img.size

    # 只统计字幕安全带以上：把它折成 27 行里的有效行数
    content_rows = max(int(round(27 * (H - SUB_BAND) / H)), 8)
    cw, ch, grid = _edge_grid(img, content_rows)

    live = sum(sum(r) for r in grid)
    coverage = live / (cw * ch)
    empty_max = _largest_empty(grid, cw, ch)
    nb, area = _blocks(grid, cw, ch)

    errs, warns = [], []
    if coverage < COVER_MIN:
        errs.append(f"画面半空：内容覆盖 {coverage:.1%} < {COVER_MIN:.0%} —— 元素占画布太少")
    if empty_max > EMPTY_MAX:
        errs.append(f"大块空白：最大空白区占 {empty_max:.1%} > {EMPTY_MAX:.0%} —— 画布没填满")
    if nb < BLOCKS_MIN:
        errs.append(f"层次单薄：只有 {nb} 块视觉主体 < {BLOCKS_MIN} —— 只有主语没有陪衬层")

    return {"file": os.path.basename(os.path.dirname(path)) + "/" + os.path.basename(path),
            "ok": not errs,
            "coverage": round(coverage, 3),
            "empty_max": round(empty_max, 3),
            "blocks": nb,
            "errors": errs, "warnings": warns}


def main(argv):
    files = []
    for a in argv[1:]:
        if os.path.isdir(a):
            files += [os.path.join(a, f) for f in sorted(os.listdir(a))
                      if f.lower().endswith((".png", ".jpg"))][-1:]
        else:
            files.append(a)
    if not files:
        print(__doc__)
        return 1
    out = [analyze(f) for f in files]
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return 0 if all(o["ok"] for o in out) else 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
