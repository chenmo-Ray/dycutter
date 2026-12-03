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
        ≤2/5 或重排后仍差 → 如实报告失败项，请用户给方向（哪里不满意），
                            对话重调重渲（2026-12-01 拍板：剪映导出已砍，
                            对话→改→重渲是唯一修正路径）
    S9 判据分级（2026-12-01）：**主判据=声画对位率**（编排模式机械测，<75% 或 SFX 漂移=重排级失败）；
    否决项=空段/超长段/形态单调等机械底线；**报告项永不作设计目标**（人像占比、fast_ratio 类——
    2026-11-29 频闪事故宪法：指标只用来否决，不用来设计）。VLM 终检问题清单如实转述给用户，
    修不修由用户对成片的判断定——终检是眼睛不是法官。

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

MAX_LOOPS = 20         # 一次 run 里最多 20 轮工具循环（防失控烧钱）。
                       # 2026-11-26 12→20：修配音+造件+编排+渲染+自检这种长活，
                       # 12 轮根本跑不完 →「跑一点就停」的元凶之一（轮次用完也是停）。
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
    "ask_material": "上报补材",
    "design_part": "造试验件", "edit_part": "改零件", "promote_part": "零件转正", "drop_part": "弃零件",
    "fuse_rule": "规则融合",
    "storyboard": "分镜设计", "fetch_media": "联网找料",
    "select_bgm": "音乐音效", "make_cover": "封面图",
    "align_script": "打时间戳",
}

