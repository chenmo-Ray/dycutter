# -*- coding: utf-8 -*-
"""S8 FakeLLM 本地验证（零 LLM API）：SFX 闸门 + 编译 + 桥接收集
+ 音效库 + 三轨混音真 ffmpeg 小窗验证。"""
import json
import os
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
DYCUTTER = os.path.dirname(ROOT)
PROJ = os.path.join(ROOT, "s8_test")
sys.path.insert(0, DYCUTTER)

from ai import choreography as CH
from ai import sfx as SFX
from ai import pagegen as PG
from design import render

PASS = []
def check(name, cond, extra=""):
    PASS.append((name, bool(cond), extra))
    print(("✓" if cond else "✗"), name, extra)

# ── 0) 夹具：时间线 + 带 SFX 的编排表 ──
os.makedirs(PROJ, exist_ok=True)
shutil.copy(os.path.join(ROOT, "timeline_demo", "unified_timeline.json"),
            os.path.join(PROJ, "unified_timeline.json"))
tl = CH.load_timeline(PROJ)
assert tl, "时间线没读到"

PROTO = json.load(open(os.path.join(
    DYCUTTER, "..", "..", "01_方案", "2026-11-30_编排表原型_choreography_v0.json"),
    encoding="utf-8"))
PROTO.pop("_说明", None); PROTO.pop("_数据来源", None)

def strip_sfx(ch):
    for sh in ch["镜头"]:
        for a in sh["动作"]:
            a.pop("sfx", None)
    return ch

def add_sfx(ch, i, act_i, sfx):
    ch["镜头"][i]["动作"][act_i]["sfx"] = sfx
    return ch

# ── 1) 音效库 ──
lib = SFX.ensure_library()
check("1a 七种音效全在盘", all(os.path.isfile(p) for p in lib.values()) and len(lib) == 7)
t1 = os.path.getmtime(lib["kick"])
SFX.ensure_library()
check("1b ensure_library 幂等（不重出）", os.path.getmtime(lib["kick"]) == t1)
check("1c match 非法类型 None", SFX.match("laser") is None)
check("1d 清单无超纲", set(SFX.TYPES) == {"kick", "whoosh", "tick", "pop", "ding", "swipe", "thud"})

# ── 2) validate SFX 闸 ──
ok_doc = add_sfx(json.loads(json.dumps(PROTO)), 0, 0,
                 {"type": "kick", "db": -6, "为什么": "砸『三个』补强，BGM 同刻不加第二声"})
r_ok = CH.validate(ok_doc, tl)
check("2a 合法 sfx 过闸", r_ok["ok"], "; ".join(r_ok["errors"][:2]))

bad_type = add_sfx(strip_sfx(json.loads(json.dumps(PROTO))), 0, 0,
                   {"type": "laser", "db": -6, "为什么": "超纲音效"})
r1 = CH.validate(bad_type, tl)
check("2b 超纲 type 拒", not r1["ok"] and any("sfx.type" in e for e in r1["errors"]))

bad_db = add_sfx(strip_sfx(json.loads(json.dumps(PROTO))), 0, 0,
                 {"type": "kick", "db": 5, "为什么": "超范围"})
r2 = CH.validate(bad_db, tl)
check("2c db 超 [-30,0] 拒", not r2["ok"] and any("sfx.db" in e for e in r2["errors"]))

no_why = add_sfx(strip_sfx(json.loads(json.dumps(PROTO))), 0, 0, {"type": "kick", "db": -6})
r3 = CH.validate(no_why, tl)
check("2d 缺「为什么」拒", not r3["ok"] and any("为什么" in e for e in r3["errors"]))

str_sfx = add_sfx(strip_sfx(json.loads(json.dumps(PROTO))), 0, 0, "一声低 kick")
r4 = CH.validate(str_sfx, tl)
check("2e 大白话字符串拒（必须结构化）", not r4["ok"] and any("结构化" in e for e in r4["errors"]))

# ── 3) 镜级旧字段废弃警告 ──
legacy = json.loads(json.dumps(PROTO))
legacy["镜头"][0]["SFX意图"] = "一声低 kick 补强"
r5 = CH.validate(legacy, tl)
check("3a 旧 SFX意图 触发废弃警告（不拦）", any("废弃字段" in w for w in r5["warnings"]))

# ── 4) compile：sfx 编译真值 ──
fin = CH.finish(PROJ, ok_doc)
check("4a finish 过闸", fin["ok"])
resolved = PG.load_resolved(PROJ)
acts = resolved["shots"][0]["actions"]
sx = next((a.get("sfx") for a in acts if a.get("sfx")), None)
hit0 = next((a["t_hit"] for a in acts if a.get("t_hit") is not None), None)
check("4b resolved 动作带编译 sfx", sx is not None)
check("4c sfx.t_hit = 动作 t_hit 真值", sx and abs(sx["t_hit"] - hit0) < 0.001,
      "t_hit=%.3f" % (sx or {}).get("t_hit", -1))
