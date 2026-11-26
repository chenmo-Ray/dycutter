# 来源
- 仓库：https://github.com/vibe-motion/skills（1.8k stars，17 个 skill）
- skill：remotion-3d-ticker（802 周安装）
- 抓取自 raw.githubusercontent.com/vibe-motion/skills/main/remotion-3d-ticker/SKILL.md（2026-11-26）

# SKILL.md 内容（照抄）

---
name: remotion-3d-ticker
description: Creates infinite 3D vertical scrolling ticker animations in Remotion. Use when you need to build a parallax gallery, infinite image scroll, multi-column continuous vertical scrolling effect, or a 3D photo wall (3D照片滚动墙 / 3D相册瀑布流).
---

# Remotion 3D Vertical Ticker

This skill provides a reusable architectural pattern and component for creating
infinite, multi-column 3D scrolling animations (photo galleries, 3D照片滚动墙,
tech-stack showcases, credit rolls) in Remotion.

## How it works

The infinite scrolling illusion is achieved using **domain duplication and
modular arithmetic**, combined with CSS 3D transforms:

1. **The Math of Infinity:** duplicate the content list (`[...items, ...items]`).
   Calculate `progress` (0→1) from frame rate and desired loop duration.
   Translate the column from `0%` to `-50%` (or reverse). Because content is
   duplicated, the frame at `-50%` looks identical to `0%` → seamless loop.
2. **3D Perspective:** parent wrapper applies `perspective: 1000px`,
   `rotateX(20deg)`, `scale(1.2)`. The scale ensures tilted edges extend beyond
   the 2D screen bounds, preventing empty background bleed.
3. **Masking:** CSS `linear-gradient` overlays at top/bottom with high zIndex,
   fading content into background color.

## How to use

1. Copy `assets/VerticalTicker.tsx` into the project's components/animations folder.
2. Import and render inside a Remotion Composition.
3. Adapt data: component is data-agnostic; per-column `durationInSeconds` and
   `direction` (1/-1) give parallax.

## 核心算法（组件源码的可迁移部分）

```js
const totalFramesForLoop = durationInSeconds * fps;
const progress = (frame % totalFramesForLoop) / totalFramesForLoop;
// 向上滚：translateY = progress * -50（%）
// 向下滚：translateY = -50 + progress * 50（%）
// 渲染列表：[...items, ...items]（数组复制一份，循环无缝）
```

完整组件源码（92 行，Remotion/React）：
https://raw.githubusercontent.com/vibe-motion/skills/main/remotion-3d-ticker/assets/VerticalTicker.tsx
（网页抓取会吃掉 JSX 属性，确认后 git clone 拿精确源码）

# 移植到 dycutter 的要点（AI 初判，待确认）

- 它是 Remotion/React 组件，我们渲染层是原生 DOM + `__seek(t)`，不能直接 drop-in。
- 可移植的是**模式**：数组复制 + 模运算循环 + 3D perspective + 渐变遮罩，
  全部能写成 scene.js 的 PART_FX 零件（film.js 的 seek 里算 translateY，CSS 3D 变换直接可用）。
- 静态帧复用兼容性：无限滚动是**全程动画**，该段会被 __motionRanges 判为全程非静态，
  该段渲染成本回到逐帧截屏（约 121ms/帧）。竖版照片墙镜头一般 3-8 秒，可接受。
