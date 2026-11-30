#!/usr/bin/env node
/* snap_logo.js — 页面截图（fetch_media 降级链第 2 级：下载不了就截图）。
 * 用法: node snap_logo.js <url> <out.png> [--selector css] [--wait ms] [--w n] [--h n]
 * 复用 gen_part_thumbs.js 同款 playwright chromium，不新装依赖。 */
const path = require('path');
const fs = require('fs');

function resolvePlaywright() {
  const cands = [
    'playwright-core',
    'playwright',
    path.join(__dirname, '..', 'node_modules', 'playwright-core'),
    path.join(__dirname, '..', 'node_modules', 'playwright'),
  ];
  for (const c of cands) { try { return require(c); } catch (e) {} }
  throw new Error('找不到 playwright-core（gen_part_thumbs 同款）');
}

(async () => {
  const args = process.argv.slice(2);
  const [url, out] = args.filter((a) => !a.startsWith('--'));
  const getOpt = (k, d) => {
    const i = args.indexOf('--' + k);
    return i >= 0 ? args[i + 1] : d;
  };
  const selector = getOpt('selector', '');
  const wait = parseInt(getOpt('wait', '2500'), 10);
  const vw = parseInt(getOpt('w', '1280'), 10);
  const vh = parseInt(getOpt('h', '800'), 10);
  if (!url || !out) { console.error('用法: node snap_logo.js <url> <out.png> [--selector css]'); process.exit(1); }

  const { chromium } = resolvePlaywright();
  const exe = 'C:/Users/Administrator/AppData/Local/ms-playwright/chromium-1255/chrome-win64/chrome.exe';
  const browser = await chromium.launch({
    executablePath: fs.existsSync(exe) ? exe : undefined, headless: true,
  });
  try {
    const page = await browser.newPage({ viewport: { width: vw, height: vh } });
    await page.goto(url, { waitUntil: 'domcontentloaded', timeout: 30000 });
    await page.waitForTimeout(wait);
    if (selector) {
      const el = await page.$(selector);
      if (!el) { console.error('selector 没找到: ' + selector); process.exit(2); }
      await el.screenshot({ path: out });
    } else {
      await page.screenshot({ path: out });
    }
    console.log('SNAPPED ' + out);
  } finally { await browser.close(); }
})();