check("4d sfx 不写秒由编译产生", sx and sx.get("db") == -6)

legacy_fin = CH.finish(PROJ, legacy)
res_leg = PG.load_resolved(PROJ)
check("4e 旧字段进 legacy_note 不进主数据",
      bool(res_leg["shots"][0].get("sfx_legacy_note"))
      and not res_leg["shots"][0].get("sfx"))

# ── 5) bridge_cut 收集 sfx_events ──
fin = CH.finish(PROJ, ok_doc)          # 4e 用 legacy 表刷过 resolved，这里重刷回带 sfx 版
assert fin["ok"]
resolved = PG.load_resolved(PROJ)
pages_dir = os.path.join(PROJ, "pages")
os.makedirs(pages_dir, exist_ok=True)
for sh in resolved["shots"]:
    t_in, t_out = PG._shot_window(sh, 0)
    with open(os.path.join(pages_dir, "shot_%02d.html" % sh["no"]), "w",
              encoding="utf-8") as f:
        f.write('<!DOCTYPE html><html><head><meta charset="utf-8"></head><body>'
                '<div class="layer" data-layer="bg"></div>'
                '<div class="layer" data-layer="main"></div>'
                '<div class="layer" data-layer="text"></div>'
                "<script>window.__READY__=true;window.__seek=function(T){};"
                "window.__layers=function(map){document.querySelectorAll('[data-layer]')"
                ".forEach(function(el){var k=el.getAttribute('data-layer');"
                "if(k in map)el.style.visibility=map[k]?'visible':'hidden';});};"
                "window.__motionRanges=function(){return [[%f,%f,'continuous']]};"
                "</script></body></html>" % (t_in, t_out))
manifest = {"schema": "shot_manifest.v1",
            "shots": [{"no": sh["no"], "person_mode": "none",
                       "layer_stack": ["bg", "page"],
                       "pages": [{"file": "shot_%02d.html" % sh["no"], "slot": "under",
                                  "t0": PG._shot_window(sh, 0)[0],
                                  "t1": PG._shot_window(sh, 0)[1],
                                  "anchors": PG._anchors(sh),
                                  "recipe": "库卡:x", "notes": ""}]}
                      for sh in resolved["shots"]]}
f7 = PG.finish(PROJ, manifest)
check("5a manifest 过闸+桥接", f7["ok"])
cut = json.load(open(os.path.join(PROJ, "cut.json"), encoding="utf-8"))
evs = cut.get("sfx_events") or []
check("5b cut.json 带编译 SFX 事件", len(evs) == 1 and evs[0]["type"] == "kick"
      and abs(evs[0]["t"] - sx["t_hit"]) < 0.001, "t=%.3f" % (evs[0]["t"] if evs else -1))

# ── 6) 任务书含 SFX 纪律 ──
task = CH.build_task(PROJ, tl)
check("6a 任务书含七种清单", all(k in task for k in SFX.TYPES))
check("6b 任务书含响器纪律", "不加第二声" in task and "落点鼓" in task)

# ── 7) 三轨混音真 ffmpeg 小窗验证 ──
tdir = os.path.join(ROOT, "s8_mix")
os.makedirs(tdir, exist_ok=True)
vid = os.path.join(tdir, "v.mp4"); wav = os.path.join(tdir, "a.wav")
subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi",
                "-i", "testsrc=size=320x568:rate=30:duration=2",
                "-c:v", "libx264", vid], check=True, capture_output=True)
subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi",
                "-i", "sine=frequency=440:duration=2", wav],
               check=True, capture_output=True)
events = [{"type": "kick", "t": 0.5, "db": -6, "why": "t1"},
          {"type": "tick", "t": 1.2, "db": -10, "why": "t2"},
          {"type": "ding", "t": 9.0, "db": -8, "why": "窗外应跳过"}]
out1 = os.path.join(tdir, "mix.mp4"); out2 = os.path.join(tdir, "mix_noBGM.mp4")
render.mux_audio(vid, wav, 0.0, 2.0, out1, bgm="bgm/Wallpaper.mp3",
                 sfx_events=events, out_nobgm=out2)
check("7a 两版都出盘", os.path.isfile(out1) and os.path.isfile(out2))
for p in (out1, out2):
    d = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                              "format=duration", "-of", "default=nw=1:nk=1", p],
                             capture_output=True, text=True).stdout.strip())
    check("7b %s 时长≈2s" % os.path.basename(p), 1.8 <= d <= 2.4, "%.2fs" % d)
r = subprocess.run(["ffmpeg", "-i", out1, "-af", "volumedetect", "-f", "null", "-"],
                   capture_output=True, text=True)
check("7c 无削波", "max_volume: -" in r.stderr, "")

print("")
bad = [p for p in PASS if not p[1]]
print("==== %d/%d 过 ====" % (len(PASS) - len(bad), len(PASS)))
for n, _, e in bad:
    print("  ✗", n, e)
sys.exit(1 if bad else 0)
