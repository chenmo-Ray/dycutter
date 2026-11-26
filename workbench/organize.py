"""归拢层（Organize）——分类不预设，由总调度 Agent 现场定义与演化。

用户拍板（2026-11-26 09:30）：
  不预设分类/模块。分类是动态的，由 AI 总调度归拢；
  UI 不写死，支持总调度自行添加。

设计：
  - 零件/风格/规则统一用开放标签 tags[]（kind 降级为初始标签之一，仅兼容存量）
  - 簇（cluster）本身也是数据：data/clusters.json，Agent 可随时建/改名/解散
  - 每次写操作：先备份原 json → 写流水 data/organize_log.jsonl（append-only，可回退）
  - 本模块只动数据，不碰 UI；前端页签从 tags 聚合动态生成（步骤 2）
"""

import json
import os
import shutil
import time

from workbench.store import DATA, get_parts, save_parts, get_styles, save_styles

LOG_FILE = os.path.join(DATA, "organize_log.jsonl")
CLUSTER_FILE = os.path.join(DATA, "clusters.json")
BK_DIR = os.path.join(DATA, "_backup_organize")

# 存量 kind → 初始 tag（一次性兼容映射，不是分类体系；Agent 可随时改）
KIND_TAG = {
    "motion": "动效", "layout": "版式", "color": "配色", "type": "字体",
    "light": "打光", "bg": "背景", "aesthetic": "审美", "sound": "声音",
    "shape": "形状", "text": "文字", "image": "图片", "transition": "转场",
    "copy": "文案",
}


def _now():
    return time.strftime("%Y-%m-%d %H:%M:%S")


def _backup(filename):
    """写前备份：library 类数据改动一律先留底（只移不删铁律）。"""
    src = os.path.join(DATA, filename)
    if not os.path.exists(src):
        return ""
    os.makedirs(BK_DIR, exist_ok=True)
    dst = os.path.join(BK_DIR, "%s_%s" % (time.strftime("%Y%m%d_%H%M%S"), filename))
    shutil.copy2(src, dst)
    return dst


def _log(op):
    """归拢流水：append-only，一行一操作，回退就照着流水逆推。
    流水写完顺手 git 落库（2026-11-26 拍板「落库即 commit」）——
    覆盖 tag/untag/rename_tag/cluster/merge/set_parts 全部写点；
    commit 失败只 warn 进流水，不阻断（备份+流水已在前，git 是第三重保险）。"""
    op["t"] = _now()
    with open(LOG_FILE, "a", encoding="utf-8") as f:
        f.write(json.dumps(op, ensure_ascii=False) + "\n")
    try:
        from workbench import gitlog as G
        files = [os.path.join(DATA, x) for x in ("parts.json", "styles.json",
                                                 "clusters.json")]
        if os.path.exists(CLUSTER_FILE):
            files.append(CLUSTER_FILE)
        files.append(LOG_FILE)
        r = G.autocommit(files, "organize:" + str(op.get("op", "")),
                         ",".join(map(str, (op.get("ids") or op.get("dups")
                                            or [op.get("name") or ""])))[:60])
        if not r.get("ok"):
            _log_raw({"op": "git_warn", "err": r.get("error")})
        elif r.get("commit"):
            op["git"] = r["commit"]          # 返回值里带 hash，工具层可透出
    except Exception:
        pass                                 # gitlog 坏了不许拖垮归拢主流程


def _log_raw(op):
    """git_warn 专用：不能再走 _log（会递归）。"""
    op["t"] = _now()
    with open(LOG_FILE, "a", encoding="utf-8") as f:
        f.write(json.dumps(op, ensure_ascii=False) + "\n")


def _ensure_tags(item):
    """存量条目补 tags：kind 映射成初始标签；新条目没 kind 就给「未归类」。"""
    tags = item.get("tags")
    if isinstance(tags, list):
        return tags
    k = item.get("kind") or ""
    item["tags"] = [KIND_TAG[k]] if k in KIND_TAG else ["未归类"]
    return item["tags"]


def _load(path, default):
    if os.path.exists(path):
        try:
            return json.load(open(path, encoding="utf-8"))
        except Exception:
            pass
    return default


# ═══════════════ 核心：organize 各操作 ═══════════════

def list_tags():
    """聚合当前标签体系：零件 + 风格 + 簇。UI 动态页签直接吃这个。"""
    parts = get_parts().get("items", [])
    styles = get_styles().get("items", [])
    agg = {}
    for x in parts + styles:
        for t in _ensure_tags(x):
            agg.setdefault(t, {"count": 0, "part_ids": [], "style_ids": []})
            agg[t]["count"] += 1
            (agg[t]["part_ids" if "pt_" in x.get("id", "") else "style_ids"]
             .append(x["id"]))
    clusters = _load(CLUSTER_FILE, {"items": []}).get("items", [])
    return {"tags": agg, "clusters": clusters,
            "untagged": [x["id"] for x in parts + styles if not x.get("tags")]}


