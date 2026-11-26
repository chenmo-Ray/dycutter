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
  const items = await p.$$(".rtItem");
  for (const it of items) if ((await it.innerText()).includes("手机摄影")) { await it.click(); break; }
  await p.waitForTimeout(1500);
  await p.mouse.move(1100, 950);

  const out = {};

  // ① 点第 3 句 → 画面台跟着换
  await p.click(".ljBeat:nth-child(3)");
  await p.waitForTimeout(300);
  out.stageAfterPick = await p.evaluate(() => ({
    title: document.getElementById("ljStageTitle").textContent,
    cap: (document.querySelector(".ljCap") || {}).textContent,
    on: document.querySelectorAll(".ljBeat.on").length,
  }));

  // ② 改这句 → 输入框预填
  await p.click("#ljEdit");
  await p.waitForTimeout(250);
  out.editPrefill = await p.evaluate(() => (document.getElementById("chatText") || {}).value);
  await p.evaluate(() => { document.getElementById("chatText").value = ""; });

  // ③ 换一个画面 → 应给诚实提示（不假装有候选）
  await p.click("#ljSwap");
  await p.waitForTimeout(400);
  out.swapToast = await p.evaluate(() => {
    const t = document.querySelector(".toast, #toast, .toastBox");
    return t ? t.innerText.slice(0, 80) : "(没捕获到)";
  });

  // ④ 切「分段」tab
  await p.click('#ljTabs b[data-tab="seg"]');
  await p.waitForTimeout(300);
  out.segPane = await p.evaluate(() => {
    const e = document.getElementById("ljSegPane");
    return { shown: e.style.display !== "none", text: (e.innerText || "").slice(0, 60) };
  });
  await p.click('#ljTabs b[data-tab="beat"]');

  // ⑤ 产物面板打开 → 应盖住中栏，右对话仍可见
  await p.click("#btnTmProducts");
  await p.waitForTimeout(400);
  out.prodOverlay = await p.evaluate(() => {
    const pr = document.getElementById("tmProducts").getBoundingClientRect();
    const st = document.getElementById("ljStage").getBoundingClientRect();
    const ch = document.querySelector(".tmChatHolder").getBoundingClientRect();
    return {
      prodVisible: getComputedStyle(document.getElementById("tmProducts")).display !== "none",
      coversStage: Math.abs(pr.left - st.left) < 6 && Math.abs(pr.width - st.width) < 6,
      chatUntouched: ch.width > 300,
    };
  });
  await p.screenshot({ path: "_ui_shots/lj_products.png" });
  await p.click("#btnTmProducts");
  await p.waitForTimeout(300);

  // ⑥ 库卡跳转
  await p.click("#ljLibGo");
  await p.waitForTimeout(900);
  out.libNav = await p.evaluate(() => {
    const on = document.querySelector(".railBtn.on");
    return on ? on.dataset.panel : "(没跳)";
  });

  console.log(JSON.stringify(out, null, 1));
  console.log("ERRORS:", errs.length ? errs : "none");
  await b.close();
})();
