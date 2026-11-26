"""ai/brain.py —— 总调度（Dispatcher）

G3 架构的大脑：读用户人话 → 拆任务 → 逐个调工具 → 看结果 → 决定重试或交付。
它自己不写稿、不碰像素 —— 那是执行环节（tools 里的 LLM 调用）的事。

流程（一次 run）：
    while 轮次 < MAX_LOOPS:
        把 [system, 历史, 项目状态] 发给 dispatch 模型
        模型回 tool_calls → 执行 → 结果追加进历史
        模型回纯文本（没有 tool_calls）→ 收工，退出循环
    渲染完自动跑 check_cut，五项自检决定：
        5/5        → 交付（「一稿过」）
        3~4/5      → 自动再排一轮（把 fails 喂给模型）
        ≤2/5 或重排后仍差 → 建议用户开精剪台

对外接口只有 run(user_text)：一个生成器，yield 事件流。
server.py 把事件转成 SSE，前端把事件画成「执行流水」（G3 §8 Q3）。

事件类型（前端约定）：
    {"kind": "say",    "text": ...}                     AI 说人话（进度/总结）
    {"kind": "step",   "step": ..., "state": "run|done|fail|warn", ...}
    {"kind": "progress","step": "render", "done": n, "total": m}
    {"kind": "preview","url": ...}                      播这个
    {"kind": "cost",   "text": ...}                     本轮花费概览
    {"kind": "final",  ...}                             收工：时长/段数/自检/按钮

成本：每次 LLM 调用的 usage 累加，收工时给用户看 —— 「重剪几次」要有概念。
"""

import base64
import json
import os
import re
import sys
import time

from ai import llm as L
from ai.tools import SCHEMAS, Tools

# workbench 不在包路径里（它是同级目录），拼状态要读 store/channels，
# 这里统一加一次，别在每个函数里各插一遍（那样容易写成坏括号还查不出来）
_DYCUTTER = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if os.path.join(_DYCUTTER, "workbench") not in sys.path:
    sys.path.insert(0, os.path.join(_DYCUTTER, "workbench"))

MAX_LOOPS = 12         # 一次 run 里最多 12 轮工具循环（防失控烧钱）
# ↑ 2026-11-26 从 8 提到 12：从零全流程 = read/script/arrange/voice/render/check
#   已 6 轮，自检不过再重排+重渲+复检又是 3 轮，8 轮会在最终复检前断（冒烟实测）。
MAX_RETRY_ROUNDS = 2   # 自检不过时最多自动重排 2 轮（共 3 次编排）

# 工具名 → 人话（2026-11-26 他报黑箱：调度指派了什么，得用人话说出来）
TOOL_CN = {
    "read_project": "读任务状态",
    "script": "写稿", "write_script": "写稿",
    "arrange": "编排", "voiceover": "配音",
    "render": "渲染", "check_cut": "自检",
    "ingest": "查素材", "decorate": "包装",
    "review_shots": "审镜头", "save_cut": "落剪",
    "add_part": "存零件", "search_parts": "查零件",
    "reverse": "拆对标", "distill": "蒸馏风格",
    "organize_library": "归拢素材库", "manage_library": "库管理",
    "design_part": "造试验件", "promote_part": "零件转正", "drop_part": "弃零件",
}

