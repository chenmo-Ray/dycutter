# -*- coding: utf-8 -*-
"""S7 真渲染验收驱动：搭任务 → 真实现工（岗位模型）逐镜写页 → 过闸落盘
→ 交给 design.render 出 mp4。北极星标尺：成片拿给用户跟靶子六镜比对。"""
import json
import os
import shutil
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
DYCUTTER = os.path.dirname(ROOT)
PROJ = os.path.join(ROOT, "s7_film")
sys.path.insert(0, DYCUTTER)

from ai import choreography as CH
from ai import pagegen as PG
from ai import worker as WK

os.makedirs(PROJ, exist_ok=True)
shutil.copy(os.path.join(ROOT, "timeline_demo", "unified_timeline.json"),
            os.path.join(PROJ, "unified_timeline.json"))

PROTO = json.load(open(os.path.join(
    DYCUTTER, "..", "..", "01_方案", "2026-11-30_编排表原型_choreography_v0.json"),
    encoding="utf-8"))
PROTO.pop("_说明", None); PROTO.pop("_数据来源", None)
fin = CH.finish(PROJ, PROTO)
assert fin["ok"], fin.get("errors")
print("[1] 编译施工单就绪:", fin["resolved_path"])

# 全片配色（S6 铁律：一套配色，取 UI 原型定版的深蓝底暖橙强调）
with open(os.path.join(PROJ, "storyboard.json"), "w", encoding="utf-8") as f:
    json.dump({"palette": {"bg": "#0e1420", "accent": "#f2653b",
                           "note": "深蓝底暖橙强调——知识付费主题，数字要有金融信任感"}},
              f, ensure_ascii=False)

resolved = PG.load_resolved(PROJ)
tools = None
import ai.tools as T
for n in dir(T):
    o = getattr(T, n)
    if isinstance(o, type) and hasattr(o, "arrange") and hasattr(o, "recipes_search"):
        tools = o(PROJ); break

def emit(ev, data):
    print("  [%s] %s" % (ev, str(data)[:140]))

print("[2] 真实现工上岗（岗位模型，页数=镜数）...")
f7 = None
for attempt in (1, 2, 3):
    r = WK.run_job("pagegen", tools, PG.build_task(PROJ, resolved),
                   project=PROJ, emit=emit)
    print("    [尝试%d] steps=%s used=%s err=%s" % (
        attempt, r.get("steps"), (r.get("used_tools") or [])[-6:],
        (r.get("error") or "")[:80]))
    doc = PG.note_to_manifest(r.get("note"))
    if doc is None:
        print("    没交可解析 manifest，重试")
        continue
    f7 = PG.finish(PROJ, doc)
    if f7.get("ok"):
        break
    print("    被机械闸打回：%s" % f7["errors"][:4])
if not f7 or not f7.get("ok"):
    print("!! 三次尝试都没过闸，验收终止")
    sys.exit(1)
print("[3] manifest 过闸落盘:", f7["manifest_path"], f7["stats"])
print("    桥接:", f7["bridge_cut"])
print("[OK] 任务目录就绪，可以渲染：python -m design.render --project %s "
      "--voice %s --bgm %s" % (PROJ,
      os.path.join(ROOT, "timeline_test.mp3"),
      os.path.join(DYCUTTER, "bgm", "Wallpaper.mp3")))
