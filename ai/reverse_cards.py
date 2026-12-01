# -*- coding: utf-8 -*-
"""ai/reverse_cards.py — 对标吸收进料口（S12，方案 8.5/#15，2026-12-01）

改版前的问题（他判「用起来不顺畅、和生产脱节」）：
  反拆产物是「组件清单」（library/code_*.md + 零件库），和生产管线是两套数据，
  人肉搬运，拆解粒度是「组件长相」不是可复用配方。

改版口径（8.5 拍板）：
  对标视频 → 双轨拆解 → **配方库（唯一进料口）**。生产只读配方库，
  不直接读拆解件——拆解是进料，配方库是货架，彻底解耦。
  - 画面轨：reverse JSON 逐组件 → 说明体配方卡 trial（8.14 六段式），
    归入 motion/layout/transition；节奏规律 → template 卡；
  - 文案轨：转写/蒸馏产物 → script 说明体卡 trial（LLM 重写）；
  - **证据链强制**：每张 trial 卡必须带 源视频+镜号/帧+截图，否则不收
    （防凭空想象）；截图拷进 workbench/recipes/evidence/<卡名>/；
  - 闭环闸门：trial 卡被编排选用 → 成片人工确认 → 转正（recipes.promote）；
    不好 → 弃用（recipes.drop，货架摘下文件可追溯）。拦截点在转正不在入
    库——沿用「先用后入库」口径，trial 态直接进货架，生产可检索可选用。

卡体纪律（8.13/8.14，生成模板内置）：
  - 说明体六段式，禁执法词；数字一律以「对标统计参考」身份出现；
  - 没数据支撑的参数写「待测」，禁无数据推断。
"""
import json
import os
import re

try:
    from ai import reverse as RV
    from ai import recipes as RP
except ImportError:                      # 直接跑脚本时
    import reverse as RV
    import recipes as RP

IMG_EXT = (".png", ".jpg", ".jpeg", ".webp")

GUIDE_LINE = (
    "\n---\n\n> 本卡是指导不是硬规则（8.13 硬规定）：提高质量底线，不限制上限。"
    "数字一律是对标里的统计参考，语境需要时允许偏离，说得出理由即可；"
    "标「待测」的参数说明还没有实测数据。")

# reverse 组件 kind → 配方类别（8.5 六类归口）
KIND_CATEGORY = {
    "transition": "transition",
    "layout": "layout",
    "text": "motion", "image": "motion", "shape": "motion",
}


def _slug(s):
    s = re.sub(r"[^a-z0-9]+", "-", str(s or "").lower()).strip("-")
    return s[:30] or "ref"


def _src_slug(source_base):
    """源视频名 → 卡名前缀。中文文件名 slug 后会剩空串/单字符（卡名只许
    小写字母数字），回落 md5 前 6 位——同一来源稳定可幂等，不同来源不撞。"""
    s = _slug(os.path.splitext(source_base or "")[0])
    if len(s) < 3:
        import hashlib
        s = "ref-" + hashlib.md5(str(source_base).encode("utf-8")).hexdigest()[:6]
    return s


def _camel_snake(s):
    s = re.sub(r"([A-Z]+)", r"-\1", str(s or ""))
    return _slug(s)


def _card_exists_with_status(name):
    p = RP._card_path(name)
    if not p:
        return None
    c = RP.parse_card(p)
    return (c["frontmatter"].get("状态") or "formal").strip() if c else None


# ─────────────────────────── 画面轨 ───────────────────────────

def _component_body(c, source_base, shot_label, style_summary):
    """组件 → 说明体六段式卡体（8.14）。"""
    params = c.get("params") or []
    purpose = (c.get("purpose") or "").strip() or "（反拆未写意图）"
    how = (c.get("how") or "").strip() or "待测（反拆未写实现要点）"
    unknown = (c.get("unknown") or "").strip()
    lines = []
    lines.append("## 这张卡讲什么")
    lines.append("%s。观察自对标视频《%s》%s。" % (purpose, source_base, shot_label))
    lines.append("")
    lines.append("## 什么时候值得翻这张卡")
    apply = (style_summary or "").strip()
    lines.append(("画面出现类似意图（%s）时值得翻。" % apply) if apply
                 else "待测（本卡来自对标反拆，适用场景无实测记录——按意图判断）。")
    lines.append("")
    lines.append("## 观察到的模式（数字=对标统计参考，不是写作目标）")
    if params:
        for p in params:
            dv = p.get("default")
            dv = dv if dv not in ("", None) else "待测"
            lines.append("- `%s` 默认 %s：%s" % (p.get("name"), dv, p.get("desc") or ""))
    else:
        lines.append("- 待测（反拆没给出参数）")
    lines.append("- 实现形态硬约束：%s" % how)
    lines.append("")
    lines.append("## 怎么用")
    lines.append("%s。参数名见上，渲染按字面执行——形态约束漏一条，画面就自由发挥一条。"
                 % how)
    lines.append("")
    lines.append("## 用完接什么")
    lines.append("待测（本卡来自对标反拆，下游衔接无实测记录；按镜头衔接语义自定）。")
    lines.append("")
    lines.append("## 常见的失败样子")
    if unknown:
        lines.append("- %s —— 复现时先核对这个缺口，补上再用。" % unknown)
    else:
        lines.append("- 暂无记录（trial 期在成片里踩到的坑会回填到这里）。")
    lines.append(GUIDE_LINE)
    return "\n".join(lines) + "\n"


