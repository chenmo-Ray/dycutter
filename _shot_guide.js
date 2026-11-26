const { chromium } = require('playwright-core');
(async () => {
  const b = await chromium.launch({
    executablePath: 'C:/Users/Administrator/AppData/Local/ms-playwright/chromium-1255/chrome-win64/chrome.exe',
    headless: true,
  });
  const p = await b.newPage({ viewport: { width: 1560, height: 940 } });
  const errs = [];
  p.on('pageerror', (e) => errs.push(String(e.message || e)));
  p.on('console', (m) => { if (m.type() === 'error') errs.push('console:' + m.text()); });

  await p.goto('http://127.0.0.1:5190/', { waitUntil: 'networkidle' });
  await p.waitForTimeout(700);
  await p.click('#btnNewTaskQuick');
  await p.waitForTimeout(400);
  const hasRfClip = !!(await p.$('#rfClip'));
  const inputs = await p.$$eval('#modalBody input', (ns) => ns.map((n) => n.id));
  await p.screenshot({ path: '_ui_shots/task_minimal.png' });

  await p.click('#modalBody .rc[data-r="reverse"]');
  await p.fill('#rqName', '__引导测试_反拆__');
  await p.click('#modalOk');
  await p.waitForTimeout(1600);

  const gcExists = await p.isVisible('#chatLog .guideCard').catch(() => false);
  const gcHead = await p.textContent('#chatLog .guideCard .gcHead').catch(() => '');
  const taBefore = await p.inputValue('#chatText').catch(() => '');
  // 点「填入模板」
  const btns = await p.$$('#chatLog .guideCard .gcOps button');
  if (btns[0]) await btns[0].click();
  await p.waitForTimeout(250);
  const taAfter = await p.inputValue('#chatText').catch(() => '');
  await p.screenshot({ path: '_ui_shots/guide_card.png' });

  console.log(JSON.stringify({
    hasRfClip, inputs, gcExists, gcHead, taBefore, taAfter, errs,
  }, null, 2));
  await b.close();
})().catch((e) => { console.error('FATAL', e); process.exit(1); });
