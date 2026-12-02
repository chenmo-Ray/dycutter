# -*- coding: utf-8 -*-
"""ai/recipes.py — 配方库 store（五批V2 S3，方案 8.15/9.4 落位）

配方卡 = 说明体六段式 md 文件（workbench/recipes/<类>/xxx.md），store 三件事：
  1. 索引   build_index()  扫全部 md 解析 frontmatter → workbench/data/recipes.json
  2. 检索   search(query)  语义+关键词混合；语义=ark embeddings
             （Agent Plan 通道 /api/plan/v3/embeddings + doubao-embedding-vision，
             2026-11-30 实测打通，2048 维；卡片向量本地缓存，只对增量/new 卡调 API）
  3. 全文   read_full(ref) 按卡名或路径取全文+路径（交接契约：给路径让 worker 回读原件）
  4. 登记   register(...)   trial 态入库；无来源证据链直接拒绝（五闸门口径）

库的口径（拍板延续）：
- 无 mounted 概念——怎么选卡是 AI 按语境定的事，库只管存和检索（2026-11-27 废除挂载）；
- 卡是指导不是硬规则（2026-11-30 硬规定 8.13），store 不做任何"必须引用"的强制；
- 旧 script_lib.json 文案规则只读共存，本模块不读写它（迁移是 S4 蒸馏的活）。

用法：
  python -m ai.recipes --rebuild                  # 重建索引
  python -m ai.recipes --search "观众需要安全感"   # 检索测试
  python -m ai.recipes --show hook-five-openers   # 全文
"""
import json
import os
import re
import sys
import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RECIPES_DIR = os.path.join(ROOT, "workbench", "recipes")
INDEX_PATH = os.path.join(ROOT, "workbench", "data", "recipes.json")
EMBED_NEG_CACHE_TTL = 86400  # embedding 探测失败后的负缓存秒数
VECTOR_URL = ("https://ark.cn-beijing.volces.com/api/plan/v3/embeddings")
VECTOR_MODEL = "doubao-embedding-vision"  # 2026-11-30 实测 OK，dim=2048
VECTOR_CACHE_PATH = os.path.join(ROOT, "workbench", "data", "recipe_vectors.json")

# 类别名 → 子目录（新增类在这里加一行）
CATEGORY_DIRS = {
    "script": "script",      # 文案配方
    "narration": "narration",  # 口播呈现配方
    "motion": "motion",      # 动效配方（S4 起产）
    "layout": "layout",      # 版式配方（S4 起产）
    "template": "template",  # 模板配方（S4 起产）
    "transition": "transition",  # 转场配方（S4 移植）
    "camera": "camera",      # 运镜/UI截图配方（产品宣传赛道，S4 移植）
    "sound": "sound",        # 声音配方（S4 起产）
}


# ---------- frontmatter 解析 ----------

def parse_card(path):
    """解析一张卡。返回 dict（含 frontmatter 字段与正文），失败返回 None。"""
    try:
        with open(path, encoding="utf-8") as f:
            text = f.read()
    except OSError:
        return None
    m = re.match(r"^---\s*\n(.*?)\n---\s*\n?(.*)$", text, re.S)
    if not m:
        return None
    fm_raw, body = m.group(1), m.group(2)
    fm = {}
    for line in fm_raw.splitlines():
        if ":" in line:
            k, _, v = line.partition(":")
            fm[k.strip()] = v.strip()
    if not fm.get("name"):
        fm["name"] = os.path.splitext(os.path.basename(path))[0]
    return {"frontmatter": fm, "body": body, "path": path}


def _card_id(path, fm):
    return fm.get("name") or os.path.splitext(os.path.basename(path))[0]


def _search_text(fm, body):
    """检索文本 = 卡名+类别+一句话+适用+小节标题+正文前600字。"""
    heads = re.findall(r"^#{1,3}\s+(.+)$", body, re.M)
    parts = [fm.get("name", ""), fm.get("类别", ""), fm.get("一句话", ""),
             fm.get("适用", ""), " ".join(heads), body[:600]]
    return " ".join(p for p in parts if p)


