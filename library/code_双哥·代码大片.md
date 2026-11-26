# 视觉组件库：双哥·代码大片

- 风格概括：黑底工程网格上，用终端分析卡、发光波形、HUD 角标和满版粗体大字形成代码仪器化视觉。

## 设计变量

- 颜色：#0B0B0B、#161616、#2B2B2B、#F2EDE4、#FF4B12、#FF6A1A
- 字体：标题用超粗压缩无衬线黑体；数据和代码用等宽字体；中文与英文数字混排时字重对比强烈
- 间距：主体居中，外边距约 4%–6%；元素沿网格对齐，顶部和底部保留 HUD 信息条。

## 组件

### engineeringGrid（shape）
- 解决什么：提供技术界面底纹和统一对齐参照，营造代码/仪器空间感。
- 参数：
  - `cellPx` (number) 默认 `96` —— 主网格单元格尺寸
  - `lineColor` (string) 默认 `#2B2B2B` —— 网格线颜色
  - `accentGlow` (string) 默认 `#FF4B12` —— 局部橙色辉光颜色
  - `showMinor` (boolean) 默认 `true` —— 是否显示次级细网格
- 实现要点：CSS 用两层 linear-gradient 画网格，radial-gradient 加橙色暗角。
- 依据帧：帧2（文件名未提供）
- ⚠️ 待确认：缺网格随镜头运动的速率和透视参数

### hudCornerBracket（shape）
- 解决什么：给画面加取景器边框和固定品牌位，建立监控录制感。
- 参数：
  - `bracketLen` (number) 默认 `28` —— 四角 L 形线长度
  - `accentColor` (string) 默认 `#FF4B12` —— 品牌前圆点颜色
  - `brandText` (string) 默认 `` —— 右上角品牌文字
  - `showTimecode` (boolean) 默认 `true` —— 是否显示帧号时间码
- 实现要点：四角伪元素画 L 形线，右上角用橙点加品牌文本。
- 依据帧：帧1（文件名未提供）
- ⚠️ 待确认：缺角标精确边距、线宽和时间码格式

### promptParseBoard（layout）
- 解决什么：把输入句拆成片段并连接状态卡，表达可量化或错误判断。
- 参数：
  - `promptText` (string) 默认 `` —— 顶部终端输入内容
  - `leftTitle` (string) 默认 `` —— 左侧分析卡标题
  - `rightTitle` (string) 默认 `` —— 右侧分析卡标题
  - `errorSide` (string) 默认 `left` —— 错误卡位置：left/right/none
- 实现要点：顶部终端输入框，橙色引线连接两张半透明状态卡。
- 依据帧：帧2（文件名未提供）
- ⚠️ 待确认：缺卡片入场时长、引线绘制速度和状态码参数

### oscilloscopeWaveform（shape）
- 解决什么：把声音或信号转成频率变化、振幅衰减的示波器曲线。
- 参数：
  - `startFreq` (number) 默认 `238` —— 曲线起始频率
  - `endFreq` (number) 默认 `49` —— 曲线结束频率
  - `decaySec` (number) 默认 `0.3` —— 振幅衰减时间
  - `waveColor` (string) 默认 `#FF5A12` —— 波形发光颜色
- 实现要点：canvas 按正弦公式逐帧描边，用 shadowBlur 做发光。
- 依据帧：帧3（文件名未提供）
- ⚠️ 待确认：缺实际采样公式、扫描时长和线宽变化曲线

### kineticMegaType（text）
- 解决什么：用满版大字制造节拍重音，并可切换成数值溢出故障态。
- 参数：
  - `mainText` (string) 默认 `` —— 超大数字或关键词
  - `bgColor` (string) 默认 `#FF4B12` —— 画面背景色
  - `textColor` (string) 默认 `#0B0B0B` —— 主文字颜色
  - `glitchEnabled` (boolean) 默认 `false` —— 是否开启错位故障效果
- 实现要点：CSS 居中放大到近满屏；故障态用 text-shadow 分层错位。
- 依据帧：帧4、帧8（文件名未提供）
- ⚠️ 待确认：缺节拍切换时长、缩放幅度和故障抖动强度