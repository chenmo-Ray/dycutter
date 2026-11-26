# -*- coding: utf-8 -*-
"""弱 spec 自动补参循环（2026-11-26 北极星第一块：Agent 化自进化）

干什么：
    渲染闭环（render_check_20261125.py）证明「spec 弱 = 渲不出来」。
    本脚本把闭环的 gap 意见回写进组件 spec，再复测，分涨才落库——
    净化层的第一个真循环：吸收优（好参数入库）、丢弃劣（不涨不改）。

循环（每组件最多 max_rounds 轮）：
    gap 意见 → LLM 重写 spec（补参/改 how/加最小尺寸约束）
    → 重渲单组件 HTML → 渲帧 → VLM 3 轮比对打分
    → 外观≥6 停；分不涨停（防震荡）；分涨则带着新 gap 继续下一轮
    → 结束时若最终分 > 初始分：备份 library JSON 后回写对应组件
      （旧 spec 永不覆盖，备份在 library/_backup_spec/）

与 HANDOFF 优先级的关系：
    优先级1「弱 spec 自动补参」= 本脚本主体；
    优先级2「dotGridBackground 类修复」= refine 提示词里内置的
    「最小尺寸约束」条款（元素在渲染缩放下消失 → spec 写明
    下限，如点径≥画布短边 0.5%）。

用法：
    python -m _lab.spec_refine_loop --file code_02_awangjiaer_5skills.json \
        --only dotGridBackground,stepNodeChain
    python -m _lab.spec_refine_loop --list          # 只看哪些组件待补参
"""
import argparse
import base64
import json
import os
import re
import shutil
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from ai import llm as L  # noqa: E402
from render_check_20261125 import (  # noqa: E402  复用闭环的渲染/取证/打分
    OUT as CHECK_OUT, SCORE_ROUNDS,
    render_component, render_one, pick_evidence, compare, _txt)

REFINE_DIR = os.path.join(ROOT, "_feed", "spec_refine_20261126")
BACKUP_DIR = os.path.join(ROOT, "library", "_backup_spec")

# 合格线：与 render_check 口径一致（外观≥6 才算进渲染管线）
PASS = 6


def load_scores():
    """render_check 的打分结果 → {(slug, comp): score}。"""
    fp = os.path.join(CHECK_OUT, "_scores.json")
    if not os.path.exists(fp):
        return {}
    out = {}
    for r in json.load(open(fp, encoding="utf-8")):
        if r.get("score"):
            out[(r["slug"], r["comp"])] = r["score"]
    return out


def refine_spec(comp, style_summary, gap, lm):
    """旧 spec + gap → 修订后的组件 spec（JSON）。

    提示词三件事（沿用 distill.py 原则）：说清输入、给规则、禁编造。
    「最小尺寸约束」条款是 dotGridBackground 类问题的通用解。
    """
    prompt = """你是 UI 组件规格修订器。输入：
A. 组件 spec（从对标视频反拆出的 JSON）：%s
B. 渲染验证的差距意见 gap（把按该 spec 渲染的图与原帧比对后得出）：%s
C. 风格上下文：%s

任务：修订 spec，使按新 spec 渲染能消除 gap 指出的问题。
规则：
1. gap 点到的每个缺失/偏差参数，补成 params 条目（name/type/default/desc），
   default 给与原帧一致的值；gap 没提的东西不许加。
2. how 字段改写为可直接执行的具体实现（CSS/SVG 手段 + 关键数值），
   原有正确内容保留。
3. 若问题指向「元素太小/太细在渲染中消失或不可辨」（如细点阵、细描边、
   微弱渐变），必须在 how 里写最小尺寸约束，例如：
   「点径≥画布短边 0.5%%（720 宽即≥3.6px）」「描边≥2px 且颜色与底色对比度≥3:1」。
4. 保留 evidence_frame 原值；unknown 填修订后仍不确定的点（没有就空串）。
5. 组件 name 不许改。
只输出修订后的完整组件 JSON，不要解释。""" % (
        json.dumps(comp, ensure_ascii=False), gap, style_summary)
    txt = _txt(lm.chat([{"role": "user", "content": prompt}],
                       json_mode=True, temperature=0.2))
    m = re.search(r"\{.*\}", txt, re.S)
    if not m:
        raise ValueError("修订结果不是 JSON")
    new = json.loads(m.group(0))
    for k in ("name", "kind", "purpose", "params", "how"):
        if k not in new:
            raise ValueError("修订结果缺字段 %s" % k)
    if new.get("name") != comp.get("name"):
        raise ValueError("组件名被改：%s" % new.get("name"))
    if len(new.get("params") or []) < len(comp.get("params") or []):
        raise ValueError("params 反而变少了，拒绝")
    return new


