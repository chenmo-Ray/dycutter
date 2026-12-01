/* CutDesk · app.js
 *
 * 这个文件的全部职责：把「一份时间轴」在浏览器里实时演出来。
 * 它不碰渲染、不碰编码 —— 那是 Renderer 的事。
 * 纪律：这里算出来的任何一个像素，都必须和离线渲染一致，
 *      否则预览就是谎言。所以所有版式参数只有这一份，Renderer 从同一个 timeline.json 读。
 */

/* 版式常量（FPS / LAYOUT / ROLE_COLOR / EMPHASIS）在 scene.js，预览与渲染共用一份 */

/* ═══════════════ 状态 ═══════════════ */
const S = {
  proj: null,
  segs: [],
  track: null,
  t: 0,
  playing: false,
  activeSeg: -1,
  layers: { shot: true, design: true, subs: true, hud: true },
  stageScale: 1,
  // 没有预览代理 = 画面不会走时间，入场动画永远停在 0 帧（全透明）。
  // 这时候强制按「入场已完成」画，否则打开就是一块黑板，什么都标不了。
  still: false,
};

const $ = (s) => document.querySelector(s);
const clamp = (v, a, b) => (v < a ? a : v > b ? b : v);
const lerp = (a, b, p) => a + (b - a) * p;
const easeOut = (p) => 1 - Math.pow(1 - p, 3);
const easeInOut = (p) => (p < .5 ? 4 * p * p * p : 1 - Math.pow(-2 * p + 2, 3) / 2);

/* ═══════════════ 载入 ═══════════════ */
/* 支持 /editor?task=<id> 直接开某个任务：
   多任务并行时不用来回切换「当前任务」，也不会把别人的当前选中改掉。 */
const QTASK = (function () {
  try { return new URLSearchParams(location.search).get('task') || ''; } catch (e) { return ''; }
})();

async function boot() {
  const r = await fetch('/api/project' + (QTASK ? '?task=' + encodeURIComponent(QTASK) : ''));
  const p = await r.json();
  S.proj = p;
  S.segs = p.segments || [];
  S.track = p.track || null;
  S.form = p.form || null;      // 审计 P0-2：学来的版式进精剪台（applyForm 消费）

  $('#projName').textContent =
    `${p.name} · ${p.total.toFixed(2)}s · ${S.segs.length} 段`;
  $('#segCount').textContent = S.segs.length;
  $('#ttotal').textContent = p.total.toFixed(2) + 's';

  // 背景素材：有就铺上去，没有就留 CSS 的默认底。
  // ★ 精剪台**必须**显示背景 —— 用户在这里判断画面好不好看，
  //   看不到背景等于在盲修；成片那边由 ffmpeg 叠同一张，两边才一致。
  const bgEl = $('#bg');
  if (bgEl && p.bgUrl) {
    bgEl.style.backgroundImage = `url("${p.bgUrl}")`;
    bgEl.style.backgroundSize = '1920px 1080px';
    bgEl.style.backgroundPosition = '0 0';
    bgEl.style.backgroundRepeat = 'no-repeat';
    bgEl.classList.add('hasImg');
  } else if (bgEl) {
    bgEl.classList.remove('hasImg');   // 退回纯色+网格（.bg::before 那层）
  }

  tlReset();            // 先建切点数组，后面所有绘制都读它，不读 segments 里的散值
  buildSegList();
  buildTimeline();
  buildScenes();
  buildHud();
  fitStage();

  S.still = !p.proxyUrl;
  const v = $('#v');
  if (!p.proxyUrl) {
    // 没有代理不是错误：编排还没跑到渲染那一步，如实说，别弹「加载失败」吓人
    toast('还没有预览代理（渲染一次后才有）· 版式仍可调');
  } else {
    v.src = p.proxyUrl;
    v.addEventListener('loadedmetadata', () => {
      S.t = 0;
      render(0);
      toast('就绪 · ' + (p.proxyOk ? '代理已加载' : '代理缺失'));
    });
    v.addEventListener('error', () => toast('代理加载失败：' + p.proxyUrl));
  }

  // ★ 没有代理也必须先渲一帧：设计层/字幕/HUD 都是 DOM 画的，
  //   不渲就是一块空舞台 —— 标注层无从下圈，检查器也没段可改，等于盲修。
  if (S.segs.length) render(0);

  bindUI();
  tlBindDrag();
  tlBindBar();
  requestAnimationFrame(loop);
}

/* ═══════════════ 舞台缩放 ═══════════════ */
function fitStage() {
  const wrap = $('#stageWrap');
  const pad = 36;
  const aw = wrap.clientWidth - pad, ah = wrap.clientHeight - pad;
  const s = Math.min(aw / 1920, ah / 1080);
  S.stageScale = s;
  // 绝对定位居中 + 缩放：不参与 flex 布局，所以不会撑破容器
  $('#stage').style.transform = `translate(-50%,-50%) scale(${s})`;
}
window.addEventListener('resize', () => S.proj && fitStage());

/* ═══════════════ 左栏：段落列表 ═══════════════ */
/* 章节：10 分钟的片子有 60+ 段，一次性铺开看不完。
 * 有 chapters[] 就用（M3 编排产出），没有就按 5 段自动分组 —— 不能因为缺数据就空白。 */
function chaptersOf() {
  if (S.proj && S.proj.chapters && S.proj.chapters.length) return S.proj.chapters;
  const out = [];
  for (let i = 0; i < S.segs.length; i += 5) {
    const grp = S.segs.slice(i, i + 5);
    out.push({
      i: out.length + 1, title: '第 ' + (out.length + 1) + ' 章',
      t_in: grp[0].cut_in, t_out: grp[grp.length - 1].cut_out, auto: true,
    });
  }
  return out;
}

function buildSegList() {
  const box = $('#segList');
  box.innerHTML = '';
  const chs = chaptersOf();
  chs.forEach((ch) => {
    const head = document.createElement('div');
    head.className = 'chapHead';
    head.innerHTML = '<b>' + esc(ch.title || '') + '</b><span>' +
      fmtT(ch.t_in) + ' – ' + fmtT(ch.t_out) + '</span>';
    head.onclick = () => seek(ch.t_in + 0.02);
    box.appendChild(head);

    S.segs.forEach((s, i) => {
      if (s.cut_in < ch.t_in - 1e-6 || s.cut_in >= ch.t_out - 1e-6) return;
      const el = document.createElement('div');
      el.className = 'seg';
      el.dataset.i = i;
      const c = ROLE_COLOR[s.role] || '#8d9199';
      const pc = (s.parts || []).length;
      el.innerHTML = `
      <div class="n">${String(i + 1).padStart(2, '0')}</div>
      <div class="body">
        <div class="tx">${esc(s.text || '')}</div>
        <div class="m">
          <span class="role" style="background:${c}">${ROLE_CN[s.role] || s.role}</span>
          <span class="shot">${s.form || s.shot}</span>
          ${pc ? `<span class="shot" title="${(s.parts || []).join(' / ')}">零件 ${pc}</span>` : ''}
        </div>
      </div>
      <div class="d">${(s.dur ?? (s.cut_out - s.cut_in)).toFixed(1)}s</div>`;
      el.onclick = () => seek(s.cut_in + 0.02);
      box.appendChild(el);
    });
  });
}

