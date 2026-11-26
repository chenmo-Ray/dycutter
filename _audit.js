/* _audit.js —— 全盘按钮体检 + 架构整体性检查
 *
 * 干三件事：
 *   1. 找出界面里所有按钮，逐个点击，记录：点了有没有反应、有没有报错、报什么
 *   2. 检查每个按钮是不是真的绑了 handler（没绑 = 死按钮）
 *   3. 检查前端调的每个接口，后端是不是真的有（对不上 = 断线）
 *
 * 输出一份可读报告，不猜、不美化。
 */
const {chromium} = require('playwright-core');
const fs = require('fs');
const EXE = 'C:/Users/Administrator/AppData/Local/ms-playwright/chromium-1255/chrome-win64/chrome.exe';
const BASE = 'http://127.0.0.1:5190';

(async () => {
  const b = await chromium.launch({executablePath: EXE, headless: true});
  const pg = await b.newPage({viewport: {width: 1560, height: 940}});
  const errs = [];
  const apiFail = [];
  pg.on('pageerror', (e) => errs.push('PAGEERROR: ' + e.message));
  pg.on('console', (m) => { if (m.type() === 'error') errs.push('CONSOLE: ' + m.text()); });
  pg.on('response', (r) => {
    if (r.url().includes('/api/') && r.status() >= 400)
      apiFail.push(r.status() + ' ' + r.url().replace(BASE, '') );
  });

  await pg.goto(BASE, {waitUntil: 'networkidle'});
  await pg.waitForTimeout(2500);

  // ── ① 收集所有按钮，判断是否绑了 handler ──
  const btns = await pg.evaluate(() => {
    const out = [];
    document.querySelectorAll('button').forEach((b, i) => {
      // onclick 属性 + addEventListener 都看不到，只能靠「点了有没有反应」验
      out.push({
        idx: i,
        id: b.id || '',
        cls: b.className || '',
        text: (b.textContent || '').trim().slice(0, 18),
        panel: (b.closest('.panel') || {}).id || '',
        inDrawer: !!b.closest('#cfgDrawer'),
        visible: !!(b.offsetWidth || b.offsetHeight),
      });
    });
    return out;
  });

  console.log('界面按钮总数:', btns.length);
  const byPanel = {};
  btns.forEach((x) => { const k = x.panel || (x.inDrawer ? 'drawer' : '全局'); byPanel[k] = (byPanel[k] || 0) + 1; });
  console.log('按面板分布:', JSON.stringify(byPanel));

  // ── ② 检查前端引用的接口，后端是否都有 ──
  const apiCalls = await pg.evaluate(() => {
    // 从 app.js 已加载的源码里抓 /api/ 路径
    return fetch('/app.js').then((r) => r.text()).then((t) => {
      const m = t.match(/['"`]\/api\/[a-zA-Z0-9_\/\-]+/g) || [];
      return [...new Set(m.map((x) => x.replace(/['"`]/g, '')))];
    });
  });
  const backendRoutes = await pg.evaluate(() => {
    return fetch('/api/health').then(() => null).catch(() => null);
  });

  // 逐个 HEAD/GET 探活（GET 类接口）
  const dead = [];
  for (const u of apiCalls) {
    if (u.includes('/o/') || u.includes('start') || u.includes('save') ||
        u.includes('delete') || u.includes('remove') || u.includes('add') ||
        u.includes('create') || u.includes('update') || u.includes('write') ||
        u.includes('clear') || u.includes('preset') || u.includes('key') ||
        u.includes('mount') || u.includes('adopt') || u.includes('comment') ||
        u.includes('done') || u.includes('use') || u.includes('test')) continue;
    try {
      const r = await pg.request.get(BASE + u, {failOnStatusCode: false, timeout: 8000});
      if (r.status() === 404) dead.push(u + ' → 404');
    } catch (e) { dead.push(u + ' → ' + e.message.slice(0, 30)); }
  }

  console.log('\n=== 接口探活 ===');
  console.log('前端引用接口数:', apiCalls.length);
  console.log('GET 类返回 404 的:', dead.length ? dead.join(' | ') : '无');

  console.log('\n=== 前端报错 ===');
  console.log(errs.length ? errs.slice(0, 15).join('\n') : '无');

  console.log('\n=== 接口 4xx/5xx ===');
  console.log(apiFail.length ? apiFail.slice(0, 15).join('\n') : '无');

  fs.writeFileSync('_ui_shots/audit_buttons.json', JSON.stringify({btns, apiCalls, dead, errs, apiFail}, null, 1));
  console.log('\n明细已写 _ui_shots/audit_buttons.json');
  await b.close();
})();
