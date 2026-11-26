"""design/overlay.py —— 人像之上的那一层（HUD + 字幕）

为什么这一层不走 Chrome：
  层级铁律是「背景 < 文字/素材 < 人像 < HUD/字幕」。
  设计层（文字/素材）在人像后面，HUD 和字幕在人像前面。
  同一个 PNG 做不到两头，只能把 Chrome 渲两遍 —— 直接让渲染时间翻倍。
  而 HUD 全是固定坐标的线和数字，字幕最多两行，PIL 画一遍只要几毫秒。
  用几毫秒换掉一倍渲染时间，这个交换没有犹豫的余地。

代价：坐标和 scene.js 的 hudHTML() 是两份。这是技术债，
      由 T2 的校验测试兜住（对拍两边坐标，不一致就报错）。
"""

import os
from functools import lru_cache

import numpy as np
from PIL import Image, ImageDraw, ImageFont

W, H = 1920, 1080

# ── 坐标表：必须和 workbench/web/scene.js 的 hudHTML() 完全一致 ──
HUD = {
    "brand":   (96, 56),
    "role":    (96, 84),
    "spec":    (1824, 56),
    "live":    (1824, 84),
    "rule_y":  1000,
    "rule_x":  96,
    "rule_w":  1728,
    "seg":     (96, 1012),
    "time":    (1824, 1012),
    "bar_y":   990,
    "bar_x":   96,
    "bar_w":   1728,
    "vrule_x": 1884,
    "vrule_y": 132,
    "vrule_h": 816,
    "tick_right": 12,
    "tick_y0": 132,
    "tick_step": 81.6,
    "tick_n": 10,
}

SUB = {"x": 96, "bottom": 172, "max_w": 1200, "size": 44, "line_h": 1.34}

ACCENT = (242, 101, 59, 255)

# ═══════════════════ 成片吃版式（style 注入）═══════════════════
# 2026-11-25：三套内置风格 / 投喂学来的 form 都带 palette + caption + decor，
# 之前**只有画面台消费**，成片还是写死的深底白字 —— 同一个项目，预览和成片两套皮。
# 现在 render 启动时把 form 注入一次，字幕位置/字号/字色/底色全照它来；
# 不注入（空）就是原来的中性深底白字，老行为一点不变。
#
# ★ 为什么用模块级而不是层层传参：draw_subs 的调用点是 apply / render_layer /
#   gen_sequence 三条路，参数已经 6 个，再加 8 个版式字段会传成灾难。
#   单进程渲染，进程内只有一次注入，不存在并发串台。
_STYLE = {}


def use_style(form):
    """注入本次渲染用的版式（form_*.json 的内容）。None/{} = 中性兜底。"""
    global _STYLE
    _STYLE = dict(form or {})
    return _STYLE


def style():
    return _STYLE


def _parse_color(s, default=None):
    """'#RRGGBB' / '#RGB' / 'rgba(r,g,b,a)' / 'rgb(...)' / 'transparent' → (r,g,b,a)。

    版式里的颜色是 ai/form.py 从截图读出来的 CSS 串，形态不固定；
    解析失败一律回落 default，绝不因为一个色值把整片渲染拖崩。
    """
    if not isinstance(s, str) or not s.strip():
        return default
    t = s.strip().lower()
    if t in ("transparent", "none", "rgba(0,0,0,0)"):
        return (0, 0, 0, 0)
    try:
        if t.startswith("#"):
            h = t[1:]
            if len(h) == 3:
                return (int(h[0] * 2, 16), int(h[1] * 2, 16), int(h[2] * 2, 16), 255)
            if len(h) >= 6:
                return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), 255)
        if t.startswith("rgb"):
            body = t[t.find("(") + 1:t.rfind(")")]
            ps = [p.strip() for p in body.split(",")]
            r, g, b = (int(round(float(ps[i]))) for i in range(3))
            a = 255
            if len(ps) > 3:
                av = ps[3]
                a = int(round(float(av[:-1]) / 100 * 255)) if av.endswith("%") \
                    else int(round(float(av) * 255))
            return (max(0, min(255, r)), max(0, min(255, g)), max(0, min(255, b)),
                    max(0, min(255, a)))
    except Exception:
        pass
    return default


def _num(v, d):
    try:
        f = float(v)
        return f if f == f else d          # NaN 也算无效
    except Exception:
        return d


def _luma(rgb) -> float:
    """相对亮度 0-1：决定 HUD/阴影往深还是往浅走。"""
    if not rgb:
        return 0.0
    r, g, b = rgb[0] / 255.0, rgb[1] / 255.0, rgb[2] / 255.0

    def lin(c):
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b)


