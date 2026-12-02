# -*- coding: utf-8 -*-
"""choreography 编排层（S5，2026-11-30 他确认原型后开工）。

编排表 choreography.json 的引擎：任务书（给编排工 worker）、
校验闸（铁规则底线否决）、编译器（词号/拍号 → 绝对秒）。

原型定稿：01_方案/2026-11-30_编排表原型_choreography_v0.json（他判"可行"）。
三条铁规矩（原型定稿口径，写进表结构本身）：
1. 时间一律用【词号+拍号】表达，AI 禁手写绝对秒（"换算参考"仅供人看，
   编译期以 unified_timeline.json 真值重算）；
2. 每个动作必须答得出"讲哪句话、落在哪个字"——答不出=装饰=闸门否决
   （2026-11-29 频闪扫光事故的教训入表）；
3. 配方三来源如实标注（库卡/自造/组合），自造一律 trial 态待用户拍板。
"""
import json
import os
import re
import datetime

from ai import sfx as _sfx   # S8：SFX 类型清单与音效库（唯一来源，不复制定义）

TIMELINE_NAME = "unified_timeline.json"
CHOREO_NAME = "choreography.json"
RESOLVED_NAME = "choreography_resolved.json"

SFX_TYPES = tuple(sorted(_sfx.TYPES.keys()))

# 编译期容差：拍号指向的鼓点若在词窗外太远，记警告不否决（反拍/抢半拍是合法音乐形态）
WORD_WINDOW_SLACK = 0.40   # 词窗外的秒数余量（S2 字级精度 ±0.3s 容差内再放宽一档）
PEAK_WINDOW_SEC = 3.0      # 峰值密度检查窗：3 秒窗内 >2 个峰值 = 频闪复辟，否决
PEAK_MAX_IN_WINDOW = 2
# 重击类动效关键词（峰值判定；与六镜卡"已知坑"口径一致：白闪/震屏/砸=重击）
PEAK_WORDS = ("白闪", "震屏", "砸", "爆点", "HIT", "重击")

CHOREO_SCHEMA_DOC = """{
  "全局": {"画幅": "竖屏 9:16 或 横屏 16:9",
           "口播音轨": "文件名",
           "背景音乐": "文件名",
           "配色族": {"选中": "族名", "为什么选它": "一句语境理由", "备选": ["族名", ...]},
           "整片节奏自查": {"峰值数": N, "峰值落点": ["哪句的哪个字", ...],
                            "两峰间隔": "约几拍"}},
  "镜头": [
    {"序号": 1,
     "文案": "这一镜说哪句（从时间线句子原文复制）",
     "意图一句话": "为什么需要这一镜",
     "镜头形态": "真人小窗/组件全屏/真人全屏 等",
     "配方": {"卡名": "配方卡 id 或自造名",
              "来源": "库卡 / 自造 / 组合（写清基于哪些卡）",
              "若来源=自造": {"自造状态": "trial", "怎么做": "一段给 pagegen 的人话做法"},
              "若来源=组合": {"基于": ["卡id", "卡id"], "怎么变": "..."}},
     "动作": [
       {"讲哪句话": "引用文案里的词句",
        "落点词": {"句": 句号, "字": "落点字", "词号": [起始词号, 结束词号]},
        "落点鼓": {"类型": "kick|snare|hihat|beat", "拍号": N},
        "动效": "一段人话动效描述（不写秒数！）",
        "sfx": {"type": "kick|whoosh|tick|pop|ding|swipe|thud（清单内七选一，不配声就整个字段不写）",
                "db": -6, "为什么": "响在哪/为什么这里不响（BGM 鼓点同刻就写明不加第二声）"},
        "换算参考": "可选，帮你自查的换算结果（编译期不采用）"}],
     "时长": {"从": "词号 X 起点", "到": "词号 Y 尾（+N 拍余量）"},
     "衔接": "在哪切、怎么接（气口切镜要写明用了哪个静音区）",
     "铁规则自查": {"哪句话哪个字": "本镜主打动作的落点", "去掉这个动作信息少什么": "...",
                    "是否装饰": "否+一句理由"}}
  ],
  "编排依据存档": {"挑卡理由汇总": "...", "峰值分布": "...", "气口使用": "...",
                   "待用户拍板": ["..."]}
}"""