def cards_from_visual(data, source_video="", frames_dir="", shot_meta=None):
    """视觉反拆 JSON → trial 配方卡（组件卡 + 节奏 template 卡）。

    证据链强制：组件卡必须解析到一张真实落盘的证据帧（reverse.resolve_evidence），
    解析不到 → 拒收该卡并如实记 rejected——防凭空想象。
    shot_meta（ai/scenes.py 产出）给了就把帧映射回镜号。
    重复运行幂等：同名 trial 卡覆盖刷新（replaces），formal 卡跳过不碰
    （那是用户验证过的资产，反拆不许覆写）。"""
    source_video = source_video or ""
    source_base = os.path.basename(source_video) if source_video else "（来源未标注）"
    src_slug = _src_slug(source_base)
    frames = [] if not frames_dir or not os.path.isdir(frames_dir) else [
        os.path.join(frames_dir, n) for n in sorted(os.listdir(frames_dir))
        if n.lower().endswith(IMG_EXT)]
    if not frames:
        return {"ok": False,
                "error": "证据链被拒：没有可用的证据帧（frames_dir 空）。"
                         "对标卡必须带截图，不许凭空想象。"}

    # 帧 → 镜号（shot_meta: [{shot, t0, t1, frame}]）
    shot_by_frame = {}
    for m in (shot_meta or []):
        fn = os.path.basename(m.get("frame") or "")
        if fn:
            shot_by_frame[fn] = "第%s镜 %.1f-%.1fs" % (
                m.get("shot"), m.get("t0", 0), m.get("t1", 0))

    style_summary = (data.get("style_summary") or "").strip()
    made, rejected, skipped = [], [], []
    for c in (data.get("components") or []):
        cname = (c.get("name") or "").strip()
        if not cname:
            continue
        name = ("%s-%s" % (src_slug, _camel_snake(cname)))[:60].strip("-")
        hit = RV.resolve_evidence(c.get("evidence_frame") or "", frames)
        if not hit:
            rejected.append({"name": name, "why": "证据帧解析不到落盘文件（链断了，不收）"})
            continue
        st = _card_exists_with_status(name)
        if st == "formal":
            skipped.append({"name": name, "why": "已转正，反拆不覆写正式卡"})
            continue
        frame_path = os.path.join(frames_dir, hit)
        shot_label = shot_by_frame.get(hit) or "帧 %s" % hit
        body = _component_body(c, source_base, shot_label, style_summary)
        cat = KIND_CATEGORY.get((c.get("kind") or "").strip(), "motion")
        r = RP.register(cat, name, body,
                        {"type": "benchmark", "ref": source_base,
                         "frames": [frame_path]},
                        replaces=name if st == "trial" else None,
                        fm={"一句话": (c.get("purpose") or "")[:60],
                            "适用": (style_summary or "对标反拆手法")[:60]})
        (made if r.get("ok") else rejected).append(
            r if r.get("ok") else {"name": name, "why": r.get("error", "?")})

    # 节奏规律 → template 卡（2026-11-26 他拍板：反拆核心目的之一是学编排节奏）
    rhythm = data.get("rhythm") or {}
    pace = (rhythm.get("pace_note") or "").strip()
    if pace:
        name = "%s-rhythm" % src_slug
        st = _card_exists_with_status(name)
        if st == "formal":
            skipped.append({"name": name, "why": "已转正，反拆不覆写正式卡"})
        else:
            per = rhythm.get("per_frame") or []
            lines = ["## 这张卡讲什么",
                     "一套从对标视频《%s》拆出来的编排节奏规律。" % source_base,
                     "", "## 什么时候值得翻这张卡",
                     "给同类结构/时长的片子排镜头密度时参考。", "",
                     "## 观察到的模式（数字=对标统计参考）",
                     "- 全片不同组件数：%s" % rhythm.get("distinct_components", "待测"),
                     "- 每帧平均组件数：%s" % (rhythm.get("avg_per_frame") or "待测")]
            for pf in per[:10]:
                lines.append("- %s：%s 种组件" % (pf.get("frame", "—"),
                                                 pf.get("count", "—")))
            lines += ["- 节奏规律：%s" % pace, "",
                      "## 怎么用", "排编排表时把每镜组件密度对照此规律校一遍——"
                      "密度是节奏的事，不是装饰的事（2026-11-29 频闪事故教训）。", "",
                      "## 用完接什么", "编排表逐镜「动作」按此密度预算；超出预算先砍装饰。", "",
                      "## 常见的失败样子", "- 暂无记录。", GUIDE_LINE]
            ev_frames = [os.path.join(frames_dir, f)
                         for f in sorted({os.path.basename(x) for x in frames})][:4]
            r = RP.register("template", name, "\n".join(lines) + "\n",
                            {"type": "benchmark", "ref": source_base,
                             "frames": ev_frames},
                            replaces=name if st == "trial" else None,
                            fm={"一句话": pace[:60]})
            (made if r.get("ok") else rejected).append(
                r if r.get("ok") else {"name": name, "why": r.get("error", "?")})

    return {"ok": bool(made) or not (data.get("components") or []),
            "cards": made, "rejected": rejected, "skipped": skipped,
            "source": source_base, "note": "trial 卡已入配方库，生产可直接检索选用；"
            "成片人工确认后才转正（拦截点在转正）。"}