def tag(ids, tags, kind="part"):
    """给零件/风格打标（多标签，追加不覆盖）。ids 可批量。"""
    if isinstance(ids, str):
        ids = [ids]
    if isinstance(tags, str):
        tags = [tags]
    bk = _backup("parts.json" if kind == "part" else "styles.json")
    store = get_parts() if kind == "part" else get_styles()
    saver = save_parts if kind == "part" else save_styles
    hit, miss = [], list(ids)
    for x in store.get("items", []):
        if x.get("id") in ids:
            cur = _ensure_tags(x)
            x["tags"] = sorted(set(cur) | set(tags))
            hit.append(x["id"])
            miss.remove(x["id"])
    saver(store)
    _log({"op": "tag", "kind": kind, "ids": hit, "tags": tags, "backup": bk})
    return {"ok": True, "tagged": hit, "miss": miss}


def untag(ids, tags, kind="part"):
    if isinstance(ids, str):
        ids = [ids]
    if isinstance(tags, str):
        tags = [tags]
    bk = _backup("parts.json" if kind == "part" else "styles.json")
    store = get_parts() if kind == "part" else get_styles()
    saver = save_parts if kind == "part" else save_styles
    hit = []
    for x in store.get("items", []):
        if x.get("id") in ids:
            before = x.get("tags") or []
            x["tags"] = [t for t in before if t not in tags] or ["未归类"]
            hit.append(x["id"])
    saver(store)
    _log({"op": "untag", "kind": kind, "ids": hit, "tags": tags, "backup": bk})
    return {"ok": True, "untagged": hit}


def rename_tag(old, new, kind="all"):
    """标签改名：所有条目同步（分类语义演进的主通道）。"""
    out = {}
    for kind_n in (["part", "style"] if kind == "all" else [kind]):
        bk = _backup("parts.json" if kind_n == "part" else "styles.json")
        store = get_parts() if kind_n == "part" else get_styles()
        saver = save_parts if kind_n == "part" else save_styles
        n = 0
        for x in store.get("items", []):
            tags = x.get("tags") or []
            if old in tags:
                x["tags"] = sorted(set([new if t == old else t for t in tags]))
                n += 1
        saver(store)
        out[kind_n] = n
        _log({"op": "rename_tag", "old": old, "new": new, "kind": kind_n,
              "n": n, "backup": bk})
    return {"ok": True, **out}


def cluster(name, member_ids=None, action="create", desc=""):
    """命名簇：Agent 现场定义的分类单元（可跨零件/风格/规则）。"""
    d = _load(CLUSTER_FILE, {"items": []})
    hit = next((c for c in d["items"] if c["name"] == name), None)
    if action == "create":
        if hit:
            hit["members"] = sorted(set(hit["members"]) | set(member_ids or []))
        else:
            d["items"].append({"name": name, "members": member_ids or [],
                               "desc": desc, "t": _now()})
    elif action == "update" and hit:
        if member_ids is not None:
            hit["members"] = member_ids
        if desc:
            hit["desc"] = desc
    elif action == "dissolve" and hit:
        d["items"].remove(hit)
    _backup("clusters.json") if os.path.exists(CLUSTER_FILE) else None
    with open(CLUSTER_FILE, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    _log({"op": "cluster_" + action, "name": name, "members": member_ids})
    return {"ok": True, "clusters": d["items"]}


def merge(dup_ids, keep_id, kind="part"):
    """合并重复条目：副条目标记 merged_into（不物理删，可查可回退）。"""
    bk = _backup("parts.json" if kind == "part" else "styles.json")
    store = get_parts() if kind == "part" else get_styles()
    saver = save_parts if kind == "part" else save_styles
    n = 0
    for x in store.get("items", []):
        if x.get("id") in dup_ids and x["id"] != keep_id:
            x["merged_into"] = keep_id
            n += 1
    saver(store)
    _log({"op": "merge", "kind": kind, "dups": dup_ids, "keep": keep_id,
          "backup": bk})
    return {"ok": True, "merged": n, "keep": keep_id}


def apply(action, **kw):
    """统一入口（Agent 工具直接调这个）。"""
    fn = {"list_tags": list_tags, "tag": tag, "untag": untag,
          "rename_tag": rename_tag, "cluster": cluster, "merge": merge}
    if action not in fn:
        return {"ok": False, "error": "未知操作 %s，可用: %s" % (action, ", ".join(fn))}
    return fn[action](**kw)
