# -*- coding: utf-8 -*-
"""
ai/reverse.py —— 视觉反拆：从对标视频的关键帧拆出「动效/版式组件」

这一步干什么：
    输入：对标视频抽出的关键帧图片 + 可选的量测数据（配色、位置）
    输出：可复用的组件代码（js/md），落到 library/ 下，并归到一个风格里
    它不重新生成整片。只在「扩建组件库」时跑一次。

★ 提示词设计原则（和 distill 一致）：
    不写死推理步骤，只约束**输出的接口形状**。
    因为反拆要的是能直接跑的代码，所以必须约束：
      组件签名、参数名、返回值结构。过程怎么拆交给模型。

★ 关键约束：只拆「可参数化」的东西
    写死某个具体文字的动画没有复用价值。所以强制要求参数化。

用法：
    python -m ai.reverse --task <任务目录>       # 用任务的关键帧目录
    python -m ai.reverse --frames <目录> --name <风格名>
"""
import argparse
import base64
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# 同 ai/distill.py：被 server 当模块加载时走 `from ai import llm`，
# `python ai/reverse.py` 直接跑时退回裸 import。
# 早先写死裸 import，界面点「反拆视觉」直接报 No module named 'llm'。
try:
    from ai import llm
except ImportError:          # 直接跑脚本时
    import llm

IMG_EXT = (".png", ".jpg", ".jpeg", ".webp")

SYSTEM = """你是一个视觉手法分析员。用户给你几张对标视频的关键帧截图，
你要做的是**把画面里的视觉手法列成一份可执行的清单**——不是写代码，是写清楚的配方。

四条铁律：
1. 只记能参数化的东西。写死某句具体台词、某个具体数字的手法没有复用价值——
   一律说成参数（text、value、delay 这类）。
2. 每个手法要写清：叫什么、解决什么视觉问题、需要哪些参数。
3. 参数名要能看懂。不要 a/b/x/y，要 enterFrom、holdSec、accentColor。
4. 看不出来的就写「待确认」，不要猜。
5. 形态必须锚定，不许隐喻词单飞（2026-11-25 渲染闭环实测教训：
   「红色不干胶贴纸」被渲染成小圆角贴纸，原帧其实是铺满画面的直角红色块——
   参数全对、画面全错）。每个组件的 how 里必须写形态硬约束：
   占满画布还是局部小块｜实心填充还是描边框｜直角还是圆角（几 px）｜
   倾斜角度（没倾斜写 0°）｜字号相对画布的比例｜有无投影/发光（没有就写无）。
   渲染方只按你写的字面执行——你漏一个形态词，画面就自由发挥一个。
6. 量测数据是像素事实，优先级高于你的目测（2026-11-25 实测教训：
   铺满 94% 画布的红色块被你两轮都看成「左上角小贴纸」）。给你的
   blocks 量测里有 coverage_pct / bbox_pct / rect_fill / corner_r_pct /
   full_bleed——凡组件涉及这些色块，参数默认值直接引用量测数值，
   how 里写死几何（如「红块 bbox 覆盖 0~98% 画布，实心直角」）。
   目测和量测打架，以量测为准，冲突本身写进 unknown。
7. evidence_frame 只能写下面帧清单里列出的文件名，一个字都不要自己编。

★ 节奏统计（2026-11-26 他拍板，必填）：关键帧是按时间顺序均匀取样的，
  你要顺带把「别人怎么编排节奏」学出来——这是反拆的核心目的之一：
  - components 数出每张帧画面里用了几种不同组件（并列进 rhythm.per_frame）；
  - 从帧序列推断节奏规律：组件密度是前高后低还是匀速？大字/强组件集中在开头还是收尾？
    画面切换是快节奏堆叠还是长镜头+局部组件点缀？
  - rhythm.pace_note 用一句话写可复用的编排节奏规律（如「开场 0-3s 高密度强组件抓眼，中段降到 1-2 件维持信息流，收尾再拉高」），
    只写规律不写这条视频的具体内容——规律才进得了规则库。

★ 为什么不要你写代码（2026-11-24 改，血泪教训）：
  之前让你直接产出每个组件的完整代码，一次要写几百行，
  结果单次调用 5-7 分钟、最后还被截断成不合法 JSON，投喂流程永远跑不完。
  现在只写清单和实现要点（每项 ≤ 40 字），代码由后面的环节按需生成。

规模上限：最多 5 个手法，每个手法最多 4 个参数。宁可少，不许超。

不要输出思考过程。直接给 JSON。"""

