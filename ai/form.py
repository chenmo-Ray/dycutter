# -*- coding: utf-8 -*-
"""
ai/form.py —— 版式提炼：从对标关键帧里读出一份「能直接渲染的版式参数」

它跟 ai/reverse.py 的分工：
    reverse 拆的是「零件」——一段动效的代码（怎么进场、怎么翻转），偏行为。
    form    读的是「版式」——标题放哪、多大、什么颜色、字幕压在哪、背景多暗，
            纯参数，不写代码。
    为什么分开：零件是给渲染引擎用的，版式是给「画面台」实时预览用的。
    只学零件不学版式，画面台永远是中性占位（2026-11-24 用户点名要补这块）。

★ 提示词原则（和 distill / reverse 一致）：只约束输出形状，不写死推理步骤。
★ 铁律：看不出精确数值就写保守值，宁可像 80% 也不要编一个精确到小数点的假数。
"""
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

try:
    from ai import llm
except ImportError:                                  # 直接跑脚本时
    import llm

IMG_EXT = (".png", ".jpg", ".jpeg", ".webp")

SYSTEM = """你是版式设计师。用户给你几张对标视频的关键帧，你要读出的只有一件事：
**这一句话的画面是怎么摆的**——不是拆动效，是量版式。

四条规矩：
1. 所有位置和尺寸都用「占画面的百分比」（0-100，左上角为原点），不要给像素。
2. 颜色给 hex。背景不是纯色就给最接近的那一个 hex，并在 note 里说明有渐变/图片。
3. 读不出来的项，用保守默认值填，不要留空、不要编精确值。
4. 不要输出思考过程，直接给 JSON。"""

SKELETON = """{
  "name": "这个版式的名字（6-12 字，说清风格，例如：暗底大字·左侧竖栏）",
  "canvas": {"w": 1920, "h": 1080},
  "palette": {
    "bg": "#0d0d12",
    "ink": "#f5f5f5",
    "acc": "#4d8dff",
    "sub": "#9aa0aa"
  },
  "title": {
    "x": 8, "y": 18, "max_w": 62,
    "size": 8.5,
    "weight": 800,
    "line_h": 1.28,
    "tracking": -1,
    "align": "left",
    "color": "#f5f5f5",
    "case": "none"
  },
  "subtitle": {
    "show": true,
    "x": 8, "y": 38, "max_w": 55,
    "size": 3.2, "color": "#9aa0aa", "weight": 400
  },
  "caption": {
    "show": true,
    "x": 50, "y": 84, "max_w": 78,
    "size": 3.6, "color": "#ffffff", "weight": 600,
    "bg": "rgba(0,0,0,.42)",
    "align": "center"
  },
  "decor": [
    {"kind": "bar", "x": 8, "y": 34, "w": 0.45, "h": 14, "color": "#4d8dff"}
  ],
  "notes": "一句话说清这套版式的规矩（比如：标题永远压在左上三分之一，字幕永远居中压底）",
  "evidence": ["f01.jpg"]
}"""


def _b64(path):
    import base64
    with open(path, "rb") as f:
        return base64.b64encode(f.read()).decode()


def _pick(frames, limit=8):
    """帧多了就均匀抽，别把 12 张全塞进去——多出来的只是变贵，不会更准。"""
    frames = [f for f in (frames or []) if str(f).lower().endswith(IMG_EXT)]
    if len(frames) <= limit:
        return frames
    step = len(frames) / float(limit)
    return [frames[int(i * step)] for i in range(limit)]


