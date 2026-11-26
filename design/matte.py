"""design/matte.py —— 人像抠像（M2 摄取阶段生成 profile，M4 渲染阶段消费）

为什么不用 AI 模型（rembg / BiRefNet）当主路：
    用户拍的是**纯色底**口播（绿/蓝/白）。纯色底是色度键的完美场景，
    而 AI 模型对它反而更差 —— 会吃掉白衬衫、把发丝抠成毛絮，且每帧几百毫秒，
    一分钟片子要跑几十分钟。色度键是 ffmpeg 原生的，1800 帧几秒钟。

    AI 只作兜底：背景不是纯色时才用（见 mode="ai"，当前未接入实现）。

实测结论（2026-11-22，自造测试件，540×960）：
    绿底 #00B140 + 白衬衫   colorkey 透明 62.66%（理论 62.85%）  绿溢 0.00%   ✅
    蓝底 #0047BB + 白衬衫   chromakey 透明 62.86%                蓝溢 0.00%   ✅
    白底 #FAFAFA + 白衬衫   lumakey/colorkey 透明 92.77%          ❌ 白衬衫被整个吃掉
    → 白底不能靠颜色键。必须让用户换绿幕/蓝幕，或走 AI 抠像。

profile 结构（写到项目 matte.json）：
    {"mode": "key", "tone": "green", "color": "0x00b140",
     "sim": 0.10, "blend": 0.10, "despill": "green"}
    {"mode": "none"}          不抠，矩形/整幅硬贴（兜底）
    {"mode": "ai"}            走 AI 模型（未实现，会明确报错）
"""
import json
import os
import subprocess

import numpy as np

# 实测标定的默认值。sim 太小会漏抠（背景残留），太大会吃掉衣服高光。
# blend 提供边缘软过渡，硬边素材实测 0.1 出 0.4px 羽化，真实镜头自带模糊会更宽。
DEF = {"sim": 0.10, "blend": 0.10}

# 白底的最低可接受饱和度。低于此值颜色键必吃衣服，直接判不可行。
MIN_SAT = 0.16


def _rgb_to_hsv(rgb):
    """单色 RGB(0-255) → (h 度, s 0-1, v 0-1)。不引 cv2。"""
    r, g, b = [c / 255.0 for c in rgb]
    mx, mn = max(r, g, b), min(r, g, b)
    d = mx - mn
    v = mx
    s = 0.0 if mx == 0 else d / mx
    if d == 0:
        h = 0.0
    elif mx == r:
        h = (60 * ((g - b) / d)) % 360
    elif mx == g:
        h = 60 * ((b - r) / d) + 120
    else:
        h = 60 * ((r - g) / d) + 240
    return h, s, v


def _hex(rgb):
    return "0x%02x%02x%02x" % tuple(int(c) for c in rgb)


