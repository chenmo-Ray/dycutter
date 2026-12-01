# -*- coding: utf-8 -*-
"""S7 FakeLLM 本地验证（零 API）：实现工闸门 + 时间锚点 + worker 循环
+ 打回重试 + 桥接 cut.json + 渲染器分岔检测。"""
import json
import os
import shutil
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
DYCUTTER = os.path.dirname(ROOT)
PROJ = os.path.join(ROOT, "s7_test")
sys.path.insert(0, DYCUTTER)

from ai import choreography as CH
from ai import pagegen as PG
from ai import worker as WK

os.makedirs(PROJ, exist_ok=True)
shutil.copy(os.path.join(ROOT, "timeline_demo", "unified_timeline.json"),
            os.path.join(PROJ, "unified_timeline.json"))
tl = CH.load_timeline(PROJ)
assert tl, "时间线没读到"

PROTO = json.load(open(os.path.join(
    DYCUTTER, "..", "..", "01_方案", "2026-11-30_编排表原型_choreography_v0.json"),
    encoding="utf-8"))
PROTO.pop("_说明", None); PROTO.pop("_数据来源", None)

PASS = []
def check(name, cond, extra=""):
    PASS.append((name, bool(cond), extra))
    print(("✓" if cond else "✗"), name, extra)

# ── 0) 重建编译施工单（S5 已验证过闸，这里只重建真值）──
fin = CH.finish(PROJ, PROTO)
assert fin["ok"], fin.get("errors")
resolved = PG.load_resolved(PROJ)
assert resolved and len(resolved["shots"]) == 3

def page_html(no, t_in, t_out, extra_body=""):
    """合格实现页：seek(T) 契约 + 分层契约（S10.5 三容器+__layers）
    + 锚点时刻不带 s 后缀（避免时长误判）。"""
    return """<!DOCTYPE html><html><head><meta charset="utf-8"><style>
html,body{margin:0;width:1920px;height:1080px;overflow:hidden;background:transparent}
#stage .layer{position:absolute;inset:0}
</style></head><body><div id="stage">
<div class="layer" data-layer="bg"></div>
<div class="layer" data-layer="main"></div>
<div class="layer" data-layer="text"></div>
</div>%s<script>
window.__READY__ = false;
function seek(T){
  var on = T >= %.3f;
  document.getElementById('stage').style.opacity = on ? 1 : 0;
}
window.__layers = function(map){
  document.querySelectorAll('[data-layer]').forEach(function(el){
    var k = el.getAttribute('data-layer');
    if (k in map) el.style.visibility = map[k] ? 'visible' : 'hidden';
  });
};
window.__seek = seek;
window.__motionRanges = function(){ return [[%.3f, %.3f, 'continuous']]; };
seek(0);
window.__READY__ = true;
</script></body></html>""" % (extra_body, t_in, t_in, t_out)


def good_manifest():
    """对齐 resolved 真值的合格 manifest（锚点全来自编译秒集合）。"""
    shots = []
    for sh in resolved["shots"]:
        no = sh["no"]
        t_in, t_out = PG._shot_window(sh, 0)
        anchors = PG._anchors(sh)
        shots.append({
            "no": no, "person_mode": "none", "layer_stack": ["bg", "page"],
            "pages": [{"file": "shot_%02d.html" % no, "slot": "under",
                       "t0": t_in, "t1": t_out, "anchors": anchors,
                       "recipe": "库卡:contrast-bar-slam", "notes": "测试页"}]})
    return {"schema": "shot_manifest.v1", "shots": shots}


def write_pages(extra_3=False):
    os.makedirs(os.path.join(PROJ, "pages"), exist_ok=True)
    for sh in resolved["shots"]:
        t_in, t_out = PG._shot_window(sh, 0)
        body = "<!--3.333s 装饰时刻-->".replace("3.333s", "") if not extra_3 or sh["no"] != 3 else "<!--3.333s 装饰时刻-->"
        with open(os.path.join(PROJ, "pages", "shot_%02d.html" % sh["no"]),
                  "w", encoding="utf-8") as f:
            f.write(page_html(sh["no"], t_in, t_out, body))

