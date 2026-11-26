const { chromium } = require("playwright-core");
(async () => {
  const b = await chromium.launch({ executablePath: "C:/Users/Administrator/AppData/Local/ms-playwright/chromium-1255/chrome-win64/chrome.exe", headless: true });
  const p = await b.newPage({ viewport: { width: 1600, height: 1000 } });
  await p.goto("http://127.0.0.1:7878/", { waitUntil: "networkidle" });
  await p.evaluate(() => localStorage.setItem("luojian.theme", "light"));
  await p.reload({ waitUntil: "networkidle" });
  await p.waitForTimeout(600);
  const items = await p.$$(".rtItem");
  for (const it of items) { if ((await it.innerText()).includes("手机摄影")) { await it.click(); break; } }
  await p.waitForTimeout(1500);
  const pb = await p.$$(".tmPTabs .tmPTab");
  if (pb.length) { await p.click("#btnTmProducts"); await p.waitForTimeout(300); }
  const info = await p.evaluate(() => {
    const t = document.getElementById("ljFTitle");
    const f = document.getElementById("ljFormFrame");
    if (!t) return { noTitle: true, html: (f || {}).outerHTML?.slice(0, 500) };
    const cs = getComputedStyle(t), ft = f.getBoundingClientRect(), bt = t.getBoundingClientRect();
    return {
      text: t.textContent.slice(0, 40), styleTop: t.style.top, styleLeft: t.style.left,
      fontSize: cs.fontSize, color: cs.color, opacity: cs.opacity, visibility: cs.visibility,
      zIndex: cs.zIndex, transform: cs.transform,
      frame: [ft.top, ft.height], title: [bt.top, bt.height, bt.width],
      overflow: cs.overflow, display: cs.display,
    };
  });
  console.log(JSON.stringify(info, null, 1));
  await b.close();
})();