# ─────────────────────────── 时间线摘要（给编排工的任务书底料）───────────────────────────

def load_timeline(project):
    """读任务目录的统一时间线。没有 = 该走旧编排路径（返回 None）。"""
    p = os.path.join(project, TIMELINE_NAME)
    if not os.path.exists(p):
        return None
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def _punct_gaps(tl, min_gap=0.30):
    """气口清单：句子之间/句内相邻词之间 ≥min_gap 的静音区（切镜候选位）。"""
    gaps = []
    prev_end, prev_owner = None, None
    for w in tl.get("words") or []:
        if prev_end is not None and w["t0"] - prev_end >= min_gap:
            gaps.append({"from": round(prev_end, 3), "to": round(w["t0"], 3),
                         "在哪": "句%d 与 句%d 之间" % (prev_owner, w["si"])})
        prev_end, prev_owner = w["t1"], w["si"]
    return gaps


def timeline_digest(tl):
    """时间线 → 编排工任务书里的紧凑摘要（人话+可引用的号）。

    词号=words 数组下标（0 起）；拍号=hits[type] 数组下标（0 起）。
    编排工引用这两个号，编译期换算秒。"""
    out = []
    sents = tl.get("sentences") or []
    out.append("【句子（句号: [起-止] 原文）】")
    for i, s in enumerate(sents):
        out.append("句%d: [%.2f-%.2f] %s" % (i, s["t0"], s["t1"], s["text"]))
    words = tl.get("words") or []
    out.append("\n【词号表】词号=下标，引用时写 词号:[起,止]。逐条：")
    line, per = [], 0
    for i, w in enumerate(words):
        line.append("%d'%s'" % (i, w["text"]))
        per += 1
        if per >= 14:
            out.append("  " + " ".join(line))
            line, per = [], 0
    if line:
        out.append("  " + " ".join(line))
    b = tl.get("beats") or {}
    out.append("\n【音乐】bpm=%s 网格残差=%sms（%s）beat_interval=%ss"
               % (b.get("bpm"), b.get("residual_ms"),
                  "严格达标" if b.get("grid_pass") else "工程可用档",
                  b.get("beat_interval")))
    hits = tl.get("hits") or {}
    for typ in ("kick", "snare", "hihat"):
        ts = hits.get(typ) or []
        if not ts:
            continue
        out.append("【%s 拍号表】共 %d 个：%s"
                   % (typ, len(ts),
                      " ".join("%d@%.2f" % (i, t) for i, t in enumerate(ts[:80]))
                      + (" ..." if len(ts) > 80 else "")))
    gaps = _punct_gaps(tl)
    if gaps:
        out.append("\n【气口（静音区，切镜候选）】"
                   + "；".join("%g-%gs" % (g["from"], g["to"]) for g in gaps[:12]))
    secs = tl.get("sections") or []
    if secs:
        out.append("【BGM 能量段】"
                   + "；".join("s%d L%d" % (s["level"], i)
                               for i, s in enumerate(secs[:20])))
    return "\n".join(out)


# ─────────────────────────── 任务书 ───────────────────────────