# ---------- 索引 ----------

def build_index():
    """扫 recipes 目录重建索引。返回索引 dict。

    S12（2026-12-01）：状态=dropped 的卡不进索引（归档=从货架摘下，
    文件保留可追溯）；trial 卡单独计数，确认卡/库健康看它。"""
    entries = []
    for cat_dir, sub in CATEGORY_DIRS.items():
        d = os.path.join(RECIPES_DIR, sub)
        if not os.path.isdir(d):
            continue
        for fn in sorted(os.listdir(d)):
            if not fn.endswith(".md"):
                continue
            path = os.path.join(d, fn)
            card = parse_card(path)
            if card is None:
                continue
            fm = card["frontmatter"]
            if (fm.get("状态") or "").strip() == "dropped":
                continue    # 已弃用：文件留着（账要能对回去），货架不摆
            rel = os.path.relpath(path, ROOT).replace("\\", "/")
            entries.append({
                "id": _card_id(path, fm),
                "file": rel,
                "category": fm.get("类别", cat_dir),
                "one_liner": fm.get("一句话", ""),
                "apply": fm.get("适用", ""),
                "energy": fm.get("能量", ""),
                "duration": fm.get("时长", ""),
                "evidence": fm.get("证据来源") or fm.get("证据", ""),
                "status": fm.get("状态", "formal"),
                "relates_to": fm.get("relates_to", ""),
                "search_text": _search_text(fm, card["body"]),
            })
    index = {
        "built_at": datetime.datetime.now().isoformat(timespec="seconds"),
        "count": len(entries),
        "trial_n": sum(1 for e in entries if e["status"] == "trial"),
        "vector_backend": _vector_backend_status(),
        "cards": entries,
    }
    os.makedirs(os.path.dirname(INDEX_PATH), exist_ok=True)
    with open(INDEX_PATH, "w", encoding="utf-8") as f:
        json.dump(index, f, ensure_ascii=False, indent=1)
    return index


def load_index():
    if not os.path.exists(INDEX_PATH):
        return build_index()
    with open(INDEX_PATH, encoding="utf-8") as f:
        return json.load(f)


# ---------- 货架清单（S13 配方库页数据源） ----------

def list_cards():
    """配方库页清单：逐卡现读 frontmatter（索引是检索用的，货架要新鲜状态
    ——刚转正/刚弃用的卡点开页签就得是新的，不走索引缓存）。
    证据帧从「证据来源」行解析（…·帧:a.jpg,b.png），配证据目录给前端出缩略图。
    P1（2026-12-02）：每卡带 rep（经验账口碑 helpful/harmful，无账不带字段）。"""
    cards = []
    rep = _rep_map()
    for cat_dir, sub in CATEGORY_DIRS.items():
        d = os.path.join(RECIPES_DIR, sub)
        if not os.path.isdir(d):
            continue
        for fn in sorted(os.listdir(d)):
            if not fn.endswith(".md"):
                continue
            card = parse_card(os.path.join(d, fn))
            if card is None:
                continue
            fm = card["frontmatter"]
            if (fm.get("状态") or "").strip() == "dropped":
                continue    # 与索引同口径：弃用的不摆货架
            ev_line = fm.get("证据来源") or fm.get("证据") or ""
            m = re.search(r"·帧:([^\n]+)", ev_line)
            frames = [x.strip() for x in m.group(1).split(",") if x.strip()] if m else []
            card = {
                "id": _card_id(os.path.join(d, fn), fm),
                "category": cat_dir,
                "status": (fm.get("状态") or "formal").strip(),
                "one_liner": fm.get("一句话", ""),
                "apply": fm.get("适用", ""),
                "evidence": ev_line,
                "evidence_dir": fm.get("证据目录", ""),
                "frames": frames,
            }
            r_entry = rep.get(card["id"])
            if r_entry:
                card["rep"] = {"helpful": r_entry.get("helpful", 0),
                               "harmful": r_entry.get("harmful", 0)}
            cards.append(card)
    return {"ok": True, "count": len(cards),
            "trial_n": sum(1 for c in cards if c["status"] == "trial"),
            "cards": cards}