_FONTS = [
    "C:/Windows/Fonts/msyh.ttc",
    "C:/Windows/Fonts/HarmonyOS_Sans_SC_Regular.ttf",
    "C:/Windows/Fonts/NotoSansSC-Regular.otf",
    "C:/Windows/Fonts/simhei.ttf",
]
_FONTS_BD = [
    "C:/Windows/Fonts/msyhbd.ttc",
    "C:/Windows/Fonts/HarmonyOS_Sans_SC_Bold.ttf",
    "C:/Windows/Fonts/msyh.ttc",
]

_cache = {}


def _font(size: int, bold: bool = False):
    key = (size, bool(bold))
    if key in _cache:
        return _cache[key]
    for p in (_FONTS_BD if bold else []) + _FONTS:
        if os.path.exists(p):
            try:
                f = ImageFont.truetype(p, size)
                _cache[key] = f
                return f
            except OSError:
                continue
    f = ImageFont.load_default()
    _cache[key] = f
    return f


def _ls_text(d, x, y, text, font, fill, ls):
    """画一行字。

    ★ 这里**整串一次画**，不做 letter-spacing。原因是个实测出来的坑：
      逐字绘制 18px 的数字串（如 T+2.70）时，句点右侧会渲染出一个实心方块，
      三种系统字体都复现，整串绘制则完全正常。HUD 的字距只是装饰，
      用它换一个会出脏像素的风险不值得。
      中文长文本（字幕）逐字绘制没问题，所以那边仍然逐字（要按关键词上色）。
    """
    d.text((int(round(x)), int(round(y))), text, font=font, fill=fill, anchor="lt")


def _ls_width(d, text, font, ls):
    if not text:
        return 0.0
    return d.textlength(text, font=font)


def _ink():
    """HUD 墨色。返回 dict：strong / mid / hair / track / tick。

    深底本来写死白色系；接版式以后有纸白/暖白底（瑞士、数据动态），
    白字在白底上等于没画 —— 按 palette.bg 的亮度自动翻成黑系。
    accent（进度条已播段、时间码）不受影响：它在两种底上都够跳。
    """
    bg = _parse_color((_STYLE.get("palette") or {}).get("bg"), (11, 12, 14, 255))
    if _luma(bg) > 0.42:                       # 浅底
        return {"strong": (0, 0, 0, 132), "mid": (0, 0, 0, 82),
                "hair": (0, 0, 0, 48), "track": (0, 0, 0, 34),
                "tick": (0, 0, 0, 60)}
    return {"strong": (255, 255, 255, 107), "mid": (255, 255, 255, 56),
            "hair": (255, 255, 255, 36), "track": (255, 255, 255, 26),
            "tick": (255, 255, 255, 71)}


def draw_hud(im: Image.Image, t: float, total: float, seg_i: int, seg_n: int,
             role_cn: str, shot_cn: str, form_cn: str):
    """把 HUD 画到图上。im 必须是 RGBA。"""
    d = ImageDraw.Draw(im)
    f = _font(18)
    ls = 18 * 0.22
    ink = _ink()
    dim1, dim2, hair = ink["strong"], ink["mid"], ink["hair"]

    _ls_text(d, HUD["brand"][0], HUD["brand"][1], "LUOJIAN / KOUBO", f, dim1, ls)

    role_line = f"{role_cn} · {shot_cn} · {form_cn}"
    _ls_text(d, HUD["role"][0], HUD["role"][1], role_line, f, dim2, ls)

    spec = "1920×1080 · 30FPS"
    _ls_text(d, HUD["spec"][0] - _ls_width(d, spec, f, ls), HUD["spec"][1], spec, f, dim1, ls)

    live = f"#{int(round(t * 30)):05d}"
    _ls_text(d, HUD["live"][0] - _ls_width(d, live, f, ls * 0.45),
             HUD["live"][1], live, f, ACCENT, ls * 0.45)

    d.rectangle([HUD["rule_x"], HUD["rule_y"],
                 HUD["rule_x"] + HUD["rule_w"], HUD["rule_y"]], fill=hair)

    seg = f"{seg_i:02d} / {seg_n:02d}"
    _ls_text(d, HUD["seg"][0], HUD["seg"][1], seg, f, dim2, ls)

    tc = f"T+{t:0.2f} / {total:0.2f}s"
    _ls_text(d, HUD["time"][0] - _ls_width(d, tc, f, ls), HUD["time"][1], tc, f, dim2, ls)

    # 进度条：底线 + 橙色已播部分
    d.rectangle([HUD["bar_x"], HUD["bar_y"],
                 HUD["bar_x"] + HUD["bar_w"], HUD["bar_y"] + 2], fill=ink["track"])
    pct = 0.0 if total <= 0 else max(0.0, min(1.0, t / total))
    if pct > 0:
        d.rectangle([HUD["bar_x"], HUD["bar_y"],
                     HUD["bar_x"] + int(HUD["bar_w"] * pct), HUD["bar_y"] + 2],
                    fill=ACCENT)

    d.rectangle([HUD["vrule_x"], HUD["vrule_y"],
                 HUD["vrule_x"], HUD["vrule_y"] + HUD["vrule_h"]], fill=hair)

    for k in range(HUD["tick_n"] + 1):
        y = HUD["tick_y0"] + k * HUD["tick_step"]
        tw = 20 if k % 5 == 0 else 10
        x1 = W - HUD["tick_right"]
        d.rectangle([x1 - tw, y, x1, y], fill=ink["tick"])


