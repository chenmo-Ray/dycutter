"""资产索引：把库里的东西变成「生成时可以检索到」的单元。

问题（2026-11-29 实勘）：
  模板库 10 张卡、huashu 26 篇方法论、87 个零件，全都只活在 UI 上。
  ai/ 层 grep 不到任何一处引用 —— 有卡片不等于能用，这是孤岛。

根因不是"少写了一个调用"，是**资产被存成了给人看的卡片，不是给模型吃的上下文**。
卡片有 name/desc/why，但没有「什么语义下该被检索出来」和「命中后该注入哪段文字」。

这一层做三件事：
  1. 把三类源统一成同一种记录（build 源码模板 / doc 方法论 / gate 可执行门禁）
  2. 提供按语义检索（中文不依赖分词：字符 bigram 重合度）
  3. 提供 inject()：把命中的资产拼成可以直接塞进 prompt 的规范片段

用法：
  from ai import asset_index as AI
  hits = AI.for_shot(seg, k=3)          # 生成这一镜前调
  prompt_block = AI.inject([h["id"] for h in hits])
"""

import json
import os
import re
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "workbench", "data")
CACHE = os.path.join(DATA, "asset_index.json")
VEC_CACHE = os.path.join(DATA, "asset_vectors.json")   # 语义向量缓存（P4，2026-12-02）
TPL_JSON = os.path.join(DATA, "templates.json")
TPL_ROOT = os.path.join(ROOT, "library_templates")
HUASHU = os.path.join(ROOT, "_ref", "huashu-art-motion")
REF_DIR = os.path.join(HUASHU, "references")
SCRIPT_DIR = os.path.join(HUASHU, "scripts")

# doc 类只取每个 md 的标题结构 + 开头若干行，够判断"这篇讲什么"，
# 真正要全文时由 read_doc() 按需切片（长文件禁整读）。
DOC_HEAD_CHARS = 1200
CACHE_TTL = 3600

# 方法论文件 → 它管哪个环节。没有这张表，检索只能靠字面重合，噪音大。
DOC_STAGE = {
    "01-拆解": "storyboard", "02-机制": "storyboard",
    "03-一帧先行四条路线": "visual", "04-纯代码绘制": "visual",
    "05-节奏与配乐": "visual", "06-口播驱动的艺术短片": "visual",
    "07-正面经验": "check", "08-风格作者规范": "visual",
    "09-视频动画语法": "visual", "10-角色": "visual",
    "11-长卷穿越片": "visual", "12-口播整片与经验回流": "visual",
    "13-口播与语音复刻": "audio", "15-跨场景风格提炼": "visual",
    "16-风格演示95分协议": "check", "18-媒介层与角色入画": "visual",
    "镜头表模板": "storyboard", "镜头语言": "visual",
    "色板": "visual", "角色精细度": "visual",
    "voice-model-review": "audio", "口播API": "audio",
    "images": "visual", "capabilities": "visual",
    "compatibility": "render", "about-author": "storyboard",
}

GATE_STAGE = {
    "film_gate.py": "check", "qa.py": "check", "clip_lint.py": "check",
    "storyboard_lint.py": "storyboard", "subzone_gate.py": "check",
    "voice_review.py": "audio", "deliver.py": "render",
    "font_subset.py": "render", "key_green.py": "render",
    "key_split.py": "render", "images.py": "visual", "koubo.py": "audio",
}


def _grams(s: str) -> set:
    """中文不切词，用字符 bigram。对这种"找相近主题"够用，零依赖。"""
    s = re.sub(r"[^\u4e00-\u9fa5A-Za-z0-9]+", "", s or "")
    out = set()
    for n in (2, 3):
        for i in range(len(s) - n + 1):
            out.add(s[i:i + n])
    return out


def _read(p: str, n: int = None) -> str:
    try:
        with open(p, encoding="utf-8", errors="replace") as f:
            return f.read(n) if n else f.read()
    except Exception:
        return ""


def _doc_head(p: str) -> str:
    """md 的标题骨架：所有 # 行 + 正文前若干字。用来判断这篇讲什么。"""
    t = _read(p) or ""
    heads = [ln.strip() for ln in t.splitlines() if ln.startswith("#")][:12]
    body = re.sub(r"^#.*$", "", t, flags=re.M)
    body = re.sub(r"\s+", " ", body).strip()[:DOC_HEAD_CHARS]
    return "\n".join(heads) + ("\n" + body if body else "")


