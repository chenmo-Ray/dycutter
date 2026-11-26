# -*- coding: utf-8 -*-
"""A 类试点：反拆 prompt 加视觉锚定（第五铁律）后，重拆 02_awangjiaer，
对比 redStickerTag 新旧 spec，再走渲染闭环看外观分是否从 2 提升。

2026-11-25 根因：旧 SYSTEM 只管参数化不管形态保真，渲染忠实执行了错误 spec。
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from ai.reverse import reverse  # noqa: E402
from _lab.render_check_20261125 import (  # noqa: E402
    render_component, render_one, compare, pick_evidence, OUT)
from ai import llm as L  # noqa: E402

SLUG = "02_awangjiaer_5skills"
FRAMES = sorted(
    os.path.join(ROOT, "library", "frames_" + SLUG, f)
    for f in os.listdir(os.path.join(ROOT, "library", "frames_" + SLUG))
    if f.endswith(".jpg"))


def main():
    lm_v = L.get("reverse")
    lm_v.cfg["timeout"] = 300
    print("== 重拆 %s（%d 帧，增强版 SYSTEM）" % (SLUG, len(FRAMES)))
    data = reverse(FRAMES, name="awangjiaer 五技能")
    comps = data.get("components") or []
    print("拆出 %d 个组件：" % len(comps))
    for c in comps:
        print("  -", c.get("name"), "|", (c.get("how") or "")[:60])

    # 落盘新 spec 留档
    json.dump(data, open(os.path.join(OUT, "_repacked_02.json"), "w",
                         encoding="utf-8"), ensure_ascii=False, indent=1)

    # 找红色标签类组件（对应旧 redStickerTag）
    cand = [c for c in comps if c.get("name") != "redStickerTag"
            and any(w in json.dumps(c, ensure_ascii=False)
                    for w in ("红", "标签", "色块", "sticker", "tag", "badge"))]
    if not cand:
        cand = comps[:1]
    target = cand[0]
    print("== 选定重测组件:", target.get("name"))
    print("   新 how:", target.get("how"))
    old = json.load(open(os.path.join(ROOT, "library",
                                      "code_%s.json" % SLUG), encoding="utf-8"))
    old_c = next((c for c in old["components"] if c["name"] == "redStickerTag"), None)
    if old_c:
        print("   旧 how:", old_c.get("how"))
        print("   旧 evidence:", old_c.get("evidence_frame"))

    # 渲染闭环复测
    lm_r = L.get("reverse")
    lm_r.cfg["timeout"] = 300
    wdir = os.path.join(OUT, "repack_%s" % target.get("name")[:24])
    os.makedirs(wdir, exist_ok=True)
    html_fp = render_component(target, data.get("style_summary", ""), lm_r, wdir)
    png = render_one(html_fp, wdir)
    ev = pick_evidence(old_c or target, SLUG)
    if not png or not ev:
        print("!! 渲染/证据帧缺失，复测失败")
        return
    score = compare(png, ev, target, lm_r)
    print("== 新 spec 分数:", json.dumps(score, ensure_ascii=False))
    print("   （旧 redStickerTag：外观2 参数10）")


if __name__ == "__main__":
    main()
