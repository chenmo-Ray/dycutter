# -*- coding: utf-8 -*-
"""workbench/evolve.py —— 进化层（待确认池 / 冲突检查 / 快照 / 回滚）

用户定的三条规矩（2026-11-24 00:31），代码必须照着来，不许自己放宽：
  ① **先谈后入库**：模型提议的规律先落「待确认池」，用户点头才转正。
     绝不自动写正式库 —— 自动入库等于让模型自己改自己的评分标准。
  ② **冲突必须问**：新规律和旧规律矛盾时不覆盖、也不许两条并存装没事，
     要出对比卡（旧条 / 新条 / 冲突点 / 建议）让用户选：覆盖 / 并存打标 / 丢弃。
  ③ **入库前拍快照**：把要改的资产**原样拷一份**并记 manifest（改前值/改后值/
     哪条规律驱动的），支持一键回滚。快照只对「已确认入库」的动作拍，
     没转正的提议不留版本，否则一年下来全是垃圾目录。

快照范围 = 5 类资产（用户在 2026-11-24 01:16 确认「按你的建议走」）：
  零件库 / 文案规则 / 模型配置 / 记忆层语料 / 模板清单（风格库并入零件库一组）
版式文件（scene.js / film.js）**不进快照** —— 那是人工改的，不该由进化动。

目录约定：
  workbench/data/_snapshots/<YYYYmmdd_HHMM>_<tag>/   每次入库一份
    manifest.json                                    谁、为什么、动过哪些文件
    <文件名>                                         改之前的原样副本
  workbench/data/evolution/pending.jsonl             待确认池（append-only）
  workbench/data/evolution/changelog.jsonl           正向记录：提议→确认→回滚
"""

import difflib
import hashlib
import json
import os
import shutil
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DATA = os.path.join(HERE, "data")
SNAP_DIR = os.path.join(DATA, "_snapshots")
EVO_DIR = os.path.join(DATA, "evolution")
PENDING = os.path.join(EVO_DIR, "pending.jsonl")
CHANGELOG = os.path.join(EVO_DIR, "changelog.jsonl")

# 资产表：id → (相对 ROOT 的路径, 中文名)
# 只收「会被进化改写」的文件。加新资产前先问自己：模型真会动它吗？
ASSETS = {
    "script_lib": ("workbench/data/script_lib.json", "文案规则库"),
    "parts":      ("workbench/data/parts.json", "零件库"),
    "styles":     ("workbench/data/styles.json", "风格库"),
    "knowledge":  ("workbench/data/editing_knowledge.md", "记忆层语料"),
    "templates":  ("workbench/data/templates.json", "模板清单"),
    "ai_config":  ("config/ai.json", "模型配置"),
}

# 一条规律必须说清「改成什么」「说给谁听」，否则就是空话
RULE_FIELDS = ("target", "name", "desc", "rule_file")

_SIM_CONFLICT = 0.62      # 描述相似度超过这条 = 说的是同一件事，内容不同就是冲突


def _now():
    return time.strftime("%Y-%m-%d %H:%M:%S")


def _ensure():
    os.makedirs(EVO_DIR, exist_ok=True)
    os.makedirs(SNAP_DIR, exist_ok=True)


def _read_json(p, default=None):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default if default is not None else {}


def _sha1(p):
    h = hashlib.sha1()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _append(path, rec):
    _ensure()
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")


def _read_lines(path):
    out = []
    if not os.path.exists(path):
        return out
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                out.append(json.loads(line))
            except Exception:
                continue
    return out


# ══════════════ 资产清单 ══════════════

def assets_payload():
    """给界面看：每类资产在不在、多大、最后改的时间、有多少条快照。"""
    out = []
    for aid, (rel, cn) in ASSETS.items():
        p = os.path.join(ROOT, rel)
        ok = os.path.isfile(p)
        out.append({
            "id": aid, "name": cn, "rel": rel, "exists": ok,
            "size": os.path.getsize(p) if ok else 0,
            "mtime": (time.strftime("%Y-%m-%d %H:%M", time.localtime(os.path.getmtime(p)))
                      if ok else ""),
        })
    return out


# ══════════════ 快照 ══════════════