def _wrap_sub(text: str, max_chars: int = 18, max_lines=None):
    """字幕断行：标点后优先断，每行不超过 max_chars。

    ★ 2026-11-25：去掉了两个会**丢字**的动作 ——
      ① 原来 rstrip("，。、；：") 把行尾标点吃掉（分页后下标就错位了）；
      ② 原来 [:2] 只留两行，21 字以上的句子后半句直接消失。
      现在标点照留（抖音字幕本来就带标点），行数交给分页控制；
      真要限行时给 max_lines，多出来的字并到最后一行，不丢。
    """
    parts = []
    cur = ""
    for ch in text:
        if cur and len(cur) >= max_chars:
            if ch in _LIT_PUNCT:          # 标点跟着本行走，不单独起一行
                parts.append(cur + ch)
                cur = ""
                continue
            parts.append(cur)
            cur = ""
        cur += ch
        if ch in _LIT_PUNCT:
            parts.append(cur)
            cur = ""
    if cur:
        parts.append(cur)
    parts = [p for p in parts if p.strip()]
    # 孤字行并到上一行：字幕里出现一行只有「的，」是脏点，宁可上一行多两个字
    i = 1
    while i < len(parts):
        if len(parts[i]) <= 2 and not parts[i - 1].endswith(_LIT_PUNCT):
            parts[i - 1] += parts[i]
            parts.pop(i)
        else:
            i += 1
    if max_lines and len(parts) > max_lines:
        parts = parts[:max_lines - 1] + ["".join(parts[max_lines - 1:])]
    return parts


def _sub_layout(portrait_rect):
    """字幕的位置：(x, max_w, bottom)。

    规矩是「HUD/字幕避让人像」。三种避让方向，不能只用一种：

    · 全屏形态：人像铺满画幅，无处可避 → 字幕压在人身上是常态
      （抖音、视频号都这么干），也是唯一可行的位置。
    · 左下小窗：人像在下 → **纵向**避让，把字幕底边抬到小窗上沿之上。
    · 左右竖条：人像占一侧高度几乎满屏 → **横向**避让，
      字幕整体挪到人像对侧、并按剩余宽度收窄。纵向避让在这儿没用：
      人像从头到脚都在，往上抬抬不出空档。

    ★ portrait_rect 是 (x0, y0, x1, y1)，**不是** (x, y, w, h)。
      这里踩过一次：按 w/h 解包，ph 拿到的是 y1=984，被判成"全屏"直接不避让，
      结果字幕照旧压在小窗上。改成显式命名，不再靠位置猜。
    """
    x, w = SUB["x"], SUB["max_w"]
    # ★ bottom 是「因为人像才必须留的白」，不是「永远留 172px」。
    #   2026-11-25 修：全屏人像时这里也返回 172，字幕被硬抬到 78% 附近，
    #   而版式量出来是 91% —— 成片和参考片差 13 个百分点，看着像没学。
    #   所以没人像挡路时返回 None，纵向位置**完全交回版式**（没版式才用 SUB 默认）。
    bottom = None
    if not portrait_rect:
        return x, w, bottom
    x0, y0, x1, y1 = portrait_rect
    ph = y1 - y0

    # 左右竖条：横向避让
    #   人像贴左（x0≈0）→ 字幕整块挪到人像右侧
    #   人像贴右（x1≈W）→ 字幕保持左边，但宽度收窄到人像左沿之前
    if ph >= H * 0.8:
        gap = 48
        if x0 <= 24 and x1 < W - 24:
            nx = x1 + gap
            return nx, max(320, W - nx - SUB["x"]), bottom
        if x1 >= W - 24 and x0 > 24:
            return x, max(320, x0 - gap - x), bottom
        return x, w, bottom      # 真正的全屏：无处可避

    # 左下小窗：纵向避让（这才是真的要抬）
    if x + w <= x0 or x >= x1:
        return x, w, bottom      # 水平方向不重叠，不用抬
    return x, w, max(48, H - y0 + 28)


