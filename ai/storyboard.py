# -*- coding: utf-8 -*-
"""分镜设计稿（P2 分镜确认制，2026-11-27）。

定位：script.json（文案）和 cut.json（编排）之间加一道**人可拍板的分镜稿**。
- storyboard()：LLM 把稿子拆成逐镜设计——文案短句/画面布局/配色/动效，全是
  大白话（用户看人话拍板，不看 JSON 字段）。
- 用户在前端「分镜」看板逐镜确认/驳回（也可改文字）→ storyboard.json
  status 变 confirmed。
- arrange 编排时：已确认的分镜稿作为**强约束**注入 prompt——镜头顺序、
  每镜文案、画面描述就是编排的骨架，模型只能填时间轴和形态，不许改内容。

为什么是"设计稿"不是"预设"：分镜内容来自当前这条视频的稿子语义，
不是库里的预设模板——符合「不框死」总口径。确认权在用户，但用户只看
大白话拍板，符合「用户只做三件事」。
"""
import json
import os
import re
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def path_for(proj):
    return os.path.join(proj, "storyboard.json")


def load(proj):
    """读分镜稿；没有返回 None。"""
    p = path_for(proj)
    if not os.path.isfile(p):
        return None
    try:
        return json.load(open(p, encoding="utf-8"))
    except Exception:
        return None