def build_task(project, tl, policy=""):
    """编排工（arrange 岗 worker）的任务书：吃时间线+挑配方 → 交编排表 JSON。"""
    _sfx_menu = "\n   ".join("%s(%ss)：%s" % (k, v["dur"], v["use"])
                             for k, v in _sfx.library_manifest().items())
    return (
        "任务目录：%s\n\n"
        "【你的活】把口播时间线编排成分镜施工单（choreography.json）。"
        "你不是在拼零件，是在给每个字找动作：每句文案讲的时候画面该发生什么、"
        "落在哪个字上、踩哪声鼓。\n\n"
        "【第一手材料：统一时间线摘要】\n%s\n\n"
        "【配方库怎么用】\n"
        "1. 先 recipes_search 按每镜语义搜卡（如「对比砸条」「格子墙」「仪表盘」）；\n"
        "2. 相中就用卡名，标来源=库卡；用 recipes_read 看卡全文拿参数口径；\n"
        "3. 库里没有贴卡就自造：给卡名+怎么做，来源=自造、自造状态=trial"
        "（成片确认卡里用户会拍板）；也可以组合两卡变新（来源=组合）。\n\n"
        "【铁规则（闸门会机械校验，违反=整表打回）】\n"
        "1. 所有时间用 词号/拍号 表达，禁止写绝对秒（换算参考字段可以填但仅自查）；\n"
        "2. 每个动作必须填「讲哪句话」+「落点词.词号」+「落点鼓.拍号」，"
        "且铁规则自查三问都答得出——答不出=装饰=不许进表；\n"
        "3. 峰值稀疏：白闪/震屏/砸类重击，任意 3 秒窗内最多 2 个"
        "（2026-11-29 频闪扫光事故铁杠）；\n"
        "4. 切镜点放气口（静音区）里，不在说话中切；\n"
        "5. 配色族按本片语境选族并写一句为什么，备选列出（用户可在预览挑色换）；\n"
        "6. SFX 是动作的属性不是镜的属性：要配声的动作挂 sfx 结构化条目\n"
        "   {type, db, 为什么}，type 只准用清单 %s；时刻=这个动作自己的落点鼓\n"
        "   （不用另写时刻）；响器纪律：BGM 鼓点同刻不加第二声、垫底类 -12dB 上下、\n"
        "   主打类 -6dB 左右；不配声就不写字段。音效清单：\n   %s\n\n"
        "%s"
        "【输出格式】最后一条消息只交一个 JSON（无代码块、无解释），"
        "结构如下（键名照抄，值你来定）：\n%s"
    ) % (project, timeline_digest(tl),
         ("【用户要求】%s\n\n" % policy) if policy else "",
         "/".join(SFX_TYPES), _sfx_menu, CHOREO_SCHEMA_DOC)


# ─────────────────────────── 校验闸（铁规则底线否决）──────────────────────────

def _extract_json(text):
    t = (text or "").strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t, flags=re.S)
    m = re.search(r"\{.*\}", t, flags=re.S)
    if m:
        t = m.group(0)
    return json.loads(t)


def _peak_times(choreo, tl):
    """峰值时刻集合：重击类动作编译后的秒。"""
    hits = tl.get("hits") or {}
    times = []
    for shot in choreo.get("镜头") or []:
        for act in shot.get("动作") or []:
            eff = (act.get("动效") or "")
            if not any(k in eff for k in PEAK_WORDS):
                continue
            drum = act.get("落点鼓") or {}
            ts = hits.get(drum.get("类型") or "") or []
            i = drum.get("拍号")
            if isinstance(i, int) and 0 <= i < len(ts):
                times.append(ts[i])
    return sorted(times)


