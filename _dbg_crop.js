const { chromium } = require("playwright-core");
(async () => {
  const b = await chromium.launch({ executablePath: "C:/Users/Administrator/AppData/Local/ms-playwright/chromium-1255/chrome-win64/chrome.exe", headless: true });
  const p = await b.newPage({ viewport: { width: 1600, height: 1000 }, deviceScaleFactor: 2 });
  await p.goto("http://127.0.0.1:7878/", { waitUntil: "networkidle" });
  await p.evaluate(() => localStorage.setItem("luojian.theme", "light"));
  await p.reload({ waitUntil: "networkidle" });
  await p.waitForTimeout(600);
  const items = await p.$$(".rtItem");
  for (const it of items) { if ((await it.innerText()).includes("手机摄影")) { await it.click(); break; } }
  await p.waitForTimeout(1500);
  const pb = await p.$$(".tmPTabs .tmPTab");
  if (pb.length) { await p.click("#btnTmProducts"); await p.waitForTimeout(300); }
  const el = await p.$("#ljFormFrame");
  await el.screenshot({ path: "_ui_shots/frame_only.png" });
  await b.close();
})();