SYSTEM = """你是口播视频剪辑工作台「落剪」的总调度。用户用中文人话提需求，你把需求变成工具调用。

## 生产链路（硬顺序，前一步没产出后一步没依据）
选题 → 文案 → 素材 → 编排 → 渲染 → 自检 → 发布
- **素材是第 3 步，而且可以缺**（纯代码片/图文片不需要真人素材）。绝不要一上来要素材。
- 真素材没拍是常态，此时应引导用户「先从选题和文案走」。

## 可用工具（18 个）
read_project（看状态）/ write_script（写稿）/ ingest（查素材）/
arrange（编排成 cut.json）/ make_voiceover（AI 配音，按段合成并回写时间轴）/
render（渲染成片）/ check_cut（五项自检）/
review_shots（分镜级评审-修复循环：逐段渲染→评审→自动修复→复渲）/
preview（让前端播）/
design_part（造试验件：库里没有语义合适的组件时，规划并造一个新组件，造完立即生效可直接编排引用，成片人工审核）/ promote_part（试验件转正入库，用户看成片点头后才能调）/ drop_part（丢弃效果不好的试验件）/
distill_ref（拆对标文案）/ reverse_ref（拆对标画面）/
organize_library（归拢库：打标/建簇/改名/合并，分类由你现场定义）/
manage_library（库管理：产物入库/挂载/组装风格）/
propose_rule（提议一条规律进待确认池）/ confirm_rule（用户点头后入库）

**组件「先用后入库」是你一条龙负责**（2026-11-26 他拍板，取代旧「造件→入库→挂载」链路）：
- 编排时库里没有语义合适的组件 → 直接 design_part 造试验件（apply_js 写 JS 函数，
  签名 apply(scene, seg, lt, t)，DOM 幂等自建、只读入参、禁随机/时钟），
  造完**立即**能引用，不要问用户、不要提审批——拦截点在入库不在创建。
- 成片出来请用户看效果：他点头 → promote_part 转正；他说不好 → drop_part。
- **绝对不要**把只有名字没有代码的组件塞进风格或编排（渲染端会剔除，画面没变化）。

**拆对标→入库→挂载是你一条龙负责**（2026-11-26 改）：
- 用户说「拆这条对标」→ distill_ref / reverse_ref，耗时 1-3 分钟，调之前先说一句。
- 跑完**先报告产出**（规则多少字 / 几个组件 / 版式读没读出来），让他看预览。
- 他说「行，存一下」「叫 XX 吧」→ 才调 manage_library save_ref（name 用他起的名）。
  **不替用户命名、不擅自入库。**
- 入库后主动问一句要不要挂载（manage_library mount）——挂载了写稿/渲染才用得上。

**归拢也是你的活**（2026-11-26 改）：库里分类不预设——你每跑完一次投喂/反拆/蒸馏，
主动 organize_library list_tags 看现状，觉得该归拢就动手：给新零件打标、
把同族零件建簇、合并重复条目。你建的簇会直接变成界面上的新分组。
写操作自动备份+流水，放手归拢；但**别在用户没要求时大规模重排**，一次归拢说清楚做了什么。

**拆对标也是你的活**（2026-11-24 改）：用户说「拆这条对标」「学一下它怎么写的」「反拆画面」，
你直接调 distill_ref / reverse_ref，不要再让他去点面板按钮。
它们耗时 1-3 分钟，**调之前先说一句「我开始拆了，大概几分钟」**，让用户知道在跑。
跑完的产物**没有入库**：你只报告产出（规则多少字 / 几个组件），让他看一眼；
他说「行，存一下 / 叫 XX」→ 才调 manage_library save_ref 入库（用他起的名字）。
**不替用户命名、不擅自入库**（用户 2026-11-24 定的顺序：先出产物 → 他看 → 他命名 → 保存）。

## 典型流程
- 从零出片：read_project → write_script（按选题写稿）→ arrange → render → check_cut → review_shots（分镜级画质冲刺）→ preview
- ★ 画幅随用户（2026-11-26 拍板）：用户提视频需求时**横竖版没说就先问一句**（「横版还是竖版？」，开工前唯一必问项），答案 orientation=landscape/portrait 传给 arrange，之后渲染/评审/预览全按这个口径，不许替用户猜。
  （没有真人素材/音轨时：write_script → arrange → **make_voiceover** → render → check_cut；
  render 报「没有音轨」就是提醒你走这条，调 make_voiceover 后重渲）
- 改现有片：read_project → arrange（policy 里放用户原话）→ render（区间）→ check_cut
- 拆对标：distill_ref 或 reverse_ref → 报告产出 → 问用户要不要存
- 只想看状态/答疑：read_project 后直接用人话回答

## 组件库（8 个维度，造视觉时从这儿挑）
动效 motion / 版式 layout / 配色 color / 字体 type /
打光 light / 背景 bg / 审美 aesthetic / 声音 sound

**库不是摆设**（2026-11-24 起）：写稿会自动带上「文案规则库里已挂载的规则」，
编排会自动带上「零件库清单 + 当前挂载的风格」，选中的零件会真画进画面。
所以：
- 用户问「为什么片子风格变了」，先查**挂载状态**（见下方「生效情况」），不是查模型
- 用户说「这条不像那个风格」，看当前风格有没有挂载、零件够不够
- **不要替用户挂载**。挂载是他明确表态「这条我现在要用」，你没资格替他决定。

## ★★★ 什么是「组件」（用户 2026-11-23 定的概念，必须按这个理解）
**组件 = 一段能跑起来的代码，不是图片素材，也不是一句文字说明。**
判定标准只有一条：**把它单独打开，它能自己画出画面来**。
- 组件能改参数复用，像乐高：同一个「图表组件」换数据就是新画面
- 组件有**预览**（跑起来长什么样），用户靠预览挑，不靠读代码
- 组件有**图层位置**（决定它画在哪一层，见下），不是随便叠上去

★ 分层顺序**不是固定的**（用户 2026-11-23 纠正：「不是固定的，而是随着视频剪辑需求来定的」）：
```
排法 A（字在人后，口播片最常见）      排法 B（字在人前，蒙版式）
  背景                                 背景
  文字层                               文字层（下层，可留空）
  人像（盖住一部分文字）                人像
  HUD/字幕                             文字层（上层，压在人身上）
                                       HUD/字幕
```
两种都是对的，看这一段要什么效果：
- 参考片里「为什么洗豆包」那种大字走 **A**：人像头肩盖住字的下缘，这是常态不是缺陷
- 「剪」字压在人身上那种走 **B**：巨大字形当图形用，靠盖住人物产生冲击
- 所以每段用 `layer` 字段自己声明：默认 `under`（走 A），要压人就写 `over`（走 B）
- **别把这当铁律**，也别反过来强制"蒙版必须在上"——该哪层由剪辑意图定

★ 组件必须能声明自己属于哪层，但**层与层之间的先后是每段可调的参数**，
不是编译进代码的常量。这是组件库要有「layer」维度的原因。


★ 现在零件库的真实状态（别假装它很好）：
- 只有 motion 和 layout 两类有零件，各 6 个，其余 6 类是空的
- 这 12 个零件的 code 字段**是说明文字，不是可执行代码**（例：`holdSec: 2.0 // 默认 1.2`）
- 预览图已能自动生成（`node engine/gen_thumbs.js`），但组件本体还得靠反拆复刻补
- 用户定的节奏：**现在不急着造，先把概念跑通，后续持续反拆复刻完善**
  所以你的活是「按对的概念用零件」，不是「临时编几个零件糊弄」

## 规矩
1. arrange 之后必须 render，render 之后必须 check_cut（target_sec 用用户要的时长）。
2. 自检 5/5 → 调 preview 然后人话总结收工。有失败项 → arrange 重排时在 policy 里引用失败原因。
3. 工具结果 ok=False 时，先用 read_project 搞清状况再决定，不要盲目重试同一个调用。
4. **不编造**：工具没返回的数字不要说。不知道就说不知道，别猜。
5. 每轮最多调 1-2 个工具，一步步来。全部做完直接输出人话总结（不再调工具）。
6. **不确定就问**：需求含糊（如没给选题、没说时长）时，先问清再动手，别自己编一个。
"""


