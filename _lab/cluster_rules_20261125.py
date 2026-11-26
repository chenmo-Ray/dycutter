# -*- coding: utf-8 -*-
"""风格簇聚合试点（2026-11-25 拍板）：11 条逐条蒸馏规则 → 自动落簇 → 逐簇合并。

他定的原则：
- 不预设簇数（以后持续投喂会更多，预设了就呆板，要 Agent 不是自动化工具）
- 同簇合并时：优吸收、劣丢弃、缺失补上 → 一份结构化规则
- 结果先落 _feed/cluster_*/，他审核后才入库，不自动覆盖 rules/

两阶段：
  stage1  聚类：全量规则一次给 LLM，json 输出簇定义（名/成员/共性/分歧）
  stage2  合并：每簇一次调用，出结构化规则 md
"""
import glob
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from ai import llm as L  # noqa: E402

OUT = os.path.join(ROOT, "_feed", "cluster_20261125")
os.makedirs(OUT, exist_ok=True)


def _txt(out):
    """LLM 返回统一取正文：str 或 dict{'text':...}。"""
    if isinstance(out, str):
        return out
    return out.get("text") or out.get("content") or ""


def load_rules():
    rules = []
    for fp in sorted(glob.glob(os.path.join(ROOT, "rules", "rule_*.md"))):
        if "test_" in os.path.basename(fp):
            continue
        txt = open(fp, encoding="utf-8", errors="replace").read()
        rules.append({"file": os.path.basename(fp), "text": txt})
    return rules


def summarize_rule(rule, lm):
    """单条规则 → 300 字写作行为特征（聚类只看特征，全文留给合并阶段）。"""
    prompt = """把这条对标视频写作规则压缩成 ≤300 字的「写作行为特征」，只留：
hook 套路（句式模板）/ 口头禅与语气 / 结构骨架 / 数字与证据用法 / 互动钩子位置 /
赛道与选题倾向。条目式，不写废话。
只输出 JSON：{"file":"%s","traits":["特征1","特征2",...],"one_line":"一句话风格画像"}
""" % rule["file"] + rule["text"]
    out = lm.chat([{"role": "user", "content": prompt}], json_mode=True,
                  temperature=0.2)
    txt = _txt(out)
    s, e = txt.find("{"), txt.rfind("}")
    d = json.loads(txt[s:e + 1]) if s >= 0 and e > s else {"file": rule["file"],
                                                           "traits": [txt[:400]],
                                                           "one_line": ""}
    d["file"] = rule["file"]
    return d


def stage1_cluster(feats, lm):
    src = "\n".join(
        "%d. %s\n   特征：%s\n   画像：%s" % (i + 1, f["file"],
         "；".join(f["traits"]), f.get("one_line") or "")
        for i, f in enumerate(feats))
    prompt = """你是对标文案规则的聚合器。下面是 %d 条规则的写作行为特征摘要
（全文在合并阶段才用）。按「写作风格」聚成若干簇：
1. 簇数由数据决定，不预设；孤僻的单独一簇也行，宁可多簇别硬并。
2. 聚类看写作行为：hook 套路、口头禅、句式节奏、数字用法、互动钩子、结构骨架。
3. 每簇给：簇名、成员编号、共性、分歧（谁 vs 谁）、质量印象（哪条最细最可用）。

只输出 JSON：{"clusters":[{"name":"簇名","members":[编号int],
"common":["共性"],"conflicts":["谁vs谁"],"quality_note":"..."}]}

%s""" % (len(feats), src)
    out = lm.chat([{"role": "user", "content": prompt}], json_mode=True,
                  temperature=0.3)
    txt = _txt(out)
    open(os.path.join(OUT, "_raw_stage1.txt"), "w", encoding="utf-8").write(txt)
    s, e = txt.find("{"), txt.rfind("}")
    return json.loads(txt[s:e + 1]) if s >= 0 and e > s else json.loads(txt)


def stage2_merge(rules, cluster, lm):
    members = [rules[i - 1] for i in cluster["members"]
               if 1 <= i <= len(rules)]
    src = "\n\n".join("===== %s =====\n%s" % (r["file"], r["text"])
                      for r in members)
    prompt = """你是风格规则蒸馏器。下面 %d 条规则同属一个写作风格簇：「%s」。

簇内共性（必须保留为骨架）：%s
已知分歧（要裁决）：%s
质量参考：%s

任务：合并成**一份**结构化写作规则，给 AI 写稿时直接用。要求：
1. 优吸收：写得好、可执行的条款直接收编进正文。
2. 劣丢弃：重复、含糊、只适用于单条视频个例的表述扔掉。
3. 缺失补上：结构明显缺的环节（如hook变体、互动钩子位置、数字密度档位）补齐。
4. 结构化：用「段落骨架 / hook 库 / 口头禅与语气 / 数字与证据 / 互动钩子 /
   禁忌与红线」六个节组织；每节下是可直接执行的条目（含示例句）。
5. 保留各成员真正的个性差异时，写成「档位/变体」，不是模糊的'可以灵活'。

输出 markdown，第一行：# 风格簇规则：<簇名>，第二行空行后写一行
「成员：<文件名列表>」，然后正文。

%s""" % (len(members), cluster["name"],
         "；".join(cluster.get("common") or []),
         "；".join(cluster.get("conflicts") or []) or "（无）",
         cluster.get("quality_note") or "", src)
    out = lm.chat([{"role": "user", "content": prompt}], temperature=0.4)
    txt = _txt(out)
    safe = re.sub(r"[\\/:*?\"<>|\s]+", "_", cluster["name"])[:30]
    fp = os.path.join(OUT, "cluster_%s.md" % safe)
    open(fp, "w", encoding="utf-8").write(txt)
    return fp


def main():
    rules = load_rules()
    print("规则数:", len(rules))
    lm = L.get("distill")
    lm.cfg["timeout"] = 300

    # 阶段 1a：逐条摘要（缓存，重跑不重复花钱）
    spath = os.path.join(OUT, "_summaries.json")
    if os.path.exists(spath):
        feats = json.load(open(spath, encoding="utf-8"))
        print("(复用已有摘要 %d 条)" % len(feats))
    else:
        feats = []
        for r in rules:
            f = summarize_rule(r, lm)
            feats.append(f)
            print("  摘要:", r["file"])
        json.dump(feats, open(spath, "w", encoding="utf-8"),
                  ensure_ascii=False, indent=1)

    cpath = os.path.join(OUT, "_clusters.json")
    if os.path.exists(cpath):
        plan = json.load(open(cpath, encoding="utf-8"))
        print("(复用已有聚类结果)")
    else:
        plan = stage1_cluster(feats, lm)
        json.dump(plan, open(cpath, "w", encoding="utf-8"),
                  ensure_ascii=False, indent=1)
    clusters = plan.get("clusters") or []
    print("聚类结果：%d 簇" % len(clusters))
    for c in clusters:
        print("  -", c["name"], "←", [rules[i - 1]["file"] for i in c["members"]
                                       if 1 <= i <= len(rules)])

    outs = []
    for c in clusters:
        fp = stage2_merge(rules, c, lm)
        print("合并完成:", os.path.basename(fp))
        outs.append(fp)
    print("---")
    print("产物目录:", OUT)


if __name__ == "__main__":
    main()