# ─────────────────────────── 文案轨 ───────────────────────────

COPY_PROMPT = """你是文案配方卡编辑。下面是一段对标视频的口播内容（转写或已蒸馏的规则稿），
你要把它重写成**一张**说明体文案配方卡（六段式），给以后写同类稿子的人当参考。

【对标内容】
%s

【六段式格式（每段一个 ## 标题，照抄标题）】
## 这张卡讲什么          ← 两三句大白话：这张卡沉淀的是什么写法
## 什么时候值得翻这张卡   ← 什么选题/结构用它，什么情况不用
## 观察到的模式          ← 原文的结构事实：钩子怎么开、段落怎么推进、比例/秒数——
                           数字标注「对标统计参考」，没有数据支撑的写「待测」，禁编数字
## 怎么用               ← 按这个骨架写稿的具体步骤
## 用完接什么            ← 骨架写完接什么（确认制/编排/素材…开放写）
## 常见的失败样子        ← 照搬容易翻车的点，症状→原因→怎么救，禁执法词

【铁律】说明体：讲模式+机制+用法，不写「必须/禁止/不得」；引用原文最多 2 句，
每句带「例：」；输出 JSON：
{"card_name": "<英文小写连字符，<=40字符>", "one_liner": "<一句话，<=60字>",
 "apply": "<适用场景，<=60字>", "body": "<六段式 markdown 全文>"}"""


def card_from_copy(text, source_video="", lm=None):
    """文案轨：转写/蒸馏稿 → 一张 script 说明体卡 trial。lm 必给（岗位 reverse）。"""
    text = (text or "").strip()
    if not text:
        return {"ok": False, "error": "文案轨没内容，出不了卡"}
    if lm is None:
        return {"ok": False, "error": "文案卡重写需要 LLM（岗位复用 reverse）"}
    source_base = os.path.basename(source_video) if source_video else "（来源未标注）"
    r = lm.chat([{"role": "user", "content": COPY_PROMPT % text[:12000]}],
                json_mode=True)
    txt = re.sub(r"^```(?:json)?\s*|\s*```$", "", (r.get("text") or "").strip(),
                 flags=re.S)
    try:
        doc = json.loads(txt)
    except Exception as e:
        return {"ok": False, "error": "文案卡重写输出不是合法 JSON：%s" % str(e)[:120]}
    body = (doc.get("body") or "").strip()
    if not body:
        return {"ok": False, "error": "重写结果没有 body"}
    raw = re.sub(r"[^a-z0-9]+", "-", str(doc.get("card_name") or "").lower()).strip("-")
    name = raw[:40]
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{2,60}", name):
        # 模型给的卡名非法/纯中文（slug 后为空）→ 回落源名 slug，不落 "ref" 这种无源名
        name = "%s-script" % _src_slug(source_base)
    st = _card_exists_with_status(name)
    if st == "formal":
        return {"ok": False, "error": "同名卡已转正（%s），不覆写；换名重新登记" % name}
    body = body if body.lstrip().startswith("##") else "## 这张卡讲什么\n" + body
    r2 = RP.register("script", name, body + GUIDE_LINE + "\n",
                     {"type": "benchmark", "ref": source_base},
                     replaces=name if st == "trial" else None,
                     fm={"一句话": (doc.get("one_liner") or "")[:60],
                         "适用": (doc.get("apply") or "")[:60]})
    if r2.get("ok"):
        r2["one_liner"] = (doc.get("one_liner") or "")[:60]
    return r2
