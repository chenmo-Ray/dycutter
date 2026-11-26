/* rough.js · 粗剪页
 *
 * 这一页只干一件事：把「说错了，重来」的那几秒标出来删掉，出一条干净的剪定版。
 * 所以交互只有三个动作：选素材 / 点掉停顿 / 点生成。没有别的。
 *
 * 数据来源：GET /api/rough 一次给全（波形峰值 + 停顿候选 + 可选素材），
 * 生成走已有的后台作业通道（/api/act/start act=rough，/api/act/status 轮询）。
 */

const R = {
  task: (function () {
    try { return new URLSearchParams(location.search).get('task') || ''; } catch (e) { return ''; }
  })(),
  src: '', name: '', dur: 0,
  pauses: [], peaks: [],
  del: new Set(),       // 被标成"删掉"的停顿序号
  job: null, timer: null, running: false,
  mode: 'rough',        // rough=只出剪定版 / auto=一键成片
};

const $ = (s) => document.querySelector(s);
/* 所有请求都得带 task：不带的话服务端会退回「当前任务」，
   而这一页可能正开着别的任务（/rough?task=xxx），
   结果就是扫了 A 任务的素材、把波形缓存写进 B 任务目录。 */
function url(p, extra) {
  const q = new URLSearchParams();
  if (R.task) q.set('task', R.task);
  if (extra) Object.keys(extra).forEach((k) => q.set(k, extra[k]));
  const s = q.toString();
  return p + (s ? '?' + s : '');
}

/* ── 工具 ── */
const fmt = (t) => {
  t = Math.max(0, t || 0);
  const m = Math.floor(t / 60), s = t % 60;
  return m ? `${m}:${s.toFixed(2).padStart(5, '0')}` : `${s.toFixed(2)}s`;
};
const fmtShort = (t) => {
  if (t < 1) return `${Math.round(t * 1000)}ms`;
  if (t < 60) return `${t.toFixed(t < 10 ? 2 : 1)}s`;
  return `${Math.floor(t / 60)}m${Math.round(t % 60)}s`;
};
const mb = (n) => (n / 1048576).toFixed(n > 10485760 ? 0 : 1) + ' MB';

function toast(msg) {
  let el = $('#rcToast');
  if (!el) {
    el = document.createElement('div');
    el.id = 'rcToast';
    el.style.cssText = 'position:fixed;left:50%;bottom:26px;transform:translateX(-50%);' +
      'background:#12161a;border:1px solid var(--line2);color:var(--txt);padding:8px 14px;' +
      'border-radius:8px;font-size:12.5px;z-index:99;box-shadow:0 10px 30px rgba(0,0,0,.5);' +
      'transition:.2s;opacity:0';
    document.body.appendChild(el);
  }
  el.textContent = msg;
  el.style.opacity = '1';
  clearTimeout(el._t);
  el._t = setTimeout(() => { el.style.opacity = '0'; }, 2600);
}

/* ── 载入 ── */
async function load(src) {
  $('#rcEmpty').classList.remove('off');
  $('#rcEmpty').textContent = '正在读素材…';
  let d = {};
  try {
    const r = await fetch(url('/api/rough', src ? { src } : null));
    d = await r.json();
  } catch (e) {
    $('#rcEmpty').textContent = '连不上本地服务：' + e.message;
    return;
  }

  renderSources(d.sources || []);
  if (!d.src) {
    $('#rcEmpty').textContent = d.why || '这个任务里还没有素材';
    $('#rcFile').textContent = '—';
    $('#rcDur').textContent = '—';
    $('#pauseLayer').innerHTML = '';
    $('#wave').getContext('2d').clearRect(0, 0, 9e4, 9e4);
    $('#rcBuild').disabled = true;
    $('#stRaw').textContent = '—';
    $('#stOut').textContent = '—';
    return;
  }

  R.src = d.src; R.name = d.name; R.dur = d.dur || 0;
  R.pauses = d.pauses || []; R.peaks = d.peaks || [];
  R.del.clear();
  R.running = false;

  $('#rcTask').textContent = d.task || '';
  $('#rcFile').textContent = d.name;
  $('#rcDur').textContent = fmt(R.dur) + (d.hasAudio ? '' : ' · 无音轨');
  $('#rcEmpty').classList.add('off');

  drawWave();
  drawRuler();
  drawPauses();
  stats();

  if (!d.hasAudio) {
    toast('这条素材没有音轨，扫不出停顿 —— 粗剪只能靠波形看，或者换一条带声音的');
  }
}