def refine_component(data, comp, base_score, lm_html, lm_vision, wdir, slug,
                     max_rounds):
    """单组件补参循环。返回 (final_spec, best_score, rounds_log, changed)。"""
    style = data.get("style_summary", "")
    slug_dir = os.path.basename(wdir)
    comp_work = os.path.join(REFINE_DIR, slug_dir)
    os.makedirs(comp_work, exist_ok=True)

    cur = json.loads(json.dumps(comp, ensure_ascii=False))
    best = dict(base_score)
    best_spec = cur
    log = [{"round": 0, "appearance": base_score.get("appearance"),
            "params": base_score.get("params"), "note": "基线（来自渲染闭环）"}]
    gap = base_score.get("gap") or "外观与原帧不一致，需按原帧补齐参数"
    changed = False

    for r in range(1, max_rounds + 1):
        new_spec = None
        for attempt in (1, 2):   # 超时重试一次（LLM 读超时常见，非确定性失败）
            try:
                new_spec = refine_spec(cur, style, gap, lm_html)
                break
            except Exception as e:
                if attempt == 2 or "timed out" not in str(e):
                    log.append({"round": r, "error": "spec修订失败: %s" % e})
                    new_spec = None
                    break
        if not new_spec:
            break
        rdir = os.path.join(comp_work, "round%d" % r)
        os.makedirs(rdir, exist_ok=True)
        try:
            html_fp = render_component(new_spec, style, lm_html, rdir)
            png = render_one(html_fp, rdir)
            ev = pick_evidence(cur, slug)
            if not png or not ev:
                log.append({"round": r, "error": "render/evidence missing",
                            "gap": "渲染仍为空白，spec 可能仍缺最小可见性约束"})
                gap = log[-1]["gap"]
                continue
            score = compare(png, ev, new_spec, lm_vision)
        except Exception as e:
            log.append({"round": r, "error": str(e)[:150]})
            break
        log.append({"round": r,
                    "appearance": score.get("appearance"),
                    "params": score.get("params"),
                    "verdict": (score.get("verdict") or "")[:80],
                    "gap": score.get("gap")})
        ap = score.get("appearance", -1)
        ps = score.get("params", -1)
        if ap >= PASS and ps >= PASS:
            best, best_spec, changed = score, new_spec, True
            log[-1]["note"] = "达标，停止"
            break
        if (ap, ps) > (best.get("appearance", -1), best.get("params", -1)):
            best, best_spec, changed = score, new_spec, True
            gap = score.get("gap") or gap
            log[-1]["note"] = "分涨，继续"
            cur = new_spec
        else:
            log[-1]["note"] = "分不涨，停止（防震荡，本轮 spec 不采纳）"
            break
    return best_spec, best, log, changed


