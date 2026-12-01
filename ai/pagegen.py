# -*- coding: utf-8 -*-
"""S7 实现工（pagegen）：编排表 → 逐镜实现页（2026-11-30 立岗）。

链条位置：S5 编排工交表 → 铁规则闸 → 编译 choreography_resolved.json
（词号/拍号 → 绝对秒）→ **本岗**：拿着编译后的施工单 + 配方卡全文 +
全片配色，给每一镜单独写一个 HTML 动效页 → shot_manifest.json。
渲染器（design/render.py）检测到 manifest 就逐镜装页面，没有就回落
scene.js 通用版式（A3 保险丝：实现工崩了链路不断，画质回 S6 前水平）。

★ 时间契约（对拍事故的病根闸门，S1 之前"画面跟音乐对不上"的教训）：
  帧渲染器对每帧调 window.__seek(T)，T = 全片绝对秒（engine/render_frames.js）；
  页面必须实现 __seek + 置 window.__READY__。任务书里给实现工的每个
  动作秒数都来自编译真值，产出后机械校验：页面里出现的动画时刻值
  必须能在该镜的锚点集合里找到（容差 ±0.05s）——锚不上的时刻=装饰。

★ 层栈口径（2026-11-30 23:05 他纠偏，写进方案 9.3 S7 修正案）：
  "四层"是 2026-11-23 目测田一丁的经验值，不是铁律。层数按内容需求 +
  AI 判断动态定：
  - person_mode 三态：matte=纯色/绿幕底人像（抠像+背景层+组件层，可能更多）/
    raw=复杂实景底人像（不抠像，人像整层直用，组件走 over 或留白）/
    none=纯组件镜（无真人）；
  - 竖屏以人像为主 → 层少；横屏重演示 → 组件层多；
  - 字在人后（under）/ 蒙版大字压人（over）是**版式选项**，每镜自己定。
"""
import hashlib
import json
import os
import re
import time

CHOREO_RESOLVED = "choreography_resolved.json"
MANIFEST_NAME = "shot_manifest.json"
PAGES_DIR = "pages"
ANCHOR_TOL = 0.05          # 锚点容差（秒）
TIME_MAX_LEN = 2.0         # 页面里 ≤2.0s 的数值当"时长"放行，>2.0s 必须锚上

SEED_NOTE = "workbench/web/pages/_target2/shot_01_mix.html"

# 最小 __seek 骨架（结构性参考：不抄内容，只抄契约）
SKELETON = """<!DOCTYPE html><html><head><meta charset="utf-8"><style>
  html,body{margin:0;width:1920px;height:1080px;overflow:hidden}
  /* over 层页面必须 body{background:transparent}，under 层 bg 层自己铺底 */
  /* 分层契约（S10.5）：三个层容器固定结构，内容画进对应层 */
  #stage .layer{position:absolute;inset:0}
</style></head><body>
<div id="stage">
  <div class="layer" data-layer="bg"></div>    <!-- 底色+背景装饰，必须自带不透明底色 -->
  <div class="layer" data-layer="main"></div>  <!-- 内容组件：卡片/数字/图表/条 -->
  <div class="layer" data-layer="text"></div>  <!-- 文案大字（分层导出走剪映真文本轨） -->
</div>
<script>
/* 契约：T=全片绝对秒。所有动画状态都写成 T 的函数（确定性 seek，
   不用 CSS animation 墙钟——墙钟对不上帧）。 */
window.__READY__ = false;
function seek(T){
  // 例：T>=2.287 时让数字砸下（2.287 来自编译真值，不许手抄近似值）
}
window.__layers = function(map){
  // 分层导出契约（S10.5）：map={bg:0|1,main:0|1,text:0|1}，
  // 只切层容器 visibility，不碰层内动画。正常渲染不调它（全可见）。
  document.querySelectorAll('[data-layer]').forEach(function(el){
    var k = el.getAttribute('data-layer');
    if (k in map) el.style.visibility = map[k] ? 'visible' : 'hidden';
  });
};
window.__seek = seek;
window.__motionRanges = function(){ return [[0.0, 8.0, 'continuous']]; };
seek(0);            // 预热首帧
window.__READY__ = true;
</script></body></html>"""


