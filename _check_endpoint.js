// 2026-11-24 验证：模型面板 Endpoint ①可编辑 ②保存生效 ③恢复默认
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

  await page.goto('http://127.0.0.1:5191/', { waitUntil: 'networkidle' });
  await page.waitForTimeout(1500);

  // 走真实路径：点「配置」抽屉 → 点抽屉里的「模型」（这样才会触发 LOADERS.models 拉数据）
  await page.evaluate(() => {
    if (document.querySelector('#btnCfgDrawer')) document.querySelector('#btnCfgDrawer').click();
  });
  await page.waitForTimeout(700);
  const nav = await page.evaluate(() => {
    const it = document.querySelector('.cfgItem[data-panel="models"]');
    if (it) { it.click(); return it.textContent.trim(); }
    return null;
  });
  await page.waitForTimeout(1600);
  await page.evaluate(() => {
    const e = document.querySelector('#mEndpoint');
    if (e) e.scrollIntoView({ block: 'center' });
  });
  await page.waitForTimeout(400);
  console.log('① 导航 =', nav);

  const base = await page.evaluate(() => {
    const e = document.querySelector('#mEndpoint');
    return e ? {
      readonly: e.readOnly,
      value: e.value,
      hasSave: !!document.querySelector('#btnEpSave'),
      hasReset: !!document.querySelector('#btnEpReset'),
      state: (document.querySelector('#epState') || {}).textContent,
    } : null;
  });
  console.log('② 初始 =', JSON.stringify(base));

  // 填 base（官方文档那种写法）→ 点保存 → 看是否补成完整地址
  await page.fill('#mEndpoint', 'https://ark.cn-beijing.volces.com/api/plan/v3');
  await page.click('#btnEpSave');
  await page.waitForTimeout(1500);
  const afterBase = await page.evaluate(() => ({
    value: document.querySelector('#mEndpoint').value,
    state: document.querySelector('#epState').textContent,
  }));
  console.log('③ 填 base 保存后 =', JSON.stringify(afterBase));

  // 改成一个明显不同的地址，确认真的写进去、状态变「已手改」
  await page.fill('#mEndpoint', 'https://ark.cn-shanghai.volces.com/api/plan/v3');
  await page.click('#btnEpSave');
  await page.waitForTimeout(1500);
  const afterCustom = await page.evaluate(() => ({
    value: document.querySelector('#mEndpoint').value,
    state: document.querySelector('#epState').textContent,
    color: getComputedStyle(document.querySelector('#epState')).color,
  }));
  console.log('④ 改地域后 =', JSON.stringify(afterCustom));

  await page.screenshot({ path: '_ui_shots/ep1_custom.png' });

  // 恢复默认
  await page.click('#btnEpReset');
  await page.waitForTimeout(1500);
  const afterReset = await page.evaluate(() => ({
    value: document.querySelector('#mEndpoint').value,
    state: document.querySelector('#epState').textContent,
  }));
  console.log('⑤ 恢复默认后 =', JSON.stringify(afterReset));

  await page.screenshot({ path: '_ui_shots/ep2_default.png' });

  console.log('⑥ 前端报错 =', errs.length ? JSON.stringify(errs) : '无');
  await browser.close();
})();
