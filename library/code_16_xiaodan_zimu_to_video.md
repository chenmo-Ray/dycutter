# 视觉组件库：16_xiaodan_zimu_to_video

- 风格概括：深蓝电路板粒子背景上，用固定顶部章节导航定位进度，发光描边深色卡片承载要点，关键词以黄/青/粉色高亮，底部常驻白色口播字幕。

## 设计变量

- 颜色：#050B1E、#0A1428、#22D3EE、#2DD4BF、#FACC15、#F472B6、#8B5CF6、#FFFFFF、#9CA3AF
- 字体：中文无衬线粗体，用于标题与底部字幕（思源黑体类）；等宽字体，用于 SRT 时间码与代码窗口内容
- 间距：顶栏通栏高约 60px；内容距顶栏约 40px；多卡片等宽排列、间距 20-30px，左右页边距约 4%；底部字幕距底边约 30px。

## 组件

### topChapterNav（layout）
- 解决什么：让观众随时知道视频处于哪个章节，并看到整体结构。
- 参数：
  - `chapters` (string) 默认 `章节1,章节2,章节3` —— 逗号分隔的章节名列表
  - `activeIndex` (number) 默认 `0` —— 当前高亮章节的序号
  - `barHeight` (number) 默认 `60` —— 导航栏高度像素值
  - `showDividers` (boolean) 默认 `true` —— 章节之间是否显示白色竖分隔线
- 实现要点：fixed 顶栏 flex 均分；当前项加灰底，项间插 1px 白色竖线。
- 依据帧：frame_1.jpg ~ frame_8.jpg
- ⚠️ 待确认：章节切换时的过渡动画与时长未知

### techParticleBackground（image）
- 解决什么：统一科技感底色，避免纯黑背景单调。
- 参数：
  - `baseColor` (string) 默认 `#050B1E` —— 背景深蓝黑主色
  - `accentColor` (string) 默认 `#22D3EE` —— 电路线条与光点的发光色
  - `particleDensity` (number) 默认 `60` —— 发光节点数量密度
  - `showCircuit` (boolean) 默认 `true` —— 是否绘制电路板折线纹理
- 实现要点：CSS 径向渐变铺底，canvas 画电路折线与发光节点粒子。
- 依据帧：frame_1.jpg ~ frame_8.jpg
- ⚠️ 待确认：背景是预制视频素材还是实时生成待确认

### glowBorderCard（shape）
- 解决什么：把一组要点装进统一容器，并用描边颜色区分类别。
- 参数：
  - `accentColor` (string) 默认 `#22D3EE` —— 描边与外发光颜色，可换黄/粉/紫
  - `borderRadius` (number) 默认 `16` —— 卡片圆角像素值
  - `bgOpacity` (number) 默认 `0.35` —— 深色填充的不透明度
  - `glowIntensity` (number) 默认 `12` —— 外发光模糊半径像素值
- 实现要点：深色半透明圆角矩形，1px 彩色描边配 box-shadow 外发光。
- 依据帧：frame_3.jpg, frame_4.jpg, frame_6.jpg, frame_8.jpg
- ⚠️ 待确认：卡片入场动画方向与时序未知

### accentKeywordText（text）
- 解决什么：在白色标题中突出核心词，引导观众抓重点。
- 参数：
  - `text` (string) 默认 `完整标题文字` —— 整句标题或正文
  - `highlightWords` (string) 默认 `关键词` —— 逗号分隔、需要变色的词
  - `accentColor` (string) 默认 `#FACC15` —— 关键词强调色
  - `bold` (boolean) 默认 `true` —— 关键词是否加粗
- 实现要点：正文白色，命中词用 span 包裹改强调色并加粗。
- 依据帧：frame_1.jpg, frame_4.jpg, frame_8.jpg
- ⚠️ 待确认：强调色与语义类别的完整映射规则待确认

### bottomSubtitleBar（text）
- 解决什么：把口播逐字稿固定在底部，保证无声播放也能读懂。
- 参数：
  - `text` (string) 默认 `当前口播字幕` —— 本句字幕文本
  - `fontSize` (number) 默认 `44` —— 字幕字号像素值
  - `bgOpacity` (number) 默认 `0.55` —— 底部黑色衬底不透明度
  - `maxWidth` (number) 默认 `1200` —— 字幕最大宽度，超出换行
- 实现要点：fixed 底部居中；黑色半透明条内嵌白色粗体大字。
- 依据帧：frame_1.jpg ~ frame_8.jpg
- ⚠️ 待确认：字幕逐字出现还是整句淡入未知
