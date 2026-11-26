"""把外部 GitHub 项目的视觉主题导入成「基础模板」（冷启动兜底用）。

为什么需要这个文件（2026-11-25 10:04 用户拍板）：
  11-24 22:15 清空的是**他拍脑袋定的** 11 个版式 + 6 个零件；
  但从 GitHub 拉的 garden-skills 里那 23 套主题是**别人做好的通用资产**，
  属于「基础模板 / 基础组件」，作用是让手上一张对标片都没有的新用户
  也能立刻出片。清空 ≠ 不用，装了就装上，能被 AI 调到才算数。

它只做一件事：themes/*/tokens.css → library/form_*.json + 风格库条目。
不改 scene.js 的几何（那是投喂学来的），也不碰任何字幕排版逻辑。

用法：
    python ai/import_basics.py                 # 导入/更新全部
    python ai/import_basics.py --list          # 只看能导什么
    python ai/import_basics.py --src <目录>     # 换源（默认 garden-skills）
"""
import argparse
import glob
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

DEFAULT_SRC = ("D:/WorkBuddy工作空间/github项目检索/_ref/garden-skills/"
               "skills/web-video-presentation/themes")
LIB = os.path.join(ROOT, "library")

# 语义变量 → 我们的 palette 键。缺一个就整条跳过（宁缺勿造）。
VAR_MAP = {
    "bg": ("--shell", "--paper", "--bg"),
    "ink": ("--text", "--ink", "--fg"),
    "sub": ("--text-mute", "--text-2", "--mute"),
    "acc": ("--accent",),
    "rule": ("--rule", "--line"),
}


def _css_vars(path):
    """把 :root{...} 里的 --x: y; 读成 {--x: y}。"""
    try:
        s = open(path, encoding="utf-8").read()
    except Exception:
        return {}
    return {m.group(1): m.group(2).strip()
            for m in re.finditer(r"(--[\w-]+)\s*:\s*([^;]+);", s)}


def _pick(vars_, keys):
    for k in keys:
        v = vars_.get(k)
        if v:
            # 只认纯色值：#xxx / rgb() / rgba()
            if v.startswith("#") or v.startswith("rgb"):
                return v
    return ""


def _hex2rgb(c):
    """#rrggbb → (r,g,b)。非 hex 返回 None（亮度判断就跳过）。"""
    if not c or not c.startswith("#"):
        return None
    h = c.lstrip("#")
    if len(h) == 3:
        h = "".join(ch * 2 for ch in h)
    if len(h) < 6:
        return None
    try:
        return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
    except ValueError:
        return None


def _is_dark(c):
    rgb = _hex2rgb(c)
    if not rgb:
        return None
    r, g, b = rgb
    return (0.2126 * r + 0.7152 * g + 0.0722 * b) < 128


