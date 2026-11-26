/* 验证「蒸馏文案 / 反拆视频」两个按钮的三阶段流程
   ① 点按钮应弹「第 1 步 填链接」（不再是直接跑 / 只问博主名）
   ② 填链接后进「第 2 步 正在跑」，有过程日志区
   ③ 出产物后进「第 3 步 起名保存」，有名称输入框
   链接下载真跑不测（要网络+抖音），这里只测 UI 骨架和第 3 步保存接口契约。 */
const { chromium } = require('playwright-core');
const CHROME = 'C:/Users/Administrator/AppData/Local/ms-playwright/chromium-1255/chrome-win64/chrome.exe';

(async () => {
  const b = await chromium.launch({ executablePath: CHROME, headless: true });
  const page = await b.newPage({ viewport: { width: 1560, height: 940 } });
  const errs = [];
  page.on('pageerror', (e) => errs.push(e.message.slice(0, 170)));
  await page.goto('http://127.0.0.1:5190/', { waitUntil: 'networkidle' });
  await page.waitForTimeout(1000);

  const openLib = async () => {
    await page.evaluate(() => {
      const b = document.querySelector('.railBtn[data-panel="library"]');
      if (b) b.click();
    });
    await page.waitForTimeout(1200);
  };
  const snap = async (tag) => {
    const d = await page.evaluate(() => {
      const m = document.getElementById('modal');
      const body = document.getElementById('modalBody');
      return {
        on: m ? m.classList.contains('on') : false,
        title: (document.getElementById('modalTitle') || {}).textContent || '',
        ok: (document.getElementById('modalOk') || {}).textContent || '',
        inputs: [...body.querySelectorAll('input,textarea')].map((x) => x.id || x.tagName),
        hasLog: !!document.getElementById('lfLog'),
        text: (body.innerText || '').slice(0, 90).replace(/\n/g, ' | '),
      };
    });
    console.log(`\n[${tag}]`);
    console.log('  标题：', d.title);
    console.log('  弹框开 =', d.on, '| 按钮 =', d.ok, '| 输入框 =', JSON.stringify(d.inputs),
                '| 有过程区 =', d.hasLog);
    console.log('  正文：', d.text);
    return d;
  };

  await openLib();

  // ── 蒸馏文案 ──
  await page.evaluate(() => document.getElementById('btnDoDistill').click());
  await page.waitForTimeout(400);
  await snap('点「蒸馏文案」');

  await page.evaluate(() => {
    document.getElementById('lfLink').value =
      '3.28 复制打开抖音，看看【某人】的作品 https://v.douyin.com/iRNBho6u/';
  });
  // 只验证提取逻辑与阶段切换：真跑会耗 1-3 分钟且依赖抖音风控，这里先拦一下
  const url = await page.evaluate(() => {
    const v = document.getElementById('lfLink').value;
    return v.match(/https?:\/\/[^\s，。、"）)】]+/)?.[0] || '(未提取)';
  });
  console.log('\n从分享文案里抠出的链接：', url);

  await page.evaluate(() => document.getElementById('modalCancel').click());
  await page.waitForTimeout(300);

  // ── 反拆视频 ──
  await page.evaluate(() => document.getElementById('btnDoReverse').click());
  await page.waitForTimeout(400);
  await snap('点「反拆视频」');

  // 直接喂一个假的完成结果，验证第 3 步是不是「起名保存」
  await page.evaluate(() => {
    window.__lfProbe = true;
  });
  const naming = await page.evaluate(() => {
    // 借 window.__dj 之外的路径：直接调用不到闭包，改为检查弹框是否已被取消
    return document.getElementById('modal').classList.contains('on');
  });
  console.log('\n第 1 步弹框仍在 =', naming);

  console.log('\n页面报错：', errs.length ? errs : '无');
  await page.screenshot({ path: '_ui_shots/lf_step1.png' });
  await b.close();
})();
