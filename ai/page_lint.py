"""page_lint.py —— 镜头 HTML 的画面判据检查（P1 之后每镜出稿必跑）

为什么要有这个文件
------------------
人写页面会守；模型写页面不会守 —— 它最爱干的事就是写个 200px 大标题。
所以判据必须落成代码，在渲染之前就拦住，而不是等抽帧才发现。

⚠ 判据 v2（2026-11-29 15:40 他纠偏后重写，v1 已作废）
-----------------------------------------------------
v1 把「大字号」本身判死（字号 >96px error、带标点 error、连续中文 >8 字 error）。
这是错的 —— 我把症状当成了病因。他的原话：

  「为什么我说有大文字的就是不合格的，我这个说法是不合理的。我之所以这么说是因为，
    我们目前产出的片子都只有这种大文字的 PPT 一样的东西。我也看了对标的人家做出来的
    东西都比我们落剪强，而且他们也是有大文字的，只是他们出现在了合理的地方合理的位置。」

真正的病不是「有字」，是三件事：
  A. 文字承担了本该图形承担的信息（去掉字就看不懂）
  B. 版式不变化（30 镜同一套骨架 = PPT，PPT 至少每页版式还能换）
  C. 大字出现的位置不对（连续多镜都靠字撑场，没有轻重）

所以 v2 判据改成：**不管字号多大，问「这屏除了字还有什么」**。

  允许大字，条件是同时满足：
    ① 是「重音屏」不是「陈述屏」：文字块 ≤ 3 且总字数 ≤ 24（金句/数字/转折）
    ② 有非文字视觉元素共存：图形元素（svg path/circle/rect/line、canvas、
       带背景或边框的图形 div）≥ 8 个 —— 不许「纯底上飘一行字」
    ③ 不是「越靠字撑场」：整页文字面积 ≤ AREA_HARD，且大面积文字不得伴随成段文案

  判死的只有两种：
    · 大字孤悬：有 ≥120px 的字，却几乎没有图形元素（②不满足）
    · 成段陈述：某一块文字 ≥40 字（这是把字幕搬进画面）

L1 形态白名单（扩展了 statement）
--------------------------------
data / diagram / ui / icon / wordcloud / statement（重音屏）。
statement 是合法形态 —— 对标里金句屏就是它。它不能当饭吃，但必须有。

L3 运动预算：页面必须有 __seek 和 __motionRanges（这条由调用方保证，这里只查存在性）。

⚠ 阈值全是临时值，等对标拆完用真实片子校准（见方案 §5.9 v2）。

用法
----
    python -m ai.page_lint workbench/web/pages/_p0/shot_01.html
    python -m ai.page_lint workbench/web/pages/_p0/*.html --json
    python -m ai.page_lint <文件> --strict     # 有任何 error 返回码 1

设计取舍
--------
不做完整 HTML 解析：页面都是单文件、结构简单，正则足够，且不引入依赖。
不查字体文件、不查对比度、不查溢出 —— 那些靠抽帧回看（visual_check）更准。
这里只做"静态就能判死"的事。
"""
import argparse
import glob
import json
import os
import re
import sys

# ── 阈值：改这里就等于改判据（v2，临时值，待对标校准）────────────────
GIANT_PX    = 120    # 到这个字号就算「重音字」，必须有图形陪着
GIANT_MAX_BLOCKS = 3     # 重音屏最多几块文字
GIANT_MAX_CHARS  = 24    # 重音屏最多几个字（金句 24 字已经很长）
STMT_MAX_CHARS   = 40    # 单块文字到这个长度 = 把字幕搬进画面，判死
AREA_HARD   = 0.14   # 文字总面积硬上限（v1 的 6% 太严：一个 96px 数字就够了）
AREA_WARN   = 0.08   # 超过就提示「文字偏多」
LABEL_MAX   = 48     # 标签/节点名/轴刻度
NUM_MAX     = 160    # 图表数值（必须贴着图形）
DEBRIS_MIN  = 8      # 重音屏旁边至少要有的图形元素个数
SENT_CHARS  = "，。？！；：、"        # 出现即视为一句话（warn，不再一律判死）
SAFE_BOTTOM = 176    # 底部字幕安全带（与 theme.css 一致）
W, H        = 1920, 1080