def _sub_bottom(portrait_rect):
    """老接口：只要底边。保留给只关心纵向的调用方，避免一次改太多。"""
    return _sub_layout(portrait_rect)[2]


# ── 字幕逐块高亮（学 hyperframes 的 caption-highlight）────────────────
# 默认坑：整句字幕静止不动，观众视线没处落。做法是「当前念到的那一小块」
# 衬一条半透明 accent 底，跟着语音走。
# 时间不另取 TTS 对齐：按字数把段时长摊给各块，30fps 下肉眼看不出偏差，
# 而且不需要任何额外对齐数据。
_LIT_PUNCT = "，。、；：！？,;:!?…—～~·"


@lru_cache(maxsize=512)
def _cap_text_chunks(text: str, max_chars: int = 8):
    """在**原始 text** 上切「块」：标点后必断，单块最多 max_chars 字。

    块是「高亮」和「分页」的单位，不改断行 —— 断行仍由 _wrap_sub 决定，
    所以一个块可能跨两行，画底衬时要按行拆成两段矩形。

    ★ 2026-11-25 改：原来是在 wrap 之后的 drawn 上切（因为 wrap 会剥标点、
      还会截断超两行的部分，得做子序列对齐）。现在字幕改成**分页**，不再截断，
      块直接在原文上切，下标和文字一一对应 —— 对齐那层复杂度整个消失了。
    """
    out, cur = [], ""
    for ch in text:
        cur += ch
        if ch in _LIT_PUNCT or len(cur) >= max_chars:
            if out and not cur.strip(_LIT_PUNCT):
                out[-1] += cur            # 别造出「，」这种纯标点块
            else:
                out.append(cur)
            cur = ""
    if cur:
        if out and not cur.strip(_LIT_PUNCT):
            out[-1] += cur
        else:
            out.append(cur)
    return tuple(out)


@lru_cache(maxsize=512)
def _paginate(text: str, per_line: int, max_lines: int = 2):
    """把整句切成若干「页」，每页不超过 max_lines **实际行**。
    返回 ((页文本, 首块下标, 末块下标), ...)。

    ★ 为什么必须分页：老 _wrap_sub 只取前 2 行，**21 字以上的句子后半句直接消失**
      （实测 33 字的句子只剩 19 字）。口播一句 30-40 字是常态，丢字不是审美问题，
      是漏信息。分页以后每页都是完整文字，翻页跟着朗读走。
    ★ 按「实际行数」分组而不是按字数：标点会提前断行，同样 30 字可能是 2 行也可能是
      4 行，按字数分组会把 4 行硬塞进一页。
    """
    chunks = _cap_text_chunks(text)
    if not chunks:
        return ()
    pages, cur, i0 = [], "", 0
    for i, c in enumerate(chunks):
        trial = cur + c
        if cur and len(_wrap_sub(trial, per_line)) > max_lines:
            pages.append((cur, i0, i))
            cur, i0 = c, i
        else:
            cur = trial
    if cur:
        pages.append((cur, i0, len(chunks)))
    return tuple(pages)


@lru_cache(maxsize=512)
def _cap_plan(text: str, dur_frames: int):
    """把段时长摊给各块，返回 ((start, end), ...)：秒，段内相对时间。

    字数少的块至少给 MIN_CAP 秒 —— 否则「嗯」「对」这种一两个字的块一闪而过，
    视觉上不是节奏而是噪点。剩余时长再按字数摊。
    dur_frames 用整数帧当 key：dur 是浮点，直接当 cache key 会几乎不命中。
    """
    chunks = _cap_text_chunks(text)
    if not chunks or dur_frames <= 0:
        return ()
    dur = dur_frames / 30.0
    MIN_CAP = 0.28
    n = len(chunks)
    if MIN_CAP * n >= dur:                      # 段太短：放弃最小保障，均分
        step = dur / n
        return tuple((i * step, (i + 1) * step) for i in range(n))
    rest = dur - MIN_CAP * n
    total_chars = sum(len(c) for c in chunks) or 1
    spans, t = [], 0.0
    for c in chunks:
        d = MIN_CAP + rest * len(c) / total_chars
        spans.append((t, t + d))
        t += d
    return tuple(spans)


def _page_at(pages, plan, t_in_seg):
    """t 落在哪一页、页内该亮哪一块。返回 (页下标, 全局块下标 or -1)。"""
    if not pages:
        return 0, -1
    if not plan:
        return 0, -1
    for pi, (_txt, c_lo, c_hi) in enumerate(pages):
        t0, t1 = plan[c_lo][0], plan[c_hi - 1][1]
        if t_in_seg < t1 or pi == len(pages) - 1:
            return pi, _cap_index(plan, t_in_seg)
    return len(pages) - 1, len(plan) - 1