# ---------- 向量后端（当前不可用，自动探测+负缓存，接口保持） ----------

def _vector_backend_status():
    """探测 ark embeddings 可用性。结果（含失败）写进索引 meta，带 TTL。"""
    key_file = os.path.join(ROOT, "config", "ark.key")
    if not os.path.exists(key_file):
        return {"available": False, "reason": "no_key", "probed_at": _now()}
    if os.path.exists(INDEX_PATH):
        try:
            with open(INDEX_PATH, encoding="utf-8") as f:
                prev = json.load(f).get("vector_backend", {})
            if (not prev.get("available") and prev.get("reason") == "probe_failed"
                    and _age_seconds(prev.get("probed_at")) < EMBED_NEG_CACHE_TTL):
                return prev  # 24h 内不再重复探测
        except Exception:
            pass
    key = open(key_file, encoding="utf-8").read().strip()
    ok = _probe_embeddings(key)
    return {"available": ok,
            "reason": "ok" if ok else "probe_failed",
            "probed_at": _now()}


def _now():
    return datetime.datetime.now().isoformat(timespec="seconds")


def _age_seconds(iso):
    try:
        t = datetime.datetime.fromisoformat(iso)
        return (datetime.datetime.now() - t).total_seconds()
    except Exception:
        return EMBED_NEG_CACHE_TTL * 2


def _probe_embeddings(key):
    import urllib.request
    try:
        body = json.dumps({"model": VECTOR_MODEL, "input": ["probe"]}).encode()
        req = urllib.request.Request(
            VECTOR_URL, data=body,
            headers={"Content-Type": "application/json",
                     "Authorization": "Bearer " + key})
        r = urllib.request.urlopen(req, timeout=15)
        json.loads(r.read())
        return True
    except Exception:
        return False


def _embed(texts):
    """embedding 调用（Agent Plan 通道）。失败返回 None（search 自动回落关键词）。"""
    key_file = os.path.join(ROOT, "config", "ark.key")
    if not os.path.exists(key_file):
        return None
    key = open(key_file, encoding="utf-8").read().strip()
    import urllib.request
    try:
        body = json.dumps({"model": VECTOR_MODEL, "input": texts}).encode()
        req = urllib.request.Request(
            VECTOR_URL, data=body,
            headers={"Content-Type": "application/json",
                     "Authorization": "Bearer " + key})
        r = urllib.request.urlopen(req, timeout=60)
        d = json.loads(r.read())
        return [x["embedding"] for x in d["data"]]
    except Exception:
        return None


def _text_hash(s):
    import hashlib
    return hashlib.md5(s.encode("utf-8")).hexdigest()


def _card_vectors(cards):
    """卡片向量（带本地缓存）。返回与 cards 等长的向量列表，失败项为 None。
    缓存键 = 卡 id + search_text 哈希；卡内容变了自动重算，只对增量调 API。"""
    import urllib.request
    cache = {}
    if os.path.exists(VECTOR_CACHE_PATH):
        try:
            with open(VECTOR_CACHE_PATH, encoding="utf-8") as f:
                cache = json.load(f)
        except Exception:
            cache = {}
    vecs = [None] * len(cards)
    todo = []  # (idx, text)
    for i, c in enumerate(cards):
        key = c["id"]
        h = _text_hash(c["search_text"])
        hit = cache.get(key)
        if hit and hit.get("h") == h and isinstance(hit.get("v"), list):
            vecs[i] = hit["v"]
        else:
            todo.append((i, c["search_text"]))
    if todo:
        out = []
        CH = 8  # 实测上限 10 条/请求（400 InvalidParameter），8 留余量
        for i in range(0, len(todo), CH):
            batch = todo[i:i + CH]
            try:
                part = _embed([t for _, t in batch])
            except Exception:
                part = None
            if part:
                out.extend(part)
            else:
                out.extend([None] * len(batch))
        for (i, _), v in zip(todo, out):
            if v is None:
                continue
            vecs[i] = v
            cache[cards[i]["id"]] = {"h": _text_hash(cards[i]["search_text"]), "v": v}
        if any(v is not None for v in vecs):
            try:
                with open(VECTOR_CACHE_PATH, "w", encoding="utf-8") as f:
                    json.dump(cache, f, ensure_ascii=False)
            except Exception:
                pass  # 缓存写失败不影响本次检索
    return vecs


