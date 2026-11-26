// 2026-11-24 验证：① 文稿视图（口播稿按人读的排）② 进化层待确认卡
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
  await page.waitForTimeout(1200);

  // ① 进任务工作区，打开「写稿产物」标签
  const navTask = page.locator('.sideNav button', { hasText: '任务' }).first();
  if (await navTask.count()) { await navTask.click(); await page.waitForTimeout(800); }
  await page.evaluate(async () => {
    const r = await fetch('/api/tasks/switch', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ id: 'task_20261124_001149' }),
    });
    return (await r.json()).ok;
  });
  await page.reload({ waitUntil: 'networkidle' });
  await page.waitForTimeout(1600);

  // 点产物面板里的「写稿产物」标签
  // 用 DOM click 绕开「不可见」：这两个控件在任务工作区头部，概览页上不可见
  await page.evaluate(() => {
    const b = document.querySelector('#btnTmProducts'); if (b) b.click();
    const t = [...document.querySelectorAll('#tmPTabs .tmPTab')]
      .find((x) => x.textContent.includes('写稿产物'));
    if (t) t.click();
  });
  await page.waitForTimeout(1500);

  const prose = await page.evaluate(() => {
    const w = document.querySelector('#tmPBody .scriptDoc');
    if (!w) return null;
    return {
      title: (w.querySelector('.sdTitle') || {}).textContent || '',
      titleFont: getComputedStyle(w.querySelector('.sdTitle')).fontSize,
      segs: w.querySelectorAll('.sdSeg').length,
      bodyFont: getComputedStyle(w.querySelector('.sdText')).fontSize,
      bodyLine: getComputedStyle(w.querySelector('.sdText')).lineHeight,
      mono: getComputedStyle(w.querySelector('.sdText')).fontFamily.includes('mono'),
      firstText: (w.querySelector('.sdText') || {}).textContent.slice(0, 40),
      rawCollapsed: !!w.querySelector('.sdRaw') && !w.querySelector('.sdRaw').open,
    };
  });
  await page.screenshot({ path: '_ui_shots/e1_script_prose.png' });

  // ② 规则·库 → 待确认卡
  await page.evaluate(() => {
    const b = [...document.querySelectorAll('.sideNav button')]
      .find((x) => x.textContent.includes('规则·库'));
    if (b) b.click();
  });
  await page.waitForTimeout(1600);
  const evo = await page.evaluate(() => {
    const cards = document.querySelectorAll('#evoPending .evoCard');
    const c = cards[0];
    return {
      cards: cards.length,
      head: c ? (c.querySelector('b') || {}).textContent : '',
      conflict: c ? (c.querySelector('.evoCfT') || {}).textContent : '',
      oldRow: c ? (c.querySelector('.evoCfRow.old') || {}).textContent.slice(0, 60) : '',
      btns: c ? [...c.querySelectorAll('.evoBtns button')].map((b) => b.textContent) : [],
      hist: !!document.querySelector('#evoHist'),
    };
  });
  await page.screenshot({ path: '_ui_shots/e2_evolve_pending.png' });

  console.log(JSON.stringify({ 文稿: prose, 进化: evo, 前端报错: errs }, null, 2));
  await browser.close();
})();
