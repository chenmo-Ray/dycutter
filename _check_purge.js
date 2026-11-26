/* 一次性核查：清空资产后界面是否还能正常渲染（零报错 + 零件面板空态） */
const { chromium } = require('playwright-core');
(async () => {
  const b = await chromium.launch({
    executablePath: 'C:/Users/Administrator/AppData/Local/ms-playwright/chromium-1255/chrome-win64/chrome.exe',
    headless: true,
  });
  const p = await b.newPage({ viewport: { width: 1560, height: 940 } });
  const errs = [];
  p.on('pageerror', (e) => errs.push('pageerror:' + String(e.message || e)));
  p.on('console', (m) => { if (m.type() === 'error') errs.push('console:' + m.text()); });

  await p.goto('http://127.0.0.1:5190/', { waitUntil: 'networkidle' });
  await p.waitForTimeout(800);

  // 依次点开几个可能读资产的面板，看有没有崩
  for (const sel of ['#navWork', '#navLib', '#navStyle', '#navLibrary']) {
    const el = await p.$(sel);
    if (el) { await el.click(); await p.waitForTimeout(500); }
  }
  const partsText = await p.evaluate(() => {
    const n = document.querySelector('#navLib');
    return n ? n.getAttribute('data-panel') : null;
  });
  await p.screenshot({ path: '_ui_shots/purge_state.png' });
  console.log('panel=', partsText);
  console.log('ERRORS', errs.length ? JSON.stringify(errs.slice(0, 6)) : 'none');
  await b.close();
})();
