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
  await p.waitForTimeout(300);
  await p.click('#modalBody .rc[data-r="reverse"]');
  await p.waitForTimeout(150);
  await p.fill('#rqName2', '__冒烟测试_反拆__');
  await p.fill('#rqLink', 'https://v.douyin.com/abcdefg/');
  await p.click('#modalOk');
  await p.waitForTimeout(1300);

  const lfTitle = await p.textContent('#modalTitle').catch(() => '');
  const lfVisible = await p.isVisible('#lfLink').catch(() => false);
  const lfVal = lfVisible ? await p.inputValue('#lfLink') : '';
  await p.screenshot({ path: '_ui_shots/route_reverse_flow.png' });

  console.log(JSON.stringify({ lfTitle, lfVisible, lfVal, errs }, null, 2));
  await b.close();
})().catch((e) => { console.error('FATAL', e); process.exit(1); });