def snapshot(tag="manual", note="", files=None, rule=None):
    """把指定资产原样拷一份，写 manifest。

    files 不传 = 拍全部资产。**只拷文件，不做任何格式转换** ——
    回滚要能 1:1 还原，转一手就不是原样了。
    """
    _ensure()
    picks = files or list(ASSETS.keys())
    sid = time.strftime("%Y%m%d_%H%M%S") + "_" + str(tag or "manual")
    d = os.path.join(SNAP_DIR, sid)
    # 同一秒内连拍两次，加后缀，绝不覆盖上一份
    n = 1
    while os.path.exists(d):
        n += 1
        d = os.path.join(SNAP_DIR, sid + f"_{n}")
    os.makedirs(d, exist_ok=True)

    man = {"id": os.path.basename(d), "at": _now(), "tag": tag, "note": note,
           "rule": rule or {}, "files": []}
    for aid in picks:
        meta = ASSETS.get(aid)
        if not meta:
            continue
        rel = meta[0]
        src = os.path.join(ROOT, rel)
        if not os.path.isfile(src):
            man["files"].append({"asset": aid, "rel": rel, "exists": False})
            continue
        # 平铺存：资产都是单文件；哪天出现多文件资产再按目录拷
        dst = os.path.join(d, os.path.basename(rel))
        shutil.copy2(src, dst)
        man["files"].append({"asset": aid, "rel": rel, "exists": True,
                             "backup": os.path.basename(dst),
                             "sha1": _sha1(src), "size": os.path.getsize(src)})
    with open(os.path.join(d, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(man, f, ensure_ascii=False, indent=2)
    _append(CHANGELOG, {"at": man["at"], "act": "snapshot", "snapshot": man["id"],
                        "note": note, "rule": rule or {}})
    return man


def snapshots(limit=60):
    """列快照，新的在前。只读目录，不依赖 changelog（changelog 可以丢，文件不能丢）。"""
    out = []
    if not os.path.isdir(SNAP_DIR):
        return out
    for name in sorted(os.listdir(SNAP_DIR), reverse=True):
        d = os.path.join(SNAP_DIR, name)
        mf = os.path.join(d, "manifest.json")
        if not os.path.isfile(mf):
            continue
        man = _read_json(mf, {}) or {}
        man.setdefault("id", name)
        man["n_files"] = sum(1 for x in man.get("files") or [] if x.get("exists"))
        out.append(man)
        if len(out) >= limit:
            break
    return out


def rollback(sid):
    """按快照 1:1 还原文件。

    还原前**先给现状拍一份**（tag=prerollback）——
    回滚本身也是一次改动，回滚错了还得能回滚回来，否则越滚越乱。
    """
    d = os.path.join(SNAP_DIR, sid)
    mf = os.path.join(d, "manifest.json")
    if not os.path.isfile(mf):
        return {"ok": False, "error": f"找不到快照 {sid}"}
    man = _read_json(mf, {}) or {}
    live = [x["asset"] for x in (man.get("files") or []) if x.get("exists")]
    if live:
        snapshot(tag="prerollback", note="回滚前自动备份现状（回滚也能回滚）",
                 files=live, rule={"from_rollback": sid})

    done, miss = [], []
    for x in man.get("files") or []:
        if not x.get("exists"):
            continue
        b = os.path.join(d, x.get("backup") or "")
        dst = os.path.join(ROOT, x["rel"])
        if not os.path.isfile(b):
            miss.append(x["rel"])
            continue
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copy2(b, dst)
        done.append(x["rel"])
    _append(CHANGELOG, {"at": _now(), "act": "rollback", "snapshot": sid,
                        "restored": done, "missing": miss})
    return {"ok": bool(done), "snapshot": sid, "restored": done, "missing": miss,
            "error": "" if done else "快照里没有可还原的文件"}


# ══════════════ 待确认池 + 冲突检查 ══════════════

def _norm(s):
    return "".join(str(s or "").split()).lower()


def _sim(a, b):
    return difflib.SequenceMatcher(None, _norm(a), _norm(b)).ratio()


def _existing_rules(target):
    """把某类资产的现有条目拉平成统一形状，供比较。

    这里**故意不碰正式文件结构**：只读不改，读不出来就当空库，
    绝不因为读失败就允许「反正没冲突」直接入库。
    """
    p = os.path.join(ROOT, (ASSETS.get(target) or ["", ""])[0])
    d = _read_json(p, {})
    items = d.get("items") if isinstance(d, dict) else None
    return items if isinstance(items, list) else []


def conflicts(rule):
    """新规律 vs 现有条目，返回冲突列表（空 = 不冲突）。"""
    target = rule.get("target")
    out = []
    for it in _existing_rules(target):
        name_a, name_b = _norm(it.get("name")), _norm(rule.get("name"))
        desc_a, desc_b = it.get("desc") or it.get("rule_file"), rule.get("desc")
        body_a = it.get("rule_file") or it.get("desc")
        body_b = rule.get("rule_file") or rule.get("desc")
        same_name = bool(name_a) and name_a == name_b
        sim = _sim(desc_a, desc_b)
        if not same_name and sim < _SIM_CONFLICT:
            continue
        if _norm(body_a) == _norm(body_b) and not same_name:
            continue          # 说的是一模一样的事 → 重复，不是冲突
        kind = "同名不同内容" if same_name else "说的是同一件事但内容不同"
        if _norm(body_a) == _norm(body_b):
            kind = "重复（内容完全一致）"
        out.append({"kind": kind, "old": {
            "id": it.get("id"), "name": it.get("name"), "desc": it.get("desc"),
            "rule_file": it.get("rule_file"), "niche": it.get("niche"),
            "updated": it.get("updated")}, "sim": round(sim, 2)})
    return out


def _new_rid():
    """按秒生成 id，撞了就自增。

    ★ 为什么不能只用时间戳（实测踩过）：同一秒内连提两条，两条共用
      一个 id，`_mark` 按 id 查找就会张冠李戴 —— 确认了 A 结果改的是 B。
    """
    base = "ev_" + time.strftime("%Y%m%d_%H%M%S")
    used = {r.get("id") for r in _read_lines(PENDING)}
    rid, n = base, 1
    while rid in used:
        n += 1
        rid = f"{base}_{n}"
    return rid


def propose(rule):
    """模型提议一条规律 → 落待确认池（**不动正式库**）。

    返回里带上 conflicts，调用方（总调度/界面）必须把它们摆给用户看。
    """
    _ensure()
    r = dict(rule or {})
    miss = [k for k in RULE_FIELDS if not str(r.get(k) or "").strip()]
    if miss:
        return {"ok": False, "error": "缺少字段：" + "、".join(miss) +
                                     "（target/name/desc/rule_file 都要写清）"}
    if r["target"] not in ASSETS:
        return {"ok": False,
                "error": f"target 只能是 {list(ASSETS)}，收到 {r['target']}"}
    # 池子里已有同名待确认 → 不重复堆，提示用户先处理那条
    for old in pending():
        if _norm(old.get("rule", {}).get("name")) == _norm(r["name"]) and \
                old.get("rule", {}).get("target") == r["target"]:
            return {"ok": False, "error": f"待确认池里已有一条同名的（{old['id']}），"
                                         f"先处理它再提新的", "dup": old["id"]}
    rid = _new_rid()
    rec = {"id": rid, "at": _now(), "state": "pending",
           "rule": r, "conflicts": conflicts(r), "note": r.get("note") or ""}
    _append(PENDING, rec)
    return {"ok": True, "id": rid, "conflicts": rec["conflicts"],
            "msg": "已进待确认池，等用户点头才入正式库"}


def pending():
    """待确认的（state==pending）。同一 id 出现多次时以最后一条为准。"""
    latest = {}
    for r in _read_lines(PENDING):
        latest[r.get("id")] = r
    return [r for r in latest.values() if r.get("state") == "pending"]


def _mark(rid, state, extra=None):
    rec = {"id": rid, "at": _now(), "state": state}
    rec.update(extra or {})
    _append(PENDING, rec)


def confirm(rid, decision="update", by="user"):
    """用户点头后入库。decision: update 覆盖 / coexist 并存(旧条打标) / drop 丢弃。"""
    rec = next((r for r in pending() if r.get("id") == rid), None)
    if not rec:
        return {"ok": False, "error": f"待确认池里没有 {rid}（可能已处理）"}
    rule = rec.get("rule") or {}
    if decision == "drop":
        _mark(rid, "dropped", {"by": by})
        return {"ok": True, "state": "dropped", "msg": "已丢弃，未改正式库"}
    if decision not in ("update", "coexist"):
        return {"ok": False, "error": "decision 只能是 update / coexist / drop"}

    target = rule["target"]
    rel, cn = ASSETS[target]
    p = os.path.join(ROOT, rel)

    # ① 先拍快照（规矩③：入库前必须有旧版本）
    man = snapshot(tag="evolve", note=f"入库前：{rule.get('name')}",
                   files=[target],
                   rule={"id": rid, "name": rule.get("name"),
                         "decision": decision, "by": by})

    # ② 再改文件
    if rel.endswith(".md"):
        with open(p, "a", encoding="utf-8") as f:
            f.write(f"\n### {rule.get('name')}\n{rule.get('rule_file') or rule.get('desc')}\n")
        applied = "appended"
    else:
        d = _read_json(p, {"items": []})
        if not isinstance(d, dict):
            d = {"items": []}
        items = d.setdefault("items", [])
        hit = None
        for it in items:
            if _norm(it.get("name")) == _norm(rule.get("name")):
                hit = it
                break
        now = _now()
        if hit and decision == "update":
            hit.update({"desc": rule.get("desc"), "rule_file": rule.get("rule_file"),
                        "updated": now,
                        "iterations": (hit.get("iterations") or []) + [{
                            "at": now, "by": by, "from": "evolve",
                            "note": f"覆盖自 {rid}", "snapshot": man["id"]}]})
            applied = "updated"
        elif hit and decision == "coexist":
            hit["superseded"] = now       # 打标不删：旧规律留着可查，但不再生效
            items.append({"id": rid, "created": now, "updated": now,
                          "name": rule.get("name"), "niche": rule.get("niche") or "通用",
                          "desc": rule.get("desc"), "rule_file": rule.get("rule_file"),
                          "source": rule.get("source") or "进化层（用户确认）",
                          "supersedes": hit.get("id"), "mounted": True,
                          "iterations": [{"at": now, "by": by, "note": f"并存替代 {hit.get('id')}"}]})
            applied = "coexist"
        elif hit:
            hit.update({"desc": rule.get("desc"), "rule_file": rule.get("rule_file"),
                        "updated": now})
            applied = "updated"
        else:
            items.append({"id": rid, "created": now, "updated": now,
                          "name": rule.get("name"), "niche": rule.get("niche") or "通用",
                          "desc": rule.get("desc"), "rule_file": rule.get("rule_file"),
                          "source": rule.get("source") or "进化层（用户确认）",
                          "mounted": True, "iterations": []})
            applied = "added"
        with open(p, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=2)

    _mark(rid, "applied", {"decision": decision, "by": by, "snapshot": man["id"],
                           "applied": applied, "asset": target, "name": cn})
    _append(CHANGELOG, {"at": _now(), "act": "apply", "rule_id": rid,
                        "name": rule.get("name"), "asset": target,
                        "decision": decision, "snapshot": man["id"], "by": by})
    # 落库即 commit（2026-11-26 拍板）：资产 + 待确认池流水一起入库
    git_r = {"ok": True, "skipped": "unavailable"}
    try:
        from workbench.gitlog import autocommit
        git_r = autocommit([p, PENDING, CHANGELOG],
                           "confirm_rule", f"{cn} ({applied})")
    except Exception:
        pass
    return {"ok": True, "state": "applied", "applied": applied, "asset": target,
            "snapshot": man["id"], "git": git_r,
            "msg": f"已入库到「{cn}」（{applied}），改动前快照 {man['id']}，可回滚"}


def changelog(limit=80):
    rows = _read_lines(CHANGELOG)
    return rows[-limit:][::-1]


def payload():
    return {"assets": assets_payload(), "pending": pending(),
            "snapshots": snapshots(30), "changelog": changelog(30),
            "rules": {"先谈后入库": True, "冲突必须问": True,
                      "入库前拍快照": True, "快照范围": "5 类资产（版式不进）"}}
