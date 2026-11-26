# 视觉组件库：公开蒸馏·深底金格

- 风格概括：深近黑底铺金色发光蜂窝网格，金白撞色超粗标题，搭配悬浮口播窗、放射高亮标签与四角HUD元数据标注

## 设计变量

- 颜色：#0a0f0d、#f7d000、#d4af00、#ffffff、#0f766e、#f59e0b、#1e1b4b
- 字体：超粗厚字重无衬线黑体（大标题）；等宽无衬线字体（英文/数字元数据）；常规字重黑体（正文副标题）
- 间距：主视觉居中排布，悬浮小窗距边24-32px，标题上下留白占画面1/4，卡片间距16-24px，HUD元数据距边16-20px

## 组件

### honeycombGridBg（shape）
- 解决什么：为深底版面提供统一的科技感纹理背景
- 参数：
  - `gridColor` (string) 默认 `#d4af00` —— 蜂窝网格线颜色
  - `bgColor` (string) 默认 `#0a0f0d` —— 页面底色
  - `lineWidth` (number) 默认 `1` —— 网格线粗细像素
  - `glowStrength` (number) 默认 `0.3` —— 网格线外发光强度
- 实现要点：CSS用clip-path生成六边形平铺，加drop-shadow做发光
- 依据帧：第3帧_参考帧统计页

### boldContrastTitle（text）
- 解决什么：通过色彩撞色突出核心关键词，拉开信息层级
- 参数：
  - `mainText` (string) 默认 `` —— 标题完整文本
  - `accentRange` (string) 默认 `` —— 需要高亮为金色的文本段
  - `fontSize` (number) 默认 `120` —— 标题字号像素值
  - `showCrossLine` (boolean) 默认 `False` —— 是否显示字中横穿细白线
- 实现要点：超粗无衬线字体，高亮段设金色，可选绝对定位横穿白线
- 依据帧：第5帧_不是天生标题页

### floatingSpeakerCard（layout）
- 解决什么：讲解时保留人物画面，避免遮挡主视觉内容
- 参数：
  - `speakerName` (string) 默认 `` —— 讲者署名文本
  - `position` (string) 默认 `bottomLeft` —— 小窗停靠位置
  - `showCornerMark` (boolean) 默认 `True` —— 是否显示左上角金色小方块
  - `borderRadius` (number) 默认 `8` —— 卡片圆角像素
- 实现要点：固定定位容器加暗金细边框，顶部放置署名条
- 依据帧：第3帧_参考帧统计页

### burstHighlightTag（shape）
- 解决什么：用放射线条引导视线，聚焦重点结论/功能
- 参数：
  - `tagText` (string) 默认 `` —— 标签内核心文本
  - `accentColor` (string) 默认 `#f7d000` —— 标签与放射线条颜色
  - `rayCount` (number) 默认 `12` —— 外围放射线条数量
  - `cornerRadius` (number) 默认 `6` —— 标签圆角像素
- 实现要点：圆角矩形标签外，围绕中心均匀排布短放射直线加发光
- 依据帧：第1帧_封面页

### hudCornerMeta（layout）
- 解决什么：添加元数据与角标，强化科技纪录片包装感
- 参数：
  - `cornerLength` (number) 默认 `24` —— 四角L型角线长度像素
  - `metaText` (string) 默认 `` —— 角落元数据文本
  - `accentColor` (string) 默认 `#d4af00` —— 角线与强调文本颜色
  - `showBrackets` (boolean) 默认 `True` —— 是否显示四角括号型角线
- 实现要点：四角用伪元素画L型线，边缘放等宽字体元数据
- 依据帧：第6帧_3D体演示页