# statement = 重音屏（金句/数字/转折）。它是合法形态，不是罪。
FORMS = {"data", "diagram", "ui", "icon", "wordcloud", "statement"}


def _strip_tags(html: str) -> str:
    """去掉 style/script/注释，避免把 CSS 里的数字当正文。"""
    s = re.sub(r"<script[\s\S]*?</script>", " ", html, flags=re.I)
    s = re.sub(r"<style[\s\S]*?</style>", " ", s, flags=re.I)
    s = re.sub(r"<!--[\s\S]*?-->", " ", s)
    return s


def _css_font_sizes(html: str):
    """收集 CSS 里声明的 font-size（含 .class 名，用于给出可读的报错位置）。"""
    out = []
    for m in re.finditer(r"([^{}]+)\{([^}]*)\}", html):
        sel, body = m.group(1).strip(), m.group(2)
        for fs in re.finditer(r"font-size\s*:\s*([0-9.]+)px", body):
            out.append((sel.split("\n")[-1].strip()[:48], float(fs.group(1)), "css"))
    return out


def _svg_texts(html: str):
    """SVG <text> 的字号直接写在属性上，单独抽。"""
    out = []
    for m in re.finditer(r"<text\b([^>]*)>([\s\S]*?)</text>", html, flags=re.I):
        attr, body = m.group(1), m.group(2)
        fs = re.search(r'font-size\s*=\s*"([0-9.]+)"', attr)
        size = float(fs.group(1)) if fs else 16.0
        txt = re.sub(r"<[^>]+>", "", body).strip()
        out.append((txt, size, "svg"))
    return out


def _script_bodies(html: str):
    """取出 <script> 内容，并去掉注释（注释里的中文长句不是画面文字）。"""
    out = []
    for m in re.finditer(r"<script[^>]*>([\s\S]*?)</script>", html, flags=re.I):
        s = m.group(1)
        s = re.sub(r"/\*[\s\S]*?\*/", " ", s)
        s = re.sub(r"(^|[^:\\])//[^\n]*", r"\1 ", s)
        out.append(s)
    return out


def _js_texts(html: str):
    """JS 里拼出来的文字（textContent / createTextNode）—— 静态 HTML 里看不见，
    但渲染时全在画面上。shot_03 的标签就是这种，不查这里等于放水。"""
    out = []
    for body in _script_bodies(html):
        for m in re.finditer(r"textContent\s*=\s*'([^']*)'", body):
            out.append((m.group(1).strip(), None, "js"))
        for m in re.finditer(r"createTextNode\(\s*'([^']*)'", body):
            out.append((m.group(1).strip(), None, "js"))
        # txt()/text() 这类辅助函数的中文字面量参数
        for m in re.finditer(r"\b(?:txt|text)\(\s*[^,]+,\s*[^,]+,\s*'([^']*)'", body):
            out.append((m.group(1).strip(), None, "js"))
        # 其余中文短串（数组里的 label、模板里的标签都在这）
        for m in re.finditer(r"'([^'\n]{1,20})'", body):
            t = m.group(1)
            if re.search(r"[\u4e00-\u9fff]", t):
                out.append((t.strip(), None, "js"))
    return [t for t in out if t[0]]


def _js_font_sizes(html: str):
    out = []
    for body in _script_bodies(html):
        for m in re.finditer(r"font-size['\"]?\s*,\s*['\"]\s*([0-9.]+)", body):
            out.append(float(m.group(1)))
    return out


def _html_texts(html: str):
    """HTML 正文文本节点（排除 svg text 已抓过的部分）。"""
    s = _strip_tags(html)
    s = re.sub(r"<[^>]+>", "\x00", s)          # 标签变分隔符
    out = []
    for piece in s.split("\x00"):
        t = piece.strip()
        if t:
            out.append((t, None, "html"))
    return out