COMPONENT_SKELETON = """```json
{
  "style_summary": "这套视觉一句话概括（说具体手法，不说形容词）",
  "components": [
    {
      "name": "手法名（英文小驼峰）",
      "kind": "text | image | shape | transition | layout",
      "purpose": "这个手法解决什么视觉问题（一句话）",
      "params": [
        {"name": "参数名", "type": "string|number|boolean", "default": "默认值", "desc": "干什么用"}
      ],
      "how": "怎么实现（≤40 字，说清用 CSS 还是 canvas，关键那句怎么写）",
      "evidence_frame": "依据哪张帧（用文件名）",
      "unknown": "还缺什么信息才能复现（没有就留空）"
    }
  ],
  "tokens": {
    "colors": ["从截图里读到的颜色，hex"],
    "fonts": ["字体特征的文字描述"],
    "spacing": "版面留白与间距的规律"
  },
  "rhythm": {
    "per_frame": [
      {"frame": "帧文件名", "components": ["这帧画面里出现的组件名"], "count": 2}
    ],
    "distinct_components": 4,
    "avg_per_frame": 1.8,
    "pace_note": "一句话可复用的编排节奏规律（密度分布/强组件位置/切换快慢）"
  },
  "shots": [
    {
      "shot": 1,
      "t": "0.0-3.2s",
      "layers": 4,
      "inventory": {"cards": 2, "icons": 3, "text_blocks": 1, "images": 0, "charts": 0},
      "colors": ["#0b1f3a", "#ffffff", "#e5484d"],
      "motion": "标题从左滑入 + 卡片依次上浮进入，结尾整卡放大 1.1 倍强调",
      "motion_dir": "slide-left-in; enter-up; scale-up",
      "transition_out": "cut | fade | wipe | none（切到下一镜的方式）"
    }
  ]
}
```

★ 分镜资产清单（2026-11-27 他拍板，给了分镜表就必填 shots）：
  帧清单若标注了「第 N 镜 t0-t1s」，你要逐镜盘点：
  - layers：这一镜画面里能数出来的图层层数（背景+主体+点缀全算）；
  - inventory：卡片/图标/文字块/图片素材/图表各几个，没有写 0；
  - colors：这一镜实际出现的颜色，hex；
  - motion：动作用方向+对象写死（谁、往哪、进还是出、放大还是缩小），
    motion_dir 用分号连小写短码（slide-left-in / enter-up / scale-up / pan-right…）；
  - transition_out：这一镜怎么切到下一镜，看不出写 none。
  shots 是分镜级对标细节的核心产出，后续直接按它转零件——写含糊就转不出来。"""


def _b64(path):
    with open(path, "rb") as f:
        return base64.b64encode(f.read()).decode()


def _pick_frames(d, limit=8):
    if not os.path.isdir(d):
        return []
    fs = sorted(n for n in os.listdir(d) if n.lower().endswith(IMG_EXT))
    # 均匀取样，避免全挤在开头
    if len(fs) <= limit:
        return [os.path.join(d, n) for n in fs]
    step = len(fs) / limit
    return [os.path.join(d, fs[int(i * step)]) for i in range(limit)]


def _salvage(txt):
    """模型输出被截断时，把已经写完的那几个组件救回来。

    2026-11-24 实测：一次写太长会在 JSON 中途被掐，整条投喂就白跑了。
    截断位置通常在两组件之间，已完成的组件本身仍合法 —— 挨个 raw_decode
    取出来，能救几个是几个，比整份丢掉好。
    """
    i = txt.find('"components"')
    if i < 0:
        return None
    j = txt.find("[", i)
    if j < 0:
        return None
    dec = json.JSONDecoder()
    comps, k = [], j + 1
    while k < len(txt):
        while k < len(txt) and txt[k] in " \t\r\n,":
            k += 1
        if k >= len(txt) or txt[k] == "]":
            break
        try:
            obj, end = dec.raw_decode(txt, k)
        except Exception:
            break
        comps.append(obj)
        k = end
    if not comps:
        return None
    m = re.search(r'"style_summary"\s*:\s*"([^"]*)"', txt)
    return {"style_summary": (m.group(1) if m else ""),
            "components": comps, "_salvaged": True}