def learn(frames, name="", reverse_data=None, llm_obj=None):
    """从关键帧读出一份版式参数。返回 dict（失败时带 _parse_error）。"""
    l = llm_obj or llm.get("reverse")       # 同一个多模态环节，不新开模型位
    use = _pick(frames, 8)
    if not use:
        return {"_parse_error": True, "_raw": "没有可用关键帧"}

    hint = ""
    if reverse_data:
        toks = (reverse_data or {}).get("tokens") or {}
        if toks:
            hint = ("\n参考（另一个环节拆出的设计变量，只能用来对齐颜色/字体，"
                    "不能整段照抄）：" + json.dumps(toks, ensure_ascii=False)[:800])

    content = [{
        "type": "text",
        "text": f"""版式名（可空）：{name or "未命名"}

这是对标视频的 {len(use)} 张关键帧。请读出这套版式的参数。

严格照这个骨架输出一个 JSON 对象，键名不许改、不许少：
{SKELETON}
{hint}
""",
    }]
    for fp in use:
        content.append({"type": "image_url",
                        "image_url": {"url": "data:image/jpeg;base64," + _b64(fp)}})

    r = l.chat([
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": content},
    ], json_mode=True)

    txt = (r.get("text") or "").strip()
    txt = re.sub(r"^```(?:json)?\s*", "", txt)
    txt = re.sub(r"\s*```$", "", txt)
    try:
        d = json.loads(txt)
    except Exception:
        return {"_parse_error": True, "_raw": txt[:2000]}

    d.setdefault("evidence", [os.path.basename(use[0])])
    if name and not d.get("name"):
        d["name"] = name
    return _clamp(d)


def _num(v, lo, hi, dflt):
    try:
        f = float(v)
    except Exception:
        return dflt
    return max(lo, min(hi, f))


def _clamp(d):
    """把模型给的数收进合法区间。

    为什么要收：模型偶尔会给 size:85（当成 85px）或 x:380（当成像素）。
    收进 0-100 之后，最坏结果是版式难看，不会整个画面被推到框外变成空白。
    """
    def box(o):
        if not isinstance(o, dict):
            return {}
        for k, lo, hi, dflt in (("x", -20, 110, 8), ("y", -20, 110, 18),
                                ("max_w", 5, 100, 60)):
            if k in o:
                o[k] = _num(o.get(k), lo, hi, dflt)
        if "size" in o:
            o["size"] = _num(o.get("size"), 1.2, 22, 6)
        return o

    for k in ("title", "subtitle", "caption"):
        if isinstance(d.get(k), dict):
            d[k] = box(d[k])
    decor = d.get("decor")
    if isinstance(decor, list):
        d["decor"] = [x for x in decor if isinstance(x, dict)][:6]
    return d


