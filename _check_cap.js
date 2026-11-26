/* 验证字幕逐块高亮：不同时刻截图 + 打当前高亮块 */
const { chromium } = require("playwright-core");
const path = require("path");

(async () => {
  const b = await chromium.launch({
    executablePath: "C:/Users/Administrator/AppData/Local/ms-playwright/chromium-1255/chrome-win64/chrome.exe",
    headless: true,
  });
  const p = await b.newPage({ viewport: { width: 1920, height: 1080 } });
  const errs = [];
  p.on("pageerror", (e) => errs.push(e.message));

  const fp = path.resolve("_t/formtest/_film.html").replace(/\\/g, "/");
  await p.goto("file:///" + fp, { waitUntil: "load" });
  await p.waitForFunction("window.__READY__ === true", { timeout: 20000 }).catch(() => {});

  const info = await p.evaluate(() => ({
    ready: window.__READY__ === true,
    segs: (window.__SEGS__ || []).length,
    ranges: (window.__motionRanges ? window.__motionRanges() : []).length,
    tw: document.querySelectorAll("#subs .tw").length,
  }));
  console.log("页面状态:", JSON.stringify(info));

  for (const t of [0.35, 0.9, 1.6, 2.5]) {
    const st = await p.evaluate((tt) => {
      window.__seek(tt);
      const on = [...document.querySelectorAll("#subs .tw.on")].map((n) => n.textContent.trim());
      const all = [...document.querySelectorAll("#subs .ln")].map((n) => n.textContent.trim());
      const bg = document.querySelector("#subs .tw.on .twb");
      const cs = bg ? getComputedStyle(bg) : null;
      return { on, lines: all, bgOpacity: cs && cs.opacity, bgColor: cs && cs.backgroundColor };
    }, t);
    console.log(`t=${t}s  高亮=[${st.on.join(" | ")}]  整句=${st.lines.join(" / ")}  底色=${st.bgColor}@${st.bgOpacity}`);

    const el = await p.$("#subs .sub");
    if (el) await el.screenshot({ path: `_ui_shots/cap_${String(t).replace(".", "_")}.png` });
  }

  console.log("JS 报错:", errs.length ? errs : "无");
  await b.close();
})();
