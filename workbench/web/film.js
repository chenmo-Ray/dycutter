/* CutDesk · film.js —— 离线渲染器的页面侧逻辑
 *
 * 契约（和 render_frames.js 对齐）：
 *   window.__READY__ === true      → 页面已就绪，可以开始截帧
 *   window.__seek(t)               → 把画面钉到 t 秒这一帧（必须同步完成）
 *
 * 纪律：这里不发明任何版式。所有位置、字号、颜色都来自 scene.js，
 *      和工作台预览的执行路径完全一致 —— 否则「预览」就是假的。
 *
 * 为什么禁掉 transition/animation：
 *   CSS 动画由浏览器时钟驱动，而截帧是外部驱动的。两者不同步就会出现
 *   「第 100 帧拍到了第 97 帧的画面」。所以一切运动都由 __seek(t) 直接算。
 */

const SEGS = window.__SEGS__ || [];
const TOTAL = window.__TOTAL__ || SEGS[SEGS.length - 1]?.cut_out || 1;

const designBox = document.getElementById('design');
const hudBox = document.getElementById('hud');
const subsBox = document.getElementById('subs');

/* ★ 背景不在这里画（2026-11-23 踩过，写清楚免得又加回来）：
 *   这个页面是**离线渲染**用的，截图走 omitBackground 出透明 PNG，
 *   背景由 ffmpeg 叠最下面那层"背景 PNG"。
 *   如果这里也画背景，就会出现双份叠加（变暗发灰），且我实测栽过一次：
 *   在 #stage 里插一个 .bg 节点，它自带不透明的 var(--stageDeep) 底色，
 *   把整层背景全盖住 —— 渲染出来还是深色网格，用户的背景图根本看不见。
 *   → **背景只由 design/render.py 的 _ensure_bg 负责**，这里保持全透明。
 *   独立页各自有 #bg 节点时也不依赖这里（原精剪台已归档 _archive/jingcut_ui_20261201）。
 */

/* 建场景：每段一个 .scene，内部元素缓存动画参数 */
const sceneEls = SEGS.map((s, i) => {
  const el = document.createElement('div');
  el.className = 'scene';
  el.dataset.i = i;
  el.innerHTML = sceneHTML(s, i);
  designBox.appendChild(el);
  const anims = [...el.querySelectorAll('[data-in]')].map((n) => {
    const [d, du, dir] = (n.dataset.in || '0,0.5,up').split(',');
    // scale 由零件 mt_enter_scale 打开（scene.js 里打 data-scale="1"）
    return { n, delay: +d, dur: +du, dir: dir || 'up',
             scale: n.dataset.scale === '1' };
  });
  return { el, anims };
});

hudBox.innerHTML = hudHTML();

/* 字幕文本缓存：只有段落切换时才重建 DOM
 * ★ 2026-11-25 记一笔：这一块**不参与成片渲染**（render.py 里 #subs 是
 *   display:none）。成片的字幕由 design/overlay.py 用 PIL 画在人像之上，
 *   因为设计层在人像之下，一张 PNG 做不到两头。
 *   所以字幕的任何视觉改动都改 overlay.py，别改这里 —— 改了不会进片子。 */
let subSeg = -1;
const subCache = SEGS.map((s) => {
  const lines = wrapText(s.text || '', 16).slice(0, 2);
  return lines.map((l) => `<span class="ln">${hl(l)}</span>`).join('');
});

