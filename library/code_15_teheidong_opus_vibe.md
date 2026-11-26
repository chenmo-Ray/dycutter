# 视觉组件库：15_teheidong_opus_vibe

- 风格概括：暗调墨绿底配右侧霓虹绿多层椭圆环，粗白字标题加数据徽章、底部描边大白字解说，中心嵌录屏素材的知识短片包装体系

## 设计变量

- 颜色：#0b1a13、#39ff14、#ffffff、#ffd100、#121b24、#e63946、#f2a202
- 字体：超粗厚重无衬线黑体（标题、底部字幕）；常规中性无衬线（UI、说明正文）
- 间距：主内容偏左留白、右侧留装饰位，底部字幕距下边缘约8%画幅高，卡片间距16-20px，大标题用负字距压缩间距

## 组件

### neonEllipseRing（shape）
- 解决什么：为暗背景提供品牌化动态装饰，解决空背景单调问题
- 参数：
  - `ringColor` (string) 默认 `#39ff14` —— 线环发光主色
  - `ringCount` (number) 默认 `8` —— 错位同心椭圆线数量
  - `glowBlur` (number) 默认 `12` —— 发光模糊像素值
  - `positionSide` (string) 默认 `right` —— 线环摆放侧
- 实现要点：CSS画多层错位椭圆描边，加blur发光，绝对定位
- 依据帧：keyframe_3.jpg
- ⚠️ 待确认：线环动画方向与循环时长待确认

### boldTitleWithBadge（text）
- 解决什么：突出项目名与数据标签，第一时间抓取注意力
- 参数：
  - `titleText` (string) 默认 `` —— 主标题文本
  - `badgeText` (string) 默认 `` —— 上方徽章文本如star数
  - `titleFontSize` (number) 默认 `96` —— 主标题字号px
  - `badgeBg` (string) 默认 `rgba(20,80,45,0.7)` —— 徽章背景色
- 实现要点：超粗无衬线白字负字距，半透绿圆角徽章压顶
- 依据帧：keyframe_6.jpg

### bottomNarrationSubtitle（text）
- 解决什么：同步旁白显示核心金句，强化关键信息接收
- 参数：
  - `text` (string) 默认 `` —— 解说字幕文本
  - `fontSize` (number) 默认 `54` —— 字幕字号px
  - `strokeWidth` (number) 默认 `6` —— 黑色描边宽度px
  - `bottomOffset` (number) 默认 `70` —— 距底部边距px
- 实现要点：底部居中粗黑体白字加黑描边，逐句切换显示
- 依据帧：keyframe_1.jpg
- ⚠️ 待确认：单句字幕停留时长待确认

### centeredMediaFrame（layout）
- 解决什么：嵌入录屏/参考素材，形成屏中屏展示结构
- 参数：
  - `mediaUrl` (string) 默认 `` —— 嵌入图片/视频地址
  - `cornerRadius` (number) 默认 `16` —— 卡片圆角px
  - `glowColor` (string) 默认 `rgba(57,255,20,0.25)` —— 外发光颜色
  - `frameScale` (number) 默认 `0.85` —— 素材相对画幅缩放比
- 实现要点：居中圆角卡片加绿辉外发光，外层背景压暗
- 依据帧：keyframe_1.jpg

### caseGridGallery（layout）
- 解决什么：多案例卡片并列，高密度展示能力覆盖范围
- 参数：
  - `columnCount` (number) 默认 `2` —— 网格列数
  - `gap` (number) 默认 `18` —— 卡片间距px
  - `dimLevel` (number) 默认 `0.35` —— 非高亮卡压暗透明度
  - `cardRadius` (number) 默认 `8` —— 卡片圆角px
- 实现要点：CSS Grid排布卡片，高亮项提亮其余压暗
- 依据帧：keyframe_5.jpg
- ⚠️ 待确认：卡片切换动效形式待确认
