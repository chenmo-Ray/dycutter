# -*- coding: utf-8 -*-
"""渲染闭环结果回流零件库（净化层第一步，2026-11-25）。

吸收优：外观≥6 → 零件标 verified，编排可直接用。
丢弃劣：外观<6 → 零件标 needs_fix，并把 VLM 的 gap（差在哪）
写进零件字段——编排 AI 选型时能看到坑，不重复踩。
纯本地操作，不花 API。
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from workbench import store as S  # noqa: E402

SCORES = os.path.join(ROOT, "_feed", "render_check_20261125", "_scores.json")
results = json.load(open(SCORES, encoding="utf-8"))

n_ok = n_fix = n_skip = 0
for r in results:
    slug, comp = r.get("slug"), r.get("comp")
    if not slug or not comp:
        continue
    pid = "pt_%s_%s" % (slug, comp)
    score = r.get("score") or {}
    ap = score.get("appearance", -1)
    if ap < 0:
        note = {"status": "untested", "note": r.get("error") or "未测"}
        n_skip += 1
    elif ap >= 6:
        note = {"status": "verified", "appearance": ap,
                "params": score.get("params"), "verdict": score.get("verdict")}
        n_ok += 1
    else:
        note = {"status": "needs_fix", "appearance": ap,
                "params": score.get("params"), "gap": score.get("gap"),
                "verdict": score.get("verdict")}
        n_fix += 1
    S.upsert_part(pid, {"render_check": note})
    print("%-46s %s" % (pid[:44], note["status"]))

print("---")
print("verified %d / needs_fix %d / untested %d" % (n_ok, n_fix, n_skip))