def _cap_index(plan, t_in_seg):
    """当前该亮哪一块。段尾之后保持最后一块亮着，避免收尾一闪黑。"""
    if not plan or t_in_seg is None or t_in_seg < 0:
        return -1
    for i, (_a, b) in enumerate(plan):
        if t_in_seg < b:
            return i
    return len(plan) - 1


@lru_cache(maxsize=1024)
def _glyph_xs(line: str, size: int, bold: bool = False):
    """一行字每个字的 x 偏移 + 行宽。只跟字体和字号有关，缓存住。"""
    f = _font(size, bold)
    xs, x = [], 0.0
    for ch in line:
        xs.append(x)
        x += f.getlength(ch)
    return tuple(xs), x


DARK_CAP = (8, 8, 10)
CAP_DARK_A = 120      # 深底不透明度：字幕压在浅色衣服/白墙上时靠它保可读
CAP_ACCENT_A = 78     # accent 提色不透明度：只染色，不许盖成实色（accent 词要用同一色）


def _sub_spec(portrait_rect):
    """字幕的几何与配色：有版式照版式，没有就走原来的 SUB。

    ★ 避让优先于版式。版式里的 caption.x/y 是从一张静态截图读出来的，
      人像一换位置就可能被脸挡住。规矩是「宁可偏一点，不许被挡」：
      横向取「避让后的 x」和「版式的 x」中更安全的那个，宽度取两者更窄。
      （避让只有在人像占一侧竖条时才会改 x，全屏时和版式不冲突。）
    """
    cap = _STYLE.get("caption") or {}
    pal = _STYLE.get("palette") or {}
    ax, aw, abottom = _sub_layout(portrait_rect)      # 避让后的安全区

    if not cap or cap.get("show") is False:
        return {
            "size": SUB["size"], "sx": ax, "max_w": aw, "cy": None,
            "bottom": abottom, "color": (255, 255, 255, 255),
            "bg": None, "weight": 400, "align": "left",
            "acc": ACCENT, "center_ok": True, "shadow": True,
            "highlight": True,
        }

    size = int(round(max(0.8, min(12.0, _num(cap.get("size"), 3.4))) / 100 * H))
    fsize = int(max(22, min(110, size)))
    fx = int(round(_num(cap.get("x"), 5) / 100 * W))
    fw = int(round(_num(cap.get("max_w"), 60) / 100 * W))
    cy = _num(cap.get("y"), 86) / 100 * H

    sx, max_w = fx, min(fw, aw)
    shifted = False
    if ax > fx:                       # 人像在左，字幕必须再往右挪
        sx, shifted = ax, True
    elif fx + fw > ax + aw:           # 版式右边会压到人像 → 按安全区收窄
        sx = min(fx, ax)

    bg = _parse_color(cap.get("bg"), None)
    if bg and bg[3] == 0:
        bg = None
    return {
        "size": fsize, "sx": sx, "max_w": max(320, max_w), "cy": cy,
        "bottom": abottom,
        "color": _parse_color(cap.get("color"), (255, 255, 255, 255)),
        "bg": bg, "weight": int(_num(cap.get("weight"), 600)),
        "align": (cap.get("align") or "left"),
        "acc": _parse_color(pal.get("acc"), ACCENT),
        # 人像挤过来时必须左对齐：居中会飘到人像上
        "center_ok": not shifted,
        "shadow": bg is None,
        # 逐块高亮：版式说不画就不画（真素材有的片子字幕是纯白无底）
        "highlight": cap.get("highlight", True) is not False,
    }


def _cap_bg(im: Image.Image, x0, y0, x1, y1, pad: int = 7,
            acc=None, on_plate: bool = False):
    """当前块的底衬。

    无字幕底板（压在画面上）→ 深色打底 + accent 提色两层：
      · 纯 accent 半透明在深底上还行，但**压在白衣服/白墙/浅色画面上**会变成一块
        亮粉，白字幕当场糊掉（实测 formtest 白衬衫那一帧）。口播片子里浅色衣服和
        白背景太常见，不能赌。
      · 纯实色 accent 又不行：accent 词本身就是同一个颜色，会被整块吃掉。
    有字幕底板（版式自带深字+浅底卡）→ 只用 accent 单层淡染：
      底板已经保证了对比，再压深底会把深色字吃掉。

    必须走 alpha_composite —— 直接 ImageDraw 半透明色不会和底图混色，
    只会把 alpha 写进像素，成片里是一块实色。
    """
    if x1 <= x0:
        return
    acc = tuple(acc or ACCENT)
    w, h = int(round(x1 - x0)) + pad * 2, int(round(y1 - y0)) + pad * 2
    if w <= 0 or h <= 0:
        return
    box = [0, 0, w - 1, h - 1]
    tile = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    fills = (acc[:3] + (96,),) if on_plate else \
        (DARK_CAP + (CAP_DARK_A,), acc[:3] + (CAP_ACCENT_A,))
    for fill in fills:
        lay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        ImageDraw.Draw(lay).rounded_rectangle(box, radius=6, fill=fill)
        tile.alpha_composite(lay)
    im.alpha_composite(tile, (int(round(x0)) - pad, int(round(y0)) - pad))


