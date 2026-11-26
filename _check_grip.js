// 2026-11-24 验证：对话输入框 ①拖动条可调高 ②超高时内部滚动 ③长文本自动换行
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
  // 切到「工作」面板（对话栏嵌在里面），再展开右栏
  await page.evaluate(() => {
    document.querySelectorAll('#content .panel').forEach((s) => {
      s.classList.toggle('on', s.id === 'p-work');
    });
  });
  await page.waitForTimeout(700);
  await page.evaluate(() => {
    if (document.querySelector('#rightCol').clientWidth === 0) {
      const b = document.querySelector('#btnChatToggle');
      if (b) b.click();
    }
  });
  await page.waitForTimeout(900);

  const h0 = await page.evaluate(() => document.querySelector('#chatText').getBoundingClientRect().height);
  const gripBox = await page.evaluate(() => {
    const g = document.querySelector('#chatGrip');
    if (!g) return null;
    const r = g.getBoundingClientRect();
    return { x: r.x + r.width / 2, y: r.y + r.height / 2, w: r.width, h: r.height };
  });
  console.log('① 初始高度 =', h0, '拖动条 =', JSON.stringify(gripBox));

  // 拖高 200px
  if (gripBox) {
    await page.mouse.move(gripBox.x, gripBox.y);
    await page.mouse.down();
    await page.mouse.move(gripBox.x, gripBox.y - 100, { steps: 6 });
    await page.mouse.move(gripBox.x, gripBox.y - 200, { steps: 6 });
    await page.mouse.up();
  }
  await page.waitForTimeout(300);
  const h1 = await page.evaluate(() => document.querySelector('#chatText').getBoundingClientRect().height);
  console.log('② 往上拖 200px 后高度 =', h1, '→', h1 > h0 + 100 ? 'PASS 变高' : 'FAIL');

  // 灌长文本：应换行 + 内部滚动（scrollHeight > clientHeight）
  const fill = await page.evaluate(() => {
    const t = document.querySelector('#chatText');
    const lines = [];
    for (let i = 1; i <= 30; i++) lines.push(`第 ${i} 行：这一行用来测试自动换行和内部滚动，内容要够长才会折行，看看会不会横向撑破。`);
    lines.push('https://www.douyin.com/video/7123456789012345678?previous_page=app_code_link&enter_from=click_creation_center');
    t.value = lines.join('\n');
    t.focus();
    t.dispatchEvent(new Event('input', { bubbles: true }));
    const cs = getComputedStyle(t);
    return {
      clientH: t.clientHeight, scrollH: t.scrollHeight,
      clientW: t.clientWidth, scrollW: t.scrollWidth,
      whiteSpace: cs.whiteSpace, overflowY: cs.overflowY,
    };
  });
  console.log('③ 灌 31 行后 =', JSON.stringify(fill));
  console.log('   内部滚动：', fill.scrollH > fill.clientH + 2 ? 'PASS 有滚动条' : 'FAIL 不滚');
  console.log('   自动换行：', fill.scrollW <= fill.clientW + 2 ? 'PASS 不横向溢出' : 'FAIL 溢出 ' + (fill.scrollW - fill.clientW) + 'px');

  // 存了高度没有
  const saved = await page.evaluate(() => localStorage.getItem('dj.chatH'));
  console.log('④ 记忆高度 localStorage.dj.chatH =', saved);

  // 双击复位（高度变了，手柄位置也跟着上移，必须重新取坐标）
  const g2 = await page.evaluate(() => {
    const r = document.querySelector('#chatGrip').getBoundingClientRect();
    return { x: r.x + r.width / 2, y: r.y + r.height / 2 };
  });
  await page.mouse.dblclick(g2.x, g2.y);
  await page.waitForTimeout(250);
  const h2 = await page.evaluate(() => document.querySelector('#chatText').getBoundingClientRect().height);
  console.log('⑤ 双击复位后高度 =', h2, '→', Math.abs(h2 - 52) < 3 ? 'PASS 回到 52' : '注意：' + h2);

  // 截图存档
  await page.evaluate(() => {
    const t = document.querySelector('#chatText');
    t.value = '';
  });
  await page.screenshot({ path: '_ui_shots/chat_grip.png' });

  console.log('JS 报错：', errs.length ? errs : '无');
  await browser.close();
})();