def _visual_elements(html: str):
    """数「非文字视觉元素」—— 判断大字旁边到底有没有东西陪着。

    返回 (数量, 是否由 JS 循环生成)。
    第二个返回值很重要：`document.createElement` 写在 for 循环里时，
    源码里只出现一次，实际却可能是几百个（日历墙 30 格 × 4 片 = 134 个）。
    静态数不准，所以这种情况下不能据此判死，只能放行 + 提示目视复核。
    """
    n = 0
    n += len(re.findall(r"<path\b", html, re.I))
    n += len(re.findall(r"<(?:circle|rect|line|polygon|polyline|ellipse)\b", html, re.I))
    n += len(re.findall(r"<canvas\b", html, re.I))
    n += len(re.findall(r"<img\b", html, re.I))

    loop_created = False
    for body in _script_bodies(html):
        n += len(re.findall(r"createElementNS\([^,]+,\s*'(?:path|circle|rect|line|polygon|ellipse)'", body))
        n += len(re.findall(r"createElement\(\s*'div'\s*\)", body))
        n += len(re.findall(r"appendChild\(\s*(?:bar|dot|node|tile|cell|arc|ring|seg)\w*", body))
        # createElement 出现在循环体内 → 实际数量由循环决定，源码里数不准
        for m in re.finditer(r"(?:for\s*\(|\.forEach\s*\(|while\s*\()", body):
            if "createElement(" in body[m.start(): m.start() + 1200]:
                loop_created = True
                break
    return n, loop_created


def _area_ratio(items) -> float:
    """粗估文字面积：字数 × 字号² × 0.58（中文字面的经验填充率）。"""
    tot = 0.0
    for txt, size, _ in items:
        if not size or not txt:
            continue
        tot += len(txt) * (size ** 2) * 0.58
    return tot / (W * H)


def lint(path: str) -> dict:
    html = open(path, encoding="utf-8", errors="replace").read()
    errs, warns, info = [], [], []

    # ── L1 形态声明 ──
    m = re.search(r'<meta\s+name="shot-form"\s+content="([^"]+)"', html)
    form = m.group(1).strip() if m else ""
    if not form:
        errs.append("L1 缺 <meta name=\"shot-form\"> 形态声明"
                    "（data/diagram/ui/icon/wordcloud/statement 之一）")
    elif form not in FORMS:
        errs.append(f"L1 形态 '{form}' 不在白名单 {sorted(FORMS)} 内")

    if not re.search(r"window\.__seek\s*=", html):
        errs.append("L3 缺 window.__seek（渲染器驱动不了这个页面）")
    if not re.search(r"window\.__motionRanges\s*=", html) and form != "wordcloud":
        warns.append("L3 缺 window.__motionRanges（film.js 的运动区间声明）")

    # ── 收集所有"会出现在画面上"的文字 ──
    svg_t  = _svg_texts(html)
    html_t = _html_texts(html)
    js_t   = _js_texts(html)
    sizes  = _css_font_sizes(html)
    js_sizes = _js_font_sizes(html)

    # ── 先数图形：后面所有「大字有没有资格」的判断都靠它 ──
    vis, vis_looped = _visual_elements(html)
    info.append({"visual_elements": vis, "graphics_by_js_loop": vis_looped})

    # 字号硬上限：超过 NUM_MAX 的，不管什么形态都是事故（不是重音）
    for sel, size, _ in sizes:
        if size > NUM_MAX:
            errs.append(f"字号 {size:g}px 超过硬上限 {NUM_MAX}px（{sel}）")
    for size in js_sizes:
        if size > NUM_MAX:
            errs.append(f"JS 动态字号 {size:g}px 超过硬上限 {NUM_MAX}px")

    # 哪些是「重音字」（≥GIANT_PX）
    giant = [s for _, s, _ in svg_t if s and s >= GIANT_PX] + \
            [s for s in js_sizes if s >= GIANT_PX] + \
            [s for _, s, _ in sizes if s >= GIANT_PX]

    # ── 文本内容：v2 只判两种死 ──
    stmt, sent, cn_long = [], [], []
    for txt, size, src in svg_t + html_t + js_t:
        if len(txt) >= STMT_MAX_CHARS:
            stmt.append(txt)
        if re.search("[" + SENT_CHARS + "]", txt):
            sent.append(txt)
        if any(len(c) > 12 for c in re.findall(r"[\u4e00-\u9fff]+", txt)):
            cn_long.append(txt)

    if stmt:
        errs.append(f"单块文字 ≥{STMT_MAX_CHARS} 字：{stmt[:2]} —— 这是把字幕搬进画面")
    # 「大字孤悬」只对 statement（重音屏）生效。
    # ui / data / diagram / icon 天生就是图形或数据为主：账单、报表、界面模拟里
    # 文字本来就是内容本身，拿这条去卡会把对的页面判死（实测误伤 shot_01 账单）。
    if form == "statement" and giant and vis < DEBRIS_MIN:
        if vis_looped:
            warns.append(f"大字旁图形静态只数到 {vis} 个，但页面用 JS 循环生成图形，"
                         f"静态数不准 —— 已放行，请以渲染帧目视为准")
        else:
            errs.append(f"大字孤悬：字号 {max(giant):g}px，画面却只有 {vis} 个图形元素"
                        f"（要求 ≥{DEBRIS_MIN}）—— 大字是视觉重音，不能是画面主体")
    if sent and vis < DEBRIS_MIN and not vis_looped:
        errs.append(f"成句文字且无图形陪衬：{sent[:2]} —— 纯字陈述屏")
    elif sent:
        warns.append(f"画面有成句文字 {sent[:2]}（有 {vis} 个图形陪着，允许；但别连续多镜这么写）")
    if cn_long:
        warns.append(f"较长的中文短语 {cn_long[:2]} —— 确认它是金句，不是句子")

    if len(giant) > GIANT_MAX_BLOCKS:
        warns.append(f"重音字出现 {len(giant)} 处（> {GIANT_MAX_BLOCKS}）—— 重音多了就不再是重音")

    # 文字面积
    all_items = [(t, s, src) for t, s, src in svg_t if s] + \
                [(t, self_size(html, src), src) for t, _, src in html_t if t] + \
                [(t, (max(js_sizes) if js_sizes else 36.0), src) for t, _, src in js_t]
    ratio = _area_ratio(all_items)
    info.append({"text_area_ratio": round(ratio, 4), "svg_texts": len(svg_t),
                 "html_texts": len(html_t), "js_texts": len(js_t)})
    hard = 0.40 if form == "wordcloud" else AREA_HARD
    if ratio > hard:
        errs.append(f"文字面积占比 {ratio:.1%} 超过 {hard:.0%} —— 画面主体变成文字了")
    elif ratio > AREA_WARN:
        warns.append(f"文字面积占比 {ratio:.1%}（> {AREA_WARN:.0%}）—— 这屏靠字撑场，"
                     f"确认旁边有图形在承担信息")

    # ── L2 字幕安全带 ──
    for pat, label in ((r"[;{\s]bottom\s*:\s*([0-9]+)px", "bottom"),
                       (r"\by\s*=\s*\"([0-9.]+)\"", "svg y")):
        for mm in re.finditer(pat, html):
            v = float(mm.group(1))
            if label == "svg y" and v > H - SAFE_BOTTOM:
                errs.append(f"L2 svg 文字/图形落在字幕安全带内（y={v:g} > {H-SAFE_BOTTOM}）")
            elif label == "bottom" and v < SAFE_BOTTOM:
                warns.append(f"L2 有元素距底 {v:g}px，小于字幕安全带 {SAFE_BOTTOM}px")

    return {"file": os.path.basename(path), "form": form or "(未声明)",
            "ok": not errs, "errors": errs, "warnings": warns, "info": info}


