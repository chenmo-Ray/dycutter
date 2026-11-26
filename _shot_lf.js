const { chromium } = require("playwright-core");
(async () => {
  const b = await chromium.launch({ executablePath: "C:/Users/Administrator/AppData/Local/ms-playwright/chromium-1255/chrome-win64/chrome.exe", headless: true });
  const p = await b.newPage({ viewport: { width: 1600, height: 1000 }, deviceScaleFactor: 2 });
  const errs = []; p.on("pageerror", e => errs.push(e.message));
  await p.goto("http://127.0.0.1:7878/", { waitUntil: "networkidle" });
  await p.evaluate(() => localStorage.setItem("luojian.theme", "light"));
  await p.reload({ waitUntil: "networkidle" });
  await p.waitForTimeout(600);
  const items = await p.$$(".rtItem");
  for (const it of items) { if ((await it.innerText()).includes("手机摄影")) { await it.click(); break; } }
  await p.waitForTimeout(1200);
  await p.click('.railBtn[data-panel="library"]');
  await p.waitForTimeout(1200);
  await p.click("#btnDoReverse");
  await p.waitForTimeout(600);
  await p.screenshot({ path: "_ui_shots/lf_step1.png" });
  console.log("modal:", await p.evaluate(() => document.getElementById("modalTitle").textContent));
  console.log("hasFileInput:", await p.evaluate(() => !!document.getElementById("lfFile")));
  console.log("pickText:", await p.evaluate(() => (document.getElementById("lfPickLb") || {}).innerText));
  console.log("ERR:", errs.length ? errs : "none");
  await b.close();
})();