/* ═══════════════ 时间轴 v2：真·多轨可编辑 ═══════════════
   ─────────────────────────────────────────────
   数据模型只有一条「切点数组」TL.bounds，段 i = [b[i], b[i+1]]。
   为什么不给每段各存 cut_in/cut_out：两段共享一个切点，各存一份就会出现
   「上段右端改了、下段左端没改」——空洞或叠帧，渲染出来直接对不上。
   只有一份数组，就永远连续、无重叠，total 也永远等于最后一个切点。

   编辑动作只有四个，全部落在同一份数组上：
     裁左端 = 改 b[i]   裁右端 = 改 b[i+1]   分割 = 插一个切点   删除 = 抽掉一个切点
*/
const TL = {
  zoom: 1,
  snap: true,
  bounds: [],        // [0, ..., total]
  dirty: false,
  undo: [],
  redo: [],
  drag: null,        // {kind:'trim-l'|'trim-r'|'scrub', i, b0, t0}
  minGap: 0.12,      // 最短段长：低于这个值，手一抖就把一段删没了
};

function tlReset() {
  TL.bounds = [];
  S.segs.forEach((s, i) => {
    if (i === 0) TL.bounds.push(+s.cut_in || 0);
    TL.bounds.push(+s.cut_out || 0);
  });
  if (!TL.bounds.length) TL.bounds = [0, 0];
  TL.dirty = false; TL.undo = []; TL.redo = [];
  _savedSig = tlSig();      // 载入即「已保存」，之后的差异才算改动
  tlPaintDirty();
}

function tlTotal() { return TL.bounds.length ? TL.bounds[TL.bounds.length - 1] : 0; }

/* 切点 → 段落字段。所有编辑动作结束后都要过这一道，别让两处数据打架。 */
function tlSyncSegs() {
  S.segs.forEach((s, i) => {
    s.cut_in = +TL.bounds[i].toFixed(3);
    s.cut_out = +TL.bounds[i + 1].toFixed(3);
    s.dur = +(s.cut_out - s.cut_in).toFixed(3);
  });
  // 段号一律 1 基重排（审计 P0-1）：分割复制旧段时 i 会撞号，seg_00X.mp4
  // 互相覆盖 → 拼接丢段/重复段、改片建议套错段。同步时间时顺手重编号，
  // 分割/合并/删除三个编辑入口都过这里，一处修全覆盖。
  S.segs.forEach((s, i) => { s.i = i + 1; });
  S.proj.total = tlTotal();
  const tt = $('#ttotal'); if (tt) tt.textContent = S.proj.total.toFixed(2) + 's';
  const pn = $('#projName');
  if (pn && S.proj.name) {
    pn.textContent = `${S.proj.name} · ${S.proj.total.toFixed(2)}s · ${S.segs.length} 段`;
  }
}

/* 时间 ↔ 像素：内层宽度随 zoom 变，所以一律用比例算，不缓存 px */
function tlPct(t) { const T = tlTotal() || 1; return (t / T) * 100; }
function tlTimeAt(clientX) {
  const r = $('#tlInner').getBoundingClientRect();
  const p = clamp((clientX - r.left) / Math.max(1, r.width), 0, 1);
  return p * (tlTotal() || 0);
}
/* 吸附半径换算成秒：6px 对应的时长，缩放后手感一致 */
function tlSnapSec() {
  const w = $('#tlInner').clientWidth || 800;
  return (6 / w) * (tlTotal() || 1);
}

function tlStep(total) {
  // 目标：刻度间距 ≥ 68px。缩放后可见时长变短，刻度必须跟着变密。
  const w = ($('#tlInner') || {}).clientWidth || 800;
  const minStep = (68 * total) / Math.max(1, w);
  const cands = [0.2, 0.5, 1, 2, 5, 10, 15, 30, 60, 120, 300, 600];
  for (const c of cands) if (c >= minStep) return c;
  return cands[cands.length - 1];
}

function buildTimeline() {
  const total = tlTotal() || 1;
  buildChapTrack(total);
  tlDrawRuler(total);
  tlDrawClips(total);
  tlDrawSubs(total);
  $('#tlEmpty').classList.toggle('on', !S.segs.length);
}

function tlDrawRuler(total) {
  const ru = $('#ruler');
  ru.innerHTML = '';
  const step = tlStep(total);
  const minor = step / 5;
  // ★ 用整数倍数乘出来，不要 t += minor 累加：浮点累加会让「该是整秒」的位置
  //   差 1e-13 判不成主刻度，刻度线上出现 0:02 / 0:03 这种跳字（实测踩过）。
  const n = Math.floor(total / minor + 1e-6);
  for (let k = 0; k <= n; k++) {
    const t = k * minor;
    const isMajor = k % 5 === 0;
    const i = document.createElement('i');
    if (!isMajor) i.className = 'min';
    i.style.left = tlPct(t) + '%';
    ru.appendChild(i);
    if (!isMajor) continue;
    const sp = document.createElement('span');
    sp.style.left = tlPct(t) + '%';
    sp.textContent = (step < 1)
      ? t.toFixed(1) + 's'
      : fmtT(t);
    ru.appendChild(sp);
  }
}

function tlDrawClips(total) {
  const st = $('#segTrack');
  st.innerHTML = '';
  S.segs.forEach((s, i) => {
    const t0 = TL.bounds[i], t1 = TL.bounds[i + 1];
    const el = document.createElement('div');
    el.className = 'blk';
    el.dataset.i = i;
    el.style.left = tlPct(t0) + '%';
    el.style.width = `calc(${tlPct(t1 - t0)}% - 2px)`;
    el.style.background = ROLE_COLOR[s.role] || '#8d9199';
    el.style.opacity = s.shot === 'broll' ? .55 : 1;
    el.title = `#${i + 1} ${s.form || s.shot} · ${(t1 - t0).toFixed(2)}s`;
    el.innerHTML =
      `<span>${i + 1}</span>` +
      `<div class="bd">${esc((s.text || '').slice(0, 26))}</div>` +
      `<i class="h l" data-h="l"></i><i class="h r" data-h="r"></i>`;
    st.appendChild(el);
  });
  tlMarkActive(segAt(S.t));
}