# ---------- 关键词打分（中文 bigram 重叠 + 字段加权） ----------

def _bigrams(s):
    s = re.sub(r"\s+", "", s)
    return {s[i:i + 2] for i in range(len(s) - 1)} if len(s) > 1 else {s}


def _keyword_score(query, entry):
    q_bi = _bigrams(query)
    if not q_bi:
        return 0.0
    text_bi = _bigrams(entry.get("search_text", ""))
    overlap = len(q_bi & text_bi) / len(q_bi)
    # 字段直接命中加权：卡名/一句话里出现 query 整词
    q = query.strip()
    boost = 0.0
    if q in entry.get("id", ""):
        boost += 0.6
    if q in entry.get("one_liner", ""):
        boost += 0.3
    if q in entry.get("apply", ""):
        boost += 0.3
    return min(overlap + boost, 1.0)


def _rep_map():
    """卡口碑 {id: {"helpful": n, "harmful": n}}（experience 账聚合）。
    读失败不影响检索——口碑是加强不是依赖（P1，2026-12-02）。"""
    try:
        from ai import experience as EX
        return EX.recipe_rep()
    except Exception:
        return {}


def _rep_bonus(rep_entry):
    """口碑净分 → 检索加分。口径：口碑是倾向不是主导——净分 helpful-harmful，
    每分 ±0.1、封顶 ±0.3（不喧宾夺主：语境语义相关度永远优先）。"""
    if not rep_entry:
        return 0.0
    net = rep_entry.get("helpful", 0) - rep_entry.get("harmful", 0)
    return max(-0.3, min(0.3, 0.1 * net))


# ---------- 三接口 ----------

def search(query, top_k=5, category=None, use_vector=True, use_rep=True):
    """检索配方卡。返回 [{id, file, category, one_liner, score, via, rep?}]。
    向量后端不可用时自动回落关键词（via=keyword），接口不变。
    use_rep（P1，2026-12-02）：按经验账口碑净分加权（±0.3 封顶），
    多次好评的卡往前排、有差评的往后靠——仍是倾向，语境相关度占主导。"""
    index = load_index()
    cards = [c for c in index["cards"]
             if category is None or category in c.get("category", "")]
    if not cards:
        return []

    rep = _rep_map() if use_rep else {}

    via = "keyword"
    scores = None
    vec_meta = index.get("vector_backend", {})
    if use_vector and vec_meta.get("available"):
        cv = _card_vectors(cards)
        qv = _embed([query]) if any(v is not None for v in cv) else None
        if qv and all(v is not None for v in cv):
            import numpy as np
            M = np.array(cv, dtype=float)
            q = np.array(qv[0], dtype=float)
            M = M / (np.linalg.norm(M, axis=1, keepdims=True) + 1e-9)
            qn = q / (np.linalg.norm(q) + 1e-9)
            sims = M @ qn
            scores = sims.tolist()
            via = "vector"

    results = []
    for i, c in enumerate(cards):
        kw = _keyword_score(query, c)
        if scores is not None:
            s = 0.7 * float(scores[i]) + 0.3 * kw
        else:
            s = kw
        r_entry = rep.get(c["id"])
        s += _rep_bonus(r_entry)
        item = {"id": c["id"], "file": c["file"], "category": c["category"],
                "one_liner": c["one_liner"], "status": c.get("status", "formal"),
                "score": round(float(s), 4), "via": via}
        if r_entry:
            item["rep"] = {"helpful": r_entry.get("helpful", 0),
                           "harmful": r_entry.get("harmful", 0)}
        results.append(item)
    results.sort(key=lambda r: r["score"], reverse=True)
    return results[:top_k]


