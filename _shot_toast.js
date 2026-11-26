const { chromium } = require('playwright-core');
(async () => {
  const b = await chromium.launch({ executablePath: 'C:/Users/Administrator/AppData/Local/ms-playwright/chromium-1255/chrome-win64/chrome.exe', headless: true });
  const p = await b.newPage({ viewport: { width: 1560, height: 940 } });
  await p.goto('http://127.0.0.1:5190/', { waitUntil: 'networkidle' });
  await p.waitForTimeout(900);
  await p.evaluate(() => window.__dj.afterReverse({
    author: '某财经博主', merged: 3,
    style: { name: '某财经博主风格模版', videos: ['a','b','c'] },
  }));
  await p.waitForTimeout(260);
  await p.screenshot({ path: '_ui_shots/h5_toast_only.png' });
  console.log('shot ok');
  await b.close();
})();
