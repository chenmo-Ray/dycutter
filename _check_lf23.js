/* 第 2、3 步验证：不为下载耗 3 分钟，直接造一个「跑完了」的状态喂进去
   ① 第 3 步弹框是不是「起名保存」，有没有名称输入框
   ② 点保存后，风格库是否真的多出一张卡（走 /api/style/save 真写盘）
   ③ 反拆那一版是否多一个「谁的片子」输入框 */
const { chromium } = require('playwright-core');
const CHROME = 'C:/Users/Administrator/AppData/Local/ms-playwright/chromium-1255/chrome-win64/chrome.exe';
const WORK = 'D:/WorkBuddy工作空间/AI个人知识库/快速变现方式/02_工具/dycutter/_tasks/task_20261124_001149/_ref/test_distill';

(async () => {
  const b = await chromium.launch({ executablePath: CHROME, headless: true });
  const page = await b.newPage({ viewport: { width: 1560, height: 940 } });
  const errs = [];
  page.on('pageerror', (e) => errs.push(e.message.slice(0, 170)));
  await page.goto('http://127.0.0.1:5190/', { waitUntil: 'networkidle' });
  await page.waitForTimeout(1000);

  const before = await (await fetch('http://127.0.0.1:5190/api/styles')).json();
  const nBefore = (before.items || []).filter((x) => !x.merged_into).length;

  // 造状态：蒸馏跑完了，产物在工作目录里
  const info = await page.evaluate((work) => {
    window.__dj.lfSet({
      kind: 'distill',
      link: 'https://v.douyin.com/test/',
      res: { state: 'done', result: { ok: true, kind: 'copy', workdir: work,
             frames: [], detail: { copy: { chars: 1180, headings: 5,
               preview: '## 一、这个片子靠什么抓人\n- 开头三秒先抛一个反常识结论。\n  证据：「你越努力存钱，越存不下钱。」' } } } },
    });
    window.__dj.lfNaming(window.__dj.lfGet().res.result);
    const body = document.getElementById('modalBody');
    return {
      title: document.getElementById('modalTitle').textContent,
      ok: document.getElementById('modalOk').textContent,
      inputs: [...body.querySelectorAll('input,textarea')].map((x) => x.id),
      stat: (body.querySelector('.lfStat') || {}).textContent || '',
      hasPrev: !!body.querySelector('.lfPrev'),
    };
  }, WORK);
  console.log('\n[第 3 步 · 蒸馏]');
  console.log('  标题：', info.title, '| 按钮：', info.ok);
  console.log('  输入框：', JSON.stringify(info.inputs));
  console.log('  产物摘要：', (info.stat || '').trim(), '| 有预览 =', info.hasPrev);

  // 填名字 → 保存
  await page.evaluate(() => {
    document.getElementById('lfName').value = '_测试·存钱反常识';
    document.getElementById('lfDesc').value = '自动化测试写的一条，验完可删';
  });
  await page.evaluate(() => window.__dj.lfSave());
  await page.waitForTimeout(1600);

  const after = await (await fetch('http://127.0.0.1:5190/api/styles')).json();
  const cards = (after.items || []).filter((x) => !x.merged_into);
  const hit = cards.find((x) => x.name === '_测试·存钱反常识');
  console.log('\n[保存结果]');
  console.log('  风格卡数：', nBefore, '→', cards.length);
  console.log('  新卡：', hit ? `${hit.name}｜codes=${(hit.codes||[]).length}｜mounted=${hit.mounted}` : '（没找到）');
  const modalOn = await page.evaluate(() => document.getElementById('modal').classList.contains('on'));
  console.log('  保存后弹框已关 =', !modalOn);

  // 反拆版：确认多一个「谁的片子」
  const rev = await page.evaluate(() => {
    window.__dj.lfSet({ kind: 'reverse', res: { state: 'done', result: {
      ok: true, kind: 'visual', workdir: 'x', frames: [],
      detail: { visual: { components: 7, summary: '深蓝冷调 + 大字数字',
                          names: ['上浮淡入', '数字弹跳', '底部字幕条'] } } } } });
    window.__dj.lfNaming(window.__dj.lfGet().res.result);
    const body = document.getElementById('modalBody');
    return { title: document.getElementById('modalTitle').textContent,
             inputs: [...body.querySelectorAll('input')].map((x) => x.id) };
  });
  console.log('\n[第 3 步 · 反拆]');
  console.log('  标题：', rev.title);
  console.log('  输入框：', JSON.stringify(rev.inputs), '（多了 lfAuthor = 谁的片子）');

  await page.screenshot({ path: '_ui_shots/lf_step3.png' });
  console.log('\n页面报错：', errs.length ? errs : '无');
  await b.close();
})();
