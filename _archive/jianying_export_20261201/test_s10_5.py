# -*- coding: utf-8 -*-
"""S10.5 分层导出回归（2026-12-01）：pagegen 分层契约 + 渲染端按层 pass
+ jianying.py 分层草稿 + 工具通道。零 LLM；渲染部分用极简契约页真渲
（Chrome 截图，约 20s）。"""
import json
import os
import shutil
import sys

DY = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(DY)
sys.path.insert(0, DY)

RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append((name, bool(ok), detail))
    print("  %s %s%s" % ("✓" if ok else "✗", name,
                         ("　—" + str(detail)) if (detail and not ok) else ""))


TDIR = os.path.join(DY, "_t", "s10_5_tmp")

# ═══ 夹具：极简契约页任务（2 镜 × 1.5s）═══
PAGE = """<!DOCTYPE html><html><head><meta charset="utf-8"><style>
html,body{{margin:0;width:1920px;height:1080px;overflow:hidden}}
#stage .layer{{position:absolute;inset:0}}
#bgfill{{position:absolute;inset:0;background:{bg}}}
#block{{position:absolute;left:600px;top:400px;width:720px;height:280px;background:#fff}}
#txt{{position:absolute;left:200px;top:120px;font-size:96px;color:#fff;font-weight:800}}
</style></head><body><div id="stage">
<div class="layer" data-layer="bg"><div id="bgfill"></div></div>
<div class="layer" data-layer="main"><div id="block"></div></div>
<div class="layer" data-layer="text"><div id="txt">{txt}</div></div>
</div>
<script>
window.__READY__ = false;
function seek(T){{}}
window.__layers = function(map){{
  document.querySelectorAll('[data-layer]').forEach(function(el){{
    var k = el.getAttribute('data-layer');
    if (k in map) el.style.visibility = map[k] ? 'visible' : 'hidden';
  }});
}};
window.__seek = seek;
seek(0);
window.__READY__ = true;
</script></body></html>"""


def build_fixture():
    shutil.rmtree(TDIR, ignore_errors=True)
    os.makedirs(os.path.join(TDIR, "pages"), exist_ok=True)
    json.dump({"total": 3.0, "segments": [
        {"i": 1, "cut_in": 0.0, "cut_out": 1.5},
        {"i": 2, "cut_in": 1.5, "cut_out": 3.0}]},
        open(os.path.join(TDIR, "cut.json"), "w", encoding="utf-8"),
        ensure_ascii=False)
    json.dump({"shots": [
        {"no": 1, "text": "第一镜文案", "t_in": 0.0, "t_out": 1.5},
        {"no": 2, "text": "第二镜文案", "t_in": 1.5, "t_out": 3.0}]},
        open(os.path.join(TDIR, "choreography_resolved.json"), "w",
             encoding="utf-8"), ensure_ascii=False)
    json.dump({"schema": "shot_manifest.v1", "shots": [
        {"no": 1, "person_mode": "none", "pages": [
            {"file": "shot_01.html", "slot": "under", "t0": 0.0, "t1": 1.5}]},
        {"no": 2, "person_mode": "none", "pages": [
            {"file": "shot_02.html", "slot": "under", "t0": 1.5, "t1": 3.0}]}]},
        open(os.path.join(TDIR, "shot_manifest.json"), "w", encoding="utf-8"),
        ensure_ascii=False)
    for i, (bg, txt) in enumerate((("#101014", "第一镜文案"),
                                   ("#1a1030", "第二镜文案")), 1):
        with open(os.path.join(TDIR, "pages", "shot_%02d.html" % i),
                  "w", encoding="utf-8") as f:
            f.write(PAGE.format(bg=bg, txt=txt))


# ── 1) pagegen lint 分层契约 ──
print("== 1 pagegen lint ==")
from ai import pagegen as PG

build_fixture()
resolved = {"shots": [{"no": 1, "text": "第一镜文案", "t_in": 0.0,
                       "t_out": 1.5}]}
good_doc = {"shots": [{"no": 1, "person_mode": "none", "pages": [
    {"file": "shot_01.html", "slot": "under", "t0": 0.0, "t1": 1.5,
     "anchors": [0.0]}]}]}
v = PG.lint(good_doc, resolved, TDIR)
check("1a 契约页 lint 过", v["ok"], v["errors"][:2])

body = open(os.path.join(TDIR, "pages", "shot_01.html"),
            encoding="utf-8").read()
nob = body.replace('data-layer="text"', 'data-layer="textX"')
open(os.path.join(TDIR, "pages", "shot_01.html"), "w",
     encoding="utf-8").write(nob)
v = PG.lint(good_doc, resolved, TDIR)
check("1b 缺 text 层（有文案）拒", not v["ok"]
      and any("text" in e for e in v["errors"]))

nob2 = nob.replace("window.__layers =", "window.__layersX =")
open(os.path.join(TDIR, "pages", "shot_01.html"), "w",
     encoding="utf-8").write(nob2)
v = PG.lint(good_doc, resolved, TDIR)
check("1c 缺 __layers 钩子拒", not v["ok"]
      and any("__layers" in e for e in v["errors"]))
build_fixture()   # 恢复好页

# ── 2) render_layer_passes：旧页如实拒 ──
print("== 2 旧页拒绝 ==")
from design import render as R

old_pg = os.path.join(DY, "_t", "s7_film")
r = R.render_layer_passes(old_pg)
check("2a s7_film 旧契约页如实拒", not r.get("ok")
      and "__layers" in (r.get("error") or ""), r.get("error"))

