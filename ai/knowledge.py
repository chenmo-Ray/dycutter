"""库 → 提示词的桥。这是 2026-11-24 补的「孤岛」修复。

问题（用户原话）：「反拆和蒸馏以及规则库，在还没有正式测试，我就已经感觉有问题」
根因：三个库（零件库 parts / 风格库 styles / 文案规则库 script_lib）只有
增删改查和界面展示，**没有任何一步生成真正读它们**：
  - write_script 只吃 topic + corpus，规则库一条都不读
  - arrange 的形态只有写死的 full/pip/left/right 四个枚举，零件库不参与
  - 于是「拆完入库」= 存在那儿给人看，片子该多烂还是多烂

这里做两件事：
  1. 把库压成**短、准、可放进提示词**的摘要（省 token，不灌全文）
  2. 给写稿/编排提供「当前生效的那几条」——挂载(mounted)的才算生效

★ 只用库里真实存在的条目。读不到就返回空，让调用方明说「库里没有」，
  绝不编一条假规则塞进提示词。
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if os.path.join(ROOT, "workbench") not in sys.path:
    sys.path.insert(0, os.path.join(ROOT, "workbench"))

# 单条规则/零件描述在提示词里的最大字数。超了截断 —— 库会越攒越多，
# 全塞进去会把提示词撑爆，反而让模型丢掉真正重要的指令。
MAX_ITEM_CHARS = 120
MAX_ITEMS = 8

# 写作规则的 prompt 预算（2026-11-25 修孤岛之二）：蒸馏出的规则是五节结构的
# 完整方法论（6000-8000 字），原来压成 120 字塞给写稿模型——「开场直接亮交付」
# 「每 3 句一个数字」这种能执行的规则全被截没了。现在挂载规则按**全文**进 prompt，
# 但设总量预算防撑爆：单条 6000 字、全部 14000 字（约 9K token，写稿值得花）。
RULE_FULL_CHARS = 6000
RULE_TOTAL_CHARS = 20000   # 2026-11-27 规则库改融合簇后单条 4-6K，预算同步放宽（簇禁止截半截）


def _trim(s, n=MAX_ITEM_CHARS):
    s = " ".join(str(s or "").split())
    return s if len(s) <= n else s[: n - 1] + "…"


def _store():
    import store as S
    return S


# ═════════════════ 文案规则库 ═════════════════
def script_rules(mounted_only=True, limit=MAX_ITEMS):
    """取文案规则。mounted_only=True 只给「挂载」的（用户明确启用的）。

    为什么默认只给挂载的：规则库会越攒越多，全塞进提示词会互相冲突；
    挂载开关就是用户的「这条我现在要用」的表态，得尊重。
    """
    try:
        S = _store()
        items = (S.get_script_lib().get("items") or [])
    except Exception:
        return []
    if mounted_only:
        items = [x for x in items if x.get("mounted")]
    out = []
    for x in items[:limit]:
        rule = x.get("rule_file") or x.get("desc") or ""
        out.append({"id": x.get("id"), "name": x.get("name"),
                    "rule": _trim(rule), "niche": x.get("niche")})
    return out


def script_rules_prompt(selected_ids=None, limit=MAX_ITEMS):
    """拼成给写稿用的一段话，返回 (提示词块, 实际进全文的条数)。

    ★ 2026-11-27 他拍板：文案规则**废除挂载门槛**——规则怎么选是 AI 的事
      （总调度/写稿 worker 按本条视频的语境语义挑），用户只提需求。
    两路：
      - selected_ids 给了（总调度挑过）→ 只给这几条**全文**（预算照旧）。
      - 没给 → 全库**摘要菜单**（id=名：一句话，worker 知道有什么可挑）
        + 全文按预算装（**短的优先**，让尽量多条保有完整方法论）。
    没有可用规则返回 ("", 0)，调用方据此说明「库里没规则」。
    """
    try:
        S = _store()
        items = [x for x in (S.get_script_lib().get("items") or [])
                 if (x.get("rule_file") or x.get("desc"))]
    except Exception:
        return "", 0
    if not items:
        return "", 0
    # 2026-11-26 他拍板：规则库一切内容不预设、不框死 —— 库是兜底参考，
    # 不是硬约束；重点永远匹配当前这条视频的语境语义，用户对话要求优先。
    if selected_ids:
        pick = [x for x in items if x.get("id") in set(selected_ids)]
        head = ("\n## 写作规则（总调度按这条视频的用户需求+语境从文案规则库挑的，"
                "默认倾向照着写）")
        menu_lines = []
    else:
        pick = sorted(items, key=lambda x: len(x.get("rule_file") or x.get("desc") or ""))
        head = ("\n## 写作规则（文案规则库**无挂载门槛**：全文按预算装入了若干条，"
                "菜单列全库——按本条视频的语境语义自行取用，没有合适的就忽略）")
        menu_lines = ["", "**全库规则菜单**（id=名：一句话摘要，本轮未进全文的按摘要参考；"
                      "要哪条的完整方法论，下次让总调度用 write_script 的 rules 参数点名）："]
        for x in items:
            one = " ".join(str(x.get("desc") or "").split())[:80]
            menu_lines.append(f"- {x.get('id')}={x.get('name')}"
                              + (f"（{x.get('niche')}）：{one}" if one else ""))
    budget = RULE_TOTAL_CHARS
    lines = [head]
    used = 0
    for x in pick[:limit]:
        full = (x.get("rule_file") or x.get("desc") or "").strip()
        if not full:
            continue
        # 🔴 2026-11-27：规则库=融合簇后单条变大（4-6K），**禁止截半截**
        # （半截方法论比没有更坑）。装不下整条就跳过，菜单兜底。
        if len(full) > RULE_FULL_CHARS:
            if len(full) > budget:
                continue
            take = full
            cut = ""
        else:
            take = full[: min(RULE_FULL_CHARS, max(0, budget))]
            if len(take) < 50:
                break
            cut = "（超预算截断）" if len(take) < len(full) else ""
        budget -= len(take)
        used += 1
        lines.append(f"\n### 【{x.get('name')}】{cut}\n{take}")
        if budget <= 500:
            break
    if len(lines) == 1 and not menu_lines:
        return "", 0
    lines += menu_lines
    lines.append("上面这些是沉淀下来的写法偏好，默认倾向照着写；"
                 "当前视频的语境/语义更合适时可以自行调整；"
                 "用户在对话里明确提的要求，优先级高于这里任何一条。")
    return "\n".join(lines) + "\n", used


# ═════════════════ 风格库 ═════════════════
def _is_basic(it):
    """是不是内置基础模板（form json 带 _preset）。"""
    import json as _j
    for rel in (it.get("forms") or []):
        try:
            f = _j.load(open(rel if rel.startswith("/") or ":" in rel else rel,
                             encoding="utf-8"))
        except Exception:
            try:
                import os as _o
                f = _j.load(open(_o.path.join(_o.path.dirname(_o.path.dirname(
                    _o.path.abspath(__file__))), rel), encoding="utf-8"))
            except Exception:
                continue
        return bool(f.get("_preset"))
    return False


def active_style():
    """当前生效的风格：挂载中(mounted)的第一条。

    没有挂载时回落「内置基础模板」（2026-11-25 用户要求：模板是基础组件，
    新用户零投喂也得有皮）。这一条必须和 design/render.py 的 _load_style("auto")
    保持一致 —— 不一致就会出现「AI 按 A 套编排、成片按 B 套画」。
    """
    try:
        S = _store()
        items = (S.get_styles().get("items") or [])
    except Exception:
        return None
    on = [x for x in items if x.get("mounted")]
    if on:
        return on[0]
    basics = [x for x in items if _is_basic(x)]
    return basics[0] if basics else None


def _preset_tag(it):
    """这条风格的来历标签：基础模板 / 内置预设 / 学来。

    必须分清，不然清单里把「我照开源语法抄的三套」写成「学来的」，
    等于当着用户的面撒谎（用户 11-25 因为这事纠过一次）。
    """
    if it.get("is_template"):
        return "基础"
    import json as _j
    for rel in (it.get("forms") or []):
        fp = rel if os.path.isabs(rel) else os.path.join(ROOT, rel)
        try:
            f = _j.load(open(fp, encoding="utf-8"))
        except Exception:
            continue
        pre = str(f.get("_preset") or "")
        if pre.startswith("theme-"):
            return "基础"
        if pre:
            return "内置预设"
        return "学来"
    return "学来"


def styles_menu(limit=40):
    """库里可用的模板清单（含基础模板），给编排/对话用。

    2026-11-25 10:04 用户：GitHub 那批模板是「基础模板/基础组件」，
    要能被 AI 调到，不是挂着好看。所以这里把**全部**可出片的模板列出来，
    不只当前挂载那一条 —— 否则 AI 永远只会说「你现在这套」。
    """
    try:
        S = _store()
        items = (S.get_styles().get("items") or [])
    except Exception:
        return []
    out = []
    for x in items:
        if not (x.get("forms") or []):
            continue
        out.append({
            "id": x.get("id"), "name": x.get("name"),
            "kind": _preset_tag(x),
            "dark": x.get("dark"),
            "desc": _trim(x.get("desc"), 70),
        })
        if len(out) >= limit:
            break
    return out


def styles_prompt(limit=40):
    """可选模板清单（进编排 prompt）。空库返回空串，不给模型编造空间。"""
    menu = styles_menu(limit)
    if not menu:
        return ""
    cur = active_style() or {}
    lines = ["\n## 可用视觉模板（成片出片可指定，name 照抄）"]
    for m in menu:
        dk = "深色" if m["dark"] is True else ("浅色" if m["dark"] is False else "")
        mark = " ← 当前" if m["id"] == cur.get("id") else ""
        lines.append(f"- {m['name']}〔{m['kind']}{'·' + dk if dk else ''}〕{m['desc']}{mark}")
    lines.append("这份清单是备选池，不是限制：用户点了某套就按那套；"
                 "用户没点但当前视频语境明显更适合另一套、或用户在对话里要求换风格/改背景时，"
                 "可以自行指定（编排输出给 style 字段，值用清单里的 name，或 \"none\" 走中性版式）。")
    return "\n".join(lines) + "\n"


def style_prompt():
    st = active_style()
    if not st:
        return ""
    bits = [f"\n## 当前剪辑风格（用户挂载的「{st.get('name')}」——默认倾向，不是硬约束）"]
    if st.get("desc"):
        bits.append(f"- 风格定位：{_trim(st.get('desc'))}")
    if st.get("screen_type"):
        bits.append(f"- 屏幕类型：{st['screen_type']}")
    if st.get("parts"):
        bits.append(f"- 这套风格由这些零件组成：{', '.join(st['parts'][:10])}")
    if st.get("rules"):
        bits.append(f"- 附带规则 {len(st['rules'])} 条")
    # 2026-11-26 他拍板：不能框死。挂载风格 = 默认倾向；语境更合适可换，
    # 用户对话明确要求（换背景/统一风格等）时以用户为准（style 字段或 "none"）。
    bits.append("这是默认倾向：当前视频语境更适合别的形态时可以调整；"
                "用户在对话里明确要求换风格/改背景时，以用户要求为准"
                "（在编排输出的 style 字段里指定别的模板名或 \"none\"）。")
    return "\n".join(bits) + "\n"


# ═════════════════ 零件库 ═════════════════
def parts_catalog(limit=24):
    """零件清单。编排环节要按 id 引用，所以 id 和名字都必须给全。"""
    try:
        S = _store()
        items = (S.get_parts().get("items") or [])
    except Exception:
        return []
    out = []
    for x in items[:limit]:
        out.append({"id": x.get("id"), "kind": x.get("kind"),
                    "name": x.get("name"), "desc": _trim(x.get("desc"), 60)})
    return out


def part_usage_counts():
    """零件使用计数：扫所有任务的 cut.json（唯一真值=成片本身，零计数器）。
    供冷条目降权（2026-11-27）：从没被任何成片用过的零件在清单里排后面。
    ★ 只是排序倾向，不硬拦——守「库不框死」总口径（语境语义永远优先）。
    读不到就空 dict，绝不炸编排。"""
    out = {}
    import json as _json
    scan_dirs = []
    try:
        S = _store()
        for r in (S.get_tasks() or []):
            p = r.get("path") or ""
            if p and os.path.isdir(p):
                scan_dirs.append(p)
    except Exception:
        pass
    # 兜底：项目根本身的 cut.json（老任务默认落在 dycutter 根）
    scan_dirs.append(ROOT)
    seen = set()
    for d in scan_dirs:
        if d in seen:
            continue
        seen.add(d)
        try:
            cut = _json.load(open(os.path.join(d, "cut.json"), encoding="utf-8"))
        except Exception:
            continue
        ids = set()
        for s in (cut.get("segments") or []):
            ids.update(str(x) for x in (s.get("parts") or []))
        for pid in ids:
            out[pid] = out.get(pid, 0) + 1
    return out


def parts_prompt(limit=24):
    """零件清单。只给「按段生效」的零件，画幅级的不列 ——
    免得编排选了却看不见变化（那些走精剪台的图层开关）。
    2026-11-26 起并两路：正式零件（parts.json ∩ 渲染端可画）+ 试验件
    （trial_parts 通道，造完直接可渲染——他拍板「先用后入库」）。"""
    rend = rendered_part_ids() | trial_part_ids()
    cat = [p for p in parts_catalog(limit=999) if p["id"] in rend]
    try:
        S = _store()
        kinds = S.PART_KIND_CN
    except Exception:
        kinds = {}
    lines = ["\n## 零件库（散装+聚簇归类；编排时优先从这里按段引用）"]
    # 冷条目降权（2026-11-27）：按被成片用过次数排序，常用在前、冷条目在后。
    try:
        _usage = part_usage_counts()
    except Exception:
        _usage = {}
    listed = set()
    for k, cn in (kinds or {}).items():
        sub = [p for p in cat if p["kind"] == k]
        if not sub:
            continue
        sub.sort(key=lambda p: -_usage.get(p["id"], 0))   # 稳定排序：同频保持原序
        lines.append(f"**{cn}**：" + "；".join(f"{p['id']}={p['name']}" for p in sub))
        listed.update(p["id"] for p in sub)
    # 试验件：库里还没登记但已可渲染（先用后入库通道）
    trial = [t for t in _trial_items() if t["id"] in rend and t["id"] not in listed]
    trial.sort(key=lambda t: -_usage.get(t["id"], 0))
    if trial:
        lines.append("**试验件（已生效可直接引用；成片人工审核后才转正）**：" +
                     "；".join(f"{t['id']}={t['name']}" for t in trial))
        listed.update(t["id"] for t in trial)
    # PART_FX 里手写内置的（如 mt_chat_bubble）也要进清单，否则编排不认
    builtin = sorted(rend - listed)
    if builtin:
        lines.append("**内置零件**：" + "、".join(builtin))
        listed.update(builtin)
    # 2026-11-26 晚：明说规格卡的存在，堵住模型从别处记来的 pt_* id——
    # 库管理/组织工具输出里全是 pt_* 明细，模型见过就会引用，然后被校验剔除
    # →「静默不挂零件」。这里一句话讲清：清单外的 id 一律画不出来。
    _n_total = len(parts_catalog(limit=999))
    if _n_total > len(listed):
        lines.append(
            f"\n⚠ 注：零件库里另有 {_n_total - len(listed)} 条反拆**规格卡**（pt_* 开头），"
            "只有参数说明、没有可执行代码，渲染端画不出来——**禁止引用**。"
            "你要某个规格卡的语义效果，就调 convert_spec（传规格卡 id）现场把它转成试验件，"
            "转完立即生效可直接引用。")
    # 2026-11-26 他拍板：库不框死 + 先用后入库 —— 库里没有合适的就自己造
    lines.append(
        "\n每段的 parts 字段填 0~3 个 id（引用上面真实存在的 id，不许编不存在的 id）。"
        "\n清单排序=被成片用过次数（常用在前、从没用过的冷零件在后）——"
        "这只是倾向提示，**按语义优先**，冷零件语义合适照样选。"
        "\n挑的原则：按这一段的语义挑，不是每段都堆满——"
        "库里没有合适的就不填（纯版式直出），可以组合已有零件，也可以不拘泥库里预设的用法。"
        "\n**库里没有语义合适的组件、或现有组件表达不了这段画面时：不要硬凑，"
        "先调 design_part 造一个试验件（造完立即生效可直接引用），再回来编排。**"
        "成片出来人工审核，效果好用户点头你再 promote_part 转正入库。"
        "\n- 开场/卖点/收尾 → 给强调类（mt_number_roll / mt_highlight_line）"
        "\n- 纯背景陈述 → 给版式类（ly_portrait_pip）"
        "\n- 段与段之间要大跨 → mt_transition_wipe；关键画面多停 → mt_hold_long"
        "\n- 版式类零件会覆盖 form：选了 ly_portrait_pip 就是左下小窗，不会再是全屏")
    return "\n".join(lines) + "\n", set(listed)


def known_part_ids():
    return set(p["id"] for p in parts_catalog(limit=999))


def _trial_items():
    """试验件注册表（2026-11-26 先用后入库通道）。读不到就当空，绝不因它炸掉编排。"""
    try:
        from workbench import trial_parts as TP
        return TP.items()
    except Exception:
        return []


def trial_part_ids():
    """当前渲染端生效的试验件 id（trial + official）。"""
    try:
        from workbench import trial_parts as TP
        return TP.active_ids()
    except Exception:
        return set()


# ═════════════════ 渲染端能不能画出这个零件 ═════════════════
# ★ 唯一真值是 scene.js 里的 PART_FX 表 —— 这里**不重复抄一份**。
#   以前最容易犯的错就是「编排选了、渲染不认」：库里登记了 12 个零件，
#   但只有一半在前端有实现，用户选了没变化，比不选更糟。
#   所以每次校验都从 scene.js 现读，前端一改这里自动跟上。
def rendered_part_ids():
    """从 scene.js 的 PART_FX 表读「渲染端真能画出来」的零件 id。

    ★ 标了 global 的**不算**：那是画幅级开关（字幕层/HUD/背景网格），
      由精剪台的图层勾选框控制，不存在「某一段用它」。编排选了也没效果。
    """
    import re
    try:
        js = open(os.path.join(ROOT, "workbench", "web", "scene.js"),
                  encoding="utf-8").read()
    except Exception:
        return set()
    m = re.search(r"const PART_FX\s*=\s*\{(.*?)\n\};", js, re.S)
    if not m:
        return set()
    body = m.group(1)
    out = set()
    # 按「key: { ... }」逐块切，块里带 global 的跳过。
    # ★ key 兼容带引号/不带引号（2026-11-26 实锤：PART_FX 的 key 全带引号，
    #   旧正则只认裸 key → 解析恒为空集 → 所有零件被编排层剔成 0，
    #   这就是「风格装了一堆零件、编排出来 parts_used:0」的真正根因）。
    for mm in re.finditer(r'^\s*(?:"([a-zA-Z0-9_]+)"|([a-zA-Z][a-zA-Z0-9_]*))\s*:\s*\{(.*?)\},?\s*$',
                          body, re.M):
        key = mm.group(1) or mm.group(2)
        if "global: true" in mm.group(3):
            continue
        out.add(key)
    return out


def global_part_ids():
    """画幅级零件（字幕层/HUD/背景）。界面上归图层开关，不归某一段。"""
    import re
    try:
        js = open(os.path.join(ROOT, "workbench", "web", "scene.js"),
                  encoding="utf-8").read()
    except Exception:
        return set()
    m = re.search(r"const PART_FX\s*=\s*\{(.*?)\n\};", js, re.S)
    if not m:
        return set()
    out = set()
    for mm in re.finditer(r'^\s*(?:"([a-zA-Z0-9_]+)"|([a-zA-Z][a-zA-Z0-9_]*))\s*:\s*\{(.*?)\},?\s*$',
                          m.group(1), re.M):
        if "global: true" in mm.group(3):
            out.add(mm.group(1) or mm.group(2))
    return out


def unrealizable_parts(part_ids):
    """返回「库里登记了、但渲染端画不出来」的零件 id。

    编排后必须过一遍：这类零件被选中，用户看到的结果是「选了但没变化」。
    """
    ok = rendered_part_ids()
    return [p for p in (part_ids or []) if p not in ok]


def all_known_part_ids():
    """库里登记的 + 渲染端实现的，两个集合都算「合法 id」——
    库里没有但渲染能画的，允许用（临时用现成效果，不必先入库）。"""
    return set(p["id"] for p in parts_catalog(limit=999)) | rendered_part_ids()


# 零件 → 它要求的版式（只有版式类零件有）。编排写完 parts 后要用它校正 form，
# 否则会出现「选了 ly_portrait_pip 但 form 还是 full」——选了没变化，等于假的。
PART_FORM = {
    "ly_portrait_full": "full",
    "ly_portrait_pip": "pip",
}


def part_form(part_id):
    """这个零件要求哪个版式。非版式零件返回空串。"""
    return PART_FORM.get(part_id, "")


def digest():
    """给总调度看的一行式摘要（build_system 用）。

    2026-11-26 晚修正：以前 parts=parts_catalog() 默认 limit=24 的截断值，
    总调度把它当成「可渲染 24 个」——两重假话（数量截断 + 可渲染性全错）。
    现在分三个数：parts_total=库条目真数；parts_renderable=渲染端真可画的
    （PART_FX 静态 + 试验件，唯一真值口径与编排 prompt 一致）。
    """
    rules = script_rules()
    cat = parts_catalog(limit=999)
    st = active_style()
    rend = rendered_part_ids() | trial_part_ids()
    return {
        "rules_mounted": len(rules),
        "rules_total": len(script_rules(mounted_only=False)),
        "parts": len(cat),
        "parts_total": len(cat),
        "parts_renderable": len([p for p in cat if p["id"] in rend])
                             + len([t for t in _trial_items() if t["id"] in rend]),
        "style": (st or {}).get("name") or "",
        "style_parts": len((st or {}).get("parts") or []),
    }
