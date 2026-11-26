const { chromium } = require('playwright-core');
(async () => {
  const b = await chromium.launch({ executablePath: 'C:/Users/Administrator/AppData/Local/ms-playwright/chromium-1255/chrome-win64/chrome.exe', headless: true });
  const p = await b.newPage({ viewport: { width: 1560, height: 940 }, deviceScaleFactor: 2 });
  const errs = []; p.on('pageerror', e => errs.push(String(e.message)));
  await p.goto('file:///D:/WorkBuddy工作空间/AI个人知识库/快速变现方式/02_工具/dycutter/_ui_shots/new_ui_light.html');
  await p.waitForTimeout(500);
  await p.screenshot({ path: '_ui_shots/mock_light.png', fullPage: true });
  console.log('errs', errs.length ? errs : 'none');
  await b.close();
})();
