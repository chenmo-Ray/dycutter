// 2026-11-24 快速回归：只查「页面能开 + 前端零报错 + 对话记忆能铺回」
// 不跑 LLM（此刻方舟 key 在 429 冷却），只验证界面与本地接口。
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

  const msgs0 = await page.$$eval('#chatLog .msg', (ns) => ns.length);

  // 切到自检任务 → 看历史是否铺回来
  const switched = await page.evaluate(async () => {
    const r = await fetch('/api/tasks/switch', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ id: 'task_20261124_001149' }),
    });
    return (await r.json()).ok;
  });
  await page.reload({ waitUntil: 'networkidle' });
  await page.waitForTimeout(1500);
  const msgs1 = await page.$$eval('#chatLog .msg', (ns) => ns.length);
  const firstLine = await page.$$eval('#chatLog .msg', (ns) => ns.map((n) => n.textContent.slice(0, 40)));

  console.log(JSON.stringify({
    switchOk: switched,
    开业界面对话条数: msgs0,
    切任务后条数: msgs1,
    前两条: firstLine.slice(0, 2),
    前端报错: errs,
  }, null, 2));

  await page.screenshot({ path: '_ui_shots/c1_chat_restore.png' });
  await browser.close();
})();