write_pages()

# ── 1) 合格 manifest 过闸 ──
v = PG.lint(good_manifest(), resolved, PROJ)
check("1 合格 manifest 过闸", v["ok"], "errors=%s" % v["errors"][:2])

# ── 2) finish 落盘 + manifest_fresh ──
f7 = PG.finish(PROJ, good_manifest())
check("2 finish 落盘", f7["ok"] and os.path.exists(f7["manifest_path"]))
check("2a manifest_fresh=True", PG.manifest_fresh(PROJ))

# ── 3) 锚点越集 → 否决 ──
bad = good_manifest()
bad["shots"][0]["pages"][0]["anchors"] = [9.999]
v3 = PG.lint(bad, resolved, PROJ)
check("3 锚点锚不上被拒", not v3["ok"] and any("锚不上" in e for e in v3["errors"]))

# ── 4) 页面正文出现 >2s 非锚时刻 → 否决（对拍事故病根闸）──
write_pages(extra_3=True)
v4 = PG.lint(good_manifest(), resolved, PROJ)
check("4 正文 3.333s 时刻被拒", not v4["ok"]
      and any("3.333" in e for e in v4["errors"]))
write_pages()

# ── 5) 缺镜 → 否决（实现工=逐镜实现）──
bad = good_manifest(); bad["shots"] = bad["shots"][:2]
v5 = PG.lint(bad, resolved, PROJ)
check("5 缺镜被拒", not v5["ok"] and any("没有实现页" in e for e in v5["errors"]))

# ── 6) person_mode 非法 → 否决 ──
bad = good_manifest(); bad["shots"][0]["person_mode"] = "ghost"
v6 = PG.lint(bad, resolved, PROJ)
check("6 person_mode 非法被拒", not v6["ok"] and any("person_mode" in e for e in v6["errors"]))

# ── 7) 页面区间超镜窗 → 否决 ──
bad = good_manifest()
bad["shots"][0]["pages"][0]["t0"] = -5.0
v7 = PG.lint(bad, resolved, PROJ)
check("7 区间超镜窗被拒", not v7["ok"] and any("超出镜窗" in e for e in v7["errors"]))

# ── 8) 桥接 cut.json：编排模式折算最小段表 ──
cut_path = os.path.join(PROJ, "cut.json")
if os.path.exists(cut_path):
    os.remove(cut_path)
f8 = PG.finish(PROJ, good_manifest())
check("8 桥接 cut.json 落盘", f8["bridge_cut"].get("written") is True)
cut = json.load(open(cut_path, encoding="utf-8"))
check("8a 段=镜数 且 _source 标记",
      cut.get("_source") == "choreography" and len(cut["segments"]) == 3)
total_res = max(PG._shot_window(sh, 0)[1] for sh in resolved["shots"])
check("8b total=镜窗终点 %.3f" % total_res, abs(cut["total"] - total_res) < 1e-6)

# ── 9) 真 cut.json 绝不覆盖 ──
json.dump({"segments": [{"i": 1, "cut_in": 0, "cut_out": 5, "has_person": True}],
           "total": 5}, open(cut_path, "w", encoding="utf-8"))
f9 = PG.finish(PROJ, good_manifest())
cut2 = json.load(open(cut_path, encoding="utf-8"))
check("9 真 cut.json 不覆盖",
      f9["bridge_cut"].get("written") is False and cut2.get("total") == 5)
os.remove(cut_path)
PG.finish(PROJ, good_manifest())      # 恢复桥接件供后续用