def write_back(json_name, comp_name, new_spec):
    """备份后回写 library JSON 里的对应组件。返回备份路径。"""
    jp = os.path.join(ROOT, "library", json_name)
    data = json.load(open(jp, encoding="utf-8"))
    os.makedirs(BACKUP_DIR, exist_ok=True)
    stamp = time.strftime("%Y%m%d_%H%M")
    bak = os.path.join(BACKUP_DIR, "%s_%s" % (stamp, json_name))
    if not os.path.exists(bak):
        shutil.copy2(jp, bak)
    hit = False
    for i, c in enumerate(data.get("components") or []):
        if c.get("name") == comp_name:
            data["components"][i] = new_spec
            hit = True
            break
    if not hit:
        raise ValueError("library JSON 里找不到组件 %s" % comp_name)
    json.dump(data, open(jp, "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    return bak


def main():
    ap = argparse.ArgumentParser(description="弱 spec 自动补参循环")
    ap.add_argument("--file", default="code_02_awangjiaer_5skills.json")
    ap.add_argument("--only", default="",
                    help="只补这些组件（逗号分隔），默认选外观<6 的")
    ap.add_argument("--max-rounds", type=int, default=2)
    ap.add_argument("--list", action="store_true", help="只看待补参清单")
    a = ap.parse_args()

    slug = a.file[5:-5]
    scores = load_scores()
    jp = os.path.join(ROOT, "library", a.file)
    data = json.load(open(jp, encoding="utf-8"))

    if a.only:
        targets = [c for c in data["components"] if c["name"] in
                   {s.strip() for s in a.only.split(",") if s.strip()}]
    else:
        targets = [c for c in data["components"]
                   if scores.get((slug, c["name"]), {}).get("appearance", -1) >= 0
                   and scores[(slug, c["name"])].get("appearance", -1) < PASS]
    print("待补参组件（%s）：" % slug)
    for c in targets:
        s = scores.get((slug, c["name"]), {})
        print("  %-26s 外观%s 参数%s" % (c["name"],
              s.get("appearance"), s.get("params")))
    if a.list or not targets:
        return

    try:
        lm_html = L.get("render")
    except Exception:
        lm_html = L.get("reverse")
    lm_vision = L.get("reverse")

    os.makedirs(REFINE_DIR, exist_ok=True)
    report = {"file": a.file, "slug": slug, "max_rounds": a.max_rounds,
              "components": []}
    for comp in targets:
        base = scores.get((slug, comp["name"]))
        if not base:
            # 渲染闭环里 error（如真空白 SKIP）的组件没有分，但正是最该修的
            base = {"appearance": 0, "params": 0,
                    "gap": "上次渲染为空白或证据缺失：组件元素太细在渲染缩放"
                           "下消失，或 spec 弱到渲不出可辨内容。先在 how 里写"
                           "最小可见性约束（尺寸下限+与底色对比度下限），"
                           "再按原帧补齐视觉参数。"}
        print("== %s（基线 外观%s）" % (comp["name"],
                                        base.get("appearance")))
        wdir = os.path.join(CHECK_OUT, slug[:20] + "_" + comp["name"][:24])
        final_spec, best, log, changed = refine_component(
            data, comp, base, lm_html, lm_vision, wdir, slug, a.max_rounds)
        entry = {"comp": comp["name"],
                 "base": {"appearance": base.get("appearance"),
                          "params": base.get("params")},
                 "final": {"appearance": best.get("appearance"),
                           "params": best.get("params")},
                 "changed": changed, "rounds": log}
        if changed and (best.get("appearance", -1), best.get("params", -1)) > \
                (base.get("appearance", -1), base.get("params", -1)):
            bak = write_back(a.file, comp["name"], final_spec)
            entry["backup"] = bak
            # 落库即 commit（2026-11-26 拍板）：spec 改动进 vibe+git 记忆层
            try:
                from workbench.gitlog import autocommit
                entry["git"] = autocommit([os.path.join(ROOT, "library", a.file),
                                           bak], "spec_refine", comp["name"])
            except Exception:
                pass
            print("  外观 %s → %s，已回写（备份 %s）" % (
                base.get("appearance"), best.get("appearance"),
                os.path.basename(bak)))
        else:
            print("  外观 %s → %s，不落库（未提升）" % (
                base.get("appearance"), best.get("appearance")))
        report["components"].append(entry)
        json.dump(report, open(os.path.join(REFINE_DIR, "_report.json"),
                               "w", encoding="utf-8"),
                  ensure_ascii=False, indent=1)

    ok = [c for c in report["components"]
          if c["final"]["appearance"] >= PASS and c["final"]["params"] >= PASS]
    print("---")
    print("补参 %d 组件：达标 %d，落库 %d（明细 %s/_report.json）" % (
        len(report["components"]), len(ok),
        sum(1 for c in report["components"] if c["changed"]), REFINE_DIR))


if __name__ == "__main__":
    main()