function tlDrawSubs(total) {
  const sb = $('#subTrack');
  sb.innerHTML = '';
  S.segs.forEach((s, i) => {
    const t0 = TL.bounds[i], t1 = TL.bounds[i + 1];
    const el = document.createElement('div');
    el.className = 'sb';
    el.dataset.i = i;
    el.style.left = tlPct(t0) + '%';
    el.style.width = `calc(${tlPct(t1 - t0)}% - 2px)`;
    el.innerHTML = `<span>${esc((s.text || '').slice(0, 40))}</span>`;
    el.onclick = (e) => { e.stopPropagation(); seek(t0 + 0.02); };
    sb.appendChild(el);
  });
}

function tlMarkActive(i) {
  document.querySelectorAll('#segTrack .blk').forEach((e, k) => e.classList.toggle('active', k === i));
  document.querySelectorAll('#subTrack .sb').forEach((e, k) => e.classList.toggle('active', k === i));
}

/* ── 撤销 / 重做 ──
   快照只存「切点 + 段落业务字段」，不存 DOM 缓存（_els/_orig），
   存了会越来越大，而且还原时会把废弃节点塞回界面。 */
function tlSnap() {
  return {
    bounds: TL.bounds.slice(),
    segs: S.segs.map((s) => {
      const o = {};
      Object.keys(s).forEach((k) => { if (k[0] !== '_') o[k] = s[k]; });
      return o;
    }),
    sel: segAt(S.t),
  };
}
function tlRestore(sn) {
  TL.bounds = sn.bounds.slice();
  S.segs.length = 0;
  sn.segs.forEach((s) => S.segs.push(JSON.parse(JSON.stringify(s))));
  tlSyncSegs();
  buildSegList(); buildTimeline(); buildScenes();
  render(Math.min(S.t, tlTotal() - 0.001));
  _insSeg = -1;
  tlRefreshDirty();      // 撤销回到保存点时，标记必须自己消失
}
function tlPushUndo() {
  TL.undo.push(tlSnap());
  if (TL.undo.length > 50) TL.undo.shift();
  TL.redo = [];
}
function tlDoUndo() {
  if (!TL.undo.length) { toast('没有可撤销的改动了'); return; }
  TL.redo.push(tlSnap());
  tlRestore(TL.undo.pop());
  toast('已撤销');
}
function tlDoRedo() {
  if (!TL.redo.length) { toast('没有可重做的改动了'); return; }
  TL.undo.push(tlSnap());
  tlRestore(TL.redo.pop());
  toast('已重做');
}

function tlSetDirty(v) {
  TL.dirty = v;
  tlPaintDirty();
}
/* 「未保存」不该靠一个开关记，而该拿当前状态和上次保存的快照比。
   用开关记会出现两种假信号：撤销回到原样还显示未保存、保存后接着改反而没提示。
   签名只取会落盘的字段，几十段拼字符串，开销可以忽略。 */
let _savedSig = '';
function tlSig() {
  return JSON.stringify(TL.bounds) + '|' + S.segs.map((s) =>
    [s.cut_in, s.cut_out, s.text || '', s.headline || '', s.accent || '',
     s.role || '', s.form || '', s.shot || ''].join(',')).join(';');
}
function tlRefreshDirty() {
  TL.dirty = tlSig() !== _savedSig;
  tlPaintDirty();
}
function tlPaintDirty() {
  const d = $('#tlDirty');
  if (d) d.classList.toggle('on', !!TL.dirty);
  const b = $('#btnSave');
  if (b) b.style.borderColor = TL.dirty ? 'var(--acc)' : '';
  document.title = (TL.dirty ? '● ' : '') + '落剪 LuoJian · 精剪台';
}

/* ── 四个编辑动作 ── */
function tlSplit() {
  const t = S.t;
  const i = segAt(t);
  const s = S.segs[i];
  if (!s) return;
  if (t - s.cut_in < TL.minGap || s.cut_out - t < TL.minGap) {
    toast('播放头太靠边，切不出来'); return;
  }
  tlPushUndo();
  TL.bounds.splice(i + 1, 0, +t.toFixed(3));
  const ratio = (t - s.cut_in) / Math.max(1e-6, s.cut_out - s.cut_in);
  const txt = s.text || '';
  const at = Math.max(1, Math.min(txt.length - 1, Math.round(txt.length * ratio)));
  const b = {};
  Object.keys(s).forEach((k) => { if (k[0] !== '_') b[k] = s[k]; });
  b.text = txt.slice(at);
  b.headline = '';               // 后半段的大字让用户自己定，别把前半段的标题复制一遍
  b.accent = '';
  s.text = txt.slice(0, at);
  S.segs.splice(i + 1, 0, b);
  tlSyncSegs();
  buildSegList(); buildTimeline(); buildScenes();
  _insSeg = -1;
  render(S.t);
  tlRefreshDirty();
  toast('已在 ' + S.t.toFixed(2) + 's 处分割 · 后半段标题待填');
}

/* 删除 = 合并相邻段。为什么不是「把这段从片子里掐掉」：
   渲染链（design/render.py）的输出帧号直接等于源视频帧号，整条片子按
   源时间连续写帧，没有「跳剪」概念 —— 真掐掉一段会让后面所有帧错位、
   口型对不上。所以这一版只做分段合并（画面和声音都不动），
   合并是分割的反操作，误拆一句时正好用得上。
   ★ 真删（跳剪）要改 render 的帧索引、音频拼接、total 语义三处，另立项。 */
function tlDelete() {
  if (S.segs.length <= 1) { toast('只剩一段了，合并无可合并'); return; }
  const i = segAt(S.t);
  const s = S.segs[i];
  if (!s) return;
  tlPushUndo();
  const j = i > 0 ? i - 1 : i + 1;          // 首段没有上一段，就并给下一段
  const a = Math.min(i, j), b = Math.max(i, j);
  S.segs[a].text = (S.segs[a].text || '') + (S.segs[b].text || '');
  S.segs.splice(b, 1);
  TL.bounds.splice(a + 1, 1);               // 抽掉两段之间的切点，其它一律不动
  tlSyncSegs();
  buildSegList(); buildTimeline(); buildScenes();
  _insSeg = -1;
  seek(TL.bounds[a] + 0.02);
  tlRefreshDirty();
  toast(`已把第 ${i + 1} 段并入相邻段（画面不动，只取消分段）· Ctrl+S 保存`);
}

