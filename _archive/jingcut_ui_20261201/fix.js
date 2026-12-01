/* fix.js · 标注层（「说不清就指给我看」）
 *
 * 解决的是他 2026-11-25 提的那个问题：
 *   「AI 做的动效、版式、配色我不满意怎么修改？直接对话我无法准确表达哪里不对。」
 *
 * 这里只干三件事：
 *   ① 在画面上圈一块 / 点一下 → 认出这块归谁管（字幕？大字？人像？零件？）
 *   ② 点几句人话标签 + 拖两下滑杆 → 把「感觉不对」变成数字（缩放 86%、右移 40px）
 *   ③ 存成一条带时间码 + 坐标 + 字段的指令 → 生成修改单，交给 AI 去改
 *
 * ★ 它不改任何像素的最终值。试穿只活在浏览器里（CSS 变量），
 *   成片仍然由 scene.js / render.py 决定 —— 否则预览就是在骗人。
 */
(function () {
  'use strict';
  if (window.__FX__) return;

  const SW = 1920, SH = 1080;
  const $ = (s) => document.querySelector(s);

  /* 谁管这块：从最具体的元素往上找，第一个命中的就是这个元素的「归属」。
     field 是 cut.json 里的字段名 —— 修改单靠它告诉 AI 该改哪个键。 */
  const OWN = [
    { sel: '.overMask', k: 'mask', label: '蒙版大字', field: 'layer' },
    { sel: '.h1, .h2', k: 'headline', label: '大字标题', field: 'headline' },
    { sel: '.num', k: 'num', label: '大数字', field: 'headline' },
    { sel: '.k', k: 'kicker', label: '段标', field: 'kicker' },
    { sel: '.krule', k: 'krule', label: '段标线', field: 'parts' },
    { sel: '.note', k: 'sub', label: '说明小字', field: 'sub' },
    { sel: '.tagbox', k: 'tagbox', label: '标签框', field: 'sub' },
    { sel: '.quote', k: 'quote', label: '引号', field: 'parts' },
    { sel: '.swatch', k: 'swatch', label: '色块', field: 'parts' },
    { sel: '.proofbar, .ctarule, .row', k: 'graphic', label: '图形条', field: 'parts' },
    { sel: '.fxLine, .fxBar, .fxWipe', k: 'fxpart', label: '动效零件', field: 'parts' },
    { sel: '#subs .sub', k: 'subtitle', label: '底部字幕', field: 'text' },
    { sel: '#hud .h, #hud .rule, #hud .bar, #hud .tick', k: 'hud', label: 'HUD 角标', field: '' },
    { sel: '#shotBox', k: 'person', label: '人像', field: 'form' },
    { sel: '#bg', k: 'bg', label: '背景', field: '' },
  ];

  /* 预设标签：必须是他嘴里真会说的话。
     写成「对比度不足」这种词，等于又让他翻译一遍 —— 那正是他抱怨的事。 */
  const GROUPS = [
    { g: '版式', tags: ['太大了', '太小了', '挡脸了', '压到字了', '位置不对', '太挤', '留白太多'] },
    { g: '动效', tags: ['太快', '太慢', '太花', '没动起来', '入场太猛', '该有动效'] },
    { g: '配色', tags: ['太暗', '太亮', '太花', '对比不够', '颜色土', '撞色了'] },
    { g: '内容', tags: ['文案不对', '有错别字', '大字要换', '想强调这句', '该断句', '这段多余'] },
  ];

  const FX = {
    on: false,
    marks: [],
    draft: null,
    drag: null,
    lastSeg: -2,
    lastMarks: -1,
    layer: null,
    card: null,
    who: null,
    list: null,
    task: (function () {
      try { return new URLSearchParams(location.search).get('task') || ''; } catch (e) { return ''; }
    })(),
  };
  window.__FX__ = FX;

  const clamp = (v, a, b) => (v < a ? a : v > b ? b : v);
  const esc = (s) => String(s == null ? '' : s).replace(/[&<>"]/g, (c) =>
    ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));

  function toast(msg) {
    // 复用 editor.js 的 toast（同一个页面，不另起一套提示）
    if (typeof window.toast === 'function') return window.toast(msg);
    const t = $('#toast');
    if (!t) return;
    t.textContent = msg;
    t.classList.add('on');
    clearTimeout(FX._tt);
    FX._tt = setTimeout(() => t.classList.remove('on'), 2600);
  }

  /* ═══════════════ 坐标：屏幕 ↔ 画面（1920×1080） ═══════════════ */
  function stageBox() {
    const st = $('#stage');
    return st ? st.getBoundingClientRect() : { left: 0, top: 0, width: SW, height: SH };
  }
  function scale() {
    const r = stageBox();
    let k = 0;
    try { k = S.stageScale || 0; } catch (e) { k = 0; }
    return k || (r.width / SW) || 1;
  }

  /* editor.js 用 const S 声明状态 —— 它不是 window 上的属性，
     所以只能直接引用 + 兜住「还没初始化」。 */
  function segsReady() {
    try { return !!(S && S.segs && S.segs.length); } catch (e) { return false; }
  }
  function curT() {
    try { return +S.t || 0; } catch (e) { return 0; }
  }
  function toLocal(cx, cy) {
    const r = stageBox(), k = scale();
    return { x: (cx - r.left) / k, y: (cy - r.top) / k };
  }
  function boxOf(el) {
    const r = el.getBoundingClientRect(), r0 = stageBox(), k = scale();
    return {
      x: (r.left - r0.left) / k, y: (r.top - r0.top) / k,
      w: r.width / k, h: r.height / k,
    };
  }
  const area = (b) => Math.max(0, b.w) * Math.max(0, b.h);
  function inter(a, b) {
    const x = Math.max(a.x, b.x), y = Math.max(a.y, b.y);
    const x2 = Math.min(a.x + a.w, b.x + b.w), y2 = Math.min(a.y + a.h, b.y + b.h);
    return Math.max(0, x2 - x) * Math.max(0, y2 - y);
  }

  /* ═══════════════ 谁是这块的主人 ═══════════════ */
  function ownerOf(el) {
    const stage = FX.layer ? FX.layer.parentElement : null;
    if (!el || !stage || !el.closest) return null;
    for (const o of OWN) {
      const m = el.closest(o.sel);
      if (m && m !== FX.layer && stage.contains(m)) return { o, el: m };
    }
    return null;
  }

  function candidates() {
    if (!FX.layer) return [];
    const stage = FX.layer.parentElement;
    const sel = [
      '.scene.on [data-in]', '.scene.on .fxBar', '.scene.on .fxWipe', '.scene.on .fxLine',
      '.scene.on .overMask', '#subs .sub', '#hud .h', '#hud .rule', '#hud .bar',
      '#hud .tick', '#shotBox', '#bg',
    ].join(',');
    const out = [], seen = new Set();
    stage.querySelectorAll(sel).forEach((el) => {
      const r = el.getBoundingClientRect();
      if (r.width < 2 || r.height < 2) return;          // 还没入场 / 隐藏的，不算
      const own = ownerOf(el);
      if (!own || seen.has(own.el)) return;
      // 全屏宽高刚好铺满、又没有文字的容器会盖住一切，跳过它免得永远只选中它
      seen.add(own.el);
      out.push({ el: own.el, k: own.o.k, label: own.o.label, field: own.o.field, box: boxOf(own.el) });
    });
    return out;
  }

  function hitsNear(box) {
    const cs = candidates();
    const scored = cs.map((c) => ({ c, a: inter(box, c.box) }))
      .filter((x) => x.a > 0)
      .map((x) => ({
        c: x.c, a: x.a,
        r: x.a / Math.max(1, Math.min(area(box), area(x.c.box))),
        cov: x.a / Math.max(1, area(x.c.box)),
      }))
      .filter((x) => x.r > 0.18)
      .sort((p, q) => q.a - p.a);
    if (!scored.length) return [];

    /* 背景和人像铺满整个画幅，字永远压在上面。圈中一块字就把它们列进「圈住」，
       等于告诉 AI「他要改人像」—— 完全跑偏。只有真把整幅圈掉（覆盖 >60%）
       才算他是在说画面本身。 */
    const detail = scored.filter((x) => !isBackdrop(x.c.k));
    const wide = scored.filter((x) => isBackdrop(x.c.k) && x.cov > 0.6);
    const keep = detail.length ? detail.concat(wide) : scored;
    return keep.slice(0, 4).map((x) => Object.assign({}, x.c, { r: x.r, cov: x.cov }));
  }

  const isBackdrop = (k) => k === 'bg' || k === 'person';

  function hitAt(pt) {
    // 点选：containing 里面积最小的那个 —— 大容器会盖住小字，不能让容器永远赢
    const cs = candidates().filter((c) =>
      pt.x >= c.box.x && pt.x <= c.box.x + c.box.w &&
      pt.y >= c.box.y && pt.y <= c.box.y + c.box.h);
    if (!cs.length) return null;
    cs.sort((a, b) => area(a.box) - area(b.box));
    return cs[0];
  }

  /* ═══════════════ 卡片 ═══════════════ */
  function ensureCard() {
    if (FX.card) return FX.card;
    const d = document.createElement('div');
    d.id = 'fxCard';
    document.body.appendChild(d);
    FX.card = d;
    return d;
  }

  function openCard(draft) {
    FX.draft = draft;
    paintCard();
  }

  function closeCard(keepDraft) {
    clearTune();
    FX.draft = null;
    if (FX.card) FX.card.classList.remove('on');
    if (!keepDraft) hideMarquee();
  }

  function paintCard() {
    const d = FX.draft;
    const card = ensureCard();
    if (!d) { card.classList.remove('on'); return; }

    const hitsHtml = (d.hits || []).map((h) =>
      `<span>${esc(h.label)}${h.field ? ' <b>' + esc(h.field) + '</b>' : ''}</span>`).join('')
      || '<span>这块没认出来 <b>空框</b></span>';

    const groups = GROUPS.map((g) => `
      <div class="grp"><i>${g.g}</i><div class="chips">${g.tags.map((t) =>
        `<em data-tag="${esc(t)}" class="${d.tags.has(t) ? 'on' : ''}">${esc(t)}</em>`).join('')}</div></div>`).join('');

    card.innerHTML = `
      <div class="fh">${d.id ? '改这条' : '记一条'} <b>#${d.n || FX.marks.length + 1}</b>
        <span class="x" data-a="close">✕</span></div>
      <div class="hits">${hitsHtml}</div>
      ${groups}
      <textarea id="fxNote" placeholder="再补一句人话：这块要变成什么样">${esc(d.note || '')}</textarea>
      <div class="tune">
        <div class="lb">大小 <b id="fxKv">×${(d.tune.k).toFixed(2)}</b></div>
        <input type="range" id="fxK" min="0.6" max="1.4" step="0.01" value="${d.tune.k}">
        <div class="lb">左右 <b id="fxXv">${d.tune.x}px</b></div>
        <input type="range" id="fxX" min="-240" max="240" step="4" value="${d.tune.x}">
        <div class="lb">上下 <b id="fxYv">${d.tune.y}px</b></div>
        <input type="range" id="fxY" min="-240" max="240" step="4" value="${d.tune.y}">
        <div class="row"><button data-a="reset">重置试穿</button></div>
      </div>
      <div class="acts">
        ${d.id ? '<button class="del" data-a="del">删掉</button>' : ''}
        <span class="note">这条只记录不满，怎么改交给 AI</span>
        <button class="pri sp" data-a="save">存下这条</button>
      </div>`;
    card.classList.add('on');
    placeCard();
    bindCard();
  }

  function placeCard() {
    const d = FX.draft, card = FX.card;
    if (!d || !card) return;
    const r = stageBox(), k = scale();
    const box = {
      left: r.left + d.rect.x * k, top: r.top + d.rect.y * k,
      right: r.left + (d.rect.x + d.rect.w) * k, bottom: r.top + (d.rect.y + d.rect.h) * k,
    };
    const cw = card.offsetWidth || 322, ch = card.offsetHeight || 380;
    // 优先停在画面**外面**：卡片盖住的正是他要看的地方，边看边改才成立
    const stageL = r.left, stageR = r.left + r.width;
    let left;
    if (stageR + 14 + cw * 0.6 <= window.innerWidth - 8) left = stageR + 14;
    else if (stageL - 14 - cw * 0.6 >= 8) left = stageL - 14 - cw;
    else {
      left = box.right + 14;
      if (left + cw > window.innerWidth - 12) left = box.left - cw - 14;
    }
    left = clamp(left, 8, Math.max(8, window.innerWidth - cw - 8));
    let top = box.top - 8;
    top = clamp(top, 12, Math.max(12, window.innerHeight - ch - 12));
    card.style.left = Math.round(left) + 'px';
    card.style.top = Math.round(top) + 'px';
  }

  function bindCard() {
    const card = FX.card, d = FX.draft;
    if (!card || !d) return;

    card.querySelectorAll('.chips em').forEach((em) => {
      em.onclick = () => {
        const t = em.dataset.tag;
        if (d.tags.has(t)) { d.tags.delete(t); em.classList.remove('on'); }
        else { d.tags.add(t); em.classList.add('on'); }
      };
    });

    const note = card.querySelector('#fxNote');
    if (note) {
      note.oninput = () => { d.note = note.value; };
      note.onkeydown = (e) => e.stopPropagation();   // 别让空格/删除键传给时间轴
    }

    const tune = () => {
      const k = +card.querySelector('#fxK').value;
      const x = +card.querySelector('#fxX').value;
      const y = +card.querySelector('#fxY').value;
      d.tune = { k, x, y };
      card.querySelector('#fxKv').textContent = '×' + k.toFixed(2);
      card.querySelector('#fxXv').textContent = x + 'px';
      card.querySelector('#fxYv').textContent = y + 'px';
      applyTune(d);
    };
    ['#fxK', '#fxX', '#fxY'].forEach((s) => {
      const el = card.querySelector(s);
      if (el) el.oninput = tune;
    });

    card.querySelectorAll('[data-a]').forEach((b) => {
      b.onclick = () => {
        const a = b.dataset.a;
        if (a === 'close') closeCard();
        else if (a === 'reset') {
          d.tune = { k: 1, x: 0, y: 0 };
          clearTune();
          paintCard();
        } else if (a === 'del') {
          FX.marks = FX.marks.filter((m) => m.id !== d.id);
          renumber();
          renderMarks(true);
          persist();
          closeCard();
          toast('这条删了');
        } else if (a === 'save') saveDraft();
      };
    });
  }

  /* ═══════════════ 试穿：只改浏览器里的画面 ═══════════════ */
  function tuneTarget() {
    const d = FX.draft;
    if (!d || !d.hits || !d.hits.length) return null;
    const cs = d.hits.filter((h) => h.el);
    if (!cs.length) return null;
    // 不拿背景/人像试穿：那两样是整幅底子，拖它等于拖整个画面，看不出任何东西
    const detail = cs.filter((h) => !isBackdrop(h.k));
    const pick = detail.length ? detail : cs;
    let best = null;
    pick.forEach((h) => {
      const a = area(boxOf(h.el));
      if (!best || a > best.a) best = { el: h.el, a };
    });
    return best ? best.el : null;
  }

  function applyTune(d) {
    clearTune();
    const el = tuneTarget();
    if (!el) return;
    el.style.setProperty('--fx-k', d.tune.k);
    el.style.setProperty('--fx-x', d.tune.x + 'px');
    el.style.setProperty('--fx-y', d.tune.y + 'px');
    el.classList.add('fxTune');
    FX.tuned = el;
  }

  function clearTune() {
    const el = FX.tuned;
    if (!el) return;
    el.classList.remove('fxTune');
    el.style.removeProperty('--fx-k');
    el.style.removeProperty('--fx-x');
    el.style.removeProperty('--fx-y');
    FX.tuned = null;
  }

  /* ═══════════════ 存 / 画 / 同步 ═══════════════ */
  function saveDraft() {
    const d = FX.draft;
    if (!d) return;
    if (!d.tags.size && !(d.note || '').trim() &&
        d.tune.k === 1 && !d.tune.x && !d.tune.y) {
      toast('这条还是空的 —— 点一句标签，或者拖一下大小/位置');
      return;
    }
    const rec = {
      id: d.id || 'm' + Date.now().toString(36),
      seg: d.seg, t: +d.t.toFixed(3),
      rect: { x: Math.round(d.rect.x), y: Math.round(d.rect.y),
              w: Math.round(d.rect.w), h: Math.round(d.rect.h) },
      hits: (d.hits || []).map((h) => ({ label: h.label, field: h.field || '' })),
      tags: [...d.tags],
      note: (d.note || '').trim(),
      tune: { k: +d.tune.k.toFixed(2), x: d.tune.x | 0, y: d.tune.y | 0 },
    };
    const i = FX.marks.findIndex((m) => m.id === rec.id);
    if (i >= 0) FX.marks[i] = rec; else FX.marks.push(rec);
    renumber();
    renderMarks(true);
    persist();
    closeCard();
    toast('记下了 · 待改单 ' + FX.marks.length + ' 条');
  }

  function renumber() {
    FX.marks.sort((a, b) => (a.seg - b.seg) || (a.t - b.t));
    FX.marks.forEach((m, i) => { m.n = i + 1; });
  }

  function curSeg() {
    if (!segsReady()) return -1;
    try { return S.activeSeg >= 0 ? S.activeSeg : 0; } catch (e) { return 0; }
  }

  function renderMarks(force) {
    if (!FX.layer) return;
    const seg = curSeg();
    if (!force && seg === FX.lastSeg && FX.marks.length === FX.lastMarks) return;
    FX.lastSeg = seg;
    FX.lastMarks = FX.marks.length;

    FX.layer.querySelectorAll('.fxMark').forEach((n) => n.remove());
    FX.marks.forEach((m) => {
      if (m.seg !== seg) return;
      const n = document.createElement('div');
      n.className = 'fxMark' + (FX.on ? '' : ' off');
      n.dataset.n = m.n;
      n.style.left = m.rect.x + 'px';
      n.style.top = m.rect.y + 'px';
      n.style.width = m.rect.w + 'px';
      n.style.height = m.rect.h + 'px';
      n.title = `#${m.n} ${m.tags.join(' / ')}${m.note ? ' · ' + m.note : ''}`;
      n.onclick = (e) => { e.stopPropagation(); openMark(m); };
      FX.layer.appendChild(n);
    });
    paintList();
  }

  function openMark(m) {
    // 点已存的标记 → 跳回那一刻，并把试穿还原出来（让他看见当时指的是什么）
    if (typeof seek === 'function') seek(m.t);
    const hits = (m.hits || []).map((h) => {
      const c = candidates().find((x) => x.label === h.label);
      return { label: h.label, field: h.field || '', el: c ? c.el : null };
    });
    openCard({
      id: m.id, n: m.n, seg: m.seg, t: m.t,
      rect: { ...m.rect }, hits,
      tags: new Set(m.tags || []), note: m.note || '',
      tune: { ...(m.tune || { k: 1, x: 0, y: 0 }) },
    });
    applyTune(FX.draft);
  }

  function persist() {
    const body = { task: FX.task, marks: FX.marks.map(strip) };
    fetch('/api/fix/save', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    }).catch(() => {});
  }

  const strip = (m) => ({
    id: m.id, n: m.n, seg: m.seg, t: m.t, rect: m.rect,
    hits: m.hits, tags: m.tags, note: m.note, tune: m.tune,
  });

  async function load() {
    try {
      const r = await fetch('/api/fix' + (FX.task ? '?task=' + encodeURIComponent(FX.task) : ''));
      const d = await r.json();
      if (d && Array.isArray(d.marks)) {
        FX.marks = d.marks.map((m) => ({
          id: m.id || ('m' + Math.random().toString(36).slice(2, 8)),
          n: m.n, seg: m.seg | 0, t: +(m.t || 0),
          rect: m.rect || { x: 0, y: 0, w: 100, h: 100 },
          hits: m.hits || [], tags: m.tags || [], note: m.note || '',
          tune: m.tune || { k: 1, x: 0, y: 0 },
        }));
        renumber();
        renderMarks(true);
      }
    } catch (e) { /* 没存过就算了，不打扰他 */ }
  }

  /* ═══════════════ 待改单抽屉 ═══════════════ */
  function paintList() {
    const box = FX.list;
    if (!box) return;
    const has = FX.marks.length > 0;
    box.classList.toggle('on', has || FX.on);
    // 顶栏按钮顺带报数：他不用打开抽屉就知道还欠几条没改
    const btn = $('#btnAnnot');
    if (btn) btn.textContent = FX.marks.length ? '标注 ' + FX.marks.length : '标注';
    if (!box.dataset.init) {
      box.dataset.init = '1';
      box.classList.toggle('min', !FX.on);
    }
    const seg = curSeg();

    const body = FX.marks.map((m) => {
      const sub = (m.tags && m.tags.length ? m.tags.join(' / ')
        : (m.note || (m.hits || []).map((h) => h.label).join('+'))) || '（没写）';
      const other = m.seg !== seg ? '别段' : '';
      return `<div class="it" data-id="${esc(m.id)}">
        <i>${String(m.n).padStart(2, '0')}</i>
        <span>第${m.seg + 1}段 ${sub}</span>
        <em>${other || (m.t.toFixed(1) + 's')}</em>
        <span class="rm" data-rm="${esc(m.id)}">×</span>
      </div>`;
    }).join('');
    box.innerHTML = `
      <div class="hd"><b>待改单</b><span>${FX.marks.length} 条</span><span class="ar">▾</span></div>
      <div class="bd">${has ? body : '<div class="it"><span>还没记 —— 开标注，圈一块</span></div>'}</div>
      ${has ? `<div class="ft"><button data-a="apply" class="go">按单重排</button>` +
              `<button data-a="report">存修改单</button>` +
              `<button data-a="clear">清空</button></div>` : ''}`;

    box.querySelector('.hd').onclick = () => box.classList.toggle('min');
    box.querySelectorAll('.it[data-id]').forEach((it) => {
      it.onclick = (e) => {
        if (e.target.dataset.rm) return;
        const m = FX.marks.find((x) => x.id === it.dataset.id);
        if (m) openMark(m);
      };
    });
    box.querySelectorAll('[data-rm]').forEach((x) => {
      x.onclick = (e) => {
        e.stopPropagation();
        FX.marks = FX.marks.filter((m) => m.id !== x.dataset.rm);
        renumber(); renderMarks(true); persist(); toast('删了');
      };
    });
    box.querySelectorAll('[data-a]').forEach((b) => {
      b.onclick = () => {
        if (b.dataset.a === 'clear') {
          if (!FX.marks.length) return;
          FX.marks = []; renderMarks(true); persist(); toast('待改单清空了');
        } else if (b.dataset.a === 'report') genReport(b);
        else if (b.dataset.a === 'apply') applyMarks(b);
      };
    });
  }

  /* 按单重排：把待改单真的落到 cut.json 上。
     慢（要一段一段调模型），所以按钮先锁住并报进度 —— 不锁的话他会连点三次。 */
  async function applyMarks(btn) {
    if (!FX.marks.length) return toast('待改单是空的');
    // 防误点不用弹层（弹层要抬手去点，反而打断）：按钮自己变成「再点一次」，
    // 4 秒内不点就复原。这是他熟悉的双击确认，不夺视线。
    const now = Date.now();
    if (btn && now - (FX.armed || 0) > 4000) {
      FX.armed = now;
      btn.textContent = '再点一次 = 改 ' + new Set(FX.marks.map((m) => m.seg)).size + ' 段';
      btn.classList.add('arm');
      setTimeout(() => {
        if (btn && !btn.disabled) {
          btn.textContent = '按单重排';
          btn.classList.remove('arm');
        }
      }, 4000);
      return;
    }
    FX.armed = 0;
    const old = btn ? btn.textContent : '';
    if (btn) { btn.disabled = true; btn.textContent = '改着呢…'; }
    try {
      const r = await fetch('/api/fix/apply', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ task: FX.task, marks: FX.marks.map(strip) }),
      });
      const d = await r.json();
      if (!d.ok) throw new Error(d.error || '没改成');
      const nCh = (d.changed || []).length;
      const msg = `改好了：${(d.seg_done || []).join('、')} 段，${nCh} 处` +
        (d.restored ? ` · 拦掉 ${d.restored} 处乱改` : '') +
        ((d.errors && d.errors.length) ? ` · 有 ${d.errors.length} 段没成` : '');
      toast(msg + ' · 画面刷新一下就看到');
      setTimeout(() => location.reload(), 1400);
    } catch (e) {
      toast('按单重排失败：' + e.message);
      if (btn) { btn.disabled = false; btn.textContent = old || '按单重排'; }
    }
  }

  async function genReport(btn) {
    if (!FX.marks.length) return toast('待改单是空的');
    const old = btn ? btn.textContent : '';
    if (btn) { btn.disabled = true; btn.textContent = '生成中…'; }
    try {
      const r = await fetch('/api/fix/report', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ task: FX.task, marks: FX.marks.map(strip) }),
      });
      const d = await r.json();
      if (!d.ok) throw new Error(d.error || '生成失败');
      // 同时塞进剪贴板：他下一步就是「粘给 AI」，不该再让他找文件
      let copied = false;
      try { await navigator.clipboard.writeText(d.md); copied = true; } catch (e) { copied = false; }
      if (copied) toast(`修改单 ${d.count} 条已复制 · 粘给 AI 说「按修改单改」`);
      else toast(`修改单已存 ${d.name} · 任务目录里拿，粘给 AI`);
    } catch (e) {
      toast('生成修改单失败：' + e.message);
    } finally {
      if (btn) { btn.disabled = false; btn.textContent = old || '生成修改单'; }
    }
  }

  /* ═══════════════ 圈选交互 ═══════════════ */
  function ensureLayer() {
    if (FX.layer) return FX.layer;
    const stage = $('#stage');
    if (!stage) return null;
    // 页面里已经有一个空壳 #fxLayer（editor.html 放的），复用它。
    // 不复用就会有两个同 id 的层：开关加在新建的那个上，看着像「点了没反应」。
    let d = $('#fxLayer');
    if (!d) {
      d = document.createElement('div');
      d.id = 'fxLayer';
      stage.appendChild(d);
    }
    FX.layer = d;

    d.addEventListener('pointerdown', down);
    d.addEventListener('pointermove', move);
    d.addEventListener('pointerup', up);
    d.addEventListener('pointerleave', () => hideWho());
    return d;
  }

  let marquee = null;

  function down(e) {
    if (!FX.on || e.button !== 0) return;
    if (FX.draft) closeCard();
    const p = toLocal(e.clientX, e.clientY);
    FX.drag = { x0: p.x, y0: p.y, p0: { x: e.clientX, y: e.clientY }, moved: false };
    hideWho();
    if (!marquee) {
      marquee = document.createElement('div');
      marquee.className = 'fxMarquee';
      FX.layer.appendChild(marquee);
    }
    marquee.style.display = 'none';
    try { FX.layer.setPointerCapture(e.pointerId); } catch (err) {}
    e.preventDefault();
  }

  function move(e) {
    if (!FX.on) return;
    const dg = FX.drag;
    if (!dg) {
      const p = toLocal(e.clientX, e.clientY);
      const c = hitAt(p);
      if (c) showWho(e.clientX, e.clientY, c); else hideWho();
      return;
    }
    if (Math.abs(e.clientX - dg.p0.x) > 4 || Math.abs(e.clientY - dg.p0.y) > 4) dg.moved = true;
    if (!dg.moved) return;
    const p = toLocal(e.clientX, e.clientY);
    const box = normBox(dg, p);
    Object.assign(marquee.style, {
      display: 'block', left: box.x + 'px', top: box.y + 'px',
      width: box.w + 'px', height: box.h + 'px',
    });
  }

  function up(e) {
    const dg = FX.drag;
    FX.drag = null;
    if (!dg || !FX.on) return;
    try { FX.layer.releasePointerCapture(e.pointerId); } catch (err) {}

    const seg = curSeg();
    if (seg < 0) { toast('还没载入段落，等一下再标注'); return; }

    let rect, hits;
    if (!dg.moved) {
      // 点选：点谁就是谁，框自动套住它
      const p = toLocal(e.clientX, e.clientY);
      const c = hitAt(p);
      if (!c) { hideMarquee(); return; }
      const pad = 6;
      rect = { x: Math.max(0, c.box.x - pad), y: Math.max(0, c.box.y - pad),
               w: Math.min(SW - c.box.x + pad, c.box.w + pad * 2),
               h: Math.min(SH - c.box.y + pad, c.box.h + pad * 2) };
      hits = [c];
    } else {
      const p = toLocal(e.clientX, e.clientY);
      rect = normBox(dg, p);
      if (rect.w < 12 || rect.h < 12) { hideMarquee(); return; }
      hits = hitsNear(rect);
    }
    showMarquee(rect);
    openCard({
      id: null, n: FX.marks.length + 1, seg, t: curT(),
      rect, hits, tags: new Set(), note: '', tune: { k: 1, x: 0, y: 0 },
    });
  }

  function normBox(dg, p) {
    const x = clamp(Math.min(dg.x0, p.x), 0, SW);
    const y = clamp(Math.min(dg.y0, p.y), 0, SH);
    const w = Math.abs(clamp(p.x, 0, SW) - clamp(dg.x0, 0, SW));
    const h = Math.abs(clamp(p.y, 0, SH) - clamp(dg.y0, 0, SH));
    return {
      x: Math.min(x, SW - w), y: Math.min(y, SH - h),
      w: Math.min(w, SW), h: Math.min(h, SH),
    };
  }

  function showMarquee(b) {
    if (!marquee) return;
    Object.assign(marquee.style, {
      display: 'block', left: b.x + 'px', top: b.y + 'px',
      width: b.w + 'px', height: b.h + 'px',
    });
  }
  function hideMarquee() {
    if (marquee) marquee.style.display = 'none';
  }

  /* 「这块归谁管」：鼠标悬停时就报出来，他不用先点一下才知道圈到了什么 */
  function showWho(cx, cy, c) {
    if (!FX.who) {
      const d = document.createElement('div');
      d.id = 'fxWho';
      document.body.appendChild(d);
      FX.who = d;
    }
    FX.who.innerHTML = `${esc(c.label)}${c.field ? ' <b>' + esc(c.field) + '</b>' : ' <i>全局</i>'}`;
    FX.who.classList.add('on');
    const w = FX.who.offsetWidth || 160;
    FX.who.style.left = Math.min(cx + 14, window.innerWidth - w - 12) + 'px';
    FX.who.style.top = (cy + 18) + 'px';
  }
  function hideWho() { if (FX.who) FX.who.classList.remove('on'); }

  /* ═══════════════ 开关 ═══════════════ */
  function setOn(v) {
    FX.on = !!v;
    const btn = $('#btnAnnot');
    if (btn) btn.classList.toggle('on', FX.on);
    if (FX.layer) FX.layer.classList.toggle('on', FX.on);
    // 待改单平时收成一条标题，不占画面；进标注模式自动展开 —— 那会儿他才在改单
    if (FX.list) FX.list.classList.toggle('min', !FX.on);
    if (!FX.on) { hideWho(); hideMarquee(); if (FX.draft) closeCard(); }
    renderMarks(true);
  }

  function sync() {
    if (!segsReady()) { requestAnimationFrame(sync); return; }
    ensureLayer();
    load();
    // 当前段一变、或标记数一变就重画标记层（render() 是脚本内闭包，不能从外面改，只能盯）
    (function watch() {
      // 只盯「有没有变」，不变就不动 DOM —— 60fps 下每帧重建标记会闪
      if (FX.layer && (curSeg() !== FX.lastSeg || FX.marks.length !== FX.lastMarks)) {
        renderMarks();
      }
      requestAnimationFrame(watch);
    })();
  }

  /* ═══════════════ 装配 ═══════════════ */
  function boot() {
    const btn = $('#btnAnnot');
    if (btn) {
      btn.onclick = () => {
        setOn(!FX.on);
        if (FX.on) toast('标注模式 · 圈住不满意的地方，或直接点它');
      };
    }
    FX.list = $('#fxList');
    if (FX.list) paintList();

    document.addEventListener('keydown', (e) => {
      if (e.key !== 'Escape') return;
      if (FX.draft) { closeCard(); return; }
      if (FX.on) { setOn(false); toast('退出标注'); }
    });
    window.addEventListener('resize', () => { if (FX.draft) placeCard(); });

    sync();
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', boot);
  } else {
    boot();
  }
})();