function seek(t) {
  t = Math.max(0, Math.min(t, TOTAL - 1e-4));
  const { i, s, lt } = evalFrame(SEGS, t);

  /* 1) 场景切换 */
  for (let k = 0; k < sceneEls.length; k++) {
    sceneEls[k].el.classList.toggle('on', k === i);
  }

  /* 2) 设计层入场 */
  for (const a of sceneEls[i].anims) {
    const v = animOf(a, lt);
    a.n.style.opacity = v.opacity.toFixed(4);
    const tr = v.scale && v.scale !== 1
      ? `translate(${v.tx.toFixed(2)}px,${v.ty.toFixed(2)}px) scale(${v.scale.toFixed(3)})`
      : (v.tx || v.ty)
        ? `translate(${v.tx.toFixed(2)}px,${v.ty.toFixed(2)}px)`
        : 'none';
    a.n.style.transform = tr;
  }

  /* 3) 字幕：每段开头 0.18s 上浮淡入
   *   不做逐字打字机 —— 打字机是廉价感的来源，观众要看的是字，不是打字过程
   *   左右形态要横向避让（人像占一侧高度满屏，纵向让不出空档），
   *   用 #subs 上的类切换，和 design/overlay.py 的 _sub_layout 保持一致 */
  if (subSeg !== i) {
    const f = formOf(s).zone;
    subsBox.className = f === 'left' ? 'sub-left' : f === 'right' ? 'sub-right' : '';
    subsBox.innerHTML = `<div class="sub">${subCache[i]}</div>`;
    subSeg = i;
  }
  const sub = subsBox.firstChild;
  if (sub) {
    const p = Math.min(1, Math.max(0, lt / 0.18));
    const e = 1 - Math.pow(1 - p, 3);
    sub.style.opacity = e.toFixed(4);
    sub.style.transform = `translateY(${((1 - e) * 10).toFixed(2)}px)`;
  }

  /* 3.5) 零件绘制：闪白 / 划线 / 强调竖条 / 数字滚动
   *      这些必须由 __seek(t) 直接算，不能用 CSS 动画（浏览器时钟和截帧不同步）。
   *      全部只读段数据 + 段内时间，所以预览和成片一致。 */
  const scene = sceneEls[i].el;
  const fx = segFx(s);

  // 闪白：段首 0.18s，透明度 0.55 → 0
  const wp = scene.querySelector('.fxWipe');
  if (wp) {
    const p = Math.min(1, Math.max(0, lt / 0.18));
    wp.style.opacity = (p >= 1 ? 0 : (0.55 * (1 - p))).toFixed(4);
  }

  // 划线：从 0 长到 180px（0.3~0.85s）
  const ln = scene.querySelector('.fxLine');
  if (ln) {
    const p = Math.min(1, Math.max(0, (lt - 0.3) / 0.55));
    ln.style.transform = `scaleX(${(1 - Math.pow(1 - p, 3)).toFixed(3)})`;
  }

  // 数字滚动：从 0 涨到目标值（0.9s）。只对纯数字/百分比生效，
  // 不识别的（如「3 秒」这种带单位的）直接给最终值，不装作会动。
  const num = scene.querySelector('[data-count]');
  if (num) {
    const txt = num.dataset.val != null ? num.dataset.val : num.textContent;
    num.dataset.val = txt;
    const m = String(txt).match(/^(\D*)(\d+(?:\.\d+)?)(.*)$/);
    if (m) {
      const p = Math.min(1, Math.max(0, (lt - 0.08) / 0.9));
      const e = 1 - Math.pow(1 - p, 3);
      const v = (+m[2]) * e;
      const dec = (m[2].split('.')[1] || '').length;
      num.textContent = m[1] + v.toFixed(dec) + m[3];
    }
  }

  /* 3.6) 试验/自造零件（2026-11-26 他拍板：先用后入库）：
   *      PART_FX 里带 apply 的零件（trial 通道来的）在这里统一驱动。
   *      契约：apply(scene, seg, lt, t) —— scene=本段容器, lt=段内秒, t=全片秒。
   *      apply 自己管 DOM 创建（幂等）和逐帧更新；坏零件 try 住，不许拖垮整帧。 */
  /* ★ 2026-11-26 22:56 两处修复：
   * ① 原来写的是 X.apply，但 seek 里 segFx 的返回值存在 fx 里，X 未声明
   *   → typeof X.apply 抛 ReferenceError → seek() 每帧崩溃 → __READY__ 永远
   *   不置位 → render_frames.js 等 8 秒后照截 → 设计层整层死掉
   *   （成片只剩 ffmpeg 背景层 + PIL 字幕 = 黑底字幕片）。这就是黑片根因。
   * ② segFx 是平铺合并（out[k]=f[k]），一段挂多个带 apply 的零件时
   *   只有最后一个能画。总调度新编排每段挂 3 个试验件 → 必须逐个驱动。
   *   这里直接遍历 s.parts 查 PART_FX，挂几个画几个；坏件 try 住只丢自己。 */
  for (const pid of (s.parts || [])) {
    const P = (typeof PART_FX !== 'undefined') && PART_FX[pid];
    if (P && typeof P.apply === 'function') {
      try { P.apply(scene, s, lt, t); } catch (e) { /* 零件崩了只丢这个零件的画面 */ }
    }
  }

  /* 4) HUD：这些数字必须真在动。帧号、时间码、进度条，
   *    静止的装饰一眼就假 */
  const frame = Math.round(t * FPS);
  const role = s.role || 'feature';
  const q = (id) => hudBox.querySelector('#' + id);
  q('hudRole').textContent = `${ROLE_CN[role] || role} · ${SHOT_CN[s.shot] || s.shot} · ${FORM_CN[formOf(s).zone]}`;
  q('hudLive').textContent = `#${String(frame).padStart(5, '0')}`;
  q('hudSeg').textContent = `${String(i + 1).padStart(2, '0')} / ${String(SEGS.length).padStart(2, '0')}`;
  q('hudTime').textContent = `T+${t.toFixed(2)} / ${TOTAL.toFixed(2)}s`;
  q('hudProg').style.width = ((t / TOTAL) * 100).toFixed(2) + '%';
}

