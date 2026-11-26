// 2026-11-24 真机验证：精剪台里零件是否可见 + 总调度是否知道「库生效了」
const { chromium } = require('playwright-core');

(async () => {
  const browser = await chromium.launch({
    executablePath: 'C:/Users/Administrator/AppData/Local/ms-playwright/chromium-1255/chrome-win64/chrome.exe',
    headless: true,
  });
  const page = await browser.newPage({ viewport: { width: 1560, height: 940 } });
  const errs = [];
  page.on('console', (m) => { if (m.type() === 'error') errs.push(m.text().slice(0, 200)); });
  page.on('pageerror', (e) => errs.push('pageerror: ' + e.message.slice(0, 200)));

  // ① 主界面：模型面板（插件不算，主要看有没有新的报错）
  await page.goto('http://127.0.0.1:5190/', { waitUntil: 'networkidle' });
  await page.waitForTimeout(1500);
  console.log('① 主界面加载完成，报错:', errs.length ? errs.slice(0, 3) : '无');

  // ② 精剪台：零件数量是否显示在段列表里
  await page.goto('http://127.0.0.1:5190/editor.html', { waitUntil: 'networkidle' });
  await page.waitForTimeout(2000);
  const segInfo = await page.evaluate(() => {
    const rows = [...document.querySelectorAll('#segList .seg')];
    return rows.slice(0, 6).map((r) => ({
      tx: (r.querySelector('.tx') || {}).textContent || '',
      tags: [...r.querySelectorAll('.m .shot')].map((x) => x.textContent),
    }));
  });
  console.log('② 精剪台段列表（前 6 条）:');
  segInfo.forEach((r, i) => console.log(`   ${i + 1}. ${r.tx.slice(0, 20)} | ${JSON.stringify(r.tags)}`));

  // ③ 直接验证 scene.js 的零件表在浏览器里可用
  const api = await page.evaluate(() => ({
    hasPART_FX: typeof PART_FX !== 'undefined',
    ids: typeof PART_FX !== 'undefined' ? Object.keys(PART_FX).length : 0,
    segFx: typeof segFx === 'function',
    formOfPip: typeof formOf === 'function'
      ? String(formOf({ parts: ['ly_portrait_pip'] }).zone) : 'n/a',
    formOfPlain: typeof formOf === 'function'
      ? String(formOf({ shot: 'talking' }).zone) : 'n/a',
  }));
  console.log('③ scene.js 接口:', JSON.stringify(api));

  console.log('④ 报错汇总:', errs.length ? errs.slice(0, 4) : '无');
  await browser.close();
})();
