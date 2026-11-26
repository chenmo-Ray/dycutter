"""
骨架装配器 —— T1–T8 模板的可执行版本。

三件事：
  1. `recommend`  给片长 → 推荐骨架（依据 11 条实测样本的分布）
  2. `scaffold`   给骨架 + 总时长 → 生成可直接填槽的 timeline.json
  3. `audit`      给已填稿 → 校验语速/时长/槽完整性是否落在实测区间

核心原则（来自 structure.py）：
  蒸馏结构，不蒸馏话术。骨架定"第几秒该干什么"，槽定"讲什么"。

固化依据：2026-11-21_Beat骨架模板T1-T8_V1.0.md
  11 条样本 / 3452 秒 / 690 句，每条区间都是实测出来的，不是估的。

用法：
    python skeleton.py recommend <片长秒数>
    python skeleton.py scaffold <骨架编号> <总时长秒> <out.json> [--title X]
    python skeleton.py audit <timeline.json>
"""

import json
import os
import sys

# ────────────────────────── 模板定义 ──────────────────────────
# slot: (槽名, 起占比, 止占比, 语速区间下限, 上限, 提示)
# 占比来自实测样本的 beat 边界（见模板文档"附：11 条样本骨架归类"）

TEMPLATES = {
    "T1": {
        "name": "单点爆破",
        "range_s": (0, 120),
        "cpm": (260, 335),
        "basis": "05 田一丁 92s / 15 特黑洞 74s / 01 派大鑫 91s",
        "note": "单一工具或单一效果演示。不留时间解释原理，留时间看画面。",
        "slots": [
            ("反常识断言", 0.00, 0.09, 330, 420, "一句话说完就走，不留余地"),
            ("现场证明",   0.09, 0.55, 250, 330, "直接放结果，不解释怎么做的"),
            ("成本对比",   0.55, 0.85, 260, 340, "给数字，不给形容词"),
            ("钩子收尾",   0.85, 1.00, 280, 380, "指向下一条"),
        ],
    },
    "T2": {
        "name": "编号清单",
        "range_s": (120, 240),
        "cpm": (380, 420),
        "basis": "02 阿王加二 107s（4 章，末章 2.5 倍长）",
        "note": "全批语速最快的骨架。短片子必须快要密，否则留不住。",
        "slots": [
            ("开场钩子",   0.00, 0.12, 370, 420, "否定式或疑问式，陈述句留不住人"),
            ("第一点",     0.12, 0.28, 380, 420, "一个点只讲一件事"),
            ("第二点",     0.28, 0.44, 380, 420, "独立句开头，不接上一段"),
            ("第三点",     0.44, 0.58, 380, 420, "同第一点"),
            ("末点+收尾",  0.58, 1.00, 380, 420, "总结 + 承诺 + 行动号召，三件事挤一段"),
        ],
    },
    "T3": {
        "name": "问题-方案-证明",
        "range_s": (150, 360),
        "cpm": (375, 406),
        "basis": "04 陈朝歌 345s / 06 田一丁 299s",
        "note": "技术类首选。最值钱的是[边界与规则]那段，不是方案本身。",
        "slots": [
            ("痛点具象化",   0.00, 0.25, 375, 410, "说具体到让人疼：每个网站要求都不一样"),
            ("方案是什么",   0.25, 0.50, 370, 410, "不解释原理，直接说它能干什么"),
            ("实测数据",     0.50, 0.75, 370, 405, "提交 38 个 / 上链 17 个 / 45%"),
            ("边界与规则",   0.75, 1.00, 370, 405, "什么不做、什么跳过——只有真做过的才知道"),
        ],
    },
    "T4": {
        "name": "长铺陈+末段编号",
        "range_s": (300, 500),
        "cpm": (377, 409),
        "basis": "03 陈朝歌 463s（前 302s 无编号，末段才 2 个）",
        "note": "★ 我们该做的档位。65% 不分章的连续讲述，编号只留给结论。",
        "slots": [
            ("长铺陈",       0.00, 0.65, 377, 412, "不分章，靠 3–5 个事实冲击维持注意力"),
            ("前提条件",     0.65, 0.70, 395, 415, "第一个编号点，讲门槛"),
            ("结论展开",     0.70, 1.00, 400, 415, "第二个编号点，一路展开到结尾"),
        ],
    },
    "T5": {
        "name": "纯长铺陈",
        "range_s": (500, 1300),
        "cpm": (360, 390),
        "basis": "12 花园 942s（仅 3 段，最长一段 485.9s）",
        "note": "★ 不建议做。需要存量粉丝撑完播，属于特例档位。",
        "slots": [
            ("现象引入",   0.00, 0.20, 360, 395, "你最近很难躲开这种视频"),
            ("原理与分层", 0.20, 0.50, 360, 390, "把技术栈一层层摊开"),
            ("工程化做法", 0.50, 0.65, 365, 395, "写 brief / 风格文件 / 三个卡点"),
            ("坑与验收",   0.65, 1.00, 365, 395, "踩过的坑 + 怎么验"),
        ],
    },
    "T6": {
        "name": "三段式（含静默）",
        "range_s": (150, 260),
        "cpm": (90, 265),
        "basis": "13 爽哥 202s（含 38s 纯静默段）",
        "note": "纯代码片专用。中段留 20% 时长完全不说话，让画面自己走。",
        "slots": [
            ("立规矩",     0.00, 0.40, 250, 275, "只准 X，不准 Y——用禁令反制 AI 味"),
            ("静默展示",   0.40, 0.60, 0, 0,     "全程无口播。画面必须撑得住这一段"),
            ("算账+反问",  0.60, 1.00, 95, 110,  "数字清单 → 把判断权交给观众"),
        ],
    },
    "T7": {
        "name": "对照实测",
        "range_s": (300, 500),
        "cpm": (230, 360),
        "basis": "11 Kora 424s（22 段，全批最碎）",
        "note": "工具选型类。并列项用编号切碎；递进关系才用长段。",
        "slots": [
            ("问题+反常识",   0.00, 0.08, 340, 365, "星数反超就更好用？"),
            ("定义清楚",      0.08, 0.20, 270, 290, "什么是用代码做视频"),
            ("逐项对比",      0.20, 0.63, 250, 320, "每项：特点 + 杀手锏 + 短板"),
            ("同题实测",      0.63, 0.86, 265, 300, "同条件跑 N 道题"),
            ("按场景结论",    0.86, 1.00, 290, 300, "分场景推荐，不给单一答案"),
        ],
    },
    "T8": {
        "name": "路线罗列",
        "range_s": (300, 500),
        "cpm": (290, 362),
        "basis": "14 卡尔 414s（首段 30% 用于铺垫+目录）",
        "note": "方案全景类。首段花 30% 说要讲什么，是长片的必要成本。",
        "slots": [
            ("总承诺+目录",  0.00, 0.30, 285, 335, "告诉观众还有多久、还有什么没讲"),
            ("路线1+技巧",   0.30, 0.37, 330, 340, "快过，只留技巧"),
            ("路线2详解",    0.37, 0.65, 300, 310, "最复杂的一条给最多时间"),
            ("路线3-5快过",  0.65, 0.75, 355, 370, "并列项，每项 1–2 句"),
            ("路线6+收尾",   0.75, 1.00, 340, 355, "大场景收尾，格局拉高"),
        ],
    },
}