def _plate(im: Image.Image, x0, y0, x1, y1, rgba):
    """版式的字幕底板：一整块圆角矩形（画面台那边是一个 div，同口径）。"""
    if x1 <= x0 or rgba is None or rgba[3] == 0:
        return
    x0, y0 = int(round(x0)), int(round(y0))
    w, h = max(1, int(round(x1)) - x0), max(1, int(round(y1)) - y0)
    lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(lay).rounded_rectangle([x0, y0, x0 + w - 1, y0 + h - 1],
                                          radius=10, fill=rgba)
    im.alpha_composite(lay)


def draw_subs(im: Image.Image, text: str, portrait_rect=None, accent_words=(),
              t_in_seg=None, seg_dur=None):
    """把一段字幕画到图上。字幕是观众唯一必读的信息，位置要绝对稳。

    t_in_seg / seg_dur 给了就画逐块高亮（当前块衬 accent 底）；不给就是整句静止，
    老调用方照旧能用。

    有版式注入时，位置/字号/字色/底板/对齐全照版式；没注入就是原来的深底白字。
    """
    if not text:
        return
    sp = _sub_spec(portrait_rect)
    size = sp["size"]
    bold = sp["weight"] >= 700
    f = _font(size, bold)
    # 每行字数：18 字是口播字幕的舒适上限；版式把字幕区收窄/字号放大时按宽度收小。
    per_line = max(6, min(18, int(sp["max_w"] / (size * 1.02))))

    frames = int(round(float(seg_dur or 0) * 30)) if seg_dur else 0
    if t_in_seg is None or frames <= 0:
        # 静态整句（老调用方）：不翻页，也不许截断 —— 全部画出来
        page_text, c_lo, gidx = text, 0, -1
        lines = _wrap_sub(text, per_line)
    else:
        pages = _paginate(text, per_line, 2)
        if not pages:
            return
        plan = _cap_plan(text, frames)
        pi, gidx = _page_at(pages, plan, t_in_seg)
        page_text, c_lo, _c_hi = pages[pi]
        lines = _wrap_sub(page_text, per_line, max_lines=3)
    if not lines:
        return

    d = ImageDraw.Draw(im)
    lh = int(round(size * SUB["line_h"]))
    total_h = lh * len(lines)
    lays = [_glyph_xs(line, size, bold) for line in lines]
    widest = max(w for _xs, w in lays)

    # 横向锚点：版式说居中且没被人像挤走 → 居中；否则一律左起
    if sp["align"] == "center" and sp["center_ok"]:
        sx = max(0.0, (W - widest) / 2)
    else:
        sx = float(sp["sx"])

    # 纵向：版式给的是「字幕块的垂直中心」，避让给的是「底边不得低于」
    if sp["cy"] is not None:
        y0 = sp["cy"] - total_h / 2
        # 底边上限：有人像要避才用 bottom，没人像只保证不出画（留 24px 呼吸）
        reserve = sp["bottom"] if sp["bottom"] else 24
        floor = H - reserve - total_h
        y0 = min(y0, floor) if y0 > floor else y0
        y0 = max(24.0, y0)
    else:
        y0 = H - (sp["bottom"] or SUB["bottom"]) - total_h

    # 底板先铺（字在底板上，高亮块再压上去）
    if sp["bg"] is not None:
        px, py = 18, 12
        _plate(im, sx - px, y0 - py, sx + widest + px, y0 + total_h + py, sp["bg"])

    # 高亮：全局块下标 → 页内块下标。页文本重新切块与页内块完全一致
    # （分页边界永远落在块边界上），所以直接减 c_lo 就够。
    # ★ 高亮不是每套版式都要：真素材实测有的片子（公开蒸馏·深底金格）字幕是纯白无底，
    #   强行加块会在浅色衣服上留一块灰黄补丁 —— 由 form 的 caption.highlight 决定。
    if gidx >= 0 and sp.get("highlight", True):
        pchunks = _cap_text_chunks(page_text)
        li_idx = gidx - c_lo
        if 0 <= li_idx < len(pchunks):
            c0 = sum(len(c) for c in pchunks[:li_idx])
            c1 = c0 + len(pchunks[li_idx])
            gi = 0
            for li, line in enumerate(lines):
                a, b = max(c0, gi), min(c1, gi + len(line))
                if b > a:                               # 这一行有落在当前块里的字
                    la, lb = a - gi, b - gi              # ★ 页内下标 → 行内下标
                    xs, _w = lays[li]
                    x_end = sx + xs[lb - 1] + f.getlength(line[lb - 1])
                    _cap_bg(im, sx + xs[la], y0 + li * lh, x_end, y0 + li * lh + lh,
                            acc=sp["acc"], on_plate=sp["bg"] is not None)
                gi += len(line)

    asc, desc = f.getmetrics()
    pad_y = (lh - (asc + desc)) / 2                 # 行内垂直居中
    for li, line in enumerate(lines):
        xs, _w = lays[li]
        y = y0 + li * lh
        base = y + pad_y + asc                       # 基线：逐字画的唯一可靠锚点
        for ci, ch in enumerate(line):
            x = sx + xs[ci]
            if sp["shadow"]:
                # 阴影：不用 PIL 的 blur（慢且糊），用两层偏移实心字模拟
                d.text((int(round(x)) + 2, base + 3), ch, font=f,
                       fill=(0, 0, 0, 150), anchor="ls")
            hit = next((w for w in accent_words if w and w in line), None)
            fill = sp["color"]
            # accent 词只在「无底板、浅字压画面」时换色；有底板的深字换色会糊
            if hit and sp["bg"] is None:
                fill = sp["acc"]
            # ★ 必须锚 baseline（ls），不能用 lt：'lt' 在这个字体上把「，」的墨迹
            #   顶部对齐到行顶，逗号会跑到字上方变成一个小撇（逐字画才出，整串不出）。
            d.text((int(round(x)), base), ch, font=f, fill=fill, anchor="ls")


