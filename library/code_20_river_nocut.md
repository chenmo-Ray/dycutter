# 视觉组件库：20_river_nocut

- 风格概括：冷调纪实影像叠加摄像机HUD取景框与超大倾斜标题，配合粒子文字、3D漂浮卡片和底部白字字幕，构成电影感产品预告包装

## 设计变量

- 颜色：#0A0C0E、#050608、#FFFFFF、#E63946、#E8DFD0、#F0E6D2、#D4A857、#3A0A0A、#E8704A、#8B1A1A、#2DD4BF
- 字体：Inter Extra Bold 无衬线超粗体用于大标题；等宽字体用于HUD时间码与终端代码；高对比衬线体用于香水名与证书标题；中文无衬线粗体用于底部字幕
- 间距：大标题占画面宽约80%并贴近边缘、负字距；HUD元数据贴四角留约2%-3%边距；字幕居底部安全区约6%-8%且限宽80%

## 组件

### hudFrameOverlay（layout）
- 解决什么：给实拍画面叠加摄像机取景框与元数据，营造纪实拍摄感
- 参数：
  - `accentColor` (string) 默认 `#E63946` —— REC点与装饰线强调色
  - `showRec` (boolean) 默认 `True` —— 是否显示闪烁REC标记
  - `metaItems` (string) 默认 `CAM A · DAY 01` —— 四角等宽字体元数据文本
  - `cornerSize` (number) 默认 `28` —— 四角L形取景框边长px
- 实现要点：CSS绝对定位四角L形边框，等宽字体排元数据，REC红点opacity闪烁
- 依据帧：frame_1.jpg, frame_4.jpg
- ⚠️ 待确认：四角元数据的具体字段映射规则待确认

### giantSlantedTitle（text）
- 解决什么：用超大倾斜粗体标题在片头制造视觉冲击与动感
- 参数：
  - `titleText` (string) 默认 `INTO THE WHITE` —— 主标题文本
  - `fontSizePx` (number) 默认 `200` —— 标题字号
  - `skewDeg` (number) 默认 `-3` —— 倾斜角度
  - `trackingPx` (number) 默认 `-7` —— 字距，负值收紧
- 实现要点：CSS transform:skewY加font-weight:800，字号约画面宽80%，负字距
- 依据帧：frame_4.jpg

### particleAssembledText（text）
- 解决什么：让文字由发光粒子聚合而成，呈现科技与生成感
- 参数：
  - `particleText` (string) 默认 `becomes` —— 粒子组成的文字
  - `particleCount` (number) 默认 `4000` —— 粒子总数
  - `glowColor` (string) 默认 `#F5D9A8` —— 粒子发光暖色
  - `scatterAmount` (number) 默认 `300` —— 聚合前随机散布范围px
- 实现要点：canvas离屏绘制文字取像素坐标，粒子从随机位置补间聚合并加发光
- 依据帧：frame_3.jpg
- ⚠️ 待确认：粒子大小与补间缓动曲线待确认

### floatingThumbnailField（layout）
- 解决什么：在深色3D空间中漂浮展示多个视频卡片，表现素材库
- 参数：
  - `cardCount` (number) 默认 `30` —— 漂浮卡片数量
  - `depthRange` (number) 默认 `800` —— Z轴纵深范围px
  - `floatSpeed` (number) 默认 `0.3` —— 漂移速度系数
  - `bgColor` (string) 默认 `#050608` —— 空间背景色
- 实现要点：CSS preserve-3d，卡片translate3d随机分布，缓慢漂移并带微光
- 依据帧：frame_7.jpg
- ⚠️ 待确认：卡片是否响应鼠标视差待确认

### bottomCenterSubtitle（text）
- 解决什么：全程底部居中白字解说，保证任意画面上的可读性
- 参数：
  - `subtitleText` (string) 默认 `` —— 字幕文本
  - `bottomOffsetPct` (number) 默认 `6` —— 距底部安全区百分比
  - `maxWidthPct` (number) 默认 `80` —— 字幕最大宽度占比
  - `strokeWidth` (number) 默认 `2` —— 黑色描边或阴影强度px
- 实现要点：CSS底部居中白字，黑色text-shadow描边，限宽居中
- 依据帧：frame_2.jpg, frame_5.jpg, frame_8.jpg