# ── 3) render_layer_passes：真渲 + 产物断言 ──
print("== 3 分层真渲 ==")
r = R.render_layer_passes(TDIR)
check("3a 渲染成功", r.get("ok"), r.get("error"))
check("3b 两个 mp4 落地", r.get("ok")
      and os.path.exists(r.get("bg")) and os.path.exists(r.get("main")))
r2 = R.render_layer_passes(TDIR)
check("3c 二次调用走缓存", r2.get("ok") and r2.get("cached"))

import numpy as np
from PIL import Image
mbg = np.asarray(Image.open(os.path.join(TDIR, "_layers", "bg",
                                         "f00010.png")).convert("RGB")).astype(int)
mmn = np.asarray(Image.open(os.path.join(TDIR, "_layers", "main",
                                         "f00010.png")).convert("RGB")).astype(int)
# 镜1 bg 帧整体深色不透明（#101014≈16,16,20）
check("3d bg 帧是镜1底色", abs(mbg.mean() - 16) < 6, mbg.mean())
# 镜1 main 帧：白块（600,400 处）+ 绿底
white = mmn[420:660, 620:1300]
green = mmn[60:120, 60:600]
check("3e main 帧白块在", white.mean() > 230, white.mean())
gmean = green.mean(axis=(0, 1)).tolist()
check("3f main 帧绿幕底（#00B140≈0,177,64）",
      abs(gmean[0]) < 20 and abs(gmean[1] - 177) < 25
      and abs(gmean[2] - 64) < 25, [round(x, 1) for x in gmean])
# 1.5s 后（f00050）应为镜2底色 #1a1030≈26,16,48
mbg2 = np.asarray(Image.open(os.path.join(TDIR, "_layers", "bg",
                                          "f00050.png")).convert("RGB")).astype(int)
check("3g bg 帧镜2换底色", abs(mbg2.mean() - 30) < 8, mbg2.mean())

# ── 4) jianying 分层导出 ──
print("== 4 分层草稿 ==")
from ai import jianying as JY

FILM = os.path.join(old_pg, "film_s7_accept.mp4")
DD = os.path.join(TDIR, "_draft")
r4 = JY.export_film(TDIR, film=FILM, draft_name="s105测试分层",
                    layered=True, draft_dir=DD)
check("4a 导出成功 mode=film_layered", r4.get("ok")
      and r4.get("mode") == "film_layered", r4.get("error"))
check("4b layers 字段齐", r4.get("layered") and
      r4.get("layers") == ["背景", "组件(绿幕)", "文案"])
d = json.load(open(os.path.join(DD, "s105测试分层", "draft_content.json"),
                   encoding="utf-8"))
tt = {t["type"]: t for t in d.get("tracks") or []}
n_video_tracks = sum(1 for t in d.get("tracks") or [] if t["type"] == "video")
check("4c 视频轨 2 条（背景/组件绿幕）", n_video_tracks == 2, n_video_tracks)
tsegs = tt.get("text", {}).get("segments") or []
check("4d 文案真轨每镜一条", len(tsegs) == 2)
if tsegs:
    t0 = tsegs[0].get("target_timerange") or {}
    check("4e 文案段时间=镜窗真值（µs）",
          t0.get("start") == 0 and t0.get("duration") == 1500000,
          json.dumps(t0))
mats = d.get("materials", {}).get("videos") or []
check("4f 素材指向分层 mp4（绝对路径）",
      any("layers_bg" in (m.get("path") or "") for m in mats)
      and any("layers_main_green" in (m.get("path") or "") for m in mats))
check("4g readme 落地含抠像说明",
      os.path.exists(os.path.join(DD, "s105测试分层", "_jianying_readme.md"))
      and "色度抠像" in open(os.path.join(DD, "s105测试分层",
                                         "_jianying_readme.md"),
                             encoding="utf-8").read())

# ── 5) 工具通道 + 接线 ──
print("== 5 工具通道 ==")
from ai.tools import Tools

t5 = Tools(TDIR)
r5 = t5.export_jianying("film", draft_name="s105工具通道分层", layered=True)
check("5a export_jianying(layered) 通", r5.get("ok")
      and r5.get("layered"), r5.get("error"))
from ai.brain import check_tool_wiring
check("5b SCHEMAS↔分发链无缺口", check_tool_wiring() == [])

# ── 6) 普通模式不受分层影响（主链路零改动证明）──
print("== 6 主链路回归 ==")
r6 = JY.export_film(TDIR, film=FILM, draft_name="s105普通模式",
                    draft_dir=DD)
d6 = json.load(open(os.path.join(DD, "s105普通模式", "draft_content.json"),
                    encoding="utf-8"))
t6 = {t["type"]: t for t in d6.get("tracks") or []}
vsegs = t6.get("video", {}).get("segments") or []
# 镜窗 0-1.5/1.5-3.0 两段 + 尾巴补齐到成片时长（3.0→8.833）= 3 段
check("6a 普通模式仍按镜切段（2 镜缝 + 尾巴补齐=3 段）", len(vsegs) == 3,
      len(vsegs))
check("6b 普通模式无绿幕素材", not any(
    "layers_main_green" in (m.get("path") or "")
    for m in d6.get("materials", {}).get("videos") or []))

# ═══ 收官 ═══
n_ok = sum(1 for _, ok, _ in RESULTS if ok)
print("\nS10.5 回归：%d/%d" % (n_ok, len(RESULTS)))
bad = [(n, e) for n, ok, e in RESULTS if not ok]
for n, e in bad:
    print("  ✗", n, e)
sys.exit(0 if not bad else 1)