function renderSources(list) {
  const box = $('#rcSrcList');
  box.innerHTML = '';
  $('#rcSrcN').textContent = list.length;
  if (!list.length) {
    box.innerHTML = '<div class="none">还没有素材。<br>点下面「放入素材」，选你拍好的原始视频。</div>';
    return;
  }
  list.forEach((s) => {
    const el = document.createElement('div');
    el.className = 'it' + (s.path === R.src ? ' on' : '');
    el.title = s.path;
    el.innerHTML = `<span class="nm">${s.name}</span><span class="sz">${mb(s.size)}</span>`;
    el.onclick = () => {
      if (R.running) return toast('正在生成，等它跑完再切素材');
      load(s.path);
    };
    box.appendChild(el);
  });
}

/* ── 波形 ── */
function drawWave() {
  const cv = $('#wave');
  const wrap = $('#waveWrap');
  const dpr = window.devicePixelRatio || 1;
  // ★ 位图尺寸和显示尺寸必须显式锁成同一个比例：
  //   只写属性、显示交给 CSS width:100% 的话，浏览器会把位图拉伸到 CSS 盒，
  //   一旦两者差了零点几倍，波形就会整体偏移 —— 而波形是用户判断「点哪」的唯一依据，
  //   偏一点点就会删错地方。宁可用 px 写死。
  const W = wrap.clientWidth, H = wrap.clientHeight;
  if (!W || !H) return;
  cv.style.width = W + 'px';
  cv.style.height = H + 'px';
  cv.width = Math.round(W * dpr);
  cv.height = Math.round(H * dpr);

  const g = cv.getContext('2d');
  const w = cv.width, h = cv.height;      // 直接按位图像素作画，不再叠加缩放
  g.setTransform(1, 0, 0, 1, 0, 0);
  g.clearRect(0, 0, w, h);

  const mid = h / 2 - 8 * dpr;
  const amp = h / 2 - 14 * dpr;

  // 中线：有静音段时，没有中线就分不清「平」和「空」
  g.strokeStyle = getComputedStyle(document.body).getPropertyValue('--line2').trim() || '#2a2f36';
  g.lineWidth = Math.max(1, dpr);
  g.beginPath(); g.moveTo(0, mid); g.lineTo(w, mid); g.stroke();

  const n = R.peaks.length;
  if (!n) return;
  const bw = w / n;                        // 每个桶占几个位图像素
  const acc2 = getComputedStyle(document.body).getPropertyValue('--acc2').trim() || '#4ea1ff';
  g.fillStyle = acc2;
  g.globalAlpha = 0.55;
  for (let k = 0; k < n; k++) {
    const v = R.peaks[k] || 0;
    const hh = Math.max(dpr, v * amp);
    g.fillRect(k * bw, mid - hh, Math.max(1, bw - 0.5), hh * 2);
  }
  g.globalAlpha = 1;
}

/* ── 时间尺 ── */
function drawRuler() {
  const ru = $('#ruler');
  ru.innerHTML = '';
  const w = $('#waveWrap').clientWidth;
  if (!R.dur) return;
  const steps = [0.5, 1, 2, 5, 10, 15, 30, 60, 120, 300, 600];
  let step = steps[steps.length - 1];
  for (const s of steps) { if ((s / R.dur) * w >= 72) { step = s; break; } }

  for (let t = 0; t <= R.dur + 1e-6; t += step) {
    const x = (t / R.dur) * 100;
    const sp = document.createElement('span');
    sp.style.left = x + '%';
    sp.textContent = fmtShort(t);
    // 两端的刻度会有一半落到框外被裁掉，夹回来
    if (x < 3) { sp.style.left = '3px'; sp.style.transform = 'none'; }
    if (x > 96) { sp.style.left = 'auto'; sp.style.right = '2px'; sp.style.transform = 'none'; }
    ru.appendChild(sp);
    const i = document.createElement('i');
    i.style.left = x + '%';
    ru.appendChild(i);
  }
}

