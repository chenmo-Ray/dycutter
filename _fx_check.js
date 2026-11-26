const { chromium } = require("playwright-core");
const TID = process.env.TASK || "_fixtest";

(async () => {
  const b = await chromium.launch({ executablePath: "C:/Users/Administrator/AppData/Local/ms-playwright/chromium-1255/chrome-win64/chrome.exe", headless: true });
  const p = await b.newPage({ viewport: { width: 1600, height: 1000 }, deviceScaleFactor: 2 });
  const errs = []; p.on("pageerror", e => errs.push(e.message));
  p.on("console", m => { if (m.type() === "error") errs.push("console:" + m.text()); });

  await p.goto(`http://127.0.0.1:7878/editor?task=${TID}`, { waitUntil: "networkidle" });
  await p.waitForTimeout(1500);
  console.log("segs:", await p.evaluate(() => document.querySelectorAll("#segList .seg").length));
  console.log("fxLayer:", await p.evaluate(() => !!document.getElementById("fxLayer")));

  await p.click("#btnAnnot");
  await p.waitForTimeout(200);

  // 找当前场景里的大字框，在它外面套一个稍大的框
  const box = await p.evaluate(() => {
    const el = document.querySelector(".scene.on .h1, .scene.on .h2");
    if (!el) return null;
    const r = el.getBoundingClientRect();
    return { x: r.left, y: r.top, w: r.width, h: r.height, text: el.innerText.slice(0, 30) };
  });
  console.log("headline box:", box);
  if (!box) { console.log("no headline"); await b.close(); return; }

  await p.mouse.move(box.x - 6, box.y - 6);
  await p.mouse.down();
  await p.mouse.move(box.x + box.w * 0.5, box.y + box.h * 0.5, { steps: 5 });
  await p.mouse.move(box.x + box.w + 8, box.y + box.h + 8, { steps: 5 });
  await p.mouse.up();
  await p.waitForTimeout(300);

  console.log("card on:", await p.evaluate(() => document.getElementById("fxCard").classList.contains("on")));
  console.log("hits:", await p.evaluate(() => document.querySelector("#fxCard .hits").innerText.replace(/\n/g, " | ")));
  console.log("card rect:", await p.evaluate(() => { const r = document.getElementById("fxCard").getBoundingClientRect(); return [Math.round(r.left), Math.round(r.top), Math.round(r.width), Math.round(r.height)]; }));
  console.log("in viewport:", await p.evaluate(() => { const r = document.getElementById("fxCard").getBoundingClientRect(); return r.left >= 0 && r.top >= 0 && r.right <= innerWidth && r.bottom <= innerHeight; }));

  // 点标签 + 拖滑杆
  await p.evaluate(() => {
    const tags = [...document.querySelectorAll("#fxCard .chips em")];
    const a = tags.find(t => t.dataset.tag === "太大了");
    const bb = tags.find(t => t.dataset.tag === "挡脸了");
    if (a) a.click(); if (bb) bb.click();
    const k = document.querySelector("#fxK");
    k.value = "0.82"; k.dispatchEvent(new Event("input"));
    const x = document.querySelector("#fxX");
    x.value = "40"; x.dispatchEvent(new Event("input"));
  });
  await p.waitForTimeout(200);
  console.log("tag on:", await p.evaluate(() => [...document.querySelectorAll("#fxCard .chips em.on")].map(e => e.dataset.tag)));
  console.log("tune applied:", await p.evaluate(() => {
    const el = document.querySelector(".fxTune");
    if (!el) return "none";
    const cs = getComputedStyle(el);
    return { scale: cs.scale, translate: cs.translate, cls: el.className };
  }));

  await p.screenshot({ path: "_ui_shots/fx_card.png" });

  // 存
  await p.evaluate(() => document.querySelector('#fxCard [data-a="save"]').click());
  await p.waitForTimeout(600);
  console.log("marks in list:", await p.evaluate(() => document.querySelectorAll("#fxList .it[data-id]").length));
  console.log("mark bad ...:", await p.evaluate(() => {
    const m = document.querySelector(".fxMark");
    if (!m) return "no mark";
    return [m.dataset.n, m.style.left, m.style.top, m.style.width, m.style.height, document.getElementById("fxLayer").classList.contains("on")];
  }));
  console.log("saved json:", await p.evaluate(async (tid) => {
    const r = await fetch("/api/fix?task=" + tid);
    const d = await r.json();
    return JSON.stringify(d.marks);
  }, TID));

  // 再记一条：点选字幕
  const sub = await p.evaluate(() => {
    const el = document.querySelector("#subs .sub");
    if (!el) return null;
    const r = el.getBoundingClientRect();
    return { x: r.left + r.width / 2, y: r.top + r.height / 2 };
  });
  if (sub) {
    await p.mouse.click(sub.x, sub.y);
    await p.waitForTimeout(250);
    console.log("pick hits:", await p.evaluate(() => document.querySelector("#fxCard .hits").innerText.replace(/\n/g, " | ")));
    await p.waitForTimeout(220);   // 等卡片按新草稿重建，别在旧卡片上点标签
    await p.evaluate(() => {
      const t = [...document.querySelectorAll("#fxCard .chips em")].find(x => x.dataset.tag === "太暗");
      if (t) t.click();
    });
    await p.waitForTimeout(120);
    await p.evaluate(() => document.querySelector('#fxCard [data-a="save"]').click());
    await p.waitForTimeout(400);
    console.log("marks now:", await p.evaluate(() => window.__FX__.marks.map(m => m.hits && m.hits[0] && m.hits[0].label + '/' + m.tags.join('+'))));
  }

  // 生成修改单
  const rep = await p.evaluate(async (tid) => {
    const r = await fetch("/api/fix/report", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ task: tid, marks: window.__FX__.marks })
    });
    return await r.json();
  }, TID);
  console.log("report ok:", rep.ok, rep.name, "count", rep.count);
  console.log("report md head:\n" + (rep.md || "").split("\n").slice(0, 18).join("\n"));

  await p.screenshot({ path: "_ui_shots/fx_list.png" });
  console.log("ERR:", errs.length ? errs.slice(0, 6) : "none");
  await b.close();
})();
