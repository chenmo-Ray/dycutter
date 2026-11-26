const { chromium } = require("playwright-core");
(async () => {
  const b = await chromium.launch({
    executablePath: "C:/Users/Administrator/AppData/Local/ms-playwright/chromium-1255/chrome-win64/chrome.exe",
    headless: true,
  });
  const p = await b.newPage({ viewport: { width: 1600, height: 1000 }, deviceScaleFactor: 1 });
  const errs = [];
  p.on("pageerror", (e) => errs.push("PAGEERROR " + e.message));
  p.on("console", (m) => { if (m.type() === "error") errs.push("CONSOLE " + m.text()); });

  await p.goto("http://127.0.0.1:7878/", { waitUntil: "networkidle" });
  await p.evaluate(() => localStorage.setItem("luojian.theme", "light"));
  await p.reload({ waitUntil: "networkidle" });
  await p.waitForTimeout(600);

  const panels = ["overview", "material", "output", "library", "stats"];
  const report = {};
  for (const name of panels) {
    await p.click(`.railBtn[data-panel="${name}"]`);
    await p.waitForTimeout(1100);
    await p.mouse.move(1100, 960);
    // 用亮度粗判：浅色主题下整屏平均亮度应偏高，且不能大片纯黑
    const stat = await p.evaluate(() => {
      const el = document.querySelector("#content .panel.on");
      if (!el) return null;
      const b = el.getBoundingClientRect();
      return { w: Math.round(b.width), h: Math.round(b.height),
               txt: (el.innerText || "").slice(0, 60),
               bg: getComputedStyle(el).backgroundColor };
    });
    report[name] = stat;
    await p.screenshot({ path: `_ui_shots/light_${name}.png` });
  }

  // 回任务区，打开产物面板看是否盖住中栏
  const items = await p.$$(".rtItem");
  for (const it of items) if ((await it.innerText()).includes("手机摄影")) { await it.click(); break; }
  await p.waitForTimeout(1400);
  const open = await p.evaluate(() => {
    const pr = document.getElementById("tmProducts");
    return !pr.classList.contains("closed");
  });
  if (!open) { await p.click("#btnTmProducts"); await p.waitForTimeout(500); }
  report.productOverlay = await p.evaluate(() => {
    const pr = document.getElementById("tmProducts").getBoundingClientRect();
    const st = document.getElementById("ljStage").getBoundingClientRect();
    const ch = document.querySelector(".tmChatHolder").getBoundingClientRect();
    return { prod: [Math.round(pr.left), Math.round(pr.width)],
             stage: [Math.round(st.left), Math.round(st.width)],
             chatWidth: Math.round(ch.width) };
  });
  await p.screenshot({ path: "_ui_shots/light_products.png" });

  console.log(JSON.stringify(report, null, 1));
  console.log("ERRORS:", errs.length ? errs : "none");
  await b.close();
})();