def read_full(ref):
    """按卡名或路径取全文。交接契约口径：返回路径，消费者可直接回读文件。
    找不到返回 None。"""
    index = load_index()
    path = None
    for c in index["cards"]:
        if ref in (c["id"], c["file"]) or os.path.basename(ref) == os.path.basename(c["file"]):
            path = os.path.join(ROOT, c["file"])
            break
    if path is None:
        if os.path.exists(ref):
            path = ref
        else:
            return None
    with open(path, encoding="utf-8") as f:
        return {"file": os.path.relpath(path, ROOT).replace("\\", "/"),
                "text": f.read()}


def register(category, name, text, evidence, replaces=None, fm=None):
    """trial 态登记新卡。evidence 必填：{type, ref, frames?: [绝对路径]}。
    无证据链直接拒绝（五闸门口径：拦截点在入库）。

    fm：frontmatter 扩展字段（如 一句话/适用/能量）——8.14 极简 frontmatter
    要求卡带「一句话」，检索索引也吃它（_search_text）。
    S12（2026-12-01）：evidence.frames 给了就把截图拷进
    workbench/recipes/evidence/<name>/（卡自带证据，生产只读配方库
    不回读拆解件——8.5 改版口径）；frontmatter 证据行带帧名清单。"""
    if not isinstance(evidence, dict) or not evidence.get("type") or not evidence.get("ref"):
        return {"ok": False, "error": "登记被拒：缺来源证据链（type+ref）。"
                                      "配方必须来自已验证成片/对标拆解/明确人工来源。"}
    if category not in CATEGORY_DIRS:
        return {"ok": False, "error": f"未知类别 {category}，可选：{list(CATEGORY_DIRS)}"}
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{2,60}", name):
        return {"ok": False, "error": "卡名只允许小写字母/数字/连字符，3-60 位"}
    d = os.path.join(RECIPES_DIR, CATEGORY_DIRS[category])
    os.makedirs(d, exist_ok=True)
    path = os.path.join(d, name + ".md")
    if os.path.exists(path) and replaces != name:
        return {"ok": False, "error": f"卡已存在 {name}；更新需传 replaces=name 显式覆盖"}

    # 证据截图落位（拷贝失败不拦登记——截图是证据的加强不是证据本身）
    frame_names, ev_dir_rel = [], ""
    frames = [f for f in (evidence.get("frames") or []) if f and os.path.isfile(f)]
    if frames:
        ev_dir = os.path.join(RECIPES_DIR, "evidence", name)
        os.makedirs(ev_dir, exist_ok=True)
        import shutil
        for fp in frames:
            try:
                shutil.copyfile(fp, os.path.join(ev_dir, os.path.basename(fp)))
                frame_names.append(os.path.basename(fp))
            except Exception:
                pass
        if frame_names:
            ev_dir_rel = os.path.relpath(ev_dir, ROOT).replace("\\", "/")

    ev_line = f"{evidence['type']}·{evidence['ref']}"
    if frame_names:
        ev_line += "·帧:" + ",".join(frame_names)
    lines = [f"---", f"name: {name}", f"类别: {category}", "状态: trial"]
    for k, v in (fm or {}).items():
        if v:
            lines.append(f"{k}: {str(v).strip()}")
    lines += [f"证据来源: {ev_line}", f"证据目录: {ev_dir_rel}",
              f"登记时间: {_now()}", "---", ""]
    header = "\n".join(lines) + "\n"
    with open(path, "w", encoding="utf-8") as f:
        f.write(header + text if not text.startswith("---") else text)
    build_index()
    return {"ok": True, "id": name, "file": os.path.relpath(path, ROOT).replace("\\", "/"),
            "status": "trial", "evidence_frames": frame_names}


def _card_path(name):
    """卡名 → 文件路径（全类别找）。找不到返回 None。"""
    for sub in CATEGORY_DIRS.values():
        p = os.path.join(RECIPES_DIR, sub, name + ".md")
        if os.path.isfile(p):
            return p
    return None


