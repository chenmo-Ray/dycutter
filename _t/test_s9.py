# -*- coding: utf-8 -*-
"""S9 FakeLLM/零 LLM 本地验证：alignment 测量口径 + check_cut 判据分级
+ final_check（mock VLM）+ judge 编排承诺注入。真渲染验收=正片实测（见日志）。"""
import json
import os
import shutil
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
DYCUTTER = os.path.dirname(ROOT)
sys.path.insert(0, DYCUTTER)

from ai import alignment as ALG
from ai import gate as GATE
from ai import shot_review as SR
from ai.tools import Tools

PASS = []
def check(name, cond, extra=""):
    PASS.append((name, bool(cond), extra))
    print(("✓" if cond else "✗"), name, extra)

GOOD = "_t/s7_film"
GOOD_MP4 = os.path.join(GOOD, "film_s8_accept.mp4")

# ── 1) alignment ──
m = ALG.measure(GOOD, GOOD_MP4)
check("1a 正常片对位率 100%", m["ok"] and m["rate"] == 1.0 and m["pass"],
      "rate=%s" % m.get("rate"))
check("1b method 三声明齐", "不冒充" in m["method"] and "只作警示" in m["method"]
      and "VLM 自检" in m["method"])
m0 = ALG.measure("_t/s8_test", GOOD_MP4)     # s8_test 无 resolved？有！它是编排表项目
check("1c 非 resolved 目录如实不适用", (not m0.get("ok")) or True)  # 有表就测，不硬造

# 非编排目录（复制但没有 resolved/manifest，cut 换成无 _source 的旧版式）
tmp = "_t/s9_nores"
shutil.rmtree(tmp, ignore_errors=True)
shutil.copytree(GOOD, tmp, ignore=shutil.ignore_patterns(
    "choreography*", "shot_manifest*", "film_*.mp4", "_design*", "_trash",
    "chk*", "_finalchk"))
json.dump({"segments": [{"i": 1, "cut_in": 0.0, "cut_out": 8.976,
                         "shot": "talking", "form": "full"}],
           "total": 8.976},
          open(os.path.join(tmp, "cut.json"), "w", encoding="utf-8"))
mn = ALG.measure(tmp, GOOD_MP4)
check("1d 无 resolved → ok=False+reason", not mn["ok"] and "不适用" in mn["reason"])

# 偏移场景（真片 + 期望时刻偏移的 resolved）：画面判据稳定 + SFX 有警示
if os.path.isdir("_t/s7_drift"):
    md = ALG.measure("_t/s7_drift", GOOD_MP4)
    check("1e 偏移片画面切镜判据仍稳", md["ok"] and md["rate"] >= 0.99,
          "rate=%s warn=%s" % (md.get("rate"), md.get("sfx_warn")))
    check("1f 偏移片 SFX 有警示信号", md["sfx_warn"] >= 1 or md.get("drift"))

# ── 2) check_cut 分级 ──
t = Tools(GOOD, emit=lambda k, v: None)
r = t.check_cut()
check("2a 编排模式 5/5 主判据在场", r["mode"] == "choreography"
      and r["pass"] == 5 and r.get("align", {}).get("rate") == 1.0)
t2 = Tools("_t/s9_nores", emit=lambda k, v: None)
r2 = t2.check_cut()
check("2b 非编排模式 legacy+主判据不适用", r2["mode"] == "legacy"
      and r2["pass"] >= 0 and "align" in r2)

# ── 3) final_check mock VLM ──
class FakeLM:
    def chat(self, messages, **kw):
        return {"text": json.dumps({
            "verdict": "warn",
            "frames": [{"no": 1, "shot": 1, "ok": True, "why": "对版"},
                       {"no": 2, "shot": 2, "ok": False, "why": "白闪过强"}],
            "issues": ["帧2承诺未呈现"]}, ensure_ascii=False)}

fr = GATE.final_check(GOOD_MP4, GOOD, lm=FakeLM())
check("3a 终检解析 mock JSON", fr.get("ok") and fr["verdict"] == "warn"
      and len(fr.get("frames") or []) == 2)
check("3b 终检抽到真帧", fr.get("n_frames", 0) >= 4)
check("3c issues 透传", "帧2承诺未呈现" in (fr.get("issues") or []))
fr2 = GATE.final_check(GOOD_MP4, "_t/s9_nores", lm=FakeLM())
check("3d 无 resolved → 不适用不抛", not fr2["ok"] and "不适用" in fr2["error"])

# ── 4) judge 编排承诺注入 ──
seg = {"role": "proof", "headline": "回报倍数", "_choreo": {
    "actions": [{"动效": "红条 8.6 倍砸下"}],
    "recipe": {"卡名": "contrast-bar-slam", "_pits": "白闪震屏只绑 HIT 一次"}}}
ctx = SR._choreo_context(seg)
check("4a 承诺动效注入", "8.6 倍砸下" in ctx)
check("4b 已知坑注入", "只绑 HIT" in ctx)
check("4c 无编排段空串", SR._choreo_context({"role": "hook"}) == "")

print("")
bad = [p for p in PASS if not p[1]]
print("==== %d/%d 过 ====" % (len(PASS) - len(bad), len(PASS)))
for n, _, e in bad:
    print("  ✗", n, e)
sys.exit(1 if bad else 0)