def resolve_evidence(ev, frame_files):
    """evidence_frame 文本 → 真实落盘的帧文件名（解析不到返回 None）。

    兼容三种写法：'f_003.jpg'（直接写名）/ 'frame_03.jpg'（原始抽帧名）/
    '第1、8张关键帧'（序号=帧清单顺序）。解析不到就 None——调用方据此
    回落到第一帧并打标，绝不引用不存在的帧（2026-11-25 渲染闭环 2 个
    SKIP 的根因就是模型写了没落盘的 frame_03/05.jpg）。
    """
    if not ev:
        return None
    names = {os.path.basename(f) for f in frame_files}
    # 直接写中了文件名
    for n in names:
        if n in ev:
            return n
    ordered = sorted(frame_files)
    # frame_03.jpg / frame-3 / frame 3 → 序号
    m = re.search(r"frame[_\s-]*(\d+)", ev)
    nums = [int(m.group(1))] if m else [int(x) for x in re.findall(r"第?\s*(\d+)", ev)]
    for k in nums:
        for cand in ("f_%03d.jpg" % k, "f_%03d.png" % k):
            if cand in names:
                return cand
    # 第N张 → 帧清单第 N 个
    if nums and 1 <= nums[0] <= len(ordered):
        return os.path.basename(ordered[nums[0] - 1])
    return None


def reverse(frames, name="未命名风格", measure=None, llm_obj=None, shot_meta=None):
    """跑一次反拆，返回解析后的 dict（含 components）。

    measure 不给时自动量：大色块像素量测（ai/measure_blocks.py），
    治「铺满红块看成小贴纸」类视觉解读偏差。
    shot_meta：分镜表（ai/scenes.py 产出，[{shot,t0,t1,frame}]）——
    给了就要求模型逐镜盘点资产（shots 块），分镜级对标细节的核心。
    """
    l = llm_obj or llm.get("reverse")

    if measure is None and frames:
        try:
            from ai.measure_blocks import measure_blocks
            fd = os.path.dirname(os.path.abspath(frames[0]))
            measure = {"blocks": measure_blocks(fd, limit=len(frames))}
        except Exception:
            measure = None                    # 量测挂了不拦反拆，退回纯目测

    # 帧名 → 分镜号映射：帧清单里直接标「第 N 镜 t0-t1s」
    shot_by_frame = {}
    shot_table = ""
    if shot_meta:
        rows = []
        for m in shot_meta:
            fn = m.get("frame") or ""
            if fn:
                shot_by_frame[fn] = m
            rows.append("第%s镜 %.1f-%.1fs（帧 %s）" % (m.get("shot"), m.get("t0", 0),
                                                   m.get("t1", 0), fn))
        shot_table = ("\n★ 分镜表（帧已按镜头切分，非均匀取样）：\n" + "\n".join(rows)
                      + "\n每张帧对应一个分镜，shots 块必须逐镜填写。\n")

    frame_list = "、".join(os.path.basename(f) for f in frames)
    content = [{
        "type": "text",
        "text": f"""风格名：{name}

这是对标视频的 {len(frames)} 张关键帧，文件名清单（evidence_frame 只许从中选）：
{frame_list}

请把里面的视觉手法拆成可复用的代码组件。

输出必须是一个 JSON 对象，严格照这个骨架（键名不许改）：

{COMPONENT_SKELETON}

{f'【量测 ground truth】{json.dumps(measure, ensure_ascii=False)}' if measure else ''}
{shot_table}
""",
    }]
    for fp in frames:
        content.append({
            "type": "image_url",
            "image_url": {"url": "data:image/png;base64," + _b64(fp)},
        })

    r = l.chat([
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": content},
    ], json_mode=True)

    txt = (r.get("text") or "").strip()
    # 模型有时会包一层 ```json，剥掉
    txt = re.sub(r"^```(?:json)?\s*", "", txt)
    txt = re.sub(r"\s*```$", "", txt)
    try:
        return json.loads(txt)
    except Exception:
        sv = _salvage(txt)
        if sv:
            return sv
        return {"_parse_error": True, "_raw": txt[:4000]}