def _set_status(name, status):
    """翻卡的状态行（frontmatter），翻完重建索引。"""
    path = _card_path(name)
    if not path:
        return {"ok": False, "error": f"找不到卡 {name}"}
    text = open(path, encoding="utf-8").read()
    new, n = re.subn(r"(^---\n(?:.*\n)*?状态:\s*)\S+", r"\g<1>" + status, text, count=1, flags=re.M)
    if not n:
        new = text.replace("---\n", "---\n状态: %s\n" % status, 1) if not text.startswith("状态:") else text
        if new == text:
            return {"ok": False, "error": f"卡 {name} 没有 frontmatter 状态行，无法翻转"}
    with open(path, "w", encoding="utf-8") as f:
        f.write(new)
    build_index()
    return {"ok": True, "id": name, "status": status,
            "file": os.path.relpath(path, ROOT).replace("\\", "/")}


def promote(name, rename="", note=""):
    """trial 卡转正（S12 闭环闸门：成片人工确认 → formal）。
    rename 给了顺带改名（文件+frontmatter 同步，旧名不留链接）。"""
    path = _card_path(name)
    if not path:
        return {"ok": False, "error": f"找不到卡 {name}"}
    card = parse_card(path)
    st = (card["frontmatter"].get("状态") or "formal").strip() if card else ""
    if st == "dropped":
        return {"ok": False, "error": f"卡 {name} 已弃用，先重新登记 trial 才能转正"}
    r = _set_status(name, "formal")
    if r.get("ok") and rename and re.fullmatch(r"[a-z0-9][a-z0-9_-]{2,60}", rename) \
            and rename != name:
        old_path = _card_path(name)
        cat_dir = os.path.dirname(old_path)
        new_path = os.path.join(cat_dir, rename + ".md")
        if os.path.exists(new_path):
            r["warn"] = f"目标名 {rename} 已占用，改名跳过（内容已转正）"
        else:
            txt = open(old_path, encoding="utf-8").read()
            txt = re.sub(r"(^---\n(?:.*\n)*?name:\s*)" + re.escape(name),
                         r"\g<1>" + rename, txt, count=1, flags=re.M)
            open(new_path, "w", encoding="utf-8").write(txt)
            os.remove(old_path)
            # 证据目录跟着搬
            ev_old = os.path.join(RECIPES_DIR, "evidence", name)
            if os.path.isdir(ev_old):
                os.rename(ev_old, os.path.join(RECIPES_DIR, "evidence", rename))
            build_index()
            r.update({"renamed": True, "id": rename,
                      "file": os.path.relpath(new_path, ROOT).replace("\\", "/")})
    if note:
        r["note"] = note[:200]
    return r


def drop(name, note=""):
    """trial 卡弃用（连续差评/用户拍板不好）→ 状态 dropped，
    索引剔除（货架不摆），文件保留可追溯（只摘不删）。"""
    r = _set_status(name, "dropped")
    if note:
        r["note"] = note[:200]
    return r


def trial_cards():
    """全部 trial 卡清单（成片确认卡/总调度复查用）。"""
    idx = load_index()
    return [c for c in idx.get("cards", []) if c.get("status") == "trial"]


# ---------- CLI ----------

if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    flags = sys.argv[1:]
    if "--rebuild" in flags:
        idx = build_index()
        print(f"索引重建完成：{idx['count']} 张卡  vector_backend={idx['vector_backend']['reason']}")
        for c in idx["cards"]:
            print(f"  [{c['status']}] {c['id']}  ({c['category']})  {c['one_liner'][:40]}")
    elif "--search" in flags and args:
        for r in search(args[0], top_k=5):
            print(f"  {r['score']:.3f} [{r['via']}] {r['id']}  ({r['category']})  {r['one_liner'][:46]}")
    elif "--show" in flags and args:
        full = read_full(args[0])
        print(full["text"] if full else f"找不到卡 {args[0]}")
    else:
        print(__doc__)
