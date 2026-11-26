/* engine/gen_thumbs.js —— 给零件库批量生成可视化预览图
 *
 * 用户的核心要求（2026-11-23 原话）：
 *   「组件库的核心是可视化……我们目前的都是代码描述和文字描述」
 * 所以这个脚本干的事很单纯：把每个零件在画布里真跑一遍，拍成 480×270 的 PNG。
 *
 * 为什么用 playwright-core 而不是手写 CDP WebSocket：
 *   Node 18 以后才自带 WebSocket，老版本没有；项目里已经装了 playwright-core
 *   （截图脚本 _shot_check.js 就在用），复用它最稳，不为这一个脚本引新依赖。
 *
 * 用法：
 *   node engine/gen_thumbs.js            # 只补缺的图
 *   node engine/gen_thumbs.js --force    # 全部重画
 */

const fs = require('fs');
const path = require('path');
const {chromium} = require('playwright-core');

const ROOT = path.resolve(__dirname, '..');
const WEB = path.join(ROOT, 'workbench', 'web');
const PARTS = path.join(ROOT, 'workbench', 'data', 'parts.json');
const OUT = path.join(ROOT, 'workbench', 'data', 'thumbnails');
const CHROME = process.env.CHROME_PATH ||
  'C:/Users/Administrator/AppData/Local/ms-playwright/chromium-1255/chrome-win64/chrome.exe';
const W = 480, H = 270;

const FORCE = process.argv.includes('--force');

(async () => {
  const data = JSON.parse(fs.readFileSync(PARTS, 'utf8'));
  const items = data.items || [];
  if (!items.length) { console.log('零件库是空的，没有可生成的预览'); return; }

  fs.mkdirSync(OUT, { recursive: true });

  // 只补缺的：已有图且不 --force 就跳过（生成一次就够，别每次开机重画）
  const todo = items.filter((p) => FORCE || !fs.existsSync(path.join(OUT, p.id + '.png')));
  if (!todo.length) {
    console.log(`全部 ${items.length} 个零件都已有预览图，跳过（要重画加 --force）`);
    return;
  }
  console.log(`要生成 ${todo.length} / ${items.length} 个零件的预览`);

  const browser = await chromium.launch({ executablePath: CHROME, headless: true });
  const page = await browser.newPage({
    viewport: { width: W, height: H },
    deviceScaleFactor: 2,          // 2 倍图，缩到卡片宽度时不会糊
  });
  const fileUrl = 'file:///' + path.join(WEB, 'component.html').replace(/\\/g, '/');

  let ok = 0, fail = 0;
  for (const p of todo) {
    try {
      // 先注入零件数据再导航：脚本在 load 时读 window.__PART__，
      // 顺序反了会读到上一个零件的残留。
      await page.addInitScript((part) => { window.__PART__ = part; },
        { id: p.id, kind: p.kind, name: p.name || '', desc: p.desc || '' });
      await page.goto(fileUrl, { waitUntil: 'load' });
      await page.waitForFunction('window.__READY__ === true', { timeout: 4000 });
      await page.waitForTimeout(120);   // 让动画落到 t=0.42 之后稳定一帧

      const file = path.join(OUT, p.id + '.png');
      await page.screenshot({ path: file, animations: 'disabled' });
      ok++;
      process.stdout.write(`  ${p.id} ok\n`);
    } catch (e) {
      fail++;
      process.stdout.write(`  ${p.id} 失败：${e.message}\n`);
    }
  }
  await browser.close();
  console.log(`\n生成完成：成功 ${ok}，失败 ${fail}，输出 ${OUT}`);
  if (fail) process.exitCode = 1;
})().catch((e) => { console.error('FAIL', e.message); process.exit(1); });
