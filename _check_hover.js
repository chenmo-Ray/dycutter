// 2026-11-24 验证：① 风格卡悬停浮窗 ② 模板库源码文件悬停浮窗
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

  await page.goto('http://127.0.0.1:5190/', { waitUntil: 'networkidle' });
  await page.waitForTimeout(1000);

  // 进「规则·库」
  await page.evaluate(() => {
    const b = document.querySelector('.railBtn[data-panel="library"]');
    if (b) b.click();
  });
  await page.waitForTimeout(1500);

  // ① 剪辑风格库 → 悬停第一张风格卡
  await page.evaluate(() => {
    const t = document.querySelector('.libTab[data-lib="style"]');
    if (t) t.click();
  });
  await page.waitForTimeout(1200);

  const nCard = await page.locator('.styleCard').count();
  console.log('风格卡数量:', nCard);

  const hc = page.locator('#hoverCard');
  if (nCard) {
    await page.locator('.styleCard').first().hover({ force: true });
    await page.waitForTimeout(700);
    const shown = await hc.evaluate((e) => getComputedStyle(e).display);
    const txt = (await hc.innerText().catch(() => '')).slice(0, 200).replace(/\n/g, ' | ');
    console.log('风格卡悬停 → display:', shown);
    console.log('  浮窗内容:', txt || '(空)');
    await page.screenshot({ path: '_ui_shots/h1_style_hover.png' });
  }

  // 移开 → 浮窗应消失
  await page.mouse.move(10, 10);
  await page.waitForTimeout(400);
  const gone = await hc.evaluate((e) => getComputedStyle(e).display);
  console.log('移开后 → display:', gone);

  // ② 模板库 → 点一个模板 → 悬停源码文件行
  await page.evaluate(() => {
    const t = document.querySelector('.libTab[data-lib="tpl"]');
    if (t) t.click();
  });
  await page.waitForTimeout(1500);

  const nTpl = await page.locator('.tplCard').count();
  console.log('模板卡数量:', nTpl);
  if (nTpl) {
    await page.evaluate(() => {
      const c = document.querySelector('.tplCard');
      if (c) c.click();
    });
    await page.waitForTimeout(1400);
    const nFile = await page.locator('.tplFileRow').count();
    console.log('源码文件行数量:', nFile);
    if (nFile) {
      await page.evaluate(() => {
        const r = document.querySelector('.tplFileRow');
        if (r) r.dispatchEvent(new MouseEvent('mouseenter', { bubbles: true, clientX: 600, clientY: 300 }));
      });
      await page.waitForTimeout(1200);
      const shown2 = await hc.evaluate((e) => getComputedStyle(e).display);
      const txt2 = (await hc.innerText().catch(() => '')).slice(0, 260).replace(/\n/g, ' | ');
      console.log('文件行悬停 → display:', shown2);
      console.log('  浮窗内容:', txt2 || '(空)');
      await page.screenshot({ path: '_ui_shots/h2_tplfile_hover.png' });
    }
  }

  console.log('页面报错:', errs.length ? errs.slice(0, 3) : '无');
  await browser.close();
})();
