// 验证 Chrome headless 能否截出带 alpha 通道的 PNG（零依赖，用 Node 22 内置 WebSocket）。
//
// 这是"设计层叠加在原片上面"这条路可行与否的唯一前提：
//   如果 Chrome 只能截不透明 PNG，HUD / 数据卡就会把真人糊住，
//   整个架构得改成"原片与设计层各自渲染 + ffmpeg overlay"（多一遍编码）。
//   omitBackground=true 若有效，就能直接出 RGBA PNG，一条 ffmpeg 命令叠上去。
const { spawn } = require('child_process');
const http = require('http');
const fs = require('fs');
const path = require('path');

const CHROME = process.env.CHROME_PATH || 'C://Program Files\\Google\\Chrome\\Application\\chrome.exe';
const PORT = 9500 + Math.floor(Math.random() * 40);
const [,, htmlFile, outFile] = process.argv;
const URL = 'file:///' + path.resolve(htmlFile).replace(/\\/g, '/');

const get = (p) => new Promise((res, rej) => {
  http.get(`http://127.0.0.1:${PORT}${p}`, (r) => {
    let d = ''; r.on('data', (c) => (d += c));
    r.on('end', () => { try { res(JSON.parse(d)); } catch (e) { rej(e); } });
  }).on('error', rej);
});

(async () => {
  const prof = path.join(path.dirname(outFile), '_prof_alpha');
  const ch = spawn(CHROME, [
    '--headless=new', `--remote-debugging-port=${PORT}`, '--user-data-dir=' + prof,
    '--no-first-run', '--no-default-browser-check', '--disable-gpu', '--hide-scrollbars',
    '--window-size=400,200', '--allow-file-access-from-files', '--disable-dev-shm-usage', URL,
  ], { stdio: 'ignore' });

  let tab = null;
  for (let i = 0; i < 60; i++) {
    try { const t = await get('/json/list'); tab = t.find((x) => x.type === 'page'); if (tab) break; } catch (e) {}
    await new Promise((r) => setTimeout(r, 200));
  }
  if (!tab) { console.error('NO TAB'); ch.kill(); process.exit(1); }

  const ws = new WebSocket(tab.webSocketDebuggerUrl);
  let id = 0; const pend = new Map();
  ws.addEventListener('message', (ev) => {
    const m = JSON.parse(ev.data);
    if (m.id && pend.has(m.id)) { pend.get(m.id)(m); pend.delete(m.id); }
  });
  const send = (method, params = {}) => new Promise((res) => {
    const i = ++id; pend.set(i, res);
    ws.send(JSON.stringify({ id: i, method, params }));
  });
  await new Promise((r) => ws.addEventListener('open', r));
  await send('Page.enable');
  await send('Emulation.setDeviceMetricsOverride', { width: 400, height: 200, deviceScaleFactor: 1, mobile: false });
  // 真正的开关在这里：Chrome 默认会往截图里填一层不透明的"默认背景色"，
  // omitBackground 只影响页面自身背景，管不到这层。必须显式把默认背景设为全透明。
  await send('Emulation.setDefaultBackgroundColorOverride', { color: { r: 0, g: 0, b: 0, a: 0 } });
  await new Promise((r) => setTimeout(r, 500));

  // 关键位：omitBackground=true
  const shot = await send('Page.captureScreenshot', { format: 'png', fromSurface: true, omitBackground: true });
  const b64 = shot.result && shot.result.data;
  if (!b64) { console.log('FAIL', JSON.stringify(shot).slice(0, 300)); }
  else {
    fs.writeFileSync(outFile, Buffer.from(b64, 'base64'));
    console.log('OK wrote', outFile, fs.statSync(outFile).size, 'bytes');
  }
  ws.close(); ch.kill(); process.exit(0);
})();
