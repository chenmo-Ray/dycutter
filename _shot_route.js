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
  await p.waitForTimeout(800);
  await p.click('#btnNewTaskQuick');
  await p.waitForTimeout(500);
  await p.screenshot({ path: '_ui_shots/route_clip.png' });

  // 切到 反拆
  await p.click('#modalBody .rc[data-r="reverse"]');
  await p.waitForTimeout(300);
  const revVisible = await p.isVisible('#rfReverse');
  const clipHidden = !(await p.isVisible('#rfClip'));
  await p.screenshot({ path: '_ui_shots/route_reverse.png' });

  // 切到 蒸馏
  await p.click('#modalBody .rc[data-r="distill"]');
  await p.waitForTimeout(300);
  const disVisible = await p.isVisible('#rfDistill');
  await p.screenshot({ path: '_ui_shots/route_distill.png' });

  console.log(JSON.stringify({
    revVisible, clipHidden, disVisible, errs,
  }, null, 2));
  await b.close();
})().catch((e) => { console.error('FATAL', e); process.exit(1); });