def recommend(duration_s: float) -> list:
    """按片长给出候选骨架，第一个是最推荐的。"""
    order = ["T1", "T2", "T3", "T4", "T6", "T7", "T8", "T5"]
    exact = [k for k in order
             if TEMPLATES[k]["range_s"][0] <= duration_s <= TEMPLATES[k]["range_s"][1]]
    near = [k for k in order
            if k not in exact
            and abs(nearest_distance(duration_s, TEMPLATES[k]["range_s"])) < 120]
    out = []
    for k in exact + near:
        t = TEMPLATES[k]
        out.append({
            "id": k, "name": t["name"], "range_s": t["range_s"],
            "cpm": t["cpm"], "basis": t["basis"],
            "fit": "匹配" if k in exact else "接近",
        })
    return out


def nearest_distance(x: float, rng: tuple) -> float:
    lo, hi = rng
    if x < lo:
        return lo - x
    if x > hi:
        return x - hi
    return 0.0


def scaffold(tid: str, total_s: float, out_path: str,
             title: str = None) -> dict:
    """生成可直接填槽的 timeline.json。

    每个槽按占比算出起止秒，`text` 留空占位 —— 填槽只需要填 text。
    这是把「文档里的表格」变成「机器能读的结构」的唯一步骤。
    """
    if tid not in TEMPLATES:
        raise ValueError(f"未知骨架 {tid}，可选：{', '.join(TEMPLATES)}")
    t = TEMPLATES[tid]
    scenes = []
    for i, (slot, p0, p1, lo, hi, hint) in enumerate(t["slots"]):
        t0 = round(total_s * p0, 2)
        t1 = round(total_s * p1, 2)
        dur = round(t1 - t0, 2)
        scenes.append({
            "slot": slot,
            "start": t0,
            "end": t1,
            "dur_s": dur,
            "cpm_range": [lo, hi],
            "budget_chars": [int(dur / 60 * lo), int(dur / 60 * hi)],
            "hint": hint,
            "text": "",           # ← 唯一需要你填的字段
            "visual": {"type": "color"},   # 默认缓转渐变底
        })
    doc = {
        "skeleton": tid,
        "skeleton_name": t["name"],
        "basis": t["basis"],
        "note": t["note"],
        "title": title or "",
        "size": {"w": 1920, "h": 1080},
        "profile": auto_profile(total_s, 1920, 1080),
        "scenes": scenes,
    }
    os.makedirs(os.path.dirname(os.path.abspath(out_path)) or ".", exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=2)
    return doc


def auto_profile(total_s: float, w: int, h: int) -> str:
    """字幕档位：竖屏优先，其次按片长。与 subtitle.py 的 PROFILES 一致。"""
    if h > w:
        return "vertical"
    return "short" if total_s < 180 else "long"