/* ── 停顿块 ── */
function drawPauses() {
  const box = $('#pauseLayer');
  box.innerHTML = '';
  if (!R.dur) return;
  R.pauses.forEach((p) => {
    const el = document.createElement('div');
    el.className = 'pz' + (R.del.has(p.i) ? ' sel' : '');
    el.style.left = (p.start / R.dur) * 100 + '%';
    el.style.width = Math.max(0.35, ((p.end - p.start) / R.dur) * 100) + '%';
    el.dataset.i = p.i;
    const wPx = ((p.end - p.start) / R.dur) * box.clientWidth;
    el.innerHTML = wPx >= 26
      ? `<b>${p.i} · ${p.dur.toFixed(1)}s</b>`
      : `<b title="${p.dur.toFixed(2)}s">${p.i}</b>`;
    el.title = `第 ${p.i} 处停顿 · ${p.start.toFixed(2)}s → ${p.end.toFixed(2)}s` +
      ` · ${p.dur.toFixed(2)}s\n点一下 = 删掉这一段`;
    el.onclick = () => toggle(p.i);
    box.appendChild(el);
  });
}

function toggle(i) {
  if (R.running) return toast('正在生成，等它跑完');
  if (R.del.has(i)) R.del.delete(i); else R.del.add(i);
  const el = document.querySelector(`#pauseLayer .pz[data-i="${i}"]`);
  if (el) el.classList.toggle('sel', R.del.has(i));
  stats();
}

function stats() {
  let cut = 0;
  R.pauses.forEach((p) => { if (R.del.has(p.i)) cut += p.dur; });
  const out = Math.max(0, R.dur - cut);
  $('#stRaw').textContent = fmt(R.dur);
  $('#stDel').textContent = cut ? '-' + fmt(cut) : '0.00s';
  $('#stOut').textContent = fmt(out);
  const n = R.del.size;
  const b = $('#rcBuild'), one = $('#rcOne');
  b.disabled = R.running || !R.src || !n;
  b.textContent = R.running && R.mode !== 'auto' ? '正在生成…'
    : n ? `只出剪定版（删 ${n} 处）` : '只出剪定版';
  // 一键成片不要求先点停顿：没点就沿用已有剪定版，直接转写+编排+抠像
  one.disabled = R.running || !R.src;
  one.textContent = R.running && R.mode === 'auto' ? '正在跑…'
    : n ? `一键成片（删 ${n} 处 · ${fmtShort(cut)}）` : '一键成片';
}

/* ── 生成 ──
 * 两种模式走同一条作业通道，区别只在后端跑几步：
 *   rough = 只出剪定版；auto = 剪定版 → 转写 → 字幕版式 → 抠像。
 * 为什么不让前端自己串联三次请求：中途关页面/断网就卡在半截，谁也说不清停在哪。
 */
async function start(mode) {
  if (R.running) return;
  R.running = true; R.mode = mode; stats();
  $('#rcLog').textContent = mode === 'auto'
    ? '一键成片：① 剪定版 → ② 转写 → ③ 字幕版式 → ④ 抠像，中间不用你管…'
    : '开始拼剪定版…';
  try {
    const r = await fetch('/api/act/start', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        act: mode === 'auto' ? 'auto' : 'rough', task: R.task || undefined,
        src: R.src, drop: [...R.del],
      }),
    });
    const d = await r.json();
    if (!d.ok) throw new Error(d.error || ('HTTP ' + r.status));
    R.job = d.job;
    $('#rcJob').textContent = d.job;
    R.timer = setInterval(poll, 900);
  } catch (e) {
    R.running = false; stats();
    $('#rcLog').textContent = '开不了工：' + e.message;
    toast('开不了工：' + e.message);
  }
}