/* ── 拖拽：裁两端 / 拖播放头 ── */
function tlBindDrag() {
  const inner = $('#tlInner');
  const tip = $('#tlTip');

  const showTip = (e, txt) => {
    tip.textContent = txt;
    tip.style.left = (e.clientX + 12) + 'px';
    tip.style.top = (e.clientY - 26) + 'px';
    tip.classList.add('on');
  };
  const hideTip = () => tip.classList.remove('on');

  inner.addEventListener('pointerdown', (e) => {
    if (!S.segs.length) return;
    const h = e.target.closest('.h');
    const blk = e.target.closest('.blk');

    if (h && blk) {
      // 裁切：记下按下瞬间的切点快照，后面按位移整体重算，
      // 不用累加 —— 累加会漂，拖久了切点就跑偏。
      const i = +blk.dataset.i;
      const side = h.dataset.h === 'l' ? 'l' : 'r';
      TL.drag = {
        kind: 'trim-' + side, i,
        t0: tlTimeAt(e.clientX),
        b0: TL.bounds.slice(),
        pushed: false,          // 真的改了才记撤销点，不然点一下没拖也算改动
      };
      pause();
      inner.setPointerCapture?.(e.pointerId);
      e.preventDefault();
      return;
    }

    if (blk) {
      seek(tlTimeAt(e.clientX));
      return;
    }
    // 空白处：拖播放头 scrub
    TL.drag = { kind: 'scrub' };
    pause();
    seek(tlTimeAt(e.clientX));
    inner.setPointerCapture?.(e.pointerId);
  });

  inner.addEventListener('pointermove', (e) => {
    if (!TL.drag) return;
    const t = tlTimeAt(e.clientX);

    if (TL.drag.kind === 'scrub') { seek(t); return; }

    const d = TL.drag;
    const idx = d.kind === 'trim-l' ? d.i : d.i + 1;      // 改的是哪一个切点
    // 首尾两个切点是片头片尾，不许越过素材边界：
    // 不设这个兜底时 bounds[-1] 是 undefined，clamp 出来是 NaN，色块会瞬间消失。
    if (idx <= 0 || idx >= TL.bounds.length - 1) return;
    const lo = TL.bounds[idx - 1] + TL.minGap;
    const hi = TL.bounds[idx + 1] - TL.minGap;
    let nb = d.b0[idx] + (t - d.t0);
    nb = clamp(nb, lo, hi);

    if (TL.snap) {
      const tol = tlSnapSec();
      const cands = [Math.round(nb), S.t];
      for (const c of cands) {
        if (Math.abs(nb - c) < tol && c > lo && c < hi) { nb = c; break; }
      }
    }
    nb = +nb.toFixed(3);
    if (nb === TL.bounds[idx]) return;
    if (!d.pushed) { tlPushUndo(); d.pushed = true; }

    TL.bounds[idx] = nb;
    tlSyncSegs();
    tlReposition();
    showTip(e, `#${d.i + 1} ${nb.toFixed(2)}s · 段长 ${(TL.bounds[d.i + 1] - TL.bounds[d.i]).toFixed(2)}s`);
    render(Math.min(S.t, tlTotal() - 0.001));
  });

  function end(e) {
    if (!TL.drag) return;
    const changed = TL.drag.kind !== 'scrub' && TL.drag.pushed;
    TL.drag = null;
    hideTip();
    if (changed) {
      buildSegList(); buildTimeline(); buildScenes();
      _insSeg = -1;
      syncInspector(segAt(S.t));
      tlRefreshDirty();
      toast('切点已改（未保存）· Ctrl+S 落盘，重渲染才进成片');
    }
  }
  inner.addEventListener('pointerup', end);
  inner.addEventListener('pointercancel', end);
  window.addEventListener('pointerup', end);
}

/* 拖拽过程中的轻量重排：只改位置，不重建 DOM。
   重建会销毁正在拖的那个节点，指针捕获当场丢，手一松就断 —— 这是第一版踩过的坑。 */
function tlReposition() {
  const T = tlTotal() || 1;
  const st = $('#segTrack');
  const sb = $('#subTrack');
  Array.prototype.forEach.call(st.children, (el, i) => {
    const a = TL.bounds[i], b = TL.bounds[i + 1];
    el.style.left = (a / T) * 100 + '%';
    el.style.width = `calc(${((b - a) / T) * 100}% - 2px)`;
    const tt = el.querySelector('.bd');
    if (tt) tt.textContent = (S.segs[i].text || '').slice(0, 26);
  });
  Array.prototype.forEach.call(sb.children, (el, i) => {
    const a = TL.bounds[i], b = TL.bounds[i + 1];
    el.style.left = (a / T) * 100 + '%';
    el.style.width = `calc(${((b - a) / T) * 100}% - 2px)`;
    const sp = el.querySelector('span');
    if (sp) sp.textContent = (S.segs[i].text || '').slice(0, 40);
  });
  const ph = $('#playhead');
  if (ph) ph.style.left = (S.t / T) * 100 + '%';
}

/* ── 工具条 / 缩放 / 保存 ── */
function tlApplyZoom() {
  const inner = $('#tlInner'), sc = $('#tlScroll');
  if (!inner) return;
  inner.style.width = (TL.zoom * 100) + '%';
  tlDrawRuler(tlTotal() || 1);
  // 缩放后把播放头拉回视野，否则放大一次就得自己滚回去找
  const x = (S.t / (tlTotal() || 1)) * inner.clientWidth;
  if (x < sc.scrollLeft + 30 || x > sc.scrollLeft + sc.clientWidth - 30) {
    sc.scrollLeft = Math.max(0, x - sc.clientWidth * 0.4);
  }
}

function tlBindBar() {
  const on = (id, fn) => { const el = $(id); if (el) el.onclick = fn; };
  on('#tlSplit', tlSplit);
  on('#tlDel', tlDelete);
  on('#tlUndo', tlDoUndo);
  on('#tlRedo', tlDoRedo);
  on('#tlSave', tlSave);
  on('#btnSave', tlSave);

  const snap = $('#tlSnap');
  if (snap) {
    snap.classList.toggle('on', TL.snap);
    snap.onclick = () => {
      TL.snap = !TL.snap;
      snap.classList.toggle('on', TL.snap);
      toast(TL.snap ? '吸附已开：整秒 / 播放头' : '吸附已关：自由裁切');
    };
  }
  const sel = $('#tlSelect');
  if (sel) sel.onclick = () => toast('选择工具：点时间轴定位，拖两端裁切');

  const z = $('#tlZoom');
  if (z) {
    z.value = String(TL.zoom);
    z.oninput = () => { TL.zoom = +z.value || 1; tlApplyZoom(); };
  }
  // Ctrl + 滚轮缩放：剪片软件的标准手势，比去拖滑块快
  const sc = $('#tlScroll');
  if (sc) sc.addEventListener('wheel', (e) => {
    if (!e.ctrlKey) return;
    e.preventDefault();
    TL.zoom = clamp(+(TL.zoom + (e.deltaY > 0 ? -0.5 : 0.5)).toFixed(1), 1, 12);
    if (z) z.value = String(TL.zoom);
    tlApplyZoom();
  }, { passive: false });
}

