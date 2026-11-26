# 视觉组件库：03_chenchaoge_longvideo

- 风格概括：深色点阵渐变底配合顶部章节胶囊导航，按章节切换橙、青、红、紫主题色；玻璃拟态卡片承载界面，底部用粗体白字黑边字幕，数据图形以同色发光强调。

## 设计变量

- 颜色：#05070c、#0d1522、#162033、#f2f5f8、#9aa7b8、#d98233、#2fe6c1、#e5604b、#8a8cff、#f5c84b、#53d86a、#e27b35
- 字体：中文标题与字幕使用粗黑体或高字重无衬线字体；代码内容使用等宽字体；界面正文使用常规字重无衬线字体
- 间距：顶部导航居中，距画面上边缘约4%；主体内容居中，卡片间距24–40px，圆角16–20px；字幕距底部约8%，左右保留约10%安全边距。

## 组件

### chapterTabs（layout）
- 解决什么：标示当前章节，并用激活色统一整段视觉主题。
- 参数：
  - `tabLabels` (string) 默认 `01 成本,02 成果,03 执行,04 工具` —— 逗号分隔的章节标签
  - `activeIndex` (number) 默认 `0` —— 当前激活章节序号
  - `accentColor` (string) 默认 `#d98233` —— 激活标签的主题色
  - `showIndicator` (boolean) 默认 `true` —— 是否显示激活标签底部短条
- 实现要点：CSS flex 排列胶囊按钮；激活项填充主题色并显示底部短条。
- 依据帧：frame_2.png
- ⚠️ 待确认：切换动画时长与缓动待确认

### bottomSubtitle（text）
- 解决什么：在复杂画面上保证口播字幕清晰可读。
- 参数：
  - `text` (string) 默认 `字幕内容` —— 需要显示的口播文字
  - `fontSize` (number) 默认 `42` —— 字幕字号
  - `strokeWidth` (number) 默认 `6` —— 黑色描边或阴影强度
  - `quoteMode` (boolean) 默认 `false` —— 是否给字幕添加引号
- 实现要点：CSS fixed 底部居中；白色粗体加多层 text-shadow 黑边。
- 依据帧：frame_1.png
- ⚠️ 待确认：实际字体家族待确认

### themedBackground（layout）
- 解决什么：用章节色光晕和细微点阵建立统一深色科技底。
- 参数：
  - `accentColor` (string) 默认 `#2fe6c1` —— 光晕主题色
  - `glowPositionX` (string) 默认 `50%` —— 主光晕横向位置
  - `glowPositionY` (string) 默认 `20%` —— 主光晕纵向位置
  - `showDotGrid` (boolean) 默认 `true` —— 是否显示细微点阵纹理
- 实现要点：CSS 多层 radial-gradient 做光晕，背景图 repeat 点阵。
- 依据帧：frame_4.png
- ⚠️ 待确认：点阵间距与透明度待确认

### glassPanel（shape）
- 解决什么：承载代码、图表、对话等模块，并与深色背景分离。
- 参数：
  - `title` (string) 默认 `标题` —— 卡片顶部标题，留空则隐藏
  - `accentColor` (string) 默认 `#2fe6c1` —— 图标或标题强调色
  - `radius` (number) 默认 `18` —— 卡片圆角大小
  - `padding` (number) 默认 `28` —— 卡片内边距
- 实现要点：深色半透明底+1px 亮色描边+圆角和投影。
- 依据帧：frame_6.png

### accentMetricWidget（shape）
- 解决什么：通过发光高对比图形突出权重、难度或概率差异。
- 参数：
  - `widgetType` (string) 默认 `slider` —— slider、bar 或 radial
  - `items` (string) 默认 `点赞,评论,长视频,收藏` —— 逗号分隔的数据项名称
  - `accentColor` (string) 默认 `#2fe6c1` —— 高亮数据项颜色
  - `animate` (boolean) 默认 `true` —— 是否入场生长或旋转
- 实现要点：SVG/CSS 画滑杆、条带、扇弧；激活项加发光投影。
- 依据帧：frame_4.png
- ⚠️ 待确认：各项精确数值与动画节奏待确认
