# -*- coding: utf-8 -*-
"""经验账本（task #8，2026-11-27）——三层演进架构的**记忆层**落地件。

定位：零件转正/弃用、风格沉淀、成片自检这些「有结论的动作」发生时，
自动记一条账（谁/什么语境/结论好评差评/证据链）。账本唯一真值是
workbench/data/experience.jsonl（追加式，不删不改）。

消费端两路：
1. arrange 编排前 digest() 注入经验简报——好评零件优先用、差评零件避开。
   这不是预设答案，是从他亲手拍板的结果里长出来的倾向（符合「不框死」口径：
   账本只是倾向提示，编排仍可按语境自行判断）。
2. /api/usage/stats 库健康看板扩展数：零件口碑榜 + 任务自检返工近似
   （check_cut 每任务调一次是常态，同一任务调多次 ≈ 返工）。

为什么自动写账不用点头：账是**事实记录**（动作已发生），不是库内容——
真正进库（零件转正/风格入库）已经有各自的确认闸门，账只是它们的影子。
"""
import json
import os
import time
from collections import defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "workbench", "data")
LEDGER = os.path.join(DATA, "experience.jsonl")
MAX_LINES = 5000        # 账本上限：超了裁最老的（事实账不是传家宝，够用就行）


def log(kind, task="", subject="", verdict="", part_ids=None, note="", ctx=None):
    """记一条账。kind: part_promote/part_drop/style_propose/check/storyboard。
    写失败不影响主流程（账是影子，不能拖累动作本身）。"""
    try:
        os.makedirs(DATA, exist_ok=True)
        rec = {"ts": time.strftime("%Y-%m-%d %H:%M:%S"), "kind": kind,
               "task": task or "", "subject": subject or "",
               "verdict": verdict or "", "part_ids": [str(x) for x in (part_ids or [])],
               "note": (note or "")[:200], "ctx": ctx or {}}
        with open(LEDGER, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        _trim()
        return True
    except Exception:
        return False


def _trim():
    try:
        with open(LEDGER, encoding="utf-8") as f:
            lines = f.readlines()
        if len(lines) > MAX_LINES:
            with open(LEDGER, "w", encoding="utf-8") as f:
                f.writelines(lines[-MAX_LINES:])
    except Exception:
        pass


def entries(kind=None):
    """读账（可按 kind 过滤）。文件坏行跳过。"""
    out = []
    if not os.path.isfile(LEDGER):
        return out
    try:
        with open(LEDGER, encoding="utf-8") as f:
            for ln in f:
                ln = ln.strip()
                if not ln:
                    continue
                try:
                    r = json.loads(ln)
                except Exception:
                    continue
                if kind and r.get("kind") != kind:
                    continue
                out.append(r)
    except Exception:
        pass
    return out


def part_rep():
    """零件口碑：{pid: {"good": n, "bad": n, "last": ts}}。
    来源只有两类账：part_promote（好）/ part_drop（差）。"""
    rep = {}
    for r in entries():
        v = r.get("verdict")
        if v not in ("good", "bad"):
            continue
        for pid in r.get("part_ids") or []:
            d = rep.setdefault(pid, {"good": 0, "bad": 0, "last": ""})
            d["good" if v == "good" else "bad"] += 1
            d["last"] = r.get("ts", "")
    return rep


def digest(min_good=2, min_bad=1, top=12):
    """编排前注入的经验简报（arrange prompt 用）。空账返回 ""。

    口径：好评 ≥min_good 次的零件标「优先考虑」；差评 ≥min_bad 次的标
    「谨慎/避开」。只列 top，不灌全账——账本是倾向不是清单。
    """
    rep = part_rep()
    if not rep:
        return ""
    good = sorted(((p, d) for p, d in rep.items() if d["good"] >= min_good),
                  key=lambda x: -x[1]["good"])[:top]
    bad = sorted(((p, d) for p, d in rep.items() if d["bad"] >= min_bad),
                 key=lambda x: -x[1]["bad"])[:top]
    if not good and not bad:
        return ""
    lines = ["", "## 经验账本（来自用户拍板结果，倾向提示非硬规则）"]
    if good:
        lines.append("**用户多次好评的零件**（编排时优先考虑）：" +
                     "、".join("%s(好评%d)" % (p, d["good"]) for p, d in good))
    if bad:
        lines.append("**用户弃用过的零件**（谨慎引用，除非语境特别合适）：" +
                     "、".join("%s(弃%d)" % (p, d["bad"]) for p, d in bad))
    lines.append("（这只是历史倾向：当前视频语境语义仍优先——账本里的零件不合适就别硬用。）")
    return "\n".join(lines)


def stats():
    """库健康扩展数：口碑榜 + 任务自检返工近似。
    一次通过任务 = 该任务 check 账只有 1 条；多条 = 返工过。"""
    rep = part_rep()
    checks = entries("check")
    by_task = defaultdict(int)
    for r in checks:
        by_task[r.get("task") or "?"] += 1
    tasks_n = len(by_task)
    onepass = sum(1 for n in by_task.values() if n <= 1)
    sb = entries("storyboard")
    return {
        "good_parts": sorted(rep, key=lambda p: -rep[p]["good"])[:8],
        "bad_parts": sorted((p for p in rep if rep[p]["bad"] > 0),
                            key=lambda p: -rep[p]["bad"])[:8],
        "good_n": sum(d["good"] for d in rep.values()),
        "bad_n": sum(d["bad"] for d in rep.values()),
        "entries_n": len(entries()),
        "check_tasks": tasks_n,
        "onepass_n": onepass,
        "onepass_rate": round(onepass / tasks_n, 2) if tasks_n else None,
        "storyboard_n": len(sb),
    }