def save_form(data, name, out_dir=None, frames=None):
    """写进 library/：form_<slug>.json（渲染直接吃它）。返回落盘路径。"""
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    out_dir = out_dir or os.path.join(root, "library")
    os.makedirs(out_dir, exist_ok=True)
    slug = re.sub(r"[\\/:*?\"<>|\s]+", "_", (name or "form").strip())[:40] or "form"
    fp = os.path.join(out_dir, "form_%s.json" % slug)
    with open(fp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    return fp


# ── 内置风格预设（抄语法，不抄色值）─────────────────────────────────
# 来源：garden-skills/motion-showreel/references/styles/
#   swiss-editorial.md / data-motion.md / kinetic-brutalist.md
# 只填**画面台真会读的字段**（palette / title / subtitle / caption / decor，
# 见 workbench/web/cut.js 的 formFrame）。写进去画不出来的键＝撒谎，不写。
#
# 三条硬规矩（来自那三份 md，已核对过不是我的发挥）：
#   · 一个画面只有一处带信号色 → decor 里只留一个 acc 色的元素
#   · decor 面积 >1200 会被画面台整块跳过（防埋字），所以只给细线/窄条
#   · 字距在预览里是 px（cut.js 直接写 letter-spacing:Npx），不是 em，别按比例理解
#
# ★ 边界（别对外说成"成片也这样"）：这套参数只驱动**画面台预览**。
#   成片的底色仍由 design/render.py 的 make_bg 决定，字幕样式由 design/overlay.py 决定，
#   两边还没打通。它现在的身份是「版式样机」，不是「成片预设」。

PRESETS = {
    "swiss-editorial": {
        "name": "瑞士编辑·纸底红点",
        "canvas": {"w": 1920, "h": 1080},
        "palette": {"bg": "#EAE9E5", "ink": "#111111", "acc": "#E30613", "sub": "#5F5C57"},
        "title": {"x": 8, "y": 16, "max_w": 58, "size": 9.4, "weight": 800,
                  "line_h": 1.08, "tracking": -2, "align": "left",
                  "color": "#111111", "case": "none"},
        "subtitle": {"show": False, "x": 8, "y": 44, "max_w": 30,
                     "size": 2.4, "color": "#5F5C57", "weight": 400},
        "caption": {"show": True, "x": 8, "y": 86, "max_w": 62, "size": 3.4,
                    "color": "#111111", "weight": 600,
                    "bg": "rgba(234,233,229,.82)", "align": "left"},
        "decor": [
            {"kind": "bar",  "x": 6.2, "y": 16, "w": 0.32, "h": 22, "color": "#E30613"},
            {"kind": "rule", "x": 8, "y": 12, "w": 84, "h": 0.14, "color": "#111111"},
            {"kind": "rule", "x": 8, "y": 80, "w": 84, "h": 0.12, "color": "#111111"},
        ],
        "notes": "纸底墨字，只有信号红一处带色；全部左对齐贴网格；极端尺寸对比（巨字 vs 小注）。"
                 "字距只在大字号成立，中文再压就撞字 —— 提示词里别写“−2% 字距”，做不到。"
                 "副标默认关：画面台没有真副标数据，开了就是把同一句显示两遍。",
        "source": "garden-skills/motion-showreel/swiss-editorial",
        "_preset": "swiss-editorial",
        "evidence": [],
    },
    "data-motion": {
        "name": "数据动态·一柱一事实",
        "canvas": {"w": 1920, "h": 1080},
        "palette": {"bg": "#FAFAF7", "ink": "#1A1A1A", "acc": "#E4572E", "sub": "#6E6B66"},
        "title": {"x": 8, "y": 22, "max_w": 50, "size": 7.2, "weight": 700,
                  "line_h": 1.18, "tracking": -1, "align": "left",
                  "color": "#1A1A1A", "case": "none"},
        "subtitle": {"show": False, "x": 8, "y": 40, "max_w": 42,
                     "size": 2.6, "color": "#6E6B66", "weight": 400},
        "caption": {"show": True, "x": 8, "y": 88, "max_w": 68, "size": 3.2,
                    "color": "#1A1A1A", "weight": 600,
                    "bg": "rgba(250,250,247,.85)", "align": "left"},
        "decor": [
            {"kind": "bar",  "x": 8, "y": 66, "w": 1.2, "h": 18, "color": "#E4572E"},
            {"kind": "rule", "x": 8, "y": 84, "w": 68, "h": 0.10, "color": "#BDBAB3"},
            {"kind": "rule", "x": 8, "y": 74, "w": 68, "h": 0.08, "color": "#D8D5CF"},
        ],
        "notes": "去装饰，颜色只表语义（高亮/其他），最多两个语义色；标签贴数据不图例；"
                 "关键数字至少停 2.5 秒；数据必须来自用户，示意要标“示意数据”。",
        "source": "garden-skills/motion-showreel/data-motion",
        "_preset": "data-motion",
        "evidence": [],
    },
    "kinetic-brutalist": {
        "name": "粗野排版·出血巨字",
        "canvas": {"w": 1920, "h": 1080},
        "palette": {"bg": "#0A0A0A", "ink": "#F4F4F4", "acc": "#E8FF00", "sub": "#8A8A8A"},
        "title": {"x": -4, "y": 6, "max_w": 108, "size": 15.5, "weight": 900,
                  "line_h": 0.86, "tracking": -4, "align": "left",
                  "color": "#F4F4F4", "case": "none"},
        "subtitle": {"show": False, "x": 4, "y": 66, "max_w": 44,
                     "size": 2.8, "color": "#8A8A8A", "weight": 700},
        "caption": {"show": True, "x": 4, "y": 86, "max_w": 88, "size": 3.8,
                    "color": "#0A0A0A", "weight": 800,
                    "bg": "rgba(232,255,0,.90)", "align": "left"},
        "decor": [
            {"kind": "rule", "x": 0, "y": 74, "w": 100, "h": 1.6, "color": "#F4F4F4"},
            {"kind": "bar",  "x": 4, "y": 60, "w": 8, "h": 0.5, "color": "#E8FF00"},
        ],
        "notes": "字就是画面：巨字出血、一屏一词、每屏最多两色；每词至少停 0.4–0.5 秒，"
                 "关键句要停到读得完；全片必须有慢下来的地方，否则“狠”就没有了。",
        "source": "garden-skills/motion-showreel/kinetic-brutalist",
        "_preset": "kinetic-brutalist",
        "evidence": [],
    },
}


def preset(key):
    """取一套预设（深拷贝，调用方改了不影响内置）。"""
    import copy
    if key not in PRESETS:
        raise KeyError("没有这套预设：%s（可选：%s）" % (key, "、".join(PRESETS)))
    return copy.deepcopy(_clamp(copy.deepcopy(PRESETS[key])))


def install_presets(keys=None, out_dir=None, mount=None):
    """把预设写成 library/form_<名字>.json 并登记进风格库（默认**不挂载**）。

    为什么不自动挂载：挂载决定画面台画哪一套，替他改等于抢方向盘。
    要立刻看见就显式给 mount=<key>，那时只挂这一套、其余全撤，结果确定。
    """
    from workbench import store                      # 只在安装时需要，别让 import 拖慢提炼路径
    keys = keys or list(PRESETS)
    out = []
    sid_of = {}
    for k in keys:
        f = preset(k)
        fp = save_form(f, f["name"], out_dir=out_dir)
        rel = os.path.relpath(fp, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        sid = "st_preset_" + k.replace("-", "_")
        sid_of[k] = sid
        store.upsert_style(sid, {
            "name": f["name"],
            "desc": f["notes"],
            "source": f["source"],
            "forms": [rel.replace("\\", "/")],
            "is_template": False,
            "mounted": False,
        })
        out.append((k, fp, rel))
    if mount:
        # 挂载是「画面台画哪一套」的开关，全库只能有一个答案：
        # 只挂目标、其余全撤，否则 _active_form 按插入顺序取第一个，
        # 会出现「明明挂上了，画面台还是旧的那套」—— 看起来像没生效。
        # mount 可以是预设 key，也可以直接给任意风格 id（比如回挂学来的那套）。
        want_id = ("st_preset_" + mount.replace("-", "_")) if mount in PRESETS else mount
        d = store.get_styles()
        for it in d["items"]:
            want = (it.get("id") == want_id)
            if bool(it.get("mounted")) != want:
                store.toggle_style_mount(it["id"], want)
    return out


def main():
    import argparse
    ap = argparse.ArgumentParser(description="版式提炼：关键帧 → 版式参数")
    ap.add_argument("--frames", default="", help="关键帧目录（提炼模式必填）")
    ap.add_argument("--name", default="", help="版式名")
    ap.add_argument("--list", action="store_true", help="列出内置风格预设")
    ap.add_argument("--preset", default="", help="打印一套内置预设的 JSON")
    ap.add_argument("--install", default="", help="安装预设：all 或某个 key")
    ap.add_argument("--mount", default="", help="安装并只挂载这套（画面台立刻按它画）")
    a = ap.parse_args()

    if a.list:
        for k, v in PRESETS.items():
            print("%-18s %s" % (k, v["name"]))
        return
    if a.preset:
        print(json.dumps(preset(a.preset), ensure_ascii=False, indent=2))
        return
    if a.install or a.mount:
        keys = None if (a.install in ("", "all")) else [a.install]
        if a.mount and a.install in ("", "all"):
            keys = list(PRESETS)
        for k, fp, rel in install_presets(keys, mount=(a.mount or None)):
            print("装好 %-18s → %s" % (k, rel))
        if a.mount:
            print("已挂载：%s（其余预设已撤）" % a.mount)
        return

    if not a.frames:
        ap.error("提炼模式要给 --frames；或者用 --list / --preset / --install")
    fs = [os.path.join(a.frames, n) for n in sorted(os.listdir(a.frames))
          if n.lower().endswith(IMG_EXT)]
    d = learn(fs, a.name)
    if d.get("_parse_error"):
        print(d["_raw"][:600])
        raise SystemExit(1)
    print(json.dumps(d, ensure_ascii=False, indent=2))
    print("落盘：" + save_form(d, a.name or d.get("name") or "form"))


if __name__ == "__main__":
    main()
