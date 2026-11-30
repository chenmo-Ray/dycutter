/* chat.js —— L0 意图层（对话 + 预览 + 发片）
 *
 * G3 定稿：这是默认界面，95% 的时间用这里。精剪台（/editor）是兜底。
 * 事件流协议见 ai/brain.py 头注释：
 *   say（AI 人话）/ step（步骤 run|done|fail|warn）/ progress（渲染进度条）
 *   / preview（播这个）/ cost（花费）/ final（收工：时长·段数·自检）/ end
 *
 * 实现约定：
 *   - 后端是 SSE（EventSource 不能 POST，用 fetch 流式读）
 *   - 渲染 9 分钟连接不断，进度行实时更新 —— 「黑屏干等用户会以为卡死」
 *   - 每条进度是一行，做完变勾、进行中转圈（不是一大坨文字）
 */

(() => {
  const $ = id => document.getElementById(id);
  const log = $('chatLog'), text = $('chatText'), send = $('chatSend');
  const video = $('previewVideo'), empty = $('previewEmpty');
  const meta = $('metaLine'), btnPub = $('btnPublish');
  let busy = false;

  const STEP_CN = {
    script: '写稿', arrange: '编排', ingest: '查素材',
    render: '渲染', check: '自检', dispatch: '调度',
  };

  function el(cls, html) {
    const d = document.createElement('div');
    d.className = cls;
    d.innerHTML = html;
    return d;
  }
  function scrollDown() { log.scrollTop = log.scrollHeight; }

  // ── 步骤行管理：同一步骤的行只保留一条，状态原地更新 ──
  const stepRows = {};
  function stepRow(step) {
    if (stepRows[step]) return stepRows[step];
    const d = el('stepLine run',
      `<span class="st">⟳</span><span class="name">${STEP_CN[step] || step}中…</span>`);
    log.appendChild(d);
    stepRows[step] = d;
    scrollDown();
    return d;
  }
  function stepUpdate(step, state, info) {
    const d = stepRow(step);
    d.className = 'stepLine ' + state;
    const mark = state === 'done' ? '✓' : state === 'fail' ? '✗' : '⟳';
    d.querySelector('.st').textContent = mark;
    d.querySelector('.name').textContent =
      (STEP_CN[step] || step) + (state === 'done' ? '完成' : state === 'fail' ? '失败' : '中…');
    if (info) {
      let i = d.querySelector('.info');
      if (!i) { i = document.createElement('span'); i.className = 'info'; d.appendChild(i); }
      i.textContent = info;
    }
    scrollDown();
  }

  // ── 渲染进度条（独立于步骤行，紧贴渲染步骤下面） ──
  let progBar = null;
  function progressUpdate(done, total, line) {
    if (!progBar) {
      stepRow('render');
      progBar = el('progress',
        '<span class="bar"><i></i></span><span class="ptxt">0%</span><span class="pline"></span>');
      log.appendChild(progBar);
    }
    const pct = total ? Math.round(done / total * 100) : null;
    progBar.querySelector('i').style.width = (pct ?? 0) + '%';
    progBar.querySelector('.ptxt').textContent = pct == null ? `${done} 段` : `${pct}% (${done}/${total})`;
    if (line) progBar.querySelector('.pline').textContent = line.slice(0, 60);
    scrollDown();
  }

  // ── 事件分发 ──
  function handle(ev) {
    switch (ev.kind) {
      case 'say':
        log.appendChild(el('msg ai', escapeHtml(ev.text)));
        break;
      case 'step':
        stepUpdate(ev.step, ev.state, ev.info || ev.error || '');
        if (ev.state === 'fail' && ev.error)
          log.appendChild(el('msg ai', '失败原因：' + escapeHtml(ev.error)));
        break;
      case 'progress':
        progressUpdate(ev.done, ev.total, ev.line || '');
        break;
      case 'log':
        // 渲染的原始日志行，收进折叠行（不刷屏）
        log.appendChild(el('logLine', escapeHtml(ev.line || '')));
        break;
      case 'preview':
        showPreview(ev.url, null);
        break;
      case 'cost':
        log.appendChild(el('costLine', escapeHtml(ev.text)));
        break;
      case 'final': {
        if (progBar) { progBar = null; }
        if (ev.url) showPreview(ev.url, ev);
        if (ev.check != null) {
          const ok = !ev.fails || ev.fails.length === 0;
          const parts = [];
          if (ev.total != null) parts.push(fmtDur(ev.total));
          if (ev.seg_n != null) parts.push(ev.seg_n + ' 段');
          if (ev.check) parts.push('自检 ' + ev.check);
          meta.textContent = parts.join(' · ');
          if (!ok)
            log.appendChild(el('msg ai',
              '自检没全过：\n' + ev.fails.map(f => '· ' + f).join('\n') +
              '\n可以继续跟我说怎么改，或打开精剪台手动处理。'));
        }
        break;
      }
      case 'end':
        return true;
    }
    scrollDown();
    return false;
  }

  function escapeHtml(s) {
    return (s || '').replace(/[&<>"']/g,
      c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  }
  function fmtDur(sec) {
    const m = Math.floor(sec / 60), s = Math.round(sec % 60);
    return `${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`;
  }

  function showPreview(url, ev) {
    if (!url) return;
    // 调度模型有时给裸文件名（film_0_80.mp4），归一化成媒体路由
    const src = url.startsWith('/') ? url : '/media/' + url;
    empty.style.display = 'none';
    video.style.display = 'block';
    if (!video.src.endsWith(src)) video.src = src;
    if (ev && ev.name) {
      let n = meta;
      n.textContent = '';
    }
    btnPub.style.display = '';
    $('alphaTag').style.display = url.endsWith('.webm') ? '' : 'none';
  }

  // ── 发送：fetch 流式读 SSE ──
  async function submit() {
    const t = text.value.trim();
    if (!t || busy) return;
    busy = true; send.disabled = true; text.value = '';
    log.appendChild(el('msg user', escapeHtml(t)));
    Object.keys(stepRows).forEach(k => delete stepRows[k]);
    progBar = null;
    scrollDown();
    try {
      const r = await fetch('/api/chat', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ text: t }),
      });
      const reader = r.body.getReader();
      const dec = new TextDecoder();
      let buf = '';
      for (;;) {
        const { done, value } = await reader.read();
        if (done) break;
        buf += dec.decode(value, { stream: true });
        // SSE 帧以 \n\n 分隔
        let i;
        while ((i = buf.indexOf('\n\n')) >= 0) {
          const frame = buf.slice(0, i); buf = buf.slice(i + 2);
          const line = frame.trim();
          if (!line.startsWith('data:')) continue;
          let ev;
          try { ev = JSON.parse(line.slice(5).trim()); }
          catch { continue; }
          if (handle(ev)) { busy = false; send.disabled = false; return; }
        }
      }
    } catch (e) {
      log.appendChild(el('msg ai', '连接断了：' + escapeHtml(String(e))));
    }
    busy = false; send.disabled = false;
  }

  send.addEventListener('click', submit);
  text.addEventListener('keydown', e => {
    if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); submit(); }
  });

  // ── 语音输入（2026-11-26 他拍板一档）：
  //    点一下开始 → 再点一下结束 → /api/asr 转文字 → 填进输入框。
  //    不自动发送：先给你过目改错，确认了才进对话 —— 语音也会认错字。
  //    2026-11-26 补：点击必须立刻有视觉反馈（红按钮 + 录音计时条），
  //    之前红闪要等 getUserMedia 授权返回才出现，授权被拒/卡住时界面毫无反应，
  //    看起来像点了没反应（他报）。 ──
  const mic = $('chatMic');
  const recHint = $('recHint'), recSec = $('recSec');
  let rec = null, recT0 = 0, recTimer = null;
  function setRecUI(on, pending) {
    mic.classList.toggle('rec', !!on);
    mic.textContent = on ? '⏺' : '🎙';
    mic.disabled = !!pending;                       // 授权/转文字中禁点，录音中可点（再点结束）
    if (recHint) recHint.classList.toggle('on', !!on);
    if (on) {
      recT0 = Date.now();
      if (recSec) recSec.textContent = '0';
      recTimer = setInterval(() => {
        if (recSec) recSec.textContent = String(Math.floor((Date.now() - recT0) / 1000));
      }, 500);
    } else {
      clearInterval(recTimer);
    }
  }
  mic.addEventListener('click', async () => {
    if (rec) { rec.stop(); return; }               // 录音中：再点就是结束
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia ||
        typeof MediaRecorder === 'undefined') {
      toast('这个浏览器不支持录音——可用系统语音输入（Win+H）或换 Edge / Chrome');
      return;
    }
    setRecUI(true, true);                          // 先亮红：授权中也看得见
    let stream;
    try { stream = await navigator.mediaDevices.getUserMedia({ audio: true }); }
    catch (e) { setRecUI(false); toast('拿不到麦克风：' + e.message); return; }
    try { rec = new MediaRecorder(stream); }
    catch (e) {
      stream.getTracks().forEach(t => t.stop());
      rec = null; setRecUI(false); toast('录音初始化失败：' + e.message); return;
    }
    const chunks = [];
    recT0 = Date.now();
    rec.ondataavailable = e => { if (e.data && e.data.size) chunks.push(e.data); };
    rec.onstop = async () => {
      stream.getTracks().forEach(t => t.stop());
      const secs = (Date.now() - recT0) / 1000;
      const mime = (rec && rec.mimeType) || 'audio/webm';
      rec = null;
      setRecUI(false);
      if (secs < 1) { toast('太短了（不到 1 秒），点一下再说话'); return; }
      if (secs > 115) { toast('超过 2 分钟上限，请分几段说'); return; }
      mic.disabled = true; mic.textContent = '…';  // 转文字中
      try {
        const r = await fetch('/api/asr', {
          method: 'POST',
          headers: { 'Content-Type': mime },
          body: new Blob(chunks, { type: mime }),
        });
        const j = await r.json();
        if (j.ok && j.text) {
          text.value = text.value ? text.value + '\n' + j.text : j.text;
          text.focus();
          toast('已转文字，确认没问题再点发送');
        } else {
          toast('识别失败：' + (j.error || '没出文字'));
        }
      } catch (e) {
        toast('语音服务连不上：' + e.message);
      }
      mic.disabled = false; mic.textContent = '🎙';
    };
    rec.start();
    mic.disabled = false;                          // 录音中：可再点结束
  });

  $('btnEditor').addEventListener('click', () => location.href = '/editor');
  btnPub.addEventListener('click', () => toast('发片通道还没接（M6），先把片子渲出来'));

  // toast：app.css 里有样式，但 app.js 不加载到 L0，这里自己实现一份
  let toastT = null;
  function toast(msg) {
    const t = $('toast');
    t.textContent = msg;
    t.classList.add('on');
    clearTimeout(toastT);
    toastT = setTimeout(() => t.classList.remove('on'), 2400);
  }

  // ── 初始化 ──
  (async () => {
    try {
      const [pj, models] = await Promise.all([
        fetch('/api/project').then(r => r.json()),
        fetch('/api/models').then(r => r.json()),
      ]);
      $('projName').textContent = pj.name;
      if (pj.alpha) $('alphaTag').style.display = '';
      // 调度环节的模型名显示在顶栏
      const d = (models.stages || []).find(s => s.stage === 'dispatch');
      if (d) $('modelTag').textContent = '调度 · ' + d.model;
      // 已有成片就直接放预览位，别让人对着空白猜
      if (pj.proxyOk) {
        // 优先找成片，没有就先放剪定版代理
        showPreview(pj.proxyUrl, null);
      }
    } catch (e) {
      $('projName').textContent = '服务异常';
    }
  })();
})();
