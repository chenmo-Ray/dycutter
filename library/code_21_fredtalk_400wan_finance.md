# 视觉组件库：21_fredtalk_400wan_finance

- 风格概括：深色/纯白底切换的财经讲解风：粗黑大字标题配紫色关键词高亮，左上角方框章节编号，底部黑色胶囊字幕，内容用白色圆角卡片与 SVG 流程路径承载。

## 设计变量

- 颜色：#141416、#1C1C1F、#FFFFFF、#000000、#A78BFA、#7C3AED、#4ADE80、#9CA3AF、#F5B800、#E07856
- 字体：中文粗黑无衬线 Heavy/Black 字重，标题近乎超粗；章节数字用等宽或窄体无衬线；英文 logo 为手写斜体
- 间距：章节标距左约 5%、距顶约 3%；主体内容居中；卡片圆角 20–28px 且带柔和投影；字幕胶囊距底约 3–4% 水平居中。

## 组件

### chapterNumberBadge（layout）
- 解决什么：在画面左上角建立统一的章节序号标识，强化段落结构。
- 参数：
  - `chapterNo` (string) 默认 `02` —— 两位章节数字
  - `chapterTitle` (string) 默认 `图表` —— 章节中文标题
  - `tone` (string) 默认 `dark` —— dark 深底白字 / light 浅底深字
- 实现要点：CSS flex 横排；数字外套等宽方框 border:2px，标题字重 900。
- 依据帧：帧3、帧4、帧5
- ⚠️ 待确认：方框圆角与字重具体数值待确认

### keywordHeadline（text）
- 解决什么：用超大粗体句做观点页，仅把关键词变色形成视觉重音。
- 参数：
  - `beforeText` (string) 默认 `一看就很` —— 关键词前的文字
  - `highlightText` (string) 默认 `廉价` —— 需要高亮的词
  - `afterText` (string) 默认 `` —— 关键词后的文字
  - `accentColor` (string) 默认 `#A78BFA` —— 高亮词颜色
- 实现要点：居中大字 font-weight:900；高亮词包 span 单独设色。
- 依据帧：帧2、帧7

### captionPill（shape）
- 解决什么：承载口播字幕，黑底白字胶囊保证在任何画面上可读。
- 参数：
  - `text` (string) 默认 `字幕文本` —— 字幕内容
  - `bgColor` (string) 默认 `#000000` —— 胶囊底色
  - `textColor` (string) 默认 `#FFFFFF` —— 文字颜色
  - `bottomOffset` (number) 默认 `32` —— 距画面底部像素
- 实现要点：position:fixed 居中；border-radius:14px，padding 撑出胶囊。
- 依据帧：帧1至帧8

### infoCalloutCard（layout）
- 解决什么：用白色圆角浮层压在素材上，呈现标签行加一句结论。
- 参数：
  - `eyebrowText` (string) 默认 `栏目标签` —— 顶部灰色小字标签
  - `bodyText` (string) 默认 `主要结论` —— 卡片主文案
  - `highlightText` (string) 默认 `关键词` —— 主文案中紫色高亮词
  - `accentColor` (string) 默认 `#7C3AED` —— 高亮词颜色
- 实现要点：白底大圆角卡片加投影；标签灰色小字，正文粗体，关键词 span 变色。
- 依据帧：帧3、帧5

### flowPathCompare（shape）
- 解决什么：上下两条路径对比旧做法与新做法，突出直线最短方案。
- 参数：
  - `nodeLabels` (string) 默认 `AI,写代码,成片` —— 逗号分隔的节点文案
  - `accentColor` (string) 默认 `#8B5CF6` —— 新路径直线颜色
  - `dimColor` (string) 默认 `#D1D5DB` —— 旧路径淡化颜色
  - `winnerText` (string) 默认 `最短的那条路` —— 路径下方结论标签
- 实现要点：SVG 画灰色曲线路径与紫色直线路径，黑色圆角节点绝对定位。
- 依据帧：帧8
- ⚠️ 待确认：曲线控制点参数待确认