async function tlSave() {
  if (!S.segs.length) { toast('没有段落可保存'); return; }
  const segs = S.segs.map((s) => {
    const o = {};
    Object.keys(s).forEach((k) => { if (k[0] !== '_') o[k] = s[k]; });
    return o;
  });
  const btn = $('#tlSave');
  if (btn) btn.disabled = true;
  try {
    const r = await fetch('/api/cut/save', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ task: QTASK || S.proj.name, total: tlTotal(), segments: segs }),
    });
    const j = await r.json().catch(() => ({}));
    if (!r.ok || !j.ok) { toast('保存失败：' + (j.error || r.status)); return; }
    _savedSig = tlSig();
    tlRefreshDirty();
    toast('已保存 cut.json · 原件备份 ' + (j.backup || ''));
  } catch (e) {
    toast('保存失败：' + e.message);
  } finally {
    if (btn) btn.disabled = false;
  }
}

/* ═══════════════ 场景（设计层） ═══════════════ */
function buildScenes() {
  const box = $('#design');
  box.innerHTML = '';
  S.segs.forEach((s, i) => {
    const el = document.createElement('div');
    el.className = 'scene';
    el.dataset.i = i;
    el.innerHTML = sceneHTML(s, i);
    box.appendChild(el);
    // 缓存可动画元素（scale 由零件 mt_enter_scale 打开，见 scene.js PART_FX）
    s._els = [...el.querySelectorAll('[data-in]')].map((n) => {
      const [d, du, dir] = (n.dataset.in || '0,0.5,up').split(',');
      return { n, delay: +d, dur: +du, dir: dir || 'up',
               scale: n.dataset.scale === '1' };
    });
  });
}

/* ═══════════════ HUD ═══════════════ */
function buildHud() {
  $('#hud').innerHTML = hudHTML();
}

/* ═══════════════ 画面窗口 ═══════════════ */
function segAt(t) {
  for (let i = 0; i < S.segs.length; i++) {
    const s = S.segs[i];
    if (t >= s.cut_in && t < s.cut_out) return i;
  }
  return S.segs.length - 1;
}

function trackSeg(i) {
  const tr = S.track;
  if (!tr || !tr.segments) return null;
  return tr.segments[i] || null;
}

/* 曲线插值：t 落在哪两个 key 之间就线性插值 */
function cropAt(i, t) {
  const ts = trackSeg(i);
  if (!ts) return { x0: 0, y0: 0, w: 1080, h: 1920 };
  const ks = ts.keys;
  const c = ts.crop;
  if (!ks || ks.length < 2) return c;
  if (t <= ks[0][0]) return { x0: ks[0][1], y0: ks[0][2], w: c.w, h: c.h };
  if (t >= ks[ks.length - 1][0]) {
    const k = ks[ks.length - 1];
    return { x0: k[1], y0: k[2], w: c.w, h: c.h };
  }
  for (let k = 1; k < ks.length; k++) {
    if (t <= ks[k][0]) {
      const a = ks[k - 1], b = ks[k];
      const p = (t - a[0]) / Math.max(1e-6, b[0] - a[0]);
      const e = easeInOut(p);
      return { x0: lerp(a[1], b[1], e), y0: lerp(a[2], b[2], e), w: c.w, h: c.h };
    }
  }
  return { x0: ks[0][1], y0: ks[0][2], w: c.w, h: c.h };
}

function applyShot(t, i) {
  const s = S.segs[i];
  const box = $('#shotBox');
  const v = $('#v');
  if (!S.layers.shot) { box.style.display = 'none'; return; }
  box.style.display = '';
  box.style.background = 'transparent';

  // ★ 预览用的是**带 alpha 的整幅代理**（cut_alpha.webm），抠像已经在文件里了。
  //   所以这里不能走下面那套「按 track 裁切曲线放大」的逻辑 —— 那套是给不透明
  //   矩形代理用的，会把整幅画面当成裁切源再放大 2.5 倍，人像位置全乱。
  //   几何规则必须和 render.py 的 _person_place 完全一致：contain + 贴底靠左。
  if (S.proj && S.proj.alpha) {
    // ★ 这里不能只认 pip/full：left/right 是 2026-11-23 新增的语义形态，
    //   写死三目会把它们全当成全屏，预览和成片就又对不上了。
    const F2 = FORM[s.form] || FORM.neutral;
    const f = { bx: F2.bx, by: F2.by, bw: F2.bw, bh: F2.bh };
    const vw = v.videoWidth || 1920, vh = v.videoHeight || 1080;
    const sc = Math.min(f.bw / vw, f.bh / vh);
    const w = vw * sc, h = vh * sc;
    // 贴边规则跟 render.py 的 _person_place 一致：left 贴左、right 贴右、其余贴窗口左
    let x = f.bx;
    if (s.form === 'left') x = 0;
    else if (s.form === 'right') x = 1920 - w;
    const y = f.by + f.bh - h;
    box.style.left = x + 'px'; box.style.top = y + 'px';
    box.style.width = w + 'px'; box.style.height = h + 'px';
    box.style.borderRadius = '0';
    v.style.width = vw + 'px'; v.style.height = vh + 'px';
    v.style.transform = 'scale(' + sc.toFixed(5) + ')';
    v.style.transformOrigin = '0 0';
    return;
  }

  const F = formOf(s);
  const bw = F.bw, bh = F.bh, bx = F.bx, by = F.by;

  // 全屏铺满时窗口就是画幅本身，圆角会露出底色，必须关掉
  box.style.borderRadius = F.zone === 'full' ? '0' : '';
  // ★ 人像小窗必须带「视频框」（用户定的硬规矩）：框底+描边+四角角标。
  //   全屏形态不加框 —— 它就是整个画面，加框等于给画幅镶边。
  box.classList.toggle('framed', F.zone !== 'full');

  // ★ 坐标系换算：track.json 的裁切坐标是 1080×1920 源坐标，
  //   但预览里 <video> 挂的是 540×960 代理。不换算的话 sc 会小一半，
  //   人像缩在窗口里、四周留空 —— 这正是之前窗口"没填满"的原因。
  const srcW = (S.track && S.track.src_w) || 1080;
  const srcH = (S.track && S.track.src_h) || 1920;
  const vw = v.videoWidth || srcW;
  const k = vw / srcW;

  // 人像裁切源 = 一条 16:9 横带（和 design/render.py 的 band_crop 同一套算法）
  // 宽度取满、高度按 16:9 反算、垂直中心跟着人脸框走。
  // 直接拿人脸框去 cover 全屏要放大 3 倍多，画质崩且只剩一张脸。
  const c = cropAt(i, t);
  const bandW = srcW * (F.ratio || 1);
  const bandH = (bandW * 9) / 16;
  const cx = c.x0 + c.w / 2;
  const cy = c.y0 + c.h / 2;
  const sx0 = Math.max(0, Math.min(cx - bandW / 2, srcW - bandW));
  const sy0 = Math.max(0, Math.min(cy - bandH / 2, srcH - bandH));

  const cw = bandW * k, ch = bandH * k, cx0 = sx0 * k, cy0 = sy0 * k;

  const sc = Math.max(bw / cw, bh / ch);   // cover：绝不留在黑边
  const sw = cw * sc, sh = ch * sc;
  const offX = (bw - sw) / 2, offY = (bh - sh) / 2;

  box.style.left = bx + 'px';
  box.style.top = by + 'px';
  box.style.width = bw + 'px';
  box.style.height = bh + 'px';

  // 关键：先平移到「裁切框左上角对齐窗口左上角」，再绕左上角缩放
  const tx = offX - cx0 * sc;
  const ty = offY - cy0 * sc;
  v.style.transform = `translate(${tx.toFixed(2)}px, ${ty.toFixed(2)}px) scale(${sc.toFixed(5)})`;
}