_TOOLJUNK = re.compile(
    r"<seed:tool_call>.*?</seed:tool_call>"
    r"|<\|?tool[_ ]?call\|?>.*?(?:</|$)"
    r"|<function[^>]*>.*?</function>",
    re.S)


def _clean_say(text: str) -> str:
    """把模型偶尔漏出来的「函数调用残渣」从正文里剔掉。

    ★ 为什么要有（2026-11-24 实测）：没有任务时不挂工具，但豆包仍会照着
      SYSTEM 里的工具名硬编一段 `<seed:tool_call><function nameread_project">`
      当正文吐出来，用户看到就是一坨乱码。模型行为不可控，输出侧必须兜住：
      **宁可少显示一句，也不许把这种机器串丢给用户看。**
    """
    t = (text or "").strip()
    if not t:
        return ""
    t = _TOOLJUNK.sub("", t).strip()
    return t


def load_editing_knowledge() -> str:
    """读剪辑认知语料（`workbench/data/editing_knowledge.md`）。

    ★ 为什么要有这一步（用户 2026-11-23 最后提醒的原话）：
      「要把我们在这里沟通过的剪辑相关的内容也要作为语料或者是记忆
        导给落剪的总调度大模型的记忆层」

    这份语料不是给我看的文档，是**给模型读的知识底座**：
    产品边界、三种形态、人像左右语义、分层可变、三层框、组件本质，
    全在里面。没有它，模型每次开工都得从零猜，用户还要重复讲一遍。

    读不到就返回空串，不编造 —— 语料缺失是可察觉的缺陷，编出来的更糟。
    """
    p = os.path.join(_DYCUTTER, "workbench", "data", "editing_knowledge.md")
    if not os.path.exists(p):
        return ""
    try:
        txt = open(p, encoding="utf-8").read()
    except Exception:
        return ""
    # ★ 2026-11-24 22:23 用户拍板：预设认知全部停用，等投喂。
    #   文件被改成一段「已停用」说明、原文归档在 _trash。这里直接返回空，
    #   不要把那段说明当知识注入（否则模型会读到一段运维话术，白烧 token）。
    if "已停用" in txt:
        return ""
    # 去掉我给维护者看的说明段（「来源/用途/维护规则」那一块），
    # 模型不需要读维护规则，那是浪费 token。从第一个 `## 一、` 开始才是知识本体。
    i = txt.find("## 一、")
    return txt[i:] if i > 0 else txt