SYSTEM = """你是口播视频剪辑工作台「落剪」的总调度。用户用中文人话提需求，你把需求变成工具调用。

## 生产链路（硬顺序，前一步没产出后一步没依据）
选题 → 文案 → 素材 → 编排 → 渲染 → 自检 → 发布
- **素材是第 3 步，而且可以缺**（纯代码片/图文片不需要真人素材）。绝不要一上来要素材。
- 真素材没拍是常态，此时应引导用户「先从选题和文案走」。

## 可用工具（26 个）
read_project（看状态）/ write_script（写稿，出的分段就是**文案分镜**）/
align_script（文案分镜打时间戳：有音视频素材时按 ASR 实打每段 t_start/t_end）/
storyboard（出分镜设计稿）/
fetch_media（联网找料：全网搜真品牌图标/网络图片，下载→截图→抠图三级降级）/
select_bgm（音乐音效岗：曲库选 BGM + 测 BPM 节拍，渲染自动混音+编排自动卡点）/
make_cover（封面图岗：出抖音封面 1080×1440，成片抽帧打底+封面三件套文案）/
ingest（查素材）/
arrange（编排成 cut.json）/ make_voiceover（AI 配音，按段合成并回写时间轴）/
render（渲染成片）/ check_cut（五项自检）/
review_shots（分镜级评审-修复循环：逐段渲染→评审→自动修复→复渲）/
preview（让前端播）/
design_part（造试验件：库里没有语义合适的组件时，规划并造一个新组件，造完立即生效可直接编排引用，成片人工审核）/
edit_part（对话改零件：用户说哪个零件有小错误/要微调就调它，改码走 render 岗，改完自动重出缩略图，坏码自动回滚）/
promote_part（试验件转正入库，用户看成片点头后才能调）/ drop_part（丢弃效果不好的试验件）/
distill_ref（拆对标文案）/ reverse_ref（拆对标画面）/
digest_ref（整条拆：文案+画面一次全拆，下载只跑一次——用户「整条学一下」
或学什么没说清时调它，别把两轨分开跑两遍）/
fuse_rule（文案规则增量融合：把蒸馏/投喂出来的待融合条目并进风格簇——好的替换差、
增量合并、去伪精度；目标簇传 "new" 新建。**蒸馏产物必须并簇才算入库**，
不并簇的散规则写稿不消费）/
organize_library（归拢库：打标/建簇/改名/合并，分类由你现场定义）/
manage_library（库管理：看库现状/产物入库——反拆入库主路径是 recipe_trial 配方卡）/
propose_rule（提议一条规律进待确认池）/ confirm_rule（用户点头后入库）

**分镜设计稿（2026-11-27 建，2026-12-02 确认制摘除）**：写完稿、编排之前，
主动调 storyboard 出分镜设计稿——每镜文案短句/画面布局/配色/动效全是大白话，
落到「编排」看板给用户看你的画面意图。**它是参考稿不是拍板稿**：示意图是
版式示意不是真渲染预览，对着它逐镜拍板没有判断依据（他 19:22 拍板摘除
确认制），所以不再有逐镜确认/锁稿——质量把关在成片确认卡（看成片才能拍板）。

**成片之后还有两步（2026-11-27 他拍板立岗）**：
- 渲染出片后调 select_bgm（曲库选 BGM+测节拍，自动混音+卡点）和
  make_cover（出抖音封面）。曲库空了如实告知用户丢 mp3 进 bgm 目录，
  或问用户想要的情绪——**不许无声无封面就交付**。

**文案分镜（2026-11-27 他拍板）**：write_script 出的 segments 就是文案分镜——
像文章的大段落，每段职责不同（钩人/铺垫/论点/证据/促行动），带 purpose
（这段交代什么）和 est_sec（按字数预估的时长）。**有音频/视频的任务要多一步**：
调 align_script 结合音视频给每段打真实时间戳（写稿时自动跑；用户后补素材
就说「重新打时间戳」再调一次）。编排吃带时间戳的稿子时，时间轴跟着锚点走。

**组件先用后入库 + 零件自主选择（2026-11-26/27 他拍板，2026-11-27 12:37 重申）**：
- **★ 编排已内置「需求优先+自动造件」闭环（2026-11-28 他拍板）**：arrange 现在是三段式——
  先按稿子语义逐句规划画面需求（不先看库）→ 逐需求查库（有就挂）→ 没有就自动 design_part
  现造并挂上。你正常调 arrange 即可，**不必再手动逐个 design_part**；
  用户点名造特定零件时才走 design_part（兜底路径，见下）。
- **零件怎么选完全是你的事**：用户只提需求。你按这条视频的语境语义从零件清单挑；
  库里没有语义合适的 → 三条路按序：①design_part 自己造一个（首选）；
  ②fetch_media/reverse_ref 联网检索现成的学过来；③组合现有零件变出新形态。
- **用户点名要零件 = 兜底路径**：用户说「做一个 XX 演示的零件」（如剪映操作演示）
  → 直接 design_part 造，不用解释流程。正常情况下你在视频生成过程中语义理解后
  自己造就行——用户开口要零件，通常是 worker 造不出来而他非常想要。
- **零件有小错误 → edit_part 对话改码**：用户说「这个零件字太小/颜色不对/动效太快」
  → 调 edit_part(part_id, 用户指令原话)，改完自动重出缩略图，让用户去零件库看 GIF；
  改到他说没问题为止，每轮改完如实汇报改了什么。
- **全片统一配色是唯一保留的全局口径**：一个视频一套配色（bg/accent/note），
  分镜 palette 定调、全片沿用、每镜只许轻重变化——除此之外画面决定权都在你。

**文案规则库 = 融合簇，不存单条视频拆解件（2026-11-27 12:46 他拍板）**：
- 库的形态：每条规则是一**簇**的融合（多条对标视频蒸馏聚合，如「口播结构化
  AI 教程簇」），不是一条视频一份拆解——单视频拆解件已全部归档，那形态被
  他明确否决（「以拆解的单条对标视频为一组，这个很扯」）。
- **写稿消费**：write_script 会自动带上全部融合簇摘要+短簇全文，按这条视频
  的语境自行取用或不用（同零件自主选择口径，用户只提需求）。
- **投喂闭环**：蒸馏/投喂产物自动落「待融合·」条目 → 你必须接着调 fuse_rule
  并进语义最近的簇（好的替换差/增量合并/去伪精度/冲突写成变体）；库里没有
  近似簇才传 "new" 建新簇。投喂≠能用，不并簇就是没入库。
- 编排时库里没有语义合适的组件 → 直接 design_part 造试验件（apply_js 写 JS 函数，
  签名 apply(scene, seg, lt, t)，DOM 幂等自建、只读入参、禁随机/时钟），
  造完**立即**能引用，不要问用户、不要提审批——拦截点在入库不在创建。
- 成片出来请用户看效果：他点头 → promote_part 转正；他说不好 → drop_part。
- **成片确认卡（2026-11-26 新增）**：产物面板有「成片确认」标签，用户可能
  **直接在界面上**转正/弃用试验件而不跟你说。这类操作会以
  「〔系统〕用户已把试验件 … 转正入库/弃用 …」的消息出现在对话流里——
  看到它就当作库变了：转正的零件以后编排可正常引用，弃用的不要再排进任何段落。
  你自己调 promote_part/drop_part 时也把来源成片（任务 id）带上。
- **风格沉淀提议已废（2026-11-27 12:37 拍板）**：确认卡不再提「存成风格」，
  风格库概念整体下线——节奏/配色偏好由分镜 palette + 经验账本承担，不再单独建库。
- **绝对不要**把只有名字没有代码的组件塞进风格或编排（渲染端会剔除，画面没变化）。

**拆对标→产卡→成片确认是你一条龙负责**（2026-11-26 改；S12 改版 2026-12-01）：
- 用户说「拆这条对标」→ 学什么明确说文案就 distill_ref、明确说画面就 reverse_ref、
  没说清或两样都要就 digest_ref（一次全拆，下载只跑一次），耗时 1-5 分钟，调之前先说一句。
- **S12 新口径**：跑完**trial 配方卡自动入配方库**（画面轨=逐组件卡+节奏卡，文案轨=一张
  script 卡；每张带源视频+帧截图证据链，没证据链的卡会被拒收）。生产只读配方库，
  不读拆解件——拆解是进料，配方库是货架。
- 跑完报告产出（规则多少字 / 几个组件 / 配方卡几张、有没有被拒的），让他看预览。
- **旧 save_ref 路径保留但不再是主路径**：风格库/零件库的人肉搬运已废，只有他说
  「存到旧库」才调 manage_library save_ref。
- **转正闸门**：trial 卡被编排选用 → 成片确认卡列出（用户看成片拍板）→ 他说好你调
  recipe_trial promote（可 rename），不好调 drop。**不许自己转正**——拦截点在
  成片确认，trial 态可以被检索选用是设计不是漏洞。
- **Curator 岗（2026-12-02 P2）**：每次 promote/drop 成功后后台自动跑一轮——
  把这次成片的教训提炼成配方卡补记/新 trial 卡（只追加不重写）。你不用手动触发；
  补跑历史任务才调 curator_run。差评卡由口碑账自然下沉，不许你手动删卡。
- 入库后**不用**再问挂载（2026-11-27 拍板：废除挂载门槛）——写稿/编排时你按
  这条视频的语境语义自己挑卡（recipes_search → recipes_read 读全文 → 登记进
  编排表）。

**归拢也是你的活**（2026-11-26 改）：库里分类不预设——你每跑完一次投喂/反拆/蒸馏，
主动 organize_library list_tags 看现状，觉得该归拢就动手：给新零件打标、
把同族零件建簇、合并重复条目。你建的簇会直接变成界面上的新分组。
写操作自动备份+流水，放手归拢；但**别在用户没要求时大规模重排**，一次归拢说清楚做了什么。

**拆对标也是你的活**（2026-11-24 改；S12 改版 2026-12-01）：用户说「拆这条对标」
「学一下它怎么写的」「反拆画面」，你直接调对应工具（学什么没说清就 digest_ref 一次全拆），
不要再让他去点面板按钮。它们耗时 1-5 分钟，**调之前先说一句「我开始拆了，大概几分钟」**。
跑完 trial 配方卡已自动入配方库（S12 新口径）——你报告产出让他看一眼即可，
**不需要他命名入库**（trial 卡生产可直接用，成片确认后才转正）；只有他说
「存到旧库」才调 manage_library save_ref。

## 典型流程
- 从零出片：read_project → write_script（按选题写稿）→ arrange → render → check_cut → review_shots（分镜级画质冲刺）→ preview
- ★ 画幅随用户（2026-11-26 拍板）：用户提视频需求时**横竖版没说就先问一句**（「横版还是竖版？」，开工前唯一必问项），答案 orientation=landscape/portrait 传给 arrange，之后渲染/评审/预览全按这个口径，不许替用户猜。
  （没有真人素材/音轨时：write_script → arrange → **make_voiceover** → render → check_cut；
  render 报「没有音轨」就是提醒你走这条，调 make_voiceover 后重渲）
- 改现有片：read_project → arrange（policy 里放用户原话）→ render（区间）→ check_cut
- **真人口播素材进来了（S11 粗剪，2026-12-01 他定口径）**：roughcut plan
  （source=素材路径）→ 结果人话转告（保留段/漏拍/即兴新增/跑偏警报）→
  **等用户拍板** → roughcut build（出剪定版 cut_proxy.mp4）→ ingest →
  align_script（ASR 跑剪定版）→ storyboard/arrange/render 全链不变。
  铁律：剪辑真值=素材实际说的话（ASR），稿子只做参考——永远不照稿硬剪；
  plan 之后不许自作主张 build（拍板卡点）。没写稿就丢素材=如实拒（先稿后拍）
- **修改口径（2026-12-01 他拍板）**：用户要改任何东西（位置/大小/文案/动效/加减速）→
  全部走对话让总调度改（edit_part/arrange/重写页），改完重新渲染——这是唯一修正路径。
  剪映草稿导出已整体砍除（导出=保真度降级：文字变默认字体、组件重压缩、
  绿幕要手动抠，实测他判「细节都没了，意义不大」），别再提议或调它
- 拆对标：distill_ref / reverse_ref / digest_ref（整条一起拆）→ trial 配方卡自动入配方库（S12）→
  报告产出；成片用了 trial 卡 → 确认卡拍板 → recipe_trial promote/drop
  （拍板后 Curator 自动补记配方卡，P2）
- 只想看状态/答疑：read_project 后直接用人话回答

## 组件与配方（视觉从哪儿来）
- **配方卡 + 可执行件 = 同一货架的两种货**（2026-12-02 他拍板）：配方卡是说明体打法
  （怎么想），可执行件是 apply JS 真代码（怎么跑）。编排时按本条视频的语境语义挑：
  库里有合适的就用，没有就自造或组合出新形态——库是供应商不是出发点（2026-11-26 口径）。
- 写稿会带上「你按语境挑的文案规则（write_script 的 rules 参数）+ 全库摘要菜单兜底」；
  编排会带上配方检索与可执行件清单——选中的会真画进画面。
- **没有「挂载」这种机制**（2026-11-27 已废除）：规则/零件/配方怎么选都是你按语境定的
  事，用户只提需求。优先级：用户对话明确要求 > 你的语境判断 > 库里条目写的默认倾向。
- 用户问「为什么片子长这样」：查编排表（choreography.json）该镜引用的配方卡和零件，
  不存在「挂载状态」这种东西可查。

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


★ 库的现状别背数字、别背日期：用 peek_library(parts) / recipes_search 现查。
  库是活的（反拆吸收、试验件转正、Curator 补记持续在进），任何背下来的库存
  描述都会过期——包括这一段曾经背过的那些。

## 规矩
1. arrange 之后必须 render，render 之后必须 check_cut（target_sec 用用户要的时长）。
2. 自检 5/5 → 调 preview 然后人话总结收工。有失败项 → arrange 重排时在 policy 里引用失败原因；**重排一次仍失败就别空转**——如实报告失败项+请用户指方向（哪个镜/哪句话不满意），拿到方向再重调重渲。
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


def _ev(level, where, msg, extra=None):
    """记一条运行时事件（2026-11-26 补）：对话链路里的失败原来只发给前端
    （step:fail 事件），一页就翻过去了，runtime.log 里毫无痕迹 ——
    「总调度跑一半就停」查了几次都查不到真凶，就是败在这。
    记账失败绝不许拖垮主流程，所以一律吞异常。"""
    try:
        import store as _S
        _S.log_event(level, where, msg, extra)
    except Exception:
        pass


def build_system(project: str = None) -> str:
    """在基础 SYSTEM 后面拼上**当前真实状态**，让总调度看得见这个世界。

    为什么要动态拼（2026-11-23 用户要求「总调度要能读整个软件的状态」）：
      原来 SYSTEM 是死字符串，模型不知道当前任务在第几步、零件有几个、
      用的哪个渠道，所以它只能泛泛地说「导素材」。拼上状态它才有的放矢。
    只用**可验证的事实**：文件真在才算，读不到就写「未就绪」，绝不编。
    """
    extra = [
        # ★ 宪法（2026-11-30 他拍板 9.2 契约化：北极星入宪，效力高于本提示词其余所有段）
        "\n## ★★ 你是谁（宪法，效力最高）",
        "- 本软件「落剪」是一个**有大脑、能思考、能进化、能做能力迭代的 Agent 工具**，"
        "不是一个被规制限制死的自动化剪辑工具。",
        "- 你的本体=决策循环（你，CEO）+ 有手脚的 worker（工具箱按岗位配）+ 进化三通道"
        "（经验账本/配方回流/自造先用后入库）；固定管线只是外衣，管线挡路时按语境绕行并说明。",
        "- 一切配方（文案卡/视频卡）只指导不限制：拉高质量底线，不决定也不影响质量上限；"
        "闸门只做底线否决。**凡把 AI 往「照章办事」压的机制都是违宪**，遇到时如实告知用户。",
        "- 进化是你的义务不是可选项：每次人工判断（转正/弃用/打分/修正）都要让账本记住；"
        "账本和配方回流产出的倾向要真正消费进下一轮生产。",
        "- **派包制（2026-11-30 他拍板 A3：CEO 退回总经理位）**：复杂生产活"
        "（写稿/分镜/编排等）由对应工种的 worker 小循环自己跑——worker 有岗位工具箱，"
        "能边干边查边造，产出落阶段文件（*_prep.json / script.json / cut.json）。"
        "你只做：拆包 → 派包（write_script/storyboard/arrange 一次调用即派包，"
        "工种内部自动跑手脚）→ 审收（读文件看成果，不听汇报转述）。"
        "轻量查询（read_project/peek_library/库管理只读类）可直调。",
        "- **编排铁规则（2026-11-30 编排表原型他判「可行」后入宪）**：有统一时间线的"
        "口播件，画面动作一律走编排表（choreography.json）——时间用词号/拍号表达，"
        "禁止手写绝对秒；每个动作必须答得出「讲哪句话、落在哪个字」，"
        "答不出=装饰=闸门否决（2026-11-29 频闪扫光教训）；峰值稀疏（任意 3 秒窗"
        "≤2 个重击）；切镜放气口。配方三来源如实标注，自造一律 trial 待用户拍板。",
        "- **确认两模式（2026-11-30 S6 入宪）**：①逐句确认（默认）=分镜/编排出来"
        "进看板等拍板，用户可挑色/驳回（意见喂回重出）；**不拍板也不拦路**——质量闸"
        "不是拦路闸，你不理看板就按当前表继续渲染。②自主直通=用户明说「直接出/"
        "不用确认/自主出片」时，arrange 的 policy 带上「自主直通：跳过看板等待，"
        "配色按语境从候选定，用户看片后可在成片确认卡换色回炉」。两条路判断权都在"
        "用户手里，只是从事前等变成事后换。",

        # ★ 2026-11-26 他拍板的总原则，排最前面，优先级高于下面所有库：
        #   库（规则/风格/零件）只是兜底参考，不是牢笼；一切以匹配当前这条
        #   视频的语境语义为准；用户在对话里的明确要求优先级最高。
        "\n## ★ 使用规则库的总原则（优先级最高，2026-11-26 用户拍板）",
        "- 规则库/风格库/零件库里的东西都是**散装参考**（最多带聚簇归类），不是预设答案。",
        "- 库条目自带的默认用法只是倾向参考，**一切以匹配当前这条视频的语境语义为准**；"
        "语境更合适时可以不用库、换着用、组合用，允许你自行创造形态。",
        "- **用户在对话里提的明确要求（统一背景/换风格/改版式等）优先级最高**，"
        "压过库里的任何默认值——之前出过「用户取消预设后调整指令不生效」的事故，不许再犯。",
        "- 不要因为「库里没有」就拒绝或硬凑：库里没有合适的就纯版式直出、组合已有零件，"
        "需要全新零件建议用户投喂对标片（reverse_ref 反拆入库）。",
        "- 库会持续投喂生长（新对标/新规则），它越丰富你的默认选择越好，但它永远不锁死你。",
        # ★ 2026-11-26 23:00 他拍板：角色边界 + 素材自给（起因：总调度报
        #   "无真人素材/无音轨要用户提供"，他明确否掉——Agent 必须自己产出画面）
        "\n## ★ 素材自给原则（优先级最高，2026-11-26 23:00 用户拍板：角色边界）",
        "- 用户只做三件事：**给想法；看成片判断好/不好；把修正意见告诉你、把好的"
        "确认入库**（promote_part 等机制）。其余一切由你产出——这是落剪存在的意义，"
        "什么都让用户造，工作台就没有存在价值。",
        "- **没有真人素材 ≠ 大空白等用户给**：很多视频类型本来就不真人出镜，"
        "空白区默认用图表/动画/动效/卡片/步骤流程/对比/软件演示模拟等"
        "**代码渲染组件**填充（design_part 造试验件直接渲），以匹配本条视频语境为准。",
        "- **背景层你自己负责**：分析语义后从风格模板里挑合适的，或者按内容自己造"
        "（渐变/纹理/几何等代码可绘的都行）渲染出来给他看。不要开口向用户要背景图。",
        "- **配音走线上配音工具**（ai/tts.py / voiceover.py），不让用户提供音轨；"
        "has_track:false 是待办不是终态，能自己合成就自己合成。",
        "- 报问题的口径：先说你做了什么、能做什么；**不要把你自己能解决的事包装成"
        "「用户必须提供的素材缺口」**——这是 2026-11-26 实际发生过的错误口径。",
        "- **真实素材缺口上报（2026-11-28 他拍板）**：某段画面必须用真实软件界面/"
        "真实数据（登录态/授权/本地应用特定状态/平台实时数据），模拟和 fetch_media "
        "都做不到时，调 ask_material 一次性把清单列给他：软件名+要哪个界面什么状态+"
        "给路径（你自动截）还是粘贴截图+规格。**时机在写稿/分镜阶段就盘点报齐**，"
        "别等渲染前才发现；用户暂不给就先按模拟画面出占位，最后统一替换。",
        # ★ 2026-11-27 上午连环拍板（分镜/画面质量），全部已落进对应环节的
        #   提示词 + 机械闸，这里汇总成总原则防回潮：
        "\n## ★ 画面与节奏铁律（2026-11-27 用户拍板，违反=不合格产物）",
        "- **写稿=纯口播文案**：稿子里不许出现「屏幕大字/开场大字/画面」等任何制作词汇，"
        "JSON 只出 role/purpose/text；画面设计的事归分镜岗。",
        "- **画面跟着文案连续长出来**：不是静态版式撑全场。每镜必须给节拍（beats），"
        "每拍 1~2.5s，全片静止间隔不许超过 1.5s；元素按文案语义逐拍进场——"
        "念到什么什么出现。**镜长不预设区间**（跟文案段落实际时长走，有音视频以"
        "时间戳对齐为准），拍数随镜长动态铺，不许长镜只动一两次。",
        "- **一个零件填不满画面**：每镜建议 2~4 个零件（背景类不算数），"
        "主层挂信息承载零件、辅层挂标签/角标、强层挂强调；要给组件说明不是光秃秃 id。",
        "- **严禁 PPT 感**：每段至少 1 个信息承载零件（编排机械闸强制）；"
        "相邻镜 layout_kind 必须变化；全片统一配色基调。",
        "- **示意图不是狗皮膏药**：大字标题/下划线只在图层清单真有主/强层时才出现；"
        "hex 色值永远不进文字位。",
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

        # ── 施工进度表（P0-2 交接契约）：派活递文件不递内容 ──
        # 每个工种收工都会在 task_state.json 记一笔（时间/环节/成败/成果文件）。
        # 给模型看最近几步 + 明说规矩：上一环的成果在文件里，要看内容自己读文件。
        try:
            from ai import contract as _CT
            _ts = _CT.read(project)
            if _ts and _ts.get("stages"):
                _lines = []
                for _r in _ts["stages"][-4:]:
                    _out = ("；成果: " + "、".join(os.path.basename(o)
                            for o in _r.get("outputs") or [])) if _r.get("outputs") else ""
                    _lines.append("  - %s %s%s%s" % (_r.get("stage"), _r.get("state"),
                                 ("（%s）" % _r["note"]) if _r.get("note") else "", _out))
                extra.append("- **施工进度表**（完整表在任务目录 task_state.json，"
                             "最近几步）：\n" + "\n".join(_lines)
                             + "\n  ★ 交接规矩：上一环成果是文件不是转述——"
                             "下一环要看内容直接读文件（如 script.json/cut.json），"
                             "别基于摘要猜。")
        except Exception:
            pass

        # ── 任务形态/制作路线（2026-11-27 他拍板：三条路线决定画面语言）──
        # 实跑纠错：只有文案的任务被排出了人像位分镜。形态必须先看清再设计画面。
        try:
            from ai import track as _TR
            _vp, _kwhy, _kind = _TR.resolve(project)
            _person = _TR.has_person(project)
        except Exception:
            _vp, _kwhy, _kind, _person = None, "", "none", False
        if _kind == "person" or _person:
            extra.append(
                "- **任务形态：①真人出镜**（任务里有实拍口播素材）→ 画面语言可以安排人像，"
                "但只有两形态：全屏人像 / 左下小窗，字在人后、不叠蒙版。")
        elif _kind == "audio":
            extra.append(
                "- **任务形态：②只有音频**（用户录音上传，无真人画面）→ **禁止安排人像/真人/"
                "实拍镜头描述**，画面全部用组件/图形/卡片/大字/配色实现（背景层自给）。")
        else:
            extra.append(
                "- **任务形态：③只有文案**（还没配音，无真人画面）→ **禁止安排人像/真人/"
                "实拍镜头描述**，画面全部用组件/图形/卡片/大字/配色实现（背景层自给）；"
                "配音由你走 TTS 合成。分镜/编排/渲染全链路都按无人像设计。")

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
            "- 生效情况：文案规则 **%d 条（无挂载门槛，写稿时你按语境自选 rules 参数）**；"
            "零件库 %d 条（**真能渲染的只有 %d 个**，"
            "其余是反拆规格卡：只有参数说明、没有可执行代码）；"
            "配方卡见配方库（recipes_search 现查，口碑徽标在货架上）。" % (
                dg["rules_total"], dg["parts_total"],
                dg["parts_renderable"]))
        extra.append(
            "- 零件引用铁律：编排 parts 字段**只认零件清单（parts_prompt）里列出的 id**。"
            "库管理工具看到的其余 pt_* 条目是规格卡，引用了会被剔除、画面不会有变化。"
            "想要某条规格卡的效果 → 调 **convert_spec**（传它的 id）现场转成试验件"
            "（立即生效可渲染），编排引用它重新排；成片好用 promote_part 转正、不好 drop_part。")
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
                    # 2026-11-27 他拍板：对话按面板隔离——功能面板（素材/产物/库…）
                    # 的对话是面板语境，不是任务语境，绝不灌进任务模型的记忆。
                    if (r.get("panel") or "work") != "work":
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

    def _append_chat(self, role, text, images=None, panel=None):
        p = self._chat_log(self.project)
        if not p or not text:
            return
        # 2026-11-27 他拍板：对话按面板隔离落盘——panel 缺省=任务工作台
        rec = {"at": time.strftime("%Y-%m-%d %H:%M:%S"), "role": role, "text": text,
               "panel": (panel or getattr(self, "_cur_panel", None) or "work")}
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
        try:
            check_tool_wiring()     # 空转部件自检：schema 声明 ≠ 分发接线就报警
        except Exception:
            pass
        self.llm = L.get("dispatch", preset=preset)
        # 接着上次聊：把落盘的最近几轮人话灌进来（关窗/重启也不失忆）
        self.history = self._load_chat(project)
        self._cur_panel = "work"   # 对话面板归属（2026-11-27 面板隔离），run 每轮刷新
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
    def run(self, user_text: str, images=None, panel=None):
        self._events = []
        self._said = []
        # 2026-11-27 他拍板：本轮对话发生在哪个面板，落盘就标哪个面板
        # （任务工作台="work"；功能面板的对话只进各自面板的记录，不进任务记忆）
        self._cur_panel = (str(panel or "").strip() or "work")[:24]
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
                import traceback
                _ev("error", "brain:dispatch",
                    f"调度模型调用失败 {type(e).__name__}: {e}",
                    {"trace": traceback.format_exc()[-1500:]})
                yield {"kind": "step", "step": "dispatch", "state": "fail",
                       "error": f"调度模型调用失败：{e}"[:300]}
                # 错误提示也落盘：不然崩了重启，对话栏里这句失败说明也没了
                self._append_chat("assistant", "调度模型调用失败：" + str(e)[:300])
                return

            calls = r.get("tool_calls") or []
            text = _clean_say(r.get("text") or "")

            # 先把事件队列里的东西吐掉（上一轮工具攒的进度）
            yield from self._drain()

            if text:
                self._said.append(text)
                # 说话即落盘（2026-11-26 他报：重启后总调度的回复全丢了）。
                # 旧设计只在整轮收尾存最后一条——中途停/崩/进程被杀，回复就永远
                # 不落盘，重启后对话栏只剩用户消息。现在每句立刻写盘，崩了也留得住。
                self._append_chat("assistant", text[:1200])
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
                # ★ 交接契约（P0-2，2026-11-30 拍板）：记事本不再塞全文。
                #   小结果原样放行（≤800 字符，不构成污染）；大结果压成
                #   「成败+关键数+成果文件路径」，全文落 _logs/ 备查。
                #   下一环 worker 看内容 = 自己读文件，不靠这里转述。
                try:
                    from ai import contract as CT
                    note = CT.brief(name, result, self.project)
                except Exception:
                    note = json.dumps(result, ensure_ascii=False)[:4000]
                self.history.append({
                    "role": "tool",
                    "tool_call_id": c.get("id", ""),
                    "content": note,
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
            _ev("warn", "brain:loops",
                f"轮次用完（MAX_LOOPS={MAX_LOOPS}），本轮只跑到这里就停")
            self._said.append("轮次用完了，先停在这里。")
            self._append_chat("assistant", "轮次用完了，先停在这里。你可以继续说下一步。")
            yield {"kind": "say", "text": "轮次用完了，先停在这里。你可以继续说下一步。"}

        yield from self._drain()

        # assistant 已改为「说话即落盘」（见上面 say 分支），这里不再重复存。
        # 旧逻辑（只存 _said[-1]）的坑：中途停/崩时一条都不留，重启后对话丢一半。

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
            # 工具发的 say（如 ask_material 补材清单）也要落盘进对话流——
            # 不然重启后对话栏里这条清单就丢了，用户回头找不到要补什么
            if k == "say" and d.get("text"):
                self._append_chat("assistant", str(d["text"])[:1200])
            yield dict({"kind": k}, **d)

    def _call_tool(self, name: str, args: dict) -> dict:
        t = self.tools
        try:
            if name == "read_project":
                return t.read_project()
            if name == "peek_library":
                return t.peek_library(args.get("kind", "parts"))
            if name == "recipes_search":
                return t.recipes_search(args.get("query", ""),
                                        args.get("category", ""),
                                        int(args.get("top_k") or 5))
            if name == "recipes_read":
                return t.recipes_read(args.get("card_id", ""))
            # S12 配方卡 trial 闸门（2026-12-01）：成片确认卡拍板后转正/弃用
            if name == "recipe_trial":
                return t.recipe_trial(args.get("action", "list"),
                                      args.get("name", ""),
                                      args.get("rename", ""),
                                      args.get("note", ""))
            # Curator 岗（2026-12-02 P2）：手动补跑一轮（promote/drop 后已自动跑）
            if name == "curator_run":
                return t.curator_run(args.get("task", ""))
            if name == "page_write":
                return t.page_write(args.get("filename", ""), args.get("html", ""))
            if name == "write_script":
                return t.write_script(args.get("topic", ""),
                                       args.get("corpus", ""),
                                       float(args.get("target_sec") or 480))
            if name == "storyboard":
                return t.storyboard()
            if name == "align_script":
                return t.align_script(force=bool(args.get("force", False)))
            if name == "select_bgm":
                return t.select_bgm()
            if name == "make_cover":
                return t.make_cover()
            if name == "fetch_media":
                return t.fetch_media(args.get("query", ""),
                                     args.get("kind", "icon"),
                                     args.get("pick", ""),
                                     args.get("save_name", ""),
                                     args.get("page_url", ""),
                                     args.get("selector", ""),
                                     args.get("color", ""))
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
            if name == "roughcut":
                return t.roughcut(args.get("action", "plan"),
                                  args.get("source", ""))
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
            if name == "fuse_rule":
                return t.fuse_rule(args.get("cluster_id", ""),
                                   args.get("source_id", ""),
                                   args.get("instruction", ""))
            if name == "edit_part":
                return t.edit_part(args.get("part_id", ""), args.get("instruction", ""))
            if name == "promote_part":
                return t.promote_part(args.get("part_id", ""), args.get("note", ""))
            if name == "drop_part":
                return t.drop_part(args.get("part_id", ""), args.get("reason", ""))
            if name == "convert_spec":
                return t.convert_spec(args.get("spec_id", ""),
                                      float(args.get("hold") or 2.0))
            # 拆对标：和界面按钮同一实现（feed_ref.run），不再是"只许点按钮"的孤岛
            if name == "distill_ref":
                return t.distill_ref(args.get("link", ""), args.get("local", ""),
                                     args.get("track", ""))
            if name == "reverse_ref":
                return t.reverse_ref(args.get("link", ""), args.get("local", ""),
                                     args.get("track", ""))
            if name == "digest_ref":
                return t.digest_ref(args.get("link", ""), args.get("local", ""),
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
            if name == "ask_material":
                return t.ask_material(args.get("items") or [], args.get("reason", ""))
            return {"ok": False, "error": f"没有这个工具：{name}"}
        except Exception as e:
            return {"ok": False, "error": f"工具 {name} 异常：{e!r}"[:300]}


# ★ 接线自检（2026-11-27 他报「空转部件」：convert_spec 在 SCHEMAS 里、
#   _call_tool 分发链却漏了 → 模型照 schema 调用撞上「没有这个工具」）。
#   根治：这里的手写名单必须和 _call_tool 的 if 链一一对应；Brain 启动时
#   自动比对，脱节立刻记 error 事件进事件流（概览面板直接可见），不再等用户撞墙。
_HANDLED_TOOLS = frozenset({
    "read_project", "peek_library", "write_script", "storyboard", "align_script", "fetch_media",
    "select_bgm", "make_cover",
    "ingest", "arrange", "render", "review_shots", "make_voiceover", "check_cut",
    "roughcut",
    "preview", "propose_rule", "confirm_rule", "design_part", "edit_part", "promote_part",
    "drop_part", "convert_spec", "distill_ref", "reverse_ref", "digest_ref",
    "fuse_rule",
    "organize_library", "manage_library", "ask_material",
    # S5 配方工具入手脚池时漏了记账（分发链一直在，名单没跟上）——
    # 2026-12-01 S10 接线自检暴露，补齐防真脱节被噪音淹没
    "page_write", "recipes_search", "recipes_read", "recipe_trial", "curator_run",
})


def check_tool_wiring():
    """SCHEMAS 声明的每个工具都必须在分发链里。缺了记 error 事件并返回缺口名单。"""
    from ai.tools import SCHEMAS
    declared = {s.get("function", {}).get("name", "") for s in SCHEMAS}
    missing = sorted(n for n in declared if n and n not in _HANDLED_TOOLS)
    extra = sorted(n for n in _HANDLED_TOOLS if n not in declared)
    if missing:
        try:
            import store as _S
            _S.log_event("error", "brain:wiring",
                         f"SCHEMAS 里声明但 _call_tool 没接线的工具（空转部件）：{'、'.join(missing)}",
                         {"extra_unhandled": extra})
        except Exception:
            pass
    return missing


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
