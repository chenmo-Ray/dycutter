# 来源：github.com/vibe-motion/skills · wechat-2d-render（2026-04-27）/ remotion-candlestick（2026-07-25）
# 抓取自 raw.githubusercontent.com（2026-11-26）
# 进库去向：两个都先只落规则/模式层，渲染端零件待编排端数据链路补齐后再开（见 _进库决策.md）

# ── wechat-2d-render（微信聊天 2D 动效视频渲染）──

本质：独立仓库 github.com/sxhzju/wechat-2d，skill 只是个渲染壳（clone→pnpm→Remotion 渲染 ProRes 4444 透明底）。
对我们有用的不是它的壳，是场景本身：**微信聊天逐条弹出**这个画面语言。
→ 已按此模式蒸馏成 dycutter 零件 mt_chat_bubble（原生 DOM + __seek(t)，2026-11-26 进库）。

它的工程纪律（与我们渲染器同构，互为印证）：
- Animation state must be deterministic per frame（并行渲染帧序不定，禁 timer/可变游标/依赖上一帧）
- Frame-specific data built from {frame, fps, loop, sceneContext} —— 我们的等价物：__seek(t) + evalFrame

# ── remotion-candlestick（金融 K 线图动画，完整制作流程记录）──

可迁移要点：
1. 数据：Yahoo Finance Chart API 免费拿 OHLC（无 Key），存本地 JSON，渲染端 staticFile 加载——数据与渲染分离
2. Canvas 而非 DOM：蜡烛多时性能好；高 DPI 必须 dpr 适配
3. 入场动画：每根蜡烛 appearFrame = (i/(N-1))*revealEndFrame，错峰生长（growT=easeOutCubic(age/FADE)）+ 淡入
4. 蜡烛宽度自适应：slotW=plotWidth/visibleCount，clamp(MIN 0.6px, MAX 8px, slotW*(1-GAP_RATIO))，GAP_RATIO=0.28
5. 深色交易终端配色：阳线红 upBorder #e66767 + 半透明填充，阴线绿 #199e70（中国色规，与我们一致）
6. 进度节奏分段：开头 3% 快速建立基线 → 中间 90% 匀速揭示 → 结尾略减速

进 dycutter 需要先补的链路（缺一不做，避免"点了没反应"）：
- 编排端要能给段级 params（s.kline = [{o,h,l,c}...] 或数据文件路径）——现在 parts 只有 id 没有 params
- 渲染端 fx 分支（sceneHTML + seek）—— 模式已明确，等数据链路一起做
