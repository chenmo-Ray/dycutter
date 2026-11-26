# 视觉组件库：12_codeshengmihuayuan_anim_guide

- 风格概括：采用深浅双底色切换，粗体大标题配橙红色强调，卡片承载内容，搭配数据/波形可视化与底部固定字幕的知识讲解视觉体系

## 设计变量

- 颜色：#C4421D、#0B0B0B、#F3F0E7、#7C4DFF、#2E7D32、#E9A9C1、#6C2F60、#C9A54F、#B8E1D4
- 字体：字重800+粗体无衬线（大标题）；等宽字体（代码、数值参数）；常规字重无衬线（正文说明）
- 间距：内容左右边距为屏宽8%，卡片圆角12-16px带柔和投影，大标题上下留15%屏高空白，底部字幕距底边40px，分栏对比无间隙硬切

## 组件

### textTextureStrokeTitle（text）
- 解决什么：打造高冲击力主标题，纹理填充呼应内容主题
- 参数：
  - `titleText` (string) 默认 `` —— 标题文字内容
  - `fillTextureUrl` (string) 默认 `` —— 文字内部填充的纹理/视频地址
  - `glowColor` (string) 默认 `#7A4FB8` —— 文字描边发光颜色
  - `strokeWidth` (number) 默认 `1` —— 文字外描边宽度
- 实现要点：CSS background-clip:text裁纹理，-webkit-text-stroke加描边外发光
- 依据帧：frame_01.png
- ⚠️ 待确认：纹理动态位移速度待确认

### splitTwoColumnCompare（layout）
- 解决什么：左右分栏并列展示两个对比概念，降低理解成本
- 参数：
  - `leftContent` (string) 默认 `` —— 左栏内容组件标识
  - `rightContent` (string) 默认 `` —— 右栏内容组件标识
  - `splitRatio` (number) 默认 `0.5` —— 左栏占屏宽度比例
  - `dividerVisible` (boolean) 默认 `True` —— 是否显示中间分割线
- 实现要点：flex布局横向排列两栏，中间1px硬分割或直接撞色
- 依据帧：frame_02.png,frame_06.png

### pixelHeatGrid（shape）
- 解决什么：将数值矩阵转为热力网格，直观解释像素亮度概念
- 参数：
  - `gridRows` (number) 默认 `16` —— 网格行数
  - `gridCols` (number) 默认 `32` —— 网格列数
  - `valueMatrix` (string) 默认 `[]` —— 二维亮度数值数组
  - `colorPalette` (string) 默认 `orangeBrown` —— 热力配色方案标识
- 实现要点：CSS Grid布局单元格，背景色按数值映射明暗橙棕灰
- 依据帧：frame_03.png

### audioWaveformPlot（shape）
- 解决什么：可视化音频振幅，解释声音振动的物理本质
- 参数：
  - `sampleData` (string) 默认 `[]` —— 音频采样振幅数组
  - `lineColor` (string) 默认 `#1A1A1A` —— 波形线条颜色
  - `amplifyFactor` (number) 默认 `10` —— 指定段落振幅放大倍数
  - `amplifyStartRatio` (number) 默认 `0.2` —— 放大段起始位置占比
- 实现要点：Canvas绘制折线路径，放大段按系数拉伸Y轴振幅
- 依据帧：frame_04.png

### bottomFixedCaption（text）
- 解决什么：底部固定字幕条，同步口播输出核心结论
- 参数：
  - `captionText` (string) 默认 `` —— 字幕文本内容
  - `barBgOpacity` (number) 默认 `0.9` —— 字幕条背景不透明度
  - `bottomOffset` (number) 默认 `40` —— 距屏幕底部像素距离
  - `accentColor` (string) 默认 `#E6501E` —— 字幕内强调文字颜色
- 实现要点：fixed定位底部居中，白底圆角内边距包裹粗体文字
- 依据帧：frame_01.png,frame_04.png