def _cap_zone():
    """字幕会占的纵向区间 (top, bot)。给 decor 做避让用。

    保守估：版式给了 caption.y 就以它为中线、上下各算两行高；
    没给版式就是底部 SUB["bottom"] 起往上两行。
    ★ 宁可估大一点：装饰线压过字幕是硬伤（实测瑞士那套的 y=80% 横线正好横穿
      第一行字），少画一条线只是少一点味。
    """
    cap = _STYLE.get("caption") or {}
    if cap and cap.get("show") is not False:
        size = max(22, min(110, int(round(_num(cap.get("size"), 3.4) / 100 * H))))
        cy = _num(cap.get("y"), 86) / 100 * H
        half = size * SUB["line_h"] * 2 + 14           # 两行 + 底板留白 + 余量
        return cy - half, min(H, cy + half)
    size = SUB["size"]
    return H - SUB["bottom"] - size * SUB["line_h"] * 2 - 8, H


def draw_decor(im: Image.Image):
    """版式的装饰条/线：小面积才画，且不许压字幕。

    ★ 和画面台同一条规矩：面积 > 1200（百分比的乘积）就跳过。
      那是「满版网格/四角框/底纹」这类区域型装饰，照字面填实色等于把画面埋了
      （画面台第一版就被 #2B2B2B 的网格块盖住了大字标题）。
    ★ 第二条是成片才有的约束：画面台是静态摆一张图，装饰很少正好压在字幕上；
      成片每段字幕都在，瑞士那套 y=80% 的横线会横穿第一行字 —— 落在字幕带里的
      装饰一律不画。
    """
    dec = _STYLE.get("decor") or []
    if not dec:
        return
    pal = _STYLE.get("palette") or {}
    zone_top, zone_bot = _cap_zone()
    d = ImageDraw.Draw(im)
    for it in dec:
        if not isinstance(it, dict) or not it.get("kind"):
            continue
        w_pct, h_pct = _num(it.get("w"), 0), _num(it.get("h"), 12)
        if w_pct * h_pct > 1200:
            continue
        x = _num(it.get("x"), 0) / 100 * W
        y = _num(it.get("y"), 0) / 100 * H
        w = max(1.0, w_pct / 100 * W)
        h = max(1.0, h_pct / 100 * H)
        if y + h > zone_top and y < zone_bot:        # 压字幕 → 整条不画
            continue
        c = _parse_color(it.get("color"), _parse_color(pal.get("acc"), ACCENT))
        radius = 99 if w_pct < 1 else 4
        d.rounded_rectangle([x, y, x + w, y + h], radius=radius, fill=c)


