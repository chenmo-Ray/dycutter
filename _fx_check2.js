const { chromium } = require("playwright-core");

(async () => {
  const b = await chromium.launch({ executablePath: "C:/Users/Administrator/AppData/Local/ms-playwright/chromium-1255/chrome-win64/chrome.exe", headless: true });
  const p = await b.newPage({ viewport: { width: 1600, height: 1000 } });
  const errs = []; p.on("pageerror", e => errs.push(e.message));
  p.on("console", m => { if (m.type() === "error") errs.push("console:" + m.text()); });

  const url = "http://127.0.0.1:7878/editor?task=" + (process.env.TASK || "_fixtest");
  await p.goto(url, { waitUntil: "networkidle" });
  await p.waitForTimeout(1400);

  // ① 记一条
  await p.click("#btnAnnot");
  const box = await p.evaluate(() => { const r = document.querySelector(".scene.on .h1").getBoundingClientRect(); return { x: r.left, y: r.top, w: r.width, h: r.height }; });
  await p.mouse.move(box.x - 6, box.y - 6);
  await p.mouse.down();
  await p.mouse.move(box.x + box.w + 8, box.y + box.h + 8, { steps: 6 });
  await p.mouse.up();
  await p.waitForTimeout(200);
  await p.evaluate(() => {
    [...document.querySelectorAll("#fxCard .chips em")].find(t => t.dataset.tag === "太大了").click();
    const k = document.querySelector("#fxK"); k.value = "0.86"; k.dispatchEvent(new Event("input"));
    document.querySelector("#fxNote").value = "这行字压到脸了，缩一点";
    document.querySelector("#fxNote").dispatchEvent(new Event("input"));
    document.querySelector('#fxCard [data-a="save"]').click();
  });
  await p.waitForTimeout(400);
  console.log("after save:", await p.evaluate(() => ({
    marks: window.__FX__.marks.length,
    btn: document.getElementById("btnAnnot").textContent,
    markDrawn: document.querySelectorAll(".fxMark").length,
    listMin: document.getElementById("fxList").classList.contains("min"),
  })));

  // ② 点标记 → 卡片回到那条（标签还在）
  await p.evaluate(() => document.querySelector(".fxMark").click());
  await p.waitForTimeout(300);
  console.log("reopen:", await p.evaluate(() => ({
    on: document.getElementById("fxCard").classList.contains("on"),
    tags: [...document.querySelectorAll("#fxCard .chips em.on")].map(e => e.dataset.tag),
    note: document.getElementById("fxNote").value,
    tuneShown: !!document.querySelector(".fxTune"),
  })));
  await p.keyboard.press("Escape");
  await p.waitForTimeout(150);
  console.log("after esc:", await p.evaluate(() => ({
    card: document.getElementById("fxCard").classList.contains("on"),
    mode: window.__FX__.on,
  })));

  // ③ 换段 → 标记不该跟过去
  const segCount = await p.evaluate(() => document.querySelectorAll("#segList .seg").length);
  await p.evaluate(() => document.querySelectorAll("#segList .seg")[2].click());
  await p.waitForTimeout(300);
  console.log("seg switch:", await p.evaluate(() => ({
    active: S.activeSeg, marksOnStage: document.querySelectorAll(".fxMark").length,
    listItems: document.querySelectorAll("#fxList .it[data-id]").length,
  })));
  await p.screenshot({ path: "_ui_shots/fx_other_seg.png" });

  // ④ 重开页面 → 还认得这条
  await p.reload({ waitUntil: "networkidle" });
  await p.waitForTimeout(1500);
  console.log("after reload:", await p.evaluate(() => ({
    marks: window.__FX__.marks.length,
    btn: document.getElementById("btnAnnot").textContent,
    listOn: document.getElementById("fxList").classList.contains("on"),
  })));

  // ⑤ 展开抽屉截图
  await p.evaluate(() => document.querySelector("#fxList .hd").click());
  await p.waitForTimeout(200);
  await p.screenshot({ path: "_ui_shots/fx_drawer.png" });

  // ⑥ 删掉
  await p.evaluate(() => document.querySelector("#fxList [data-rm]").click());
  await p.waitForTimeout(300);
  console.log("after delete:", await p.evaluate(() => ({
    marks: window.__FX__.marks.length, btn: document.getElementById("btnAnnot").textContent,
    listOn: document.getElementById("fxList").classList.contains("on"),
  })));

  console.log("ERR:", errs.length ? errs.slice(0, 5) : "none");
  await b.close();
})();
