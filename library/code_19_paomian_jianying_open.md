# 视觉组件库：19_paomian_jianying_open

- 风格概括：深色科技网格底配青蓝渐变大标题，配合特性卡片、关键词高亮和底部描边字幕做产品讲解。

## 设计变量

- 颜色：#08131f、#0d1f33、#10243a、#38bdf8、#7dd3fc、#8b9cf0、#f5f9ff、#ffeb00、#111111
- 字体：标题用超粗黑体无衬线，字重 800-900；正文用常规无衬线中文字体；英文品牌名用简洁几何无衬线
- 间距：内容整体居中；大标题距上方约 8%-12%；卡片之间留 16-24px 等距；字幕固定在底部安全区。

## 组件

### gradientTitleText（text）
- 解决什么：用渐变色超大标题制造开场冲击力和科技感。
- 参数：
  - `text` (string) 默认 `` —— 主标题文案
  - `fromColor` (string) 默认 `#bff3ff` —— 渐变起始色
  - `toColor` (string) 默认 `#8b9cf0` —— 渐变结束色
  - `fontSize` (number) 默认 `120` —— 标题字号
- 实现要点：CSS 用 background:linear-gradient 加 -webkit-background-clip:text 填充文字。
- 依据帧：frame_1.jpg

### darkFeatureCard（shape）
- 解决什么：把多个卖点整理成等宽卡片，降低信息阅读压力。
- 参数：
  - `icon` (string) 默认 `` —— 卡片左侧线性图标
  - `title` (string) 默认 `` —— 卖点标题
  - `desc` (string) 默认 `` —— 卖点说明
  - `accentColor` (string) 默认 `#38bdf8` —— 图标和描边强调色
- 实现要点：深色半透明圆角矩形，左侧青色图标方块，右侧上下排标题说明。
- 依据帧：frame_3.jpg

### bottomStrokeCaption（text）
- 解决什么：在复杂画面上保证旁白字幕清晰可读。
- 参数：
  - `text` (string) 默认 `` —— 字幕内容
  - `fontSize` (number) 默认 `44` —— 字幕字号
  - `strokeColor` (string) 默认 `#1a3a5c` —— 文字描边颜色
  - `bottomOffset` (number) 默认 `48` —— 距底部安全区距离
- 实现要点：底部居中白字，用 text-shadow 多层深色描边或 -webkit-text-stroke。
- 依据帧：frame_1.jpg

### keywordHighlightBar（shape）
- 解决什么：强调标题中的关键短语，引导观众视线。
- 参数：
  - `text` (string) 默认 `` —— 被高亮的关键词
  - `barColor` (string) 默认 `#9cc8ff` —— 半透明高亮条颜色
  - `opacity` (number) 默认 `0.35` —— 高亮条透明度
  - `heightRatio` (number) 默认 `0.35` —— 色条占文字高度比例
- 实现要点：关键词内联相对定位，after 伪元素绝对定位铺半透明色块。
- 依据帧：frame_5.jpg

### commandBubble（shape）
- 解决什么：用醒目的对话气泡突出要输入或执行的指令。
- 参数：
  - `text` (string) 默认 `` —— 气泡内指令文本
  - `bubbleColor` (string) 默认 `#ffeb00` —— 气泡背景色
  - `textColor` (string) 默认 `#111111` —— 气泡文字颜色
  - `radius` (number) 默认 `28` —— 圆角大小
- 实现要点：大圆角纯色矩形加阴影，内部粗体大字，居中或悬浮在界面上。
- 依据帧：frame_8.jpg
