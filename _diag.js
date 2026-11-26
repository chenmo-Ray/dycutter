const { chromium } = require('playwright-core');
(async () => {
  const b = await chromium.launch({ executablePath: 'C:/Users/Administrator/AppData/Local/ms-playwright/chromium-1255/chrome-win64/chrome.exe', headless: true });
  const p = await b.newPage({ viewport: { width: 1560, height: 940 } });
  const errs = []; p.on('pageerror', e => errs.push(e.message.slice(0,150)));
  await p.goto('http://127.0.0.1:5190/', { waitUntil: 'networkidle' });
  await p.waitForTimeout(800);
  const navs = await p.evaluate(() => [...document.querySelectorAll('.sideNav button')].map(b => b.textContent.trim().replace(/\s+/g,' ').slice(0,12)));
  console.log('导航按钮:', navs);
  await p.evaluate(() => { const b=[...document.querySelectorAll('.sideNav button')].find(x=>x.textContent.includes('规则')); if(b) b.click(); });
  await p.waitForTimeout(2500);
  const d = await p.evaluate(() => {
    const sp = document.getElementById('libStylePane');
    const sl = document.getElementById('styleList');
    const tabs = [...document.querySelectorAll('#libSwitch .libTab')].map(b => b.dataset.lib + ':' + b.classList.contains('on'));
    return { spDisplay: sp ? sp.style.display : 'no-pane', slLen: sl ? sl.innerHTML.length : -1,
             slText: sl ? sl.innerText.slice(0,120) : '', tabs,
             styleCards: document.querySelectorAll('.styleCard').length };
  });
  console.log(JSON.stringify(d, null, 1));
  console.log('errs:', errs);
  await b.close();
})();
