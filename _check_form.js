/* 验证「学版式」落地：画面台是否真的按 form_*.json 画，库卡数字对不对 */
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
  await p.waitForTimeout(700);

  const items = await p.$$(".rtItem");
  let hit = null;
  for (const it of items) {
    const t = await it.innerText();
    if (t.includes("手机摄影")) { hit = it; break; }
  }
  await (hit || items[0]).click();
  await p.waitForTimeout(1800);

  // 产物面板默认是开的（盖在第 2 格），先收起来才看得见画面台
  const pb = await p.$$(".tmPTabs .tmPTab");
  if (pb.length) { await p.click("#btnTmProducts"); await p.waitForTimeout(400); }
  await p.mouse.move(1500, 980);
  await p.waitForTimeout(300);
  await p.screenshot({ path: "_ui_shots/lj_form.png" });

  // 点第 3 句，确认画面跟着换
  const beats = await p.$$(".ljBeat");
  if (beats[2]) { await beats[2].click(); await p.waitForTimeout(500); }
  await p.screenshot({ path: "_ui_shots/lj_form3.png" });

  const probe = await p.evaluate(() => {
    const g = (id) => document.getElementById(id);
    const box = (id) => { const e = g(id); if (!e) return null; const b = e.getBoundingClientRect(); return [Math.round(b.left), Math.round(b.width), Math.round(b.height)]; };
    const cs = (id, k) => { const e = g(id); return e ? getComputedStyle(e)[k] : null; };
    return {
      frameBox: box("ljFormFrame"),
      titleLeft: box("ljFTitle"),
      titleSize: cs("ljFTitle", "fontSize"),
      titleColor: cs("ljFTitle", "color"),
      frameBg: cs("ljFormFrame", "backgroundColor"),
      stageMeta: (g("ljStageTitle") || {}).textContent + " / " + (g("ljStageMeta") || {}).textContent,
      chips: Array.from(document.querySelectorAll(".ljChip")).map((x) => x.textContent.trim()),
      cands: Array.from(document.querySelectorAll(".ljCand")).map((x) => x.textContent.trim()),
      lib: ["ljLibParts", "ljLibForms", "ljLibRules"].map((i) => (g(i) || {}).textContent).join("/"),
      libBtn: (g("ljLibGo") || {}).textContent,
      theme: document.documentElement.dataset.theme,
    };
  });
  console.log(JSON.stringify(probe, null, 1));

  // 换一个画面：切到中性占位再切回来
  await p.click("#ljSwap");
  await p.waitForTimeout(400);
  const afterSwap = await p.evaluate(() => ({
    hasForm: !!document.getElementById("ljFormFrame"),
    meta: (document.getElementById("ljStageMeta") || {}).textContent,
  }));
  console.log("SWAP:", JSON.stringify(afterSwap));
  await p.screenshot({ path: "_ui_shots/lj_swap.png" });

  console.log("ERRORS:", errs.length ? errs : "none");
  await b.close();
})();