async function poll() {
  if (!R.job) return;
  let d = {};
  try {
    const r = await fetch('/api/act/status', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ job: R.job }),
    });
    d = await r.json();
  } catch (e) { return; }

  if (d.log) $('#rcLog').textContent = d.log.join('\n');
  const st = d.state;

  if (st === 'done' || st === 'warn') {
    clearInterval(R.timer); R.timer = null; R.running = false;
    const res = d.result || {};
    $('#rcDoneTitle').textContent = R.mode === 'auto' ? '✓ 一键成片跑完了' : '✓ 剪定版好了';
    if (R.mode === 'auto') {
      $('#rcDoneText').innerHTML =
        `剪定版 <b>${fmt(res.total || 0)}</b> · ${res.segments || 0} 段，` +
        `转写 ${res.asr || 0} 句，字幕 ${res.decorated || 0} 段，` +
        `抠像${res.matte ? '完成' : '没成（其余可用）'}。<br>` +
        (res.default_layout
          ? '<b>模型这次没跑起来</b>（渠道没 key 或超时），字幕是按转写原文填的、版式用默认交替 —— '
            + '能渲能改，但不算 AI 编排。想让它按风格排，先去「模型·Key」把渠道配上再点一次。'
          : st === 'warn'
            ? '有一步没成，具体原因在上面进度栏 —— 已经做好的部分都留着了。'
            : '时间轴、字幕、版式都齐了。可以直接渲染，也能去精剪台逐段手改。');
    } else {
      $('#rcDoneText').innerHTML =
        `删掉 ${fmt(res.removed || 0)}，成片 <b>${fmt(res.total || 0)}</b>，` +
        `分成 ${res.segments || 0} 段。<br>` +
        `后面所有环节（编排 / 精剪 / 渲染）都会按这条干净的片子走。`;
    }
    $('#rcDone').classList.add('on');
    stats();
    // 一键已经把整条链跑完，这一页的波形还是原素材的：不重读，
    // 免得用户以为「还能接着点停顿」，又被带着重剪一遍。
    if (R.mode !== 'auto') load(R.src);
  } else if (st === 'fail') {
    clearInterval(R.timer); R.timer = null; R.running = false;
    stats();
    $('#rcLog').textContent += `\n\n【失败】${d.msg || '没有原因'}`;
    toast('生成失败，看下面的进度栏');
  }
}

/* ── 事件 ── */
function bind() {
  $('#rcBuild').onclick = () => start('rough');
  $('#rcOne').onclick = () => start('auto');
  $('#rcClear').onclick = () => {
    if (R.running) return;
    R.del.clear(); drawPauses(); stats();
  };
  const toEditor = () => { location.href = url('/editor'); };
  $('#rcBack').onclick = () => { location.href = '/'; };
  $('#rcEditor').onclick = toEditor;
  $('#rcDoneClose').onclick = () => $('#rcDone').classList.remove('on');
  $('#rcDoneGo').onclick = toEditor;

  // 上传：走已有的 /api/upload（落到任务 assets/），完了重扫一遍
  // —— 不指定 src 就取最近放进来的那条，正好是新上传的
  const upload = async (f) => {
    if (!f) return;
    toast('上传中… ' + f.name);
    const fd = new FormData();
    fd.append('file', f);
    if (R.task) fd.append('task', R.task);
    try {
      const r = await fetch('/api/upload', { method: 'POST', body: fd });
      const d = await r.json();
      if (!d.ok) throw new Error(d.error || 'HTTP ' + r.status);
      toast('已放入：' + d.name);
      R.del.clear();
      load('');
    } catch (e) { toast('上传失败：' + e.message); }
  };

  $('#rcUpload').onclick = () => {
    const inp = document.createElement('input');
    inp.type = 'file';
    inp.accept = 'video/*';
    inp.onchange = () => upload(inp.files && inp.files[0]);
    inp.click();
  };

  // 拖进来也算放入素材
  document.addEventListener('dragover', (e) => { e.preventDefault(); });
  document.addEventListener('drop', (e) => {
    e.preventDefault();
    const f = e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0];
    if (f) upload(f);
  });

  window.addEventListener('resize', () => {
    if (!R.dur) return;
    drawWave(); drawRuler();
    // 停顿块宽度按百分比，缩放后只需刷新标签宽度
    drawPauses();
  });

  // 快捷键：数字键切换第 N 处停顿，回车生成
  document.addEventListener('keydown', (e) => {
    if (e.target && /input|textarea/i.test(e.target.tagName)) return;
    if (e.key === 'Enter' && !$('#rcOne').disabled) { e.preventDefault(); start('auto'); }
    if (/^[0-9]$/.test(e.key)) {
      const n = +e.key;
      if (R.pauses.some((p) => p.i === n)) { e.preventDefault(); toggle(n); }
    }
  });
}

bind();
load('');
