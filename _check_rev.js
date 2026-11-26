const { chromium } = require('playwright-core');
(async () => {
  const b = await chromium.launch({ executablePath: 'C:/Users/Administrator/AppData/Local/ms-playwright/chromium-1255/chrome-win64/chrome.exe', headless: true });
  const p = await b.newPage({ viewport: { width: 1560, height: 940 } });
  const errs = []; p.on('pageerror', e => errs.push(e.message.slice(0,150)));
  await p.goto('http://127.0.0.1:5190/', { waitUntil: 'networkidle' });
  await p.waitForTimeout(1000);
  await p.evaluate(() => { const b=document.querySelector('.railBtn[data-panel="library"]'); if(b) b.click(); });
  await p.waitForTimeout(1500);
  await p.evaluate(() => { const t=document.querySelector('#libSwitch .libTab[data-lib="style"]'); if(t) t.click(); });
  await p.waitForTimeout(1200);
  // 点「反拆视觉」→ 应弹博主输入框
  await p.evaluate(() => { const b=document.getElementById('btnDoReverse'); if(b) b.click(); });
  await p.waitForTimeout(600);
  const d = await p.evaluate(() => {
    const m = document.getElementById('modal');
    const inp = document.getElementById('revAuthor');
    return { modalOn: m ? m.classList.contains('on') : false,
             title: (document.getElementById('modalTitle')||{}).textContent || '',
             hasInput: !!inp, okLabel: (document.getElementById('modalOk')||{}).textContent || '',
             hint: (document.getElementById('modalBody')||{}).innerText.slice(0,80).replace(/\n/g,' ') };
  });
  console.log(JSON.stringify(d, null, 1));
  await p.screenshot({ path: '_ui_shots/h3_reverse_modal.png' });
  console.log('errs:', errs);
  await b.close();
})();
