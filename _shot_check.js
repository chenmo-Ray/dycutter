const {chromium} = require('playwright-core');

const EXE = 'C:/Users/Administrator/AppData/Local/ms-playwright/chromium-1255/chrome-win64/chrome.exe';
const BASE = 'http://127.0.0.1:5190';
const OUT = 'D:/WorkBuddy工作空间/AI个人知识库/快速变现方式/02_工具/dycutter/_ui_shots';

(async () => {
  const b = await chromium.launch({executablePath: EXE, headless: true});
  const pg = await b.newPage({viewport: {width: 1560, height: 940}});
  const errs = [];
  pg.on('console', (m) => { if (m.type() === 'error') errs.push(m.text()); });
  pg.on('pageerror', (e) => errs.push('PAGEERROR: ' + e.message));

  await pg.goto(BASE, {waitUntil: 'networkidle'});
  await pg.waitForTimeout(2500);

  // ① 模型渠道页 —— 抽屉默认收起，必须先点开底部「配置」
  await pg.click('#btnCfgDrawer');
  await pg.waitForTimeout(600);
  await pg.click('button.cfgItem[data-panel="models"]');
  await pg.waitForTimeout(1800);
  await pg.screenshot({path: OUT + '/n1_channels.png'});
  const chCount = await pg.evaluate(() => document.querySelectorAll('#chGrid .chCard').length);
  const stCount = await pg.evaluate(() => document.querySelectorAll('#modelTable .stRow').length);
  console.log('渠道卡片:', chCount, '| 阶段行:', stCount);

  // ② 规则库 -> 模板库
  await pg.click('.railBtn[data-panel="library"]');
  await pg.waitForTimeout(900);
  await pg.click('#libSwitch .libTab[data-lib="tpl"]');
  await pg.waitForTimeout(1800);
  await pg.screenshot({path: OUT + '/n2_templates.png'});
  const tplCount = await pg.evaluate(() => document.querySelectorAll('#tplList .tplCard').length);
  console.log('模板卡片:', tplCount);

  // 点第一个模板看文件列表
  await pg.click('#tplList .tplCard');
  await pg.waitForTimeout(1200);
  const fileRows = await pg.evaluate(() => document.querySelectorAll('#tplView .tplFileRow').length);
  console.log('文件行:', fileRows);
  await pg.screenshot({path: OUT + '/n3_tpl_files.png'});

  // 点第一个文件看全文
  if (fileRows > 0) {
    await pg.click('#tplView .tplFileRow');
    await pg.waitForTimeout(1200);
    const codeLen = await pg.evaluate(() => {
      const p = document.querySelector('#tplView pre.tplCode');
      return p ? p.textContent.length : 0;
    });
    console.log('源码字数:', codeLen);
    await pg.screenshot({path: OUT + '/n4_tpl_code.png'});
  }

  // ③ 能力面板
  await pg.click('#btnCfgDrawer');
  await pg.waitForTimeout(500);
  await pg.click('button.cfgItem[data-panel="caps"]');
  await pg.waitForTimeout(1500);
  await pg.screenshot({path: OUT + '/n5_caps.png'});
  const skillN = await pg.evaluate(() => document.querySelectorAll('#capList .capRow').length);
  console.log('能力条目:', skillN);

  console.log('=== 报错 ===');
  console.log(errs.length ? errs.slice(0, 12).join('\n') : '无报错');
  await b.close();
})();