window.__seek = seek;

/* 等字体真正到位再放行 —— 否则前几十帧会用 fallback 字体，字形完全不同 */
(async () => {
  try {
    if (document.fonts && document.fonts.ready) await document.fonts.ready;
  } catch (e) { /* 忽略：字体 API 不可用时直接放行 */ }
  seek(0);
  // 两帧 rAF，确保样式计算与布局已经落地
  requestAnimationFrame(() => requestAnimationFrame(() => { window.__READY__ = true; }));
})();

/* ── 静态帧判定（给离线渲染器用）────────────────────────────────
 * 为什么要有这个：实测 80 秒片子 2400 帧里只有 447 个唯一画面（重复率 81.4%），
 * 静态段相邻帧像素差为 0。但 Chrome 截一帧要 121ms，占整条流水线 58% 的时间。
 * 让渲染器在截屏前问一句"这一时刻有动画在跑吗"，没有就复制上一帧，
 * 能把设计层从 75s 压到 14s。判断在 JS 里做，成本接近于零。
 *
 * 判据：段内时间超过 motion（默认 0.6s）就认为动效已结束。
 * motion 宁可给长一点 —— 多渲几帧无害，判早了画面会卡住。
 */
window.__isStatic = function (t) {
  const segs = window.__SEGS__ || [];
  for (let i = 0; i < segs.length; i++) {
    const s = segs[i];
    if (t >= s.cut_in && t < s.cut_out) {
      // hold 零件（mt_hold_long）要求这一段多停 2 秒看画面，
      // 这 2 秒里画面确实还在变（数字滚动 / 划线生长），不能当静态帧复用。
      const hold = segHoldOf(s);
      return (t - s.cut_in) > Math.max(s.motion != null ? s.motion : 0.6, hold);
    }
  }
  return true;
};

/* 某一段因为零件要求而需要「多算作动效」的秒数
 * ★ 2026-11-26 修：一段可挂多个试验件，hold 取所有挂载零件的最大值
 *   （segFx 平铺合并是"最后一个赢"，多件时会算短动效窗口 → 静态帧提前复用） */
function segHoldOf(s) {
  let hold = 0;
  if (s && typeof segFx === 'function') {
    const X = segFx(s);
    if (X.hold) hold = X.hold;
  }
  for (const pid of ((s && s.parts) || [])) {
    const P = (typeof PART_FX !== 'undefined') && PART_FX[pid];
    if (P && P.hold) hold = Math.max(hold, P.hold);
  }
  return hold;
}

/* 一次性返回所有"动效进行中"的区间 [[起, 止], ...]。
 * 为什么不逐帧问：逐帧问要一次 CDP 往返（约 160ms 实测），300 帧就是 48 秒，
 * 把复用的收益全吃掉。一次取回区间，渲染器本地判断，零 IPC。
 * ★ 2026-11-27：零件可声明 motion:'continuous'（如进度条跟随播放逐帧变化）——
 *   这种零件所在的段整段都是动效区间，静态帧复用必须放行，
 *   否则进度条会被硬链接冻结在段首状态（实测踩坑）。 */
window.__motionRanges = function () {
  const segs = window.__SEGS__ || [];
  const out = [];
  for (let i = 0; i < segs.length; i++) {
    const s = segs[i];
    const m = Math.max(s.motion != null ? s.motion : 0.6, segHoldOf(s));
    out.push([s.cut_in, Math.min(s.cut_in + m, s.cut_out)]);
    let continuous = false;
    for (const pid of (s.parts || [])) {
      const P = (typeof PART_FX !== 'undefined') && PART_FX[pid];
      if (P && P.motion === 'continuous') { continuous = true; break; }
    }
    if (continuous) out.push([s.cut_in, s.cut_out]);
  }
  return out;
};