def save(proj, doc):
    with open(path_for(proj), "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
    return path_for(proj)


PROMPT = """你是短视频分镜师。把这条口播稿拆成分镜设计稿——每个镜头给
**人看得懂的大白话设计**，用户会逐镜拍板，所以描述要具体、有画面感。

口播稿：
%s

本片形态（画面语言的总开关，必须遵守）：
%s

要求：
- **全片一套统一配色基调（他拍板：正常视频就是一个配色）**：先定 palette
  （bg 背景基调 + accent 强调色 + note 一句话），全片沿用；单镜最多在强调色上
  做轻重/位置变化，**不许每镜换配色**。每镜的 bg/accent 字段填 palette 的值。
- 每镜 = 口播稿的一段话，1:1 镜像。**时长不预设区间，跟着文案实际情况走**：
  有音视频 → 以 ASR 时间戳对齐后的真实段落时长为准；纯文案 → 按段落字数按
  语速自然预估（段落长镜就长、短镜就短，不许为了凑时长拆段或并段）。
  开头第一镜必须是开场钩子。
- 每镜给四样描述（缺一不可，用户靠它们拍板）：
  scene 画面描述：这镜画面里有什么（图形/卡片/图表/大字内容…具体说出来）
  layout 版式描述：元素在画面哪里、怎么摆（占位与层级）
  color 配色描述：这镜怎么用全片基调（如「深蓝底白字，红色只落在关键词下划线」）
  motion 动效描述：一句话（如「标题从下滑入，要点逐条上浮」）
- 结构化字段（给示意图渲染器和编排用，必须给）：
  layout_kind ∈ portrait_full / portrait_left / portrait_right /
               text_center / text_left / text_right / split_lr
  bg 背景hex、accent 强调hex（都沿用 palette）
- **layers 图层清单（每镜必须给，2026-11-27 他拍板：组件数量不设上限）**：
  每层 = 一个组件，格式「名字（角色）」，角色∈底/主/辅/强：底=背景层（渐变/纹理/几何），
  主=承载本镜语义的大字或卡片，辅=补充信息层（标签/角标/小图形），强=强调元素
  （下划线/高亮块）。**用几个组件由语义分析决定：讲明白这段话需要什么样的组件、
  什么样的演示，需要多少用多少，没有上限**（对比镜可能 8 层，简单镜 3 层也行）。
  硬底线只有一条：**画面必须基本满版，不许空荡荡**（只有一块底+一行字不合格）。
- **motion 动效必须与当镜文案语义挂钩**：文案说对比→卡片左右分屏/对撞；
  说流程→步骤逐条走；说快→速度线/加速；说数字→数字滚动；说时间线→进度条走。
  不许与语义无关的通用动效（默认淡入淡出 = 偷懒）。
- **★ 节拍连续生长（2026-11-27 他拍板：画面是跟着文案连续长出来的，不是静态版式撑全场）**：
  每镜必须输出 beats 数组——把这段话按语义切拍（**拍数随镜长动态定**，
  约 镜长/1.5s 取整，短镜 2~3 拍、长镜可 10+ 拍，不许套固定数量），每拍：
  {"at": 秒数（镜内相对时间，递增）, "act": "什么元素做什么（一句话）"}
  规矩：① 每拍 1~2.5s，全镜连绵不断，**静止间隔不许超过 1.5s**；
  ② 元素按文案语义逐拍长出来——文案念到什么，什么进场（念到数字→数字拍进，
  念到对比→第二张卡拍入，念到步骤→下一步亮起）；③ 首拍=0 开场即动，末拍=收束强调。
  拍数随镜长动态铺：镜多长，拍就连绵铺多长（约 镜长/1.5s 取整），
  **不许长镜只动一两次**（画面静止撑时长 = 不合格）。
- **严禁 PPT 感**：不许每镜都是「底+居中大字」的幻灯片排版。相邻镜头的
  layout_kind 必须有变化（全片 text_center 连用 ≥2 镜即不合格）；构图要有镜头感
  （远近/疏密/左右/上下的节奏变化），组件组合按每镜语义各不相同。
- text_short：这镜的文案短句（从口播文字提炼，≤16字，上屏用）
- **palette_candidates 配色候选（S6 预览挑色，2026-11-30 拍板）**：3~5 条，
  每条 {"name": 族名, "bg": 底色hex, "accent": 强调hex, "why": 一句语境理由,
  "ai_pick": 是否推荐}。规矩：①第一条 ai_pick=true 且与 palette 一致
  （AI 推荐=默认基调）；②候选必须互相拉开档次（不同色系/明暗/冷暖），
  不是同色的深浅微调；③色值给真 hex（用户会拿真实画面试穿看效果）；
  ④why 讲语境（这条视频讲什么、什么情绪），不写抽象形容词堆砌。
- **part_ids：这镜建议挂的零件 id 数组（2026-11-27 他拍板：一个零件填不满画面、
  也做不出节奏感——每镜 2~4 个，必须和 layers 图层清单对应：主层挂信息承载零件、
  辅层挂标签/角标零件、强层挂强调零件；背景类零件不算数）。清单：**
  %s
- part_note：一句话说明这组零件怎么配合讲清这段话（如「双卡对比承载两条路径，进度条压底走时间感」）
- role：hook/twist/context/feature/proof/cta

严格只输出 JSON（无代码块）：
{"title": "视频标题",
"palette": {"bg": "#0e1a2f", "accent": "#e5484d", "note": "深蓝底白字红强调，全片统一"},
"palette_candidates": [{"name": "深蓝信任", "bg": "#0e1a2f", "accent": "#e5484d",
  "why": "本片讲金融数据，深蓝=可信压场", "ai_pick": true},
  {"name": "暖米纸感", "bg": "#F5F1E8", "accent": "#C4401B", "why": "教学感：纸墨+朱红划重点"},
  {"name": "高对比黑白", "bg": "#0A0A0A", "accent": "#E8FF00", "why": "硬核观点向"}],
"shots": [{"i": 1, "role": "hook", "text_short": "..",
"scene": "..", "layout": "..", "layout_kind": "text_center",
"layers": ["深蓝渐变底（底）", "大字标题（主）", "双高亮标签（辅）", "红色进度条（强）"],
"color": "..", "bg": "#0e1a2f", "accent": "#e5484d",
"motion": "..", "part_ids": ["id1", "id2", "id3"], "part_note": "..",
"beats": [{"at": 0, "act": ".."}, {"at": 1.8, "act": ".."}]}]}"""

# 形态 → 画面语言硬规矩（2026-11-27 他拍板：分镜必须按任务路线区分，
# 纯文案/纯音频任务禁止人像描述——之前实跑出过「只有文案却排出人像位」的错误）
KIND_RULES = {
    "person": (
        "①真人出镜：任务里有实拍口播素材。\n"
        "- 人像只允许两种形态：**全屏人像** 或 **左下小窗**；字在人后，不叠蒙版。\n"
        "- layout_kind 用 portrait_full / portrait_left / portrait_right，"
        "版式描述要写清人像占位和字的避让关系。"
    ),
    "audio": (
        "②只有音频：用户自己录了音上传，**没有真人画面**。\n"
        "- **禁止任何人像/真人/出镜/实拍/镜头对准人物类描述**——素材里没有人，画不出来。\n"
        "- 画面全部用组件/图形/卡片/图表/大字/几何/代码渲染实现（背景层自给）。"
        "layout_kind 只用 text_center / text_left / text_right / split_lr。"
    ),
    "tts": (
        "③只有文案：还没配音（配音由系统 TTS 合成），**没有真人画面**。\n"
        "- **禁止任何人像/真人/出镜/实拍/镜头对准人物类描述**——素材里没有人，画不出来。\n"
        "- 画面全部用组件/图形/卡片/图表/大字/几何/代码渲染实现（背景层自给）。"
        "layout_kind 只用 text_center / text_left / text_right / split_lr。"
    ),
    "none": (
        "形态未定（按无人像处理）：**禁止人像/真人/实拍描述**，"
        "画面用组件/图形/大字/配色实现。"
    ),
}

# 无人像形态里，非法 layout_kind 的兜底映射（模型不听话时纠正）
_PORTRAIT_FALLBACK = {"portrait_full": "text_center",
                      "portrait_left": "text_left",
                      "portrait_right": "text_right"}
_PORTRAIT_RE = re.compile(r"人像|真人|出镜|实拍|镜头对准|人物出现在")


def _task_kind(proj):
    """任务形态（person/audio/tts/none）+ 说明。读不出按 none 处理。"""
    try:
        from ai import track as TR
        _, why, kind = TR.resolve(proj)
        return kind, why
    except Exception:
        return "none", ""


def generate(proj, lm):
    """script.json → storyboard.json（status=draft，等用户拍板）。

    路线感知（2026-11-27 他拍板）：按任务形态分支画面语言——
    纯文案/纯音频任务禁止人像描述，只有真人出镜任务才允许人像位。
    """
    sp = os.path.join(proj, "script.json")
    if not os.path.isfile(sp):
        return {"ok": False, "error": "项目里没有 script.json，先写稿再出分镜"}
    script = json.load(open(sp, encoding="utf-8"))
    segs = script.get("segments") or []
    if not segs:
        return {"ok": False, "error": "script.json 里没有 segments"}
    kind, kind_note = _task_kind(proj)
    rules = KIND_RULES.get(kind, KIND_RULES["none"])
    # 零件清单给分镜师参考（有 id 才好对上编排用的零件）。
    # 2026-11-27 升级：不只给光秃秃的 id——带名字+一句话用途，分镜师才知道选哪个
    menu_parts = []
    try:
        from ai import knowledge as KB
        rend = KB.rendered_part_ids() | KB.trial_part_ids()
        seen = set()
        for p in KB.parts_catalog(limit=999):
            if p["id"] in rend and p["id"] not in seen:
                menu_parts.append(p)
                seen.add(p["id"])
        for t in KB._trial_items():
            if t["id"] in rend and t["id"] not in seen:
                menu_parts.append({"id": t["id"], "name": t.get("name", ""),
                                   "desc": (t.get("desc") or "")[:40]})
                seen.add(t["id"])
        valid_part_ids = seen
    except Exception:
        valid_part_ids = set()
    if menu_parts:
        part_menu = "\n".join("  %s = %s（%s）" % (p["id"], p.get("name") or "",
                                                  (p.get("desc") or "").strip() or "无描述")
                              for p in menu_parts[:48])
    else:
        part_menu = ""
    script_text = json.dumps(script, ensure_ascii=False)[:16000]
    # ★ P0-3 工种手脚阶段（2026-11-30 拍板）：分镜工自己的前置小循环笔记
    #   （storyboard_prep.json，由 tools.py 的 _run_prep 产出）存在就注入——
    #   里面是分镜工查库/读任务后自己写的画面构想，比只看零件菜单有主意。
    prep_note = ""
    try:
        _pp = os.path.join(proj, "storyboard_prep.json")
        if os.path.isfile(_pp):
            prep_note = (json.load(open(_pp, encoding="utf-8"))
                         .get("note") or "")[:1200]
    except Exception:
        prep_note = ""
    # 文案分镜时间戳透传（2026-11-27）：script 段带 t_start/t_end/est_sec 时，
    # 机械补进每镜——看板能显示每镜时长，编排强约束也能带上锚点。
    tstamp = bool(segs) and all(("t_start" in s and "t_end" in s) for s in segs)
    r = lm.chat([{"role": "user",
                  "content": PROMPT % (script_text, rules, part_menu or "（无）")
                  + (("\n\n【分镜工侦察笔记】（你自己的前置手脚产出，阶段文件 "
                      "storyboard_prep.json；画面构想可参考，零件 id 以清单为准）\n"
                      + prep_note) if prep_note else "")}],
                json_mode=True)
    txt = (r.get("text") or "").strip()
    txt = re.sub(r"^```(?:json)?\s*|\s*```$", "", txt, flags=re.S)
    doc = json.loads(txt)
    shots = doc.get("shots") or []
    if not shots:
        return {"ok": False, "error": "分镜稿里没有 shots"}
    fixed_n = 0
    # 全片统一配色基调：模型没给 palette 就从第一镜反推；然后强推到每镜
    pal = doc.get("palette") or {}
    if not pal.get("bg") and shots:
        pal["bg"] = shots[0].get("bg") or ""
    if not pal.get("accent") and shots:
        pal["accent"] = shots[0].get("accent") or ""
    doc["palette"] = pal
    # S6 预览挑色（2026-11-30）：候选规范化——真 hex 才收、去重、封顶 6 条；
    # 一条 ai_pick 都没有就把第一条标成推荐；一条都没有就用基调兜底一条
    # （看板挑色条永远有东西可点，AI 推荐即默认，不挑不阻塞）。
    cands = []
    for c in (doc.get("palette_candidates") or []):
        if not isinstance(c, dict):
            continue
        _nm = str(c.get("name") or "").strip()
        _bg = str(c.get("bg") or "").strip()
        _ac = str(c.get("accent") or "").strip()
        if not (_nm and re.fullmatch(r"#[0-9a-fA-F]{6}", _bg)
                and re.fullmatch(r"#[0-9a-fA-F]{6}", _ac)):
            continue
        cands.append({"name": _nm[:20], "bg": _bg.lower(), "accent": _ac.lower(),
                      "why": str(c.get("why") or "").strip()[:90],
                      "ai_pick": bool(c.get("ai_pick"))})
    if cands and not any(c.get("ai_pick") for c in cands):
        cands[0]["ai_pick"] = True
    if not cands and pal.get("bg") and pal.get("accent"):
        cands = [{"name": "AI 基调", "bg": pal["bg"], "accent": pal["accent"],
                  "why": str(pal.get("note") or "")[:90] or "分镜工未给候选，按语境定调",
                  "ai_pick": True}]
    _seen_nm = set()
    doc["palette_candidates"] = [c for c in cands
                                 if not (c["name"] in _seen_nm or _seen_nm.add(c["name"]))][:6]
    for k, s in enumerate(shots):
        s.setdefault("i", k + 1)
        s["approved"] = None            # None=未拍板 True=过 False=驳回
        s.setdefault("scene", "")
        s.setdefault("layout_kind", "text_center")
        s.setdefault("layers", [])
        # 时间戳/预估时长透传：镜和稿子段 1:1 时直接带，多了就按序吃前 N 段
        src = segs[k] if k < len(segs) else None
        if src:
            s["est_sec"] = src.get("est_sec") or round(
                len(src.get("text", "")) / 4.4, 1)
            if tstamp:
                s["t_start"] = src.get("t_start")
                s["t_end"] = src.get("t_end")
        # 配色统一兜底：没写的镜直接吃基调，不允许空
        s["bg"] = (s.get("bg") or pal.get("bg") or "").strip()
        s["accent"] = (s.get("accent") or pal.get("accent") or "").strip()
        # 零件建议归一化（2026-11-27 他拍板：一个零件填不满画面）：
        # part_hint str → part_ids 数组；只留清单里真实存在的 id（编出来的渲染端画不出来）
        raw_ids = s.get("part_ids") or []
        if isinstance(raw_ids, str):
            raw_ids = [x.strip() for x in re.split(r"[、,，;；\s]+", raw_ids) if x.strip()]
        if not raw_ids and s.get("part_hint"):
            raw_ids = [x.strip() for x in re.split(r"[、,，;；\s]+", str(s["part_hint"])) if x.strip()]
        if valid_part_ids:
            raw_ids = [x for x in raw_ids if x in valid_part_ids]
        _seenp = set()
        s["part_ids"] = [x for x in raw_ids if not (x in _seenp or _seenp.add(x))][:4]
        s.pop("part_hint", None)
        s.setdefault("part_note", "")
        # 节拍连续生长（他拍板：画面跟着文案连续长出来）：排序/剔空/首拍归零；
        # 上限随镜长动态（镜长/1.2s + 2 兜底），长镜 10+ 拍不许被硬截
        _bt = []
        for b in (s.get("beats") or []):
            if isinstance(b, dict) and str(b.get("act") or "").strip():
                try:
                    _at = float(b.get("at") or 0)
                except (TypeError, ValueError):
                    _at = 0.0
                _bt.append({"at": max(0.0, _at), "act": str(b["act"]).strip()[:40]})
        _bt.sort(key=lambda b: b["at"])
        try:
            _cap = max(8, int(float(s.get("est_sec") or 0) / 1.2) + 2)
        except (TypeError, ValueError):
            _cap = 16
        s["beats"] = _bt[:_cap]
        # 路线兜底：无人像形态但模型写了人像 → 机械纠正，不靠模型自觉
        if kind not in ("person",):
            lk = s.get("layout_kind") or ""
            if lk in _PORTRAIT_FALLBACK:
                s["layout_kind"] = _PORTRAIT_FALLBACK[lk]
                fixed_n += 1
            for f in ("layout", "scene"):
                v = s.get(f) or ""
                if _PORTRAIT_RE.search(v):
                    s[f] = _PORTRAIT_RE.sub("", v).strip(" ，。;；、") or s[f]
                    fixed_n += 1
    doc["status"] = "draft"
    doc["voice_kind"] = kind            # 路线记进稿子，前端看板可显示
    doc["kind_note"] = kind_note
    doc["created"] = time.strftime("%Y-%m-%d %H:%M:%S")
    doc["source_script_chars"] = sum(len(s.get("text", "")) for s in segs)
    save(proj, doc)
    return {"ok": True, "title": doc.get("title", ""), "shot_n": len(shots),
            "voice_kind": kind, "route_fixed": fixed_n, "path": path_for(proj)}


def apply_decisions(proj, decisions, edits=None):
    """用户拍板写入。decisions=[{i, approved}]；edits={i: {字段: 新值}}。
    全部 approved=True → status=confirmed（编排才能吃到强约束）。"""
    doc = load(proj)
    if not doc:
        return {"ok": False, "error": "项目里没有 storyboard.json"}
    by_i = {s.get("i"): s for s in doc.get("shots") or []}
    changed = 0
    for d in decisions or []:
        s = by_i.get(d.get("i"))
        if s is None:
            continue
        s["approved"] = bool(d.get("approved"))
        changed += 1
    for i, patch in (edits or {}).items():
        s = by_i.get(i if isinstance(i, int) else int(i))
        if s is None:
            continue
        for k in ("text_short", "scene", "layout", "color", "motion", "part_note"):
            if k in patch and str(patch[k]).strip():
                s[k] = str(patch[k]).strip()
                changed += 1
    shots = doc.get("shots") or []
    if shots and all(s.get("approved") is True for s in shots):
        doc["status"] = "confirmed"
        doc["confirmed_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
    elif any(s.get("approved") is not True for s in shots):
        doc["status"] = "draft"          # 改过任何一镜就回到待确认
        doc.pop("confirmed_at", None)
    save(proj, doc)
    ok_n = sum(1 for s in shots if s.get("approved") is True)
    return {"ok": True, "status": doc.get("status"), "changed": changed,
            "approved_n": ok_n, "shot_n": len(shots)}


def choose_palette(proj, name="", idx=None):
    """S6 预览挑色（2026-11-30）：用户在看板点候选 → 全片锁色。

    全链口径（头疼修头）：一处真值四路同步——
    ① palette（唯一真值，封面 cover._palette 读它）
    ② 每镜 bg/accent（缩略图渲染器读它；storyboard.json mtime 变了
       ensure_thumb 缓存自动失效重出，不用手动清）
    ③ palette_chosen 记录（谁挑的、什么时候）
    ④ choreography.json 的 全局.配色族.选中（编排表在场才同步；
       编排重跑会重写该文件，任务书第 5 条已告知挑色结果以 storyboard 为准）。"""
    doc = load(proj)
    if not doc:
        return {"ok": False, "error": "项目里没有 storyboard.json"}
    cands = doc.get("palette_candidates") or []
    if not cands:
        return {"ok": False, "error": "本稿没有配色候选（AI 已按语境定基调）"}
    cand = None
    if isinstance(idx, int) and 0 <= idx < len(cands):
        cand = cands[idx]
    elif str(name or "").strip():
        cand = next((c for c in cands if c.get("name") == str(name).strip()), None)
    if cand is None:
        return {"ok": False, "error": "候选里没有这条配色：%s" % (name or idx)}
    # 色值防线（第三道）：generate 已归一，这里再兜一次——直接 save 的旧稿/手写稿也能挑
    _bg = str(cand.get("bg") or "").strip().lower()
    _ac = str(cand.get("accent") or "").strip().lower()
    if not (re.fullmatch(r"#[0-9a-fA-F]{6}", _bg)
            and re.fullmatch(r"#[0-9a-fA-F]{6}", _ac)):
        return {"ok": False, "error": "候选色值不合法：%s / %s"
                % (cand.get("bg"), cand.get("accent"))}
    doc["palette"] = {"bg": _bg, "accent": _ac,
                      "note": cand.get("why") or (doc.get("palette") or {}).get("note", "")}
    doc["palette_chosen"] = {"name": cand["name"], "source": "user",
                             "at": time.strftime("%Y-%m-%d %H:%M:%S")}
    for s in doc.get("shots") or []:
        s["bg"] = _bg
        s["accent"] = _ac
    save(proj, doc)
    ch_sync = False
    ch_path = os.path.join(proj, "choreography.json")
    if os.path.isfile(ch_path):
        try:
            ch = json.load(open(ch_path, encoding="utf-8"))
            g = ch.get("全局") or {}
            fam = g.get("配色族") or {}
            if fam:
                fam["选中"] = cand["name"]
                g["配色族"] = fam
                ch["全局"] = g
                with open(ch_path, "w", encoding="utf-8") as f:
                    json.dump(ch, f, ensure_ascii=False, indent=1)
                ch_sync = True
        except Exception:
            ch_sync = False
    return {"ok": True, "chosen": cand["name"], "bg": cand["bg"],
            "accent": cand["accent"], "choreo_synced": ch_sync}


def confirmed_block(proj):
    """已确认的分镜稿 → arrange 的强约束提示词块；未确认返回 ""。"""
    doc = load(proj)
    if not doc or doc.get("status") != "confirmed":
        return ""
    lines = ["", "★★ 用户已逐镜确认的分镜设计稿（强约束，编排必须按它来）：",
             "镜头顺序、每镜文案短句、画面布局就是骨架——你只填时间轴"
             "（cut_in/cut_out）、形态（form）和零件（parts），",
             "**不许改镜头顺序、不许改每镜的文案内容、不许增删镜头**。",
             "布局/配色/动效描述用来选 form 和 parts："]
    has_ts = all(("t_start" in s and "t_end" in s) for s in (doc.get("shots") or [])) \
        if (doc.get("shots") or []) else False
    if has_ts:
        lines.append("每镜 t_start/t_end 是已按音视频实打的时间戳（文案分镜锚点）："
                     "cut_in/cut_out 必须与之一致（±0.5s 内），不许重新分配时长。")
    for s in doc.get("shots") or []:
        pids = s.get("part_ids") or []
        hint = ("，零件=" + "、".join(pids)) if pids else ""
        if s.get("part_note"):
            hint += "（" + s["part_note"] + "）"
        beats = s.get("beats") or []
        if beats:
            hint += "；节拍（画面跟着文案连续长）："
            hint += " → ".join("%.1fs %s" % (b["at"], b["act"]) for b in beats)
        layers = "；图层：" + "、".join(s.get("layers") or []) if s.get("layers") else ""
        ts = ("，时间=%.2f~%.2fs" % (s["t_start"], s["t_end"])
              if has_ts and s.get("t_start") is not None else
              (", 约%s" % s.get("est_sec") + "s" if s.get("est_sec") else ""))
        lines.append("第%s镜[%s]「%s」：%s%s%s%s" % (
            s.get("i"), s.get("role", ""), s.get("text_short", ""),
            s.get("layout", ""), layers, hint, ts))
    lines.append("（★ 节拍是强约束：每镜按 beats 的 at/act 让元素逐拍进场——"
                 "文案念到什么什么出现，全片静止间隔不许超 1.5s；"
                 "零件字段是要挂的组件 id，一段至少 2 个信息承载零件，背景类不算数。）")
    lines.append("（用户确认过的文案是拍板内容，headline/text 必须与之一致；"
                 "分镜没给 headline 的镜才允许从口播文字提炼。）")
    return "\n".join(lines)


# ═══════════════ PNG 示意图（2026-11-27 他要求：分镜要出示意图）═══════════════
# 每镜渲染一张 960×540 的版式示意图：按 layout_kind/配色把文字和人像位画出来，
# 用户看图拍板，不用光凭文字脑补。HTML→playwright 截图（snap_logo 同款引擎）。

import html as _html
import subprocess

THUMB_W, THUMB_H = 960, 540

# 文字块位置（CSS） per layout_kind
_POS = {
    "text_center":  "left:50%;top:50%;transform:translate(-50%,-50%);text-align:center",
    "text_left":    "left:7%;top:50%;transform:translateY(-50%);text-align:left;max-width:56%",
    "text_right":   "right:7%;top:50%;transform:translateY(-50%);text-align:right;max-width:56%",
    "split_lr":     "left:7%;top:50%;transform:translateY(-50%);text-align:left;max-width:52%",
    "portrait_full":   "left:50%;bottom:12%;transform:translateX(-50%);text-align:center;max-width:86%",
    "portrait_left":   "right:6%;top:50%;transform:translateY(-50%);text-align:right;max-width:52%",
    "portrait_right":  "left:6%;top:50%;transform:translateY(-50%);text-align:left;max-width:52%",
}

_ROLE_CN = {"hook": "钩子", "twist": "反转", "context": "铺垫", "feature": "要点",
            "proof": "佐证", "material": "素材", "season": "过渡", "cta": "收尾"}


def _thumb_dir(proj):
    d = os.path.join(proj, "storyboard", "thumbs")
    os.makedirs(d, exist_ok=True)
    return d


def thumb_html(proj, s):
    """一镜 → 示意图 HTML（.shot 元素就是要截的画布）。

    v2（2026-11-27 他拍板「示例图和文字描述有半毛钱关系吗」）：不再只画
    底+大字+下划线——把 layers 图层清单逐层分类真画进画面：
    背景/纹理→光晕底纹，大字→标题，卡片→卡片组，代码窗→终端窗，
    图表/数据→圆环，数字→大数字，进度条→进度条，标签/角标→胶囊，
    图标→图标块，按钮→按钮，二维码→点阵，箭头→箭头，人像→剪影。
    示意图是"构图示意"，不求像素级一致，但每层都必须看得见。"""
    kind = (load(proj) or {}).get("voice_kind", "none")
    bg = _html.escape(s.get("bg") or "#10131a")
    accent = _html.escape(s.get("accent") or "#e5484d")
    txt_col = "#ffffff" if _lum(bg) < 140 else "#16181d"
    lk = s.get("layout_kind") or "text_center"
    pos = _POS.get(lk, _POS["text_center"])
    text = _html.escape(s.get("text_short") or "")
    role = _ROLE_CN.get(s.get("role", ""), s.get("role", ""))
    # 时长角标（文案分镜口径）：打过点显示真实区间，否则显示预估
    if isinstance(s.get("t_start"), (int, float)) and isinstance(s.get("t_end"), (int, float)):
        dur_tx = "%.1f~%.1fs" % (s["t_start"], s["t_end"])
    elif s.get("est_sec"):
        dur_tx = "≈%ss" % s["est_sec"]
    else:
        dur_tx = ""

    # ── 图层语义分类（关键：layers 真进画面）──
    import re as _re
    text_src = s.get("text_short") or s.get("text") or ""
    m_num = _re.search(r"\d+(\.\d+)?%?", text_src or "")
    big_num = m_num.group(0) if m_num else ""
    def _kw(v, dft):
        v = str(v or "").strip()
        if not v or re.match(r"^#[0-9a-fA-F]{3,8}$", v):   # hex 色值不进文字位
            return dft
        return _html.escape(v[:8])
    word_a = _kw(s.get("accent"), "要点")
    word_b = _kw(s.get("kicker"), "重点")

    def _pill(x, y, label, w="auto"):
        return ('<div style="position:absolute;left:%s;top:%s;%s;font-size:19px;'
                'padding:6px 18px;border-radius:99px;background:rgba(255,255,255,.10);'
                'border:1px solid rgba(255,255,255,.25);color:%s;font-weight:600">%s</div>'
                % (x, y, ("width:%s;" % w) if w != "auto" else "", txt_col, label))

    def _draw(name, lrole):
        n = name or ""
        if _re.search(r"背景|渐变|纹理|底色|纯色|底$", n) or lrole == "底":
            return ('<div style="position:absolute;inset:0;background:'
                    'radial-gradient(560px 380px at 82%% 18%%, %s22, transparent 70%%),'
                    'radial-gradient(480px 320px at 12%% 86%%, %s18, transparent 70%%),'
                    'linear-gradient(155deg, rgba(255,255,255,.05), transparent 55%%)"></div>'
                    '<div style="position:absolute;inset:0;opacity:.10;background-image:'
                    'repeating-linear-gradient(45deg, #fff 0 1px, transparent 1px 26px)"></div>'
                    % (accent, accent))
        if _re.search(r"代码|终端|命令|窗口|界面", n):
            return ('<div style="position:absolute;left:7%%;top:14%%;width:52%%;height:56%%;'
                    'background:rgba(10,13,18,.88);border:2px solid rgba(255,255,255,.18);'
                    'border-radius:12px;box-shadow:0 14px 40px rgba(0,0,0,.45)">'
                    '<div style="height:26px;background:rgba(255,255,255,.08);display:flex;'
                    'align-items:center;gap:6px;padding:0 10px">'
                    '<span style="width:9px;height:9px;border-radius:50%%;background:#ff5f57"></span>'
                    '<span style="width:9px;height:9px;border-radius:50%%;background:#febc2e"></span>'
                    '<span style="width:9px;height:9px;border-radius:50%%;background:#28c840"></span></div>'
                    '<div style="padding:10px 14px;font-family:Consolas,monospace;font-size:17px;'
                    'line-height:1.8;color:#c9d4e3"><span style="color:#7ee787">❯ </span>%s…'
                    '<br><span style="color:#7ee787">❯ </span>…<br><span style="opacity:.4">❯ …</span></div></div>'
                    % _html.escape((text_src or "run")[:14]))
        if _re.search(r"卡片|对比|双卡", n):
            return ('<div style="position:absolute;left:5%%;top:16%%;width:34%%;height:26%%;'
                    'background:rgba(255,255,255,.08);border:2px solid rgba(255,255,255,.20);'
                    'border-radius:14px;display:flex;align-items:center;justify-content:center;'
                    'color:%s;font-size:24px;font-weight:800">%s</div>'
                    '<div style="position:absolute;right:5%%;top:16%%;width:34%%;height:26%%;'
                    'background:rgba(255,255,255,.08);border:2px solid rgba(255,255,255,.20);'
                    'border-radius:14px;display:flex;align-items:center;justify-content:center;'
                    'color:%s;font-size:24px;font-weight:800">%s</div>'
                    '<div style="position:absolute;left:50%%;top:44%%;transform:translate(-50%%,-50%%);'
                    'font-size:44px;font-weight:900;color:%s">≠</div>'
                    % (txt_col, word_a, txt_col, word_b, accent))
        if _re.search(r"圆环|图表|数据|百分比|统计", n):
            return ('<div style="position:absolute;right:10%%;top:26%%;width:210px;height:210px;'
                    'border-radius:50%%;border:16px solid rgba(255,255,255,.10);'
                    'border-top-color:%s;border-right-color:%s;box-shadow:0 10px 34px rgba(0,0,0,.35)">'
                    '</div><div style="position:absolute;right:10%%;top:26%%;width:210px;height:210px;'
                    'display:flex;align-items:center;justify-content:center;color:#fff;'
                    'font-size:46px;font-weight:900;font-family:Consolas,monospace">%s</div>'
                    % (accent, accent, _html.escape(big_num or "63%")))
        if _re.search(r"进度条|进度|时间线", n):
            return ('<div style="position:absolute;left:6%%;right:6%%;bottom:10%%;height:12px;'
                    'background:rgba(255,255,255,.12);border-radius:6px">'
                    '<div style="width:46%%;height:100%%;background:%s;border-radius:6px"></div></div>'
                    % accent)
        if _re.search(r"标签|胶囊|角标|徽章|副标", n) or lrole == "辅":
            return (_pill("6%", "84%", word_a) + _pill("20%", "84%", word_b))
        if _re.search(r"按钮|CTA|行动", n):
            return ('<div style="position:absolute;right:7%%;bottom:9%%;font-size:22px;'
                    'font-weight:800;color:#16181d;background:%s;border-radius:12px;'
                    'padding:10px 30px;box-shadow:0 8px 24px %s55">%s</div>'
                    % (accent, accent, word_a))
        if _re.search(r"二维码", n):
            cells = "".join(
                '<span style="display:inline-block;width:10px;height:10px;margin:1px;'
                'background:%s;opacity:%s"></span>'
                % (txt_col, "1" if (i * 7 + len(n)) % 3 else ".25")
                for i in range(49))
            return ('<div style="position:absolute;right:8%%;bottom:12%%;width:112px;height:112px;'
                    'background:rgba(255,255,255,.06);border:2px solid rgba(255,255,255,.2);'
                    'border-radius:8px;padding:8px;line-height:0">%s</div>' % cells)
        if _re.search(r"图标|logo|LOGO|Logo", n):
            return ('<div style="position:absolute;left:7%%;bottom:10%%;width:84px;height:84px;'
                    'border-radius:20px;background:rgba(255,255,255,.10);'
                    'border:2px solid %s;display:flex;align-items:center;justify-content:center;'
                    'font-size:38px;font-weight:900;color:%s">%s</div>'
                    % (accent, txt_col, _html.escape((word_a[:1]) or "A")))
        if _re.search(r"箭头", n):
            return ('<div style="position:absolute;left:44%%;top:48%%;color:%s;'
                    'font-size:64px;font-weight:900">➜</div>' % accent)
        if _re.search(r"数字|大数", n):
            return ('<div style="position:absolute;right:8%%;top:10%%;color:%s;'
                    'font-size:120px;font-weight:900;font-family:Consolas,monospace;'
                    'text-shadow:0 6px 30px %s66">%s</div>'
                    % (accent, accent, _html.escape(big_num or "0")))
        if _re.search(r"对话|气泡|提问", n):
            return ('<div style="position:absolute;left:8%%;top:34%%;max-width:52%%;'
                    'background:rgba(255,255,255,.10);border:2px solid rgba(255,255,255,.22);'
                    'border-radius:16px 16px 16px 4px;padding:16px 22px;font-size:24px;'
                    'color:%s;line-height:1.6">%s</div>'
                    % (txt_col, _html.escape(text_src[:26] or "这条视频为什么能爆？")))
        if _re.search(r"高亮|强调|下划线", n) or lrole == "强":
            return ""   # 下划线统一由 .ul 画，避免重复
        if _re.search(r"大字|标题|主字|headline", n) or lrole == "主":
            return ""   # 标题统一由 .tx 画
        # 未知主层兜底：画一块毛玻璃面板占位（表明"这一层存在"）
        if lrole == "主":
            return ('<div style="position:absolute;left:10%%;top:22%%;width:44%%;height:46%%;'
                    'background:rgba(255,255,255,.07);border:2px dashed rgba(255,255,255,.22);'
                    'border-radius:14px"></div>')
        return ""

    layer_html = ""
    has_bigtext = False
    has_strong = False
    for it in (s.get("layers") or []):
        m = _re.match(r"^(.*?)[（(]([^）)]*)[）)]?\s*$", str(it))
        name, lrole = (m.group(1), m.group(2)) if m else (str(it), "")
        # 大字/下划线不是狗皮膏药——图层清单里真有主/强层才画（2026-11-27 他拍板）
        if lrole.strip() == "主" or _re.search(r"大字|标题|主字|headline", name or ""):
            has_bigtext = True
        if lrole.strip() == "强" or _re.search(r"下划线|高亮|强调|进度条", name or ""):
            has_strong = True
        layer_html += _draw(name.strip(), lrole.strip())
    # 没有图层清单的旧稿：保留旧行为（画大字），不至于开倒车
    if not (s.get("layers") or []):
        has_bigtext = True
        has_strong = True

    person = lk.startswith("portrait")
    sil = ""
    if person:
        if lk == "portrait_full":
            sil = ('<div style="position:absolute;left:50%;bottom:0;transform:translateX(-50%);'
                   'width:520px;height:430px;background:rgba(0,0,0,.38);'
                   'border-radius:260px 260px 0 0"></div>'
                   '<div style="position:absolute;left:50%;bottom:330px;transform:translateX(-50%);'
                   'width:230px;height:230px;border-radius:50%;background:rgba(0,0,0,.42)"></div>')
        else:
            side = "left" if "left" in lk else "right"
            sil = ('<div style="position:absolute;%s:0;bottom:0;width:42%%;height:100%%;'
                   'background:linear-gradient(to %s, rgba(0,0,0,.34), rgba(0,0,0,.16));'
                   '"></div>'
                   '<div style="position:absolute;%s:60px;bottom:0;width:300px;height:340px;'
                   'background:rgba(0,0,0,.4);border-radius:150px 150px 0 0"></div>'
                   '<div style="position:absolute;%s:205px;bottom:290px;width:150px;height:150px;'
                   'border-radius:50%%;background:rgba(0,0,0,.44)"></div>'
                   % (side, "right" if side == "left" else "left", side, side))
    return ("""<!DOCTYPE html><html><head><meta charset="utf-8"><style>
body{margin:0;background:#000}
.shot{position:relative;width:%dpx;height:%dpx;background:%s;overflow:hidden;
  font-family:'Microsoft YaHei','PingFang SC',sans-serif}
.shot .tx{position:absolute;%s;color:%s;font-size:56px;font-weight:800;
  line-height:1.35;text-shadow:0 2px 14px rgba(0,0,0,.35);z-index:5}
.shot .ul{position:absolute;left:50%%;bottom:9%%;transform:translateX(-50%%);
  width:180px;height:8px;background:%s;border-radius:4px;z-index:6}
.shot .role{position:absolute;left:18px;top:16px;font-size:22px;font-weight:700;
  color:%s;opacity:.85;border:2px solid %s;border-radius:99px;padding:2px 16px;z-index:7;
  background:rgba(0,0,0,.25)}
.shot .dur{position:absolute;right:18px;top:18px;font-size:22px;font-family:Consolas,monospace;
  color:%s;opacity:.75;z-index:7}
.shot .no{position:absolute;left:20px;bottom:14px;font-size:22px;color:%s;opacity:.6;z-index:7}
</style></head><body><div class="shot">%s%s
%s%s
<div class="role">%s</div><div class="dur">%s</div><div class="no">#%d</div></div></body></html>"""
            % (THUMB_W, THUMB_H, bg, pos, txt_col, accent,
               txt_col, accent, txt_col, txt_col,
               layer_html, sil,
               ('<div class="tx">%s</div>' % text) if has_bigtext else "",
               '<div class="ul"></div>' if has_strong else "",
               role, dur_tx, s.get("i", 0)))


def _lum(hexcol):
    """背景亮度（0-255），决定示意图文字用深还是浅。"""
    h = (hexcol or "").strip()
    m = re.fullmatch(r"#?([0-9a-fA-F]{6})", h)
    if not m:
        return 20
    v = int(m.group(1), 16)
    return (v >> 16) * 0.299 + ((v >> 8) & 0xFF) * 0.587 + (v & 0xFF) * 0.114


def ensure_thumb(proj, i, bg="", accent=""):
    """确保第 i 镜的示意图存在且不旧于 storyboard.json；返回 png 路径。

    缓存：storyboard/thumbs/s{i:02d}.png；稿子一改（mtime 变了）自动重出。
    S6 试穿：传 bg/accent（挑色条候选）时用覆盖色渲染，缓存文件名带色标
    （s01_0e1a2fe5484d.png）——同一镜可以同时缓存 N 件配色衣服。"""
    doc = load(proj)
    if not doc:
        raise RuntimeError("项目里没有 storyboard.json")
    shot = next((x for x in doc.get("shots") or [] if x.get("i") == i), None)
    if shot is None:
        raise RuntimeError("分镜稿里没有第 %s 镜" % i)
    ov = ""
    if bg or accent:
        shot = dict(shot)                     # 浅拷贝，不动真值
        if bg:
            shot["bg"] = bg
        if accent:
            shot["accent"] = accent
        tag = re.sub(r"[^0-9a-fA-F]", "", (bg or "") + (accent or ""))[:12] or "ov"
        ov = "_" + tag
    d = _thumb_dir(proj)
    png = os.path.join(d, "s%02d%s.png" % (i, ov))
    src_mt = os.path.getmtime(path_for(proj))
    if os.path.isfile(png) and os.path.getmtime(png) >= src_mt:
        return png
    html_p = os.path.join(d, "s%02d.html" % i)
    with open(html_p, "w", encoding="utf-8") as f:
        f.write(thumb_html(proj, shot))
    uri = os.path.abspath(html_p).replace("\\", "/")
    cmd = ["node", os.path.join(ROOT, "engine", "snap_logo.js"),
           "file:///" + uri, png, "--selector", ".shot",
           "--wait", "400", "--w", str(THUMB_W), "--h", str(THUMB_H)]
    subprocess.run(cmd, cwd=ROOT, timeout=90,
                   capture_output=True)
    if not os.path.isfile(png):
        raise RuntimeError("示意图渲染失败（snap_logo 无输出）")
    return png
