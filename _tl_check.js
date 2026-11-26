const { chromium } = require("playwright-core");
(async () => {
  const b = await chromium.launch({
    executablePath: "C:/Users/Administrator/AppData/Local/ms-playwright/chromium-1255/chrome-win64/chrome.exe",
    headless: true,
  });
  const p = await b.newPage({ viewport: { width: 1680, height: 1000 }, deviceScaleFactor: 2 });
  const errs = [];
  p.on("pageerror", (e) => errs.push("PAGEERROR " + e.message));
  p.on("console", (m) => { if (m.type() === "error") errs.push("CONSOLE " + m.text()); });

  await p.goto("http://127.0.0.1:7878/editor?task=task_20261125_154747", { waitUntil: "networkidle" });
  await p.waitForTimeout(1500);

  const before = await p.evaluate(() => ({
    clips: document.querySelectorAll("#segTrack .blk").length,
    subs: document.querySelectorAll("#subTrack .sb").length,
    bounds: TL.bounds.map((x) => +x.toFixed(2)),
    total: +S.proj.total.toFixed(2),
    ruler: [...document.querySelectorAll("#ruler span")].map((e) => e.textContent),
    innerW: Math.round(document.querySelector("#tlInner").getBoundingClientRect().width),
    barH: Math.round(document.querySelector("#tlBar").getBoundingClientRect().height),
    empty: document.querySelector("#tlEmpty").classList.contains("on"),
  }));

  // ① 拖第 1 段右端点 +50px，看切点是否跟着走、后面段是否整体前移
  const h = await p.$("#segTrack .blk[data-i='0'] .h.r");
  const box = await h.boundingBox();
  await p.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
  await p.mouse.down();
  await p.mouse.move(box.x + 50, box.y + box.height / 2, { steps: 12 });
  await p.mouse.up();
  await p.waitForTimeout(300);

  const afterTrim = await p.evaluate(() => ({
    bounds: TL.bounds.map((x) => +x.toFixed(2)),
    dirty: TL.dirty,
    segs: S.segs.length,
    contiguous: S.segs.every((s, i) => i === 0 || Math.abs(s.cut_in - S.segs[i - 1].cut_out) < 1e-6),
    dur0: +(S.segs[0].cut_out - S.segs[0].cut_in).toFixed(2),
  }));

  // ② 空格播放头定位后分割
  await p.evaluate(() => seek(S.segs[1].cut_in + 3));
  await p.keyboard.press("s");
  await p.waitForTimeout(300);
  const afterSplit = await p.evaluate(() => ({
    segs: S.segs.length,
    clips: document.querySelectorAll("#segTrack .blk").length,
    bounds: TL.bounds.map((x) => +x.toFixed(2)),
    texts: S.segs.map((s) => (s.text || "").length),
  }));

  // ③ 撤销
  await p.keyboard.press("Control+z");
  await p.waitForTimeout(300);
  const afterUndo = await p.evaluate(() => ({
    segs: S.segs.length,
    bounds: TL.bounds.map((x) => +x.toFixed(2)),
    clips: document.querySelectorAll("#segTrack .blk").length,
  }));

  // ④ 删除 + 撤销
  await p.keyboard.press("Delete");
  await p.waitForTimeout(250);
  const afterDel = await p.evaluate(() => ({
    segs: S.segs.length,
    total: +S.proj.total.toFixed(2),
    clips: document.querySelectorAll("#segTrack .blk").length,
  }));
  await p.keyboard.press("Control+z");
  await p.waitForTimeout(250);

  // ⑤ 缩放
  await p.evaluate(() => { TL.zoom = 4; const z = document.querySelector("#tlZoom"); z.value = "4"; tlApplyZoom(); });
  await p.waitForTimeout(300);
  const afterZoom = await p.evaluate(() => ({
    innerW: Math.round(document.querySelector("#tlInner").getBoundingClientRect().width),
    ruler: [...document.querySelectorAll("#ruler span")].length,
    clip0: Math.round(document.querySelector("#segTrack .blk").getBoundingClientRect().width),
  }));
  await p.screenshot({ path: "_ui_shots/tl_zoom4.png" });

  await p.evaluate(() => { TL.zoom = 1; document.querySelector("#tlZoom").value = "1"; tlApplyZoom(); });
  await p.waitForTimeout(400);
  await p.screenshot({ path: "_ui_shots/tl_v2.png", fullPage: false });

  console.log("BEFORE ", JSON.stringify(before));
  console.log("TRIM   ", JSON.stringify(afterTrim));
  console.log("SPLIT  ", JSON.stringify(afterSplit));
  console.log("UNDO   ", JSON.stringify(afterUndo));
  console.log("DELETE ", JSON.stringify(afterDel));
  console.log("ZOOM4  ", JSON.stringify(afterZoom));
  console.log("ERRORS ", errs.length ? errs : "none");
  await b.close();
})();
