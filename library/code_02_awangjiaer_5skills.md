# 视觉组件库：02_awangjiaer_5skills

- 风格概括：浅灰点阵底知识教程视觉，深色圆角节点配红连线串流程，白浮层载内容、红贴纸做强调，底部固定描边字幕

## 设计变量

- 颜色：#EEF1F3、#1F293B、#E6392B、#FFFFFF、#111827、#36E89F
- 字体：粗体无衬线黑体用于标题、节点字、标签；常规字重无衬线体用于说明、字幕
- 间距：页面四周留约5%安全边距，步骤节点等距横排，浮层留白宽松，字幕固定底部居中

## 组件

### stepNodeChain（layout）
- 解决什么：横向串联多步骤工具，清晰展示工作流顺序
- 参数：
  - `nodeCount` (number) 默认 `5` —— 流程节点总数量
  - `accentColor` (string) 默认 `#E6392B` —— 连线与激活态颜色
  - `nodeBgColor` (string) 默认 `#1F293B` —— 节点深色背景色
  - `lineWidth` (number) 默认 `3` —— 连接线像素宽度
- 实现要点：CSS flex等距排圆角节点，SVG绘制红色直角/直线连接
- 依据帧：第1、8张关键帧

### floatingContentCard（shape）
- 解决什么：承载截图、标题等内容，与背景形成层级
- 参数：
  - `borderRadius` (number) 默认 `16` —— 卡片圆角大小
  - `shadowBlur` (number) 默认 `24` —— 投影模糊半径
  - `tiltDeg` (number) 默认 `-4` —— 卡片倾斜角度
  - `padding` (number) 默认 `20` —— 卡片内边距
- 实现要点：CSS白底圆角加软投影，transform rotate实现微倾斜
- 依据帧：第2张关键帧

### redStickerTag（shape）
- 解决什么：高饱和红块标注当前步骤/核心关键词
- 参数：
  - `labelText` (string) 默认 `` —— 标签显示文字
  - `bgColor` (string) 默认 `#E6392B` —— 标签背景色
  - `borderRadius` (number) 默认 `12` —— 标签圆角大小
  - `tiltDeg` (number) 默认 `-3` —— 贴纸倾斜角度
- 实现要点：红底白字加白边软投影，模拟不干胶贴纸效果
- 依据帧：第4、8张关键帧

### bottomStrokeSubtitle（text）
- 解决什么：底部固定展示旁白，适配任意背景保证可读
- 参数：
  - `text` (string) 默认 `` —— 字幕文本内容
  - `fontSize` (number) 默认 `42` —— 字幕字号
  - `strokeWidth` (number) 默认 `4` —— 文字描边厚度
  - `bottomOffset` (number) 默认 `60` —— 距底部像素距离
- 实现要点：白字加深灰多层text-shadow模拟描边，水平居中
- 依据帧：全部关键帧

### dotGridBackground（shape）
- 解决什么：做低干扰有细节的浅灰教程页面背景
- 参数：
  - `bgColor` (string) 默认 `#EEF1F3` —— 背景底色
  - `dotColor` (string) 默认 `#D9DDE1` —— 点阵圆点颜色
  - `dotSize` (number) 默认 `2` —— 圆点直径像素
  - `dotGap` (number) 默认 `22` —— 圆点间距像素
- 实现要点：用CSS radial-gradient生成圆点并平铺铺满容器
- 依据帧：第1、2、5、7、8张关键帧