def build(force: bool = False) -> dict:
    """扫三类源，落缓存。返回 {items, built_at, counts}。"""
    if not force and os.path.isfile(CACHE):
        try:
            c = json.loads(_read(CACHE) or "{}")
            if time.time() - float(c.get("built_at") or 0) < CACHE_TTL and c.get("items"):
                return c
        except Exception:
            pass

    items = []

    # ① 源码模板（GitHub 下来的真实项目，作为「写法参考」）
    td = json.loads(_read(TPL_JSON) or "{}")
    for it in (td.get("items") or []):
        rel = it.get("dir") or ""
        present = bool(rel) and os.path.isdir(os.path.join(TPL_ROOT, rel))
        inject = ""
        if it.get("why"):
            inject += "为什么值得看：" + str(it["why"]).strip() + "\n"
        if it.get("usable_part"):
            inject += "可借的部分：" + str(it["usable_part"]).strip() + "\n"
        if it.get("key_files"):
            inject += "关键文件：" + "、".join(it["key_files"][:6]) + "\n"
        items.append({
            "id": "tpl:" + str(it.get("id")),
            "kind": "build",
            "name": str(it.get("name") or it.get("id")),
            "stage": str(it.get("stage") or "visual"),
            "family": it.get("family") or "",
            "license": it.get("license") or "",
            "path": os.path.join(TPL_ROOT, rel) if rel else "",
            "present": present,
            "borrow": str(it.get("usable_part") or "").strip(),
            "inject": inject.strip(),
            "keywords": [str(it.get("name") or ""), str(it.get("usable_part") or ""),
                         str(it.get("family") or "")],
        })

    # ② 方法论（huashu references）—— 规范片段，直接进 prompt
    if os.path.isdir(REF_DIR):
        for fn in sorted(os.listdir(REF_DIR)):
            if not fn.endswith(".md"):
                continue
            stem = fn[:-3]
            p = os.path.join(REF_DIR, fn)
            head = _doc_head(p)
            h1 = next((ln.lstrip("# ").strip() for ln in head.splitlines()
                       if ln.startswith("# ")), "")
            items.append({
                "id": "doc:" + stem,
                "kind": "doc",
                "name": h1 or stem,
                "stage": DOC_STAGE.get(stem, "visual"),
                "family": "huashu",
                "license": "MIT",
                "path": p,
                "present": True,
                "borrow": h1 or stem,
                "inject": head,
                "keywords": [stem, h1],
            })

    # ③ 可执行门禁（huashu scripts）—— 不是注入，是交给 ai/gate.py 跑
    if os.path.isdir(SCRIPT_DIR):
        for fn in sorted(os.listdir(SCRIPT_DIR)):
            if not fn.endswith(".py"):
                continue
            p = os.path.join(SCRIPT_DIR, fn)
            doc = ""
            m = re.search(r'"""(.+?)"""', _read(p, 4000), re.S)
            if m:
                doc = m.group(1).strip().splitlines()[0][:200]
            items.append({
                "id": "gate:" + fn[:-3],
                "kind": "gate",
                "name": fn[:-3],
                "stage": GATE_STAGE.get(fn, "check"),
                "family": "huashu",
                "license": "MIT",
                "path": p,
                "present": True,
                "inject": doc,
                "keywords": [fn[:-3], doc],
            })

    out = {"items": items, "built_at": time.time(),
           "counts": {k: sum(1 for x in items if x["kind"] == k)
                      for k in ("build", "doc", "gate")}}
    try:
        os.makedirs(DATA, exist_ok=True)
        with open(CACHE, "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=1)
    except Exception:
        pass
    return out


def stats() -> dict:
    """给 UI / 对话流用的一行口径。禁止各处自己数，口径必须单一。"""
    c = build()
    it = c.get("items") or []
    return {
        "total": len(it),
        **c.get("counts", {}),
        "present_build": sum(1 for x in it if x["kind"] == "build" and x.get("present")),
        "build_total": sum(1 for x in it if x["kind"] == "build"),
        "stages": sorted({x.get("stage") or "" for x in it if x.get("stage")}),
    }


def _grams_of(it: dict) -> set:
    return _grams(it["name"] + " " + " ".join(it.get("keywords") or [])
                  + " " + it.get("inject", "")[:400])


# ─────────────── 语义向量（P4，2026-12-02：bigram 升级为 embeddings 主路径）───────────────
# 复用配方库通道（recipes._embed，ark Agent Plan / doubao-embedding-vision）。
# 云端优先原则：向量化走线上 API，失败自动回落 bigram（原路径原样保留=兜底）。

def _sem_text(it: dict) -> str:
    """资产的语义文本 = 名字 + 关键词 + 注入片段头部（与 _grams_of 同源）。"""
    return (it["name"] + " " + " ".join(it.get("keywords") or [])
            + " " + it.get("inject", "")[:400]).strip()


def _item_vectors(items):
    """资产向量（带本地缓存，键=id+文本 hash；内容变了自动重算）。
    失败项为 None——全部失败时 search 回落 bigram，接口不变。"""
    import hashlib
    try:
        from ai import recipes as RP
    except ImportError:
        import recipes as RP
    cache = {}
    if os.path.isfile(VEC_CACHE):
        try:
            cache = json.loads(_read(VEC_CACHE) or "{}")
        except Exception:
            cache = {}
    vecs, todo = [None] * len(items), []
    for i, it in enumerate(items):
        h = hashlib.md5(_sem_text(it).encode("utf-8")).hexdigest()
        hit = cache.get(it["id"])
        if hit and hit.get("h") == h and isinstance(hit.get("v"), list):
            vecs[i] = hit["v"]
        else:
            todo.append((i, _sem_text(it), h))
    if todo:
        got = {}
        CH = 8   # 与配方库同口径：实测上限 10 条/请求，8 留余量
        batch = [t[:1200] for _, t, _ in todo]
        for i in range(0, len(batch), CH):
            try:
                part = RP._embed(batch[i:i + CH])
            except Exception:
                part = None
            if part:
                for (idx, _, h), v in zip(todo[i:i + CH], part):
                    got[idx] = (v, h)
        if got:
            for idx, (v, h) in got.items():
                vecs[idx] = v
                cache[items[idx]["id"]] = {"h": h, "v": v}
            try:
                os.makedirs(DATA, exist_ok=True)
                with open(VEC_CACHE, "w", encoding="utf-8") as f:
                    json.dump(cache, f, ensure_ascii=False)
            except Exception:
                pass   # 缓存写失败不影响本次检索
    return vecs


def _vector_search(query, items, vecs):
    """query 向量 × 资产向量余弦。向量不可用返回 None（调用方回落 bigram）。"""
    try:
        import numpy as np
        from ai import recipes as RP
    except ImportError:
        try:
            import numpy as np
            import recipes as RP
        except Exception:
            return None
    try:
        qv = RP._embed([query[:1200]])
        if not qv or all(v is None for v in vecs):
            return None
        q = np.array(qv[0], dtype=float)
        q = q / (np.linalg.norm(q) + 1e-9)
        sims = []
        for v in vecs:
            if v is None:
                sims.append(0.0)
                continue
            a = np.array(v, dtype=float)
            a = a / (np.linalg.norm(a) + 1e-9)
            sims.append(float(a @ q))
        return sims
    except Exception:
        return None


def search(query: str, stage: str = None, kinds=None, k: int = 3) -> list:
    """按语义检索（P4 升级）：主路径=embeddings 余弦 + IDF bigram 混合；
    向量不可用自动回落纯 bigram（原路径保留为兜底）。stage 命中加权不变。

    主路径仍是 menu() 把库编成菜单交给模型自己挑（2026-11-26 总口径：
    库不能框死）——本函数是模型按语境缩小范围时的辅助手段。
    """
    qg = _grams(query)
    if not qg:
        return []
    items = build().get("items") or []
    items = [it for it in items if (not kinds or it["kind"] in kinds)]
    if not items:
        return []
    # IDF：某个 gram 在越多资产里出现，说明它越没区分度
    df = {}
    for it in (build().get("items") or []):
        for g in _grams_of(it):
            df[g] = df.get(g, 0) + 1
    import math
    w = {g: 1.0 / math.log(2 + df.get(g, 1)) for g in qg}
    denom = sum(w.values()) or 1.0
    vecs = _item_vectors(items)
    sims = _vector_search(query, items, vecs) if any(v is not None for v in vecs) else None
    hits = []
    for i, it in enumerate(items):
        ag = _grams_of(it)
        hit = sum(w[g] for g in qg if g in ag)
        score = hit / denom
        if sims is not None:
            # 向量为主（0.6），bigram 补字面信号（0.4）——同配方库混合口径
            score = 0.6 * sims[i] + 0.4 * score
        if it.get("stage") == stage:
            score += 0.2
        if score < 0.05:
            continue
        hits.append({**it, "score": round(score, 3),
                     "via": "vector" if sims is not None else "keyword"})
    hits.sort(key=lambda x: -x["score"])
    return hits[:k]


def menu(stage: str = None, kinds=("build", "doc"), max_n: int = 40) -> str:
    """把库编成一份「菜单」给模型挑：一行一条，id + 名字 + 一句话。

    这才是主路径。字符检索会漏（"数据看板"和"图表"一个字都不重合），
    但模型看得懂语义。菜单控制在 40 条以内，约 2k 字符，成本可忽略。
    """
    rows = []
    for it in (build().get("items") or []):
        if kinds and it["kind"] not in kinds:
            continue
        if stage and it.get("stage") != stage:
            continue
        if it["kind"] == "build" and not it.get("present"):
            continue
        one = it.get("borrow") or re.sub(r"^为什么值得看：", "", it.get("inject") or "")
        one = re.sub(r"\s+", " ", one).strip()[:64]
        rows.append(f"- {it['id']}｜{it['name']}｜{one}")
        if len(rows) >= max_n:
            break
    return "\n".join(rows)


def for_shot(seg: dict, k: int = 3) -> list:
    """生成某一镜之前调：拿这镜的语义去找该参考的资产。

    查的是「这一镜要画什么、什么调性」，不是全文 —— 全文重合度会被
    通用词稀释，反而选不出对的。
    """
    q = " ".join(str(seg.get(x) or "") for x in
                 ("headline", "kicker", "role", "shot", "text"))[:400]
    return search(q, stage="visual", k=k)


def inject(ids, max_chars: int = 3000) -> str:
    """把命中的资产拼成 prompt 片段。超长按顺序截断，不静默丢。"""
    idx = {x["id"]: x for x in (build().get("items") or [])}
    parts, used = [], 0
    for i in ids:
        it = idx.get(i)
        if not it or not it.get("inject"):
            continue
        block = f"【{it['name']}】\n{it['inject']}"
        if used + len(block) > max_chars:
            block = block[: max(0, max_chars - used)]
        if not block.strip():
            break
        parts.append(block)
        used += len(block)
        if used >= max_chars:
            break
    return "\n\n".join(parts)


def read_doc(doc_id: str, offset: int = 0, limit: int = 4000) -> str:
    """按需读方法论切片。id 形如 doc:09-视频动画语法。"""
    if not doc_id.startswith("doc:"):
        return ""
    p = os.path.join(REF_DIR, doc_id[4:] + ".md")
    t = _read(p)
    return t[offset: offset + limit]


def read_template_file(asset_id: str, rel: str, max_lines: int = 200) -> str:
    """按需读模板源码（只读，不执行）。asset_id 形如 tpl:remotion-audiogram。"""
    if not asset_id.startswith("tpl:") or ".." in rel:
        return ""
    idx = {x["id"]: x for x in (build().get("items") or [])}
    it = idx.get(asset_id)
    if not it or not it.get("path"):
        return ""
    p = os.path.join(it["path"], rel)
    if not os.path.isfile(p):
        return ""
    lines = _read(p).splitlines()
    return "\n".join(lines[:max_lines])


if __name__ == "__main__":
    print(json.dumps(stats(), ensure_ascii=False, indent=1))
    demo = search("数据对比 图表 数字", k=3)
    for h in demo:
        print(f"  {h['score']:.2f}  {h['id']}  ({h['stage']})  {h['name']}")