def validate(choreo, tl):
    """铁规则闸。返回 {ok, errors:[...], warnings:[...], stats:{...}}。

    errors 非空=整表打回（编排工修或回落旧路径）；warnings 只提示不拦。"""
    errors, warnings = [], []
    words = tl.get("words") or []
    sents = tl.get("sentences") or []
    hits = tl.get("hits") or {}
    shots = choreo.get("镜头") or []
    if not shots:
        return {"ok": False, "errors": ["镜头列表为空"], "warnings": [], "stats": {}}

    n_act = 0
    for sh in shots:
        sid = sh.get("序号")
        for ai, act in enumerate(sh.get("动作") or []):
            n_act += 1
            where = "镜%s动作%d" % (sid, ai + 1)
            # 铁规则 2：三要素齐 + 指称有效
            if not (act.get("讲哪句话") or "").strip():
                errors.append("%s 缺「讲哪句话」——答不出落点=装饰" % where)
            lw = act.get("落点词") or {}
            idxs = lw.get("词号")
            if not (isinstance(idxs, list) and len(idxs) == 2
                    and all(isinstance(x, int) for x in idxs)):
                errors.append("%s 缺/错「落点词.词号」——时间必须指词号不许写秒" % where)
            else:
                lo, hi = idxs
                if not (0 <= lo <= hi < len(words)):
                    errors.append("%s 词号 [%s,%s] 越界（共 %d 词）"
                                  % (where, lo, hi, len(words)))
                else:
                    # 词窗 vs 拍点距离（只警告：反拍/抢半拍是合法音乐形态）
                    drum = act.get("落点鼓") or {}
                    ts = hits.get(drum.get("类型") or "") or []
                    i = drum.get("拍号")
                    if isinstance(i, int) and 0 <= i < len(ts):
                        w0, w1 = words[lo]["t0"], words[hi]["t1"]
                        if not (w0 - WORD_WINDOW_SLACK <= ts[i] <= w1 + WORD_WINDOW_SLACK):
                            warnings.append(
                                "%s 拍点 %.2fs 离词窗 [%.2f-%.2f] 较远（>%.1fs）——"
                                "确认是不是有意的反拍"
                                % (where, ts[i], w0, w1, WORD_WINDOW_SLACK))
                    else:
                        errors.append("%s 「落点鼓」拍号无效（类型=%s 拍号=%s）"
                                      % (where, drum.get("类型"), i))
            selfcheck = act.get("铁规则自查") or {}
            if not (selfcheck.get("是否装饰") or "").strip():
                # 定稿原型的口径：铁规则自查挂在镜级，覆盖本镜全部动作
                shot_check = sh.get("铁规则自查") or {}
                if not (shot_check.get("是否装饰") or "").strip():
                    errors.append("%s 铁规则自查缺「是否装饰」" % where)
            # 铁规则 6（S8 2026-12-01）：动作级 SFX 结构化——时刻=动作落点鼓拍号
            # （复用上面已校验的落点鼓，不单独设时刻=杜绝对拍事故在声音上重演）
            sx = act.get("sfx")
            if isinstance(sx, dict):
                if sx.get("type") not in SFX_TYPES:
                    errors.append("%s sfx.type 必须是音效库清单内：%s（收到 %r）"
                                  % (where, "/".join(SFX_TYPES), sx.get("type")))
                db = sx.get("db", -6)
                if not isinstance(db, (int, float)) or not (-30 <= db <= 0):
                    errors.append("%s sfx.db 必须在 [-30, 0]（收到 %r）" % (where, db))
                if not (sx.get("为什么") or "").strip():
                    errors.append("%s sfx 缺「为什么」（响在哪/为什么这里不响，"
                                  "BGM 同刻不加第二声要写明）" % where)
            elif sx is not None:
                errors.append("%s sfx 必须是结构化对象（type/db/为什么），"
                              "不是大白话字符串" % where)
        # 配方来源标注
        rp = sh.get("配方") or {}
        src = (rp.get("来源") or "")
        if sh.get("SFX意图"):
            warnings.append("镜%s「SFX意图」是废弃字段(S8)：改写成动作级 sfx 结构化条目，"
                            "否则声音不会真的混进片里" % sid)
        if not src:
            errors.append("镜%s 配方缺「来源」（库卡/自造/组合三选一如实标）" % sid)
        elif "自造" in src:
            made = rp.get("若来源=自造") or {}
            # 自造状态允许写在嵌套键或配方顶层（原型两种写法都认）
            status = str(made.get("自造状态") or rp.get("自造状态") or "")
            if not status.strip().lower().startswith("trial"):
                errors.append("镜%s 自造配方必须标 trial（先用后入库，用户拍板才转正）" % sid)
    if n_act == 0:
        errors.append("全表没有一个动作——编排表不能是空壳")

    # 铁规则 3：峰值密度（频闪复辟防线）
    peaks = _peak_times(choreo, tl)
    for i in range(len(peaks)):
        win = [p for p in peaks if peaks[i] <= p < peaks[i] + PEAK_WINDOW_SEC]
        if len(win) > PEAK_MAX_IN_WINDOW:
            errors.append("峰值密度违规：%.2fs 起 %.1fs 窗内有 %d 个重击（上限 %d）"
                          % (peaks[i], PEAK_WINDOW_SEC, len(win), PEAK_MAX_IN_WINDOW))
            break
    dur = float((tl.get("meta") or {}).get("audio_duration") or 0)
    stats = {"镜头数": len(shots), "动作数": n_act, "峰值数": len(peaks),
             "片长秒": round(dur, 1),
             "峰值密度": (round(len(peaks) / dur, 2) if dur > 0 else None)}
    return {"ok": not errors, "errors": errors, "warnings": warnings, "stats": stats}


