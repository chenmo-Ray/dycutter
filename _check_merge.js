/* 验证「按博主归拢」的提示是否真的说到位
   三种情形各造一次假结果，喂给页面里的 afterReverse，
   看 toast 文案、是否有「去看看」、点了会不会跳到剪辑风格库。 */
const { chromium } = require('playwright-core');

const CHROME = 'C:/Users/Administrator/AppData/Local/ms-playwright/chromium-1255/chrome-win64/chrome.exe';

(async () => {
  const b = await chromium.launch({ executablePath: CHROME, headless: true });
  const page = await b.newPage({ viewport: { width: 1560, height: 940 } });
  const errs = [];
  page.on('pageerror', (e) => errs.push(e.message.slice(0, 160)));
  await page.goto('http://127.0.0.1:5190/', { waitUntil: 'networkidle' });
  await page.waitForTimeout(900);

  const cases = [
    {
      label: '① 这次新建了模版（合了 3 条）',
      res: { author: '某财经博主', merged: 3,
             style: { name: '某财经博主风格模版', videos: ['t1', 't2', 't3'] } },
    },
    {
      label: '② 往已有模版追加（第 4 条）',
      res: { author: '某财经博主', merged: 1,
             style: { name: '某财经博主风格模版', videos: ['t1', 't2', 't3', 't4'] } },
    },
    {
      label: '③ 还在攒（累计 2 条，差 1 条）',
      res: { author: '生活博主', merged: 0,
             style: { name: '生活 vlog 风格', author_n: 2, videos: ['t9'] } },
    },
    {
      label: '④ 没博主名（不该归拢，也不该抢提示）',
      res: { author: '', merged: 0, style: { name: '无名风格', videos: [] } },
    },
  ];

  for (const c of cases) {
    const out = await page.evaluate((res) => {
      const taken = window.__dj.afterReverse(res);
      const t = document.getElementById('toast');
      return { taken, text: t.textContent.trim(), cls: t.className,
               hasAct: !!t.querySelector('.toastAct') };
    }, c.res);
    console.log(c.label);
    console.log('   afterReverse 接管 =', out.taken,
                '| 有按钮 =', out.hasAct,
                '| class =', JSON.stringify(out.cls));
    console.log('   文案：', out.text);
    await page.waitForTimeout(150);
  }

  // 点「去看看 →」应跳到 规则·库 的 剪辑风格库 标签
  await page.evaluate(() => window.__dj.afterReverse({
    author: '某财经博主', merged: 3,
    style: { name: '某财经博主风格模版', videos: ['a', 'b', 'c'] },
  }));
  await page.waitForTimeout(200);
  await page.locator('#toast .toastAct').click();
  await page.waitForTimeout(1200);
  const nav = await page.evaluate(() => ({
    libOn: !!document.querySelector('#p-library.on') || (document.getElementById('p-library') || {}).className,
    styleTabOn: (() => {
      const t = document.querySelector('#libSwitch .libTab[data-lib="style"]');
      return t ? t.classList.contains('on') : 'no-tab';
    })(),
    stylePaneVisible: (() => {
      const p = document.getElementById('libStylePane');
      return p ? p.style.display !== 'none' : 'no-pane';
    })(),
  }));
  console.log('\n点「去看看 →」之后：', JSON.stringify(nav));
  await page.screenshot({ path: '_ui_shots/h4_toast.png' });

  console.log('\n页面报错：', errs.length ? errs : '无');
  await b.close();
})();
