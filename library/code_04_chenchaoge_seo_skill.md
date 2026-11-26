# 视觉组件库：04_chenchaoge_seo_skill

- 风格概括：深蓝科技风教程版式，固定品牌水印与章节角标，用流程连线、卡片、高亮标注讲解操作，底部配全程大字幕

## 设计变量

- 颜色：#0a1435、#121d3d、#f9c43f、#22d066、#ffffff、#3b6cb5、#ff4466
- 字体：粗体无衬线中文字体，标题字重800；正文与数字字重600；字幕配厚重黑色描边
- 间距：页面左右留白60px，卡片圆角12-16px，同组元素间距32px，内容整体居中

## 组件

### fixedBrandWatermark（layout）
- 解决什么：全程固定展示博主身份，强化品牌识别不被内容遮挡
- 参数：
  - `avatarUrl` (string) 默认 `` —— 博主圆形头像地址
  - `accountName` (string) 默认 `` —— 博主账号名称
  - `accentColor` (string) 默认 `#f9c43f` —— 昵称文字高亮色
- 实现要点：fixed定位左上角，圆形描边头像加粗体昵称，z-index置顶
- 依据帧：frame_1.png

### chapterCornerTag（text）
- 解决什么：右上角标注章节序号和主题，让观众明确内容进度
- 参数：
  - `chapterNumber` (number) 默认 `1` —— 当前章节序号
  - `chapterTitle` (string) 默认 `` —— 当前章节标题
  - `accentColor` (string) 默认 `#f9c43f` —— 序号高亮颜色
- 实现要点：绝对定位右上角，短横线加黄色序号加白色标题横排
- 依据帧：frame_2.png

### nodeFlowConnector（shape）
- 解决什么：可视化多步骤操作、多源汇总的逻辑关系
- 参数：
  - `nodeCount` (number) 默认 `5` —— 流程节点总数量
  - `activeNodeIndex` (number) 默认 `0` —— 当前激活节点序号
  - `activeColor` (string) 默认 `#22d066` —— 激活状态颜色
  - `direction` (string) 默认 `horizontal` —— 连线排布方向
- 实现要点：Flex排布节点，SVG绘制连线，激活节点加同色发光描边
- 依据帧：frame_3.png

### focusHighlightCallout（shape）
- 解决什么：在界面截图上圈出重点区域，强制引导观众视线
- 参数：
  - `highlightColor` (string) 默认 `#22ff77` —— 高亮边框颜色
  - `calloutText` (string) 默认 `` —— 标注说明文字
  - `borderRadius` (number) 默认 `12` —— 高亮框圆角大小
- 实现要点：绝对定位加发光描边，旁侧挂载同色胶囊文字标签
- 依据帧：frame_7.png

### bottomSubtitleBar（text）
- 解决什么：底部同步口播内容，保障静音观看也能理解信息
- 参数：
  - `subtitleText` (string) 默认 `` —— 当前字幕内容
  - `fontSize` (number) 默认 `48` —— 字幕字号大小
  - `strokeWidth` (number) 默认 `4` —— 文字黑边宽度
- 实现要点：fixed定位底部居中，粗体白字加黑边，宽度占页面90%
- 依据帧：frame_1.png
