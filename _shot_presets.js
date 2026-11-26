/* 验三套风格预设在画面台的真渲染：截图 + 读出计算样式，防止"看起来像" */
const { chromium } = require("playwright-core");

(async () => {
  const tag = process.argv[2] || "preset";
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
  await p.waitForTimeout(500);

  // 切到有稿子的那条（切换后会重新拉 /api/project）
  const items = await p.$$(".rtItem");
  let hit = null;
  for (const it of items) {
    const t = await it.innerText();
    if (t.includes("手机摄影")) { hit = it; break; }
  }
  if (hit) { await hit.click(); await p.waitForTimeout(2200); }

  // 产物面板是压在画面台上的覆盖层（会挡住截图），先收起来
  await p.evaluate(() => {
    const el = document.getElementById("tmProducts");
    if (el) el.classList.add("closed");
  });
  await p.waitForTimeout(400);

  await p.waitForTimeout(600);
  const probe = await p.evaluate(() => {
    const q = (s) => document.querySelector(s);
    const box = (e) => { if (!e) return null; const b = e.getBoundingClientRect(); return [Math.round(b.x), Math.round(b.y), Math.round(b.width), Math.round(b.height)]; };
    const fr = q("#ljFormFrame"), ti = q("#ljFTitle"), sb = q("#ljFSub"), cap = q("#ljFCap");
    const cs = (e) => (e ? getComputedStyle(e) : null);
    return {
      frame: box(fr),
      bg: cs(fr) ? cs(fr).backgroundColor : null,
      title: ti ? { text: ti.textContent.slice(0, 14), size: cs(ti).fontSize, color: cs(ti).color, weight: cs(ti).fontWeight, ls: cs(ti).letterSpacing, box: box(ti) } : null,
      sub: sb ? { size: cs(sb).fontSize, color: cs(sb).color } : null,
      cap: cap ? { size: cs(cap).fontSize, color: cs(cap).color, bg: cs(cap).backgroundColor, box: box(cap) } : null,
      decor: Array.from(document.querySelectorAll(".ljFDecor")).map((e) => ({ bg: getComputedStyle(e).backgroundColor, box: box(e) })),
      tag: (q(".ljFTag") || {}).textContent,
      stage: box(q("#ljStage")),
    };
  });
  console.log(JSON.stringify({ tag, errs, probe }, null, 1));
  const st = await p.$("#ljStage");
  if (st) await st.screenshot({ path: `_ui_shots/preset_${tag}.png` });
  await b.close();
})();