/* ═══════════════ 设计层 / 字幕 / HUD 逐帧 ═══════════════ */
function renderDesign(t, i) {
  const box = $('#design');
  box.style.display = S.layers.design ? '' : 'none';
  if (!S.layers.design) return;

  const s = S.segs[i];
  const lt = t - s.cut_in;
  const scenes = box.children;
  for (let k = 0; k < scenes.length; k++) {
    scenes[k].classList.toggle('on', k === i);
  }
  if (!s._els) return;

  for (const a of s._els) {
    const p = S.still ? 1 : clamp((lt - a.delay) / Math.max(0.001, a.dur), 0, 1);
    const e = easeOut(p);
    a.n.style.opacity = e;
    const tr = [];
    if (a.dir === 'up') tr.push(`translateY(${(1 - e) * 26}px)`);
    else if (a.dir === 'left') tr.push(`translateX(${(1 - e) * -22}px)`);
    if (a.scale) tr.push(`scale(${(0.9 + e * 0.1).toFixed(3)})`);
    a.n.style.transform = tr.length ? tr.join(' ') : 'none';
  }

  /* 试验/自造零件（2026-11-27 补精剪台钩子）：apply(scene, seg, lt, t) 契约
   * 与 film.js seek 同款——scene=本段容器（scenes[i]），lt=段内秒，t=全片秒。
   * apply 自己管 DOM 创建（幂等）和逐帧更新；坏零件 try 住只丢自己，
   * 不许拖垮精剪台逐帧渲染。此前精剪台不驱动 apply，试验件在预览里全隐身。 */
  if (typeof PART_FX !== 'undefined' && scenes[i]) {
    for (const pid of (s.parts || [])) {
      const P = PART_FX[pid];
      if (P && typeof P.apply === 'function') {
        try { P.apply(scenes[i], s, lt, t); } catch (e) { /* 坏件只丢自己 */ }
      }
    }
  }
}

function renderSubs(t, i) {
  const box = $('#subs');
  box.style.display = S.layers.subs ? '' : 'none';
  if (!S.layers.subs) return;

  const s = S.segs[i];
  const lines = wrapText(s.text || '', 16).slice(0, 2);
  const html = lines.map((l) => `<span class="ln">${hl(l)}</span>`).join('');
  // 左右形态的字幕要横向避让 —— 类名跟 film.js / overlay.py 的规则一致，
  // 三处不一致就会出现「预览字幕压人、成片字幕躲开」这种对不上的情况
  const zone = (formOf(s) || {}).zone;
  box.className = zone === 'left' ? 'sub-left' : zone === 'right' ? 'sub-right' : '';
  if (box.dataset.i !== String(i) || box.dataset.k !== html) {
    box.innerHTML = `<div class="sub">${html}</div>`;
    box.dataset.i = String(i);
    box.dataset.k = html;
  }
  // 字幕入场：每段开头 0.18s 上浮淡入，不做逐字打字机（打字机是廉价感的来源）
  const lt = t - s.cut_in;
  const p = S.still ? 1 : clamp(lt / 0.18, 0, 1);
  const sub = box.firstChild;
  if (sub) {
    sub.style.opacity = p;
    sub.style.transform = `translateY(${(1 - easeOut(p)) * 10}px)`;
  }
}

function renderHud(t, i) {
  const hud = $('#hud');
  hud.style.display = S.layers.hud ? '' : 'none';
  if (!S.layers.hud) return;

  const s = S.segs[i];
  const total = S.proj.total;
  const frame = Math.round(t * FPS);

  const SHOT_CN = { talking: '人像', broll: '特写', wide: '远景' };
  $('#hudRole').textContent = `${ROLE_CN[s.role] || s.role} · ${SHOT_CN[s.shot] || s.shot} · ${FORM_CN[formOf(s).zone]}`;
  $('#hudLive').textContent = `#${String(frame).padStart(5, '0')}`;
  $('#hudSeg').textContent =
    `${String(i + 1).padStart(2, '0')} / ${String(S.segs.length).padStart(2, '0')}`;
  $('#hudTime').textContent = `T+${t.toFixed(2)} / ${total.toFixed(2)}s`;
  $('#hudProg').style.width = ((t / total) * 100).toFixed(2) + '%';

  $('#tcode').textContent = `00:${String(Math.floor(t / 60)).padStart(2, '0')}:` +
    `${String(Math.floor(t % 60)).padStart(2, '0')}:${String(frame % FPS).padStart(2, '0')}`;
  $('#tcur').textContent = t.toFixed(2) + 's';

  // 播放头
  $('#playhead').style.left = ((t / total) * 100) + '%';

  // 高亮当前段
  if (S.activeSeg !== i) {
    S.activeSeg = i;
    document.querySelectorAll('.seg').forEach((e, k) =>
      e.classList.toggle('active', k === i));
    document.querySelectorAll('.blk').forEach((e, k) =>
      e.classList.toggle('active', k === i));
    const act = document.querySelector('.seg.active');
    if (act && !S.playing) act.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
  }
}