def save_components(data, name, out_dir=None, frame_paths=None):
    """写进 library/：一个可读的规则 md + 一份原始 json（留档）。"""
    out_dir = out_dir or os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "library")
    os.makedirs(out_dir, exist_ok=True)
    slug = re.sub(r"[\\/:*?\"<>|\s]+", "_", (name or "style").strip())[:40] or "style"

    md_lines = [f"# 视觉组件库：{name}", "",
                f"- 风格概括：{data.get('style_summary', '—')}", ""]
    tokens = data.get("tokens") or {}
    if tokens:
        md_lines.append("## 设计变量")
        md_lines.append("")
        if tokens.get("colors"):
            md_lines.append("- 颜色：" + "、".join(str(c) for c in tokens["colors"]))
        if tokens.get("fonts"):
            md_lines.append("- 字体：" + "；".join(str(c) for c in tokens["fonts"]))
        if tokens.get("spacing"):
            md_lines.append(f"- 间距：{tokens['spacing']}")
        md_lines.append("")

    md_lines.append("## 组件")
    saved_names = [os.path.basename(p) for p in (frame_paths or [])]
    # ── 节奏统计（2026-11-26 他拍板：反拆核心目的之一是学别人的编排节奏）──
    rhythm = data.get("rhythm") or {}
    if rhythm.get("per_frame"):
        md_lines.append("")
        md_lines.append("## 节奏统计（可进规则库的编排规律）")
        md_lines.append("")
        md_lines.append(f"- 全片不同组件数：{rhythm.get('distinct_components', '—')}")
        if rhythm.get("avg_per_frame"):
            md_lines.append(f"- 每帧平均组件数：{rhythm['avg_per_frame']}")
        for pf in rhythm["per_frame"]:
            md_lines.append(f"- {pf.get('frame', '—')}：{pf.get('count', '—')} 种组件"
                            + ("（" + "、".join(pf.get("components") or []) + "）"
                               if pf.get("components") else ""))
        if rhythm.get("pace_note"):
            md_lines.append(f"- 节奏规律：{rhythm['pace_note']}")
        md_lines.append("")
    for c in (data.get("components") or []):
        md_lines.append("")
        md_lines.append(f"### {c.get('name', '未命名')}（{c.get('kind', '—')}）")
        md_lines.append(f"- 解决什么：{c.get('purpose', '—')}")
        if c.get("params"):
            md_lines.append("- 参数：")
            for p in c["params"]:
                md_lines.append(f"  - `{p.get('name')}` ({p.get('type')}) "
                                f"默认 `{p.get('default')}` —— {p.get('desc', '')}")
        if c.get("how"):
            md_lines.append(f"- 实现要点：{c['how']}")
        if c.get("evidence_frame"):
            # 落盘帧校验：解析不到真帧就回落到第一帧并打标（防止下游
            # 渲染闭环/零件登记因引用不存在的帧而 SKIP）
            hit = resolve_evidence(c.get("evidence_frame"), frame_paths or [])
            if hit:
                md_lines.append(f"- 依据帧：{hit}（落盘校验 ✓）")
                c["evidence_frame"] = hit
            else:
                fb = saved_names[0] if saved_names else ""
                md_lines.append(f"- 依据帧：{c.get('evidence_frame')} "
                                f"⚠️ 未落盘，已回落 {fb or '（无帧）'}")
                c["evidence_resolved"] = False
                c["evidence_frame"] = fb or c.get("evidence_frame")
            if c.get("evidence_resolved") is False:
                md_lines.append(f"  - （原引用不在落盘帧清单，回落说明见 unknown）")
                c["unknown"] = ((c.get("unknown") or "") +
                                f" [系统]原依据帧「{c.get('evidence_frame')}」未落盘，"
                                f"示例帧用的是回落帧，语义对应关系待确认。").strip()
        if c.get("unknown"):
            md_lines.append(f"- ⚠️ 待确认：{c['unknown']}")
        if c.get("code"):
            md_lines.append("")
            md_lines.append("```js")
            md_lines.append(str(c["code"]).strip())
            md_lines.append("```")
    if data.get("_salvaged"):
        md_lines.append("")
        md_lines.append("> 注意：这次模型输出被截断，上面是已写完的部分（能救的都救了）。")

    # ── 分镜资产清单（2026-11-27 他拍板：分镜级对标细节是反拆核心产出，
    #    convert_spec 转零件直接吃这份表）──
    shots = data.get("shots") or []
    if shots:
        md_lines += ["", "## 分镜资产清单（逐镜盘点，可按行转零件）", "",
                     "| 镜 | 时间 | 图层数 | 卡片 | 图标 | 文字块 | 图片 | 图表 | 配色 | 动作 | 动作短码 | 转场 |",
                     "|---|---|---|---|---|---|---|---|---|---|---|---|"]
        for s in shots:
            inv = s.get("inventory") or {}
            md_lines.append(
                "| %s | %s | %s | %s | %s | %s | %s | %s | %s | %s | %s | %s |" % (
                    s.get("shot", "—"), s.get("t", "—"), s.get("layers", "—"),
                    inv.get("cards", 0), inv.get("icons", 0), inv.get("text_blocks", 0),
                    inv.get("images", 0), inv.get("charts", 0),
                    "、".join(s.get("colors") or []),
                    (s.get("motion") or "").replace("|", "/"),
                    (s.get("motion_dir") or "").replace("|", "/"),
                    s.get("transition_out") or "—"))
        md_lines.append("")

    md_fp = os.path.join(out_dir, f"code_{slug}.md")
    with open(md_fp, "w", encoding="utf-8") as f:
        f.write("\n".join(md_lines) + "\n")

    raw_fp = os.path.join(out_dir, f"code_{slug}.json")
    if frame_paths:
        data["frames_saved"] = [os.path.basename(p) for p in frame_paths]
    with open(raw_fp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

    # 示例帧：把依据帧拷进 library/frames_<slug>/，前端拿来显示零件示例图
    frames_dir = os.path.join(out_dir, "frames_" + slug)
    saved = []
    if frame_paths:
        os.makedirs(frames_dir, exist_ok=True)
        import shutil
        for fp in frame_paths:
            try:
                dst = os.path.join(frames_dir, os.path.basename(fp))
                shutil.copyfile(fp, dst)
                saved.append(dst)
            except Exception:
                pass
    return md_fp, raw_fp, saved


def _list_frames(frames_dir):
    """案例帧目录 → 帧文件路径列表（没有目录/为空返回 []）。"""
    if not os.path.isdir(frames_dir):
        return []
    return [os.path.join(frames_dir, n) for n in sorted(os.listdir(frames_dir))
            if n.lower().endswith(IMG_EXT)]


def register_parts_from_json(json_path, slug="", source_kind="", fit_track=None,
                             fit_topic="", fit_video=""):
    """组件落库：code_*.json 的 components → 零件库（store.upsert_part）。

    2026-11-25 修复「投喂≠能用」断链：此前 reverse 只写 library/code_*.json
    不登记零件库，编排/渲染读不到（55 个组件躺尸）。

    零件 id 幂等：pt_<slug>_<组件名>，重跑不重复登记。
    sample（案例帧）是用户 2026-11-23 定的必填项：从 evidence_frame
    「第1、8张关键帧」解析出帧号，映射到 library/frames_<slug>/f_XXX.jpg。
    返回登记数。
    """
    if not os.path.exists(json_path):
        return 0
    data = json.load(open(json_path, encoding="utf-8"))
    comps = data.get("components") or []
    if not comps:
        return 0
    try:
        from workbench import store as S
    except Exception:
        return 0

    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    slug = slug or re.sub(r"^code_|\.json$", "",
                          os.path.basename(json_path), flags=re.I)
    # 案例帧目录：json 同级的 frames_<slug>/
    frames_dir = os.path.join(os.path.dirname(json_path), "frames_" + slug)

    n = 0
    for c in comps:
        cname = (c.get("name") or "").strip()
        if not cname:
            continue
        pid = "pt_%s_%s" % (slug, cname)
        # evidence_frame 文本 → 帧文件（落盘校验，取命中帧当 sample）
        sample = []
        hit = resolve_evidence(c.get("evidence_frame") or "", _list_frames(frames_dir))
        if hit:
            fp = os.path.join(frames_dir, hit)
            if os.path.exists(fp):
                r = os.path.relpath(fp, root).replace(os.sep, "/")
                sample.append("/library-file?rel=" + r)
        code = json.dumps({
            "params": c.get("params") or [],
            "how": c.get("how") or "",
            "unknown": c.get("unknown") or "",
        }, ensure_ascii=False, indent=1)
        S.upsert_part(pid, {
            "kind": c.get("kind") or "motion",
            "name": cname,
            "desc": c.get("purpose") or "",
            "code": code,
            "sample": sample,
            "tags": [slug],
            "source": "视频反拆 " + slug,
            "source_kind": source_kind,
            "source_repo": slug,
            "fit_track": list(fit_track or []),
            "fit_topic": fit_topic or (data.get("style_summary") or "")[:120],
            "fit_video": fit_video,
            "evidence": c.get("evidence_frame") or "",
        })
        n += 1
    return n


def register_style_for_author(name, desc, code_path, frames, author="", task_id="",
                             forms=None):
    """反拆登记：同一博主攒够 3 条自动归拢成「{博主}风格模版」，否则单独建。

    作者 2026-11-24：「反拆视频的时候如果用户上传同一个博主视频超过三个以上，
    那就先自动归拢到一个模版下面，模板名称 xxx（博主名）风格模版」

    author 为空 → 完全走老路（每次反拆单独一张卡），不影响现有用法。
    返回 (style, merged_n)
    """
    try:
        from workbench import store as S
    except Exception:
        return None, 0
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    rel = os.path.relpath(code_path, root).replace(os.sep, "/")
    frames_rel = []
    for f in frames:
        r = os.path.relpath(f, root).replace(os.sep, "/")
        frames_rel.append({"url": "/library-file?rel=" + r, "label": os.path.basename(f)})

    st, merged = S.reverse_into_author(author, task_id, name, desc or "",
                                       rel, frames_rel,
                                       forms_rel=list(forms or []))
    if st:
        S.mount_if_empty(st["id"])       # 冷启动才挂：不抢用户手动取消的（2026-11-26 拍板）
        return st, merged

    it = S.upsert_style("", {
        "name": name,
        "desc": desc or "（反拆产出，未写说明）",
        "source": "反拆自 " + os.path.basename(code_path),
        "rules": [], "codes": [rel], "forms": list(forms or []),
        "sample_frames": frames_rel,
    })
    S.mount_if_empty(it["id"])
    return it, 0


def register_style(name, desc, code_path, frames, source="", forms=None):
    """登记成风格，并默认挂载。示例帧给前端做零件示例图。"""
    try:
        from workbench import store as S
    except Exception:
        return None
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    rel = os.path.relpath(code_path, root).replace(os.sep, "/")
    frames_rel = []
    for f in frames:
        r = os.path.relpath(f, root).replace(os.sep, "/")
        frames_rel.append({"url": "/library-file?rel=" + r, "label": os.path.basename(f)})
    it = S.upsert_style("", {
        "name": name,
        "desc": desc or "（反拆产出，未写说明）",
        "source": source or ("反拆自 " + os.path.basename(code_path)),
        "rules": [], "codes": [rel], "forms": list(forms or []),
        "sample_frames": frames_rel,
    })
    S.mount_if_empty(it["id"])
    return it


def main():
    ap = argparse.ArgumentParser(description="视觉反拆：关键帧 → 动效组件")
    ap.add_argument("--task", default="", help="任务目录（自动找关键帧）")
    ap.add_argument("--frames", default="", help="关键帧目录")
    ap.add_argument("--name", default="", help="风格名")
    ap.add_argument("--desc", default="", help="风格一句话说明")
    ap.add_argument("--limit", type=int, default=8, help="最多取几张帧")
    a = ap.parse_args()

    d = a.frames
    if not d and a.task:
        for sub in ("frames", "assets/frames", "keyframes"):
            cand = os.path.join(a.task, sub)
            if os.path.isdir(cand):
                d = cand
                break
    if not d:
        raise SystemExit("找不到关键帧目录，用 --frames 指定")

    frames = _pick_frames(d, a.limit)
    if not frames:
        raise SystemExit(f"{d} 里没有图片")

    name = a.name or os.path.basename(os.path.abspath(d))
    print(f"反拆中… {len(frames)} 张帧，风格={name}")
    data = reverse(frames, name)

    if data.get("_parse_error"):
        print("模型没返回合法 JSON，原文已留档：")
        print(data["_raw"][:800])
        raise SystemExit(1)

    md_fp, raw_fp, saved = save_components(data, name, None, frames)
    print(f"组件库已写：{md_fp}")
    print(f"原始数据：{raw_fp}（{len(data.get('components') or [])} 个组件）")
    if saved:
        print(f"示例帧已存：{len(saved)} 张 → {os.path.dirname(saved[0])}")
    st = register_style(name, a.desc, md_fp, saved, "反拆自 " + os.path.basename(d))
    if st:
        print(f"已登记为风格：{st['name']}（{st['id']}）并自动挂载")


if __name__ == "__main__":
    main()