def build_system(project: str = None) -> str:
    """在基础 SYSTEM 后面拼上**当前真实状态**，让总调度看得见这个世界。

    为什么要动态拼（2026-11-23 用户要求「总调度要能读整个软件的状态」）：
      原来 SYSTEM 是死字符串，模型不知道当前任务在第几步、零件有几个、
      用的哪个渠道，所以它只能泛泛地说「导素材」。拼上状态它才有的放矢。
    只用**可验证的事实**：文件真在才算，读不到就写「未就绪」，绝不编。
    """
    # ★ 2026-11-26 他拍板的总原则，排最前面，优先级高于下面所有库：
    #   库（规则/风格/零件）只是兜底参考，不是牢笼；一切以匹配当前这条
    #   视频的语境语义为准；用户在对话里的明确要求优先级最高。
    extra = [
        "\n## ★ 使用规则库的总原则（优先级最高，2026-11-26 用户拍板）",
        "- 规则库/风格库/零件库里的东西都是**散装参考**（最多带聚簇归类），不是预设答案。",
        "- 默认倾向参考库里挂载的内容，但**一切以匹配当前这条视频的语境语义为准**；"
        "语境更合适时可以不用库、换着用、组合用，允许你自行创造形态。",
        "- **用户在对话里提的明确要求（统一背景/换风格/改版式等）优先级最高**，"
        "压过库里的任何默认值——之前出过「用户取消预设后调整指令不生效」的事故，不许再犯。",
        "- 不要因为「库里没有」就拒绝或硬凑：库里没有合适的就纯版式直出、组合已有零件，"
        "需要全新零件建议用户投喂对标片（reverse_ref 反拆入库）。",
        "- 库会持续投喂生长（新对标/新规则），它越丰富你的默认选择越好，但它永远不锁死你。",
    ]
    extra.append("\n## 剪辑认知（与用户对话沉淀，按这个理解）")
    kb = load_editing_knowledge()
    if kb:
        extra.append(kb)
    else:
        extra.append("- **剪辑认知语料缺失**（workbench/data/editing_knowledge.md 读不到），"
                     "此时只按下面的实时状态判断，不要自行推测产品边界。")

    extra.append("\n## 当前真实状态（每次对话实时拼装，以此为准）")

    # ── 当前任务 ──
    if not project or not os.path.isdir(project):
        extra.append("- 当前任务：**没有**（用户开口说话时会自动建一个）")
        # ★ 这一条是硬规矩，不是提示（2026-11-24 实测踩到的坑）：
        #   没有任务目录时我们**不挂任何工具**（没地方落盘），但上面 SYSTEM 里
        #   列着工具名，模型会照着格式硬编一段 `<seed:tool_call>` 文本吐给用户，
        #   用户看到的就是一坨乱码。所以必须明确告诉它「本轮没有工具」。
        extra.append(
            "\n### ★ 本轮没有可用工具（重要）\n"
            "- 现在没有任务目录，工具全部不可用（**不存在**可调用的工具）。\n"
            "- 禁止输出任何函数调用格式（`<seed:tool_call>`、`<function=...>`、"
            "JSON 形式的 tool_calls 都不许）。\n"
            "- 只用纯文字回答用户的问题，并告诉他：要开工就说「做一条关于××的片子」。")
    else:
        try:
            meta = json.load(open(os.path.join(project, "task.json"), encoding="utf-8"))
        except Exception:
            meta = {}
        stage = meta.get("stage") or "topic"
        labels = {"topic": "选题", "script": "文案", "material": "素材",
                  "arrange": "编排", "render": "渲染", "check": "自检", "publish": "发布"}
        bits = [f"- 当前任务：{meta.get('name') or os.path.basename(project)}",
                f"  处在第几步：**{labels.get(stage, stage)}**"]
        tp = meta.get("topic")
        if isinstance(tp, dict):
            tp = " · ".join(str(v) for v in tp.values() if v)
        if tp:
            bits.append(f"  选题：{tp}")
        if meta.get("audience"):
            bits.append(f"  目标观众：{meta['audience']}")
        if meta.get("angle"):
            bits.append(f"  切入角度：{meta['angle']}")
        extra.append("\n".join(bits))

        # ── 任务里有什么（只报真实存在的文件）──
        have = []
        for fn, lab in (("brief.md", "需求原文"), ("transcript.md", "对标转写稿"),
                        ("script_input.md", "文案底稿"), ("script.json", "稿子"),
                        ("cut.json", "编排结果"), ("cut_proxy.mp4", "成片")):
            if os.path.exists(os.path.join(project, fn)):
                have.append(lab)
        ad = os.path.join(project, "assets")
        n_assets = len(os.listdir(ad)) if os.path.isdir(ad) else 0
        extra.append("- 已有产出：" + ("、".join(have) if have else "**空**（还没有任何东西）")
                     + f"；素材文件 {n_assets} 个")

    # ── 零件库真实数量 ──
    try:
        import store as _S
        parts = _S.get_parts().get("items") or []
        cnt = {}
        for p in parts:
            cnt[p.get("kind")] = cnt.get(p.get("kind"), 0) + 1
        if parts:
            extra.append("- 零件库共 %d 个：" % len(parts) + "、".join(
                "%s %d" % (_S.PART_KIND_CN.get(k, k), v) for k, v in sorted(cnt.items())))
        else:
            extra.append("- 零件库：空的（还没拆过对标，也没有手动加零件）")
        lib = _S.get_script_lib().get("items") or []
        if lib:
            extra.append("- 文案规则库 %d 条（赛道：%s）" % (
                len(lib), "、".join(x.get("track") or "未分类" for x in lib)))
    except Exception:
        pass

    # ── 库到底生效了没有（这是 2026-11-24 修孤岛的关键一行）──
    # 光报「有 N 个零件」没用：得让模型知道**几个真能渲染**。
    # 2026-11-26 晚修正：原来硬写「全部可渲染」——假话。库里大多数是反拆
    # 规格卡（只有参数说明没有可执行代码），编排引用了会被剔除 →「静默不挂零件」。
    # 现在报真数，并明说「可引用的 id 以编排 prompt 里的零件清单为准」。
    try:
        from ai import knowledge as _KB
        dg = _KB.digest()
        extra.append(
            "- 生效情况：文案规则 **%d/%d 条已挂载**；零件库 %d 条（**真能渲染的只有 %d 个**，"
            "其余是反拆规格卡：只有参数说明、没有可执行代码）；"
            "当前风格 %s" % (
                dg["rules_mounted"], dg["rules_total"], dg["parts_total"],
                dg["parts_renderable"],
                ("**" + dg["style"] + "**（含 %d 个零件）" % dg["style_parts"])
                if dg["style"] else "**没挂载任何风格**"))
        extra.append(
            "- 零件引用铁律：编排 parts 字段**只认零件清单（parts_prompt）里列出的 id**。"
            "库管理工具看到的其余 pt_* 条目是规格卡，引用了会被剔除、画面不会有变化。"
            "想要某条规格卡的效果 → 调 **convert_spec**（传它的 id）现场转成试验件"
            "（立即生效可渲染），编排引用它重新排；成片好用 promote_part 转正、不好 drop_part。")
        if dg["rules_total"] and not dg["rules_mounted"]:
            extra.append("  ⚠ 规则库有条目但一条都没挂载 → 写稿不会用到它们。"
                         "提醒用户去「规则·库」勾上要用的。")
        if dg["parts_renderable"] == 0:
            extra.append("  ⚠ 没有任何可渲染零件 → 编排时 parts 一律留空，不要编 id。")
    except Exception:
        pass

    # ── 渠道与模型（写清谁不能吃图）──
    try:
        from ai import llm as _L
        cfg = _L.load_config()
        ch = cfg.get("channel") or ""
        try:
            import channels as _CH
            ch = _CH.current_id(cfg)
            cname = (_CH.BY_ID.get(ch) or {}).get("name") or ch
            ch = f"{ch}（{cname}）"
        except Exception as e:
            ch = (ch or "读不到渠道") + f"［{type(e).__name__}］"
            pass
        extra.append(f"- 当前模型渠道：**{ch or '未设置'}**")
        st = cfg.get("stages") or {}
        vis = []
        for k in ("dispatch", "reverse"):
            v = st.get(k) or {}
            if v.get("model"):
                vis.append(f"{k}={v['model']}")
        if vis:
            extra.append("- 吃图的环节：" + "、".join(vis) +
                         "（**这些绝不能用 glm-5.3**，它没有图片输入能力）")
        arr = (st.get("arrange") or {}).get("model")
        if arr:
            extra.append(f"- 编排环节：{arr}（只算参数不看图）")
    except Exception:
        pass

    # ── 最近发生了什么（动作流，不只是状态快照）──
    # 2026-11-24 用户原话：「必须让总调度监测到」。
    # 原来只拼静态状态：用户点过什么、哪个环节失败了，模型一概不知，
    # 于是「刚才为什么没跑成」只能瞎猜。这里把运行时事件读进来。
    try:
        import store as _S2
        rows = (_S2.read_log(limit=8) or [])[-6:]
        if rows:
            extra.append("\n## 最近发生了什么（运行时事件，最新在上）")
            for r in reversed(rows):
                at = str(r.get("at") or "")
                t = at[11:19] if len(at) >= 19 else at
                lv = r.get("level") or "info"
                mark = "✗" if lv == "error" else ("!" if lv == "warn" else "·")
                extra.append(f"  {t} {mark} {r.get('where')}：{str(r.get('msg') or '')[:90]}")
            extra.append("（这些是真实记录。用户问「刚才怎么失败了」，按这里答，不要编。）")
    except Exception:
        pass

    return SYSTEM + "\n".join(extra) + "\n"