def self_size(html: str, src: str) -> float:
    """HTML 文本没有行内字号时，用 CSS 里最小的一档兜底（保守：宁大勿小）。"""
    ss = [float(m.group(1)) for m in re.finditer(r"font-size\s*:\s*([0-9.]+)px", html)]
    return min(ss) if ss else 32.0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("paths", nargs="+")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--strict", action="store_true")
    a = ap.parse_args()

    files = []
    for p in a.paths:
        files.extend(sorted(glob.glob(p)) or [p])

    results = [lint(f) for f in files if os.path.isfile(f)]
    if a.json:
        print(json.dumps(results, ensure_ascii=False, indent=1))
    else:
        for r in results:
            mark = "PASS" if r["ok"] else "FAIL"
            print(f"[{mark}] {r['file']}  form={r['form']}")
            for e in r["errors"]:
                print("   ✗ " + e)
            for w in r["warnings"]:
                print("   · " + w)
            for i in r["info"]:
                if "text_area_ratio" not in i:
                    continue
                print(f"   文字面积 {i['text_area_ratio']:.1%}"
                      f"（svg {i['svg_texts']} / html {i['html_texts']} / js {i['js_texts']} 块）")
        bad = [r for r in results if not r["ok"]]
        print(f"\n{len(results)-len(bad)}/{len(results)} 通过")
        if bad and a.strict:
            sys.exit(1)


if __name__ == "__main__":
    main()
