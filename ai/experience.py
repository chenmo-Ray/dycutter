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


def series():
    """能力曲线数据源（契3，S13）：证明工具在变好，曲线平=进化失败要复盘。
    两条：
    - promote：转正累计（配方卡 recipe_promote + 可执行件 part_promote 合并记，
      按日累计 n）；drop 单列当日数（负向也如实画，不美化）。
    - onepass：自检一次通过率按日（当日完结任务的 check 条数==1 的占比）。
    任务归属日 = 该任务第一条账的日期（从全账里找，check 之外的 promote/
    storyboard 也能当任务起点——同一任务多日跨天按首日归）。"""
    es = entries()
    # 任务 → 首次出现日期（跨日任务归首日，一次通过率才不会被拆散）
    task_day = {}
    for r in es:
        t = r.get("task") or ""
        d = (r.get("ts") or "")[:10]
        if t and d and t not in task_day:
            task_day[t] = d
    # 转正累计
    prom_days, drop_days = defaultdict(int), defaultdict(int)
    for r in es:
        d = (r.get("ts") or "")[:10]
        if not d:
            continue
        k = r.get("kind")
        if k in ("recipe_promote", "part_promote"):
            prom_days[d] += len(r.get("part_ids") or []) or 1
        elif k in ("recipe_drop", "part_drop"):
            drop_days[d] += len(r.get("part_ids") or []) or 1
    prom = []
    cum = 0
    for d in sorted(set(prom_days) | set(drop_days)):
        cum += prom_days.get(d, 0)
        prom.append({"date": d, "cum": cum,
                     "up": prom_days.get(d, 0), "down": drop_days.get(d, 0)})
    # 一次通过率按日
    checks = defaultdict(list)      # task → [dates]
    for r in es:
        if r.get("kind") == "check":
            t = r.get("task") or "?"
            checks[t].append((r.get("ts") or "")[:10])
    day_tot, day_ok = defaultdict(int), defaultdict(int)
    for t, ds in checks.items():
        d = task_day.get(t) or ds[0] or "?"
        day_tot[d] += 1
        if len(ds) <= 1:
            day_ok[d] += 1
    onepass = [{"date": d, "rate": round(day_ok[d] / day_tot[d], 2), "n": day_tot[d]}
               for d in sorted(day_tot)]
    return {"promote": prom, "onepass": onepass}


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


def signal(subject, helpful=True, task="", note=""):
    """ACE 式信号账（2026-11-30 P0-1）：任一主体的 helpful/harmful 通用入口。
    kind=signal，verdict=good/bad，subject 记主体（配方卡 id/流程段名/任何东西）。
    追加式：计数在读取时聚合（subject_rep），不改旧账。"""
    return log("signal", task=task, subject=subject,
               verdict="good" if helpful else "bad",
               note=note or ("helpful+1" if helpful else "harmful+1"))


def subject_rep():
    """全主体口碑聚合（ACE 计数器，2026-11-30 P0-1）：
    {subject: {"helpful": n, "harmful": n, "last": ts}}。

    信号来源（全部是已有动作的机械化，无一新增人工步骤）：
    - part_promote（用户拍板转正）→ helpful
    - part_drop（用户拍板弃用）  → harmful
    - recipe_promote（配方卡成片确认转正，S12 起落账带卡 id）→ helpful
      （2026-12-02 修复：此前 subject_rep 只认 part_*，配方卡账写了
       消费端不认——口碑计数恒为空的孤岛账，典型数据不通）
    - recipe_drop（配方卡弃用）→ harmful
    - check 自检 5/5 → subject="selfcheck" helpful；有失败 → harmful；
      同任务第二次及以后的 check = 返工 → 额外 harmful
    - kind=signal（通用入口）→ 按 verdict 直接计
    旧账条目缺字段时按无此信号兜底，绝不为凑计数编造。"""
    rep = {}
    seen_check_tasks = set()

    def _bump(subject, good, ts):
        d = rep.setdefault(subject, {"helpful": 0, "harmful": 0, "last": ""})
        d["helpful" if good else "harmful"] += 1
        d["last"] = ts

    for r in entries():
        k = r.get("kind")
        ts = r.get("ts", "")
        if k in ("part_promote", "part_drop"):
            good = (k == "part_promote")
            for pid in r.get("part_ids") or [r.get("subject") or "?"]:
                _bump(pid, good, ts)
        elif k in ("recipe_promote", "recipe_drop"):
            # 配方卡：subject=卡 id（promote 带 rename 时落的是新名，与货架一致）
            subj = (r.get("subject") or "").strip()
            if subj:
                _bump(subj, k == "recipe_promote", ts)
        elif k == "check":
            t = r.get("task") or "?"
            good = (r.get("verdict") == "good")
            _bump("selfcheck", good, ts)
            if t in seen_check_tasks:
                _bump("selfcheck", False, ts)   # 同任务多次自检 = 返工，harmful+1
            seen_check_tasks.add(t)
        elif k == "signal":
            _bump(r.get("subject") or "?", r.get("verdict") == "good", ts)
    return rep


def recipe_rep():
    """配方卡口碑（2026-12-02 P1）：从 subject_rep() 过滤出真实存在的卡。
    消费端：recipes.search 排序加权 / list_cards 货架徽标 / digest 自动涵盖。
    不在这里校验卡是否还在库——账是事实，货架自己判断要不要摆。"""
    rep = subject_rep()
    return {k: v for k, v in rep.items() if k != "selfcheck"}


def digest(min_good=2, min_bad=1, top=12):
    """编排前注入的经验简报（arrange prompt 用）。空账返回 ""。

    口径（2026-11-30 P0-1 升级为计数排序）：好评 ≥min_good 次的主体标
    「优先考虑」；差评 ≥min_bad 次的标「谨慎/避开」；两类内部都按
    helpful/harmful 计数降序。只列 top，不灌全账——账本是倾向不是清单。
    """
    rep = subject_rep()
    if not rep:
        return ""
    good = sorted(((p, d) for p, d in rep.items()
                   if p != "selfcheck" and d["helpful"] >= min_good),
                  key=lambda x: -(x[1]["helpful"] - x[1]["harmful"]))[:top]
    bad = sorted(((p, d) for p, d in rep.items()
                  if p != "selfcheck" and d["harmful"] >= min_bad),
                 key=lambda x: -(x[1]["harmful"] - x[1]["helpful"]))[:top]
    if not good and not bad:
        return ""
    lines = ["", "## 经验账本（来自用户拍板与自检结果，倾向提示非硬规则）"]
    if good:
        lines.append("**多次好评的主体**（编排/写稿时优先考虑）：" +
                     "、".join("%s(好%d)" % (p, d["helpful"]) for p, d in good))
    if bad:
        lines.append("**有差评记录的主体**（谨慎引用，除非语境特别合适）：" +
                     "、".join("%s(差%d)" % (p, d["harmful"]) for p, d in bad))
    sc = rep.get("selfcheck")
    if sc:
        lines.append("自检口碑：通过 %d 次 / 失败或返工 %d 次——失败多的环节先自查再出手。"
                     % (sc["helpful"], sc["harmful"]))
    lines.append("（这只是历史倾向：当前视频语境语义仍优先——不合适就别硬用。）")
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
    srep = subject_rep()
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
        # ACE 计数器（P0-1）：全主体 helpful/harmful 汇总，供能力曲线消费
        "helpful_n": sum(d["helpful"] for d in srep.values()),
        "harmful_n": sum(d["harmful"] for d in srep.values()),
        "selfcheck": srep.get("selfcheck") or {"helpful": 0, "harmful": 0},
    }