# ─────────────────────────── 读入 ───────────────────────────

def load_resolved(project):
    try:
        with open(os.path.join(project, CHOREO_RESOLVED), encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def _anchors(shot):
    """该镜的合法时刻集合：动作秒真值 + 镜窗边界。"""
    vals = []
    for a in shot.get("actions") or []:
        if a.get("t_hit") is not None:
            vals.append(round(a["t_hit"], 3))
        tw = a.get("t_word") or {}
        if tw.get("start") is not None:
            vals.append(round(tw["start"], 3))
        if tw.get("end") is not None:
            vals.append(round(tw["end"], 3))
    if shot.get("t_in") is not None:
        vals.append(round(shot["t_in"], 3))
    if shot.get("t_out") is not None:
        vals.append(round(shot["t_out"], 3))
    return sorted(set(vals))


def _palette(project):
    try:
        with open(os.path.join(project, "storyboard.json"), encoding="utf-8") as f:
            pal = (json.load(f).get("palette") or {})
        if pal.get("bg") and pal.get("accent"):
            return {"bg": pal["bg"], "accent": pal["accent"],
                    "note": pal.get("note", "")}
    except Exception:
        pass
    return None


def _shot_window(shot, total):
    t_in = shot.get("t_in")
    t_out = shot.get("t_out")
    if t_in is None or t_out is None or t_out <= t_in:
        # 无动作镜：前后镜边界或整片兜底
        t_in = 0.0 if t_in is None else t_in
        t_out = total if (t_out is None or t_out <= t_in) else t_out
    return round(t_in, 3), round(t_out, 3)


# ─────────────────────────── 任务书 ───────────────────────────

def build_task(project, resolved):
    """实现工任务书：编译施工单 + 配色 + 层栈口径 + 时间契约 + 产出要求。"""
    shots = resolved.get("shots") or []
    g = resolved.get("全局") or {}
    total = 0.0
    for sh in shots:
        _, t_out = _shot_window(sh, 0)
        total = max(total, t_out)
    if not total:
        total = float(g.get("片长秒") or 0)
    pal = _palette(project) or {"bg": "#101014", "accent": "#f2653b", "note": "无 storyboard 配色，按语境自定"}
    lines = [
        "你是落剪生产线的**实现工**。编排工的施工单已编译成绝对秒（真值），",
        "你给每一镜写一个自包含 HTML 动效页（pages/shot_NN.html），",
        "并交一份 shot_manifest.json 清单。用户不在场，缺材料写进笔记。",
        "",
        "## 时间契约（铁律，违反=打回）",
        "- 页面实现 window.__seek(T)，T=全片绝对秒；置 window.__READY__=true。",
        "- 任务书给你的每个动作秒数是**唯一时间源**——你的动画全部锚在它们上。",
        "- manifest 每页写 anchors:[...]（本页用到的时刻）；页面里 >%.1fs 的数值" % TIME_MAX_LEN,
        "  必须能在锚点集合（±%.2fs）里找到，锚不上=装饰=打回。" % ANCHOR_TOL,
        "- ≤%.1fs 的数值当动画时长放行。" % TIME_MAX_LEN,
        "- 禁 CSS 墙钟动画（animation/duration 驱动关键帧）——对不上帧。",
        "",
        "## 分层契约（S10.5：分层导出剪映的根基，违反=打回）",
        "- 每页顶层 DOM 固定三个层容器（见骨架）：",
        "  data-layer=\"bg\"＝底色+背景装饰（渐变/网格/光斑），**必须自带",
        "  不透明底色**（body 或 bg 容器写 background:#…）；",
        "  data-layer=\"main\"＝内容组件（卡片/数字/图表/条）；",
        "  data-layer=\"text\"＝**文案大字**——任务书每镜\"文案\"行就是它的",
        "  内容，禁止把文案画进 main/bg 层（分层导出时文字走剪映真文本轨）。",
        "- 页面实现 window.__layers(map)：只切三个层容器的 visibility，",
        "  不碰层内动画。正常渲染不调它（全可见），行为与从前一致。",
        "",
        "## 层栈口径（2026-11-30 他拍板：层数按内容动态定，没有死数）",
        "- 每镜 person_mode：matte=纯色/绿幕底人像（抠像，组件可铺满背景层）/",
        "  raw=复杂实景底人像（**不抠像**，人像整层，组件走 over 或边缘留白）/",
        "  none=纯组件镜。",
        "- 竖屏人像为主 → 层少；横屏重演示 → 组件层多。manifest 的",
        "  layer_stack 数组如实声明本镜层构成（如 bg/person/page/hud）。",
        "- slot：under=人后（字在人后版式）/ over=人前蒙版型（大字压人）。",
        "  **这是版式选项不是规矩**，每镜按语境自己定；无人的镜一律 under。",
        "- over 层页面 body 必须 background:transparent（不挡人）。",
        "- ★ 无真人素材=纯组件镜（person_mode=none）：画面用组件铺满，",
        "  **禁止画\"素材缺失/占位框\"**——缺素材不是观众的语义，空白区",
        "  一律 LLM 写组件填（2026-11-26 他拍板的素材自给口径）。",
        "",
        "## 全片配色（一套配色铁律：所有镜只用这套）",
        "bg=%s  accent=%s  （%s）" % (pal["bg"], pal["accent"], pal.get("note") or "—"),
        "",
        "## 编译施工单（每镜，秒数=编译真值）",
    ]
    for sh in shots:
        t_in, t_out = _shot_window(sh, total)
        lines.append("### 第 %s 镜  %.3fs → %.3fs" % (sh.get("no"), t_in, t_out))
        lines.append("- 文案：%s" % sh.get("text"))
        if sh.get("intent"):
            lines.append("- 意图：%s" % sh["intent"])
        lines.append("- 镜头形态：%s" % (sh.get("form") or "自定"))
        acts = sh.get("actions") or []
        if acts:
            lines.append("- 动作（秒=真值）：")
            for a in acts:
                tw = a.get("t_word") or {}
                seg = []
                if a.get("t_hit") is not None:
                    seg.append("t_hit=%.3f" % a["t_hit"])
                if tw.get("start") is not None:
                    seg.append("词窗 %.3f-%.3f" % (tw["start"], tw.get("end") or tw["start"]))
                lines.append("  · %s → %s%s" % (
                    a.get("讲哪句话") or a.get("says") or "—",
                    " ".join(seg) or "无编译落点（按镜窗自锚）",
                    "  【峰值】" if a.get("peak") else ""))
        else:
            lines.append("- （本镜无动作，按镜窗做持续动效）")
        if sh.get("recipe"):
            lines.append("- 编排工配方：%s（细节用 recipes_read 查卡全文）" % sh["recipe"])
        lines.append("- 合法锚点集合：%s" % _anchors(sh))
    lines += [
        "",
        "## 页面写法契约（结构性参考，不抄内容）",
        "```html", SKELETON, "```",
        "完整可运行参考实现：%s（seek(T) 确定性写法）" % SEED_NOTE,
        "",
        "## 产出：最终笔记里交一个裸 JSON（无代码块）",
        "**轮数纪律（步数有限，实测教训）**：查配方卡 ≤2 轮且一轮批量调",
        "（search+read 并发），其余轮数全部用来 page_write（一页一轮），",
        "写完立刻交 manifest 收工——不许把步数耗在反复查卡上。",
        '{"shots":[{"no":1,"person_mode":"none|matte|raw","layer_stack":["bg","page"],',
        '  "pages":[{"file":"shot_01.html","slot":"under","t0":<镜窗起点>,',
        '            "t1":<镜窗终点>,"anchors":[<本页用到的绝对秒>],',
        '            "recipe":"库卡id|trial:id|自造","notes":"一句话"}]}]}',
        "- 每镜**必须**有页（实现工=逐镜实现，没有\"这镜不用做\"）。",
        "- file 放 pages/ 目录下（写文件名即可）；t0/t1 用镜窗真值。",
        "- 配方来源如实标注：库卡=卡 id、自造/变体=trial 前缀。",
    ]
    return "\n".join(lines)


# ─────────────────────────── 解析与闸门 ───────────────────────────

def note_to_manifest(note_text):
    """worker 笔记 → manifest dict（裸 JSON）。"""
    try:
        from ai.choreography import _extract_json
        return _extract_json(note_text)
    except Exception:
        return None


_TIME_RE = re.compile(r"(\d+\.\d{1,3})s")


def lint(doc, resolved, project):
    """机械校验。返回 {ok, errors, warnings, stats}。"""
    errors, warnings = [], []
    shots_res = resolved.get("shots") or []
    if not isinstance(doc, dict) or not isinstance(doc.get("shots"), list):
        return {"ok": False, "errors": ["manifest 必须是 {\"shots\":[...]}"],
                "warnings": warnings, "stats": {}}
    total = 0.0
    for sh in shots_res:
        _, t_out = _shot_window(sh, 0)
        total = max(total, t_out)
    by_no = {sh.get("no"): sh for sh in shots_res}
    seen, npages = set(), 0
    for ms in doc.get("shots") or []:
        no = ms.get("no")
        res = by_no.get(no)
        if res is None:
            errors.append("镜 %s 不在编排表里（no 要对齐编排表）" % no)
            continue
        seen.add(no)
        pm = ms.get("person_mode") or "none"
        if pm not in ("matte", "raw", "none"):
            errors.append("镜 %s person_mode=%s 不合法（matte/raw/none）" % (no, pm))
        ls = ms.get("layer_stack")
        if ls is not None and (not isinstance(ls, list) or not ls):
            errors.append("镜 %s layer_stack 必须是非空数组（层栈如实声明）" % no)
        t_in, t_out = _shot_window(res, total)
        anchors = _anchors(res)
        pages = ms.get("pages") or []
        if not pages:
            errors.append("镜 %s 没有页——实现工=逐镜实现" % no)
            continue
        has_under = any(p.get("slot") != "over" for p in pages)
        if not has_under:
            errors.append("镜 %s 只有 over 页：under 层缺失（over 只做蒙版型，"
                          "底还是要有页）" % no)
        for p in pages:
            npages += 1
            fname = p.get("file") or ""
            fp = os.path.join(project, PAGES_DIR, fname)
            if not os.path.abspath(fp).startswith(os.path.abspath(os.path.join(project, PAGES_DIR))):
                errors.append("镜 %s 页面路径越界：%s" % (no, fname))
                continue
            if not os.path.isfile(fp):
                errors.append("镜 %s 页面不存在：%s" % (no, fname))
                continue
            if os.path.getsize(fp) < 200:
                errors.append("镜 %s 页面 %s 太小（<200B），不像完整页" % (no, fname))
            slot = p.get("slot") or "under"
            if slot not in ("under", "over"):
                errors.append("镜 %s 页 %s slot=%s 不合法" % (no, fname, slot))
            t0, t1 = p.get("t0"), p.get("t1")
            if not (isinstance(t0, (int, float)) and isinstance(t1, (int, float)) and t1 > t0):
                errors.append("镜 %s 页 %s t0/t1 不是合法区间" % (no, fname))
            else:
                if t0 < t_in - ANCHOR_TOL or t1 > t_out + ANCHOR_TOL:
                    errors.append("镜 %s 页 %s 区间 %.2f-%.2f 超出镜窗 %.2f-%.2f"
                                  % (no, fname, t0, t1, t_in, t_out))
            # 锚点：manifest 申报的必须能锚上
            page_anchors = p.get("anchors") or []
            if not isinstance(page_anchors, list) or not page_anchors:
                errors.append("镜 %s 页 %s 没报 anchors（本页用到的绝对秒）" % (no, fname))
            else:
                for v in page_anchors:
                    if not any(abs(v - a) <= ANCHOR_TOL for a in anchors):
                        errors.append("镜 %s 页 %s 锚点 %.3fs 锚不上（合法集合 %s）"
                                      % (no, fname, v, anchors))
            # 页面正文扫描：>2.0s 的时刻值必须锚上（时长放行）
            try:
                with open(fp, encoding="utf-8") as f:
                    body = f.read()
            except Exception:
                body = ""
            if "__seek" not in body:
                errors.append("镜 %s 页 %s 没实现 window.__seek（时间契约）" % no)
            if "__READY__" not in body:
                errors.append("镜 %s 页 %s 没置 __READY__" % no)
            # 分层契约（S10.5）：三容器 + __layers 钩子
            layers_found = set(re.findall(r'data-layer\s*=\s*["\']?(\w+)', body))
            if "bg" not in layers_found:
                errors.append('镜 %s 页 %s 缺 data-layer="bg" 层容器（分层契约）' % (no, fname))
            if "main" not in layers_found:
                errors.append('镜 %s 页 %s 缺 data-layer="main" 层容器（分层契约）' % (no, fname))
            if not re.search(r'window\.__layers\s*=', body):
                errors.append("镜 %s 页 %s 没实现 window.__layers（分层契约）" % (no, fname))
            shot_text = (res.get("text") or res.get("line") or "").strip()
            if shot_text and "text" not in layers_found:
                errors.append('镜 %s 页 %s 缺 data-layer="text" 层容器：'
                              "文案大字必须放 text 层（分层导出走剪映真文本轨）"
                              % (no, fname))
            if "animation:" in body.replace("animation-", "") and slot == "under" \
                    and "@keyframes" in body:
                warnings.append("镜 %s 页 %s 用了 @keyframes 墙钟动画——对不上帧，"
                                "改 seek(T) 驱动" % (no, fname))
            for m in _TIME_RE.finditer(body):
                v = float(m.group(1))
                if v > TIME_MAX_LEN and not any(abs(v - a) <= ANCHOR_TOL for a in anchors):
                    errors.append("镜 %s 页 %s 时刻 %.3fs 锚不上（>%.1fs 数值必须"
                                  "来自编译真值；合法集合 %s）" % (no, fname, v, TIME_MAX_LEN, anchors[:6]))
    missing = [sh.get("no") for sh in shots_res if sh.get("no") not in seen]
    if missing:
        errors.append("编排表里这些镜没有实现页：%s" % missing)
    stats = {"镜数": len(shots_res), "页数": npages,
             "覆盖": "%d/%d" % (len(seen), len(shots_res))}
    return {"ok": not errors, "errors": errors, "warnings": warnings, "stats": stats}


def finish(project, doc):
    """实现工交清单后的收尾：lint → 落 manifest + 折算桥接 cut.json。"""
    resolved = load_resolved(project)
    if resolved is None:
        return {"ok": False, "errors": ["任务目录没有 choreography_resolved.json"
                                        "（先跑编排层）"]}
    v = lint(doc, resolved, project)
    result = dict(v)
    if not v["ok"]:
        return result
    # 归一：file 相对 pages/、数值取整到 3 位
    total = 0.0
    for sh in resolved.get("shots") or []:
        _, t_out = _shot_window(sh, 0)
        total = max(total, t_out)
    norm = {"schema": "shot_manifest.v1", "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "resolved_sig": _sig(resolved), "全局": resolved.get("全局") or {}, "shots": []}
    by_no = {sh.get("no"): sh for sh in resolved.get("shots") or []}
    for ms in doc.get("shots") or []:
        nms = {"no": ms.get("no"), "person_mode": ms.get("person_mode") or "none",
               "layer_stack": ms.get("layer_stack") or ["bg", "page"], "pages": []}
        # ★ 单 under 页自动扩满镜窗（镜窗铺满全片的执行面）：镜的
        #   唯一底页就该覆盖整个镜窗，不让透明补位出现在观众眼前。
        res = by_no.get(ms.get("no"))
        w_in, w_out = _shot_window(res, 0) if res else (None, None)
        unders = [p for p in ms.get("pages") or [] if (p.get("slot") or "under") != "over"]
        for p in ms.get("pages") or []:
            t0, t1 = p["t0"], p["t1"]
            if (p.get("slot") or "under") != "over" and len(unders) == 1 \
                    and w_in is not None:
                t0, t1 = w_in, w_out
            nms["pages"].append({"file": p.get("file"),
                                 "slot": p.get("slot") or "under",
                                 "t0": round(t0, 3), "t1": round(t1, 3),
                                 "anchors": p.get("anchors") or [],
                                 "recipe": p.get("recipe") or "", "notes": p.get("notes") or ""})
        norm["shots"].append(nms)
    with open(os.path.join(project, MANIFEST_NAME), "w", encoding="utf-8") as f:
        json.dump(norm, f, ensure_ascii=False, indent=1)
    result["manifest_path"] = os.path.join(project, MANIFEST_NAME)
    # 桥接：编排模式没有 cut.json，合成器认的是它——折算最小段表。
    result["bridge_cut"] = bridge_cut(project, resolved, norm)
    return result


def _sig(resolved):
    return hashlib.sha1(json.dumps(resolved, sort_keys=True, ensure_ascii=False)
                        .encode("utf-8")).hexdigest()[:10]


def bridge_cut(project, resolved, manifest):
    """把 resolved 折算成合成器最小 cut.json（段=镜窗）。

    只在**没有**真 cut.json 时落盘；已有且非本桥产出（无 _source 标记）
    的绝不覆盖——那是素材剪辑件真值。person_mode=raw 的镜补 matte:false。
    """
    cut_path = os.path.join(project, "cut.json")
    if os.path.exists(cut_path):
        try:
            with open(cut_path, encoding="utf-8") as f:
                old = json.load(f)
            if old.get("_source") != "choreography":
                return {"written": False, "why": "已有真 cut.json，不覆盖"}
            cut = old
        except Exception:
            cut = {"_source": "choreography", "segments": [], "total": 0}
    else:
        cut = {"_source": "choreography", "segments": [], "total": 0}
    pm = {s.get("no"): (s.get("person_mode") or "none") for s in manifest.get("shots") or []}
    total = 0.0
    segs = []
    sfx_events = []          # S8：编译后的 SFX 事件，混音链只吃 cut.json（接口面窄）
    for sh in resolved.get("shots") or []:
        t_in, t_out = _shot_window(sh, total)
        for a in sh.get("actions") or []:
            sx = a.get("sfx")
            if sx and sx.get("t_hit") is not None:
                sfx_events.append({"type": sx["type"], "t": sx["t_hit"],
                                   "db": sx.get("db", -6), "why": sx.get("why") or ""})
        segs.append({"i": sh.get("no"), "cut_in": t_in, "cut_out": t_out,
                     "text": sh.get("text"), "form": sh.get("form") or "",
                     "has_person": pm.get(sh.get("no")) in ("matte", "raw"),
                     "matte": pm.get(sh.get("no")) == "matte",
                     "shot": "talking" if pm.get(sh.get("no")) in ("matte", "raw") else "none"})
        total = max(total, t_out)
    cut["segments"] = segs
    cut["sfx_events"] = sfx_events
    cut["total"] = round(total, 3)
    with open(cut_path, "w", encoding="utf-8") as f:
        json.dump(cut, f, ensure_ascii=False, indent=1)
    return {"written": True, "segments": len(segs), "total": cut["total"]}


def manifest_fresh(project):
    """manifest 在场且对应当前 resolved（sig 一致）→ True。"""
    try:
        with open(os.path.join(project, MANIFEST_NAME), encoding="utf-8") as f:
            m = json.load(f)
        return m.get("resolved_sig") == _sig(load_resolved(project) or {})
    except Exception:
        return False


if __name__ == "__main__":
    import sys
    if len(sys.argv) >= 2 and sys.argv[1] == "--check":
        proj = sys.argv[2] if len(sys.argv) > 2 else "."
        resolved = load_resolved(proj)
        if resolved is None:
            print("没有编译施工单:", os.path.join(proj, CHOREO_RESOLVED))
            sys.exit(1)
        try:
            with open(os.path.join(proj, MANIFEST_NAME), encoding="utf-8") as f:
                doc = json.load(f)
        except Exception:
            print("没有 manifest:", os.path.join(proj, MANIFEST_NAME))
            sys.exit(1)
        v = lint(doc, resolved, proj)
        print(json.dumps(v, ensure_ascii=False, indent=1))
        sys.exit(0 if v["ok"] else 2)
    print("用法: python -m ai.pagegen --check <task_dir>")
