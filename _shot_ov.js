const { chromium } = require("playwright-core");
(async () => {
  const b = await chromium.launch({
    executablePath: "C:/Users/Administrator/AppData/Local/ms-playwright/chromium-1255/chrome-win64/chrome.exe",
    headless: true,
  });
  const p = await b.newPage({ viewport: { width: 1600, height: 1000 }, deviceScaleFactor: 2 });
  const errs = [];
  p.on("pageerror", (e) => errs.push("PAGEERROR " + e.message));
  p.on("console", (m) => { if (m.type() === "error") errs.push("CONSOLE " + m.text()); });

  await p.goto("http://127.0.0.1:7878/", { waitUntil: "networkidle" });
  await p.evaluate(() => localStorage.setItem("luojian.theme", "light"));
  await p.reload({ waitUntil: "networkidle" });
  await p.waitForTimeout(800);
  await p.click('.railBtn[data-panel="overview"]');
  await p.waitForTimeout(1600);

  await p.screenshot({ path: "_ui_shots/ov_full.png", fullPage: true });
  await p.screenshot({ path: "_ui_shots/ov_top.png" });

  const probe = await p.evaluate(() => {
    const g = (id) => { const e = document.getElementById(id); return e ? (e.innerText || "").trim().slice(0, 80) : "(缺)"; };
    return {
      lede: g("ovLede"), tok: g("ovTok"), runs: g("ovRuns"), rate: g("ovRate"),
      views: g("ovViews"), pubs: g("ovPubs"), note: g("ovNote"),
      films: g("ovFilms"), models: g("ovModels"), collect: g("ovCollect"), leads: g("ovLeads"), dm: g("ovDm"), pubs2: g("ovPubs"), lib: g("ovLib"),
      noDup: document.querySelectorAll("#dashKpis").length,
    };
  });
  console.log(JSON.stringify(probe, null, 1));
  console.log("ERRORS:", errs.length ? errs : "none");
  await b.close();
})();
