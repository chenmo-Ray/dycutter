# -*- coding: utf-8 -*-
"""ai/curator.py — Curator 岗（ACE 第②步，2026-12-02 P2 补完）

ACE（Agentic Context Engineering）三角色里，Generator=生产、Reflector=账本
（experience.py，promote/drop/check 自动落账已通）、**Curator=本件**：
把 trace（经验账+编排归因）提炼成配方卡 delta 写回库，卡本身长记性。

纪律（拍板延续，2026-11-30 ACE 调研记录）：
- **只追加不重写**——补记以独立小节追加到卡末尾，绝不整卡重写
  （杜绝 context collapse：调校积累一次重写全丢）；
- delta 先经向量去重：新卡与现有卡相似 ≥0.90 → 不落新卡，改向最相似卡
  追加（库不堆重复件）；
- 降权不走删除——差评卡由口碑账（experience.subject_rep，P1 已通）自然
  下沉，Curator 只写「已知坑」类事实；
- 说明体（8.13）：补记讲事实讲机制，禁执法词；没数据的写「待测」。

触发（拍板：promote/drop 后自动跑，零人工步骤）：
  tools.recipe_trial promote/drop 成功后、server /api/recipe/promote|drop
  成功后、part promote/drop 成功后 → curator.run_async(task)（后台线程，
  失败只落日志不拖垮确认流程）。

用法（对话里总调度也可手动调）：
  python -m ai.curator <task_id>
"""
import json
import os
import re
import threading

try:
    from ai import experience as EX
    from ai import recipes as RP
except ImportError:                      # 直接跑脚本时
    import experience as EX
    import recipes as RP

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TASKS_DIR = os.path.join(ROOT, "_tasks")
MARK = "curator"          # 幂等标记：<!--curator:<task>--> 在卡里出现过=本任务已补记
SIM_MERGE = 0.90          # 向量相似去重阈值（ACE 口径）

PROMPT = """你是配方库的 Curator（库编辑岗）。一个视频任务刚完成成片确认（用户拍板了
转正/弃用），下面是这个任务的全部痕迹。请提炼成**配方卡增量**（delta），
让库记住这次成片教了什么。

【任务痕迹】
%s

【纪律】
1. 只提炼**这次成片真实教到的东西**：用户拍板的原因、自检暴露的坑、
   编排里卡被怎么用的（用了哪镜、效果如何）。痕迹里没有的不要编。
2. updates（往已有卡追加补记）：每条一句话，讲事实讲机制
   （例：「实测大字卡点在 60s 片里出现超 3 次后观众划走率上升——同片限 2 处以内」）。
   禁执法词，禁无数据推断（痕迹没数字就写定性事实）。
3. adds（产新卡，trial 态）：只当这次成片出现「库里没有、且被验证有效」的
   手法/写法时才产。六段式卡体，禁执法词，没数据的参数写「待测」。
4. 痕迹太薄（没拍板原因、没自检结果）就返回空 delta——宁缺毋滥。
5. 输出 JSON：
{"updates": [{"card": "<卡id>", "append": "<一句话补记>"}],
 "adds": [{"category": "<script|motion|layout|transition|template|sound|narration|camera>",
           "name": "<英文小写连字符>", "one_liner": "<一句话>", "apply": "<适用>",
           "body": "<六段式 markdown>"}],
 "note": "<一句给总调度的摘要，可为空>"}"""


def _trace(task):
    """收集任务痕迹：账目条目 + 编排归因（镜头级配方引用）+ 涉及卡清单。"""
    bills = [r for r in EX.entries() if (r.get("task") or "") == task]
    choreo_path = os.path.join(TASKS_DIR, task, "choreography.json")
    refs = []          # [{card, source, how, shot}]
    if os.path.isfile(choreo_path):
        try:
            d = json.load(open(choreo_path, encoding="utf-8"))
            # 优先吃归因块（P3 落盘时代码聚合的真值）；旧表没有就退回镜头级聚合
            attr = d.get("归因") or {}
            for c in attr.get("引用卡") or []:
                for i, sn in enumerate(c.get("镜号") or []):
                    refs.append({"card": str(c.get("卡名")),
                                 "source": str(c.get("来源") or ""),
                                 "how": (c.get("怎么用") or [""])[i if i < len(c.get("怎么用") or []) else 0],
                                 "shot": "镜%s" % sn})
            if refs:
                return {"task": task, "bills": bills, "recipe_refs": refs,
                        "cards": sorted({r["card"] for r in refs} |
                                        {r.get("subject") for r in bills if r.get("subject")})}
            shots = d.get("镜头") if isinstance(d.get("镜头"), list) else \
                list((d.get("镜头") or {}).values())
            for sh in shots or []:
                rp = sh.get("配方") or {}
                if rp.get("卡名"):
                    refs.append({"card": str(rp.get("卡名")),
                                 "source": str(rp.get("来源") or ""),
                                 "how": str(rp.get("怎么做") or "")[:80],
                                 "shot": "镜%s：%s" % (sh.get("序号", "?"),
                                                      (sh.get("意图一句话") or "")[:50])})
        except Exception:
            pass
    cards = sorted({r["card"] for r in refs} |
                   {r.get("subject") for r in bills if r.get("subject")})
    return {"task": task, "bills": bills, "recipe_refs": refs, "cards": cards}


def _has_mark(path, task):
    try:
        return ("<!--%s:%s-->" % (MARK, task)) in open(path, encoding="utf-8").read()
    except Exception:
        return False