def audit(tl_path: str) -> dict:
    """校验已填稿：语速是否落在实测区间、槽是否漏填、总时长是否对。

    这是模板真正的价值 —— 文档只能读，这个能**报错**。
    """
    with open(tl_path, encoding="utf-8") as f:
        tl = json.load(f)
    tid = tl.get("skeleton")
    t = TEMPLATES.get(tid)
    problems, warnings, rows = [], [], []

    total = 0.0
    for i, sc in enumerate(tl.get("scenes", [])):
        text = (sc.get("text") or "").strip()
        dur = float(sc.get("dur_s") or (sc.get("end", 0) - sc.get("start", 0)))
        total += dur
        chars = len("".join(text.split()))
        cpm = chars / dur * 60 if dur > 0 else 0
        lo, hi = sc.get("cpm_range", [0, 0])

        if not text:
            problems.append(f"槽{i+1}「{sc.get('slot','')}」未填 text")
        elif lo == 0 and hi == 0:
            pass  # 静默槽，不校验语速
        elif cpm < lo * 0.85:
            problems.append(
                f"槽{i+1}「{sc.get('slot','')}」语速 {cpm:.0f} 字/分，"
                f"低于实测下限 {lo}（缺 {int(dur/60*lo)-chars} 字）")
        elif cpm > hi * 1.15:
            problems.append(
                f"槽{i+1}「{sc.get('slot','')}」语速 {cpm:.0f} 字/分，"
                f"高于实测上限 {hi}（多 {chars-int(dur/60*hi)} 字）")
        elif cpm < lo or cpm > hi:
            warnings.append(
                f"槽{i+1}「{sc.get('slot','')}」语速 {cpm:.0f} 字/分，"
                f"轻微偏离实测区间 {lo}–{hi}")

        rows.append({
            "slot": sc.get("slot", ""), "dur_s": round(dur, 2),
            "chars": chars, "cpm": round(cpm), "target": [lo, hi],
        })

    if t:
        lo_t, hi_t = t["cpm"]
        # 静默槽不参与总体语速
        speaking = sum(r["dur_s"] for r in rows if r["target"] != [0, 0])
        chars_all = sum(r["chars"] for r in rows)
        overall = chars_all / speaking * 60 if speaking else 0
        if not (lo_t * 0.85 <= overall <= hi_t * 1.15):
            problems.append(
                f"整体语速 {overall:.0f} 字/分，超出 {tid} 实测区间 {lo_t}–{hi_t}")
        expect = t["range_s"]
        if not (expect[0] * 0.8 <= total <= expect[1] * 1.2):
            warnings.append(
                f"总时长 {total:.0f}s 偏离 {tid} 适用范围 {expect[0]}–{expect[1]}s")
    else:
        overall = 0.0

    return {
        "timeline": tl_path,
        "skeleton": tid,
        "skeleton_name": t["name"] if t else None,
        "total_s": round(total, 2),
        "overall_cpm": round(overall),
        "pass": not problems,
        "problems": problems,
        "warnings": warnings,
        "slots": rows,
    }


# ────────────────────────── CLI ──────────────────────────

def main():
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    cmd = sys.argv[1]

    if cmd == "recommend":
        dur = float(sys.argv[2])
        cands = recommend(dur)
        print(f"片长 {dur:.0f}s → 推荐骨架\n")
        for c in cands:
            mark = "★" if c["fit"] == "匹配" else " "
            print(f" {mark} {c['id']} {c['name']:12s} "
                  f"适用 {c['range_s'][0]}–{c['range_s'][1]}s  "
                  f"语速 {c['cpm'][0]}–{c['cpm'][1]} 字/分")
            print(f"      依据：{c['basis']}")
        if not cands:
            print("  无匹配骨架。片长过短或过长，建议调整到 60–500s。")
        return

    if cmd == "scaffold":
        tid, dur, out = sys.argv[2], float(sys.argv[3]), sys.argv[4]
        title = None
        if "--title" in sys.argv:
            title = sys.argv[sys.argv.index("--title") + 1]
        doc = scaffold(tid, dur, out, title)
        print(f"已生成 {out}（骨架 {tid} {doc['skeleton_name']}）")
        print(f"字幕档位 {doc['profile']}，共 {len(doc['scenes'])} 个槽\n")
        for sc in doc["scenes"]:
            lo, hi = sc["cpm_range"]
            b = sc["budget_chars"]
            print(f"  {sc['slot']:12s} {sc['start']:6.1f}-{sc['end']:6.1f}s "
                  f"({sc['dur_s']:5.1f}s)  预算 {b[0]}–{b[1]} 字")
            print(f"      提示：{sc['hint']}")
        return

    if cmd == "audit":
        info = audit(sys.argv[2])
        print(json.dumps(info, ensure_ascii=False, indent=1))
        sys.exit(0 if info["pass"] else 1)

    print(__doc__)
    sys.exit(1)


if __name__ == "__main__":
    main()