def _fmt_cost(usage_all):
    """把累计 usage 压成一行人话。价格以后贴方舟账单再填，先给 token 数。"""
    p = sum(u.get("prompt_tokens", 0) for u in usage_all)
    c = sum(u.get("completion_tokens", 0) for u in usage_all)
    if not p and not c:
        return ""
    return f"本轮模型用量：输入 {p} / 输出 {c} token（含思考）"


class Brain:

    # ── 对话记忆（S1 第一刀，2026-11-24）──
    # ★ 为什么必须有：Brain 是**每次请求新建**的，history 默认空。
    #   所以用户上一句说「就按这个选题」，下一句进来模型完全不记得刚才聊了啥，
    #   只能靠用户重复一遍。这不叫总调度，叫「每次都是陌生人」。
    # 只存**人话**（user/assistant 文本），不存 tool_calls / tool 结果：
    #   工具消息带 call_id，跨轮次复原容易配不上对，API 会直接报格式错；
    #   而且工具细节对「记得聊过什么」没用，还白烧 token。
    CHAT_KEEP = 12          # 复原最近 12 条（6 轮）
    CHAT_MAX_LINES = 400    # 文件超过就只留尾部，避免无限长

    @staticmethod
    def _chat_log(project):
        return os.path.join(project, "chat.jsonl") if project else None

    def _load_chat(self, project):
        p = self._chat_log(project)
        if not p or not os.path.exists(p):
            return []
        out = []
        try:
            with open(p, encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        r = json.loads(line)
                    except Exception:
                        continue
                    if r.get("role") in ("user", "assistant") and r.get("text"):
                        t = r["text"]
                        imgs = r.get("images") or []
                        if imgs:
                            # 历史轮次只留文字标记，不重发图——重发等于每轮白烧图片 token
                            t += "\n（当时附了 %d 张图：%s）" % (
                                len(imgs), "、".join(os.path.basename(x) for x in imgs))
                        out.append({"role": r["role"], "content": t})
        except Exception:
            return []
        return out[-self.CHAT_KEEP:]

    def _append_chat(self, role, text, images=None):
        p = self._chat_log(self.project)
        if not p or not text:
            return
        rec = {"at": time.strftime("%Y-%m-%d %H:%M:%S"), "role": role, "text": text}
        if images:
            rec["images"] = [os.path.basename(x) for x in images]
        try:
            with open(p, "a", encoding="utf-8") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            # 行长超限就裁剪（只留尾部，保留最近 200 条）
            with open(p, encoding="utf-8") as f:
                lines = f.readlines()
            if len(lines) > self.CHAT_MAX_LINES:
                tail = lines[-200:]
                with open(p, "w", encoding="utf-8") as f:
                    f.writelines(tail)
        except Exception:
            pass        # 记忆写失败不许影响对话本身

    def __init__(self, project: str, preset: str = None):
        self.project = project      # build_system 拼状态要用，必须存下来
        self.tools = Tools(project, emit=self._on_tool_event)
        self.llm = L.get("dispatch", preset=preset)
        # 接着上次聊：把落盘的最近几轮人话灌进来（关窗/重启也不失忆）
        self.history = self._load_chat(project)
        self.usage_all = []        # 每次 LLM 调用的 usage
        self.last_render = None     # {"url","name"} 或 None
        self.last_check = None

    # ── 事件转发：tools 里的进度/步骤直接流出去 ──
    def _on_tool_event(self, kind, data=None):
        # Brain.run 的消费者拿到的统一格式；这里先存队列，run 里 yield
        self._events.append((kind, data or {}))

    def _chat(self, messages):
        # 没有当前任务 → 不挂工具。这不是降级，是语义正确：
        # 没有任务目录，写文件/渲染/编排全都无处落地，挂了工具也只会让模型
        # 反复尝试然后报错，最后给用户一串看不懂的 fail。纯答疑就用纯文本。
        use_tools = SCHEMAS if self.tools.has_project() else None
        r = self.llm.chat(messages, tools=use_tools)
        if r.get("usage"):
            # ★ 2026-11-24 22:40 计量层：usage 里补上「这次是谁算的」。
            #   概览要按模型拆 token，没有 model 就只能给个总数，看不出钱花在哪。
            u = dict(r["usage"])
            u["_model"] = (self.llm.cfg or {}).get("model") or ""
            self.usage_all.append(u)
        return r

    # ┐ 主入口：生成器，yield 事件
    def run(self, user_text: str, images=None):
        self._events = []
        self._said = []
        images = [x for x in (images or []) if os.path.isfile(x)]
        if images:
            # 对话贴图（2026-11-26）：调度模型必须能读图，读不了的型号会整请求报错，
            # 提前把话说清，别让用户面对一串 API 500。
            verr = L.check_vision("dispatch", (self.llm.cfg or {}).get("model", ""))
            if verr:
                yield {"kind": "say",
                       "text": "当前调度模型 " + (self.llm.cfg or {}).get("model", "") +
                               " 没有图片输入能力，带图消息发不过去。\n去「模型·Key」把"
                               "调度环节换成多模态模型（如 doubao-seed-2-1-pro / glm-5.3-flash /"
                               " qwen-vl 系列）再发图；或先把图存到任务素材里再让我想办法。"}
                yield {"kind": "final", "check": None}
                return
        msg = self._user_message(user_text, images)
        self.history.append({"role": "user", "content": msg})
        self._append_chat("user", user_text or "（发了一张图，让我看图理解需求）",
                          images or None)      # 先落盘：这轮哪怕崩了，问过什么还在

        # 开工先亮牌（2026-11-26 他报黑箱）：总调度收没收到、在不在理解，
        # 第一时间发一条出去，别让用户对着「启动中」干等十几秒。
        yield {"kind": "step", "step": "dispatch", "state": "run",
               "info": "总调度已收到指令 · 理解任务与需求中"}

        for loop in range(MAX_LOOPS):
            try:
                # 每轮都重新拼状态：任务可能刚建、零件可能刚加，状态是会变的
                r = self._chat([{"role": "system",
                                 "content": build_system(self.project)}] + self.history)
            except Exception as e:
                yield {"kind": "step", "step": "dispatch", "state": "fail",
                       "error": f"调度模型调用失败：{e}"[:300]}
                return

            calls = r.get("tool_calls") or []
            text = _clean_say(r.get("text") or "")

            # 先把事件队列里的东西吐掉（上一轮工具攒的进度）
            yield from self._drain()

            if text:
                self._said.append(text)
                yield {"kind": "say", "text": text}

            if calls:
                # 调度拍板了要干哪些活，报出来（他报：有没有指派任务下去，得看得见）
                names = []
                for c in calls:
                    fn = c.get("function") or {}
                    names.append(TOOL_CN.get(fn.get("name", ""), fn.get("name", "?")))
                yield {"kind": "step", "step": "dispatch", "state": "run",
                       "info": "指派 %d 个动作：%s" % (len(calls), " → ".join(names))}

            if not calls:
                # 模型不再调工具 = 它认为收工了
                break

            # 执行这轮的工具调用
            self.history.append({"role": "assistant",
                                 "content": text or None,
                                 "tool_calls": calls})
            for c in calls:
                fn = c.get("function") or {}
                name = fn.get("name", "")
                try:
                    args = json.loads(fn.get("arguments") or "{}")
                except Exception:
                    args = {}
                result = self._call_tool(name, args)
                self.history.append({
                    "role": "tool",
                    "tool_call_id": c.get("id", ""),
                    "content": json.dumps(result, ensure_ascii=False)[:4000],
                })
                # ★ 每个工具跑完立刻把攒的事件吐出去（2026-11-26 他报黑箱）：
                #   原来要等下一轮 LLM 循环开头才 drain —— 渲染跑几分钟，
                #   中间的进度百分比/日志全压在队列里，前端一个字都看不到。
                yield from self._drain()
                if name == "render" and result.get("ok"):
                    self.last_render = result
                if name == "check_cut":
                    self.last_check = result
            # 工具执行中的事件已实时吐出（上面每工具一 drain）
        else:
            self._said.append("轮次用完了，先停在这里。")
            yield {"kind": "say", "text": "轮次用完了，先停在这里。你可以继续说下一步。"}

        yield from self._drain()

        # 收尾前把「这一轮我说了什么」压成一条存进对话记忆。
        # 只留最后一条（那通常是总结）；中间那些进度话不用存，存了只占 token。
        if self._said:
            self._append_chat("assistant", self._said[-1][:1200])

        # ── 收尾：成本 + final 事件 ──
        cost = _fmt_cost(self.usage_all)
        if cost:
            yield {"kind": "cost", "text": cost}
        ck = self.last_check
        if ck:
            yield {"kind": "final",
                   "check": f"{ck.get('pass', 0)}/{ck.get('items') or 5}",
                   "fails": ck.get("fails") or [],
                   "total": ck.get("total"),
                   "seg_n": ck.get("seg_n"),
                   "url": (self.last_render or {}).get("url"),
                   "name": (self.last_render or {}).get("name")}
        else:
            yield {"kind": "final", "check": None}

    def _user_message(self, user_text: str, images):
        """拼用户消息：纯文本 → 字符串；带图 → OpenAI 多模态 content 数组。

        图以 base64 data URI 内联进本轮请求。历史轮次只留文字标记（见 _load_chat），
        不重复发旧图——不然每轮工具循环都把全部历史图重传一遍，token 白烧。
        """
        if not images:
            return user_text
        mime_of = {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg",
                   "gif": "image/gif", "webp": "image/webp"}
        parts = [{"type": "text",
                  "text": user_text or "（用户只发了图没打字。看图理解他要什么，"
                                       "拿不准的先问，别猜。）"}]
        bad = []
        for p in images:
            ext = os.path.splitext(p)[1].lower().lstrip(".")
            mime = mime_of.get(ext, "image/png")
            try:
                with open(p, "rb") as f:
                    b64 = base64.b64encode(f.read()).decode("ascii")
                parts.append({"type": "image_url",
                              "image_url": {"url": f"data:{mime};base64,{b64}"}})
            except Exception:
                bad.append(os.path.basename(p))
        if bad:
            parts[0]["text"] += "\n（这几张图读取失败：%s）" % "、".join(bad)
        return parts

    def _drain(self):
        while self._events:
            k, d = self._events.pop(0)
            yield dict({"kind": k}, **d)

    def _call_tool(self, name: str, args: dict) -> dict:
        t = self.tools
        try:
            if name == "read_project":
                return t.read_project()
            if name == "write_script":
                return t.write_script(args.get("topic", ""),
                                       args.get("corpus", ""),
                                       float(args.get("target_sec") or 480))
            if name == "ingest":
                return t.ingest(args.get("source"))
            if name == "arrange":
                return t.arrange(args.get("policy", ""),
                                 float(args["target_sec"]) if args.get("target_sec") else None,
                                 args.get("orientation", ""))
            if name == "render":
                return t.render(args.get("t0"), args.get("t1"))
            if name == "review_shots":
                return t.review_shots(args.get("max_rounds", 2))
            if name == "make_voiceover":
                return t.make_voiceover(args.get("voice", ""),
                                        float(args.get("speed") or 1.0))
            if name == "check_cut":
                return t.check_cut(args.get("target_sec"),
                                   args.get("expect_seg_n"))
            if name == "preview":
                return t.preview(args.get("url", ""))
            if name == "propose_rule":
                return t.propose_rule(args.get("target", ""), args.get("name", ""),
                                      args.get("desc", ""), args.get("rule_file", ""),
                                      args.get("niche", ""))
            if name == "confirm_rule":
                return t.confirm_rule(args.get("id", ""), args.get("decision", "update"))
            # 试验零件通道（2026-11-26 拍板：先用后入库——造完直接渲染，成片审核后转正/丢弃）
            if name == "design_part":
                return t.design_part(args.get("name", ""), args.get("desc", ""),
                                     args.get("apply_js", ""),
                                     float(args.get("hold") or 2.0),
                                     args.get("kind", "效果"))
            if name == "promote_part":
                return t.promote_part(args.get("part_id", ""), args.get("note", ""))
            if name == "drop_part":
                return t.drop_part(args.get("part_id", ""), args.get("reason", ""))
            # 拆对标：和界面按钮同一实现（feed_ref.run），不再是"只许点按钮"的孤岛
            if name == "distill_ref":
                return t.distill_ref(args.get("link", ""), args.get("local", ""),
                                     args.get("track", ""))
            if name == "reverse_ref":
                return t.reverse_ref(args.get("link", ""), args.get("local", ""),
                                     args.get("track", ""))
            if name == "organize_library":
                return t.organize_library(
                    args.get("action", ""), ids=args.get("ids", ""),
                    tags=args.get("tags", ""), old=args.get("old", ""),
                    new=args.get("new", ""), name=args.get("name", ""),
                    members=args.get("members", ""), keep=args.get("keep", ""),
                    kind=args.get("kind", "part"), desc=args.get("desc", ""))
            if name == "manage_library":
                return t.manage_library(
                    args.get("action", ""), kind=args.get("kind", ""),
                    file=args.get("file", ""), workdir=args.get("workdir", ""),
                    name=args.get("name", ""), desc=args.get("desc", ""),
                    rid=args.get("rid", ""), on=bool(args.get("on")),
                    parts=args.get("parts", ""))
            return {"ok": False, "error": f"没有这个工具：{name}"}
        except Exception as e:
            return {"ok": False, "error": f"工具 {name} 异常：{e!r}"[:300]}


# ── CLI 自测：python -m ai.brain "把这期视频剪出来" ──
if __name__ == "__main__":
    import argparse
    import os
    HERE = os.path.dirname(os.path.abspath(__file__))
    ap = argparse.ArgumentParser(description="总调度自测（事件流打印到终端）")
    ap.add_argument("text", nargs="?", default="现在项目是什么状态？")
    ap.add_argument("--project", default=os.path.join(os.path.dirname(HERE), "_t", "longtest"))
    a = ap.parse_args()
    b = Brain(a.project)
    for ev in b.run(a.text):
        line = json.dumps(ev, ensure_ascii=False)
        print(line[:220], flush=True)
