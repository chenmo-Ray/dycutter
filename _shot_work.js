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
  await p.waitForTimeout(600);

  // 进「手机摄影入门」那条（有 script.json 的真稿）
  const items = await p.$$(".rtItem");
  let hit = null;
  for (const it of items) {
    const t = await it.innerText();
    if (t.includes("手机摄影")) { hit = it; break; }
  }
  await (hit || items[0]).click();
  await p.waitForTimeout(1800);

  const pb = await p.$$(".tmPTabs .tmPTab");
  if (pb.length) { await p.click("#btnTmProducts"); await p.waitForTimeout(400); }
  await p.mouse.move(1100, 950);
  await p.waitForTimeout(200);
  await p.screenshot({ path: "_ui_shots/lj_work.png" });

  const probe = await p.evaluate(() => {
    const r = (sel) => { const e = document.querySelector(sel); if (!e) return null; const b = e.getBoundingClientRect(); return { w: Math.round(b.width), h: Math.round(b.height) }; };
    return {
      axis: r("#ljAxis"), stage: r("#ljStage"), chat: r(".tmChatHolder"),
      beats: document.querySelectorAll(".ljBeat").length,
      meta: (document.getElementById("ljAxisMeta") || {}).textContent,
      stageTitle: (document.getElementById("ljStageTitle") || {}).textContent,
      firstBeat: (document.querySelector(".ljBeat p") || {}).textContent,
      lib: ["ljLibParts", "ljLibForms", "ljLibRules"].map((i) => (document.getElementById(i) || {}).textContent).join("/"),
      libBtn: (document.getElementById("ljLibGo") || {}).textContent,
      theme: document.documentElement.dataset.theme,
      prodClosed: getComputedStyle(document.getElementById("tmProducts")).transform,
      chatVisible: (document.getElementById("chatInput") || { getBoundingClientRect: () => ({ width: 0 }) }).getBoundingClientRect().width,
    };
  });
  console.log(JSON.stringify(probe, null, 1));
  console.log("ERRORS:", errs.length ? errs : "none");
  await b.close();
})();
