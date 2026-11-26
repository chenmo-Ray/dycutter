// 给工作台界面截图（验证用）
// node engine/_shot_ui.js <url> <outDir> <t1,t2,...>
const { spawn } = require('child_process');
const http = require('http');
const fs = require('fs');
const path = require('path');

const CHROME = process.env.CHROME_PATH || 'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe';
const PORT = 9700 + Math.floor(Math.random() * 60);
const URL_ = process.argv[2] || 'http://127.0.0.1:7878/';
const OUT = process.argv[3] || '_t/ui';
const TIMES = (process.argv[4] || '2,12,20').split(',').map(Number);
const W = 1600, H = 1000;

const get = p => new Promise((res, rej) => {
  http.get(`http://127.0.0.1:${PORT}${p}`, r => {
    let d = ''; r.on('data', c => d += c);
    r.on('end', () => { try { res(JSON.parse(d)) } catch (e) { rej(e) } });
  }).on('error', rej);
});

(async () => {
  fs.mkdirSync(OUT, { recursive: true });
  const prof = path.join(OUT, '_prof');
  const ch = spawn(CHROME, ['--headless=new', `--remote-debugging-port=${PORT}`,
    '--user-data-dir=' + prof, '--no-first-run', '--no-default-browser-check',
    '--disable-gpu', '--hide-scrollbars', `--window-size=${W},${H}`,
    '--force-device-scale-factor=1', '--disable-dev-shm-usage', 'about:blank'], { stdio: 'ignore' });

  let tab = null;
  for (let i = 0; i < 60; i++) {
    try { const t = await get('/json/list'); tab = t.find(x => x.type === 'page' && x.webSocketDebuggerUrl); if (tab) break } catch (e) { }
    await new Promise(r => setTimeout(r, 200));
  }
  if (!tab) { console.log('NO_TAB'); ch.kill(); process.exit(1); }

  const sock = new WebSocket(tab.webSocketDebuggerUrl);
  let id = 0; const pend = {};
  const send = (m, p) => new Promise(r => { const i = ++id; pend[i] = r; sock.send(JSON.stringify({ id: i, method: m, params: p || {} })) });
  await new Promise((r, j) => { sock.onopen = r; sock.onerror = j });
  const logs = [];
  sock.onmessage = e => {
    const d = JSON.parse(e.data);
    if (d.id && pend[d.id]) { pend[d.id](d.result); delete pend[d.id]; return }
    if (d.method === 'Runtime.exceptionThrown') {
      const dt = d.params.exceptionDetails;
      logs.push('EXC ' + (dt.exception && dt.exception.description || dt.text));
    }
    if (d.method === 'Runtime.consoleAPICalled' && d.params.type === 'error') {
      logs.push('ERR ' + JSON.stringify(d.params.args.map(a => a.value || a.description)));
    }
  };
  await send('Runtime.enable');
  await send('Page.enable');
  await send('Emulation.setDeviceMetricsOverride', { width: W, height: H, deviceScaleFactor: 1, mobile: false });
  await send('Page.navigate', { url: URL_ });

  // 等 boot 完成（#projName 有内容，且 video readyState >= 2）
  const ev = async (x, aw) => {
    const r = await send('Runtime.evaluate', { expression: x, returnByValue: true, awaitPromise: !!aw });
    if (r.exceptionDetails) return { __err: (r.exceptionDetails.exception || {}).description || r.exceptionDetails.text };
    return r.result && r.result.value;
  };
  let ok = false;
  for (let i = 0; i < 60; i++) {
    const s = await ev(`(function(){const n=document.getElementById('projName');
      const v=document.getElementById('v');
      return n && n.textContent.indexOf('载入')<0 && v && v.readyState>=2 ? n.textContent : ''})()`);
    if (s) { console.log('界面就绪:', s); ok = true; break }
    await new Promise(r => setTimeout(r, 300));
  }
  if (!ok) console.log('⚠️ 界面可能未就绪');
  if (logs.length) { console.log('--- 页面错误 ---'); logs.forEach(l => console.log(l)); }

  for (const t of TIMES) {
    await ev(`pause(); seek(${t}); 'ok'`, true);
    await new Promise(r => setTimeout(r, 420));
    const r = await send('Page.captureScreenshot', { format: 'png' });
    const f = path.join(OUT, `ui_${String(t).replace('.', '_')}.png`);
    fs.writeFileSync(f, Buffer.from(r.data, 'base64'));
    console.log('shot', f);
  }
  ch.kill();
  process.exit(0);
})();
setTimeout(() => { console.log('TIMEOUT'); process.exit(2) }, 120000);