/* ═══════════════ 主渲染 ═══════════════ */
/* 审计 P0-2 第 1 步：把 P.form（投喂学来的版式，/api/project 已带回）注入
   精剪台预览 —— 新建页早就在用它画，精剪台却一直写死 CSS 默认值，
   预览和成片两套皮。语义与 design/overlay.py _sub_spec 完全一致：
   x/max_w/y 是画布百分比、size 是 %H、palette.acc 是强调色。
   字段缺失保留 CSS 默认（变量移除）。render() 入口调用，签名没变就跳过。 */
let _formSig = '';
function applyForm() {
  const st = $('#stage');
  if (!st) return;
  const f = S.form || {};
  const sig = JSON.stringify(f);
  if (sig === _formSig) return;
  _formSig = sig;
  const pal = f.palette || {};
  const cap = (f.caption && f.caption.show !== false) ? (f.caption || {}) : {};
  const set = (k, v) => {
    if (v == null || v === '') st.style.removeProperty(k);
    else st.style.setProperty(k, v);
  };
  set('--acc', pal.acc);
  if (cap.show === false) {          // 版式要求藏字幕：如实藏
    set('--capColor', 'transparent');
    set('--capX', null); set('--capW', null); set('--capBottom', null);
    set('--capSize', null); set('--capBg', 'none');
    return;
  }
  set('--capX', cap.x != null ? Math.round(cap.x / 100 * 1920) : null);
  set('--capW', cap.max_w != null ? Math.round(cap.max_w / 100 * 1920) : null);
  set('--capBottom', cap.y != null ? Math.round(1080 - cap.y / 100 * 1080) : null);
  set('--capSize', cap.size != null ? Math.max(22, Math.round(cap.size / 100 * 1080)) : null);
  set('--capColor', cap.color);
  set('--capBg', cap.bg || 'none');
}

function render(t) {
  if (!S.segs.length) return;
  t = clamp(t, 0, S.proj.total - 0.001);
  S.t = t;
  applyForm();
  const i = segAt(t);
  if (i !== _insSeg) syncInspector(i);
  applyShot(t, i);
  renderDesign(t, i);
  renderSubs(t, i);
  renderHud(t, i);
}

/* ═══════════════ 播放循环 ═══════════════ */
function loop() {
  const v = $('#v');
  if (S.playing) {
    if (v.ended || v.currentTime >= S.proj.total - 0.02) {
      pause();
      seek(S.proj.total - 0.05);
    } else {
      render(v.currentTime);
    }
  }
  requestAnimationFrame(loop);
}

async function seek(t) {
  const v = $('#v');
  t = clamp(t, 0, S.proj.total - 0.001);
  // 先渲染一帧，界面立刻有反馈；视频跟上后再由 loop 校正
  render(t);
  try { v.currentTime = t; } catch (e) {}
}

function play() {
  const v = $('#v');
  v.currentTime = S.t >= S.proj.total - 0.1 ? 0 : S.t;
  v.play().catch(() => toast('播放被浏览器拦截，点一下画面再试'));
  S.playing = true;
  $('#btnPlay').textContent = '❚❚';
}
function pause() {
  $('#v').pause();
  S.playing = false;
  $('#btnPlay').textContent = '▶';
}

/* ═══════════════ 交互 ═══════════════ */
function bindUI() {
  $('#btnPlay').onclick = () => (S.playing ? pause() : play());

  $('#btnPrevSeg').onclick = () => {
    const i = segAt(S.t);
    const prev = S.t - S.segs[i].cut_in < 0.35 ? Math.max(0, i - 1) : i;
    seek(S.segs[prev].cut_in + 0.02);
  };
  $('#btnNextSeg').onclick = () => {
    const i = Math.min(S.segs.length - 1, segAt(S.t) + 1);
    seek(S.segs[i].cut_in + 0.02);
  };
  $('#btnPrevF').onclick = () => { pause(); seek((Math.round(S.t * FPS) - 1) / FPS); };
  $('#btnNextF').onclick = () => { pause(); seek((Math.round(S.t * FPS) + 1) / FPS); };

  document.addEventListener('keydown', (e) => {
    // 在输入框里打字时，除保存/撤销外一律不抢键 —— 否则改个标题就被分割/删除
    const inField = /^(INPUT|TEXTAREA)$/.test((e.target.tagName || '')) ||
      e.target.isContentEditable;

    if ((e.ctrlKey || e.metaKey) && e.code === 'KeyS') {
      e.preventDefault(); tlSave(); return;
    }
    if ((e.ctrlKey || e.metaKey) && e.code === 'KeyZ') {
      e.preventDefault(); e.shiftKey ? tlDoRedo() : tlDoUndo(); return;
    }
    if ((e.ctrlKey || e.metaKey) && e.code === 'KeyY') {
      e.preventDefault(); tlDoRedo(); return;
    }
    if (inField) return;

    if (e.code === 'Space') { e.preventDefault(); S.playing ? pause() : play(); return; }
    if (e.code === 'ArrowLeft') {
      pause(); seek(S.t - (e.shiftKey ? 1 : 1 / FPS)); return;
    }
    if (e.code === 'ArrowRight') {
      pause(); seek(S.t + (e.shiftKey ? 1 : 1 / FPS)); return;
    }
    if (e.code === 'KeyJ') {
      const p = Math.max(0, segAt(S.t) - 1);
      seek(TL.bounds[p] + 0.02); return;
    }
    if (e.code === 'KeyK') {
      const n = Math.min(S.segs.length - 1, segAt(S.t) + 1);
      seek(TL.bounds[n] + 0.02); return;
    }
    if (e.code === 'KeyS') { e.preventDefault(); pause(); tlSplit(); return; }
    if (e.code === 'Delete' || e.code === 'Backspace') {
      e.preventDefault(); pause(); tlDelete(); return;
    }
    if (e.code === 'Home') { seek(0); return; }
    if (e.code === 'End') { seek(tlTotal() - 0.05); return; }
    if (e.code === 'Equal' || e.code === 'NumpadAdd') {
      TL.zoom = clamp(TL.zoom + 1, 1, 12);
      const z = $('#tlZoom'); if (z) z.value = String(TL.zoom);
      tlApplyZoom(); return;
    }
    if (e.code === 'Minus' || e.code === 'NumpadSubtract') {
      TL.zoom = clamp(TL.zoom - 1, 1, 12);
      const z = $('#tlZoom'); if (z) z.value = String(TL.zoom);
      tlApplyZoom(); return;
    }
  });

  document.querySelectorAll('.ly input').forEach((cb) => {
    cb.onchange = () => {
      S.layers[cb.dataset.layer] = cb.checked;
      cb.parentElement.classList.toggle('on', cb.checked);
      render(S.t);
    };
  });

  $('#btnLayers').onclick = () => {
    const all = Object.values(S.layers).every(Boolean);
    Object.keys(S.layers).forEach((k) => (S.layers[k] = !all));
    document.querySelectorAll('.ly input').forEach((cb) => {
      cb.checked = !all;
      cb.parentElement.classList.toggle('on', !all);
    });
    render(S.t);
    toast(all ? '已隐藏全部图层' : '已显示全部图层');
  };

  $('#btnExport').onclick = () =>
    toast('导出走离线渲染（Renderer），下一步接');
}