# ─────────────────────────── 编译器（词号/拍号 → 绝对秒）──────────────────────────

def compile_choreo(choreo, tl):
    """把词号/拍号解析成绝对秒，产出 choreography_resolved.json 的 dict。

    编排工写的「换算参考」一律弃用，以时间线真值重算——这是铁规则 1 的执行面。"""
    words = tl.get("words") or []
    hits = tl.get("hits") or {}
    out = {"schema": "choreography_resolved.v1",
           "generated_at": datetime.datetime.now().isoformat(timespec="seconds"),
           "全局": choreo.get("全局") or {},
           "归因": choreo.get("归因") or {},
           "shots": []}
    for sh in choreo.get("镜头") or []:
        rsh = {"no": sh.get("序号"), "text": sh.get("文案"),
               "intent": sh.get("意图一句话"), "form": sh.get("镜头形态"),
               "recipe": sh.get("配方"), "actions": [], "transition": sh.get("衔接")}
        if sh.get("SFX意图"):
            # S8 废弃口径：镜级「SFX意图」是纸面字段没人消费（断链病根），
            # 结构化 sfx 挂动作级。旧字段透传成提示，不再进 resolved 主数据。
            rsh["sfx_legacy_note"] = "镜级SFX意图已废弃(S8)，改动作级sfx：%s" % sh["SFX意图"]
        for act in sh.get("动作") or []:
            ra = dict(act)
            lw = act.get("落点词") or {}
            idxs = lw.get("词号") or [None, None]
            lo, hi = idxs[0], idxs[-1]
            ra["t_word"] = None
            if isinstance(lo, int) and isinstance(hi, int) and 0 <= lo <= hi < len(words):
                ra["t_word"] = {"start": words[lo]["t0"], "end": words[hi]["t1"]}
            drum = act.get("落点鼓") or {}
            ts = hits.get(drum.get("类型") or "") or []
            i = drum.get("拍号")
            ra["t_hit"] = ts[i] if (isinstance(i, int) and 0 <= i < len(ts)) else None
            ra.pop("换算参考", None)   # 编排工的手算一律弃用
            # S8：动作级 SFX 编译——时刻=动作 t_hit（同一拍号同一次换算，声画同源）
            sx = act.get("sfx")
            if isinstance(sx, dict) and sx.get("type") in SFX_TYPES:
                ra["sfx"] = {"type": sx["type"],
                             "t_hit": round(ra["t_hit"], 3) if ra["t_hit"] is not None else None,
                             "db": sx.get("db", -6),
                             "why": sx.get("为什么") or ""}
            else:
                ra.pop("sfx", None)    # 结构不对的留给闸门拒，编译不猜
            rsh["actions"].append(ra)
        # 镜头入出点：从动作落点推出，没有动作的镜退回句窗
        tses = [a["t_hit"] for a in rsh["actions"] if a.get("t_hit") is not None]
        tses += [a["t_word"]["start"] for a in rsh["actions"] if a.get("t_word")]
        tses += [a["t_word"]["end"] for a in rsh["actions"] if a.get("t_word")]
        rsh["t_in"] = min(tses) if tses else None
        rsh["t_out"] = max(tses) if tses else None
        out["shots"].append(rsh)
    # ★ 镜窗铺满全片（S7 验收实测教训 2026-11-30：镜窗=动作锚点极值时，
    #   镜与镜之间留出透明空底——12% 镜 5.96s 结束、8.6 倍镜 7.77s 才开场，
    #   中间 1.8s 观众看到的是"画面坏了"。实现页要逐秒有内容，镜窗必须
    #   首尾相接铺到片尾：后镜的 t_in 撑住前镜的 t_out，末镜撑到音频终点。）
    dur = ((tl.get("meta") or {}).get("audio_duration")
           or max((s.get("t1") or 0) for s in tl.get("sentences") or []) or 0)
    shots = out["shots"]
    for k, sh in enumerate(shots):
        nxt = shots[k + 1]["t_in"] if k + 1 < len(shots) else None
        if sh["t_in"] is None:
            sh["t_in"] = 0.0 if k == 0 else (shots[k - 1]["t_out"] or 0.0)
        if nxt is not None:
            if sh["t_out"] is None or sh["t_out"] < nxt:
                sh["t_out"] = nxt
        else:
            if dur and (sh["t_out"] is None or sh["t_out"] < dur):
                sh["t_out"] = dur
        if sh["t_out"] is not None and sh["t_out"] <= sh["t_in"]:
            sh["t_out"] = sh["t_in"] + 0.5     # 兜底：镜窗至少 0.5s
    out["audit"] = choreo.get("编排依据存档") or {}
    return out


