# -*- coding: utf-8 -*-
"""ai/cover.py —— 封面图岗（2026-11-27 新立，第 9 岗）。

职责（他 2026-11-27 拍板「封面图都要」）：抖音封面直接决定点击率，
片子再好封面不行等于白发。流程：
  1. 从成片抽帧（35% 处，通常是钩子高能帧）当底图；没成片就用分镜
     palette 渐变兜底
  2. LLM 看标题+段落构成出封面文案：主标题（≤10字爆点）/副标题/角标
  3. HTML 版式（1080×1440 竖版，大字压暗底）→ snap_logo.js 同款引擎
     截图 → cover/cover.png + cover.json
封面文字直接压底图——这是抖音封面惯例（大字+人物/画面底），不是分镜
示意图（那是设计稿），两者别混。
"""
import json
import os
import subprocess

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
W, H = 1080, 1440


def _latest_film(proj):
    cands = []
    for f in os.listdir(proj) if os.path.isdir(proj) else []:
        if f.startswith("film_") and f.endswith(".mp4"):
            p = os.path.join(proj, f)
            cands.append((os.path.getmtime(p), p))
    return sorted(cands)[-1][1] if cands else None


def _grab_frame(film, out_png):
    """35% 处抽一帧当底图。失败返回 False。"""
    try:
        d = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "default=nw=1:nk=1", film],
            capture_output=True, text=True, timeout=15).stdout.strip()
        t = max(0.5, float(d) * 0.35)
    except Exception:
        t = 3.0
    r = subprocess.run(
        ["ffmpeg", "-v", "error", "-ss", "%.2f" % t, "-i", film,
         "-frames:v", "1", "-q:v", "2", out_png, "-y"],
        capture_output=True, timeout=60)
    return os.path.isfile(out_png)


def _copy(llm, proj):
    """LLM 出封面文案。失败给机械兜底（标题直上）。"""
    script_p = os.path.join(proj, "script.json")
    brief = ""
    try:
        doc = json.load(open(script_p, encoding="utf-8"))
        roles = [s.get("role", "") for s in doc.get("segments") or []]
        first = (doc.get("segments") or [{}])[0].get("text", "")[:80]
        brief = "标题：%s\n段落构成：%s\n开场：%s" % (
            doc.get("title", ""), "→".join(roles), first)
    except Exception:
        pass
    r = llm.chat([{"role": "user", "content":
        "你是抖音封面文案师。给这条视频出封面三件套：\n"
        "主标题 ≤10 字（数字/悬念/对比，直接给点击的理由，别写成普通标题）；\n"
        "副标题 ≤16 字（补一刀，制造缺口）；角标 ≤6 字（比如「3 招」「亲测」）。\n"
        "视频信息：%s\n\n只输出 JSON："
        '{"headline": "主标题", "sub": "副标题", "badge": "角标"}' % brief[:800]}],
        json_mode=True)
    try:
        d = json.loads(r)
        out = {"headline": str(d.get("headline", ""))[:14],
               "sub": str(d.get("sub", ""))[:20],
               "badge": str(d.get("badge", ""))[:8]}
        if out["headline"]:
            return out
    except Exception:
        pass
    title = ""
    try:
        title = json.load(open(script_p, encoding="utf-8")).get("title", "")[:12]
    except Exception:
        pass
    return {"headline": title or "点开看", "sub": "", "badge": ""}


def _palette(proj):
    try:
        doc = json.load(open(os.path.join(proj, "storyboard.json"), encoding="utf-8"))
        p = doc.get("palette") or {}
        return str(p.get("bg", "#10131a")), str(p.get("accent", "#e5484d"))
    except Exception:
        return "#10131a", "#e5484d"


def make_cover(proj, llm):
    """出封面。返回 dict 给工具层回话；产物 cover/cover.png。"""
    out_dir = os.path.join(proj, "cover")
    os.makedirs(out_dir, exist_ok=True)
    copy = _copy(llm, proj)
    bg, accent = _palette(proj)
    frame = os.path.join(out_dir, "base.jpg")
    film = _latest_film(proj)
    has_pic = bool(film and _grab_frame(film, frame))
    if has_pic:
        bg_layer = ('<img src="base.jpg" style="position:absolute;inset:0;'
                    'width:100%%;height:100%%;object-fit:cover">'
                    '<div style="position:absolute;inset:0;'
                    'background:linear-gradient(to top, rgba(6,8,14,.92) 22%%, '
                    'rgba(6,8,14,.45) 55%%, rgba(6,8,14,.25))"></div>')
    else:
        bg_layer = ('<div style="position:absolute;inset:0;background:'
                    'radial-gradient(120%% 90%% at 30%% 15%%, %s33, %s 62%%)"></div>'
                    '<div style="position:absolute;inset:0;background:'
                    'linear-gradient(160deg, transparent 40%%, %s22)"></div>'
                    % (accent, bg, accent))
    html = """<!DOCTYPE html><html><head><meta charset="utf-8"><style>
body{margin:0;background:#000}
.cover{position:relative;width:%dpx;height:%dpx;overflow:hidden;
  font-family:'Microsoft YaHei','PingFang SC',sans-serif}
.badge{position:absolute;left:64px;top:70px;background:%s;color:#fff;
  font-size:44px;font-weight:800;padding:10px 34px;border-radius:99px;
  letter-spacing:.06em}
.hl{position:absolute;left:64px;right:64px;bottom:330px;color:#fff;
  font-size:128px;font-weight:900;line-height:1.24;letter-spacing:.02em;
  text-shadow:0 6px 30px rgba(0,0,0,.6)}
.hl em{font-style:normal;color:%s}
.sub{position:absolute;left:64px;right:64px;bottom:220px;color:#fff;
  opacity:.92;font-size:52px;font-weight:600;line-height:1.4}
</style></head><body><div class="cover">%s
<div class="badge">%s</div>
<div class="hl">%s</div>
<div class="sub">%s</div></div></body></html>""" % (
        W, H, accent, accent, bg_layer,
        copy["badge"],
        copy["headline"].replace("<", "&lt;"),
        copy["sub"].replace("<", "&lt;"))
    html_p = os.path.join(out_dir, "cover.html")
    with open(html_p, "w", encoding="utf-8") as f:
        f.write(html)
    png = os.path.join(out_dir, "cover.png")
    uri = os.path.abspath(html_p).replace("\\", "/")
    subprocess.run(["node", os.path.join(ROOT, "engine", "snap_logo.js"),
                    "file:///" + uri, png, "--selector", ".cover",
                    "--wait", "500", "--w", str(W), "--h", str(H)],
                   cwd=ROOT, timeout=90, capture_output=True)
    if not os.path.isfile(png):
        return {"ok": False, "error": "封面渲染失败（snap_logo 无输出）"}
    meta = dict(copy)
    meta.update({"bg": bg, "accent": accent, "base": "frame" if has_pic else "gradient",
                 "film": os.path.basename(film) if film else None})
    with open(os.path.join(out_dir, "cover.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=1)
    return {"ok": True, "path": png,
            "url": "/media/cover/cover.png", "copy": copy,
            "base": "成片抽帧" if has_pic else "渐变兜底（还没渲染成片）"}
