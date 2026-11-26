# 视觉组件库：13_shuangge_daima_dapian

- 风格概括：黑底网格与暖橙强调的终端/测量仪器电影包装：用超粗黑体巨字、示波器波形、状态卡片、节拍数字卡和时间码角标，把内容伪装成一段被代码计算和测量的过程。

## 设计变量

- 颜色：#0a0a0a、#151515、#333333、#f3efe8、#ff4d14、#ef4a12
- 字体：中文标题：超粗黑体 Heavy/Black，字面方正、字距偏紧；英文与数据：等宽字体，全大写、小字号、宽字距；巨型数字：超粗无衬线或机械等宽数字，占画面一半以上
- 间距：四周约4%-6%安全边；角标、时间码贴边；主巨字居中或偏左；卡片之间留大间距并用连线串联；标注信息贴近所指对象。

## 组件

### hudCornerFrame（layout）
- 解决什么：给画面加监视器录制质感，统一品牌角标与帧号时间信息。
- 参数：
  - `logoText` (string) 默认 `爽哥说` —— 右上角品牌文字，前置橙色圆点
  - `accentColor` (string) 默认 `#ff4d14` —— 品牌圆点与强调色
  - `frameColor` (string) 默认 `#b8b8b8` —— 四角取景括号颜色
  - `showTimecode` (boolean) 默认 `True` —— 是否显示底部帧号与时间码
- 实现要点：四角用border画括号；右上放logo，左下/右下用等宽字排帧号时间码。
- 依据帧：frame_01

### promptParseBoard（layout）
- 解决什么：把一句输入拆成成功/错误两张状态卡，可视化解析判定过程。
- 参数：
  - `promptText` (string) 默认 `` —— 顶部终端输入框内的文本
  - `cardsData` (string) 默认 `[]` —— 卡片JSON：label、status(ok|err)、title、meta
  - `accentColor` (string) 默认 `#ff5a1f` —— 错误条、连线与光标颜色
  - `showConnector` (boolean) 默认 `True` —— 是否显示输入框到卡片的分叉连线
- 实现要点：CSS Grid排输入框与卡片，伪元素画橙色分叉连线与状态色条。
- 依据帧：frame_02
- ⚠️ 待确认：卡片入场顺序与停留时长待确认

### oscilloscopeWaveform（shape）
- 解决什么：把声音或公式变成示波器测量图形，强化代码生成感。
- 参数：
  - `formula` (string) 默认 `tanh(2 sin(2πf dt))·e^(-t/τ)` —— 右下角显示并驱动波形的公式文本
  - `startFreqHz` (number) 默认 `238` —— 波形左端起始频率
  - `endFreqHz` (number) 默认 `49` —— 波形右端结束频率
  - `glowColor` (string) 默认 `#ff5a1f` —— 波形辉光与频率标注颜色
- 实现要点：canvas绘网格后按公式逐点描线，shadowBlur做橙色辉光，叠加标注。
- 依据帧：frame_03
- ⚠️ 待确认：波形扫描时长与音频节拍同步点待确认

### giantNumberStomp（text）
- 解决什么：用满版纯色和超大数字做节拍重音，强调章节节点。
- 参数：
  - `value` (string) 默认 `8` —— 画面中央的超大数字或字符
  - `bgColor` (string) 默认 `#ef4a12` —— 满版背景色
  - `fgColor` (string) 默认 `#0b0b0b` —— 巨字颜色
  - `totalSteps` (number) 默认 `8` —— 底部分页方块总数，当前项反色
- 实现要点：满版纯色flex居中超巨字，底部方块分页器，入场随节拍缩放。
- 依据帧：frame_04
- ⚠️ 待确认：每拍停留时长与缩放幅度待确认

### megaValueGauge（text）
- 解决什么：用仪表式巨字、刻度和光条表现数值逼近/超出上限的高潮。
- 参数：
  - `labelText` (string) 默认 `震撼度 SHOCK` —— 顶部中英文标题
  - `value` (number) 默认 `0.97` —— 中央巨型数值
  - `maxValue` (number) 默认 `1` —— 刻度上限，用于计算光条长度
  - `overflow` (boolean) 默认 `False` —— 超量程时错位叠印橙色印章与大量数字
- 实现要点：垂直刻度+底部发光条衬托巨字；overflow时错位叠印橙色印章。
- 依据帧：frame_07
- ⚠️ 待确认：数字滚动/跳变动画时长待确认
