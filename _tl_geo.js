const { chromium } = require("playwright-core");
(async () => {
  const b = await chromium.launch({
    executablePath: "C:/Users/Administrator/AppData/Local/ms-playwright/chromium-1255/chrome-win64/chrome.exe",
    headless: true,
  });
  const p = await b.newPage({ viewport: { width: 1680, height: 1000 }, deviceScaleFactor: 2 });
  await p.goto("http://127.0.0.1:7878/editor?task=task_20261125_154747", { waitUntil: "networkidle" });
  await p.waitForTimeout(1200);
  const el = await p.$("#timeline");
  await el.screenshot({ path: "_ui_shots/tl_only.png" });
  const geo = await p.evaluate(() => {
    const g = (s) => { const e = document.querySelector(s); if (!e) return null; const r = e.getBoundingClientRect(); return { x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.width), h: Math.round(r.height) }; };
    const sc = document.querySelector("#tlScroll");
    return {
      timeline: g("#timeline"), bar: g("#tlBar"), scroll: g("#tlScroll"), inner: g("#tlInner"),
      chap: g("#chapTrack"), ruler: g("#ruler"), tracks: g("#tracks"),
      seg: g("#segTrack"), sub: g("#subTrack"), aud: g("#audioTrack"), labels: g("#trackLabels"),
      scrollH: sc.scrollHeight, clientH: sc.clientHeight,
      overflowX: sc.scrollWidth - sc.clientWidth,
    };
  });
  console.log(JSON.stringify(geo, null, 1));
  await b.close();
})();