# ── 10) worker 循环（FakeLLM）：page_write 真落盘 → 交 manifest → 打通 ──
class FakeLLM:
    """模拟实现工：第 1 轮逐镜 page_write，之后按队列交 manifest 笔记。"""
    def __init__(self, notes=None):
        self.notes = list(notes or [])
        self.step = 0
        self.seen = []
        self.wrote = []
    def chat(self, history, tools=None, json_mode=False):
        self.step += 1
        self.seen.append(json.dumps(
            [{k: str(v)[:200] for k, v in m.items() if k != "tool_calls"}
             for m in history], ensure_ascii=False))
        if self.step == 1:
            calls = []
            for sh in resolved["shots"]:
                t_in, t_out = PG._shot_window(sh, 0)
                calls.append({"id": "w%d" % sh["no"], "function": {
                    "name": "page_write",
                    "arguments": json.dumps({
                        "filename": "shot_%02d.html" % sh["no"],
                        "html": page_html(sh["no"], t_in, t_out)})}})
            return {"text": "", "tool_calls": calls}
        note = self.notes.pop(0) if self.notes else \
            json.dumps(good_manifest(), ensure_ascii=False)
        return {"text": note, "tool_calls": []}

from ai import tools as T
tl_obj = None
for n in dir(T):
    o = getattr(T, n)
    if isinstance(o, type) and hasattr(o, "arrange") and hasattr(o, "recipes_search"):
        tl_obj = o(PROJ); break
assert tl_obj, "没找到 Tools 类"

for sh in resolved["shots"]:      # 清盘重验 worker 真写
    p = os.path.join(PROJ, "pages", "shot_%02d.html" % sh["no"])
    if os.path.exists(p): os.remove(p)

fake = FakeLLM()
ok = tl_obj._pagegen_path(PG, resolved, llm=fake)
check("10 实现工循环 FakeLLM 打通", ok is True)
check("10a page_write 真落盘 3 页",
      all(os.path.exists(os.path.join(PROJ, "pages", "shot_%02d.html" % sh["no"]))
          for sh in resolved["shots"]))
check("10b manifest 在场且新鲜",
      os.path.exists(os.path.join(PROJ, PG.MANIFEST_NAME))
      and PG.manifest_fresh(PROJ))

# ── 11) 打回重试：第一次锚不上 → 错误喂回 → 第二次好 ──
bad_m = good_manifest(); bad_m["shots"][1]["pages"][0]["anchors"] = [3.141]
fake2 = FakeLLM(notes=[json.dumps(bad_m, ensure_ascii=False)])
ok2 = tl_obj._pagegen_path(PG, resolved, llm=fake2)
check("11 打回重试后通过", ok2 is True,
      "错误反馈进第2轮=%s" % any("机械闸" in s or "锚不上" in s for s in fake2.seen))

# ── 12) 两次都坏 → 回落通用版式 ──
fake3 = FakeLLM(notes=[json.dumps(bad_m, ensure_ascii=False),
                       json.dumps(bad_m, ensure_ascii=False)])
ok3 = tl_obj._pagegen_path(PG, resolved, llm=fake3)
check("12 两次打回落旧路径", ok3 is False)

# ── 13) 渲染器分岔检测 ──
from design import render as RD
m = RD.load_pages_manifest(PROJ)
check("13 渲染器认 manifest", bool(m) and len(m["shots"]) == 3)
os.remove(os.path.join(PROJ, "pages", "shot_03.html"))
check("13a 页面缺角整份不认", RD.load_pages_manifest(PROJ) is None)

# ── 14) 任务书要素齐 ──
task = PG.build_task(PROJ, resolved)
check("14 任务书含真值秒/层栈/契约",
      ("%.3f" % tl["hits"]["kick"][13]) in task and "person_mode" in task
      and "__seek" in task and "不抠像" in task and "竖屏" in task)

fails = [p for p in PASS if not p[1]]
print("\n==== %d/%d 过 ====" % (len(PASS) - len(fails), len(PASS)))
if fails:
    for f in fails: print("  FAIL:", f[0], f[2])
    sys.exit(1)