def _append_to_card(card_id, task, text):
    """往卡末尾追加 Curator 补记小节（只追加不重写）。同卡同任务幂等跳过。"""
    path = RP._card_path(card_id)
    if not path:
        return {"ok": False, "why": "卡 %s 不在库" % card_id}
    if _has_mark(path, task):
        return {"ok": False, "why": "卡 %s 本任务已补记过（幂等跳过）" % card_id}
    section = ("\n\n### Curator 补记（%s·任务 %s）\n<!--%s:%s-->\n- %s\n"
               % (_today(), task, MARK, task, text.strip()))
    try:
        with open(path, "a", encoding="utf-8") as f:
            f.write(section)
        RP.build_index()
        return {"ok": True, "card": card_id,
                "file": os.path.relpath(path, ROOT).replace("\\", "/")}
    except Exception as e:
        return {"ok": False, "why": "写入失败：%s" % str(e)[:100]}


def _today():
    import time
    return time.strftime("%Y-%m-%d")


def _most_similar(text, threshold=SIM_MERGE):
    """与现有卡的向量相似度 → (card_id, sim) 最高项；无向量后端返回 (None, 0)。"""
    try:
        import numpy as np
        idx = RP.load_index()
        cards = idx.get("cards") or []
        if not cards:
            return None, 0.0
        vecs = RP._card_vectors(cards)
        qv = RP._embed([text[:1200]])
        if not qv or all(v is None for v in vecs):
            return None, 0.0
        q = np.array(qv[0], dtype=float)
        q = q / (np.linalg.norm(q) + 1e-9)
        best, best_sim = None, 0.0
        for c, v in zip(cards, vecs):
            if v is None:
                continue
            a = np.array(v, dtype=float)
            a = a / (np.linalg.norm(a) + 1e-9)
            sim = float(a @ q)
            if sim > best_sim:
                best, best_sim = c["id"], sim
        if best_sim >= threshold:
            return best, best_sim
        return None, best_sim
    except Exception:
        return None, 0.0


def _parse_json(txt):
    txt = re.sub(r"^```(?:json)?\s*|\s*```$", "", (txt or "").strip(), flags=re.S)
    return json.loads(txt)


def run(task, lm=None):
    """跑一轮 Curator。返回 {"ok", "updates", "added", "merged", "note"}，
    任何失败不抛（确认流程不能被 Curator 拖垮）。"""
    out = {"ok": False, "task": task, "updates": [], "added": [], "merged": [], "skipped": []}
    try:
        tr = _trace(task)
        if not tr["bills"] and not tr["recipe_refs"]:
            out["error"] = "痕迹为空（无账目也无编排引用），没有可提炼的东西"
            return out
        if lm is None:
            from ai import llm as L
            lm = L.get("reverse")          # 岗位复用：反拆/改写判断型
        prompt = PROMPT % json.dumps(tr, ensure_ascii=False, indent=1)[:14000]
        r = lm.chat([{"role": "user", "content": prompt}], json_mode=True)
        doc = _parse_json(r.get("text") or "")
        out["note"] = (doc.get("note") or "")[:200]

        # updates：只追加
        for u in (doc.get("updates") or []):
            cid, text = str(u.get("card") or "").strip(), str(u.get("append") or "").strip()
            if not cid or not text:
                continue
            rr = _append_to_card(cid, task, text)
            (out["updates"] if rr.get("ok") else out["skipped"]).append(rr)

        # adds：先向量去重（≥0.90 改追加），再 trial 登记
        for a in (doc.get("adds") or []):
            name = str(a.get("name") or "").strip()
            body = str(a.get("body") or "").strip()
            cat = str(a.get("category") or "").strip()
            if not name or not body:
                continue
            twin, sim = _most_similar(body)
            if twin:
                rr = _append_to_card(twin, task,
                                     "新手法与卡「%s」高度相似（相似度 %.2f），内容并入本卡：%s"
                                     % (twin, sim, (a.get("one_liner") or "")[:80]))
                rr["merged_into"] = twin
                out["merged"].append(rr)
                continue
            rr = RP.register(cat, name[:60],
                             body if body.lstrip().startswith("##") else "## 这张卡讲什么\n" + body,
                             {"type": "selfmade", "ref": "task:%s" % task},
                             fm={"一句话": str(a.get("one_liner") or "")[:60],
                                 "适用": str(a.get("apply") or "")[:60]})
            (out["added"] if rr.get("ok") else out["skipped"]).append(rr)

        out["ok"] = bool(out["updates"] or out["added"] or out["merged"]) or not (
            doc.get("updates") or doc.get("adds"))
        out["empty"] = not (doc.get("updates") or doc.get("adds"))
        return out
    except Exception as e:
        out["error"] = "Curator 失败：%s" % str(e)[:160]
        return out


def run_async(task):
    """后台线程跑（promote/drop 自动触发口径）。失败只往账本记一条 signal。"""
    def _job():
        try:
            from ai import llm as L
            r = run(task)
            if r.get("error"):
                EX.signal("curator", helpful=False, task=task, note=r["error"])
            elif r.get("ok") and not r.get("empty"):
                EX.signal("curator", helpful=True, task=task,
                          note="补记%d 追加%d" % (len(r["updates"]), len(r["added"])))
        except Exception:
            pass
    t = threading.Thread(target=_job, daemon=True, name="curator-" + str(task))
    t.start()
    return True


if __name__ == "__main__":
    import sys
    from ai import llm as L
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    r = run(sys.argv[1], lm=L.get("reverse"))
    print(json.dumps(r, ensure_ascii=False, indent=1))