/* ═══════════════ 小工具 ═══════════════ */
function fmtT(t) {
  const m = Math.floor(t / 60), s = Math.floor(t % 60);
  return `${m}:${String(s).padStart(2, '0')}`;
}
let toastTimer = null;
function toast(msg) {
  const el = $('#toast');
  el.textContent = msg;
  el.classList.add('on');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.remove('on'), 2200);
}

boot().catch((e) => {
  document.body.innerHTML =
    `<div style="padding:40px;font-family:monospace;color:#f66">载入失败：${e}</div>`;
});

/* ═══════════════ ④ 检查器（只改当前段） ═══════════════ */
let _insSeg = -1;

function buildChapTrack(total) {
  const box = $('#chapTrack');
  if (!box) return;
  box.innerHTML = '';
  chaptersOf().forEach((ch) => {
    const left = (ch.t_in / total) * 100;
    const w = ((ch.t_out - ch.t_in) / total) * 100;
    const el = document.createElement('div');
    el.className = 'ch';
    el.style.position = 'absolute';
    el.style.left = left + '%';
    el.style.width = 'calc(' + w + '% - 3px)';
    el.textContent = ch.title || '';
    el.onclick = (e) => { e.stopPropagation(); seek(ch.t_in + 0.02); };
    box.appendChild(el);
  });
}

function syncInspector(i) {
  _insSeg = i;
  const s = S.segs[i];
  if (!s) return;
  const $seg = $('#insSeg');
  if ($seg) $seg.textContent = '#' + (i + 1);

  const form = $('#insForm');
  if (form) {
    form.querySelectorAll('button').forEach((b) => {
      b.classList.toggle('on', b.dataset.form === (s.form || 'full'));
    });
  }
  const tx = $('#insText');
  if (tx && document.activeElement !== tx) tx.value = s.text || '';
  const hd = $('#insHeadline');
  if (hd && document.activeElement !== hd) hd.value = s.headline || '';
  const ac = $('#insAccent');
  if (ac && document.activeElement !== ac) ac.value = s.accent || '';

  const roleBox = $('#insRole');
  if (roleBox) {
    roleBox.innerHTML = '';
    Object.keys(ROLE_CN).forEach((k) => {
      const sp = document.createElement('span');
      sp.textContent = ROLE_CN[k];
      sp.className = s.role === k ? 'on' : '';
      sp.onclick = () => { s.role = k; buildSegList(); syncInspector(i); render(S.t); };
      roleBox.appendChild(sp);
    });
  }
  const t = $('#insTime');
  if (t) t.textContent = fmtT(s.cut_in) + ' → ' + fmtT(s.cut_out) +
    '  (' + (s.cut_out - s.cut_in).toFixed(2) + 's)';

  // 左侧列表高亮
  document.querySelectorAll('#segList .seg').forEach((el) => {
    el.classList.toggle('active', +el.dataset.i === i);
  });
}

/* 改动只写内存，不落盘 —— 落盘要单独一个"保存"动作，
 * 否则每敲一个字都写 JSON，既慢又容易写坏。 */
function bindInspector() {
  const form = $('#insForm');
  if (form) form.querySelectorAll('button').forEach((b) => {
    b.onclick = () => {
      const s = S.segs[_insSeg];
      if (!s) return;
      s.form = b.dataset.form;
      syncInspector(_insSeg);
      render(S.t);           // 立刻在舞台上看到变化，不用等渲染
      buildSegList();
      toast('形态已改为' + ((FORM[s.form] || {}).name || '中性占位') + '（未保存）');
    };
  });

  const bind = (sel, key) => {
    const el = $(sel);
    if (!el) return;
    el.oninput = () => {
      const s = S.segs[_insSeg];
      if (!s) return;
      s[key] = el.value;
      if (key === 'text') renderSubs(S.t, _insSeg);
      if (key === 'headline') renderDesign(S.t, _insSeg);
    };
  };
  bind('#insText', 'text');
  bind('#insHeadline', 'headline');
  bind('#insAccent', 'accent');

  const rv = $('#btnRevert');
  if (rv) rv.onclick = () => {
    const s = S.segs[_insSeg];
    if (!s || !s._orig) { toast('没有原始快照'); return; }
    Object.assign(s, JSON.parse(JSON.stringify(s._orig)));
    syncInspector(_insSeg); render(S.t); buildSegList();
    toast('已恢复到载入时的状态');
  };
}

/* ═══════════════ ⑥ 任务带 ═══════════════ */
const MODULE_CN = {
  M1: '写稿', M2: '摄取', M3: '编排', M4: '渲染',
  M6: '分发', M7: '复盘',
};

function bindTasks() {
  document.querySelectorAll('.mbtn').forEach((b) => {
    b.onclick = () => {
      const m = b.dataset.m;
      b.classList.add('on');
      $('#taskLog').textContent = m + ' ' + (MODULE_CN[m] || '') + ' · 接口未接入';
      setTimeout(() => b.classList.remove('on'), 600);
      toast(m + ' 还没接入。它要读 cut.json 并调后端 /api/run/' + m);
    };
  });
}

// 脚本在 body 末尾，DOM 已就绪；但工程数据要等 boot() 载入完
window.addEventListener('load', () => {
  bindInspector();
  bindTasks();
  // 保存原始快照，供"撤销本段改动"
  setTimeout(() => {
    S.segs.forEach((s) => { s._orig = JSON.parse(JSON.stringify(s)); });
    if (S.segs.length) syncInspector(0);
  }, 1200);
});