def _luma(c):
    rgb = _hex2rgb(c)
    if not rgb:
        return None
    r, g, b = rgb
    return (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255.0


def _pair(bg, ink, surface):
    """确保「底色 + 字色」是一对能读的，否则整条模板等于不能用。

    坑（实测 bauhaus-bold）：--shell 是舞台深底 #1a1a1a，--surface 是米白卡片，
    --text 是黑色 —— 黑字是配卡片用的。直接拿 shell 当底 + text 当字色，
    就是黑字压黑底，谁看都是糊的。
    规则：底和字同侧（都暗/都亮）→ 换成 --surface 当底；还同侧 → 字色取反。
    """
    lb, li = _luma(bg), _luma(ink)
    if lb is not None and li is not None and (lb < 0.5) == (li < 0.5) and surface:
        bg, lb = surface, _luma(surface)
    if lb is not None and li is not None and (lb < 0.5) == (li < 0.5):
        ink = "#f5f5f5" if lb < 0.5 else "#111111"
    return bg, ink


def _blurb(path):
    """取 tokens.css 头部注释的第一句人话，当风格说明。原样英文，不自己翻译。"""
    try:
        s = open(path, encoding="utf-8").read()
    except Exception:
        return ""
    m = re.search(r"/\*+\s*(.*?)\*/", s, re.S)
    if not m:
        return ""
    lines = [ln.strip(" *\t") for ln in m.group(1).splitlines()]
    lines = [ln for ln in lines if ln and not ln.startswith("─")]
    # 第一行是 "Theme · xxx"，跳过；取下一句有内容的
    for ln in lines[1:]:
        if len(ln) > 6:
            return ln[:140]
    return (lines[0] if lines else "")[:140]


def scan(src):
    """扫出一批可导入的主题：[(slug, form_dict)]。"""
    out = []
    for d in sorted(glob.glob(os.path.join(src, "*"))):
        if not os.path.isdir(d):
            continue
        tk = os.path.join(d, "tokens.css")
        if not os.path.exists(tk):
            continue
        v = _css_vars(tk)
        bg, ink, acc = _pick(v, VAR_MAP["bg"]), _pick(v, VAR_MAP["ink"]), _pick(v, VAR_MAP["acc"])
        if not (bg and ink and acc):
            continue
        bg, ink = _pair(bg, ink, _pick(v, ("--surface", "--surface-2", "--card")))
        slug = os.path.basename(d)
        dark = _is_dark(bg)
        form = {
            "name": "主题·" + slug,
            "canvas": {"w": 1920, "h": 1080},
            "palette": {
                "bg": bg,
                "ink": ink,
                "acc": acc,
                "sub": _pick(v, VAR_MAP["sub"]) or ink,
            },
            # 字幕：色跟着主题的正文色，位置用统一口径（口播字幕是唯一必读信息，
            # 不跟着每个主题各飘一个位置——位置来自投喂，不来自主题色板）。
            "caption": {
                "show": True, "x": 5, "y": 86, "max_w": 88,
                "size": 3.6, "color": ink, "weight": 700,
                "bg": None, "align": "left",
            },
            "subtitle": {"show": False},
            "decor": [],
            # 标记：基础模板（不是投喂学来的）。render 的 auto 冷启动会拿它兜底。
            "_preset": "theme-" + slug,
            "_basic": True,
            "_source": {
                "repo": "github: garden-skills",
                "path": "skills/web-video-presentation/themes/" + slug + "/tokens.css",
                "kind": "external-basic-template",
            },
            "_desc": _blurb(tk),
            "_dark": dark,
        }
        out.append((slug, form))
    return out


def _style_id(slug):
    return "st_basic_" + re.sub(r"[^a-z0-9]+", "_", slug.lower()).strip("_")


def install(src=DEFAULT_SRC, quiet=False):
    from workbench import store as S
    items = scan(src)
    if not items:
        print("没扫到可导入的主题（检查 --src 是否正确）")
        return []
    os.makedirs(LIB, exist_ok=True)
    made = []
    for slug, form in items:
        fn = "form_" + form["name"].replace("/", "_") + ".json"
        fp = os.path.join(LIB, fn)
        json.dump(form, open(fp, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
        rel = "library/" + fn
        it = S.upsert_style(_style_id(slug), {
            "name": form["name"],
            "desc": form["_desc"] or "外部项目主题（基础模板）",
            "source": "garden-skills · themes/" + slug,
            "forms": [rel],
            "codes": [], "rules": [], "parts": [],
            "is_template": True,          # 基础模板：冷启动兜底，不是学来的
            "dark": form["_dark"],
        })
        made.append(it)
    if not quiet:
        dark = sum(1 for _s, f in items if f["_dark"])
        print("导入 %d 套基础主题（深色 %d / 浅色 %d）→ %s"
              % (len(made), dark, len(made) - dark, LIB))
    return made


def main():
    ap = argparse.ArgumentParser(description="外部主题 → 基础模板")
    ap.add_argument("--src", default=DEFAULT_SRC, help="themes 目录")
    ap.add_argument("--list", action="store_true", help="只列出，不写入")
    a = ap.parse_args()
    if a.list:
        for slug, f in scan(a.src):
            print("%-20s %-6s bg=%s acc=%s  %s"
                  % (slug, "深色" if f["_dark"] else "浅色",
                     f["palette"]["bg"], f["palette"]["acc"], f["_desc"][:60]))
        return
    install(a.src)


if __name__ == "__main__":
    main()