def sample_bg(proxy: str, n: int = 5, edge: float = 0.06):
    """从画面**边缘带**采样底色。

    为什么取边缘：口播素材人物在中间，四边一定是背景。
    取中位数而不是均值 —— 均值会被人物头发/衣服拉偏（尤其人物靠边时）。
    """
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0",
                        "-show_entries", "stream=width,height,duration",
                        "-of", "csv=p=0", proxy], capture_output=True, text=True)
    parts = r.stdout.strip().split(",")
    w, h = int(parts[0]), int(parts[1])
    try:
        dur = float(parts[2])
    except (IndexError, ValueError):
        dur = 3.0

    px = w * h * 3
    picks = np.linspace(0.08, max(0.09, dur - 0.1), n)
    samples = []
    for t in picks:
        p = subprocess.run(
            ["ffmpeg", "-v", "error", "-ss", f"{t:.3f}", "-i", proxy,
             "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
            capture_output=True)
        if len(p.stdout) < px:
            continue
        f = np.frombuffer(p.stdout[:px], np.uint8).reshape((h, w, 3))
        bw, bh = max(1, int(w * edge)), max(1, int(h * edge))
        strips = [f[:bh, :].reshape(-1, 3), f[-bh:, :].reshape(-1, 3),
                  f[:, :bw].reshape(-1, 3), f[:, -bw:].reshape(-1, 3)]
        samples.append(np.concatenate(strips))
    if not samples:
        raise RuntimeError(f"采样失败，读不到像素：{proxy}")
    allpx = np.concatenate(samples)
    # 中位数按通道分别取（对人物闯入边缘不敏感）
    return tuple(int(x) for x in np.median(allpx, axis=0))


def classify(rgb) -> dict:
    """判底色能不能用颜色键，给 tone 和所需的后处理。

    ★ 白底不等于不能用。用户说得对：白底不能穿白衣服，就像绿幕不能穿绿衣服。
      真正的差别在于**误伤范围**：
        绿幕只吃「绿色物体」  → 换件衣服就解决，人身上没有绿色
        白底吃「所有亮白区域」→ 换衣服不够，牙齿、眼白、额头高光都是白的
      所以白底走 fill_holes 后处理把封闭的小洞补回来，可用但不是最优。
    """
    h, s, v = _rgb_to_hsv(rgb)
    if s < MIN_SAT:
        if v > 0.82:
            return {"tone": "white", "ok": True, "holes": True,
                    "why": "白底：能抠，前提是穿深色衣服；牙齿/眼白/高光会被吃掉，用 fill_holes 补回"}
        if v < 0.16:
            return {"tone": "dark", "ok": True, "holes": False,
                    "why": "深色底，走亮度键；建议改绿/蓝幕更稳"}
        return {"tone": "gray", "ok": True, "holes": True,
                "why": f"低饱和灰底(饱和{s:.2f})，与皮肤明度接近，务必穿深色衣服"}
    if 75 <= h <= 170:
        return {"tone": "green", "ok": True, "holes": False, "why": "绿幕，颜色键最佳场景"}
    if 185 <= h <= 255:
        return {"tone": "blue", "ok": True, "holes": False, "why": "蓝幕，与肤色/白衣服分离度好"}
    return {"tone": "other", "ok": False, "holes": False,
            "why": f"底色调 hue={h:.0f} 不是绿/蓝，颜色键不可靠，建议铺绿幕重拍"}


def build_profile(proxy: str) -> dict:
    """扫一条素材，出 matte profile。M2 摄取时调用一次。"""
    bg = sample_bg(proxy)
    c = classify(bg)
    p = {"mode": "key", "tone": c["tone"], "color": _hex(bg),
         "bg_rgb": list(bg), "feasible": c["ok"], "reason": c["why"]}
    p.update(DEF)
    p["fill_holes"] = bool(c.get("holes"))
    p["colorkey"] = c["tone"] != "dark"
    if c["tone"] in ("white", "gray"):
        # 白/灰底要更紧的相似度，否则浅灰衣服也会被一起吃
        p["sim"], p["blend"] = 0.08, 0.08
    if not c["ok"]:
        p["mode"] = "none"
    return p


def filter_chain(profile: dict) -> str:
    """生成 ffmpeg 滤镜串。空串 = 不抠。

    despill 只对绿/蓝有意义：它压制边缘溢出的屏幕色，
    白底没有溢色概念，硬套会把肤色拉灰。
    """
    if not profile or profile.get("mode") != "key":
        return ""
    tone = profile.get("tone", "green")
    color = profile.get("color", "0x00b140")
    sim = float(profile.get("sim", DEF["sim"]))
    blend = float(profile.get("blend", DEF["blend"]))
    use_colorkey = profile.get("colorkey", True)
    key = "colorkey" if use_colorkey else "lumakey"
    if key == "colorkey":
        base = f"colorkey={color}:{sim:.3f}:{blend:.3f}"
    else:
        base = f"lumakey=threshold={sim:.3f}:tolerance=0.10:softness={blend:.3f}"
    if tone in ("green", "blue"):
        # expand 略大于 blend，让溢色在羽化带外侧就被压掉，否则边缘留一圈绿线
        return f"{base},despill=type={tone}:mix=0.5:expand={blend + 0.02:.3f}"
    return base


def load(project: str) -> dict:
    p = os.path.join(project, "matte.json")
    if not os.path.exists(p):
        return {"mode": "none"}
    try:
        return json.load(open(p, encoding="utf-8"))
    except Exception:
        return {"mode": "none"}


def save(project: str, profile: dict) -> str:
    p = os.path.join(project, "matte.json")
    with open(p, "w", encoding="utf-8") as f:
        json.dump(profile, f, ensure_ascii=False, indent=2)
    return p


def alpha_bbox(rgba: np.ndarray, thresh: int = 24):
    """人像的真实包围盒（不是矩形窗口）。字幕避让、HUD 定位都用它。

    返回 (x0, y0, x1, y1) —— **不是** (x, y, w, h)。调用方一律按四角解包，
    按 w/h 解包会拿到 x1/y1，曾经把 348px 高的新窗误判成"全屏"。
    """
    a = rgba[..., 3]
    rows = np.flatnonzero((a > thresh).any(axis=1))
    cols = np.flatnonzero((a > thresh).any(axis=0))
    if rows.size == 0 or cols.size == 0:
        return None
    return int(cols[0]), int(rows[0]), int(cols[-1] + 1), int(rows[-1] + 1)


def fill_holes(alpha: np.ndarray, thresh: int = 110, block: int = 8):
    """把「封闭在人物内部」的透明洞填回不透明，返回 (新 alpha, 洞掩膜)。

    为什么需要：颜色键会把**所有**白色变透明，包括牙齿、眼白、额头高光。
    实测白底 + 深色衣服，衣服抠得很干净，但牙齿和眼白变成了空洞 ——
    换衣服解决不了，因为牙齿不能换成绿的。

    为什么可以这么修：人物身上的白是**封闭小洞**，不接触画面边界；
    而真背景一定接触边界。所以「从边界出发能走到的透明区 = 真背景」，
    剩下的透明区就是洞。

    实现不引 scipy/cv2（本机都没有）：先 1/8 降采样做 BFS（快 64 倍），
    再回原分辨率膨胀精修 block 轮，避免块级误差把边缘细缝填死。
    实测 1920×1080 约 34ms，当前一帧总耗时约 330ms，代价 10%。
    """
    t = alpha < thresh
    hs, ws = t.shape
    hb, wb = hs // block, ws // block
    if hb < 4 or wb < 4:
        return alpha, np.zeros_like(t)
    small = t[:hb * block, :wb * block].reshape(hb, block, wb, block).any(axis=(1, 3))

    reach = np.zeros_like(small)
    reach[0] = small[0]
    reach[-1] = small[-1]
    reach[:, 0] |= small[:, 0]
    reach[:, -1] |= small[:, -1]
    for _ in range(hb + wb):
        nx = reach.copy()
        nx[1:, :] |= reach[:-1, :]
        nx[:-1, :] |= reach[1:, :]
        nx[:, 1:] |= reach[:, :-1]
        nx[:, :-1] |= reach[:, 1:]
        nx &= small
        if np.array_equal(nx, reach):
            break
        reach = nx

    up = np.repeat(np.repeat(reach, block, axis=0), block, axis=1)
    full = np.zeros_like(t)
    full[:up.shape[0], :up.shape[1]] = up
    for _ in range(block):
        nx = full.copy()
        nx[1:, :] |= full[:-1, :]
        nx[:-1, :] |= full[1:, :]
        nx[:, 1:] |= full[:, :-1]
        nx[:, :-1] |= full[:, 1:]
        nx &= t
        if np.array_equal(nx, full):
            break
        full = nx

    holes = t & ~full
    out = alpha.copy()
    out[holes] = 255
    return out, holes


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description="探测底色 → 出抠像 profile")
    ap.add_argument("proxy")
    ap.add_argument("--project", help="把 matte.json 写到这个项目目录")
    a = ap.parse_args()
    prof = build_profile(a.proxy)
    print(json.dumps(prof, ensure_ascii=False, indent=2))
    fc = filter_chain(prof)
    print("滤镜:", fc or "(不抠)")
    if a.project and os.path.isdir(a.project):
        print("写入:", save(a.project, prof))