# ─────────────────────────── 主入口 ───────────────────────────

def build_attribution(choreo_doc):
    """全片归因块（2026-12-02 P3，9.x 诊断表「归因记录 ❌缺」补完）：
    决策用了哪张卡/为何这样决策，代码从镜头级配方引用聚合——
    与镜头数据同源不靠模型自报（自报会漂，镜头数据是真值）。
    消费端：Curator 读 trace、复盘面板统计、归因测试自动化。"""
    agg = {}    # 卡名 → {来源, 镜号, 怎么用}
    for sh in choreo_doc.get("镜头") or []:
        rp = sh.get("配方") or {}
        name = str(rp.get("卡名") or "").strip()
        if not name:
            continue
        a = agg.setdefault(name, {"来源": str(rp.get("来源") or "未标注"),
                                  "镜号": [], "怎么用": []})
        a["镜号"].append(sh.get("序号"))
        how = str(rp.get("怎么做") or "").strip()
        if how and how not in a["怎么用"]:
            a["怎么用"].append(how)
    n_lib = sum(1 for a in agg.values() if "库" in a["来源"])
    n_self = sum(1 for a in agg.values() if "自造" in a["来源"])
    return {
        "说明": "本片决策归因（自动聚合自镜头级配方引用，落盘时生成）",
        "配方三来源统计": {"库卡": n_lib, "自造": n_self,
                           "组合/其他": max(0, len(agg) - n_lib - n_self)},
        "引用卡": [{"卡名": k, **v} for k, v in agg.items()],
        "生成时间": datetime.datetime.now().isoformat(timespec="seconds"),
    }


def finish(project, choreo_doc):
    """编排工交表后的收尾：校验 → 编译 → 双落盘。
    返回 {ok, errors/warnings/stats, resolved_path}；校验不过不落 resolved。"""
    tl = load_timeline(project)
    if tl is None:
        return {"ok": False, "errors": ["任务目录没有 unified_timeline.json"
                                        "（先跑声音层出统一时间线）"]}
    v = validate(choreo_doc, tl)
    result = {"ok": v["ok"], "errors": v["errors"], "warnings": v["warnings"],
              "stats": v["stats"]}
    # 归因记录（P3）：落盘前注入，代码聚合与镜头数据同源
    choreo_doc["归因"] = build_attribution(choreo_doc)
    with open(os.path.join(project, CHOREO_NAME), "w", encoding="utf-8") as f:
        json.dump(choreo_doc, f, ensure_ascii=False, indent=1)
    if v["ok"]:
        resolved = compile_choreo(choreo_doc, tl)
        rp = os.path.join(project, RESOLVED_NAME)
        with open(rp, "w", encoding="utf-8") as f:
            json.dump(resolved, f, ensure_ascii=False, indent=1)
        result["resolved_path"] = rp
    return result


def note_to_doc(note_text):
    """worker 的最终笔记（应含编排表 JSON）→ dict。解析失败返回 None。"""
    try:
        return _extract_json(note_text)
    except Exception:
        return None


if __name__ == "__main__":
    import sys
    if len(sys.argv) >= 2 and sys.argv[1] == "--check":
        proj = sys.argv[2] if len(sys.argv) > 2 else "."
        tl = load_timeline(proj)
        if tl is None:
            print("没有时间线:", os.path.join(proj, TIMELINE_NAME))
            sys.exit(1)
        print(timeline_digest(tl))
    else:
        print("用法: python -m ai.choreography --check <project_dir>")
