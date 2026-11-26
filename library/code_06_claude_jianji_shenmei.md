# 视觉组件库：06_claude_jianji_shenmei

- 风格概括：深色科技底配金色蜂窝网格，黄白高对比超粗黑体大字压屏，等宽字体HUD四角框与双语底部字幕贯穿全片。

## 设计变量

- 颜色：#05070D、#0E2A3A、#F5C400、#C9A227、#FFFFFF、#1FB5A8、#0B1A3A
- 字体：中文大标题：超粗黑体 Black/Heavy，字面方正饱满；中文字幕：中粗无衬线（思源黑体类）；英文与HUD数据：等宽字体，加大字距
- 间距：主信息居中偏上；字幕固定底部约8%安全区；HUD距四边约32px；人物小窗常驻左下；封面元素沿3D透视墙铺排。

## 组件

### hexGridBackground（shape）
- 解决什么：给深色信息页提供科技感纹理，避免纯黑背景空洞
- 参数：
  - `gridColor` (string) 默认 `#C9A227` —— 蜂窝线条颜色
  - `cellSize` (number) 默认 `120` —— 六边形外接直径(px)
  - `lineOpacity` (number) 默认 `0.55` —— 线条透明度
  - `backgroundColor` (string) 默认 `#05070D` —— 底色
- 实现要点：CSS：六边形 SVG 作 background-image 平铺，叠 radial-gradient 暗角。
- 依据帧：frame_03.jpg
- ⚠️ 待确认：蜂窝线是否有发光流动或缓慢偏移动画待确认

### giantOverlayTitle（text）
- 解决什么：用超大关键词压在人物上方制造口播节奏重音
- 参数：
  - `titleText` (string) 默认 `` —— 大字内容
  - `accentColor` (string) 默认 `#F5C400` —— 字体颜色
  - `fontSizeVw` (number) 默认 `18` —— 字号占视口宽度百分比
  - `showCenterLine` (boolean) 默认 `true` —— 是否显示横穿字面的细白线
- 实现要点：绝对定位居中偏上，font-weight:900，伪元素画横穿细线压于人物层上。
- 依据帧：frame_05.jpg
- ⚠️ 待确认：入场是弹入还是逐字切入、动画曲线待确认

### bilingualSubtitle（text）
- 解决什么：底部双语字幕并用关键词变色强化口播重点
- 参数：
  - `mainText` (string) 默认 `` —— 中文主字幕
  - `subText` (string) 默认 `` —— 英文副字幕
  - `highlightWords` (string) 默认 `` —— 需高亮的词，逗号分隔
  - `highlightColor` (string) 默认 `#F5C400` —— 高亮词颜色
- 实现要点：底部安全区居中两行：中文粗白、英文小灰，重点词 span 染黄。
- 依据帧：frame_02.jpg
- ⚠️ 待确认：字幕是整句出现还是逐词弹出待确认

### hudCornerFrame（layout）
- 解决什么：四角技术参数与L形括线营造科幻仪表界面感
- 参数：
  - `topLeftLabel` (string) 默认 `` —— 左上标题及英文
  - `topRightLabel` (string) 默认 `` —— 右上维度编号
  - `bottomLeftData` (string) 默认 `` —— 左下STEPS/DIST等数据
  - `accentColor` (string) 默认 `#9AA0A6` —— 文字与括线颜色
- 实现要点：四角绝对定位放等宽小字与L形括线，底部居中加刻度细线。
- 依据帧：frame_06.jpg
- ⚠️ 待确认：数值是否实时滚动跳动待确认

### calloutBadge（shape）
- 解决什么：黄框标签加放射短线，强调封面核心卖点
- 参数：
  - `badgeText` (string) 默认 `` —— 标签主文字
  - `subText` (string) 默认 `` —— 标签下方英文小字
  - `rayCount` (number) 默认 `12` —— 放射短线数量
  - `accentColor` (string) 默认 `#F5C400` —— 边框与放射线颜色
- 实现要点：黄框黑字圆角矩形，外围多条旋转短线做放射，居中弹出。
- 依据帧：frame_01.jpg
- ⚠️ 待确认：放射线是否循环旋转或闪烁待确认