def apply(canvas: np.ndarray, t: float, total: float, seg_i: int, seg_n: int,
          role_cn: str, shot_cn: str, form_cn: str,
          sub_text: str = "", portrait_rect=None, accent_words=(),
          t_in_seg=None, seg_dur=None) -> np.ndarray:
    """在 numpy 画布上叠加 HUD + 字幕，返回新画布。

    每帧做一次 PIL 往返（约 8ms），比渲两遍 Chrome 便宜两个数量级。
    """
    im = Image.fromarray(canvas).convert("RGBA")
    draw_decor(im)
    draw_hud(im, t, total, seg_i, seg_n, role_cn, shot_cn, form_cn)
    draw_subs(im, sub_text, portrait_rect, accent_words, t_in_seg, seg_dur)
    # 必须 np.array 拷贝：np.asarray 拿到的是只读视图，下一帧往 canvas 上贴人像会炸
    return np.array(im.convert("RGB"), np.uint8)


def render_layer(t: float, total: float, seg_i: int, seg_n: int,
                 role_cn: str, shot_cn: str, form_cn: str,
                 sub_text: str = "", portrait_rect=None, accent_words=(),
                 t_in_seg=None, seg_dur=None):
    """生成一张**透明底**的 HUD+字幕层（RGBA Image），供 ffmpeg overlay 用。

    和 apply() 的区别：apply 叠在已有画布上（Python 合成路径），
    这个独立成层（ffmpeg 合成路径）。两条路画的东西必须一模一样 ——
    都走 draw_hud / draw_subs，不重复实现。

    为什么要独立成层：10 分钟片子 18000 帧，Python 逐帧合成要 103 分钟（实测 2.9fps），
    而 ffmpeg 三层 overlay 实测 43fps。把 HUD 预渲染成 PNG 序列，
    合成就完全交给 ffmpeg，快 15 倍。
    """
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw_decor(im)
    draw_hud(im, t, total, seg_i, seg_n, role_cn, shot_cn, form_cn)
    draw_subs(im, sub_text, portrait_rect, accent_words, t_in_seg, seg_dur)
    return im


def gen_sequence(project_dir: str, cut: dict, fps: int, t0: float, t1: float,
                 out_dir: str, labels: dict, form_rect_of, workers: int = 12) -> int:
    """批量生成 HUD 序列 PNG：h<全局帧号>.png。返回帧数。

    时间码每帧都在变，没法整段去重。但可以并行 —— 实测串行 110ms/帧（卡在
    写盘上），12 线程 7.2ms/帧，加速 15 倍。10 分钟片子 18000 帧：
    串行 33 分钟 → 并行 2.2 分钟。

    PNG 用 compress_level=1：默认 6 是 48ms/帧，1 是 32ms/帧，体积 102KB vs 28KB。
    这一层是中间产物，渲完就删，体积换速度。
    """
    import bisect
    from concurrent.futures import ThreadPoolExecutor

    os.makedirs(out_dir, exist_ok=True)
    segs = cut["segments"]
    total = float(cut.get("total", t1))
    f0, f1 = int(round(t0 * fps)), int(round(t1 * fps))
    starts = [int(round(s["cut_in"] * fps)) for s in segs]

    def one(gf: int):
        cur = bisect.bisect_right(starts, gf) - 1
        cur = max(0, min(cur, len(segs) - 1))
        s = segs[cur]
        im = render_layer(
            gf / fps, total, cur + 1, len(segs),
            labels["role"].get(s.get("role", "feature"), s.get("role", "")),
            labels["shot"].get(s.get("shot", "talking"), s.get("shot", "")),
            labels["form"].get(form_name_of(s), form_name_of(s)),
            s.get("text", ""),
            portrait_rect=form_rect_of(s),
            # 逐块高亮要的是「段内已过多少秒」，不是全局 t
            t_in_seg=gf / fps - s["cut_in"],
            seg_dur=s["cut_out"] - s["cut_in"])
        im.save(os.path.join(out_dir, f"h{gf:05d}.png"), compress_level=1)

    with ThreadPoolExecutor(max_workers=workers) as ex:
        list(ex.map(one, range(f0, f1)))
    return f1 - f0


def form_name_of(seg: dict) -> str:
    """段用哪个形态。段上写死的优先，否则 talking/broll 全屏、wide 小窗。
    必须和 scene.js 的 formOf 一致。

    ★ 2026-11-26 审计 P1-1/P2-2：原来这里恒 "neutral"，HUD form 标签永远是
      「中性占位」、与精剪台选择的 full/pip 脱节。render.py 的 FORM 已恢复
      full/pip（窗口几何），这里按同一口径识别；left/right 未恢复前仍回落。
      （不 import render.FORM：render 导入本模块，反向会循环依赖。）
    """
    name = seg.get("form") or "neutral"
    return name if name in ("neutral", "full", "pip") else "neutral"
