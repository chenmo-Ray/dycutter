// 2026-11-24 验证：零件真的画出画面了吗（同构页面，逐帧比对「选 vs 不选」）
//
// 做法：直接拼一个和 design/render.py 同构的 film 页面（同一份 scene.js / film.js），
// 每个零件单独一组对照：A=parts 不填，B=选上该零件。
// 在固定时刻调 __seek(t) 后取设计层 DOM 的可视特征，只要明显不同就算接上了。
const { chromium } = require('playwright-core');
const fs = require('fs');
const os = require('os');
const path = require('path');

const WEB = path.resolve(__dirname, 'workbench/web').replace(/\\/g, '/');

function page(segs, total) {
  return `<!DOCTYPE html><html><head><meta charset="utf-8">
<link rel="stylesheet" href="file:///${WEB}/app.css">
<style>body{margin:0;background:#111}</style></head>
<body><div id="stage"><div id="design"></div><div id="hud"></div><div id="subs"></div></div>
<script>window.__SEGS__=${JSON.stringify(segs)};window.__TOTAL__=${total};window.__LAYER__="under";</script>
<script src="file:///${WEB}/scene.js"></script>
<script src="file:///${WEB}/film.js"></script>
</body></html>`;
}

const HOUR_MS = 3600000;

(async () => {
  const browser = await chromium.launch({
    executablePath: 'C:/Users/Administrator/AppData/Local/ms-playwright/chromium-1255/chrome-win64/chrome.exe',
    headless: true,
    args: ['--allow-file-access-from-files', '--hide-scrollbars'],
  });
  const tmp = path.join(os.tmpdir(), 'filmcmp');
  fs.mkdirSync(tmp, { recursive: true });

  const seg = (extra) => Object.assign({
    i: 1, cut_in: 0, cut_out: 2, role: 'hook', shot: 'talking', form: 'full',
    parts: [], text: '测试', headline: '42%', kicker: 'k', accent: 'a',
  }, extra);

  // 每个用例：[名字, 该段选哪些零件, 取什么特征, 几个时刻]
  const CASES = [
    ['mt_enter_scale', ['mt_enter_scale'], 'h1Tr', [0.2]],
    ['mt_highlight_line', ['mt_highlight_line'], 'lineTr', [0.1, 1.0]],
    ['mt_number_roll', ['mt_number_roll'], 'numTxt', [0.1, 0.9]],
    ['mt_ly_accent_bar', ['ly_accent_bar'], 'barW', [0.5]],
    ['mt_transition_wipe', ['mt_transition_wipe'], 'wipeOp', [0.05, 0.3]],
    ['ly_portrait_pip', ['ly_portrait_pip'], 'txtBox', [0.5]],
  ];

  const probe = async (file, times, key) => {
    const pg = await browser.newPage({ viewport: { width: 1920, height: 1080 } });
    const errs = [];
    pg.on('pageerror', (e) => errs.push(e.message.slice(0, 160)));
    await pg.goto('file:///' + file.replace(/\\/g, '/'));
    await pg.waitForFunction(() => window.__READY__ === true, { timeout: 20000 });
    const vals = [];
    for (const t of times) {
      vals.push(await pg.evaluate(([tt, k]) => {
        window.__seek(tt);
        const d = document.getElementById('design');
        const on = d.querySelector('.scene.on');
        const v = {
          nodes: on ? on.querySelectorAll('*').length : 0,
          wipeOp: (d.querySelector('.fxWipe') || { style: {} }).style.opacity || '',
          lineTr: (d.querySelector('.fxLine') || { style: {} }).style.transform || '',
          // fxBar 的宽高写在 app.css 里，读 getBoundingClientRect 才是真尺寸
          barW: on && on.querySelector('.fxBar')
            ? String(Math.round(on.querySelector('.fxBar').getBoundingClientRect().width))
            : '',
          numTxt: (d.querySelector('[data-count]') || {}).textContent || '',
          h1Tr: (on && on.querySelector('.h1') ? on.querySelector('.h1').style.transform : ''),
          // 版式变化看文字容器的内联定位：pip 把 top 从 448 改成 96
          txtBox: on && on.querySelector('.txt')
            ? `${on.querySelector('.txt').style.top}`
            : '',
        };
        return v[k];
      }, [t, key]));
    }
    await pg.close();
    return { vals, errs };
  };

  let fails = 0;
  for (const [name, parts, key, times] of CASES) {
    const fa = path.join(tmp, 'a_' + name + '.html');
    const fb = path.join(tmp, 'b_' + name + '.html');
    fs.writeFileSync(fa, page([seg()], 2));
    fs.writeFileSync(fb, page([seg({ parts })], 2));
    const a = await probe(fa, times, key);
    const b = await probe(fb, times, key);
    const diff = JSON.stringify(a.vals) !== JSON.stringify(b.vals);
    if (!diff) fails++;
    console.log(`${diff ? '✓' : '✗'} ${name.padEnd(20)} ${key}`);
    console.log(`    不选: ${JSON.stringify(a.vals)}`);
    console.log(`    选上: ${JSON.stringify(b.vals)}`);
    if (a.errs.length || b.errs.length) {
      console.log('    报错:', (a.errs.concat(b.errs)).slice(0, 2));
      fails++;
    }
  }

  console.log(`\n结果：${CASES.length - fails}/${CASES.length} 个零件产生了可观测的画布差异`);
  await browser.close();
})();
