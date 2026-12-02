/* CutDesk · app.js（2026-11-23 交互重构版）
 *
 * 职责变了，先说清楚：
 *   旧版这个文件是「L1 精剪台的时间轴预览播放器」，只放演一份 cut.json。
 *   那份代码在 editor.js 里有一份独立的，editor.html 只引用 /editor.js，
 *   所以这里整块换掉不影响精剪台。旧版原件留档在 app.js.preview.bak。
 *
 * 现在这个文件的职责：
 *   九板块工作台的**全部界面逻辑**。核心纪律是：
 *   界面上任何一件小事（传素材 / 看产物 / 改模型 / 建任务 / 存规则 / 生成安装提示词），
 *   都必须有**不经过对话框**的手动入口。对话框只用来跟 AI 说需求、看它干到哪一步。
 *   任何一件事如果需要用户在对话框里打一段话才能完成，这个文件就是写错了。
 *
 * 后端契约：workbench/server.py
 *   GET  /api/bootstrap  → project/tasks/settings/models/caps/oss/counts/cur/ports
 *   GET  /api/project    → 当前任务（含 segments / proxyUrl / alpha / status）
 *   GET  /api/outputs    → groups[{stage,label,items[n],n}]
 *   GET  /api/assets     → assets[] / notes[] / history[] / dir / task
 *   GET  /api/rules      → items[]{name,size,mtime,text}
 *   GET  /api/codelib     → items[] / core[] / dir
 *   GET  /api/models     → endpoint/timeout/stages[]{stage,label,model,why,alt,vision}/presets/available/key
 *   GET  /api/caps       → skills/mcps/apis/containers
 *   GET  /api/oss        → items[]
 *   GET  /api/analytics  → totals/tasks/usage/has_usage
 *   GET  /api/settings   → settings
 *   POST 各色 save/act，见各调用处
 */

(() => {
  "use strict";

  /* ═══════════════ 小工具 ═══════════════ */
  const $ = (id) => document.getElementById(id);
  const el = (tag, cls, txt) => {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (txt != null) e.textContent = txt;   // 一律 textContent，用户内容绝不进 HTML
    return e;
  };
  const esc = (s) => String(s == null ? "" : s)
    .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;").replace(/'/g, "&#39;");

  let toastTimer = null;
  /* 三种提示强度，别一律 2.4 秒闪一下就走：
       · 普通完成/报错 → 默认 2.4s
       · 结构变了（比如按博主归拢）→ 5s + 一个「去看看 →」，用户得知道去哪找
     传 opts 才能加动作；老调用 toast(msg, kind) 行为不变。 */
  function toast(msg, kind, opts) {
    const t = $("toast");
    if (!t) return;
    const o = opts || {};
    t.className = "on" + (kind ? " " + kind : "") + (o.onClick ? " hasAct" : "");
    t.textContent = msg;
    if (o.action && o.onClick) {
      const b = el("b", "toastAct", o.action);
      b.onclick = (ev) => {
        ev.stopPropagation();          // 别让外层 onclick 重复触发
        t.className = "";
        o.onClick();
      };
      t.appendChild(b);
    }
    t.onclick = (o.onClick && !o.action) ? o.onClick : null;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => {
      t.className = "";
      t.textContent = "";
      t.onclick = null;
    }, o.ms || 2400);
  }

  function fmtSize(n) {
    if (!n) return "0 B";
    const u = ["B", "KB", "MB", "GB"];
    let i = 0, v = n;
    while (v >= 1024 && i < u.length - 1) { v /= 1024; i++; }
    return (v < 10 && i > 0 ? v.toFixed(1) : Math.round(v)) + " " + u[i];
  }
  function fmtSec(s) {
    s = Number(s) || 0;
    const m = Math.floor(s / 60), r = Math.round(s % 60);
    return m ? `${m}′${String(r).padStart(2, "0")}″` : `${r}″`;
  }
  function fmtNum(n) {
    n = Number(n) || 0;
    return n >= 10000 ? (n / 10000).toFixed(1) + "w" : String(n);
  }
  const pick = (obj, keys, dflt) => {
    for (const k of keys) if (obj && obj[k] != null) return obj[k];
    return dflt;
  };

  /* ═══════════════ HTTP ═══════════════ */
  async function api(path, opts) {
    const r = await fetch(path, Object.assign({ cache: "no-store" }, opts || {}));
    const ct = r.headers.get("content-type") || "";
    if (!ct.includes("json")) {
      const txt = await r.text();
      throw new Error(`${path} 非 JSON（${r.status}）: ${txt.slice(0, 160)}`);
    }
    const j = await r.json();
    if (!r.ok || (j && j.error)) throw new Error((j && j.error) || `${r.status} ${path}`);
    return j;
  }
  const post = (path, body) => api(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body || {}),
  });
  const withTask = (path) => path + (path.includes("?") ? "&" : "?") + "task=" + encodeURIComponent(ST.curId || "");

  /* ═══════════════ 状态 ═══════════════ */
  const ST = {
    boot: null,
    panel: "work",
    project: null,
    tasks: [],
    taskFilter: "all",
    curId: "",
    assets: null,
    outputs: null,
    rules: null,
    lib: null,
    caps: null,
    capTab: "skills",
    oss: [],
    ossSel: "",
    analytics: null,
    models: null,
    outSel: null,      // 当前查看的产物 rel
    libSel: null,      // 当前查看的规则/代码库 {kind, name}
    jobPoll: null,
    busy: false,
  };

  /* ═══════════════ Modal ═══════════════ */
  let modalOkFn = null;
  function modal(title, bodyHTML, onOk, okLabel) {
    $("modalTitle").textContent = title || "—";
    $("modalBody").innerHTML = bodyHTML || "";
    $("modalOk").textContent = okLabel || "确定";
    modalOkFn = onOk || null;
    $("modal").classList.add("on");
    const first = $("modalBody").querySelector("input,textarea,select");
    if (first) setTimeout(() => first.focus(), 30);
  }
  function closeModal() {
    $("modal").classList.remove("on");
    modalOkFn = null;
  }
  const modalVal = (id) => (($("modalBody").querySelector("#" + id) || {}).value || "").trim();

  /* ═══════════════ 面板切换 ═══════════════ */
  const LOADERS = {
    overview: paintDash, work: loadWork, material: loadMaterial,
    output: loadOutput, library: loadLibrary, stats: loadReview,
    log: loadLog,
    tasks: loadTasks, models: loadModels, caps: loadCaps,
    oss: loadOss, settings: loadSettings,
  };

  /* （2026-11-27 14:35 他拍板）零件库独立对话条砍掉：点零件卡引用进全局对话栏，
     发送仍走 submitChat 主对话流——总调度手里 edit_part / design_part 语境自判。 */

  /* ═══ 全局对话栏（2026-11-27 14:35 他拍板）═══
     主对话栏 #chatCol 提升到 #main 直属：任何面板都能用。
     任务工作台=常开；其它面板默认收起，顶栏「对话」按钮（btnChatGlobal）主动点开。 */
  function setGlobalChat(on) {
    const c = $("chatCol");
    if (!c) return;
    c.classList.toggle("hide", !on);
    const b = $("btnChatGlobal");
    if (b) b.classList.toggle("on", on);
  }
  function globalChatOpen() {
    const c = $("chatCol");
    return !!(c && !c.classList.contains("hide"));
  }

  function showPanel(name) {
    if (!LOADERS[name]) name = "work";
    ST.panel = name;
    // 「工作」不是功能项（任务点开就是它），所以没有按钮要亮；
    // 任务列表项用 cur 标记当前任务，那是另一回事，别混。
    document.querySelectorAll(".railBtn").forEach((b) => {
      b.classList.toggle("on", b.dataset.panel === name);
    });
    document.querySelectorAll("#content .panel").forEach((s) => {
      s.classList.toggle("on", s.id === "p-" + name);
    });
    // 配置抽屉里的项也是面板入口，点了要高亮
    document.querySelectorAll(".cfgItem").forEach((b) => {
      b.classList.toggle("on", b.dataset.panel === name);
    });
    // 全局对话栏开合：任务工作台常开，其它面板默认收起（口径不加记忆，进面板就归位）
    setGlobalChat(name === "work");
    // 切换即拉最新，用户不必知道「要刷新」
    LOADERS[name]().catch((e) => toast("载入失败：" + e.message, "bad"));
    // 对话按面板 100% 隔离（2026-11-27 他拍板）：切面板=换一份对话流
    loadChatHistory().catch(() => {});
  }

  /* ═══════════════ 顶栏 ═══════════════ */
  function paintHeader() {
    const p = ST.project || {};
    const s = (ST.boot && ST.boot.settings) || {};
    $("projName").textContent = p.title || p.name || "（未命名）";
    $("projName").title = p.path || "";
    const m = ST.models || (ST.boot && ST.boot.models) || {};
    const dis = ((m.stages || []).find((x) => x.stage === "dispatch")) || {};
    $("modelTag").textContent = dis.model || "—";
    // 顶栏窄，模型名会省略号截断，全名挂 title（鼠标停上去能看全）
    $("modelTag").title = dis.model || "";
    const key = m.key || {};
    const h = $("healthTag");
    h.textContent = key.ok ? "● 本地 · key 已载" : "● 本地 · key 未载";
    h.className = "pill " + (key.ok ? "ok" : "bad");
    $("railFoot").textContent = (s.storage_root || "").split(/[\\/]/).slice(-1)[0] || "—";
    $("railFoot").title = s.storage_root || "";
    if ($("storageRoot")) $("storageRoot").value = s.storage_root || "";
    const cnt = (ST.boot && ST.boot.counts) || {};
    if ($("cTask")) $("cTask").textContent = (ST.tasks || []).length || cnt.tasks || "";
    if ($("cMat") && ST.assets) $("cMat").textContent = ST.assets.assets.length;
    if ($("cOut") && ST.outputs) {
      $("cOut").textContent = ST.outputs.groups.reduce((a, g) => a + g.n, 0);
    }
    if ($("cLib")) $("cLib").textContent = cnt.lib || "";
    if ($("cCaps")) $("cCaps").textContent = cnt.caps || "";
    if ($("cOss")) $("cOss").textContent = (ST.oss || []).length || "";
  }

  /* ═══════════════ ① 工作 ═══════════════ */
  async function loadWork() {
    const p = await api("/api/project");
    ST.project = p;
    paintHeader();
    paintDash();
    if ($("tmTitle")) $("tmTitle").textContent = (ST.project && ST.project.title) || "任务";
    paintVoiceKind().catch(() => {});   // 头部形态标签 + 「生成配音」按钮显隐
    syncProductTabs().catch(() => {});   // 第一屏数据大屏跟着一起刷
    // 三栏剪界面（主时间轴 + 画面台）。数据就是这个 payload 里的 script.segments，
    // 单独成文件（cut.js）是为了不再往 5000 行的 app.js 里塞第 7 个界面逻辑。
    window.__ljToast = toast;
    if (window.CUT) {
      try { window.CUT.paint(p); } catch (e) { console.warn("剪界面渲染失败", e); }
    }

    mountPreview(p);
    $("alphaTag").style.display = p.alpha ? "" : "none";
    $("metaLine").textContent = p.total
      ? `${fmtSec(p.total)} · ${(p.segments || []).length} 段 · ${p.fps}fps · ${p.w}×${p.h}`
      : "还没有 cut.json";
    // 状态用能看懂的话，不用「草稿」这种内部术语。
    // workSub 原来挂在概览页头部，2026-11-24 概览重做后已移除（状态改由 workSub2 承担），
    // 这里保留写入但加保护 —— 少一个 if，换来的是一个必然发生的 null 崩。
    if ($("workSub")) {
      $("workSub").textContent = p.status === "done" ? "已成片"
        : p.status === "doing" ? "剪辑中"
        : p.segments && p.segments.length ? "有分段·未渲染" : "刚建·还没素材";
    }
    $("btnPublish").style.display = p.proxyUrl ? "" : "none";

    // 路线决定头部标签、按钮组、空态措辞（三个不同路线不能长成一个样）
    paintRouteWork(p);

    // 分段列表
    const segs = p.segments || [];
    $("segCount").textContent = segs.length;
    // 有分段就把说明收起来，别占地方
    if ($("segIntro")) $("segIntro").style.display = segs.length ? "none" : "";
    const list = $("segList");
    list.innerHTML = "";
    if (!segs.length) {
      const r0 = (p.route || "clip");
      const msg = r0 === "clip"
        ? "还没有分段。说需求让 AI 编排，或先在「任务」里建一个。"
        : r0 === "reverse"
          ? "反拆任务没有分段概念：拆出来的产物在右侧产物面板里。"
          : r0 === "distill"
            ? "蒸馏任务没有分段概念：规则产物在右侧产物面板里。"
            : "临时快拆：产物在右侧面板，看完可删。";
      list.appendChild(el("div", "empty", msg));
      list.firstChild.style.cssText = "padding:18px;font-size:11.5px;line-height:1.8";
      return;
    }
    segs.forEach((sg, i) => {
      const row = el("div", "segRow");
      row.style.cssText = "display:flex;gap:8px;align-items:flex-start;padding:6px 8px;border-bottom:1px solid var(--line);cursor:pointer";
      const no = el("span", "mono", String(i + 1).padStart(2, "0"));
      no.style.cssText = "font-size:9.5px;color:var(--txt3);flex:none;padding-top:2px;width:16px";
      const mid = el("div");
      mid.style.cssText = "flex:1;min-width:0;display:flex;flex-direction:column;gap:2px";
      const t1 = el("span", null, sg.headline || sg.text || "（无文案）");
      t1.style.cssText = "font-size:11.5px;color:var(--txt);overflow:hidden;text-overflow:ellipsis;white-space:nowrap";
      const t2 = el("span", "mono",
        `${(sg.shot || "")}${sg.role ? " · " + sg.role : ""} · ${fmtSec((sg.cut_out || 0) - (sg.cut_in || 0))}`);
      t2.style.cssText = "font-size:9.5px;color:var(--txt3)";
      mid.append(t1, t2);
      row.append(no, mid);
      row.onclick = () => {
        // 2026-11-28 修：这里原引用 `video`（未定义，点击必炸 ReferenceError）——
        // 这段是从 loadPreview 搬来的残留，预览视频元素按 id 取
        const v = $("previewVideo");
        if (v && v.src) { v.currentTime = sg.cut_in || 0; v.play().catch(() => {}); }
      };
      row.title = "点一下跳到这一段";
      list.appendChild(row);
    });
  }

  // 直连动作：渲染 / 自检
  async function actStart(act) {
    if (ST.busy) return toast("上一步还没跑完");
    const s = (ST.boot && ST.boot.settings) || {};
    if (act === "render") {
      // 稿子改过、编排还是旧稿：渲染吃的是旧编排的 cut.json，出来就是旧文案的画面。
      // 拦在动作点上（他 2026-11-28 拍板：顶栏警告撤掉——编排本来就会跟上新稿，
      // 常态不一致不用喊；只有「拿着旧编排去渲染」这个动作才需要拦）。
      const p = ST.project || {};
      const segN = (p.segments || []).length;
      if (p.scriptSegN && segN && p.scriptSegN !== segN) {
        modal("稿子改过了，先重新编排",
          "<p>稿子已是 <b>" + p.scriptSegN + " 段</b>，画面编排还是旧稿的 <b>" + segN +
          " 段</b>。直接渲染会按旧编排出画面。</p>" +
          "<p>点下面让总调度按新稿重新编排，排完再渲染。</p>",
          () => {
            closeModal();
            setGlobalChat(true);
            $("chatText").value = "重新编排";
            submitChat();
          }, "重新编排");
        return;
      }
    }
    if (act === "render" && s.confirm_before_render) {
      modal("确认渲染", "<p>渲染约 2 分钟，期间界面可继续操作但预览不会更新。</p>",
        () => { closeModal(); actStart2(act); }, "开始渲染");
      return;
    }
    actStart2(act);
  }
  async function actStart2(act, extra) {
    const log = $("actLog");
    log.innerHTML = "";
    ST.busy = true;
    $("actState").textContent = "跑着…";
    appendLog(`→ 启动 ${act}…`);
    try {
      const r = await post("/api/act/start",
        Object.assign({ act, task: ST.curId }, extra || {}));
      pollJob(r.job);
    } catch (e) {
      ST.busy = false;
      $("actState").textContent = "失败";
      appendLog("✗ " + e.message);
      toast("启动失败：" + e.message, "bad");
    }
  }
  /* 反拆前问一句「这是谁的片子」。
     用户 2026-11-24 定的：同一博主 ≥3 条要自动归拢成一个「xxx风格模版」。
     留空 = 不归拢，跟以前一样每次单独建一张卡。
     ★ 故意不预填上一个博主名：预填了用户容易看都不看就确认，把别人的片子并错人。 */
  /* ═══════ 对标链接流程：蒸馏文案 / 反拆视频 共用一套 ═══════
     用户 2026-11-24 定的流程（两个按钮必须完全一样）：
       ① 填抖音分享链接 → ② 跑，页面有过程信息 → ③ 出产物 → 填风格名 → 保存
     旧的错法：
       · 蒸馏：点了直接开跑，不填链接，读的还是任务里预先粘好的转写稿
       · 反拆：只问博主名，不问链接，跑完**自动**登记成风格，用户没机会命名
     现在统一走这里，且跑完只出产物、不入库，命名保存由用户决定。 */
  const LF_LABEL = { distill: "蒸馏文案", reverse: "反拆视频" };
  let LF = null;          // {kind, link, job, timer, res}

  /* 从整段分享文案里抠出链接。抖音的分享文本长这样：
     「3.28 复制打开抖音，看看【某某】的作品 https://v.douyin.com/abc/ 」
     用户经常整段粘进来，别让他手动删。 */
  function extractDouyinUrl(s) {
    const t = String(s || "").trim();
    const m = t.match(/https?:\/\/[^\s，。、"'）)】]+/);
    if (m) return m[0];
    if (/^[A-Za-z0-9_-]{6,}$/.test(t)) return t;   // 也可能只给了视频 ID
    return "";
  }

  function _lfLog(line) {
    appendLog(line);                 // 任务工作区的过程面板也留一份
    const box = $("lfLog");
    if (!box) return;
    box.appendChild(el("div", null, line));
    box.scrollTop = box.scrollHeight;
  }

  function linkFlow(kind, prefill) {
    if (!ST.curId) return toast("先建一个任务再开始（产物要落在任务里）", "bad");
    LF = { kind };
    const tip = kind === "distill"
      ? "会先转写口播，再归纳写作规则。约 1-3 分钟。"
      : "会按全片均分抽 12 帧，再拆成动效/版式组件。约 1-3 分钟。";
    modal(`${LF_LABEL[kind]} · 第 1 步 给素材`, `
      <div class="lfHint">粘贴抖音分享链接。整段分享文案直接粘也行，会自动抠出里面的链接。</div>
      <textarea id="lfLink" class="inp wide" rows="3"
        placeholder="3.28 复制打开抖音，看看【某某】的作品 https://v.douyin.com/xxxxxx/">${esc(prefill || "")}</textarea>
      <div class="lfOr"><span>或者</span></div>
      <label class="lfPick" id="lfPickLb">
        <input type="file" id="lfFile" accept="video/*" hidden>
        <b>▤ 选本机视频文件</b>
        <span id="lfFileName">对标片已经在硬盘里的，直接选，不用再传一次抖音</span>
      </label>
      <div class="lfHint lfHintB">
        ${tip}<br>
        <b>跑完不会自动入库</b>：先给你看产物，你起好名字点保存，才进风格库。
      </div>
    `, () => _lfStart(), "用链接开始");

    // 选本地视频：上传进本任务 assets，然后走同一条流水线（抽帧 → 反拆 → 命名保存）
    const fi = $("lfFile");
    if (fi) fi.onchange = async (ev) => {
      const f = (ev.target.files || [])[0];
      if (!f) return;
      const nm = $("lfFileName");
      if (nm) nm.textContent = f.name + " · 上传中…";
      try {
        const fd = new FormData();
        fd.append("task", ST.curId || "");
        fd.append("file", f, f.name);
        const r = await fetch("/api/upload", { method: "POST", body: fd });
        const j = await r.json();
        if (!r.ok || j.error) throw new Error(j.error || r.status);
        if (nm) nm.textContent = j.name + " · 已上传";
        _lfStartVideo(j.name);
      } catch (e) {
        if (nm) nm.textContent = "上传失败：" + e.message;
        toast("上传失败：" + e.message, "bad");
      }
    };
  }

  /* 第 2 步的过程面板。链接和本地视频共用，只有第一行来源不同。 */
  function _lfBegin(where) {
    const kind = LF.kind;
    modal(`${LF_LABEL[kind]} · 第 2 步 正在跑`, `<div class="lfLog" id="lfLog"></div>`,
      () => { closeModal(); toast("放后台跑了，跑完会弹出来让你命名"); }, "放到后台");
    _lfLog(`开始：${where}`);
  }

  async function _lfStartVideo(name) {
    const kind = LF.kind;
    LF.video = name;
    _lfBegin("本地视频 " + name);
    try {
      const r = await post("/api/act/start",
        { act: kind === "distill" ? "distill_link" : "reverse_link",
          task: ST.curId, video: name });
      LF.job = r.job;
      LF.seen = 0;
      _lfPoll(r.job);
    } catch (e) {
      _lfLog("✗ " + e.message);
      toast("启动失败：" + e.message, "bad");
    }
  }

  async function _lfStart() {
    const link = extractDouyinUrl(modalVal("lfLink"));
    if (!link) return toast("没认出链接，把整段分享文本粘进来，或点上面选本地视频", "bad");
    const kind = LF.kind;
    LF.link = link;
    _lfBegin(link);
    try {
      const r = await post("/api/act/start",
        { act: kind === "distill" ? "distill_link" : "reverse_link",
          task: ST.curId, link });
      LF.job = r.job;
      LF.seen = 0;
      _lfPoll(r.job);
    } catch (e) {
      _lfLog("✗ " + e.message);
      toast("启动失败：" + e.message, "bad");
    }
  }

  function _lfPoll(jid) {
    clearInterval(LF.timer);
    LF.timer = setInterval(async () => {
      try {
        const r = await post("/api/act/status", { job: jid });
        const lines = r.log || [];
        for (let i = LF.seen || 0; i < lines.length; i++) _lfLog(lines[i]);
        LF.seen = lines.length;
        if (r.state === "run") return;
        clearInterval(LF.timer);
        LF.res = r;
        if (r.state === "done") _lfNaming(r.result || {});
        else {
          _lfLog("✗ " + (r.msg || "失败了"));
          toast(r.msg || "没跑成功，看过程信息", "bad");
        }
      } catch (e) {
        clearInterval(LF.timer);
        _lfLog("✗ 轮询失败：" + e.message);
      }
    }, 1000);
  }

  /* 第 3 步：出产物了，让用户看一眼再命名。
     名字默认给个根据视频 ID 的猜测，但**不预填博主名** —— 预填容易被无脑确认，
     把别人的片子并错人（这条规矩 2026-11-24 定过）。 */
  function _lfNaming(res) {
    const kind = LF.kind;
    const d = res.detail || {};
    if (kind === "distill") {
      const c = d.copy || {};
      modal(`${LF_LABEL[kind]} · 第 3 步 起名保存`, `
        <div class="lfStat">规则已产出：<b>${c.chars || 0}</b> 字 ·
          <b>${c.headings || 0}</b> 个小节</div>
        <div class="lfPrev">${esc(String(c.preview || "").slice(0, 420))}…</div>
        <label class="lfLb">风格名称（必填）</label>
        <input id="lfName" class="inp wide" placeholder="例：财经口播·快节奏直给">
        <label class="lfLb">一句话说明（选填）</label>
        <input id="lfDesc" class="inp wide" placeholder="这套规则适合什么片子">
      `, () => _lfSave(), "保存到风格库");
    } else {
      const v = d.visual || {};
      const names = (v.names || []).join(" / ");
      modal(`${LF_LABEL[kind]} · 第 3 步 起名保存`, `
        <div class="lfStat">拆出 <b>${v.components || 0}</b> 个组件</div>
        <div class="lfPrev">${esc(v.summary || "（没写风格概括）")}${
          names ? `<br><span class="dim">组件：${esc(names)}</span>` : ""}</div>
        <label class="lfLb">风格名称（必填）</label>
        <input id="lfName" class="inp wide" placeholder="例：财经口播·硬核蓝">
        <label class="lfLb">谁的片子（选填，同一人攒够 3 条自动归拢成模版）</label>
        <input id="lfAuthor" class="inp wide" placeholder="博主名">
        <label class="lfLb">一句话说明（选填）</label>
        <input id="lfDesc" class="inp wide" placeholder="这套视觉适合什么片子">
      `, () => _lfSave(), "保存到风格库");
    }
  }

  async function _lfSave() {
    const name = modalVal("lfName");
    if (!name) return toast("先给它起个名字", "bad");
    const kind = LF.kind;
    const r0 = (LF.res && LF.res.result) || {};
    try {
      const r = await post("/api/style/save", {
        kind, name,
        desc: modalVal("lfDesc"),
        author: kind === "reverse" ? modalVal("lfAuthor") : "",
        task: ST.curId,
        workdir: r0.workdir,
        frames: r0.frames || [],
      });
      closeModal();
      await loadStyles().catch(() => {});
      const st = r.style || {};
      const nm = st.name || name;
      appendLog(`⇒ 已保存风格「${nm}」`);
      toast(`已存入风格库：${nm}`, null,
        { ms: 4200, action: "去看看 →", onClick: goStyleLib });
    } catch (e) {
      toast("保存失败：" + e.message, "bad");
    }
  }

  function appendLog(line) {
    const log = $("actLog");
    const d = el("div", null, line);
    log.appendChild(d);
    log.scrollTop = log.scrollHeight;
    while (log.childNodes.length > 240) log.removeChild(log.firstChild);
  }
  /* 反拆跑完之后的收尾：如果这次触发了「按博主归拢」，必须明确说出来。
     为什么不能只写进日志：归拢是**结构性变化**——几张散卡突然不见了、
     换成一张「X风格模版」，用户如果没被通知，会以为反拆结果丢了。
     返回 true = 已经自己弹过提示，调用方别再弹通用的「完成」。 */
  function afterReverse(res) {
    const r = res || {};
    const author = (r.author || "").trim();
    if (!author) return false;                    // 没博主名 → 本来就不归拢

    loadStyles().catch(() => {});                 // 卡片结构变了，就地刷新，别等用户切标签
    const st = r.style || {};
    const n = (st.videos || []).length;
    const merged = Number(r.merged || 0);

    if (merged > 1) {                             // 这次才建出模版，把散的合了
      toast(`已归拢：${author}的 ${n} 条片子合成一张模版`, null,
        { ms: 5200, action: "去看看 →", onClick: goStyleLib });
    } else if (merged === 1) {                    // 往已有模版里追加
      toast(`已追加进「${st.name || author + "风格模版"}」（第 ${n} 条）`, null,
        { ms: 3600, action: "去看看 →", onClick: goStyleLib });
    } else {                                      // 还在攒
      // 用累计条数（author_n）算差几条，不能用本次的 1 条
      const have = Number(st.author_n || n || 0);
      const left = Math.max(0, 3 - have);
      toast(left > 0
        ? `${author}已攒 ${have} 条，再攒 ${left} 条就自动归拢成模版`
        : `已归入「${st.name || author + "风格模版"}」`, null, { ms: 3600 });
    }
    return true;
  }

  /* 从任何地方跳到「配方库」，用于归拢提示上的「去看看」 */
  function goStyleLib() {
    const b = document.querySelector('.railBtn[data-panel="library"]');
    if (b) b.click();
    setTimeout(() => {
      const t = document.querySelector('#libSwitch .libTab[data-lib="recipe"]');
      if (t) t.click();
      setRecSub("parts");   // 归拢提示说的是可执行件
    }, 140);
  }

  /* 调试出口：headless 检查拿不到闭包里的函数，留这一个口子。
     只放无副作用的 UI 函数，不放会写盘的接口调用。 */
  window.__dj = Object.assign(window.__dj || {},
    { toast, afterReverse, goStyleLib, loadStyles,
      linkFlow, lfNaming: _lfNaming, lfSave: _lfSave,
      // 仅测试用：造一次「流程跑到某个状态」，省得每次都真下载一遍
      lfSet: (o) => { LF = Object.assign(LF || {}, o); }, lfGet: () => LF });

  function pollJob(jid) {
    clearInterval(ST.jobPoll);
    ST.jobPoll = setInterval(async () => {
      try {
        const r = await post("/api/act/status", { job: jid });
        if (r.log) {
          const shown = $("actLog").childNodes.length;
          r.log.slice(shown).forEach((l) => appendLog(l));
        }
        $("actState").textContent =
          r.state === "run" ? "跑着…" :
          r.state === "done" ? "完成" :
          r.state === "warn" ? "有警告" : "失败";
        if (r.state !== "run") {
          clearInterval(ST.jobPoll);
          ST.busy = false;
          if (r.preview) { toast("出片了"); loadWork().catch(() => {}); }
          if (r.msg) appendLog("⇒ " + r.msg);
          // 结束必须给一句话，否则用户以为按钮没反应
          // 反拆例外：它可能触发「按博主归拢」，那是结构性变化，要说得比「完成」清楚
          if (r.state === "done") {
            if (!afterReverse(r.result)) toast(r.msg || "完成");
          }
          else if (r.state === "warn") toast(r.msg || "跑完了，但有警告", "bad");
          else toast(r.msg || "失败了，看日志", "bad");
          if (r.state !== "done") {
            const fails = (r.result || {}).fails || [];
            fails.slice(0, 4).forEach((f) => appendLog("· " + f));
          }
        }
      } catch (e) {
        clearInterval(ST.jobPoll);
        ST.busy = false;
        $("actState").textContent = "轮询失败";
      }
    }, 900);
  }

  /* ═══════════════ ② 素材 ═══════════════ */
  async function loadMaterial() {
    ST.mountSel = {};   // 换任务就清空选中，避免误领到别的任务
    const [a, m] = await Promise.all([
      api(withTask("/api/assets")),
      api("/api/mounts").catch(() => ({ mounts: [] })),
    ]);
    ST.assets = a;
    ST.mounts = m.mounts || [];
    paintAssets(a);
    paintMounts(ST.mounts);
    paintNotes(a);
    paintHistory(a);
    paintHeader();
  }

  /* ── 素材挂载区 ── */
  ST.mountSel = ST.mountSel || {};
  function paintMounts(mounts) {
    const box = $("mountList");
    if (!box) return;
    box.innerHTML = "";
    $("mountCount").textContent = mounts.length ? `${mounts.length} 个` : "";
    if (!mounts.length) {
      const d = el("div", "mountEmpty", "还没有挂载文件夹。点「＋ 挂载文件夹」把素材目录挂进来，可挂多个。");
      box.appendChild(d);
      return;
    }
    mounts.forEach((m) => {
      const card = el("div", "mountCard" + (m.exists ? "" : " bad"));
      const head = el("div", "mHead");
      head.appendChild(el("b", null, m.alias || m.path));
      head.appendChild(el("span", "bd", m.exists ? `${m.n_files} 个文件` : "目录不存在"));
      const sp = el("div", "spacer");
      head.appendChild(sp);
      // 打开目录（系统资源管理器）
      const openBtn = el("button", "mini", "打开目录");
      openBtn.onclick = async (ev) => {
        ev.stopPropagation();
        try {
          await post("/api/reveal", { path: m.path });
        } catch (e) { toast(e.message, "bad"); }
      };
      head.appendChild(openBtn);
      const rm = el("button", "mini", "✕");
      rm.title = "从挂载区移除（不删文件）";
      rm.onclick = async (ev) => {
        ev.stopPropagation();
        try {
          const r = await post("/api/mounts/remove", { id: String(m.id) });
          ST.mounts = r.mounts || [];
          paintMounts(ST.mounts);
          toast("已移除挂载（文件未动）");
        } catch (e) { toast(e.message, "bad"); }
      };
      head.appendChild(rm);
      card.appendChild(head);
      card.appendChild(el("div", "mPath mono", m.path));
      if (m.exists && m.files && m.files.length) {
        // 可点选：点一下选中（蓝框），选中的可以「领用到当前任务」
        // 文件多时给一个搜索框：370 个文件靠滚动找太慢
        if (m.files.length > 40) {
          const sf = el("input", "mFileSearch");
          sf.placeholder = "搜文件名（共 " + m.files.length + " 个）";
          sf.value = (ST.mountFilter && ST.mountFilter[m.id]) || "";
          sf.onclick = (ev) => ev.stopPropagation();
          sf.oninput = () => {
            ST.mountFilter = ST.mountFilter || {};
            ST.mountFilter[m.id] = sf.value;
            paintMounts(ST.mounts);
            // 重新聚焦，不然输入一次就丢焦点
            setTimeout(() => {
              const n2 = document.querySelector(".mFileSearch");
              if (n2) { n2.focus(); n2.setSelectionRange(n2.value.length, n2.value.length); }
            }, 0);
          };
          card.appendChild(sf);
        }
        const kw = ((ST.mountFilter && ST.mountFilter[m.id]) || "").trim().toLowerCase();
        const shown = kw ? m.files.filter((f) => f.name.toLowerCase().includes(kw)) : m.files;
        const fl = el("div", "mFiles");
        const sel = ST.mountSel[m.id] || new Set();
        // 不截断：素材多就靠容器内部滚动，不能出现「另 N 个」这种点不动的死标签
        shown.forEach((f) => {
          const fi = el("span", "mFile" + (sel.has(f.rel) ? " on" : ""), f.name);
          fi.title = `${f.rel} · ${f.kind} · ${fmtSize(f.size)}`;
          fi.onclick = (ev) => {
            ev.stopPropagation();
            const cur = ST.mountSel[m.id] || new Set();
            if (cur.has(f.rel)) cur.delete(f.rel); else cur.add(f.rel);
            ST.mountSel[m.id] = cur;
            // 点选顺手预览：不知道选的是啥就没法挑
            ST.mountPv = { id: m.id, rel: f.rel, kind: f.kind, name: f.name };
            paintMounts(ST.mounts);
          };
          // 单张图片直接显示缩略图，一眼能认出
          if (f.kind === "image") {
            const th = el("img", "mThumb");
            th.src = "/mount/" + m.id + "/" + encodeURI(f.rel);
            th.loading = "lazy";
            th.onclick = fi.onclick;
            th.title = f.name;
            fl.appendChild(th);
            return;
          }
          fl.appendChild(fi);
        });

        card.appendChild(fl);

        // 选中后的操作条：领用到本任务
        // 预览：点过的文件在这里显示大图/播放
        if (ST.mountPv && String(ST.mountPv.id) === String(m.id)) {
          card.appendChild(mountPreviewBox(m, ST.mountPv));
        }
        const sel2 = ST.mountSel[m.id];
        if (sel2 && sel2.size) {
          const bar = el("div", "adoptBar");
          bar.appendChild(el("span", "adoptN", `已选 ${sel2.size} 个`));
          const go = el("button", "primary", "领用到当前任务");
          go.style.cssText = "padding:3px 10px;font-size:11px";
          go.onclick = async (ev) => {
            ev.stopPropagation();
            try {
              const r = await post("/api/mounts/adopt", {
                id: String(m.id), rels: Array.from(sel2), task: ST.curId,
              });
              ST.mountSel[m.id] = new Set();
              ST.assets = r;
              paintAssets(r);
              paintMounts(ST.mounts);
              toast(`已领用 ${r.adopted.length} 个到本任务`);
            } catch (e) { toast(e.message, "bad"); }
          };
          bar.appendChild(go);
          card.appendChild(bar);
        }
      }
      box.appendChild(card);
    });
  }

  /* 挂载文件的预览框：图片显示大图、视频可播、文本显示前几行 */
  function mountPreviewBox(m, pv) {
    const box = el("div", "mpvBox");
    const head = el("div", "mpvHead");
    head.appendChild(el("b", null, pv.name || pv.rel));
    head.appendChild(el("span", "bd", pv.kind || ""));
    const sp = el("div", "spacer");
    head.appendChild(sp);
    const close = el("span", "mpvX", "\u2715");
    close.title = "关掉预览";
    close.onclick = () => { ST.mountPv = null; paintMounts(ST.mounts); };
    head.appendChild(close);
    box.appendChild(head);

    const url = "/mount/" + m.id + "/" + encodeURI(pv.rel);
    if (pv.kind === "image") {
      const im = el("img", "mpvImg");
      im.src = url;
      box.appendChild(im);
    } else if (pv.kind === "video") {
      const v = el("video", "mpvVideo");
      v.src = url; v.controls = true; v.preload = "metadata";
      box.appendChild(v);
    } else if (pv.kind === "audio") {
      const v = el("audio", "mpvAudio");
      v.src = url; v.controls = true;
      box.appendChild(v);
    } else {
      // 文本类：拉回来显示前 400 字
      const pre = el("pre", "mpvText mono", "读取中…");
      box.appendChild(pre);
      fetch("/library-file?rel=" + encodeURI(""))
        .catch(() => {});
      fetch(url).then((r) => r.text()).then((t) => {
        pre.textContent = t.slice(0, 400) + (t.length > 400 ? "\n…（还有 " + (t.length - 400) + " 字）" : "");
      }).catch(() => { pre.textContent = "读不出来（可能是二进制或编码问题）"; });
    }
    return box;
  }

  async function addMountFlow() {
    // 桌面壳里有原生选文件夹对话框；浏览器里只能手填
    let path = "";
    try {
      if (window.pywebview && window.pywebview.api && window.pywebview.api.pick_folder) {
        path = await window.pywebview.api.pick_folder();
      }
    } catch (e) { /* 降级手填 */ }
    if (!path) {
      path = (prompt("输入素材文件夹的完整路径（桌面版可直接选文件夹）：") || "").trim();
      if (!path) return;
    }
    try {
      const r = await post("/api/mounts/add", { path });
      ST.mounts = r.mounts || [];
      paintMounts(ST.mounts);
      toast("已挂载：" + (r.item && r.item.alias || path));
    } catch (e) { toast(e.message, "bad"); }
  }

  function paintAssets(a) {
    const box = $("assetList");
    if (!box) return;   // 兼容旧布局：元素不在就直接跳过，不许抛 null
    box.innerHTML = "";
    if (!a.assets.length) {
      box.appendChild(el("div", "empty", "还没有上传到当前任务的文件。"));
      box.firstChild.style.cssText = "padding:10px;font-size:11.5px;color:var(--txt3)";
      return;
    }
    a.assets.forEach((f) => {
      const row = el("div", "fitem");
      const nm = el("span", "nm", f.name);
      const tag = el("span", "tagK", f.kind);
      const meta = el("span", "meta", fmtSize(f.size));
      const del = el("span", "del", "✕");
      del.title = "移入回收站（不物理删除）";
      del.onclick = (ev) => {
        ev.stopPropagation();
        modal("删除素材", `<p>「${esc(f.name)}」会被移进 <code>_trash/</code>，可还原。</p>`, async () => {
          closeModal();
          try {
            await post("/api/assets/delete", { task: ST.curId, name: f.name });
            toast("已移入回收站");
            loadMaterial();
          } catch (e) { toast(e.message, "bad"); }
        }, "移入回收站");
      };
      row.append(nm, tag, meta, del);
      row.onclick = () => window.open(f.url, "_blank");
      row.title = "点开预览";
      box.appendChild(row);
    });
  }

  function paintNotes(a) {
    const box = $("noteList");
    box.innerHTML = "";
    $("noteCount").textContent = `${a.notes.length} 条`;
    if (!a.notes.length) {
      box.appendChild(el("div", "dim", "还没有文本输入。"));
      return;
    }
    a.notes.forEach((n) => {
      const card = el("div", "note");
      const t = el("div", "nt", n.label + " · " + n.name);
      const tx = el("div", "tx", (n.text || "").slice(0, 800) || "（空）");
      card.append(t, tx);
      card.title = "点一下把全文装回上面的输入框，方便改";
      card.style.cursor = "pointer";
      card.onclick = () => {
        $("textInput").value = n.text || "";
        $("textKind").value = n.name.startsWith("transcript") ? "transcript"
          : n.name.startsWith("script_input") ? "script_input" : "brief";
        updateChars();
        toast("已载入 " + n.name);
      };
      box.appendChild(card);
    });
  }

  function paintHistory(a) {
    const box = $("histList");
    box.innerHTML = "";
    if (!a.history.length) {
      box.appendChild(el("div", "dim", "没有历史记录。"));
      return;
    }
    a.history.slice().reverse().forEach((h) => {
      const row = el("div", "histRow");
      const at = el("span", "at", h.at || "—");
      const rest = el("span", null,
        `${h.kind === "transcript" ? "对标转写" : h.kind === "script_input" ? "文案底稿" : "需求原文"} · ${h.chars} 字 → ${h.file}`);
      row.append(at, rest);
      box.appendChild(row);
    });
  }

  function updateChars() {
    const t = $("textInput").value;
    $("textChars").textContent = `${t.length} 字`;
  }

  async function saveText() {
    const text = $("textInput").value;
    if (!text.trim()) return toast("先写点东西再存档", "bad");
    try {
      const r = await post("/api/assets/text", {
        task: ST.curId, kind: $("textKind").value, text,
      });
      toast(`已存 ${r.file}（${r.chars} 字），旧档留 .bak`);
      await loadMaterial();
    } catch (e) { toast(e.message, "bad"); }
  }

  async function uploadFiles(files) {
    if (!files || !files.length) return;
    const n = files.length;
    toast(n > 1 ? `正在上传 ${n} 个文件…` : "正在上传…");
    let ok = 0, fail = 0;
    // 后端一次处理一个 multipart，多个文件就串行发，慢但稳
    for (const f of files) {
      const fd = new FormData();
      fd.append("task", ST.curId || "");
      fd.append("file", f, f.name);
      try {
        const r = await fetch("/api/upload", { method: "POST", body: fd });
        const j = await r.json();
        if (!r.ok || j.error) throw new Error(j.error || r.status);
        ok += 1;
      } catch (e) {
        fail += 1;
      }
    }
    toast(fail ? `上传完成：成功 ${ok}，失败 ${fail}` : `已上传 ${ok} 个文件`);
    await loadMaterial();
    syncProductTabs().catch(() => {});   // 输入源变了，产物标签跟着刷
  }

  /* 文件夹：浏览器只给文件不给目录句柄，所以把「文件夹里拖进来的所有文件」
     按相对路径的顶层目录名分组，每组挂成一个挂载点（更符合"文件夹"语义）。
     拿不到路径时退化为：把文件逐个上传进当前任务。 */
  async function uploadFolder(fileList) {
    const files = Array.from(fileList || []);
    if (!files.length) return;
    // webkitRelativePath 形如 "素材夹/子/文件.mp4"，取第一段得到根目录名
    const roots = {};
    files.forEach((f) => {
      const rel = f.webkitRelativePath || f.name;
      const root = rel.split("/")[0] || "未命名";
      (roots[root] = roots[root] || []).push(f);
    });
    const names = Object.keys(roots);
    if (names.length === 1) {
      // 单文件夹：告诉用户这是"挂载"语义，需要选真实目录
      toast("浏览器拿不到文件夹真实路径。请在「素材」页点「＋挂载文件夹」选真实目录（只读引用，不占空间）", "bad");
      await uploadFiles(files);   // 仍然把这批文件传进任务，别让用户白操作
      return;
    }
    await uploadFiles(files);
  }

  /* ═══════════════ ③ 产物 ═══════════════ */
  /* 每步产物的一句话用途：用户看不懂七组卡片是干嘛的，这是补的那口气 */
  /* 2026-11-24 用户连问三次「这两个流程不一样」「这个算视频包装吧」「成片是粗剪吗」
     → 说明原来把「动作」和「产物」混着讲了。下面这几句一律按**产物**口径写，
       并且点明它属于七步里的哪一步（step 字段由后端给）。 */
  const STAGE_DESC = {
    input:     "你丢进来的原始素材和文本。写稿、编排都从这里读。上传后不用管，丢了重传也行。",
    script:    "AI 写的口播稿（含标题、开场、正文）。觉得哪里不对，就在对话里让它改，改完这里会更新。",
    arrange:   "cut.json —— 整片的时间线说明书：每段用哪几秒素材、配什么版式、哪句字幕。渲染只认这个文件。",
    design:    "渲染时先画出来的两层画面帧：版式层（背景/人像/图形）+ HUD 层（标题/字幕/装饰）。"
             + "**这就是片子的包装本身，好不好看主要看它。** 但它不是设计稿，是已经画出来的帧；"
             + "真正的源头在零件库和 scene.js / film.js。",
    render:    "渲染的**产物**（渲染是第五步的动作，不是这张卡）。这里的 mp4 已经把版式、动效、HUD 全合成进去了，"
             + "**不是粗剪**。film_*.mp4 是交付件；cut_proxy 是代理预览；.webm 是透明预览，都不要拿去发。",
    check:     "自检报告：抽帧验伤，告诉你哪一帧字幕被挡、哪段没有画面变化、哪段黑屏。出片前必看。",
    frames:    "关键帧截图。用来快速回看片子的节奏和视觉，比反复播视频快。",
  };

  async function loadOutput() {
    const o = await api(withTask("/api/outputs"));
    ST.outputs = o;
    const box = $("outGroups");
    box.innerHTML = "";
    // 2026-11-27 13:42 他拍板：产物区不是「工作区全量倾倒」——
    // 用户只看三样：成片 / 自检 / 口播稿（判断好坏+拍板用）。
    // 其余全是 AI 内部管道，折叠进「过程文件」，要点开看原目录给一键直达。
    const MAIN = ["render", "check", "script"];
    const main = o.groups.filter((g) => MAIN.includes(g.stage));
    const proc = o.groups.filter((g) => !MAIN.includes(g.stage));
    // 2026-11-27 他要求：产物区顶部标明「来自哪个任务、什么时候输出的」，方便追溯查询。
    if (o.task_name || o.updated || o.created) {
      const meta = el("div", "card outMeta");
      const left = el("div", "outMetaTxt");
      if (o.task_name) left.appendChild(el("span", null, "来源任务：" + o.task_name));
      if (o.updated) left.appendChild(el("span", "mono", "最新输出 " + o.updated));
      if (o.created) left.appendChild(el("span", "mono dim", "任务建立 " + o.created));
      meta.appendChild(left);
      const sp = el("div", "spacer");
      meta.appendChild(sp);
      const reveal = el("button", "mini", "打开目录");
      reveal.onclick = async (ev) => {
        ev && ev.stopPropagation();
        if (!o.dir) return toast("还没有任务目录");
        try { await post("/api/reveal", { path: o.dir }); } catch (e) { toast(e.message, "bad"); }
      };
      meta.appendChild(reveal);
      box.appendChild(meta);
    }
    main.forEach((g) => box.appendChild(groupCard(g)));

    const procN = proc.reduce((s, g) => s + g.items.length, 0);
    const pc = el("div", "card procFold");
    const phead = el("div", "cardHead", "过程文件 · AI 内部 ");
    phead.appendChild(el("span", "dim mono", String(procN)));
    phead.appendChild(el("span", "stageStep", "编排/包装/素材/关键帧 · 一般不用看"));
    const sp = el("div", "spacer");
    phead.appendChild(sp);
    const revealBtn = el("button", "mini", "打开任务目录");
    revealBtn.onclick = async (ev) => {
      ev && ev.stopPropagation();
      if (!o.dir) return toast("还没有任务目录");
      try { await post("/api/reveal", { path: o.dir }); } catch (e) { toast(e.message, "bad"); }
    };
    phead.appendChild(revealBtn);
    const foldBtn = el("button", "mini", "展开");
    phead.appendChild(foldBtn);
    pc.appendChild(phead);
    const pbody = el("div", "procBody");
    pbody.style.display = "none";
    proc.forEach((g) => pbody.appendChild(groupCard(g)));
    pc.appendChild(pbody);
    foldBtn.onclick = (ev) => {
      ev && ev.stopPropagation();
      const open = pbody.style.display !== "none";
      pbody.style.display = open ? "none" : "";
      foldBtn.textContent = open ? "展开" : "收起";
    };
    box.appendChild(pc);
  }

  function groupCard(g) {
    const card = el("div", "card");
    const head = el("div", "cardHead", `${g.label} `);
    const n = el("span", "dim mono", String(g.n));
    head.appendChild(n);
    if (g.step) head.appendChild(el("span", "stageStep", g.step));
    card.appendChild(head);
    const desc = STAGE_DESC[g.stage];
    if (desc) card.appendChild(el("div", "stageDesc", desc));
    if (!g.items.length) {
      // 没产物：说清「等什么条件才会出」，而不是干巴巴一句没有
      const d = el("div", "stageWait");
      d.appendChild(el("span", "swDot"));
      d.appendChild(el("span", null, "还没产出。"));
      card.appendChild(d);
    } else {
      const lst = el("div", "stageFiles");
      g.items.forEach((it) => {
        const row = el("div", "stgRow");
        const left = el("div", "stgLeft");
        left.appendChild(el("span", "stgName", it.name));
        // 交付件/代理预览/透明预览：不给标签用户会拿代理去发片
        if (it.role) {
          left.appendChild(el("span", "stgRole " + (it.role === "交付件" ? "ok" : ""), it.role));
        }
        left.appendChild(el("span", "stgMeta mono",
          it.dir ? `目录 · ${it.count || 0} 项` : fmtSize(it.size)));
        const btn = el("button", "stgBtn", it.dir ? "展开" : "查看");
        btn.onclick = (ev) => {
          ev && ev.stopPropagation();
          if (it.dir) {
            toast(it.name + " 是个目录，去「素材」或文件管理器打开具体文件");
            return;
          }
          viewOutput(it);
        };
        row.append(left, btn);
        row.onclick = () => btn.onclick();
        row.title = it.mtime || "";
        lst.appendChild(row);
      });
      card.appendChild(lst);
    }
    return card;
  }

  let lastViewText = "";
  function viewOutput(it) {
    const v = $("outView");
    $("viewName").textContent = it.name;
    v.innerHTML = "";
    lastViewText = "";
    const ext = (it.name.split(".").pop() || "").toLowerCase();
    if (it.dir) {
      const h = el("div", "hintBig", `${it.name} 是个目录（${it.count || 0} 项）。用「素材」或文件管理器打开具体文件。`);
      v.appendChild(h);
      return;
    }
    if (["png", "jpg", "jpeg", "webp", "gif"].includes(ext)) {
      const img = el("img");
      img.src = it.url;
      img.onerror = () => { v.appendChild(el("div", "hintBig", "图片读不出来：" + it.url)); };
      v.appendChild(img);
      return;
    }
    if (["mp4", "webm", "mov"].includes(ext)) {
      const vid = el("video");
      vid.controls = true; vid.playsInline = true; vid.src = it.url;
      v.appendChild(vid);
      return;
    }
    if (["wav", "mp3", "m4a"].includes(ext)) {
      const au = el("audio");
      au.controls = true; au.src = it.url;
      v.appendChild(au);
      return;
    }
    if (it.text) {
      api(withTask(`/api/file?rel=${encodeURIComponent(it.rel)}`))
        .then((r) => {
          lastViewText = r.text || "";
          v.textContent = lastViewText || "（空文件）";
        })
        .catch((e) => { v.appendChild(el("div", "hintBig", "读不出来：" + e.message)); });
      return;
    }
    const hint = el("div", "hintBig", `${it.name} · ${fmtSize(it.size)}\n这个格式不支持内嵌预览。`);
    hint.style.whiteSpace = "pre";
    v.appendChild(hint);
  }

  /* ═══════════════ ④ 规则 · 代码库 ═══════════════ */
  async function loadLibrary() {
    const [r, c, st, pt] = await Promise.all([
      api("/api/rules"), api("/api/codelib"),
      api("/api/styles").catch(() => ({ items: [], mounted: [] })),
      api("/api/parts").catch(() => ({ items: [] })),
    ]);
    ST.rules = r; ST.lib = c; ST.styles = st; ST.parts = pt;
    switchLib(ST.libTab);
    if ($("ruleCount")) $("ruleCount").textContent = `${r.items.length} 条`;
    if ($("libCount")) $("libCount").textContent = `${c.items.length} 项`;
    paintParts();
    paintStyles();
  }

  /* ═══════════ 三库切换：文案规则 / 配方库 / 模板库 ═══════════
     S13 改版（2026-12-02 他拍板）：旧零件库页签下线——配方卡+可执行件
     合并成配方库一个货架（同一货架两种货），子视图切换在 pane 顶部。 */
  ST.libTab = (ST.libTab === "style" ? "recipe" : ST.libTab) || "copy";

  function switchLib(tab) {
    if (tab === "style") tab = "recipe";   // 旧存档值迁移
    ST.libTab = tab;
    document.querySelectorAll("#libSwitch .libTab").forEach((b) => {
      b.classList.toggle("on", b.dataset.lib === tab);
    });
    const cp = $("libCopyPane");
    const rp = $("libRecipePane");
    const tp = $("libTplPane");
    if (cp) cp.style.display = tab === "copy" ? "" : "none";
    if (rp) rp.style.display = tab === "recipe" ? "" : "none";
    if (tp) tp.style.display = tab === "tpl" ? "" : "none";
    if (tab === "copy") { loadScriptLib(); loadEvolve(); }
    if (tab === "recipe") { loadRecipeLib(); loadStyles(); }   // 配方卡+可执行件一起刷
    if (tab === "tpl") loadTemplates();
  }

  /* ── S13 配方库：子视图切换 + 货架渲染 ── */
  ST.recSub = ST.recSub || "cards";
  ST.recCards = null;
  ST.recCat = "全部";

  function setRecSub(sub) {
    ST.recSub = sub;
    if ($("recSubCards")) $("recSubCards").classList.toggle("on", sub === "cards");
    if ($("recSubParts")) $("recSubParts").classList.toggle("on", sub === "parts");
    if ($("recCardsView")) $("recCardsView").style.display = sub === "cards" ? "" : "none";
    if ($("recPartsView")) $("recPartsView").style.display = sub === "parts" ? "" : "none";
    if ($("recSubHint")) $("recSubHint").textContent = sub === "cards"
      ? "配方卡=反拆/自造沉淀的说明体知识，worker 读卡写实现；trial 卡经成片确认才转正。"
      : "可执行件=design_part 产物（apply JS 代码），点卡引用进对话让总调度 edit_part 微调。";
  }

  const REC_CAT_LB = {
    motion: "动效", layout: "版式", transition: "转场", script: "文案",
    narration: "口播呈现", sound: "声音", template: "模板", camera: "运镜",
  };

  async function loadRecipeLib() {
    try {
      const r = await api("/api/recipes");
      ST.recCards = (r && r.ok && r.cards) ? r.cards : [];
      if ($("recCount")) $("recCount").textContent = ST.recCards.length
        + (r.trial_n ? "·trial" + r.trial_n : "");
      paintRecipes();
    } catch (e) {
      ST.recCards = [];
      if ($("recHint")) $("recHint").textContent = "配方库读不出来：" + e.message;
    }
  }

  function paintRecipes() {
    const cards = ST.recCards || [];
    // 类目页签：从卡面真实类目动态生成（分类不预设口径），「全部」固定第一位
    const cats = [];
    cards.forEach((c) => { if (!cats.includes(c.category)) cats.push(c.category); });
    const tabs = $("recTabs");
    if (tabs) {
      tabs.innerHTML = "";
      ["全部"].concat(cats).forEach((k) => {
        const b = el("button", "pkTab" + (ST.recCat === k ? " on" : ""), "");
        const n = k === "全部" ? cards.length : cards.filter((c) => c.category === k).length;
        b.appendChild(document.createTextNode((REC_CAT_LB[k] || k) + " " + n));
        b.onclick = (e) => { e.stopPropagation(); ST.recCat = k; paintRecipes(); };
        tabs.appendChild(b);
      });
    }
    const list = $("recList");
    if (!list) return;
    list.innerHTML = "";
    const shown = cards.filter((c) => ST.recCat === "全部" || c.category === ST.recCat);
    if (!shown.length) {
      list.appendChild(el("div", "pEmpty dim",
        "货架空的。说「拆这条对标」让总调度反拆——跑完自动产 trial 卡进货架，成片确认后才转正。"));
      return;
    }
    shown.forEach((c) => list.appendChild(recCard(c)));
  }

  function recCard(c) {
    const trial = c.status === "trial";
    const it = el("div", "recCard" + (trial ? " trial" : ""));
    // 证据帧缩略图（证据链可视化——S12 的卖点在界面兑现）
    if (c.frames && c.frames.length) {
      const img = el("img", "recEvThumb");
      img.loading = "lazy";
      img.alt = "证据帧";
      img.src = "/api/recipe/evidence?card=" + encodeURIComponent(c.id) +
                "&frame=" + encodeURIComponent(c.frames[0]);
      img.onerror = () => img.remove();
      it.appendChild(img);
    }
    const head = el("div", "recHead");
    head.appendChild(el("b", null, c.id));
    head.appendChild(el("span", "recCatTag", REC_CAT_LB[c.category] || c.category));
    head.appendChild(el("span", "recStatus" + (trial ? " trial" : ""), trial ? "trial" : "formal"));
    it.appendChild(head);
    if (c.one_liner) it.appendChild(el("div", "recLiner", c.one_liner));
    if (c.apply) it.appendChild(el("div", "recApply dim", "适用：" + c.apply));
    // trial 卡：转正 / 弃用（同一货架的成片确认动作，走同一端点+系统消息）
    if (trial) {
      const acts = el("div", "recActs");
      const ok = el("button", "tcBtn ok", "✓ 转正");
      ok.onclick = async (e) => {
        e.stopPropagation();
        try {
          const r = await post("/api/recipe/promote",
            { task: ST.curId || "", name: c.id });
          if (!r || !r.ok) throw new Error((r && r.error) || "失败");
          chatMsg("〔系统〕用户已在配方库货架把配方卡「" + c.id + "」转正（" +
            (ST.curId || "界面操作") + "），总调度后续编排可直接使用。", "ai");
          toast("已转正——后续编排可直接引用", "ok");
          loadRecipeLib();
        } catch (err) { toast(err.message, "bad"); }
      };
      const no = el("button", "tcBtn no", "✕ 弃用");
      no.onclick = async (e) => {
        e.stopPropagation();
        try {
          const r = await post("/api/recipe/drop", { task: ST.curId || "", name: c.id });
          if (!r || !r.ok) throw new Error((r && r.error) || "失败");
          chatMsg("〔系统〕用户已在配方库货架把配方卡「" + c.id + "」弃用（货架摘下、文件保留可追溯）。", "ai");
          toast("已弃用", "ok");
          loadRecipeLib();
        } catch (err) { toast(err.message, "bad"); }
      };
      acts.append(ok, no);
      it.appendChild(acts);
    }
    // 点卡看全文（交接契约口径：给路径回读原件，不收二手转述）
    it.onclick = async () => {
      try {
        const r = await api("/api/recipe/card?id=" + encodeURIComponent(c.id));
        if (!r || !r.ok) throw new Error((r && r.error) || "读不到");
        modal("配方卡 · " + c.id + (trial ? "（trial）" : ""),
          "<pre class='mono' style='white-space:pre-wrap;max-height:60vh;overflow:auto'>" +
          (r.text || "").replace(/</g, "&lt;") + "</pre>" +
          (r.file ? "<div class='dim mono' style='margin-top:6px'>原件：" + r.file + "</div>" : ""));
      } catch (err) { toast(err.message, "bad"); }
    };
    return it;
  }

  /* 只刷风格库：反拆完、挂完零件、归拢完都用它，不用整个 loadLibrary 重来 */
  async function loadStyles() {
    try {
      const [st, pt] = await Promise.all([
        api("/api/styles").catch(() => ({ items: [], mounted: [] })),
        api("/api/parts").catch(() => ({ items: [] })),
      ]);
      ST.styles = st;
      if (pt && pt.items) ST.parts = pt;
      paintStyles();
    } catch (e) { /* 读不到就保持原样，不把已有列表清空 */ }
  }

  /* ═══════════ 模板库：GitHub 真实开源模板 ═══════════
     这些不是示例图，是能直接拿来改的源码。悬停/点击看文件，选中读全文。 */
  let TPLS = { items: [] };

  async function loadTemplates() {
    let d = { items: [] };
    try { d = await api("/api/templates"); } catch (e) { /* 空 */ }
    TPLS = d || { items: [] };
    paintTemplates();
  }

  function paintTemplates() {
    const box = $("tplList");
    if (!box) return;
    const items = TPLS.items || [];
    if ($("tplCount")) $("tplCount").textContent = items.length;
    box.innerHTML = "";
    if (!items.length) {
      box.appendChild(el("div", "partEmpty",
        "模板库是空的。跑 python -m workbench.scan_templates 重新扫描，或去 GitHub 下载模板放 library_templates/。"));
      return;
    }
    items.forEach((t) => {
      const card = el("div", "tplCard" + (ST.tplSel === t.id ? " on" : ""));
      const top = el("div", "tplTop");
      top.appendChild(el("b", null, t.name));
      top.appendChild(el("span", "tplFam", t.family || ""));
      top.appendChild(el("span", "tplLic " + (t.license_ok ? "ok" : "no"),
        t.license_ok ? "可商用" : "⚠ 商用受限"));
      if (!t.present) top.appendChild(el("span", "tplLic no", "未就位"));
      card.appendChild(top);
      if (t.repo) card.appendChild(el("div", "chEp", t.repo));
      if (t.why) card.appendChild(el("div", "tplWhy", t.why));
      if (t.usable_part) card.appendChild(el("div", "tplPart", t.usable_part));
      card.onclick = () => selectTemplate(t.id);
      box.appendChild(card);
    });
  }

  function selectTemplate(id) {
    ST.tplSel = id;
    paintTemplates();
    const t = (TPLS.items || []).find((x) => x.id === id);
    const box = $("tplView");
    if (!t || !box) return;
    box.innerHTML = "";
    if (!t.files || !t.files.length) {
      box.appendChild(el("div", "partEmpty",
        t.present ? "这个模板没有可读源码文件（可能是 pip 包，见上方说明）。"
                  : "这个模板标了「未就位」，盘上没有对应目录。"));
      return;
    }
    t.files.forEach((f) => {
      const row = el("div", "tplFileRow");
      row.appendChild(el("span", "fn", f.rel));
      row.appendChild(el("span", "fs", (f.size / 1024).toFixed(1) + "k"));
      row.onclick = () => openTemplateFile(f.rel);
      // 悬停先看前 24 行，免得为了一窥内容点开二十个文件
      row.onmouseenter = (ev) => showTplFileHover(f, ev);
      row.onmouseleave = hideHover;
      box.appendChild(row);
    });
    if ($("tplFileName")) $("tplFileName").textContent = t.name + " · " + t.files.length + " 个文件";
  }

  async function openTemplateFile(rel) {
    try {
      const r = await api("/api/template/file?rel=" + encodeURIComponent(rel));
      const box = $("tplView");
      if (!box) return;
      box.innerHTML = "";
      box.appendChild(el("pre", "tplCode mono", r.text));
      if (r.truncated) box.appendChild(el("div", "dim",
        `文件 ${Math.round(r.size / 1024)}k，只显示前 40000 字`));
      if ($("tplFileName")) $("tplFileName").textContent = rel;
      ST.tplText = r.text;
    } catch (e) { toast("读不了：" + e.message, "bad"); }
  }

  /* ═══════════ 文案规则库 ═══════════
     不是"零件"，是"规则"。靠持续投喂迭代，不是靠重新蒸馏整套。 */
  async function loadScriptLib() {
    let d = { items: [] };
    try { d = await api("/api/scriptlib"); } catch (e) { /* 空 */ }
    ST.scriptLib = d;
    paintScriptLib();
  }

  /* ═══════════════ 进化层：待确认池 / 快照回滚 ═══════════════
     用户定的三条规矩（2026-11-24）在这里变成界面：
       ① 提议先进池子，不点「入库」永远不进正式库
       ② 有冲突必须摆在卡上（旧条/新条/冲突点），并强制选「覆盖/并存/丢弃」
       ③ 入库前自动拍快照；这里能回滚，回滚本身也会先备份现状
     所以这个面板不是「日志」，是**决策口**——没有它，规矩就只是代码里的注释。 */
  let EVO = { pending: [], snapshots: [], assets: [] };
  const ASSET_CN = { script_lib: "文案规则库", parts: "零件库", styles: "风格库",
                     knowledge: "记忆层语料", templates: "模板清单", ai_config: "模型配置" };

  async function loadEvolve() {
    try { EVO = await api("/api/evolve"); } catch (e) { return; }
    paintEvo();
  }

  function paintEvo() {
    const box = $("evoPending");
    if (!box) return;
    const ps = EVO.pending || [];
    if ($("evoCount")) $("evoCount").textContent = ps.length ? ps.length + " 条" : "0";
    box.innerHTML = "";

    if (!ps.length) {
      box.appendChild(el("div", "evoEmpty",
        "没有待确认的规律。总调度在复盘/反拆里发现可复用的规律时，会先提到这里等你拍板——" +
        "它自己不会往正式库里写。"));
    }

    ps.forEach((p) => {
      const r = p.rule || {};
      const card = el("div", "evoCard");
      const h = el("div", "evoCardHead");
      h.appendChild(el("b", null, r.name || "(未命名)"));
      h.appendChild(el("span", "evoTag", ASSET_CN[r.target] || r.target || "?"));
      if (r.niche) h.appendChild(el("span", "evoTag", r.niche));
      h.appendChild(el("span", "dim mono evoId", p.id));
      card.appendChild(h);
      if (r.desc) card.appendChild(el("div", "evoDesc", r.desc));
      if (r.rule_file) card.appendChild(el("div", "evoRule", r.rule_file));

      const cfs = p.conflicts || [];
      cfs.forEach((c) => {
        const cf = el("div", "evoConflict");
        cf.appendChild(el("div", "evoCfT", "冲突：" + c.kind));
        cf.appendChild(el("div", "evoCfRow old", "旧 · " +
          ((c.old && (c.old.rule_file || c.old.desc)) || "")));
        cf.appendChild(el("div", "evoCfRow new", "新 · " + (r.rule_file || r.desc || "")));
        card.appendChild(cf);
      });

      const bar = el("div", "evoBtns");
      const b1 = el("button", "primary", cfs.length ? "入库（覆盖旧条）" : "入库");
      b1.onclick = () => decideEvo(p.id, "update");
      bar.appendChild(b1);
      if (cfs.length) {
        const b2 = el("button", "ghost", "并存（旧条打标）");
        b2.onclick = () => decideEvo(p.id, "coexist");
        bar.appendChild(b2);
      }
      const b3 = el("button", "ghost", "丢弃");
      b3.onclick = () => decideEvo(p.id, "drop");
      bar.appendChild(b3);
      card.appendChild(bar);
      box.appendChild(card);
    });

    // 快照历史（回滚入口）
    const snaps = EVO.snapshots || [];
    if ($("evoSnapN")) $("evoSnapN").textContent = snaps.length ? snaps.length + " 份" : "0";
    const sb = $("evoSnaps");
    if (sb) {
      sb.innerHTML = "";
      if (!snaps.length) {
        sb.appendChild(el("div", "evoEmpty", "还没有快照。入库任何一条规律时会自动拍一份。"));
      }
      snaps.slice(0, 12).forEach((s) => {
        const row = el("div", "evoSnapRow");
        row.appendChild(el("span", "mono", s.id));
        row.appendChild(el("span", "dim", s.tag === "prerollback" ? "回滚前备份" :
          (s.note || s.tag || "")));
        row.appendChild(el("span", "dim mono", (s.n_files || 0) + " 文件"));
        const rb = el("button", "mini", "回滚到这份");
        rb.onclick = () => rollbackEvo(s.id);
        row.appendChild(rb);
        sb.appendChild(row);
      });
    }
  }

  async function decideEvo(id, decision) {
    try {
      const r = await post("/api/evolve/confirm", { id: id, decision: decision });
      if (!r.ok) return toast(r.error || "处理失败", "bad");
      toast(r.msg || "已处理");
      await loadEvolve();
      if (decision !== "drop") await loadScriptLib();
    } catch (e) { toast(e.message, "bad"); }
  }

  async function rollbackEvo(sid) {
    modal("回滚到这份快照",
      `<p>会把 <code>${esc(sid)}</code> 里的文件原样拷回去。</p>
       <p class="dim">回滚前会先给现状再拍一份（prerollback），滚错了还能滚回来。</p>`,
      async () => {
        closeModal();
        try {
          const r = await post("/api/evolve/rollback", { snapshot: sid });
          if (!r.ok) return toast(r.error || "回滚失败", "bad");
          toast("已回滚 " + (r.restored || []).length + " 个文件");
          await loadEvolve();
          await loadScriptLib();
        } catch (e) { toast(e.message, "bad"); }
      });
  }

  function paintScriptLib() {
    const box = $("scriptList");
    if (!box) return;
    const items = (ST.scriptLib && ST.scriptLib.items) || [];
    box.innerHTML = "";
    if (!items.length) {
      const d = el("div", "copyEmpty",
        "还没有文案规则。点「＋ 新增文案规则」建一条，或者点上方「蒸馏文案」从对标转写稿归纳一套。");
      box.appendChild(d);
      return;
    }

    // 按赛道分组：不同账号/赛道各自一套规则，互不污染
    const groups = {};
    items.forEach((x) => {
      const k = x.niche || "通用";
      (groups[k] = groups[k] || []).push(x);
    });

    Object.keys(groups).sort().forEach((niche) => {
      const lst = groups[niche];
      const gh = el("div", "slGroup");
      gh.appendChild(el("span", "slGNiche", niche));
      gh.appendChild(el("span", "slGN mono", lst.length + " 条"));
      box.appendChild(gh);

      lst.forEach((x) => {
        const card = el("div", "scriptCard" + (x.mounted ? " on" : ""));
        const head = el("div", "scHead");
        const chk = el("input"); chk.type = "checkbox"; chk.className = "chk";
        chk.checked = !!x.mounted;
        chk.title = "勾上 = 这次生成脚本时用这条规则";
        chk.onchange = async (ev) => {
          ev.stopPropagation();
          try {
            const r = await post("/api/scriptlib/mount", { id: x.id, on: chk.checked });
            ST.scriptLib = r; paintScriptLib();
          } catch (e) { toast(e.message, "bad"); }
        };
        head.appendChild(chk);
        head.appendChild(el("b", null, x.name || x.id));
        const itN = (x.iterations || []).length;
        head.appendChild(el("span", "bd", itN ? "已迭代 " + itN + " 次" : "未迭代"));
        const sp = el("div", "spacer");
        head.appendChild(sp);
        const itBtn = el("button", "mini", "喂一条");
        itBtn.title = "投喂一条新对标/数据反馈，让规则迭代";
        itBtn.onclick = (ev) => {
          ev.stopPropagation();
          iterateScriptFlow(x);
        };
        head.appendChild(itBtn);
        const rm = el("button", "mini", "✕");
        rm.title = "从规则库移除（不删磁盘文件）";
        rm.onclick = async (ev) => {
          ev.stopPropagation();
          try {
            const r = await post("/api/scriptlib/remove", { id: x.id });
            ST.scriptLib = r; paintScriptLib(); toast("已移除");
          } catch (e) { toast(e.message, "bad"); }
        };
        head.appendChild(rm);
        card.appendChild(head);

        if (x.desc) card.appendChild(el("div", "scDesc", x.desc));
        if (x.rule_file) {
          const rf = el("div", "scRule mono", x.rule_file.length > 130
            ? x.rule_file.slice(0, 130) + "…" : x.rule_file);
          card.appendChild(rf);
        }
        // 迭代历史：这是"持续升级"的证据
        const its = x.iterations || [];
        if (its.length) {
          const ih = el("div", "scIterHead", "迭代记录");
          card.appendChild(ih);
          const il = el("div", "scIterList");
          its.slice(-4).reverse().forEach((t) => {
            const row = el("div", "scIter");
            row.appendChild(el("span", "scIterAt mono", (t.at || "").slice(5, 16)));
            row.appendChild(el("span", "scIterNote", t.note || ""));
            il.appendChild(row);
          });
          card.appendChild(il);
        }
        card.onmouseenter = (ev) => showHover({
          name: x.name, kind: "copy", desc: x.desc,
          code: x.rule_file, source: x.source,
          sample: [],
        }, ev);
        card.onmouseleave = hideHover;
        box.appendChild(card);
      });
    });
  }

  /* 投喂一条：新对标文案 or 账号数据反馈 → 追加迭代记录 */
  function iterateScriptFlow(rule) {
    modal("喂一条给「" + (rule.name || rule.id) + "」", `
      <p>每次投喂都会往这条规则里追加一条迭代记录，规则越喂越准。</p>
      <div class="dim" style="margin:10px 0 5px;font-size:13px">这次喂什么</div>
      <textarea class="editor" id="miNote" placeholder="例：投喂了「某财经博主 3 条新片」的转写稿，发现他开场固定先报一个数字…"
        style="min-height:88px"></textarea>
      <div class="dim" style="margin:10px 0 5px;font-size:13px">证据（原文/数据，可选）</div>
      <textarea class="editor mono" id="miEv" placeholder="粘贴关键原文片段，或这条片子的播放/完播数据"
        style="min-height:70px"></textarea>`,
      async () => {
        const note = ($("miNote").value || "").trim();
        if (!note) return toast("写点这次喂了什么", "bad");
        try {
          const r = await post("/api/scriptlib/iterate", {
            id: rule.id, note, evidence: ($("miEv").value || "").trim(),
          });
          closeModal();
          ST.scriptLib = r; paintScriptLib();
          toast("已记一次迭代");
        } catch (e) { toast(e.message, "bad"); }
      }, "记录");
  }

  /* 新增文案规则 */
  function addScriptRuleFlow() {
    modal("新增文案规则", `
      <p>一条规则 = 一种写作套路，服务脚本生成。与剪辑风格无关。</p>
      <div class="row" style="margin-top:10px"><span class="lbl">赛道</span>
        <input class="inp" id="mrNiche" placeholder="如：财经 / 生活 / 知识 / 通用" style="flex:1"></div>
      <div class="row"><span class="lbl">规则名</span>
        <input class="inp" id="mrName" placeholder="如：数据开场 + 反常识转折" style="flex:1"></div>
      <div class="row"><span class="lbl">说明</span>
        <input class="inp" id="mrDesc" placeholder="一句话说清这条规则解决什么问题" style="flex:1"></div>
      <div class="dim" style="margin:9px 0 4px;font-size:13px">规则内容</div>
      <textarea class="editor mono" id="mrRule" placeholder="写清楚：什么场景用、怎么套、例子是什么"
        style="min-height:110px"></textarea>`,
      async () => {
        const name = ($("mrName").value || "").trim();
        if (!name) return toast("规则名必填", "bad");
        try {
          const r = await post("/api/scriptlib/save", {
            item: {
              name,
              niche: ($("mrNiche").value || "通用").trim(),
              desc: ($("mrDesc").value || "").trim(),
              rule_file: $("mrRule").value,
              source: "手动创建",
            },
          });
          closeModal();
          ST.scriptLib = r; paintScriptLib();
          toast("规则已加入");
        } catch (e) { toast(e.message, "bad"); }
      }, "加入");
  }

  /* ═══════════ 零件库 ═══════════
     零件是原子：文案 / 动效 / 版式。风格由零件组合。 */
  ST.partTab = ST.partTab || "all";

  function paintParts() {
    const box = $("partList");
    if (!box) return;
    const raw = (ST.parts && ST.parts.items) || [];
    // 2026-11-27 13:22 他质疑「弃用了还在库里」——渲染端早已跳过 dropped
    //（rebuild_js），UI 也要同步隐藏，弃用才是真弃用。留档在注册表可恢复。
    const all = raw.filter((x) => x.status !== "dropped" && x.status !== "archived");
    const agg = (ST.parts && ST.parts.tagAgg) || {};
    // 与后端 _tag_agg 同口径：条目无 tags 按「未归类」算
    const tagsOf = (x) => (Array.isArray(x.tags) && x.tags.length) ? x.tags : ["未归类"];
    // 当前页签可能已被 Agent 改名/合并掉，回落「全部」
    if (ST.partTab !== "all" && !agg[ST.partTab]) ST.partTab = "all";
    const list = ST.partTab === "all"
      ? all : all.filter((x) => tagsOf(x).includes(ST.partTab));
    // 2026-11-27 14:39：规格卡（code 是参数说明 JSON、渲染端画不出）后端已不再返回，
    // 这里把被隐藏的张数如实告知——防他以为零件凭空少了。
    const _shNum = (ST.parts && ST.parts.spec_hidden) || 0;
    if ($("partCount")) {
      $("partCount").textContent = (all.length ? all.length + " 个" : "")
        + (_shNum ? "　（+ 规格卡 " + _shNum + " 张不可渲染，已隐藏）" : "");
      $("partCount").title = _shNum
        ? "另有 " + _shNum + " 张反拆规格卡：只有参数说明、没有可执行代码，渲染端画不出来，所以不摆进库。"
          + "需要它的画面效果时，让总调度 convert_spec 传规格卡 id 现场转成试验件。"
        : "";
      // 配方库子视图徽标（S13）：同数
      if ($("partCount2")) $("partCount2").textContent = all.length ? all.length : "";
    }

    /* 页签动态生成（2026-11-26 拍板：分类不预设）+ 收起机制（2026-11-27 他拍板）：
       默认只摆一个「全部」；鼠标移到「全部」上弹出悬浮面板，里面是其余全部标签，
       点选后该标签以 chip 形式出现在「全部」后面（再点一下取消）。
       标签一多就把重要内容全挡掉的问题就此了结——窗口有限，标签得让位给内容。 */
    const tabsBox = $("partTabs");
    if (tabsBox) {
      tabsBox.innerHTML = "";
      const mk = (k, label, n) => {
        const b = el("button", "mbtn" + (ST.partTab === k ? " on" : ""));
        b.dataset.k = k;
        // 标签名来自数据（Agent 可写），走 textContent 防注入
        b.appendChild(el("span", null, label));
        b.appendChild(el("span", "mono", String(n)));
        b.onclick = (e) => { e.stopPropagation(); ST.partTab = k; paintParts(); };
        return b;
      };
      tabsBox.appendChild(mk("all", "全部", all.length));
      // 当前选中的标签（非全部）→ chip 显示在「全部」后面，点它取消筛选
      if (ST.partTab !== "all") {
        const chip = mk("all", ST.partTab, agg[ST.partTab] ?? 0);
        chip.classList.add("pkChipOn");
        chip.title = "点击取消筛选，回到全部";
        tabsBox.appendChild(chip);
      }
      // 其余标签收进悬浮面板：挂在「全部」按钮的悬停态上
      const otherTags = Object.keys(agg).filter((t) => t !== ST.partTab);
      if (otherTags.length) {
        const wrap = el("div", "pkMoreWrap");
        const panel = el("div", "pkMorePanel");
        panel.appendChild(el("div", "pkMoreTitle", "按标签筛选（单选）"));
        otherTags.forEach((t) => panel.appendChild(mk(t, t, agg[t])));
        wrap.appendChild(panel);
        tabsBox.appendChild(wrap);
        tabsBox.classList.add("pkHasMore");
        tabsBox.onmouseenter = () => wrap.classList.add("show");
        tabsBox.onmouseleave = () => wrap.classList.remove("show");
      }
    }

    box.innerHTML = "";
    if (!list.length) {
      const d = el("div", "partEmpty",
        "这一类还没零件。跑一次「反拆视觉」或「蒸馏文案」会自动产出，也可以点「＋ 新零件」自己写。");
      box.appendChild(d);
      return;
    }
    const pend = ST.pending || [];
    list.forEach((p) => {
      const picked = pend.includes(p.id);
      const card = el("div", "partCard" + (picked ? " picked" : ""));
      const head = el("div", "ptHead");
      head.appendChild(el("b", null, p.name || p.id));
      if (p.tags && p.tags.length) {
        p.tags.slice(0, 2).forEach((t) => head.appendChild(el("span", "ptTag", t)));
      }
      const sp = el("div", "spacer");
      head.appendChild(sp);
      if (p.used_by && p.used_by.length) {
        head.appendChild(el("span", "ptUsed", p.used_by.length + " 风格"));
      }
      // 正式零件的弃用入口（2026-11-27 他拍板）：试验件有转正/弃用，
      // 正式件以前删无可删——现在卡片右上角一个 ✕，点了弹确认，走 /api/parts/remove。
      if (!p.trial_status) {
        const bRm = el("button", "ptRm", "✕");
        bRm.title = "弃用：把「" + (p.name || p.id) + "」从正式库删除";
        bRm.onclick = (e) => {
          e.stopPropagation();          // 别触发卡片本身的「放进待选」
          modal("弃用正式零件",
            "<p>把 <b>" + (p.name || p.id) + "</b> 从正式零件库删除？</p>" +
            "<p class='dim'>删除后编排清单里不再出现。若它是试验件转正来的，注册表仍有底档可追溯。</p>",
            async () => {
              try {
                await post("/api/parts/remove", { id: p.id });
                closeModal();
                toast("已从正式库删除", "ok");
                api("/api/parts").then((rr) => { ST.parts = rr; paintParts(); }).catch(() => {});
              } catch (err) { toast("删除失败：" + err.message, "bad"); }
            }, "删除");
        };
        head.appendChild(bRm);
      }
      head.appendChild(el("span", "ptAdd", picked ? "✓" : "＋"));
      card.appendChild(head);

      /* 试验件状态行（2026-11-27 P1）：库里直接转正/弃用，清洗零件库不用等成片 */
      if (p.trial_status) {
        const tr = el("div", "ptTrial");
        const stCn = { trial: "试验中", official: "已转正" }[p.trial_status] || p.trial_status;
        tr.appendChild(el("span", "ptTrialBadge st-" + p.trial_status, stCn));
        const bOk = el("button", "ptTrialBtn ok", "✓ 转正");
        const bNo = el("button", "ptTrialBtn no", "✕ 弃用");
        bOk.onclick = async () => {
          bOk.disabled = bNo.disabled = true;
          const r = await post("/api/trial/promote", { id: p.id, note: "从零件库面板转正", shot: "library", task: ST.curId || "" }).catch(() => null);
          toast(r && r.ok ? "已转正入库——总调度后续编排可直接用" : "转正失败", r && r.ok ? "ok" : "bad");
          api("/api/parts").then((rr) => { ST.parts = rr; paintParts(); }).catch(() => {});
        };
        bNo.onclick = async () => {
          bNo.disabled = bOk.disabled = true;
          const r = await post("/api/trial/drop", { id: p.id, reason: "零件库面板人工清洗", task: ST.curId || "" }).catch(() => null);
          toast(r && r.ok ? "已弃用（注册表留档）" : "弃用失败", r && r.ok ? "ok" : "bad");
          api("/api/parts").then((rr) => { ST.parts = rr; paintParts(); }).catch(() => {});
        };
        // 已转正的不再摆「✓转正」按钮（摆着点了也没动作，他 02:37 报的「没有下一步」）：
        // 状态徽标已示「已转正」，保留弃用入口供反悔。
        if (p.trial_status !== "official") tr.appendChild(bOk);
        tr.appendChild(bNo);
        card.appendChild(tr);
      }

      // ★★★ 可视化预览放最前，这是组件卡的主体，不是装饰。
      // 用户定的核心（2026-11-23）：「组件库的核心是可视化……只有可视化
      // 才能让用户有好的体验感，我们目前的都是代码描述和文字描述」。
      // 所以顺序是：预览图 → 名字 → 参数 → 代码（代码最后，是给 AI 看的不是给眼睛看的）。
      //
      // 优先用自动生成的组件预览（p.thumb），那是把组件真跑一遍拍的；
      // 没有才退回旧的人工案例图（p.sample），两者语义不同，标注也要不同。
      if (p.thumb) {
        const wrap = el("div", "ptThumbWrap");
        const im = el("img", "ptThumb");
        im.src = p.thumb;
        im.loading = "lazy";
        im.alt = p.name || p.id;
        wrap.appendChild(im);
        // 悬停播一个「动起来」的提示：静态图看不出动效，至少让人知道这不是张图
        wrap.appendChild(el("span", "ptThumbTag", "预览"));
        // 2026-11-27 13:05 他拍板：卡内预览图太小——点演示图弹出可关闭的大浮窗，
        // 放大整张零件卡方便查看
        wrap.style.cursor = "zoom-in";
        wrap.onclick = (ev) => { ev.stopPropagation(); openPartZoom(p); };
        card.appendChild(wrap);
      } else {
        const sm = p.sample || [];
        if (sm.length) {
          const strip = el("div", "ptSamples");
          sm.slice(0, 3).forEach((f) => {
            const url = String(f).startsWith("/") || String(f).startsWith("http")
              ? f : "/library-file?rel=" + encodeURIComponent(f);
            const im = el("img", "ptSample");
            im.src = url;
            im.loading = "lazy";
            strip.appendChild(im);
          });
          card.appendChild(strip);
        } else {
          // 没预览就是没预览，如实说 —— 别拿代码块假装成"图"
          card.appendChild(el("div", "ptNoSample",
            "还没有预览图（跑 node engine/gen_thumbs.js 生成）"));
        }
      }

      if (p.desc) card.appendChild(el("div", "ptDesc", p.desc));

      // 来源 + 适用（用户要的：标明来源类型、适合什么赛道/选题/视频）
      const meta = [];
      if (p.source_kind) meta.push("来源：" + p.source_kind);
      if (p.fit_track && p.fit_track.length) meta.push("赛道：" + p.fit_track.join("/"));
      if (p.fit_topic) meta.push("选题：" + p.fit_topic);
      if (meta.length) card.appendChild(el("div", "ptMeta", meta.join(" · ")));

      // 2026-11-27 12:55 他拍板：零件卡有动效 GIF 预览，悬浮窗多余——不绑了。
      // （文案规则卡仍用 showHover 看全文，它没有 GIF。）
      // 2026-11-27 他拍板：单击零件卡 = 卡片进挂起条（引用标签），写意见一起发；
      // 双击 = 打开放大浮窗看大图。单击延迟 260ms 区分双击。
      let refClickTimer = null;
      card.onclick = () => {
        if (refClickTimer) { clearTimeout(refClickTimer); refClickTimer = null; openPartZoom(p); return; }
        refClickTimer = setTimeout(() => {
          refClickTimer = null;
          addChatRef({ id: p.id, name: p.name || "", kindLabel: "零件" });
        }, 260);
      };
      box.appendChild(card);
    });
    paintPending();
  }

  /* ═══ 零件放大浮窗：点卡片演示图弹出，看大图 ═══
     2026-11-27 13:05 他拍板：卡内缩略图太小看不清——弹全屏遮罩放大整张零件卡，
     可关闭（✕ / 点遮罩 / Esc）。 */
  function openPartZoom(p) {
    // 已开着就先收（防叠加）
    closePartZoom();
    const ov = el("div", "partZoomOv");
    ov.style.cssText = "position:fixed;inset:0;z-index:9990;background:rgba(15,18,24,.58);"
      + "display:flex;align-items:center;justify-content:center;padding:28px";
    const card = el("div", "partZoomCard");
    card.style.cssText = "background:var(--bg,#fff);border-radius:14px;max-width:720px;width:100%;"
      + "max-height:calc(100vh - 56px);overflow:auto;box-shadow:0 18px 60px rgba(0,0,0,.35);padding:16px 18px";
    // 头部：名 + 类型 + ✕
    const head = el("div", "pzHead");
    head.style.cssText = "display:flex;align-items:center;gap:8px;margin-bottom:10px";
    head.appendChild(el("b", null, p.name || p.id));
    const KD = { copy: "文案", motion: "动效", layout: "版式" };
    if (p.kind) head.appendChild(el("span", "hcKind", KD[p.kind] || p.kind));
    if (p.trial_status) {
      const st = p.trial_status === "official" ? "已转正" : "试验件";
      head.appendChild(el("span", "tagK", st));
    }
    const sp = el("div"); sp.style.cssText = "flex:1";
    head.appendChild(sp);
    const x = el("button", "mini", "✕ 关闭");
    x.style.cssText = "cursor:pointer";
    x.onclick = closePartZoom;
    head.appendChild(x);
    card.appendChild(head);
    // 大图（gif 直接动起来）
    const im = el("img", "pzImg");
    im.src = p.thumb;
    im.style.cssText = "width:100%;border-radius:8px;background:#0b0e13;display:block";
    im.alt = p.name || p.id;
    card.appendChild(im);
    // 描述 + 来源 meta + id
    if (p.desc) {
      const d = el("div", "ptDesc", p.desc);
      d.style.cssText = "margin-top:10px";
      card.appendChild(d);
    }
    const meta = [];
    if (p.source_kind) meta.push("来源：" + p.source_kind);
    if (p.source) meta.push(p.source);
    if (p.fit_track && p.fit_track.length) meta.push("赛道：" + p.fit_track.join("/"));
    if (p.fit_topic) meta.push("选题：" + p.fit_topic);
    if (p.used_by && p.used_by.length) meta.push("已用于：" + p.used_by.join(" / "));
    if (meta.length) {
      const m = el("div", "ptMeta", meta.join(" · "));
      m.style.cssText = "margin-top:6px";
      card.appendChild(m);
    }
    const idRow = el("div", "dim mono", p.id);
    idRow.style.cssText = "margin-top:8px;font-size:11px";
    card.appendChild(idRow);
    ov.appendChild(card);
    // 点遮罩空白处关闭；Esc 关闭
    ov.onclick = (ev) => { if (ev.target === ov) closePartZoom(); };
    ov._esc = (ev) => { if (ev.key === "Escape") closePartZoom(); };
    document.addEventListener("keydown", ov._esc);
    document.body.appendChild(ov);
    ov._card = card;
  }
  function closePartZoom() {
    const ov = document.querySelector(".partZoomOv");
    if (!ov) return;
    if (ov._esc) document.removeEventListener("keydown", ov._esc);
    ov.remove();
  }

  /* ═══ 悬停浮窗预览：鼠标停在零件上就弹，跟鼠标走 ═══
     解决"不知道选的是啥"：不用点开、不用切面板，移上去就能看全文。 */
  let hoverTimer = null;
  let hoverHideTimer = null;
  let tplHoverSeq = 0;      // 文件内容异步回包的作废序号
  function showHover(p, ev) {
    clearTimeout(hoverTimer);
    clearTimeout(hoverHideTimer);   // 上一张的收尾宽限作废，别把新浮窗收了
    hoverTimer = setTimeout(() => {
      const hc = $("hoverCard");
      if (!hc) return;
      hc.innerHTML = "";
      const head = el("div", "hcHead");
      head.appendChild(el("b", null, p.name || p.id));
      const KD = { copy: "文案", motion: "动效", layout: "版式" };
      head.appendChild(el("span", "hcKind", KD[p.kind] || p.kind));
      hc.appendChild(head);
      if (p.desc) hc.appendChild(el("div", "hcDesc", p.desc));
      if (p.code) hc.appendChild(el("pre", "hcCode mono", p.code));
      if (p.source) hc.appendChild(el("div", "hcSrc", "来源：" + p.source));
      if (p.used_by && p.used_by.length) {
        hc.appendChild(el("div", "hcSrc", "已用于：" + p.used_by.join(" / ")));
      }
      // 示例图
      const sm = p.sample || [];
      if (sm.length) {
        const fl = el("div", "hcFrames");
        sm.slice(0, 3).forEach((f) => {
          const src = typeof f === "string" ? f : (f.url || "");
          if (!src) return;
          if (/mp4|webm|mov/.test(src)) {
            const v = el("video"); v.src = src; v.muted = true; v.loop = true;
            v.autoplay = true; v.style.cssText = "width:120px;border-radius:5px";
            fl.appendChild(v);
          } else {
            const im = el("img"); im.src = src; im.loading = "lazy";
            im.style.cssText = "width:120px;height:68px;object-fit:cover;border-radius:5px";
            fl.appendChild(im);
          }
        });
        hc.appendChild(fl);
      }
      // 定位：跟鼠标，但不出屏
      hc.style.display = "block";
      const mw = 340, mh = hc.offsetHeight || 200;
      let x = ev.clientX + 16, y = ev.clientY + 12;
      if (x + mw > window.innerWidth - 12) x = ev.clientX - mw - 16;
      if (y + mh > window.innerHeight - 12) y = window.innerHeight - mh - 12;
      hc.style.left = Math.max(8, x) + "px";
      hc.style.top = Math.max(8, y) + "px";
    }, 260);   // 260ms 延迟：扫过去不会乱弹
  }
  function hideHover() {
    // 2026-11-27 修：浮窗已改成可交互（能滚/能选中复制），不能在离开源卡片的瞬间秒收——
    // 否则鼠标还没滑进浮窗它就没了。给 160ms 宽限，mouse 进了浮窗就取消关闭（见 hideHoverNow）。
    clearTimeout(hoverTimer);
    tplHoverSeq++;          // 作废还没回来的文件内容请求，免得盖到别的行上
    clearTimeout(hoverHideTimer);
    hoverHideTimer = setTimeout(hideHoverNow, 160);
  }
  function hideHoverNow() {
    clearTimeout(hoverHideTimer);
    const hc = $("hoverCard");
    if (hc) { hc.style.display = "none"; hc.innerHTML = ""; }
  }
  // 浮窗本体：进来 = 留住（滚内容/复制文字），离开 = 收。只绑一次（innerHTML 清空不影响 hc 自身监听）
  {
    const hcb = $("hoverCard");
    if (hcb) {
      hcb.addEventListener("mouseenter", () => clearTimeout(hoverHideTimer));
      hcb.addEventListener("mouseleave", hideHoverNow);
    }
  }

  /* 浮窗定位：跟鼠标走，但不许出屏。三个 show*Hover 共用，别各写一遍 */
  function placeHover(hc, ev) {
    hc.style.display = "block";
    const mw = 340, mh = hc.offsetHeight || 200;
    let x = ev.clientX + 16, y = ev.clientY + 12;
    if (x + mw > window.innerWidth - 12) x = ev.clientX - mw - 16;
    if (y + mh > window.innerHeight - 12) y = window.innerHeight - mh - 12;
    hc.style.left = Math.max(8, x) + "px";
    hc.style.top = Math.max(8, y) + "px";
  }

  /* 风格卡浮窗：这个风格里到底装了什么。
     用户 2026-11-24 要求「风格库这些卡片也要预览，平常不显现，移上去才显现」。 */
  function showStyleHover(x, ev) {
    clearTimeout(hoverTimer);
    hoverTimer = setTimeout(() => {
      const hc = $("hoverCard");
      if (!hc) return;
      hc.innerHTML = "";
      const head = el("div", "hcHead");
      head.appendChild(el("b", null, x.name || x.id));
      const np = (x.parts || []).length;
      head.appendChild(el("span", "hcKind", np ? `${np} 零件` : "没有零件"));
      hc.appendChild(head);
      if (x.desc) hc.appendChild(el("div", "hcDesc", x.desc));

      // 把零件 id 翻成名字：用户认「上浮淡入」，不认 mt_enter_up
      const byId = {};
      ((ST.parts && ST.parts.items) || []).forEach((p) => { byId[p.id] = p; });
      const pl = (x.parts || []).map((id) => byId[id]).filter(Boolean);
      const KIND_CN = { motion: "动效", layout: "版式", color: "配色", type: "字体",
                        light: "打光", bg: "背景", aesthetic: "审美", sound: "声音" };
      if (pl.length) {
        const pb = el("div", "hcParts");
        pl.forEach((p) => {
          const row = el("div", "hcPartRow");
          row.appendChild(el("span", "hcPartK", KIND_CN[p.kind] || p.kind));
          row.appendChild(el("span", "hcPartN", p.name || p.id));
          pb.appendChild(row);
        });
        hc.appendChild(pb);
      }
      const nr = (x.rules || []).length, nc = (x.codes || []).length;
      if (nr || nc) {
        hc.appendChild(el("div", "hcSrc", `还带 ${nr} 条写作规则 · ${nc} 份代码`));
      }
      if (!pl.length && !nr && !nc) {
        hc.appendChild(el("div", "hcSrc", "这个是空的：去左边零件库挑几个挂进来，或点「＋ 新建风格」后往里加。"));
      }

      const frames = x.sample_frames || [];
      if (frames.length) {
        const fl = el("div", "hcFrames");
        frames.slice(0, 4).forEach((f) => {
          const src = (f && f.url) || (typeof f === "string" ? f : "");
          if (!src) return;
          const im = el("img");
          im.src = src; im.loading = "lazy";
          im.style.cssText = "width:120px;height:68px;object-fit:cover;border-radius:5px";
          fl.appendChild(im);
        });
        if (fl.childNodes.length) hc.appendChild(fl);
      }
      if (x.source) hc.appendChild(el("div", "hcSrc", "来源：" + x.source));
      hc.appendChild(el("div", "hcSrc", "卡片上的勾选框 = 本任务用不用它"));
      placeHover(hc, ev);
    }, 260);
  }

  /* 模板源码文件浮窗：先瞄一眼前几行，再决定要不要点开读全文。
     用户 2026-11-24 要求「这个位置（模板库文件列表）也要预览」。 */
  function showTplFileHover(f, ev) {
    clearTimeout(hoverTimer);
    const seq = ++tplHoverSeq;
    hoverTimer = setTimeout(async () => {
      const hc = $("hoverCard");
      if (!hc) return;
      hc.innerHTML = "";
      const head = el("div", "hcHead");
      head.appendChild(el("b", null, String(f.rel || "").split("/").pop()));
      head.appendChild(el("span", "hcKind", (f.size / 1024).toFixed(1) + "k"));
      hc.appendChild(head);
      hc.appendChild(el("div", "hcSrc mono", f.rel));
      const pre = el("pre", "hcCode mono", "读取中…");
      pre.style.maxHeight = "250px";
      pre.style.overflow = "auto";
      hc.appendChild(pre);
      hc.appendChild(el("div", "hcSrc", "点这一行看全文"));
      placeHover(hc, ev);
      try {
        const r = await api("/api/template/file?rel=" + encodeURIComponent(f.rel));
        if (seq !== tplHoverSeq) return;      // 鼠标已经移到别的行，这次结果丢掉
        const lines = String(r.text || "").split("\n");
        pre.textContent = lines.slice(0, 24).join("\n") + (lines.length > 24 ? "\n…" : "");
        placeHover(hc, ev);
      } catch (e) {
        if (seq === tplHoverSeq) pre.textContent = "读不出来：" + (e.message || e);
      }
    }, 260);
  }

  /* 素材文件浮窗预览：图片直接给大图，视频给首帧+可播，其它给路径与大小 */
  function showFileHover(m, f, ev) {
    clearTimeout(hoverTimer);
    hoverTimer = setTimeout(() => {
      const hc = $("hoverCard");
      if (!hc) return;
      hc.innerHTML = "";
      const head = el("div", "hcHead");
      head.appendChild(el("b", null, f.name));
      const KDCN = { image: "图片", video: "视频", audio: "音频", text: "文本" };
      head.appendChild(el("span", "hcKind", KDCN[f.kind] || f.kind || "文件"));
      hc.appendChild(head);
      hc.appendChild(el("div", "hcSrc",
        (f.kind === "image" ? fmtSize(f.size) : fmtSize(f.size)) + " · " + (f.mtime || "")));

      const url = "/mount/" + m.id + "/" + encodeURI(f.rel);
      if (f.kind === "image") {
        const im = el("img");
        im.src = url; im.loading = "lazy";
        im.style.cssText = "width:100%;max-height:200px;object-fit:contain;border-radius:6px;"
          + "background:var(--stageDeep);margin-top:7px";
        hc.appendChild(im);
      } else if (f.kind === "video") {
        const v = el("video");
        v.src = url; v.muted = true; v.preload = "metadata";
        v.style.cssText = "width:100%;max-height:200px;border-radius:6px;margin-top:7px";
        hc.appendChild(v);
      } else if (f.kind === "audio") {
        const a = el("audio");
        a.src = url; a.controls = true;
        a.style.cssText = "width:100%;margin-top:7px";
        hc.appendChild(a);
      }
      hc.appendChild(el("div", "hcSrc mono", f.rel));

      hc.style.display = "block";
      const mw = 320, mh = hc.offsetHeight || 200;
      let x = ev.clientX + 16, y = ev.clientY + 12;
      if (x + mw > window.innerWidth - 12) x = ev.clientX - mw - 16;
      if (y + mh > window.innerHeight - 12) y = window.innerHeight - mh - 12;
      hc.style.left = Math.max(8, x) + "px";
      hc.style.top = Math.max(8, y) + "px";
    }, 220);
  }

  /* ═══ 待选区：点零件进来，攒够就存成风格 ═══ */
  ST.pending = ST.pending || [];

  function togglePending(pid) {
    const i = ST.pending.indexOf(pid);
    if (i >= 0) ST.pending.splice(i, 1);
    else ST.pending.push(pid);
    paintParts();
  }

  function paintPending() {
    const box = $("pendingList");
    if (!box) return;
    const all = (ST.parts && ST.parts.items) || [];
    const sel = ST.pending.map((id) => all.find((x) => x.id === id)).filter(Boolean);
    if ($("pendingCount")) $("pendingCount").textContent = sel.length || "0";
    const hint = $("pendHint");
    if (hint) hint.style.display = sel.length ? "none" : "";
    box.innerHTML = "";

    const KD = { copy: "文案", motion: "动效", layout: "版式" };
    ["copy", "motion", "layout"].forEach((k) => {
      const lst = sel.filter((x) => x.kind === k);
      const g = el("div", "pendGroup");
      const gh = el("div", "pendGHead");
      gh.appendChild(el("span", null, KD[k]));
      gh.appendChild(el("span", "bd", lst.length));
      g.appendChild(gh);
      if (!lst.length) {
        g.appendChild(el("div", "pendGEmpty", "这一类还没选"));
      }
      lst.forEach((p) => {
        const row = el("div", "pendItem");
        row.appendChild(el("span", "pdName", p.name || p.id));
        const rm = el("span", "pdX", "✕");
        rm.title = "从待选移除";
        rm.onclick = (ev) => {
          ev.stopPropagation();
          ST.pending = ST.pending.filter((x) => x !== p.id);
          paintParts();
        };
        row.appendChild(rm);
        row.onmouseenter = (ev) => showHover(p, ev);
        row.onmouseleave = hideHover;
        g.appendChild(row);
      });
      box.appendChild(g);
    });
    if ($("btnMakeStyle")) {
      $("btnMakeStyle").disabled = !sel.length;
      $("btnMakeStyle").style.opacity = sel.length ? "1" : ".45";
    }
  }

  /* ═══ 新增风格：先要名称和说明，再落盘 ═══ */
  function makeStyleFlow() {
    const sel = ST.pending || [];
    if (!sel.length) return toast("先从左边挑几个零件", "bad");
    const all = (ST.parts && ST.parts.items) || [];

    // 如果是从已存风格点「继续加零件」进来的，直接存回那个风格
    if (ST.styleEditing) {
      const st = ((ST.styles && ST.styles.items) || []).find((x) => x.id === ST.styleEditing);
      if (st) {
        modal("保存到当前风格", `
          <p>把 <b>${sel.length}</b> 个零件存回「${esc(st.name || st.id)}」。</p>
          <div class="pendPreview">
            ${sel.map((id) => {
              const p2 = all.find((x) => x.id === id);
              return '<span class="ppTag">' + esc(p2 ? (p2.name || p2.id) : id) + '</span>';
            }).join("")}
          </div>`,
          async () => {
            try {
              const r = await post("/api/styles/parts", { id: st.id, parts: sel.slice() });
              closeModal();
              ST.styles = r; ST.pending = []; ST.styleEditing = null;
              ST.styleOpen = st.id;
              paintParts(); paintStyles();
              toast("已保存到风格：" + (st.name || st.id));
            } catch (e) { toast(e.message, "bad"); }
          }, "保存");
        return;
      }
      ST.styleEditing = null;
    }
    const names = sel.map((id) => {
      const p = all.find((x) => x.id === id);
      return p ? (p.name || p.id) : id;
    });

    modal("新增风格文件", `
      <p>把选好的 <b>${sel.length}</b> 个零件存成一套风格，落在本机 <code>rules/</code> 与索引里，之后能反复调用。</p>
      <div class="pendPreview">
        ${names.map((n) => '<span class="ppTag">' + esc(n) + "</span>").join("")}
      </div>
      <div class="row" style="margin-top:12px"><span class="lbl">风格名称</span>
        <input class="inp" id="msName" placeholder="如：财经口播 · 硬核蓝" style="flex:1"></div>
      <div class="row"><span class="lbl">风格说明</span>
        <input class="inp" id="msDesc" placeholder="一句话说清适合什么片子" style="flex:1"></div>
      <div class="dim" style="margin-top:10px;font-size:13px;line-height:1.7">
        名称和说明都是必填。说明写清楚，以后 AI 才知道什么时候该用它。
      </div>`,
      async () => {
        const name = ($("msName").value || "").trim();
        const desc = ($("msDesc").value || "").trim();
        if (!name) return toast("风格名称必填", "bad");
        if (!desc) return toast("风格说明必填", "bad");
        try {
          const r = await post("/api/styles/save", {
            item: { name, desc, parts: sel.slice(), source: "手动组合" },
          });
          closeModal();
          ST.styles = r;
          ST.pending = [];
          const pid = r.item && r.item.id;
          if (pid) {
            try { await post("/api/styles/mount", { id: pid, on: true }); } catch (e) {}
            const r2 = await api("/api/styles");
            ST.styles = r2;
          }
          paintParts();
          paintStyles();
          toast("风格已存：" + name);
        } catch (e) { toast(e.message, "bad"); }
      }, "保存风格");
  }

  const PART_KIND_CN = { copy: "文案", motion: "动效", layout: "版式" };

  /* 新零件 */
  function addPartFlow() {
    modal("新建零件", `
      <p>零件是原子，能被多个风格复用。</p>
      <div class="row" style="margin-top:10px"><span class="lbl">类型</span>
        <select class="sel" id="mpKind">
          <option value="copy">文案零件</option>
          <option value="motion">动效零件</option>
          <option value="layout">版式零件</option>
        </select></div>
      <div class="row"><span class="lbl">名称</span>
        <input class="inp" id="mpName" placeholder="如：反常识钩子" style="flex:1"></div>
      <div class="row"><span class="lbl">说明</span>
        <input class="inp" id="mpDesc" placeholder="一句话说清它干什么" style="flex:1"></div>
      <div class="dim" style="margin-top:8px;font-size:11.5px">代码/内容</div>
      <textarea class="editor mono" id="mpCode" placeholder="文案写句式骨架；动效写代码片段；版式写尺寸位置"
        style="min-height:120px"></textarea>`,
      async () => {
        const name = ($("mpName").value || "").trim();
        if (!name) return toast("起个名字", "bad");
        try {
          const r = await post("/api/parts/save", {
            item: {
              kind: $("mpKind").value,
              name,
              desc: ($("mpDesc").value || "").trim(),
              code: $("mpCode").value,
              source: "手动创建",
            },
          });
          closeModal();
          ST.parts = r; paintParts();
          toast("零件已加入库");
        } catch (e) { toast(e.message, "bad"); }
      }, "加入");
  }

  /* ── 风格库：分类 + 挂载 ── */
  function paintStyles() {
    const box = $("styleList");
    if (!box) return;
    box.innerHTML = "";
    // 被并进「xxx风格模版」的散卡不再单列，否则同一套风格在列表里出现两遍
    const all = (ST.styles && ST.styles.items) || [];
    const items = all.filter((x) => !x.merged_into);
    const mountedN = items.filter((x) => x.mounted).length;
    $("styleCount").textContent = items.length
      ? `${items.length} 个 · 已挂 ${mountedN}` : "";
    if (!items.length) {
      const d = el("div", "styleEmpty",
        "还没有风格。蒸馏或反拆跑完会自动建风格；也可以点「＋ 新建风格」手动建一个，再往里挂规则和代码。");
      box.appendChild(d);
      return;
    }
    items.forEach((x) => {
      const card = el("div", "styleCard" + (x.mounted ? " on" : ""));
      const head = el("div", "sHead");
      const chk = el("input"); chk.type = "checkbox"; chk.className = "chk";
      chk.checked = !!x.mounted;
      chk.title = "勾上 = 本任务使用这个风格";
      chk.onchange = async () => {
        try {
          const r = await post("/api/styles/mount", { id: x.id, on: chk.checked });
          ST.styles = r;
          paintStyles();
          toast(chk.checked ? `已挂载：${x.name}` : `已取消挂载：${x.name}`);
        } catch (e) { toast(e.message, "bad"); }
      };
      head.appendChild(chk);
      head.appendChild(el("b", null, x.name || x.id));
      // 自动归拢出来的模版：标出攒了几条，让用户知道这卡是"合出来"的
      if (x.is_template) {
        head.appendChild(el("span", "sTpl",
          "模版 · " + ((x.videos || []).length || 0) + " 条视频"));
      }
      const np = (x.parts || []).length;
      const nf = (x.forms || []).length;
      const n = el("span", "bd",
        np ? `${np} 零件`
           : `${(x.rules || []).length} 规则 · ${(x.codes || []).length} 代码`);
      head.appendChild(n);
      // 版式单独标：有版式才代表「画面台能照它画」，跟几个零件不是一回事
      if (nf) head.appendChild(el("span", "sTpl", `版式 ${nf}`));
      const sp = el("div", "spacer");
      head.appendChild(sp);
      const rm = el("button", "mini", "✕");
      rm.title = "从风格库移除（不删磁盘文件）";
      rm.onclick = async (ev) => {
        ev.stopPropagation();
        try {
          const r = await post("/api/styles/remove", { id: x.id });
          ST.styles = r; paintStyles(); toast("已移除风格");
        } catch (e) { toast(e.message, "bad"); }
      };
      head.appendChild(rm);
      card.appendChild(head);
      if (x.desc) card.appendChild(el("div", "sDesc", x.desc));
      const expanded = ST.styleOpen === x.id;
      if (expanded) card.classList.add("open");
      // 点卡片本体 = 展开看里面有什么（不弹层、不切页面）
      card.onclick = () => {
        ST.styleOpen = (ST.styleOpen === x.id) ? null : x.id;
        paintStyles();
      };
      if (x.source) card.appendChild(el("div", "sSrc mono", "来源：" + x.source));
      // 悬停看这个风格里装了什么（不点开也能扫）
      card.onmouseenter = (ev) => showStyleHover(x, ev);
      card.onmouseleave = hideHover;
      // 零件示例图（对标视频原帧）
      const frames = x.sample_frames || [];
      if (frames.length) {
        const fl = el("div", "sFrames");
        frames.slice(0, 6).forEach((f) => {
          const im = el("img", "sFrameImg");
          im.src = f.url || f;
          im.title = f.label || "示例帧";
          im.loading = "lazy";
          fl.appendChild(im);
        });
        card.appendChild(fl);
      }
      box.appendChild(card);

      // 展开详情：这个风格里有哪些零件，可预览、可移除、可继续加
      if (expanded) {
        const pbox = el("div", "sdBox");
        const all2 = (ST.parts && ST.parts.items) || [];
        const KD = { copy: "文案", motion: "动效", layout: "版式" };
        const pidArr = x.parts || [];
        if (!pidArr.length && !(x.rules || []).length && !(x.codes || []).length) {
          pbox.appendChild(el("div", "sdEmpty",
            "这个风格里还没有零件。从左边零件库挑几个点进来。"));
        }
        ["copy", "motion", "layout"].forEach((kk) => {
          const lst = pidArr.map((id) => all2.find((q) => q.id === id))
                             .filter((q) => q && q.kind === kk);
          if (!lst.length) return;
          const g = el("div", "sdGroup");
          const gh = el("div", "sdGHead");
          gh.appendChild(el("span", null, KD[kk]));
          gh.appendChild(el("span", "bd", lst.length));
          g.appendChild(gh);
          lst.forEach((pp) => {
            const row = el("div", "sdItem");
            row.appendChild(el("span", "sdName", pp.name || pp.id));
            const rm = el("span", "sdX", "\u2715");
            rm.title = "从这个风格里移除";
            rm.onclick = async (ev) => {
              ev.stopPropagation();
              try {
                const rest = pidArr.filter((q) => q !== pp.id);
                const rr = await post("/api/styles/parts", { id: x.id, parts: rest });
                ST.styles = rr; paintStyles();
                toast("已移除：" + (pp.name || pp.id));
              } catch (e) { toast(e.message, "bad"); }
            };
            row.appendChild(rm);
            row.onmouseenter = (ev) => showHover(pp, ev);
            row.onmouseleave = hideHover;
            g.appendChild(row);
          });
          pbox.appendChild(g);
        });
        // 老式规则/代码引用也列出来，别藏
        const rules = x.rules || [], codes = x.codes || [];
        if (rules.length || codes.length) {
          const g = el("div", "sdGroup");
          const gh = el("div", "sdGHead");
          gh.appendChild(el("span", null, "文件引用"));
          gh.appendChild(el("span", "bd", rules.length + codes.length));
          g.appendChild(gh);
          rules.concat(codes).forEach((f) => {
            const row = el("div", "sdItem sdFile");
            row.appendChild(el("span", "sdName mono", String(f)));
            g.appendChild(row);
          });
          pbox.appendChild(g);
        }
        // 继续加零件：把现有零件灌进待选区，补完直接存回这个风格
        const ops = el("div", "sdOps");
        const add = el("button", "ghost", "继续加零件");
        add.style.cssText = "padding:4px 11px;font-size:13px";
        add.onclick = (ev) => {
          ev.stopPropagation();
          ST.pending = pidArr.slice();
          ST.styleEditing = x.id;
          paintParts();
          toast("已把现有零件送入待选区，补完点「保存到当前风格」");
        };
        ops.appendChild(add);
        pbox.appendChild(ops);
        box.appendChild(pbox);
      }
    });
  }

  /* 给风格挑零件：从零件库勾选，组成这个风格（保留作兜底入口） */
  async function editStyleParts(st) {
    let all = (ST.parts && ST.parts.items) || [];
    if (!all.length) {
      try {
        const r = await api("/api/parts");
        ST.parts = r; all = r.items || [];
      } catch (e) { /* 空 */ }
    }
    if (!all.length) {
      toast("零件库还是空的，先跑一次蒸馏/反拆或者新建零件", "bad");
      return;
    }
    const sel = new Set(st.parts || []);
    function render() {
      const box = $("mpPartPick");
      if (!box) return;
      box.innerHTML = "";
      ["copy", "motion", "layout"].forEach((k) => {
        const lst = all.filter((x) => x.kind === k);
        if (!lst.length) return;
        const g = el("div", "pkGroup");
        const h = el("div", "pkHead");
        h.appendChild(el("b", null, "· " + PART_KIND_CN[k]));
        h.appendChild(el("span", "bd", `${lst.filter((x) => sel.has(x.id)).length}/${lst.length}`));
        g.appendChild(h);
        // 文件多时按名字搜，370 个靠滚动找太慢
        if ((m.files || []).length > 40) {
          const sf = el("input", "pkSearch");
          sf.placeholder = "搜文件名（共 " + m.files.length + " 个）";
          sf.value = m._kw || "";
          sf.oninput = () => { m._kw = sf.value; render(); };
          g.appendChild(sf);
        }
        const fl = el("div", "pkFiles");
        lst.forEach((p) => {
          const fi = el("span", "pkFile" + (sel.has(p.id) ? " on" : ""), p.name || p.id);
          fi.title = p.desc || "";
          fi.onclick = () => {
            if (sel.has(p.id)) sel.delete(p.id); else sel.add(p.id);
            render(); paintCnt();
          };
          fl.appendChild(fi);
        });
        g.appendChild(fl);
        box.appendChild(g);
      });
    }
    function paintCnt() {
      const t = $("mpPartCnt");
      if (t) t.textContent = `已选 ${sel.size} 个零件`;
      const b = $("modalOk");
      if (b) b.textContent = "保存组合";
    }
    modal(`编辑风格「${st.name || st.id}」`, `
      <div class="pkTip">
        从零件库里勾选，组成这个风格。同一种零件可以选多个——
        比如同时挂「数字钩子」和「反常识钩子」，AI 会按场合挑用。
      </div>
      <div class="pkBar"><span class="dim" id="mpPartCnt">已选 ${sel.size} 个零件</span>
        <div class="spacer"></div>
        <button class="mini" id="mpPartClear">全清</button></div>
      <div id="mpPartPick" class="pkPicker"></div>`,
      async () => {
        try {
          const r = await post("/api/styles/parts", {
            id: st.id, parts: Array.from(sel),
          });
          closeModal();
          ST.styles = r; paintStyles();
          toast(`已保存：${sel.size} 个零件`);
        } catch (e) { toast(e.message, "bad"); }
      }, "保存组合");
    render(); paintCnt();
    const cl = $("mpPartClear");
    if (cl) cl.onclick = () => { sel.clear(); render(); paintCnt(); };
  }

  async function addStyleFlow() {
    modal("新建风格",
      `<p>给这个风格起个名字。建好后可以往里挂文案规则和动效代码。</p>
       <input class="inp" id="mStyleName" placeholder="如：财经口播 · 硬核蓝" style="width:100%;margin-top:8px">
       <input class="inp" id="mStyleDesc" placeholder="一句话说明适用什么片子（可选）" style="width:100%;margin-top:8px">`,
      async () => {
        const name = ($("mStyleName").value || "").trim();
        if (!name) return toast("先起个名字", "bad");
        try {
          const r = await post("/api/styles/save", {
            item: { name, desc: ($("mStyleDesc").value || "").trim(), source: "手动创建" },
          });
          closeModal();
          ST.styles = r; paintStyles(); toast("风格已创建");
        } catch (e) { toast(e.message, "bad"); }
      }, "创建");
  }

  function paintRuleList() {
    const box = $("ruleList");
    box.innerHTML = "";
    const items = (ST.rules && ST.rules.items) || [];
    if (!items.length) {
      box.appendChild(el("div", "dim", "还没有蒸馏规则。跑一次「文案蒸馏」产出会落在这里。"));
      return;
    }
    items.forEach((it) => {
      const row = el("div", "fitem");
      const nm = el("span", "nm", it.name);
      const meta = el("span", "meta", it.mtime || "");
      row.append(nm, meta);
      row.onclick = () => pickLib("rule", it);
      box.appendChild(row);
    });
  }

  function paintLibList() {
    const box = $("libList");
    box.innerHTML = "";
    const core = (ST.lib && ST.lib.core) || [];
    const items = (ST.lib && ST.lib.items) || [];
    if (!core.length && !items.length) {
      box.appendChild(el("div", "dim", "库还是空的。跑一次「视觉反拆」会往 library/ 里写组件。"));
      return;
    }
    core.forEach((it) => {
      const row = el("div", "fitem");
      const nm = el("span", "nm", it.name);
      const tag = el("span", "tagK", "核心");
      row.append(nm, tag);
      row.onclick = () => pickLib("core", it);
      box.appendChild(row);
    });
    items.forEach((it) => {
      const row = el("div", "fitem");
      const nm = el("span", "nm", it.name);
      const meta = el("span", "meta", it.ext || "");
      row.append(nm, meta);
      row.onclick = () => pickLib("lib", it);
      box.appendChild(row);
    });
  }

  function pickLib(kind, it) {
    ST.libSel = { kind, name: it.name };
    // 2026-11-27 防御：该面板的编辑区元素已从 index.html 移除（历史遗留死引用），缺了就跳过
    if (!$("libViewName")) return;
    $("libViewName").textContent = it.name;
    $("libEditor").value = it.text || "";
    $("libEditor").readOnly = !(kind === "rule");
    $("libEditor").style.opacity = kind === "rule" ? "1" : ".82";
    // 规则可改可存；代码库只读（改了会破坏版式唯一来源）
    $("ruleName").value = kind === "rule" ? it.name : "";
  }

  async function saveRule() {
    const name = $("ruleName").value.trim();
    const text = $("libEditor").value;
    if (!name) return toast("先填规则文件名", "bad");
    if (!text.trim()) return toast("内容为空", "bad");
    try {
      const r = await post("/api/rules/save", { name, text });
      toast("已保存 " + r.name);
      ST.rules = r.rules;
      await loadLibrary();
    } catch (e) { toast(e.message, "bad"); }
  }

  /* ═══════════════ ⑤ 任务 ═══════════════ */
  async function loadTasks() {
    const t = await api("/api/tasks");
    ST.tasks = t.tasks || [];
    if (t.settings && t.settings.storage_root && $("storageRoot")) {
      $("storageRoot").value = t.settings.storage_root;
      if (ST.boot) ST.boot.settings = Object.assign(ST.boot.settings || {}, t.settings);
    }
    paintTasks();
    paintHeader();
  }

  function taskStatusLabel(s) {
    return { doing: "剪辑中", done: "已成片", draft: "刚建", broke: "有异常" }[s] || s || "刚建";
  }
  function taskStatusClass(s) {
    return s === "doing" ? "doing" : s === "done" ? "done" : "draft";
  }
  function paintTasks() {
    const list = ST.tasks || [];
    const box = $("railTasks");
    if (!box) return;
    if ($("cTask")) $("cTask").textContent = list.length || "0";

    box.innerHTML = "";
    if (!list.length) {
      box.appendChild(el("div", "rtEmpty", "还没有任务。点上方「新建任务」开一个。"));
      return;
    }

    // 按状态分组，跟 WorkBuddy 一致：进行中的在最上
    const GROUPS = [
      ["doing", "进行中"],
      ["draft", "刚建"],
      ["done", "已完成"],
    ];
    // 新建的排最前；临时快拆任务沉底，不抢正式任务的位置
    list.sort((a, b) => {
      const as = a.route === "scratch", bs = b.route === "scratch";
      if (as !== bs) return as ? 1 : -1;
      return String(b.created || "").localeCompare(String(a.created || ""));
    });

    let shownN = 0;
    GROUPS.forEach(([k, label]) => {
      const sub = list.filter((t) => {
        if (k === "draft") return t.status === "draft" || !t.status;
        return t.status === k;
      });
      if (!sub.length) return;
      shownN += sub.length;

      const gh = el("div", "rtGroup");
      gh.appendChild(el("span", null, label));
      gh.appendChild(el("span", "mono", sub.length));
      box.appendChild(gh);

      sub.forEach((t) => {
        const row = el("div", "rtItem" + (t.id === ST.curId ? " cur" : ""));
        const dot = el("span", "rtDot " + taskStatusClass(t.status));
        const nm = el("span", "rtName", t.name || t.id);
        nm.title = (t.note || "") + (t.path ? "\n" + t.path : "");
        row.append(dot, nm);
        if (t.route === "scratch") row.appendChild(el("span", "rtTag", "临时"));

        // 当前任务高亮 + 右侧小菜单
        const menu = el("span", "rtMenu", "⋮");
        menu.title = "更多";
        menu.onclick = (ev) => {
          ev.stopPropagation();
          taskMenu(t, ev);
        };
        row.appendChild(menu);

        // 点任务名 = 一定进它的任务工作区。
        // 之前写成「和当前任务相同就什么都不做」→ 用户在素材/规则面板点当前任务，
        // 界面纹丝不动，看起来像坏了（2026-11-23 用户报的第 2 次复发）。
        row.onclick = () => {
          hideHover();
          if (t.id !== ST.curId) { switchTask(t.id); return; }
          ST.outSel = null;
          if (ST.panel !== "work") showPanel("work");
          loadWork().catch((e) => toast(e.message, "bad"));
        };
        row.onmouseenter = (ev) => showTaskHover(t, ev);
        row.onmouseleave = hideHover;
        box.appendChild(row);
      });
    });

    if (!shownN) {
      box.appendChild(el("div", "rtEmpty", "任务状态都不在已知分类里。"));
    }
  }

  /* 任务行的 ⋮ 菜单：切换 / 改名 / 删除 */
  function taskMenu(t, ev) {
    const isCur = t.id === ST.curId;
    modal("任务 · " + (t.name || t.id), `
      <div class="tmenu">
        <div class="tmRow"><span>状态</span><b>${taskStatusLabel(t.status)}</b></div>
        <div class="tmRow"><span>建立</span><b class="mono">${t.created || "—"}</b></div>
        <div class="tmRow"><span>更新</span><b class="mono">${t.updated || "—"}</b></div>
        ${t.note ? `<div class="tmRow"><span>需求</span><b>${esc(t.note)}</b></div>` : ""}
        <div class="tmRow"><span>目录</span><b class="mono" style="font-size:11px">${esc(t.path || "")}</b></div>
      </div>
      <div class="tmOps">
        ${isCur ? "" : '<button class="ghost" id="tmSwitch">切到这个任务</button>'}
        <button class="ghost" id="tmDir">打开目录</button>
        <button class="ghost" id="tmDel" style="color:var(--bad)">删（进回收站）</button>
      </div>`,
      () => closeModal(), "关闭");

    if ($("tmSwitch")) $("tmSwitch").onclick = () => { closeModal(); switchTask(t.id); };
    if ($("tmDir")) $("tmDir").onclick = () => {
      post("/api/reveal", { path: t.path }).catch((e) => toast(e.message, "bad"));
    };
    if ($("tmDel")) $("tmDel").onclick = () => {
      closeModal();
      delTask(t);
    };
  }

  /* 任务行悬停：看这个任务干到哪了 */
  function showTaskHover(t, ev) {
    clearTimeout(hoverTimer);
    hoverTimer = setTimeout(() => {
      const hc = $("hoverCard");
      if (!hc) return;
      hc.innerHTML = "";
      const head = el("div", "hcHead");
      head.appendChild(el("b", null, t.name || t.id));
      head.appendChild(el("span", "hcKind", taskStatusLabel(t.status)));
      hc.appendChild(head);
      if (t.note) hc.appendChild(el("div", "hcDesc", t.note));
      const rows = [
        ["建立", t.created || "—"],
        ["最近更新", t.updated || "—"],
      ];
      if (t.preset) rows.push(["预设", t.preset]);
      rows.forEach(([k, v]) => {
        const r = el("div", "hcRow");
        r.appendChild(el("span", null, k));
        r.appendChild(el("b", "mono", String(v)));
        hc.appendChild(r);
      });
      hc.appendChild(el("div", "hcSrc mono", String(t.path || "")));
      hc.style.display = "block";
      const mw = 300, mh = hc.offsetHeight || 160;
      let x = ev.clientX + 16, y = ev.clientY + 10;
      if (x + mw > window.innerWidth - 12) x = ev.clientX - mw - 16;
      if (y + mh > window.innerHeight - 12) y = window.innerHeight - mh - 12;
      hc.style.left = Math.max(8, x) + "px";
      hc.style.top = Math.max(8, y) + "px";
    }, 240);
  }

  async function switchTask(id, quiet) {
    try {
      const r = await post("/api/tasks/switch", { id });
      ST.curId = r.cur || id;
      ST.project = r.project;
      ST.outSel = null;
      ST.libSel = null;
      // 产物区是「当前任务的产物」：切任务先把选中态清掉，
      // 否则新任务会沿用上一个任务的标签 key 和文件名（看着像没切）。
      ST.pvActive = null;
      ST.pvFile = null;
      paintHeader();
      if (!quiet) toast("已切到 " + (r.project.title || id));
      await loadTasks();
      // 点任务 = 进它的任务工作区（对话为主），不用再手动切「工作」
      if (ST.panel !== "work") showPanel("work");
      await loadWork();
      // loadWork 里是「发出去就不管」，切任务必须等产物真的换完再收工
      await syncProductTabs().catch(() => {});
      loadChatHistory().catch(() => {});
      if (ST.panel === "material") await loadMaterial();
      if (ST.panel === "output") await loadOutput();
    } catch (e) { toast(e.message, "bad"); }
  }

  function delTask(t) {
    modal("删除任务",
      `<p>「<b>${esc(t.name || t.id)}</b>」会整目录移进 <code>_trash/</code>，可还原，不会物理删除。</p>
       <p class="dim">这是个不可逆的界面动作，但磁盘上的东西还在。</p>`,
      async () => {
        closeModal();
        try {
          const r = await post("/api/tasks/delete", { id: t.id });
          toast("已移入回收站");
          // 删掉的可能正是当前任务：后端会自动改到别的任务，前端跟着换
          if (r.project) {
            ST.project = r.project;
            ST.curId = (r.project && r.project.name) || "";
            ST.outSel = null; ST.libSel = null;
            paintHeader();
          }
          await loadTasks();
          await loadWork();
          if (ST.panel === "material") await loadMaterial();
          if (ST.panel === "output") await loadOutput();
        } catch (e) { toast(e.message, "bad"); }
      }, "移入回收站");
  }

  function taskPicker() {
    const body = ST.tasks.length
      ? `<div class="fileList">${ST.tasks.map((t) =>
          `<div class="fitem" data-id="${esc(t.id)}"><span class="nm">${esc(t.name || t.id)}</span>
           <span class="meta">${esc(taskStatusLabel(t.status))}</span></div>`).join("")}</div>`
      : `<p class="dim">还没有任务，去「任务」面板建一个。</p>`;
    modal("切换任务", body, null, "关闭");
    $("modalBody").querySelectorAll(".fitem").forEach((r) => {
      r.onclick = () => { closeModal(); switchTask(r.dataset.id); };
    });
  }


  /* ═══════════════ ⑦ 模型 · Key（七渠道）═══════════════
     七家：方舟AgentPlan / 方舟标准 / 百炼 / 混元 / 智谱 / Kimi / DeepSeek。
     全部 OpenAI 兼容，所以调用代码只有一份，区别只在 endpoint + key + 模型名。 */
  async function loadModels() {
    const m = await api("/api/models");
    ST.models = m;
    if (ST.boot) ST.boot.models = m;
    await loadChannels();     // 渠道和模型一起刷新，避免两边状态不同步
    paintStages();
    if ($("mEndpoint")) $("mEndpoint").value = m.endpoint || "";
    // 地址状态：改过就明说「出厂是哪个」，避免用户以为默认值不对又说不出哪不对
    if ($("epState")) {
      const curCh = (CHS.channels || []).find((x) => x.is_current) || {};
      const dft = curCh.default_endpoint || "";
      const custom = !!(m.endpoint && dft && m.endpoint !== dft);
      if (!dft) {
        $("epState").textContent = "—";
        $("epState").style.color = "";
      } else if (custom) {
        $("epState").textContent = "已手改 · 出厂地址是 " + dft;
        $("epState").style.color = "var(--warn)";
      } else {
        $("epState").textContent = "出厂地址（未改过）· 可直接编辑后点「保存」";
        $("epState").style.color = "";
      }
    }
    if ($("mTimeout")) $("mTimeout").textContent = m.timeout ? `超时 ${m.timeout}s` : "";
    const k = m.key || {};
    if ($("keyState")) $("keyState").textContent = k.ok
      ? `key 已载 · 只显示掩码，全文永不出网`
      : `key 未载：${k.hint || "文件不存在"} · 把 key 粘到上面点「写入」`;
    if ($("keyState")) {
      $("keyState").className = "dim";
      $("keyState").style.color = k.ok ? "var(--ok)" : "var(--bad)";
    }
    paintHeader();
  }

  /* ── 渠道选择器：七家平铺，点一下切过去 ── */
  let CHS = { current: "", channels: [] };

  async function loadChannels() {
    const d = await api("/api/channels");
    CHS = d || { current: "", channels: [] };
    paintChannels();
  }

  function paintChannels() {
    const box = $("chGrid");
    if (!box) return;
    const cur = CHS.current || "";
    if ($("chCur")) $("chCur").textContent = cur ? BY_NAME(cur) : "未选";
    box.innerHTML = "";
    (CHS.channels || []).forEach((c) => {
      const card = el("div", "chCard" + (c.is_current ? " on" : ""));
      const top = el("div", "chTop");
      top.appendChild(el("span", "chNm", c.name));
      top.appendChild(el("span", "chGrp", c.group || ""));
      card.appendChild(top);
      card.appendChild(el("div", "chEp", c.endpoint.replace("https://", "")));
      const foot = el("div", "chFoot");
      const kh = el("span", "chKey " + (c.has_key ? "has" : "no"),
        c.has_key ? "已存" : "缺 key");
      foot.appendChild(kh);
      if (c.has_key && c.masked) foot.appendChild(el("span", "chMask", c.masked));
      if (c.legacy) foot.appendChild(el("span", "chMask", "（旧 ark.key）"));
      card.appendChild(foot);
      card.onclick = () => useChannel(c.id);
      box.appendChild(card);
    });
    paintChannelDetail();
  }

  function BY_NAME(cid) {
    const c = (CHS.channels || []).find((x) => x.id === cid);
    return c ? c.name : cid;
  }

  function paintChannelDetail() {
    const box = $("chDetail");
    if (!box) return;
    const c = (CHS.channels || []).find((x) => x.is_current);
    box.innerHTML = "";
    if (!c) { box.style.display = "none"; return; }
    box.style.display = "";
    const top = el("div", "cdTop");
    top.appendChild(el("b", null, c.name));
    top.appendChild(el("span", "chGrp", c.group || ""));
    if (c.has_key) top.appendChild(el("span", "chKey has", "key 已存 " + (c.masked || "")));
    else top.appendChild(el("span", "chKey no", "还没 key，先粘贴"));
    box.appendChild(top);
    box.appendChild(el("div", "cdKv", "拿来：" + (c.key_page_label || c.key_page)));
    box.appendChild(el("div", "cdKv", "key 形态：" + (c.key_format || "—")));
    box.appendChild(el("div", "cdKv", "模型：" + (c.models || []).join(" / ")));
    (c.notes || []).forEach((n) => box.appendChild(el("div", "cdNote", n)));
  }

  async function useChannel(cid) {
    try {
      const r = await post("/api/channel/use", { id: cid });
      CHS = { current: r.current, channels: r.channels };
      paintChannels();
      if (r.models) { ST.models = r.models; paintStages(); }
      await loadModels();
      toast("已切到：" + BY_NAME(cid));
    } catch (e) { toast(e.message, "bad"); }
  }

  /* ── Endpoint 手改：换地域 / 走代理 / 官方换域名都走这里 ──
     规则和官方文档对齐：填 base（…/api/plan/v3）也行，后端会补 /chat/completions；
     补完的值回填到输入框，用户能看见实际发出去的到底是什么地址。 */
  async function saveEndpoint() {
    const cid = CHS.current;
    if (!cid) return toast("先选一个渠道", "bad");
    const url = $("mEndpoint").value.trim();
    if (!url) return toast("地址不能为空；想改回出厂值点「恢复默认」", "bad");
    try {
      const r = await post("/api/channel/endpoint", { id: cid, url });
      CHS = { current: r.current, channels: r.channels };
      paintChannels();
      await loadModels();
      $("mEndpoint").value = r.endpoint || "";
      toast(r.is_default ? "已存（就是出厂地址）" : "地址已改 · 点「测连通」验证一次", "ok");
    } catch (e) { toast("地址没存上：" + e.message, "bad"); }
  }

  async function resetEndpoint() {
    const cid = CHS.current;
    if (!cid) return toast("先选一个渠道", "bad");
    const c = (CHS.channels || []).find((x) => x.id === cid) || {};
    const dft = c.default_endpoint || "";
    if (!dft) return toast("这个渠道没有登记的出厂地址", "bad");
    try {
      const r = await post("/api/channel/endpoint", { id: cid, url: "" });
      CHS = { current: r.current, channels: r.channels };
      paintChannels();
      await loadModels();
      $("mEndpoint").value = r.endpoint || dft;
      toast("已恢复出厂地址");
    } catch (e) { toast("恢复失败：" + e.message, "bad"); }
  }

  async function writeChannelKey() {
    const cid = CHS.current;
    if (!cid) return toast("先选一个渠道", "bad");
    const key = $("mKey").value.trim();
    if (!key) return toast("输入框是空的", "bad");
    try {
      const r = await post("/api/channel/key", { id: cid, key });
      $("mKey").value = "";
      CHS = { current: r.current, channels: r.channels };
      paintChannels();
      await loadModels();
      toast(`已写入 ${BY_NAME(cid)}（${r.masked}）· 旧 key 备份 .bak`);
      testChannel();
    } catch (e) { toast("写入失败：" + e.message, "bad"); }
  }

  async function testChannel() {
    const cid = CHS.current;
    if (!cid) return toast("先选一个渠道", "bad");
    const out = $("chTestOut");
    if (out) { out.style.display = ""; out.className = "chTestOut"; out.textContent = "测中…"; }
    try {
      const r = await post("/api/channel/test", { id: cid, model: $("mTestModel") ? $("mTestModel").value : "" });
      if (!out) return;
      if (r.ok) {
        out.className = "chTestOut ok";
        out.innerHTML = "";
        out.appendChild(el("span", null, `通了 · ${r.model}`));
        if (r.reply) out.appendChild(el("span", "toRaw", "回：" + r.reply));
        if (r.usage && r.usage.total_tokens) {
          out.appendChild(el("span", "toHint", `用量 ${r.usage.prompt_tokens||0}+${r.usage.completion_tokens||0} tokens` +
            (r.reasoning_len ? ` · 思维链 ${r.reasoning_len} 字` : "")));
        }
      } else {
        out.className = "chTestOut bad";
        out.innerHTML = "";
        out.appendChild(el("span", null, `不通 · ${r.model || ""}${r.status ? " HTTP " + r.status : ""}`));
        if (r.hint) out.appendChild(el("span", "toHint", r.hint));
        if (r.error) out.appendChild(el("span", "toRaw", r.error));
      }
    } catch (e) {
      if (out) { out.className = "chTestOut bad"; out.textContent = "测试请求失败：" + e.message; }
    }
  }

  function paintStages() {
    const box = $("modelTable");
    if (!box) return;
    box.innerHTML = "";
    const m = ST.models || {};
    const avail = m.available || [];
    // 渠道不同，可选模型不同：把当前渠道的模型排在最前面，其余保留（换渠道后仍能选回来）
    const curCh = (CHS.channels || []).find((x) => x.is_current);
    const chModels = (curCh && curCh.models) || [];
    const merged = [];
    chModels.forEach((x) => { if (!merged.includes(x)) merged.push(x); });
    avail.forEach((x) => { if (!merged.includes(x)) merged.push(x); });

    const head = el("div", "stRow head");
    ["阶段", "说明与为什么", "模型", "模态"].forEach((t) => head.appendChild(el("span", null, t)));
    box.appendChild(head);

    (m.stages || []).forEach((st) => {
      const row = el("div", "stRow");
      const nm = el("div", "nm", st.label || st.stage);
      nm.appendChild(el("small", null, st.stage));
      const why = el("div", "why", st.why || "");

      const selBox = el("div");
      const sel = el("select", "sel");
      sel.style.width = "100%";
      const list = merged.length ? merged : [st.model];
      // 渠道自带模型优先，用分隔线视觉分组
      chModels.forEach((mo) => {
        const o = el("option", null, mo + (mo === st.model ? "  ✓当前" : ""));
        o.value = mo;
        if (mo === st.model) o.selected = true;
        sel.appendChild(o);
      });
      if (chModels.length) {
        const sep = el("option", null, "── 其他渠道的模型 ──");
        sep.disabled = true;
        sel.appendChild(sep);
      }
      list.filter((x) => !chModels.includes(x)).forEach((mo) => {
        const o = el("option", null, mo);
        o.value = mo;
        if (mo === st.model) o.selected = true;
        sel.appendChild(o);
      });
      // 当前值不在可选列表里也别丢：补一条
      if (!list.includes(st.model) && st.model) {
        const o = el("option", null, st.model + "（当前，不在清单）");
        o.value = st.model;
        o.selected = true;
        sel.appendChild(o);
      }
      sel.dataset.stage = st.stage;
      selBox.appendChild(sel);

      const vis = el("span", "vis" + (st.vision === "多模态" ? " M" : ""), st.vision || "文本");
      row.append(nm, why, selBox, vis);
      box.appendChild(row);
    });
  }

  async function saveModels() {
    const stages = [];
    const box = $("modelTable");
    if (box) box.querySelectorAll("select[data-stage]").forEach((s) => {
      // 分隔线那种禁用项不提交
      if (s.value && !s.disabled) stages.push({ stage: s.dataset.stage, model: s.value });
    });
    try {
      const r = await post("/api/models/save", { stages });
      ST.models = r.models;
      paintStages();
      paintHeader();
      toast("模型配置已保存，下一轮对话生效");
    } catch (e) { toast(e.message, "bad"); }
  }

  async function applyPreset(preset) {
    if (!preset) return;
    try {
      const r = await post("/api/models/preset", { preset });
      ST.models = r.models;
      paintStages();
      paintHeader();
      toast("已套用预设：" + preset);
      $("presetSel").value = "";
    } catch (e) { toast(e.message, "bad"); }
  }

  async function saveKey() {
    /* 已被 writeChannelKey 取代（渠道化后 key 按渠道分开存）。
       保留这个空壳只是为了老入口不报错，实际绑定已指向 writeChannelKey。 */
    return writeChannelKey();
  }

  /* ═══════════════ ⑧ 能力 ═══════════════ */
  async function loadCaps() {
    const c = await api("/api/caps");
    ST.caps = c;
    paintCaps();
  }

  const CAP_LABEL = { skills: "SKILL", mcps: "MCP", apis: "API", containers: "外部容器" };

  /* 四类能力到底指什么 —— 用户看不懂这四个标签是干嘛的，这里讲清楚 */
  const CAP_DEF = {
    skills: {
      title: "SKILL · 技能包",
      what: "装在软件里的「操作说明书」，教 AI 怎么干一件具体的事。",
      eg: "例如：抖音文案提取、公众号文章搜索、视频转写、对标视频下载。",
      how: "这类是本机已有的能力，勾上就参加本次流程。要装新技能，把下面那段提示词发给对话里的 AI。",
      prompt: "请帮我安装这几个 skill：①抖音视频下载 douyin-video-fetch ②抖音文案提取 douyin-video-transcript ③公众号文章搜索 wechat-article-search。装完逐个验证能跑起来，并把实际调用方式回报给我。",
    },
    mcps: {
      title: "MCP · 外部工具协议",
      what: "让 AI 能调起软件外面的工具。最典型的是「全网检索」和「GitHub 代码剪辑项目」两类。",
      eg: "例如：Brave/Exa 全网检索 MCP、GitHub MCP（拉仓库、读 README、看 issue）、浏览器 MCP（抓页面）。",
      how: "挂了 MCP，AI 才能查资料、拉源码；否则它只能凭自己的知识作答，容易编。装 MCP 需要改配置文件，把提示词发给 AI 让它帮你写。",
      prompt: "请帮我装 MCP 服务器，装到本机 WorkBuddy 的配置文件 ~/.workbuddy/mcp.json 里。要装三个：\n① 全网检索（用 Exa 或 Brave Search，需要 API key，我会给你）\n② GitHub（官方 @modelcontextprotocol/server-github，需要 Personal Access Token）\n③ Playwright（抓网页 / 自动打开视频页）\n装完要告诉我：每个 server 在配置文件里的名字、重启后怎么验证连上了、以及一次最小可用的调用示例。不要动 mcp.json 里已有的其他 server。",
    },
    apis: {
      title: "API · 直连接口",
      what: "直接连一个服务的接口，不经过 AI 判断，快且省 token。",
      eg: "例如：方舟模型接口、语音转写接口、对象存储。",
      how: "适合高频、格式固定的动作。零 token 的直连动作就走这里。",
      prompt: "请帮我把这个 API 接进软件：服务名、endpoint、鉴权方式我给你，key 存到 config/ark.key 那种外部文件里，不要写进代码或配置文件。接完后给我一个最小可用的测试调用，能跑通再把结果告诉我。",
    },
    containers: {
      title: "外部容器 · 第三方存储与文档",
      what: "把外部的存储和文档平台挂进来，当素材源或产物落点。",
      eg: "例如：NAS、网盘（阿里云盘/百度网盘）、飞书文档、腾讯文档、企业微信。",
      how: "挂上之后可以直接从这些地方读素材、或把成片/文案写回去，不用手动来回复制。多数需要授权，把提示词发给 AI 让它一步步带你接。",
      prompt: "请帮我把外部存储接进来当素材源，优先级如下：\n① 本地 NAS（SMB/WebDAV，我有地址和账号）\n② 腾讯文档（发片文案和台账想同步到表格里）\n③ 飞书文档（团队协作）\n每接一个都要告诉我：需要我提供什么、授权怎么做、接完后在软件里哪里能看到它。先从最简单的那个开始，一个一个来。",
    },
  };

  function paintCapIntro() {
    const box = $("capIntro");
    if (!box) return;
    const d = CAP_DEF[ST.capTab];
    box.innerHTML = "";
    if (!d) return;
    const h = el("div", "ciHead", d.title);
    const w = el("div", "ciWhat", d.what);
    const e = el("div", "ciEg", d.eg);
    const o = el("div", "ciHow", d.how);
    box.append(h, w, e, o);

    // 安装指引：直接可复制的提示词，发给对话里的总调度就能装
    if (d.prompt) {
      const wrap = el("div", "ciPromptWrap");
      const ph = el("div", "ciPromptHead");
      ph.appendChild(el("span", null, "安装指引"));
      ph.appendChild(el("span", "dim", "把这段发给对话框里的 AI，它就会动手装"));
      const cp = el("button", "mini", "复制");
      cp.onclick = () => {
        navigator.clipboard.writeText(d.prompt).then(
          () => toast("提示词已复制，粘到对话框里发出去"),
          () => toast("复制失败，手动选中下面的文字", "bad"));
      };
      ph.appendChild(cp);
      wrap.appendChild(ph);

      const pre = el("pre", "ciPrompt", d.prompt);
      wrap.appendChild(pre);

      const go = el("button", "primary", "直接发给 AI");
      go.style.cssText = "padding:4px 12px;font-size:13px;margin-top:7px";
      go.onclick = () => {
        showPanel("work");          // 对话在任务工作区，先切过去
        const t = $("chatText");
        if (t) {
          t.value = d.prompt;
          t.focus();
          t.scrollIntoView({ behavior: "smooth", block: "center" });
          // 光标放到末尾，方便直接按 Enter
          t.setSelectionRange(t.value.length, t.value.length);
        }
        toast("已填进对话框，按 Enter 发送");
      };
      wrap.appendChild(go);
      box.appendChild(wrap);
    }
  }  function paintCapIntro() {
    const box = $("capIntro");
    if (!box) return;
    const d = CAP_DEF[ST.capTab];
    box.innerHTML = "";
    if (!d) return;
    const h = el("div", "ciHead", d.title);
    const w = el("div", "ciWhat", d.what);
    const e = el("div", "ciEg", d.eg);
    const o = el("div", "ciHow", d.how);
    box.append(h, w, e, o);
  }

  function paintCaps() {
    const c = ST.caps || {};
    paintCapIntro();
    ["skills", "mcps", "apis", "containers"].forEach((k) => {
      const id = { skills: "csSkills", mcps: "csMcps", apis: "csApis", containers: "csCont" }[k];
      if ($(id)) $(id).textContent = (c[k] || []).length;
    });
    document.querySelectorAll("#capTabs .mbtn").forEach((b) => {
      b.classList.toggle("on", b.dataset.t === ST.capTab);
    });

    const box = $("capList");
    box.innerHTML = "";
    const items = c[ST.capTab] || [];
    if (!items.length) {
      const d = el("div", "empty",
        `还没有 ${CAP_LABEL[ST.capTab]}。点右上「＋ 新增一条」自己加，或让 AI 帮你接。`);
      d.style.cssText = "padding:30px;font-size:12px;color:var(--txt3);line-height:1.9";
      box.appendChild(d);
      return;
    }
    items.forEach((it, i) => {
      const row = el("div", "capRow");
      const cn = el("div", "cn");
      cn.appendChild(el("b", null, it.name || it.id || "(未命名)"));
      cn.appendChild(el("span", null,
        it.path || it.base || it.cmd || it.url || it.key_ref || it.desc || ""));
      const kind = el("span", "dim", it.kind || it.type || CAP_LABEL[ST.capTab]);
      const badge = el("span", "badge" + (it.enabled !== false ? " on" : ""),
        it.enabled !== false ? "启用" : "停用");
      const del = el("button", "mini", "✕");
      del.title = "从清单移除（只改配置，不删本机文件）";
      del.onclick = () => {
        const arr = ST.caps[ST.capTab];
        arr.splice(i, 1);
        paintCaps();
        toast("已从清单移除，记得点「保存」");
      };
      const bdWrap = el("div");
      bdWrap.appendChild(badge);
      row.append(cn, kind, bdWrap, del);
      row.onclick = (ev) => {
        if (ev.target === del) return;
        capEdit(it, i);
      };
      row.style.cursor = "pointer";
      row.title = "点一下编辑这一条";
      box.appendChild(row);
    });
  }

  function capEdit(it, idx) {
    const k = ST.capTab;
    const fields = k === "skills" ? [["name", "名称"], ["path", "本机路径"], ["desc", "用途"]]
      : k === "mcps" ? [["name", "名称"], ["cmd", "启动命令"], ["desc", "用途"]]
      : k === "apis" ? [["name", "名称"], ["base", "Base URL"], ["key_ref", "Key 引用（file:… / env:…）"]]
      : [["name", "名称"], ["url", "地址 / 镜像"], ["desc", "用途"]];
    const html = fields.map(([f, lb]) =>
      `<div class="row"><span class="lbl">${esc(lb)}</span>
       <input class="inp" id="cap_${f}" value="${esc(it[f] || "")}" style="flex:1"></div>`
    ).join("") +
    `<div class="row"><span class="lbl">启用</span>
      <input type="checkbox" class="chk" id="cap_en" ${it.enabled !== false ? "checked" : ""}></div>`;

    modal(`编辑 ${CAP_LABEL[k]}`, html, () => {
      const obj = Object.assign({}, it);
      fields.forEach(([f]) => { obj[f] = modalVal("cap_" + f); });
      obj.enabled = !!$("modalBody").querySelector("#cap_en").checked;
      if (!obj.id) obj.id = obj.name || ("cap_" + Date.now());
      ST.caps[k][idx] = obj;
      closeModal();
      paintCaps();
      toast("改好了，记得点右上「保存」");
    }, "应用");
  }

  function capAdd() {
    const k = ST.capTab;
    const name = prompt(`新增 ${CAP_LABEL[k]} 的名称`, "");
    if (!name) return;
    if (!ST.caps[k]) ST.caps[k] = [];
    ST.caps[k].push({ id: "cap_" + Date.now(), name, enabled: true, desc: "" });
    paintCaps();
    toast("加了一条空壳，点它填细节");
  }

  async function saveCaps() {
    try {
      const r = await post("/api/caps/save", ST.caps);
      ST.caps = r.caps;
      paintCaps();
      toast("能力清单已保存");
    } catch (e) { toast(e.message, "bad"); }
  }

  /* ═══════════════ ⑨ 开源项目 ═══════════════ */
  async function loadOss() {
    const o = await api("/api/oss");
    ST.oss = o.items || [];
    paintOss();
  }

  /* 六环：把开源项目挂到全流程坐标上，别混成一堆 */
  const OSS_STAGE = {
    listen:   ["① 听清", "词级时间戳"],
    cut:      ["② 砍干净", "去静音 / 去口误"],
    think:    ["③ 懂内容", "断句 / 判断该配什么"],
    visual:   ["④ 造视觉", "字幕动效 / 图片 / B-roll"],
    assemble: ["⑤ 组装", "时间线 → 成片"],
    check:    ["⑥ 自检", "抽帧验伤 / 校对"],
    other:    ["未分类", ""],
  };

  function paintOss() {
    $("ossCount").textContent = ST.oss.length ? `${ST.oss.length} 项` : "";
    const box = $("ossList");
    box.innerHTML = "";
    const hint = $("ossHint");
    if (hint) hint.textContent = ST.oss.length ? "已按六环分类，点条目看详情" : "";
    if (!ST.oss.length) {
      const d = el("div", "empty", "清单是空的。点「＋ 新增」登记，或跑 python -m workbench.seed_oss 注入已梳理的项目。");
      d.style.cssText = "padding:26px;font-size:12px;color:var(--txt3);line-height:1.9";
      box.appendChild(d);
      paintOssForm(null);
      return;
    }
    // 按六环分组渲染
    const groups = {};
    ST.oss.forEach((x) => {
      const k = OSS_STAGE[x.stage] ? x.stage : "other";
      (groups[k] = groups[k] || []).push(x);
    });
    ["listen", "cut", "think", "visual", "assemble", "check", "other"].forEach((k) => {
      if (!groups[k]) return;
      const gh = el("div", "ossGroup");
      gh.textContent = `${OSS_STAGE[k][0]} · ${OSS_STAGE[k][1]} (${groups[k].length})`;
      box.appendChild(gh);
      groups[k].forEach((x) => {
        const row = el("div", "ossRow" + (x.id === ST.ossSel ? " on" : ""));
        const top = el("div", "top");
        const nm = el("b", null, x.name || x.id);
        const bad = /❌/.test(x.note || "");
        if (bad) nm.style.color = "var(--bad)";
        top.appendChild(nm);
        const lic = el("span", "bd" + (/^MIT|Apache|Unlicense|BSD/.test(x.license || "") ? " on" : ""));
        lic.textContent = x.license || "许可未标";
        top.appendChild(lic);
        const st = el("span", "bd" + (x.status === "installed" ? " on" : ""),
          x.status === "installed" ? "已装" : x.status === "broken" ? "异常" : "未装");
        top.appendChild(st);
        const sub = el("div", "sub", x.repo || x.install_dir || "—");
        row.append(top, sub);
        row.onclick = () => { ST.ossSel = x.id; paintOss(); };
        box.appendChild(row);
      });
    });
    const hit = ST.oss.find((x) => x.id === ST.ossSel) || null;
    paintOssForm(hit);
  }

  function paintOssForm(x) {
    $("ossEditName").textContent = x ? (x.name || x.id) : "未选择";
    const form = $("ossForm");
    form.innerHTML = "";
    if (!x) {
      const d = el("div", "dim", "左边选一项来编辑，或点「＋ 新增」。");
      form.appendChild(d);
      return;
    }
    const fields = [
      ["name", "名称"], ["repo", "仓库 / 来源"], ["version", "版本 / 分支"],
      ["install_dir", "安装目录"], ["license", "许可"], ["note", "备注"],
    ];
    fields.forEach(([f, lb]) => {
      const row = el("div", "row");
      row.appendChild(el("span", "lbl", lb));
      const inp = el("input", "inp");
      inp.style.flex = "1";
      inp.value = x[f] || "";
      inp.dataset.f = f;
      inp.oninput = () => { inp.dataset.dirty = "1"; };
      row.appendChild(inp);
      form.appendChild(row);
    });
    const rowSt = el("div", "row");
    rowSt.appendChild(el("span", "lbl", "状态"));
    const sel = el("select", "sel");
    [["not_installed", "未装"], ["installed", "已装"], ["broken", "异常"]].forEach(([v, lb]) => {
      const o = el("option", null, lb); o.value = v;
      if ((x.status || "not_installed") === v) o.selected = true;
      sel.appendChild(o);
    });
    sel.dataset.f = "status";
    rowSt.appendChild(sel); rowSt.appendChild(el("div", "spacer"));
    const chk = el("input"); chk.type = "checkbox"; chk.className = "chk";
    chk.checked = !!x.bundled; chk.dataset.f = "bundled";
    rowSt.appendChild(el("span", "dim", "随软件打包"));
    rowSt.appendChild(chk);
    form.appendChild(rowSt);

    const ops = el("div", "row");
    const save = el("button", "primary", "保存这一项");
    save.onclick = () => {
      const patch = Object.assign({}, x);
      form.querySelectorAll("[data-f]").forEach((f) => {
        const k = f.dataset.f;
        if (k === "bundled") patch[k] = f.checked;
        else if (k === "status") patch[k] = f.value;
        else patch[k] = f.value.trim();
      });
      saveOssItem(patch);
    };
    const rm = el("button", "ghost", "从清单移除");
    rm.onclick = () => {
      modal("移除登记", `<p>只从清单里去掉「${esc(x.name || x.id)}」这一条，不删本机已装的文件。</p>`,
        async () => {
          closeModal();
          try {
            const r = await post("/api/oss/remove", { id: x.id });
            ST.oss = r.items; ST.ossSel = ""; paintOss(); toast("已移除登记");
          } catch (e) { toast(e.message, "bad"); }
        }, "移除");
    };
    ops.append(save, rm);
    form.appendChild(ops);
  }

  async function saveOssItem(item) {
    try {
      const r = await post("/api/oss/save", { item });
      ST.oss = r.items;
      paintOss();
      toast("已保存 " + (item.name || item.id));
    } catch (e) { toast(e.message, "bad"); }
  }

  function ossAdd() {
    const name = prompt("项目名（如：FFmpeg 便携版）", "");
    if (!name) return;
    const item = { id: "oss_" + Date.now(), name, status: "not_installed", bundled: false };
    saveOssItem(item).then(() => { ST.ossSel = item.id; paintOss(); });
  }

  async function ossPrompt() {
    try {
      const r = await post("/api/oss/prompt", ST.ossSel ? { id: ST.ossSel } : {});
      $("ossPrompt").value = r.prompt || "";
      toast(`已生成 ${r.count} 项安装提示词，存在 ${r.saved.split(/[\\/]/).pop()}`);
    } catch (e) { toast(e.message, "bad"); }
  }

  async function ossBundle() {
    try {
      const r = await post("/api/oss/bundle", {});
      toast("已写出 oss_manifest.json（随软件分发）");
    } catch (e) { toast(e.message, "bad"); }
  }

  /* ═══════════════ 右侧栏控制（模块级，多处共用）═══════════════ */
  const RIGHT_W = ["w0", "w1", "w2", "w3", "w4"];  // 关 / 窄 / 标准 / 宽 / 超大
  function rightWidth(n) {
    const c = $("rightCol");
    if (!c) return 0;
    RIGHT_W.forEach((w) => c.classList.remove(w));
    if (n <= 0) { c.classList.add("w0"); return 0; }
    c.classList.add(RIGHT_W[Math.min(4, n)]);
    localStorage.setItem("luojian.rightW", String(n));
    return n;
  }
  function curRightWidth() {
    const c = $("rightCol");
    if (!c) return 2;
    const hit = RIGHT_W.findIndex((w) => c.classList.contains(w));
    return hit < 0 ? 2 : hit;
  }
  function setRightTab(which) {
    // 对话栏已提升为全局（14:35 他拍板），右栏只剩「成片预览」——
    // 旧调用/历史存储里的 "chat" 一律落到 preview
    if (which === "chat") which = "preview";
    ST.rightTab = which;
    document.querySelectorAll("#rightTabs .rTab").forEach((b) => {
      b.classList.toggle("on", b.dataset.r === which);
    });
    $("previewPane").classList.add("on");
    if (typeof loadPreview === "function") loadPreview();
    localStorage.setItem("luojian.rightTab", which);
  }
  /* 全屏模式：右侧栏铺满工作区，左侧导航保留。
     全屏时如果当前在对话标签，可以同时开成片预览做分屏。 */
  function toggleRightFull() {
    const c = $("rightCol");
    const on = !c.classList.contains("full");
    c.classList.toggle("full", on);
    localStorage.setItem("luojian.rightFull", on ? "1" : "0");
    $("btnRightFull").classList.toggle("on", on);
    $("btnRightFull").title = on ? "退出全屏" : "全屏（铺满工作区，保留左侧导航）";
    // 全屏默认就分屏：成片预览铺满（对话是全局栏，全屏层盖不到顶栏「对话」按钮，Esc 退出）
    if (on) {
      c.classList.add("split", "focusChat");
      localStorage.setItem("luojian.rightSplit", "1");
      $("btnPvSplit").classList.add("on");
      $("previewPane").classList.add("on");
      loadPreview();
    } else {
      c.classList.remove("split", "focusChat", "focusPv");
      localStorage.setItem("luojian.rightSplit", "0");
      $("btnPvSplit").classList.remove("on");
      setRightTab(ST.rightTab || "chat");
    }
    // 全屏时 Ctrl+Shift+P 之类不管；Esc 退出
    if (on && curRightWidth() === 0) rightWidth(2);
  }

  /* 分屏：全屏下成片预览铺满（对话栏已全局化，对话+预览同屏由全局栏天然满足） */
  function toggleSplit() {
    const c = $("rightCol");
    const on = !c.classList.contains("split");
    // 分屏必须有足够宽度，窄栏里看不清 → 自动进全屏
    if (on && !c.classList.contains("full")) {
      c.classList.add("full");
      $("btnRightFull").classList.add("on");
      $("btnRightFull").title = "退出全屏";
      localStorage.setItem("luojian.rightFull", "1");
    }
    c.classList.toggle("split", on);
    localStorage.setItem("luojian.rightSplit", on ? "1" : "0");
    $("btnPvSplit").classList.toggle("on", on);
    if (on) {
      // 对话栏若收着就展开——「同屏看对话和预览」的本意保留
      setGlobalChat(true);
      $("previewPane").classList.add("on");
      c.classList.remove("focusPv");
      c.classList.add("focusChat");
      loadPreview();
    } else {
      c.classList.remove("focusChat", "focusPv");
      setRightTab(ST.rightTab || "chat");
    }
  }

  function openRight(which) {
    if (curRightWidth() === 0) {
      rightWidth(Number(localStorage.getItem("luojian.rightW") || 2) || 2);
    }
    setRightTab(which || ST.rightTab || "chat");
    if ($("btnChatToggle")) $("btnChatToggle").classList.add("on");
  }

  /* ═══════════════ 任务产物标签面板 ═══════════════
     设计（抄 WorkBuddy 的任务模式）：
       · 每跑完一步，产物进右侧标签栏
       · 标签可切换，可逐个关闭
       · 面板可整体关闭（btnTmProducts）
       · 对话流里的产物卡片点了 → 直接打开对应标签 */
  ST.pvTabs = [];        // [{key,label,items,kind}]
  ST.pvActive = null;
  ST.pvOpen = true;

  const PV_KIND = { script: "md", arrange: "json", check: "json",
                    design: "md", render: "video", frames: "img", input: "md" };

  async function syncProductTabs() {
    // 从 /api/outputs 拉当前任务的产物，按 stage 建标签
    let o = null;
    try { o = await api(withTask("/api/outputs")); } catch (e) { return; }
    const tabs = [];
    (o.groups || []).forEach((g) => {
      if (!g.items || !g.items.length) return;         // 没产物的不建标签
      tabs.push({ key: g.stage, label: g.label, items: g.items, kind: PV_KIND[g.stage] || "md" });
    });
    // 成片确认卡（2026-11-26 P1）：本片用了试验件就多一个「确认」标签。
    // 用户看成片 → 在这里转正/弃用，不用记命令。
    try {
      const shot = await api(withTask("/api/trial/shot"));
      // S12：本片用了试验零件**或**编排引用了 trial 配方卡都亮确认标签
      const hasCards = shot && shot.cards && shot.cards.length;
      if (shot && ((shot.items && shot.items.length) || hasCards)) {
        tabs.push({ key: "trialshot", label: "成片确认", items: [], kind: "trialshot", shot });
      }
    } catch (e) { /* 接口不可用就不显示，不影响主流程 */ }
    // 分镜看板（2026-11-27 P2）：有分镜稿就多一个「分镜」标签，
    // 用户在这里逐镜拍板；确认后编排吃强约束。
    try {
      const sb = await api(withTask("/api/storyboard"));
      if (sb && sb.storyboard && (sb.storyboard.shots || []).length) {
        tabs.push({ key: "storyboard", label: "编排", items: [], kind: "storyboard",
                    sb: sb.storyboard, choreo: sb.choreo || null });
      }
    } catch (e) { /* 同上 */ }
    ST.pvTabs = tabs;
    // 保持当前选中的标签，如果它没了就选第一个
    if (!tabs.find((t) => t.key === ST.pvActive)) {
      ST.pvActive = tabs.length ? tabs[0].key : null;
      if (ST.pvActive) ST.pvOpen = true;
    }
    paintPvTabs();
    // 只在「真的换了任务」时收面板；同任务内的刷新不动用户手动开的面板
    const taskChanged = ST.pvSeenTask !== ST.curId;
    ST.pvSeenTask = ST.curId;
    if (ST.pvActive) {
      await openPvTab(ST.pvActive, true);      // 等它画完，调用方 await 才有意义
    } else if ($("tmPBody")) {
      // 切到没有产物的任务时，标签虽清空了，正文还留着上一个任务的稿子。
      // 用户看到的就是「切了任务但右边还是别人的内容」——必须一起清掉。
      $("tmPBody").innerHTML =
        '<div class="tmPEmpty"><b>产物面板</b>' +
        '<span>这个任务还没有产物。</span>' +
        '<span class="dim">AI 每跑完一步，产物会出现在上面的标签里。</span></div>';
      // 没有产物就别拿一块空面板占掉半个工作区；出产物时会自动展开
      if (taskChanged) toggleProductPanel(false);
    }
  }

  function toggleProductPanel(force) {
    ST.pvOpen = force != null ? force : !ST.pvOpen;
    const p = $("tmProducts");
    if (p) p.classList.toggle("closed", !ST.pvOpen);
    if ($("btnTmProducts")) $("btnTmProducts").classList.toggle("on", ST.pvOpen);
  }

  function paintPvTabs() {
    const bar = $("tmPTabs");
    if (!bar) return;
    bar.innerHTML = "";
    if (!ST.pvTabs.length) {
      bar.appendChild(el("div", "tmPTipEmpty", "暂无产物"));
      return;
    }
    ST.pvTabs.forEach((t) => {
      const b = el("div", "tmPTab" + (t.key === ST.pvActive ? " on" : ""));
      b.appendChild(el("span", "tmPTabLb", t.label));
      const n = el("span", "tmPTabN mono", String(t.items.length));
      b.appendChild(n);
      const x = el("span", "tmPTabX", "\u2715");
      x.title = "关闭这个标签";
      x.onclick = (ev) => {
        ev.stopPropagation();
        ST.pvTabs = ST.pvTabs.filter((q) => q.key !== t.key);
        if (ST.pvActive === t.key) {
          ST.pvActive = ST.pvTabs.length ? ST.pvTabs[0].key : null;
          if (ST.pvActive) openPvTab(ST.pvActive, true);
          else paintPvBodyEmpty();
        }
        paintPvTabs();
        if (!ST.pvTabs.length) toggleProductPanel(false);
      };
      b.appendChild(x);
      b.onclick = () => openPvTab(t.key, true);
      bar.appendChild(b);
    });
  }

  function paintPvBodyEmpty() {
    const body = $("tmPBody");
    if (!body) return;
    body.innerHTML = "";
    const d = el("div", "tmPEmpty");
    d.appendChild(el("b", null, "产物面板"));
    d.appendChild(el("span", null, "AI 每跑完一步，产物会出现在左上的标签里。"));
    d.appendChild(el("span", "dim", "也可以点对话里的产物卡片直接打开。"));
    body.appendChild(d);
  }

  /* 打开某个标签：显示产物详情（文本/图片/视频） */
  async function openPvTab(key, fromTab) {
    const t = ST.pvTabs.find((q) => q.key === key);
    if (!t) return;
    if (!fromTab) {
      // 从对话卡片点进来：如果这个标签还不存在，先同步再开
      if (!t) { await syncProductTabs(); return; }
    }
    ST.pvActive = key;
    ST.pvOpen = true;
    toggleProductPanel(true);
    paintPvTabs();

    const body = $("tmPBody");
    if (!body) return;
    body.innerHTML = "";

    // 成片确认卡：不走文件列表那套，直接渲染试验件审核界面
    if (t.kind === "trialshot") { renderTrialShotCard(body, t); return; }
    // 分镜看板：逐镜拍板界面
    if (t.kind === "storyboard") { renderStoryboardBoard(body, t); return; }

    // 标签内的文件列表（多个产物时）
    const list = el("div", "tmPList");
    t.items.forEach((it) => {
      const row = el("div", "tmPItem" + (ST.pvFile === it.name ? " on" : ""));
      row.appendChild(el("span", "tmPName", it.name));
      row.appendChild(el("span", "tmPMeta mono",
        it.dir ? (it.count || 0) + " 项" : fmtSize(it.size)));
      row.onclick = () => viewPvFile(t, it);
      list.appendChild(row);
    });
    if (t.items.length > 1) body.appendChild(list);

    // 默认显示第一个文件
    viewPvFile(t, t.items[0]);
  }

  /* ── 成片确认卡（2026-11-26 P1）：试验件审核界面 ──
     用户看成片 → 这个标签里逐个拍板：好 → 转正入库；不好 → 弃用。
     操作直调后端真值函数，成功后往对话流插一条〔系统〕消息通知总调度，
     并刷新卡片状态。拦截点在入库不在创建——这是「先用后入库」的界面那一半。 */
  const TRIAL_ROLE = { hook: "开场钩子", twist: "反转", context: "铺垫", feature: "要点",
                       material: "素材", proof: "佐证", season: "过渡", cta: "收尾" };
  function renderTrialShotCard(body, t) {
    const shot = t.shot || {};
    const items = shot.items || [];
    const segMap = {};                        // pid → ["第3段·开场钩子", ...]
    (shot.segments || []).forEach((sg) => {
      (sg.parts || []).forEach((pid) => {
        (segMap[pid] = segMap[pid] || []).push("第" + (sg.idx + 1) + "段" + (TRIAL_ROLE[sg.role] ? "·" + TRIAL_ROLE[sg.role] : ""));
      });
    });
    body.innerHTML = "";
    const wrap = el("div", "trialCard");
    wrap.appendChild(el("div", "tcHead",
      "这支成片用到了 " + items.length + " 个试验零件。看完成片逐个拍板：效果好 → 转正入库；不好 → 弃用。"));
    items.forEach((it) => {
      const row = el("div", "tcRow st-" + it.status);
      const top = el("div", "tcTop");
      top.appendChild(el("span", "tcName", it.name));
      const badge = el("span", "tcBadge",
        it.status === "official" ? "已转正" : it.status === "dropped" ? "已弃用" : "试验中");
      top.appendChild(badge);
      row.appendChild(top);
      if (it.desc) row.appendChild(el("div", "tcDesc", it.desc));
      const used = segMap[it.id] || [];
      if (used.length) row.appendChild(el("div", "tcSegs", "出现在：" + used.join("、")));
      if (it.status === "trial") {
        const acts = el("div", "tcActs");
        const ok = el("button", "tcBtn ok", "✓ 转正入库");
        ok.onclick = async () => {
          ok.disabled = true; ok.textContent = "转正中…";
          try {
            const r = await post("/api/trial/promote", { id: it.id, task: ST.curId, note: "界面成片确认卡" });
            chatMsg("〔系统〕已把试验件「" + it.name + "」转正入库（出处：" + (ST.curId || "界面操作") + "），总调度后续编排可直接使用。", "ai");
            toast(r.msg || "已转正入库", "ok");
            refreshTrialCard(body);
          } catch (e) { ok.disabled = false; ok.textContent = "✓ 转正入库"; toast("转正失败：" + e.message, "bad"); }
        };
        const no = el("button", "tcBtn no", "✕ 弃用");
        no.onclick = async () => {
          no.disabled = true; no.textContent = "弃用中…";
          try {
            const r = await post("/api/trial/drop", { id: it.id, task: ST.curId, note: "成片效果不好（界面确认卡）" });
            chatMsg("〔系统〕用户已弃用试验件「" + it.name + "」，渲染端已摘除。", "ai");
            toast(r.msg || "已弃用", "ok");
            refreshTrialCard(body);
          } catch (e) { no.disabled = false; no.textContent = "✕ 弃用"; toast("弃用失败：" + e.message, "bad"); }
        };
        acts.append(ok, no);
        row.appendChild(acts);
      }
      wrap.appendChild(row);
    });
    // ── S12（2026-12-01）：本片编排引用的 trial 配方卡一并拍板 ──
    //    对标反拆/蒸馏产的卡先用后准：生产可检索选用，成片确认才转正。
    const cards = shot.cards || [];
    if (cards.length) {
      wrap.appendChild(el("div", "tcHead",
        "这支片的编排还引用了 " + cards.length + " 张 trial 配方卡（对标吸收产，先用后准）。逐张拍板："));
      cards.forEach((c) => {
        const row = el("div", "tcRow st-trial");
        const top = el("div", "tcTop");
        top.appendChild(el("span", "tcName", c.id));
        top.appendChild(el("span", "tcBadge", "试验中"));
        row.appendChild(top);
        if (c.one_liner) row.appendChild(el("div", "tcDesc", "[" + (c.category || "") + "] " + c.one_liner));
        const acts = el("div", "tcActs");
        const ok = el("button", "tcBtn ok", "✓ 转正");
        ok.onclick = async () => {
          ok.disabled = true; ok.textContent = "转正中…";
          try {
            await post("/api/recipe/promote", { id: c.id, name: c.id, task: ST.curId, note: "成片确认卡转正" });
            chatMsg("〔系统〕已把配方卡「" + c.id + "」转正（出处：" + (ST.curId || "界面操作") + "），后续编排可直接使用。", "ai");
            toast("配方卡已转正", "ok");
            refreshTrialCard(body);
          } catch (e) { ok.disabled = false; ok.textContent = "✓ 转正"; toast("转正失败：" + e.message, "bad"); }
        };
        const no = el("button", "tcBtn no", "✕ 弃用");
        no.onclick = async () => {
          no.disabled = true; no.textContent = "弃用中…";
          try {
            await post("/api/recipe/drop", { name: c.id, task: ST.curId, note: "成片效果不好（界面确认卡）" });
            chatMsg("〔系统〕用户已弃用配方卡「" + c.id + "」，配方库货架已摘下。", "ai");
            toast("配方卡已弃用", "ok");
            refreshTrialCard(body);
          } catch (e) { no.disabled = false; no.textContent = "✕ 弃用"; toast("弃用失败：" + e.message, "bad"); }
        };
        acts.append(ok, no);
        row.appendChild(acts);
        wrap.appendChild(row);
      });
    }
    body.appendChild(wrap);
    // 2026-11-27 他拍板：风格库概念已废（待选组合/已存风格 UI 已砍），
    // 成片确认卡不再提议「存成风格」——节奏/配色由分镜 palette + 经验账本承担。
  }
  async function appendStyleProposal(box) {
    let r = null;
    try { r = await api(withTask("/api/shot/proposal")); } catch (e) { return; }
    if (!r || !r.ok) return;
    const p = r.proposal || {};
    const pr = (p.params && p.params.rhythm_per_segment) || [];
    const forms = (p.params && p.params.forms) || {};
    const segs = (p.params && p.params.segments) || 0;
    // 形态用大白话归纳：哪种占主导就说哪种，不甩三个数字让他自己猜
    let formCn = "混合形态";
    const fe = [["纯字标题", forms.plain_text || 0], ["标题", forms.headline || 0], ["气泡", forms.bubbles || 0]];
    fe.sort((a, b) => b[1] - a[1]);
    if (fe[0][1] > 0) {
      formCn = segs && fe[0][1] >= segs * 0.7
        ? "以" + fe[0][0] + "为主"
        : fe[0][0] + "为主，混有其他形态";
    }
    // 零件 id → 人话名（ST.parts 是 /api/parts 缓存；映射不到就藏掉 id 行，别甩裸 id）
    const lib = {};
    (ST.parts && (ST.parts.items || ST.parts) || []).forEach((x) => { if (x && x.id) lib[x.id] = x.name || x.id; });
    const pnames = (p.params && p.params.distinct_parts || []).map((id) => lib[id]).filter(Boolean);
    const c = el("div", "tcProposal");
    c.appendChild(el("div", "tcPropTitle", "把这套片子节奏存成风格？"));
    c.appendChild(el("div", "tcPropHint",
      "下面是这片实际用到的排版参数（机器量出来的，不是形容词）。起个名存进风格库，" +
      "以后剪同类视频时 AI 会把它当默认倾向参考——不强制，也可以不存。"));
    c.appendChild(el("div", "tcPropBody",
      `共 ${segs} 段，每段组件数 [${pr.join(",")}]；` +
      `全片用到 ${pnames.length || (p.params && p.params.distinct_parts_n) || 0} 种零件；` +
      `形态${formCn}。`));
    if (pnames.length) {
      c.appendChild(el("div", "tcPropParts", "用到的东西：" + pnames.join("、")));
    }
    const nm = el("input", "tcPropName");
    nm.placeholder = "给这套节奏起个名（如：金格06节奏）";
    const save = el("button", "tcBtn ok", "✓ 存入风格库");
    save.onclick = async () => {
      const name = nm.value.trim();
      if (!name) { toast("先起个名再存", "bad"); nm.focus(); return; }
      save.disabled = true; save.textContent = "入库中…";
      try {
        const r2 = await post("/api/style/propose", { name, task: ST.curId, proposal: p, desc: "" });
        chatMsg("〔系统〕用户已把本片沉淀存成风格「" + name + "」（出处：" + (ST.curId || "") + "，未挂载）。", "ai");
        toast(r2.msg || "已入库", "ok");
        save.textContent = "✓ 已入库";
      } catch (e) {
        save.disabled = false; save.textContent = "✓ 存入风格库";
        toast("入库被拒：" + e.message, "bad");
      }
    };
    const row = el("div", "tcPropActs");
    row.append(nm, save);
    c.appendChild(row);
    box.appendChild(c);
  }
  async function refreshTrialCard(body) {
    // 操作后整卡重拉（状态变了），并同步标签栏徽标
    try {
      const shot = await api(withTask("/api/trial/shot"));
      const t = ST.pvTabs.find((q) => q.key === "trialshot");
      if (t) t.shot = shot;
      if (!shot.items || !shot.items.length) {          // 都处理完了 → 标签收掉
        ST.pvTabs = ST.pvTabs.filter((q) => q.key !== "trialshot");
        paintPvTabs();
        paintPvBodyEmpty();
        return;
      }
      renderTrialShotCard(body, t || { shot });
    } catch (e) { toast("刷新失败：" + e.message, "bad"); }
  }

  /* ── 分镜看板（2026-11-27 P2 分镜确认制）──
     AI 出的分镜设计稿（每镜文案/布局/配色/动效大白话），用户在这里逐镜拍板：
     ✓ 过 / ✕ 驳回，字段可直接改（改完点该镜的 ✓ 一起提交）。
     全镜通过 → 状态锁定为「已确认」，编排阶段吃这份稿当强约束。
     驳回或改动后状态回到「待确认」，用户确认完可以在对话里说「按分镜排」。 */
  const SB_ROLE = { hook: "开场钩子", twist: "反转", context: "铺垫",
                    feature: "要点", proof: "佐证", material: "素材",
                    season: "过渡", cta: "收尾" };
  function renderStoryboardBoard(body, t) {
    const sb = t.sb || {};
    const choreo = t.choreo || null;
    const chMap = {};
    ((choreo && choreo["镜头"]) || []).forEach((c) => { chMap[c["序号"]] = c; });
    const shots = sb.shots || [];
    const confirmed = sb.status === "confirmed";
    body.innerHTML = "";
    // 滚动包裹（他报：10 镜超出面板被裁且无滚动条）——看板自己滚，不依赖外层
    const scroll = el("div", "sbScroll");
    body.appendChild(scroll);
    const wrap = el("div", "sbBoard");
    scroll.appendChild(wrap);
    const head = el("div", "tcHead sbHead");
    const KIND_LB = { person: "①真人出镜", audio: "②只有音频", tts: "③只有文案", none: "形态未定" };
    const kindLb = KIND_LB[sb.voice_kind || "none"] || "";
    const okN = shots.filter((s) => s.approved === true).length;
    const pal = sb.palette || {};
    head.appendChild(el("span", null,
      "分镜设计稿「" + (sb.title || "") + "」· " + shots.length + " 镜 · 已过 " + okN + " 镜" +
      (kindLb ? " · " + kindLb : "") +
      (pal.bg ? " · 全片配色 " + pal.bg + " / " + pal.accent : "") +
      (sb.palette_chosen && sb.palette_chosen.name ? " ·「" + sb.palette_chosen.name + "」" : "") +
      (confirmed ? " · ✅ 已确认（编排按这份稿来）" : " · 待你逐镜拍板")));
    wrap.appendChild(head);
    if (confirmed) {
      const unlock = el("button", "tcBtn no sbUnlock", "解锁重改");
      unlock.title = "改动任意一镜后状态回到待确认，重新逐镜拍板";
      unlock.onclick = async () => {
        // 全镜 approved 置 null：传 decisions 空数组 + edits 空对象不够，
        // 用「驳回一镜再恢复」太绕——直接发一个 reset 语义：改第一镜 approved=false
        try {
          await post("/api/storyboard/confirm", { task: ST.curId, decisions: [{ i: shots[0].i, approved: false }], edits: {} });
          toast("已解锁，改完逐镜再点通过", "ok");
          refreshStoryboardBoard(body);
        } catch (e) { toast("解锁失败：" + e.message, "bad"); }
      };
      head.appendChild(unlock);
    }
    // ── S6 预览挑色（2026-11-30）：候选试穿缩略图，点一张全片锁色 ──
    // 每张=第一镜真实画面穿该配色（服务端现场渲，缓存带色标）；不挑就用 AI 推荐的。
    const cands = sb.palette_candidates || [];
    if (cands.length && ST.curId) {
      const strip = el("div", "palStrip");
      strip.appendChild(el("div", "palTitle",
        "预览挑色 · 同一镜头试不同配色衣服，点一张 = 全片锁色" +
        (confirmed ? "（已锁稿仍可换，换完整片重穿）" : "（不挑就用 AI 推荐的）")));
      const row = el("div", "palRow");
      cands.forEach((c, idx) => {
        const isSel = sb.palette_chosen && sb.palette_chosen.name === c.name;
        const it = el("div", "palCand" + (c.ai_pick ? " ai" : "") + (isSel ? " sel" : ""));
        const img = el("img", "palThumb");
        img.loading = "lazy";
        img.alt = c.name;
        img.src = "/api/storyboard/thumb?task=" + encodeURIComponent(ST.curId) +
                  "&i=1&v=" + (t.mtime || "") + "&cc=" + idx +
                  "&bg=" + encodeURIComponent(c.bg) +
                  "&accent=" + encodeURIComponent(c.accent);
        img.onerror = () => it.classList.add("noimg");
        it.appendChild(img);
        const nm = el("div", "palName");
        nm.appendChild(document.createTextNode(c.name));
        if (c.ai_pick) nm.appendChild(el("span", "palTagAi", "AI 推荐"));
        if (isSel) nm.appendChild(el("span", "palTagSel", "✓ 已锁"));
        it.appendChild(nm);
        if (c.why) it.appendChild(el("div", "palWhy", c.why));
        it.title = c.bg + " / " + c.accent;
        it.onclick = async () => {
          try {
            const r = await post("/api/palette/choose", { task: ST.curId, name: c.name, idx: idx });
            if (!r || !r.ok) throw new Error((r && r.error) || "挑色失败");
            toast("全片已锁配色「" + c.name + "」——每镜小样与封面同步换装", "ok");
            refreshStoryboardBoard(body);
          } catch (e) { toast(e.message, "bad"); }
        };
        row.appendChild(it);
      });
      strip.appendChild(row);
      wrap.appendChild(strip);
    }
    shots.forEach((s) => {
      const st = s.approved === true ? "ok" : s.approved === false ? "no" : "wait";
      const row = el("div", "sbShot st-" + st + (confirmed ? " locked" : ""));
      const top = el("div", "sbTop");
      top.appendChild(el("span", "sbIdx mono", "#" + s.i));
      top.appendChild(el("span", "sbRole", SB_ROLE[s.role] || s.role || ""));
      top.appendChild(el("span", "sbText", s.text_short || ""));
      // 时长：打过点显示真实时间轴，否则显示预估（文案分镜口径，03:34 他拍板）
      if (typeof s.t_start === "number" && typeof s.t_end === "number") {
        top.appendChild(el("span", "sbTime mono",
          `${s.t_start.toFixed(1)}~${s.t_end.toFixed(1)}s`));
      } else if (s.est_sec) {
        top.appendChild(el("span", "sbTime mono", `约${s.est_sec}s`));
      }
      top.appendChild(el("span", "sbBadge", st === "ok" ? "✓ 过" : st === "no" ? "✕ 驳回" : "待拍板"));
      row.appendChild(top);
      // PNG 示意图（他要求：分镜要出示意图，看图拍板不凭文字脑补）——
      // 服务端现场渲染+缓存，出不了图就不占位
      if (ST.curId) {
        const img = el("img", "sbThumb");
        img.alt = "第" + s.i + "镜示意图";
        img.loading = "lazy";
        img.src = "/api/storyboard/thumb?task=" + encodeURIComponent(ST.curId) +
                  "&i=" + s.i + "&v=" + (t.mtime || "");
        img.onerror = () => img.remove();
        row.appendChild(img);
      }
      // 四样描述：画面 / 版式 / 配色 / 动效（confirmed 时只读）——他说全要齐
      const fields = [
        ["scene", "画面", s.scene],
        ["layout", "版式", s.layout],
        ["color", "配色", s.color],
        ["motion", "动效", s.motion],
      ];
      const grid = el("div", "sbGrid");
      fields.forEach(([k, lb, v]) => {
        const cell = el("div", "sbCell");
        cell.appendChild(el("span", "sbLb", lb));
        const inp = el("input", "sbInp");
        inp.value = v || "";
        inp.dataset.i = s.i; inp.dataset.k = k;
        if (confirmed) inp.disabled = true;
        cell.appendChild(inp);
        grid.appendChild(cell);
      });
      row.appendChild(grid);
      if ((s.layers || []).length) {
        row.appendChild(el("div", "sbLayers",
          "图层 " + s.layers.length + "：" + s.layers.join(" / ")));
      }
      // 建议零件 → 组件说明芯片（id 太干，翻译成人话：名 + 干什么用）
      const pids = s.part_ids || (s.part_hint ? [s.part_hint] : []);
      if (pids.length) {
        const lib = {};
        ((ST.parts && (ST.parts.items || ST.parts)) || []).forEach((x) => {
          if (x && x.id) lib[x.id] = { name: x.name || x.id, desc: x.desc || "" };
        });
        const prow = el("div", "sbPartsRow");
        prow.appendChild(el("span", "sbLb", "建议零件 " + pids.length + " 个"));
        const chips = el("div", "sbChips");
        pids.forEach((id) => {
          const it = lib[id] || { name: id, desc: "" };
          const chip = el("span", "sbChip");
          chip.title = id + (it.desc ? "\n" + it.desc : "");
          chip.textContent = it.name + (it.desc ? "｜" + it.desc : "");
          chips.appendChild(chip);
        });
        prow.appendChild(chips);
        row.appendChild(prow);
      }
      if (s.part_note) row.appendChild(el("div", "sbNote", "配合思路：" + s.part_note));
      // 节拍时间线（他拍板：画面跟着文案连续长出来，不是静态版式撑全场）
      if ((s.beats || []).length) {
        const brow = el("div", "sbBeats");
        brow.appendChild(el("span", "sbLb", "节拍 " + s.beats.length + " 拍"));
        const tl = el("div", "sbBeatTl");
        s.beats.forEach((b) => {
          const bt = el("span", "sbBeat");
          bt.appendChild(el("b", "sbBeatAt", Number(b.at).toFixed(1) + "s"));
          bt.appendChild(el("span", "sbBeatAct", b.act || ""));
          tl.appendChild(bt);
        });
        brow.appendChild(tl);
        row.appendChild(brow);
      }
      // ── S6 编排明细（2026-11-30）：吃 choreography.json 真身 ──
      // 看板展示的就是编排表真值文件：配方来源/动作落点（讲哪句话+词号+拍号）/衔接/SFX/铁规则自查。
      const ch = chMap[s.i];
      if (ch) {
        const cw = el("div", "sbChoreo");
        cw.appendChild(el("div", "sbChTitle", "编排表（施工单真值 · 拍号/词号编译后落时间）"));
        const rec = ch["配方"] || {};
        const rrow = el("div", "sbChRow");
        rrow.appendChild(el("span", "sbChLb", "配方"));
        const chip = el("span", "sbChChip", String(rec["卡名"] || "—"));
        chip.title = "点开看配方卡全文";
        chip.style.cursor = "pointer";
        chip.onclick = async () => {
          const cid = String(rec["卡名"] || "").trim();
          if (!cid || cid === "—") return;
          try {
            const r = await api("/api/recipe/card?id=" + encodeURIComponent(cid));
            if (!r || !r.ok) throw new Error((r && r.error) || "读不到");
            modal("配方卡 · " + cid,
              "<pre class='mono' style='white-space:pre-wrap;max-height:60vh;overflow:auto'>" +
              (r.text || "").replace(/</g, "&lt;") + "</pre>" +
              (r.file ? "<div class='dim mono' style='margin-top:6px'>原件：" + r.file + "</div>" : ""));
          } catch (e) { toast(e.message, "bad"); }
        };
        rrow.appendChild(chip);
        const srcTxt = String(rec["来源"] || "").trim();
        if (srcTxt) rrow.appendChild(el("span", "sbChSrc" + (/自造/.test(srcTxt) ? " trial" : ""),
                                        srcTxt.split("（")[0].slice(0, 14)));
        if (rec["自造状态"]) rrow.appendChild(el("span", "sbChSrc trial", "trial"));
        if (rec["怎么做"]) rrow.appendChild(el("span", "sbChWhy", String(rec["怎么做"]).slice(0, 56)));
        cw.appendChild(rrow);
        (ch["动作"] || []).forEach((a) => {
          const lw = a["落点词"] || {};
          const dr = a["落点鼓"] || {};
          const peak = /白闪|震屏|(?<!不)砸|爆点|重击/i.test(a["动效"] || "");
          const rowA = el("div", "sbAct" + (peak ? " peak" : ""));
          const L = el("div", "sbActL");
          L.appendChild(el("span", "sbActBeat",
            (dr["类型"] || "?") + " #" + (dr["拍号"] != null ? dr["拍号"] : "?")));
          L.appendChild(el("span", "sbActWord",
            "词" + JSON.stringify(lw["词号"] || []) + (lw["字窗"] ? " · " + lw["字窗"] : "")));
          rowA.appendChild(L);
          const R = el("div", "sbActR");
          R.appendChild(el("div", "sbActSays",
            "讲「" + (a["讲哪句话"] || "—") + "」" + (a["换算参考"] ? " · " + a["换算参考"] : "")));
          const mv = el("div", "sbActMotion");
          mv.appendChild(document.createTextNode(a["动效"] || "—"));
          if (peak) mv.appendChild(el("span", "sbPeakTag", "★峰值"));
          R.appendChild(mv);
          rowA.appendChild(R);
          // S8：动作级 SFX 结构化芯片（与混音链同源——type+db+为什么，时刻=本动作落点鼓）
          if (a["sfx"] && typeof a["sfx"] === "object") {
            const sx = a["sfx"];
            const rowS = el("div", "sbChRow sbSfxRow");
            rowS.appendChild(el("span", "sbChLb", "SFX"));
            rowS.appendChild(el("span", "sbChChip sbSfxChip",
              "♪ " + (sx["type"] || "?") + (sx["db"] != null ? " " + sx["db"] + "dB" : "")));
            if (sx["为什么"]) rowS.appendChild(el("span", "sbChWhy", String(sx["为什么"]).slice(0, 60)));
            cw.appendChild(rowS);
          }
          cw.appendChild(rowA);
        });
        if (ch["衔接"]) cw.appendChild(el("div", "sbChFoot", "衔接｜" + ch["衔接"]));
        const iron = ch["铁规则自查"] || {};
        if (iron["哪句话哪个字"]) {
          const det = el("details", "sbIron");
          det.appendChild(el("summary", null, "铁规则自查（讲哪句话落在哪个字 / 去掉会少什么 / 是否装饰）"));
          det.appendChild(el("div", "sbIronBody",
            "① 主打动作：" + (iron["哪句话哪个字"] || "") +
            "\n② 去掉这个动作：" + (iron["去掉这个动作信息少什么"] || "") +
            "\n③ 是否装饰：" + (iron["是否装饰"] || "")));
          cw.appendChild(det);
        }
        row.appendChild(cw);
      }
      if (!confirmed) {
        const acts = el("div", "tcActs");
        const ok = el("button", "tcBtn ok", "✓ 这镜过");
        ok.onclick = async () => {
          ok.disabled = true;
          try {
            await post("/api/storyboard/confirm", {
              task: ST.curId,
              decisions: [{ i: s.i, approved: true }],
              edits: collectSbEdits(row, s.i),
            });
            toast("第" + s.i + "镜通过", "ok");
            refreshStoryboardBoard(body);
          } catch (e) { ok.disabled = false; toast("失败：" + e.message, "bad"); }
        };
        const no = el("button", "tcBtn no", "✕ 驳回");
        no.onclick = async () => {
          no.disabled = true;
          try {
            await post("/api/storyboard/confirm", {
              task: ST.curId,
              decisions: [{ i: s.i, approved: false }],
              edits: collectSbEdits(row, s.i),
            });
            toast("第" + s.i + "镜已驳回——改字后可再点「这镜过」", "ok");
            refreshStoryboardBoard(body);
          } catch (e) { no.disabled = false; toast("失败：" + e.message, "bad"); }
        };
        acts.append(ok, no);
        row.appendChild(acts);
      }
      wrap.appendChild(row);
    });
    // 底部：一键全过（还有未过的镜才出现）
    if (!confirmed && shots.some((s) => s.approved !== true)) {
      const all = el("button", "tcBtn ok sbAll", "✓ 全部通过，锁稿");
      all.onclick = async () => {
        all.disabled = true; all.textContent = "提交中…";
        try {
          const r = await post("/api/storyboard/confirm", {
            task: ST.curId,
            decisions: shots.map((s) => ({ i: s.i, approved: true })),
            edits: {},
          });
          if (r.status === "confirmed") {
            chatMsg("〔系统〕用户已在分镜看板确认了分镜设计稿（" + shots.length + " 镜全部通过）。", "ai");
            toast("分镜稿已锁定，编排将按这份稿来", "ok");
          }
          refreshStoryboardBoard(body);
        } catch (e) { all.disabled = false; all.textContent = "✓ 全部通过，锁稿"; toast("失败：" + e.message, "bad"); }
      };
      wrap.appendChild(all);
    }
    // 🔴 注意：wrap 已挂进 sbScroll（上面），这里绝不能再 body.appendChild(wrap) ——
    //   appendChild 会把节点从 sbScroll 里**移走**，滚动层变空壳、看板直接被
    //   tmPBody 的 overflow:hidden 裁掉（03:34 他报「压根看不到下面的内容」的根因）。
  }
  /* 收集本镜行里改过的字段 → edits 载荷 */
  function collectSbEdits(row, i) {
    const edits = {};
    row.querySelectorAll(".sbInp").forEach((inp) => {
      edits[inp.dataset.k] = inp.value;
    });
    return { [i]: edits };
  }
  async function refreshStoryboardBoard(body) {
    try {
      const sb = await api(withTask("/api/storyboard"));
      const t = ST.pvTabs.find((q) => q.key === "storyboard");
      if (t) { t.sb = sb.storyboard; t.choreo = sb.choreo || null; }
      renderStoryboardBoard(body, t || { sb: sb.storyboard, choreo: sb.choreo || null });
    } catch (e) { toast("刷新失败：" + e.message, "bad"); }
  }

  /* 渲染单个产物文件：文本给全文、图片给图、视频给播放器 */
  function viewPvFile(t, it) {
    ST.pvFile = it.name;
    const body = $("tmPBody");
    if (!body) return;
    [...body.querySelectorAll(".tmPItem")].forEach((r) => {
      r.classList.toggle("on", r.querySelector(".tmPName").textContent === it.name);
    });
    let view = body.querySelector(".tmPView");
    if (!view) {
      view = el("div", "tmPView");
      body.appendChild(view);
    }
    view.innerHTML = "";
    $("tmPEmpty") && ($("tmPEmpty").style.display = "none");

    if (it.dir) {
      view.appendChild(el("div", "tmPEmptyTxt",
        `${it.name} 是个目录（${it.count || 0} 项）。去「产物」页面可展开查看。`));
      return;
    }
    const ext = (it.name.split(".").pop() || "").toLowerCase();
    const url = it.url || ("/t/" + ST.curId + "/" + it.name);

    if (["png", "jpg", "jpeg", "webp", "gif"].includes(ext)) {
      const im = el("img", "tmPImg"); im.src = url; im.loading = "lazy";
      view.appendChild(im);
    } else if (["mp4", "webm", "mov"].includes(ext)) {
      const v = el("video", "tmPVideo"); v.src = url; v.controls = true; v.preload = "metadata";
      view.appendChild(v);
    } else if (["md", "txt", "json", "srt"].includes(ext)) {
      const holder = el("div", "tmPViewBody", "读取中…");
      view.appendChild(holder);
      fetch(it.url || ("/t/" + ST.curId + "/" + encodeURI(it.name)))
        .then((r) => r.text())
        .then((txt) => {
          // ★ 稿子按「文稿」排，不按「数据」排（2026-11-24 用户要求）
          if (ext === "json" && it.name === "script.json") return renderScriptProse(holder, txt);
          if (ext === "md") return renderProse(holder, txt);
          if (ext === "json") {
            try { txt = JSON.stringify(JSON.parse(txt), null, 2); } catch (e) {}
          }
          holder.textContent = txt.slice(0, 60000);
          holder.classList.add("mono");
        })
        .catch(() => { holder.textContent = "读不出来（可能不是文本）"; });
    } else {
      view.appendChild(el("div", "tmPEmptyTxt",
        `这种格式（.${ext}）预览不了。点「打开目录」在系统里看。`));
    }
  }

  /* ── 口播稿：按「文稿」排，不按「数据」排 ──
     用户原话（2026-11-24）：「口播脚本文案应该按照人类的阅读习惯，
     不应该采用代码的方式写，应该是按照写作的方式写」。
     之前这里直接把 script.json 美化成一坨 JSON，人要在大括号里找自己念的句子。
     现在：标题大、每段小标题、正文用正常字号和行距；
     原 JSON 收进底部折叠里，排查时才展开 —— 数据不是给人读的，藏起来但别删。 */
  function renderScriptProse(host, txt) {
    let doc = null;
    try { doc = JSON.parse(txt); } catch (e) {}
    if (!doc || !Array.isArray(doc.segments)) { host.textContent = String(txt).slice(0, 20000); return; }
    const ROLE = { hook: "开场钩子", twist: "反转", context: "铺垫", feature: "要点",
                   material: "素材", proof: "佐证", season: "过渡", cta: "收尾" };
    host.innerHTML = "";
    host.classList.remove("mono");
    const wrap = el("div", "scriptDoc");
    wrap.appendChild(el("h2", "sdTitle", doc.title || "文案分镜"));
    const chars = doc.segments.reduce((n, s) => n + ((s.text || "").length), 0);
    // 文案分镜口径（2026-11-27 他拍板）：稿子分段=大段落分镜，每段有职责+时长；
    // 打过时间戳（有音视频）就显示真实时间轴，没打就显示预估
    const timed = doc.segments.length && doc.segments.every((s) =>
      typeof s.t_start === "number" && typeof s.t_end === "number");
    wrap.appendChild(el("div", "sdMeta",
      `${doc.segments.length} 个分镜段 · 约 ${chars} 字 · ` +
      (timed ? `已按音视频打点 · 全片 ${doc.segments[doc.segments.length - 1].t_end.toFixed(1)}s`
             : `念下来约 ${Math.round(chars / 4.4)} 秒（预估）`)));
    doc.segments.forEach((s, i) => {
      const sec = el("div", "sdSeg");
      const h = el("div", "sdHead");
      h.appendChild(el("span", "sdNo", `第 ${i + 1} 段`));
      if (ROLE[s.role]) h.appendChild(el("span", "sdRole", ROLE[s.role]));
      // 时长徽标：打过点显示真实时间轴，否则显示字数预估
      if (timed) {
        h.appendChild(el("span", "sdTime",
          `${s.t_start.toFixed(1)}s → ${s.t_end.toFixed(1)}s（${(s.t_end - s.t_start).toFixed(1)}s）`));
      } else if (s.est_sec) {
        h.appendChild(el("span", "sdTime", `约 ${s.est_sec}s`));
      }
      sec.appendChild(h);
      if (s.purpose) sec.appendChild(el("div", "sdPurpose", "职责：" + s.purpose));
      sec.appendChild(el("p", "sdText", s.text || ""));
      wrap.appendChild(sec);
    });
    const det = document.createElement("details");
    det.className = "sdRaw";
    const sum = document.createElement("summary");
    sum.textContent = "看原始数据（script.json，给机器读的）";
    det.appendChild(sum);
    det.appendChild(el("pre", "tmPText mono", JSON.stringify(doc, null, 2)));
    wrap.appendChild(det);
    host.appendChild(wrap);
  }

  /* 普通 markdown/文稿：只认标题、引用、段落。
     不引第三方库 —— 产物里的 md 都是我们自己生成的，格式可控。 */
  function renderProse(host, txt) {
    host.innerHTML = "";
    host.classList.remove("mono");
    const wrap = el("div", "proseDoc");
    String(txt).split(/\n{2,}/).forEach((block) => {
      const b = block.trim();
      if (!b) return;
      if (b.startsWith("### ")) wrap.appendChild(el("h4", "pdH4", b.slice(4)));
      else if (b.startsWith("## ")) wrap.appendChild(el("h3", "pdH3", b.slice(3)));
      else if (b.startsWith("# ")) wrap.appendChild(el("h2", "pdH2", b.slice(2)));
      else if (/^>\s?/.test(b)) wrap.appendChild(el("blockquote", "pdQuote", b.replace(/^>\s?/gm, "")));
      else wrap.appendChild(el("p", "pdP", b.replace(/\n/g, " ")));
    });
    host.appendChild(wrap);
  }

  /* ═══════════════ 成片预览（独立面板，首页不再占位）═══════════════
     首页只看状态和分段；要看成片就点右侧标签，用完收起。 */
  function mountPreview(p) {
    p = p || ST.project || {};
    const video = $("previewVideo"), empty = $("previewEmpty"), nm = $("pvName");
    if (!video || !empty) return;
    if (p.proxyUrl) {
      if (video.dataset.src !== p.proxyUrl) {
        video.dataset.src = p.proxyUrl;
        video.src = p.proxyUrl;
      }
      video.style.display = "";
      empty.style.display = "none";
      if (nm) nm.textContent = p.proxyUrl.split("/").pop() || "成片代理";
    } else {
      video.style.display = "none";
      empty.style.display = "";
      if (nm) nm.textContent = "无成片";
    }
    if ($("btnPublish")) $("btnPublish").style.display = p.proxyUrl ? "" : "none";
  }

  async function loadPreview() {
    try {
      const p = await api("/api/project");
      ST.project = p;
      mountPreview(p);
    } catch (e) { /* 拿不到就保持空态 */ }
  }

  /* ═══════════════ 第一屏：工作数据大屏 ═══════════════
     只用真数据。拿不到就显示「—」，绝不编造。 */
  const PLAT_NAME = { douyin: "抖音", channels: "视频号" };

  /* ── 概览：投入产出 ────────────────────────────────────────
     用户定的重点只有两个：片子拿到的结果 / token 消耗。
     所以第一屏只放这两样，且必须能对上——算不出比例的就不显示数字，
     显示「—」和原因，不拿估算糊过去。 */
  async function paintDash() {
    if (!$("ovFilms")) return;
    let io = null, home = null;
    try { io = await api("/api/io"); } catch (e) { /* 下面按空处理 */ }
    try { home = await api("/api/home"); ST.home = home; } catch (e) {}
    paintIo(io);
    if (home) {
      paintPublish(home.publish);
      paintTrend(home.publish);
      paintPlatChart(home.publish);
      paintPlan(home.plan);
      paintReview(home.review, home.tips);
    }
  }

  const _n = (n) => (n === null || n === undefined || n === "") ? "—" : Number(n).toLocaleString("en-US");
  const _k = (n) => {
    if (n === null || n === undefined) return "—";
    n = Number(n);
    if (n >= 1e8) return (n / 1e8).toFixed(2) + " 亿";
    if (n >= 1e4) return (n / 1e4).toFixed(1) + " 万";
    return n.toLocaleString("en-US");
  };

  function paintIo(io) {
    const t = (io && io.totals) || {};
    const has = !!(io && io.has_usage);

    // 投入
    $("ovTok").innerHTML = _k(t.tokens) + "<em>token</em>";
    $("ovRuns").textContent = has
      ? `${_n(t.runs)} 轮对话 · ${_n(t.films)} 支片`
      : "还没有任何模型调用记录";
    $("ovPrompt").textContent = _n(t.prompt);
    $("ovCompletion").textContent = _n(t.completion);
    $("ovPerFilm").textContent = (t.films && t.tokens) ? _k(Math.round(t.tokens / t.films)) : "—";

    // 换算（两边缺一边就不成立，直接说不成立）
    const rate = t.views_per_ktok;
    const rEl = $("ovRate");
    if (rate === null || rate === undefined) {
      rEl.textContent = "—";
      rEl.className = "na";
      $("ovRateHint").innerHTML = !t.tokens ? "还没有投入记录"
        : "投入有了<br>产出还没登记";
    } else {
      rEl.textContent = _n(rate);
      rEl.className = "";
      $("ovRateHint").innerHTML = `${_n(t.views)} 播放 /<br>${_k(t.tokens)} token`;
    }

    // 产出
    // 一点都没登记时大数给「—」，不给 0：0 会被读成「发了但没人看」，是两回事。
    $("ovViews").innerHTML = (t.views ? _k(t.views) : "—") + "<em>播放</em>";
    $("ovPubs").textContent = t.published
      ? `${_n(t.published)} 条已登记平台数据`
        + (t.unlinked_n ? ` · 另有 ${_n(t.unlinked_n)} 条没挂任务` : "")
      : (t.unlinked_n
          ? `台账里有 ${_n(t.unlinked_n)} 条，但都没挂任务，算不进投入产出`
          : "还没有登记过平台数据");
    // 核心三数：收藏 / 评论 / 私信。完播不进核心（用户 2026-11-24 定的口径）。
    // 没登记过就显示「—」，不显示 0 —— 0 会被读成「真的一条都没有」。
    const noPub = !t.published;
    const kv = (id, v) => {
      const e = $(id); if (!e) return;
      e.textContent = noPub ? "—" : _n(v || 0);
      e.className = noPub ? "na" : "";
    };
    kv("ovCollect", t.collects);
    kv("ovComment", t.comments);
    kv("ovDm", t.dms);
    const ld = $("ovLeads");
    if (ld) {
      if (noPub) {
        ld.innerHTML = t.unlinked_n
          ? '<span class="na">那 ' + _n(t.unlinked_n) + ' 条没挂任务，获客还没算进来</span>'
          : '<span class="na">还没有登记平台数据，算不出获客</span>';
      } else {
        ld.innerHTML = "获客（评论＋私信） <b>" + _n(t.leads || 0) + "</b> 条"
          + (t.leads_per_10k != null
              ? " · 每万播放 <b>" + _n(t.leads_per_10k) + "</b> 条" : "");
      }
    }

    // 一句话结论 —— 这就是「有说明」
    const lede = $("ovLede");
    if (!has) {
      lede.innerHTML = "还没有任何模型调用记录。跑一支片、或者投喂一条对标，这里才开始记 <b>投入</b>。";
    } else if (!t.published) {
      lede.innerHTML = `已经花掉 <b>${_k(t.tokens)} token</b> 做了 <b>${_n(t.films)} 支片</b>，`
        + (t.unlinked_n
            ? `台账里登记了 <b>${_n(t.unlinked_n)} 条</b>平台数据，`
              + `但都<b>没挂对应任务</b>（共 ${_n(t.unlinked_views)} 播放），所以还拼不出投入产出。`
              + "点「登记片子数据」把每条挂到对应任务上。"
            : "但<b>没有一条登记过平台数据</b> —— 现在还不知道哪条值、哪条白花。"
              + "点右上「登记片子数据」补一条，这张投入产出表才算成立。");
    } else {
      lede.innerHTML = `花了 <b>${_k(t.tokens)} token</b> 做 <b>${_n(t.films)} 支片</b>，`
        + `其中 <b>${_n(t.published)} 支</b>已发布，共 <b>${_k(t.views)} 播放</b>`
        + `、收藏 <b>${_n(t.collects)}</b>`
        + (t.leads != null ? `、带来 <b>${_n(t.leads)} 条</b>线索（评论＋私信）` : "")
        + "。";
    }

    // 脚注：口径 + 单价
    const p = (io && io.price) || {};
    $("ovNote").innerHTML = (io && io._note ? io._note : "")
      + (p.configured ? ` 单价 ${p.unit} 元/百万 token → 约 <b>¥${p.cost}</b>。`
                      : " 没配单价，所以这里只给 token、不折算成钱（不编汇率）。");

    // 基准徽标：库里有从对标学来的东西才算「个性化」，否则如实说是自带通用基准
    const base = $("ovBase");
    if (base) {
      const L2 = (io && io.lib) || { parts: 0, forms: 0, rules: 0 };
      const mine = (L2.parts || 0) + (L2.forms || 0);
      base.className = "ovBase" + (mine ? " personal" : "");
      base.innerHTML = "<i></i>" + (mine ? "已建立个性化基准"
        : "基础通用基准 · 未建个性化");
      base.title = mine ? "库里已有从对标学来的资产"
        : "现在用的是软件自带的基础基准。尽快投喂对标，画面才会照你的审美长";
    }

    paintIoFilms(io);
    paintIoModels(io);
    paintIoLib(io);
  }

  function paintIoFilms(io) {
    const box = $("ovFilms");
    if (!box) return;
    const rows = (io && io.films) || [];
    box.innerHTML = "";
    if (!rows.length) {
      box.innerHTML = '<div class="ovTblEmpty">还没有可对照的记录。<br>'
        + "先去「任务」把一支片跑完、发出去，回来登记数据，这张表才有第一行。</div>";
      return;
    }
    const hd = el("div", "ovTr hd");
    ["片子", "投入 token", "轮次", "片长", "播放", "获客", "每千 token 播放"].forEach((x, i) => {
      hd.appendChild(el("div", i === 6 ? "eff" : (i === 0 ? "nm" : "nu"), x));
    });
    box.appendChild(hd);
    rows.forEach((f) => {
      const r = el("div", "ovTr");
      const nm = el("div", "nm");
      nm.appendChild(el("i", f.views ? "live" : ""));
      let nmTxt = f.name || f.task || "—";
      const mm = /^task_(\d{4})(\d{2})(\d{2})_/.exec(nmTxt);
      if (mm) nmTxt = `未命名 · ${mm[2]}/${mm[3]}`;
      nm.appendChild(document.createTextNode(nmTxt));
      nm.title = (f.task || "") + (f.models && f.models.length ? "\n" + f.models.join(" / ") : "");
      r.appendChild(nm);
      r.appendChild(el("div", "nu hi", _n(f.tokens)));
      r.appendChild(el("div", "nu", _n(f.runs)));
      r.appendChild(el("div", f.sec ? "nu" : "nu na", f.sec ? fmtSec(f.sec) : "—"));
      r.appendChild(el("div", f.views ? "nu hi" : "nu na", f.views ? _n(f.views) : "未登记"));
      // 获客 = 评论 + 私信（转化核心）。明细挂 title，列里只给一个数。
      const leadEl = el("div", f.pub_n ? "nu" : "nu na", f.pub_n ? _n(f.leads || 0) : "未登记");
      leadEl.title = f.pub_n
        ? `收藏 ${_n(f.collects || 0)} · 评论 ${_n(f.comments || 0)} · 私信 ${_n(f.dms || 0)}`
        : "";
      r.appendChild(leadEl);
      const e = el("div", "eff");
      if (f.views_per_ktok == null) e.textContent = "—";
      else e.innerHTML = "<b>" + _n(f.views_per_ktok) + "</b>";
      r.appendChild(e);
      box.appendChild(r);
    });
  }

  function paintIoModels(io) {
    const box = $("ovModels");
    if (!box) return;
    const ms = (io && io.by_model) || [];
    box.innerHTML = "";
    if (!ms.length) {
      box.innerHTML = '<div class="ovTblEmpty">还没有按模型分开的记录。<br>'
        + "从现在起每次调用都会记下模型名，跑几轮就有了。</div>";
      return;
    }
    const max = Math.max.apply(null, ms.map((x) => x.tokens || 0)) || 1;
    ms.forEach((m) => {
      const w = el("div", "ovBar");
      const lb = el("div", "bl");
      lb.innerHTML = "<span>" + (m.model || "未知模型") + "</span><b>" + _k(m.tokens) + "</b>";
      const tr = el("div", "track");
      const i = el("i");
      i.style.width = Math.max(3, Math.round((m.tokens || 0) / max * 100)) + "%";
      tr.appendChild(i);
      w.appendChild(lb); w.appendChild(tr);
      box.appendChild(w);
    });
  }

  function paintIoLib(io) {
    const box = $("ovLib");
    if (!box) return;
    const L = (io && io.lib) || { parts: 0, forms: 0, rules: 0 };
    box.innerHTML = "";
    [["组件", L.parts], ["版式", L.forms], ["写作规则", L.rules]].forEach(([k, v]) => {
      const it = el("div", "ovLibIt");
      it.appendChild(el("b", v ? "" : "zero", String(v || 0)));
      it.appendChild(el("span", "", k));
      box.appendChild(it);
    });
    const note = el("div", "ovLibNote");
    note.innerHTML = (L.parts || L.forms || L.rules)
      ? "这些是能直接拿来画东西的本钱。想看每个是什么、什么时候用，去左边「库」。"
      : "库是空的 —— 预设全清掉了。现在出片只有中性占位，画面上限由投喂决定。<br>"
        + '<a id="ovGoFeed">去投喂一条对标 →</a>';
    box.appendChild(note);
    const a = $("ovGoFeed");
    if (a) a.onclick = () => showPanel("library");
  }

  /* ── 发布台账：抖音/视频号发过的片子 + 平台数据 ── */
  function paintPublish(pub) {
    if (!pub) return;
    $("pubTotal").textContent = pub.total ? `${pub.total} 条` : "";
    const st = $("pubStats");
    st.innerHTML = "";
    ["douyin", "channels"].forEach((k) => {
      const d = (pub.stats || {})[k] || { count: 0, view: 0, like: 0, comment: 0, follow: 0 };
      const c = el("div", "pStat");
      c.appendChild(el("div", "pName", PLAT_NAME[k] || k));
      c.appendChild(el("div", "pRow", `${d.count} 条 · 播放 ${d.view}`));
      c.appendChild(el("div", "pRow dim", `赞 ${d.like} · 评 ${d.comment} · 涨粉 ${d.follow}`));
      st.appendChild(c);
    });

    const box = $("pubList");
    box.innerHTML = "";
    const items = pub.recent || [];
    if (!items.length) {
      box.appendChild(el("div", "pEmpty",
        "台账是空的。发完片子点「＋ 登记一条」，把平台数据填进来——读不到真实数据，复盘就是猜。"));
      return;
    }
    items.forEach((x) => {
      const row = el("div", "pItem");
      const l1 = el("div", "pLine1");
      l1.appendChild(el("b", null, x.title || "(未命名)"));
      l1.appendChild(el("span", "pTag", PLAT_NAME[x.platform] || x.platform));
      row.appendChild(l1);
      const s2 = x.stats || {};
      row.appendChild(el("div", "pLine2",
        `${x.published_at || "—"} · 播放 ${s2.view || 0} · 赞 ${s2.like || 0} · 评 ${s2.comment || 0}`));
      row.onclick = () => editPublish(x);
      box.appendChild(row);
    });
  }

  /* ── 图表：纯 SVG 手画，不引第三方库（离线也能用） ── */
  function paintTrend(pub) {
    const box = $("trendChart");
    if (!box) return;
    const t = pub.trend || [];
    box.innerHTML = "";
    if (!t.length) { box.appendChild(el("div", "pEmpty", "没有数据")); return; }
    const maxV = Math.max(1, ...t.map((x) => x.view));
    const W = 100, H = 100;   // 用百分比坐标，随容器缩放
    const n = t.length;
    const pts = t.map((x, i) => {
      const px = n === 1 ? 50 : (i / (n - 1)) * 96 + 2;
      const py = 92 - (x.view / maxV) * 76;
      return { x: px, y: py, d: x };
    });
    const svg = `
      <svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" class="svgTrend">
        <line x1="0" y1="92" x2="100" y2="92" stroke="var(--line2)" stroke-width="0.6"/>
        <polyline points="${pts.map((p) => `${p.x},${p.y}`).join(" ")}"
          fill="none" stroke="var(--acc)" stroke-width="1.6"
          vector-effect="non-scaling-stroke" stroke-linejoin="round"/>
        ${pts.map((p) => `<circle cx="${p.x}" cy="${p.y}" r="1.6"
          fill="var(--acc)" vector-effect="non-scaling-stroke"/>`).join("")}
      </svg>`;
    box.innerHTML = svg;
    // 轴标签
    const lb = el("div", "chartAxis");
    [t[0], t[Math.floor(n / 2)], t[n - 1]].forEach((x) => {
      lb.appendChild(el("span", "mono", x.label));
    });
    box.appendChild(lb);
    // 峰值提示
    const peak = t.reduce((a, b) => (b.view > a.view ? b : a), t[0]);
    box.appendChild(el("div", "chartNote",
      peak.view > 0 ? `峰值 ${peak.label}：播放 ${peak.view}` : "这 14 天还没有回填播放数据"));
  }

  function paintPlatChart(pub) {
    const box = $("platChart");
    if (!box) return;
    const st = pub.stats || {};
    box.innerHTML = "";
    const rows = [
      { name: "抖音", d: st.douyin || {}, color: "var(--acc)" },
      { name: "视频号", d: st.channels || {}, color: "var(--acc2)" },
    ];
    const maxV = Math.max(1, ...rows.map((r) => r.d.view || 0));
    rows.forEach((r) => {
      const row = el("div", "barRow2");
      const top = el("div", "barTop");
      top.appendChild(el("span", null, r.name));
      top.appendChild(el("b", "mono", `${r.d.count || 0} 条`));
      row.appendChild(top);
      const track = el("div", "barTrack");
      const fill = el("i");
      fill.style.width = Math.max(2, ((r.d.view || 0) / maxV) * 100) + "%";
      fill.style.background = r.color;
      track.appendChild(fill);
      row.appendChild(track);
      row.appendChild(el("div", "barFoot mono",
        `播放 ${r.d.view || 0} · 赞 ${r.d.like || 0} · 评 ${r.d.comment || 0} · 涨粉 ${r.d.follow || 0}`));
      box.appendChild(row);
    });
    if (!(st.douyin && st.douyin.view) && !(st.channels && st.channels.view)) {
      box.appendChild(el("div", "chartNote", "两边播放都是 0，去台账把数据填上才有对比"));
    }
  }

  /* ── 今日计划 + 未完成 ── */
  function paintPlan(plan) {
    if (!plan) return;
    $("planDate").textContent = plan.date || "";
    const items = plan.today || [];
    const doneN = items.filter((x) => x.done).length;
    $("planCount").textContent = items.length ? `${doneN}/${items.length}` : "";
    const box = $("planList");
    box.innerHTML = "";
    if (!items.length) {
      box.appendChild(el("div", "pEmpty", "今天还没列计划。写 1-3 件事，比列十条做不完强。"));
    }
    items.forEach((x) => {
      const row = el("div", "plItem" + (x.done ? " done" : ""));
      const chk = el("input"); chk.type = "checkbox"; chk.className = "chk"; chk.checked = !!x.done;
      chk.onchange = async () => {
        try {
          const r = await post("/api/plan/done", { date: plan.date, id: x.id, done: chk.checked });
          ST.home = r; paintPlan(r.plan); paintReview(r.review, r.tips);
        } catch (e) { toast(e.message, "bad"); }
      };
      const tx = el("span", "plText", x.text);
      const del = el("span", "del", "✕");
      del.onclick = async (ev) => {
        ev.stopPropagation();
        try {
          const r = await post("/api/plan/remove", { date: plan.date, id: x.id });
          ST.home = r; paintPlan(r.plan); paintReview(r.review, r.tips);
        } catch (e) { toast(e.message, "bad"); }
      };
      row.append(chk, tx, del);
      box.appendChild(row);
    });

    const pend = plan.pending || [];
    $("pendCount").textContent = pend.length ? `${pend.length} 项` : "";
    const pb = $("pendList");
    pb.innerHTML = "";
    if (!pend.length) {
      pb.appendChild(el("div", "pEmpty dim", "没有欠账。"));
    }
    pend.forEach((x) => {
      const row = el("div", "pndItem");
      row.appendChild(el("span", "pndDate mono", x.date));
      row.appendChild(el("span", "pndText", x.text));
      row.onclick = async () => {
        try {
          const r = await post("/api/plan/done", { date: x.date, id: x.id, done: true });
          ST.home = r; paintPlan(r.plan); paintReview(r.review, r.tips);
          toast("已标记完成");
        } catch (e) { toast(e.message, "bad"); }
      };
      pb.appendChild(row);
    });
  }

  /* ── 复盘 + AI 建议 ── */
  function paintReview(rv, tips) {
    if (!rv) return;
    const box = $("reviewBox");
    box.innerHTML = "";
    const R = [
      ["任务总数", rv.tasks || 0],
      ["已成片", rv.rendered || 0],
      ["总时长", fmtSec(rv.seconds || 0)],
      ["AI 调用", rv.runs || 0],
      ["累计 token", (rv.tokens || 0) > 1000 ? ((rv.tokens / 1000).toFixed(1) + "k") : (rv.tokens || 0)],
    ];
    R.forEach(([k, v]) => {
      const row = el("div", "rvRow");
      row.appendChild(el("span", null, k));
      row.appendChild(el("b", "mono", String(v)));
      box.appendChild(row);
    });

    const tb = $("tipsList");
    tb.innerHTML = "";
    (tips || []).forEach((t, i) => {
      const c = el("div", "tip");
      c.appendChild(el("b", null, t.title));
      c.appendChild(el("span", null, t.body));
      c.title = "点开看详细建议";
      c.onclick = () => openTip(t, i);
      tb.appendChild(c);
    });
  }

  /* AI 建议详情：点开进右侧栏看完整说明 + 可执行动作 */
  function openTip(t, i) {
    setRightTab("chat");
    // 在对话栏里插入一张建议卡，不污染对话流水
    const log = $("chatLog");
    const card = el("div", "tipDetail");
    const head = el("div", "tdHead");
    head.appendChild(el("span", "tdIcon", "◆"));
    head.appendChild(el("b", null, t.title || "建议"));
    const close = el("span", "tdX", "✕");
    close.onclick = () => card.remove();
    head.appendChild(close);
    card.appendChild(head);
    // 详情正文：把建议的话讲透，并给出「为什么」「怎么做」
    const body = el("div", "tdBody");
    body.appendChild(el("p", null, t.body || ""));
    const WHY = {
      "先发第一条": "台账是空的，所有「数据复盘」都无从谈起。没有发布记录，就不知道哪类内容真能跑，后续写稿只能靠猜。",
      "数据还没回填": "片子登记了但播放是 0，等于有账无据。去抖音/视频号后台把每条的真实数据抄下来，才有对比价值。",
      "今天还没列计划": "不列计划就会被动应付。写 1-3 件当天必须推进的事，做完划掉，比记在脑子里可靠。",
      "状态健康": "台账有数据、计划有推进、任务没积压，这是最容易出片的状态，保持住。",
    };
    let why = WHY[t.title];
    if (!why && /项过期未完成/.test(t.title || "")) {
      why = "跨天没完成的计划会持续累积，最后计划表变成一堆欠账，失去参考价值。先还清再往前推。";
    }
    if (!why && /个任务没收尾/.test(t.title || "")) {
      why = "并行的半成品会摊薄注意力。认真推完一个，比同时开着五个都停在半路产出更确定。";
    }
    if (why) {
      body.appendChild(el("div", "tdLabel", "为什么这样说"));
      body.appendChild(el("p", null, why));
    }
    // 可执行动作
    const acts = el("div", "tdActs");
    const mk = (label, fn) => {
      const b = el("button", "ghost", label);
      b.style.cssText = "padding:4px 11px;font-size:13px";
      b.onclick = fn;
      acts.appendChild(b);
    };
    if (!ST.home || !(ST.home.publish && ST.home.publish.total)) {
      mk("去登记发布记录", () => { card.remove(); editPublish(null); });
    }
    if ((ST.home && ST.home.plan && !ST.home.plan.today.length) || /项过期/.test(t.title || "")) {
      mk("去处理今日计划", () => { card.remove(); showPanel("work"); });
    }
    if (/任务没收尾/.test(t.title || "")) {
      mk("去看任务列表", () => {
        card.remove();
        const r = document.getElementById("railTasks");
        if (r) r.scrollIntoView({ block: "center", behavior: "smooth" });
      });
    }
    body.appendChild(acts);
    card.appendChild(body);
    log.appendChild(card);
    log.scrollTop = log.scrollHeight;
  }

  /* 登记 / 编辑一条发布记录 */
  function editPublish(x) {
    const it = x || { platform: "douyin", title: "", url: "", published_at: "", stats: {} };
    const s = it.stats || {};
    const P = (k, lb, ph, v) =>
      `<div class="row"><span class="lbl">${lb}</span>
        <input class="inp" id="${k}" value="${esc(String(v == null ? "" : v))}"
          placeholder="${ph}" style="flex:1"></div>`;
    modal(x ? "编辑发布记录" : "登记发布记录", `
      <div class="row"><span class="lbl">平台</span>
        <select class="sel" id="mpPlatform">
          <option value="douyin"${it.platform === "douyin" ? " selected" : ""}>抖音</option>
          <option value="channels"${it.platform === "channels" ? " selected" : ""}>微信视频号</option>
        </select></div>
      ${P("mpTitle", "标题", "这条片子叫什么", it.title)}
      ${P("mpUrl", "链接", "粘贴作品链接（可选）", it.url)}
      ${P("mpDate", "发布日期", "2026-11-23", it.published_at)}
      <div class="row"><span class="lbl">对应任务</span>
        <select class="sel" id="mpTask" style="flex:1">
          <option value="">（不关联 · 这条不算进投入产出）</option>
          ${(ST.tasks || []).map((t) => `<option value="${esc(t.id)}"${(it.task || "") === t.id ? " selected" : ""}>${esc(t.name || t.id)}</option>`).join("")}
        </select></div>
      <div class="dim" style="margin:10px 0 4px;font-size:11.5px">平台数据（去后台抄，抄不到就留空）</div>
      ${P("mpView", "播放", "0", s.view)}
      ${P("mpLike", "点赞", "0", s.like)}
      ${P("mpCollect", "收藏", "0", s.collect)}
      ${P("mpComment", "评论", "0", s.comment)}
      ${P("mpDm", "私信", "0", s.dm)}
      ${P("mpFollow", "涨粉", "0", s.follow)}
      ${x ? `<div style="margin-top:10px"><button class="ghost" id="mpDel" style="color:var(--bad)">删除这条</button></div>` : ""}
    `, async () => {
      const item = {
        task: ($("mpTask") || {}).value || "",
        platform: $("mpPlatform").value,
        title: $("mpTitle").value.trim(),
        url: $("mpUrl").value.trim(),
        published_at: $("mpDate").value.trim(),
        stats: {
          view: Number($("mpView").value) || 0,
          like: Number($("mpLike").value) || 0,
          collect: Number($("mpCollect").value) || 0,
          comment: Number($("mpComment").value) || 0,
          dm: Number($("mpDm").value) || 0,
          follow: Number($("mpFollow").value) || 0,
        },
      };
      try {
        const r = x
          ? await post("/api/publish/update", { id: x.id, item })
          : await post("/api/publish/add", { item });
        closeModal();
        ST.home = r;
        paintPublish(r.publish); paintReview(r.review, r.tips);
        toast(x ? "已更新" : "已登记");
      } catch (e) { toast(e.message, "bad"); }
    }, x ? "保存" : "登记");

    if (x) {
      const d = $("mpDel");
      if (d) d.onclick = async () => {
        try {
          const r = await post("/api/publish/remove", { id: x.id });
          closeModal();
          ST.home = r;
          paintPublish(r.publish); paintReview(r.review, r.tips);
          toast("已删除");
        } catch (e) { toast(e.message, "bad"); }
      };
    }
  }

  async function addPlanFlow() {
    const date = (ST.home && ST.home.plan && ST.home.plan.date) || "";
    modal("加一条计划", `
      <p>写一件今天要推进的事。别写太大的。</p>
      <input class="inp" id="mpPlanText" placeholder="如：把保温杯那条剪完发出去"
        style="width:100%;margin-top:8px">`,
      async () => {
        const text = ($("mpPlanText").value || "").trim();
        if (!text) return toast("写点内容", "bad");
        try {
          const r = await post("/api/plan/add", { date, text });
          closeModal();
          ST.home = r;
          paintPlan(r.plan); paintReview(r.review, r.tips);
          toast("已加入今日计划");
        } catch (e) { toast(e.message, "bad"); }
      }, "加入");
  }

  /* ═══════════════ 主题（深色 / 暖白 / 冷白 / 跟随系统），只存 localStorage ═══════════════ */
  const THEMES = ["dark", "light", "light-cool"];
  function resolveTheme(v) {
    if (THEMES.includes(v)) return v;
    // auto：跟随系统，系统深色用 dark，系统浅色默认用暖白
    return matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark";
  }
  function applyTheme(v) {
    document.documentElement.dataset.theme = resolveTheme(v);
    localStorage.setItem("luojian.theme", v);
  }
  function initTheme() {
    const saved = localStorage.getItem("luojian.theme") || "light";   // 默认浅色纸感：界面不要深色（2026-11-24）；成片配色不受此约束（2026-11-25）
    const sel = $("setTheme");
    if (sel) {
      sel.value = saved;
      sel.addEventListener("change", () => applyTheme(sel.value));
    }
    applyTheme(saved);
    // 跟随系统时监听变化（不重启也能切）
    matchMedia("(prefers-color-scheme: light)").addEventListener("change", () => {
      if ((localStorage.getItem("luojian.theme") || "dark") === "auto") applyTheme("auto");
    });
  }
  initTheme();

  /* ═══════════════ 字号缩放（滑块 90%~130%），只存 localStorage ═══════════════ */
  const FS_MIN = 90, FS_MAX = 130, FS_DEF = 100;
  function applyFontScale(v) {
    const n = Math.min(FS_MAX, Math.max(FS_MIN, Number(v) || FS_DEF));
    // 界面里 129 处字号都是 px 绝对值，只改根字号无效。
    // 用 zoom 整体缩放：字号、间距、图标一起变，视觉比例不走形。
    document.body.style.zoom = (n / 100);
    document.documentElement.dataset.fs = String(n);
    localStorage.setItem("luojian.fs", String(n));
    if ($("fontScaleVal")) $("fontScaleVal").textContent = n + "%";
    if ($("setFontScale")) $("setFontScale").value = n;
  }
  function initFontScale() {
    const saved = Number(localStorage.getItem("luojian.fs") || FS_DEF);
    applyFontScale(saved);
    const r = $("setFontScale");
    if (r) {
      r.value = saved;
      r.addEventListener("input", () => applyFontScale(r.value));
    }
    if ($("btnFontReset")) {
      $("btnFontReset").onclick = () => { applyFontScale(FS_DEF); toast("字号已重置"); };
    }
  }

  /* ═══════════════ 快捷新建任务 ═══════════════
     设计意图：做新片时最常做的两件事是「建任务」和「挑素材」。
     这两件事都不该逼用户切到别的界面再回来，所以挂在对话栏上。 */
  /* 新建任务 = 只定义「这是什么任务」：路线 + 名字。
     细节不在这填——建完切到对话，给一条「第一句怎么发」的引导卡。 */
  /* 建完任务：新任务不能背着上一个任务的对话 —— 先把对话区换成新任务的，
     再让调用方插引导卡（否则引导卡会叠在旧任务的聊天记录上面）。 */
  async function _afterTaskCreated(r) {
    ST.tasks = r.tasks || ST.tasks || [];
    ST.curId = (r.task && r.task.id) || ST.curId;
    chatRestoredFor = null;
    ST.pvActive = null; ST.pvFile = null;   // 新任务的产物区从零开始
    await Promise.all([loadTasks(), loadWork()]);
    await syncProductTabs().catch(() => {});
    await loadChatHistory().catch(() => {});
    paintHeader();
  }

  /* 按路线给出「第一句怎么发」的模板（引导卡用） */
  function _guideText(route, name) {
    const nm = name || "这个任务";
    if (route === "reverse") return {
      head: `任务「${nm}」建好了。第一句发我对标来源，我就去下载、抽帧、拆成动效/版式组件：`,
      body: "拆这条：<抖音分享链接或整段文案>\n想学它什么：<比如开场节奏、字幕版式>",
      fill: "拆这条：\n想学它什么：",
    };
    if (route === "distill") return {
      head: `任务「${nm}」建好了。第一句发我素材，我会转写口播、归纳成写作规则：`,
      body: "蒸馏这条：<抖音分享链接或整段文案>\n这套规则叫什么：<比如财经口播·快节奏直给>",
      fill: "蒸馏这条：\n这套规则叫什么：",
    };
    return {
      head: `任务「${nm}」建好了。第一句这样发我，写稿才不跑偏：`,
      body: "选题：<这条讲什么，一句话>\n给谁看：<越具体越好>\n切入角度：<从哪切入>",
      fill: "选题：\n给谁看：\n切入角度：",
    };
  }

  /* 建完任务，在对话里插一张引导卡：告诉用户第一句发什么、要带哪些内容。
     带「填入模板」把骨架塞进输入框，省得用户自己组织格式。 */
  function guideAfterCreate(route, name) {
    const t = _guideText(route, name);
    const box = el("div", "msg ai guideCard");
    box.appendChild(el("div", "gcHead", t.head));
    box.appendChild(el("pre", "gcBody", t.body));
    const ops = el("div", "gcOps");
    const b1 = el("button", "mini", "填入模板");
    b1.onclick = () => {
      const ta = $("chatText");
      if (ta) {
        ta.value = t.fill;
        ta.focus();
        ta.setSelectionRange(ta.value.length, ta.value.length);
      }
    };
    const b2 = el("button", "mini ghost", "知道了");
    b2.onclick = () => box.remove();
    ops.append(b1, b2);
    box.appendChild(ops);
    chatAppend(box);
    const ta = $("chatText");
    if (ta) setTimeout(() => ta.focus(), 60);
  }

  function quickNewTask() {
    const ROUTES = [
      { k: "clip",    ic: "🎬", t: "做我的片", s: "选题 → 文案 → 剪辑" },
      { k: "reverse", ic: "🔍", t: "拆对标片", s: "反拆画面 / 版式" },
      { k: "distill", ic: "📝", t: "蒸馏风格", s: "归纳写作 / 文案规则" },
    ];
    let route = "clip";
    const cards = ROUTES.map((r) => `
      <div class="rc${r.k === "clip" ? " sel" : ""}" data-r="${r.k}">
        <div class="rcIc">${r.ic}</div>
        <div class="rcT">${r.t}</div>
        <div class="rcS">${r.s}</div>
      </div>`).join("");

    modal("新建任务 · 定义这个任务", `
      <div class="rcWrap">${cards}</div>
      <div class="row" style="margin-top:4px"><span class="lbl">任务名</span>
        <input class="inp" id="rqName" placeholder="随便起个名，如：第 12 期 保温杯（可空）" style="flex:1"></div>
      <div class="rcHint">建好之后，我会在对话里告诉你第一句怎么发、要带哪些内容——不用在这儿填一堆细节。</div>
      <div class="rcHint">只想快速拆一条看看？
        <a class="rcLink" id="rqScratchR">拆画面</a> ·
        <a class="rcLink" id="rqScratchD">拆文案</a>
        <span class="dim">（建临时任务，不占正式列表）</span>
      </div>`,
      async () => {
        const name = modalVal("rqName");
        try {
          const r = await post("/api/tasks/create", { name, route });
          closeModal();
          await _afterTaskCreated(r);
          if (ST.panel !== "work") showPanel("work");
          setTimeout(() => guideAfterCreate(route, (r.task && r.task.name) || name), 120);
          toast("任务已建立 · 看右边对话按引导发第一句");
        } catch (e) { toast(e.message, "bad"); }
      }, "建立");

    // 路线卡切换（只切高亮；字段都在对话里给）
    document.querySelectorAll("#modalBody .rc").forEach((c) => {
      c.onclick = () => {
        route = c.dataset.r;
        document.querySelectorAll("#modalBody .rc").forEach((x) => x.classList.toggle("sel", x === c));
      };
    });

    // 免任务快拆：建 route=scratch 临时任务 → 直接进反拆/蒸馏流水线
    const scratch = async (kind) => {
      const d = new Date();
      const hm = String(d.getHours()).padStart(2, "0") + ":" + String(d.getMinutes()).padStart(2, "0");
      try {
        const r = await post("/api/tasks/create",
          { name: "快拆·" + hm, route: "scratch",
            note: "临时快拆 · " + (kind === "reverse" ? "拆画面" : "拆文案") });
        closeModal();
        await _afterTaskCreated(r);
        linkFlow(kind);
      } catch (e) { toast(e.message, "bad"); }
    };
    $("rqScratchR").onclick = () => scratch("reverse");
    $("rqScratchD").onclick = () => scratch("distill");
  }

  /* ═══════════════ 领用素材（不切界面，弹层里挑）═══════════════
     挂载区是「长期素材池」，一次挂好一直用；
     这里解决的是「这一期用哪几个」——弹层点选，选完直接复制进本任务。 */
  async function pickMaterialFlow() {
    let ms = [];
    try {
      const r = await api("/api/mounts");
      ms = r.mounts || [];
    } catch (e) { return toast(e.message, "bad"); }
    if (!ms.length) {
      toast("还没有挂载素材文件夹，先去「素材」挂一个", "bad");
      return showPanel("material");
    }

    const sel = {};   // mid -> Set(rel)
    function render() {
      const box = $("mpPicker");
      if (!box) return;
      box.innerHTML = "";
      ms.forEach((m) => {
        const g = el("div", "pkGroup");
        const h = el("div", "pkHead");
        h.appendChild(el("b", null, m.alias || m.path));
        h.appendChild(el("span", "bd", `${m.n_files} 个`));
        if (!m.exists) h.appendChild(el("span", "bd", "目录不存在"));
        g.appendChild(h);
        const fl = el("div", "pkFiles");
        const kw2 = (m._kw || "").trim().toLowerCase();
        const shownF = kw2 ? (m.files || []).filter((f) => f.name.toLowerCase().includes(kw2))
                           : (m.files || []);
        shownF.forEach((f) => {
          const cur = (sel[m.id] = sel[m.id] || new Set());
          const fi = el("span", "pkFile" + (cur.has(f.rel) ? " on" : ""), f.name);
          fi.title = f.rel;
          fi.onclick = () => {
            if (cur.has(f.rel)) cur.delete(f.rel); else cur.add(f.rel);
            render();
            paintSelCount();
          };
          // 悬停浮窗预览：不用点就能看出是什么图/什么片
          fi.onmouseenter = (ev) => showFileHover(m, f, ev);
          fi.onmouseleave = hideHover;
          fl.appendChild(fi);
        });

        g.appendChild(fl);
        box.appendChild(g);
      });
    }
    function totalSel() {
      return Object.values(sel).reduce((a, s2) => a + s2.size, 0);
    }
    function paintSelCount() {
      const n = totalSel();
      const t = $("mpPickCount");
      if (t) t.textContent = n ? `已选 ${n} 个` : "还没选";
      const b = $("modalOk");
      if (b) b.textContent = n ? `领用 ${n} 个` : "领用";
    }

    modal("领用素材", `
      <div class="pkTip">
        这里挑<b>这一期要用</b>的文件，选完会复制进当前任务，原文件不动。
        长期素材（LOGO / 片头 / BGM）挂在「素材」的挂载区，一次挂好就不用再管。
      </div>
      <div class="pkBar"><span class="dim" id="mpPickCount">还没选</span>
        <div class="spacer"></div>
        <button class="mini" id="mpPickNone">清空</button></div>
      <div id="mpPicker" class="pkPicker"></div>`,
      async () => {
        const picked = [];
        Object.entries(sel).forEach(([mid, setv]) => {
          setv.forEach((rel) => picked.push({ id: String(mid), rel }));
        });
        if (!picked.length) return toast("一个都没选", "bad");
        try {
          // 按挂载分组批量领用（一次接口一次任务）
          const byId = {};
          picked.forEach((x) => { (byId[x.id] = byId[x.id] || []).push(x.rel); });
          let total = 0;
          for (const [mid, rels] of Object.entries(byId)) {
            const r = await post("/api/mounts/adopt", {
              id: mid, rels, task: ST.curId,
            });
            total += (r.adopted || []).length;
          }
          closeModal();
          await loadMaterial();
          toast(`已领用 ${total} 个素材到当前任务`);
        } catch (e) { toast(e.message, "bad"); }
      }, "领用");

    render();
    paintSelCount();
    const none = $("mpPickNone");
    if (none) none.onclick = () => {
      Object.keys(sel).forEach((k) => (sel[k] = new Set()));
      render(); paintSelCount();
    };
  }

  /* ═══════════════ 数据复盘 ═══════════════
     ★ 核心不是"软件用了多少次"，是"发布的视频表现如何"，
       用来反哺生产流程：哪类内容跑得动、哪个风格该留、哪个该改。 */
  async function loadReview() {
    let d = null;
    try { d = await api("/api/review"); } catch (e) { /* 空 */ }
    ST.review = d;
    if (!d) {
      if ($("revNote")) $("revNote").textContent = "复盘数据取不到。";
      return;
    }
    const ins = d.insights || {};

    // 顶部说明
    const note = $("revNote");
    note.className = "revNote" + (ins.has_data ? "" : " empty");
    note.innerHTML = "";
    if (ins.has_data) {
      note.appendChild(el("b", null, "已经在复盘真实发布数据"));
      note.appendChild(el("span", null, " " + (ins.note || "")));
    } else {
      note.appendChild(el("b", null, "还没有可复盘的数据"));
      note.appendChild(el("span", null, " " + (ins.note || "")));
      // 没数据时给一个直接动作
      const go = el("button", "primary", "去登记一条");
      go.style.cssText = "padding:4px 11px;font-size:13px;margin-left:8px";
      go.onclick = () => editPublish(null);
      note.appendChild(go);
    }

    paintReviewList("revBest", ins.best || [], "good");
    paintReviewList("revWorst", ins.worst || [], "bad");
    paintRevPatterns(ins.patterns || []);
    paintComments(d.comments || { items: [] });
    loadLibHealth();
  }

  /* 库健康三数（2026-11-26 P2 闸门5）：条目数 / 有证据链占比 / 被实际渲染使用数。
     条目涨、使用不涨 = 又在堆空壳——一眼可见。 */
  async function loadLibHealth() {
    const box = $("libHealth");
    if (!box) return;
    let u = null;
    try { u = await api("/api/usage/stats"); } catch (e) { box.style.display = "none"; return; }
    box.style.display = "";
    box.innerHTML = "";
    box.appendChild(el("b", null, "库健康"));
    const pct = u.parts_total ? Math.round(u.parts_with_evidence / u.parts_total * 100) : 100;
    const mk = (label, val, warn) => {
      const s = el("span", "lhStat" + (warn ? " warn" : ""));
      s.appendChild(el("i", null, label));
      s.appendChild(el("em", "mono", String(val)));
      return s;
    };
    box.appendChild(mk("零件 " + u.parts_total + " 条", "证据链 " + pct + "%", pct < 100));
    box.appendChild(mk("被渲染用过", u.parts_used + " 条", u.parts_used === 0 && u.parts_total > 0));
    box.appendChild(mk("试验件", "待审 " + u.trial_waiting + " · 已转正 " + u.trial_official + " · 已弃 " + u.trial_dropped, false));
    box.appendChild(mk("风格库", u.styles_total + " 条", false));
    // 经验账本（task #8）：口碑 + 一次通过率近似
    const ex = u.exp;
    if (ex) {
      box.appendChild(mk("经验账", "好评 " + (ex.good_n || 0) + " · 差评 " + (ex.bad_n || 0), false));
      if (ex.onepass_rate != null) {
        box.appendChild(mk("自检一次通过", Math.round(ex.onepass_rate * 100) + "%（" + ex.onepass_n + "/" + ex.check_tasks + " 任务）",
          ex.onepass_rate < 0.6));
      }
      if ((ex.bad_parts || []).length) {
        const bp = el("span", "lhCold", "差评零件 " + ex.bad_parts.length + " 个（编排会自动避开）");
        bp.title = ex.bad_parts.join("、");
        box.appendChild(bp);
      }
    }
    if ((u.parts_cold || []).length) {
      const cold = el("span", "lhCold", "冷条目 " + u.parts_cold.length + " 个（从未被任何成片用过）");
      cold.title = u.parts_cold.join("、");
      box.appendChild(cold);
    }
    paintCurves(u.series);
  }

  /* ── 能力曲线（契3，S13）：SVG 自绘折线，零外部依赖 ──
     ① 转正配方数累计曲线（recipe+part promote 合并记，drop 当日数画成负向点）
     ② 一次通过率曲线（自检 check 一次过的任务占比按日） */
  function svgLine(points, w, h, opts) {
    opts = opts || {};
    const pad = { l: 34, r: 8, t: 10, b: 18 };
    const xs = points.map((p) => p.x), ys = points.map((p) => p.y);
    const x0 = Math.min(...xs), x1 = Math.max(...xs);
    const y0 = opts.ymin != null ? opts.ymin : Math.min(0, Math.min(...ys));
    const y1 = opts.ymax != null ? opts.ymax : Math.max(...ys, y0 + 1e-9);
    const px = (v) => pad.l + (x1 === x0 ? 0 : (v - x0) / (x1 - x0)) * (w - pad.l - pad.r);
    const py = (v) => pad.t + (1 - (v - y0) / (y1 - y0 || 1)) * (h - pad.t - pad.b);
    const path = points.map((p, i) => (i ? "L" : "M") + px(p.x).toFixed(1) + " " + py(p.y).toFixed(1)).join(" ");
    const svgNS = "http://www.w3.org/2000/svg";
    const svg = document.createElementNS(svgNS, "svg");
    svg.setAttribute("viewBox", "0 0 " + w + " " + h);
    svg.setAttribute("class", "curveSvg");
    const mk = (tag, at) => {
      const e = document.createElementNS(svgNS, tag);
      for (const k in at) e.setAttribute(k, at[k]);
      svg.appendChild(e);
      return e;
    };
    // 网格 + 轴（浅色，跟主题变量走）
    mk("line", { x1: pad.l, y1: h - pad.b, x2: w - pad.r, y2: h - pad.b, class: "cvgAxis" });
    mk("line", { x1: pad.l, y1: pad.t, x2: pad.l, y2: h - pad.b, class: "cvgAxis" });
    for (let i = 0; i <= 2; i++) {
      const v = y0 + (y1 - y0) * i / 2;
      mk("line", { x1: pad.l, y1: py(v), x2: w - pad.r, y2: py(v), class: "cvgGrid" });
      const t = mk("text", { x: pad.l - 5, y: py(v) + 3, "text-anchor": "end", class: "cvgTick" });
      t.textContent = opts.fmt ? opts.fmt(v) : v;
    }
    mk("path", { d: path, fill: "none", class: "cvgLine" + (opts.cls ? " " + opts.cls : "") });
    points.forEach((p) => mk("circle", { cx: px(p.x), cy: py(p.y), r: 2.6, class: "cvgDot" + (opts.cls ? " " + opts.cls : "") }));
    // 首末日期标注（points 每项带 date 字段；x 用索引数值，日期只做标注）
    const lbl = (p, anchor) => {
      const t = mk("text", { x: px(p.x), y: h - 4, "text-anchor": anchor, class: "cvgTick" });
      t.textContent = (p.date || String(p.x)).slice(-5);
    };
    lbl(points[0], "start");
    if (points.length > 1) lbl(points[points.length - 1], "end");
    return svg;
  }

  function paintCurves(series) {
    const box = $("curveCard");
    if (!box) return;
    if (!series || (!series.promote || !series.promote.length) && (!series.onepass || !series.onepass.length)) {
      box.style.display = "none";
      return;
    }
    box.style.display = "";
    const c1 = $("curvePromote"), c2 = $("curveOnepass");
    if (c1) {
      c1.innerHTML = "";
      c1.appendChild(el("div", "curveTitle", "转正累计" +
        (series.promote.length ? " · 现计 " + series.promote[series.promote.length - 1].cum : "")));
      if (series.promote && series.promote.length > 1) {
        c1.appendChild(svgLine(series.promote.map((p, i) => ({ x: i, y: p.cum, date: p.date })),
          300, 130, { cls: "up", fmt: (v) => Math.round(v) }));
      } else {
        c1.appendChild(el("div", "dim curveEmpty", series.promote.length
          ? "刚起步（" + series.promote[0].date + " 转正第 1 件）——多成几片曲线就长出来了"
          : "还没有转正记录"));
      }
    }
    if (c2) {
      c2.innerHTML = "";
      c2.appendChild(el("div", "curveTitle", "自检一次通过率"));
      if (series.onepass && series.onepass.length > 1) {
        c2.appendChild(svgLine(series.onepass.map((p, i) => ({ x: i, y: p.rate, date: p.date })),
          300, 130, { ymin: 0, ymax: 1, cls: "ok", fmt: (v) => Math.round(v * 100) + "%" }));
      } else {
        c2.appendChild(el("div", "dim curveEmpty", (series.onepass && series.onepass.length)
          ? "只有一个任务点（" + Math.round(series.onepass[0].rate * 100) + "%）——攒几个任务成曲线"
          : "还没有自检记录"));
      }
    }
  }

  function paintReviewList(boxId, list, tone) {
    const box = $(boxId);
    if (!box) return;
    box.innerHTML = "";
    if (!list.length) {
      box.appendChild(el("div", "pEmpty dim", tone === "good" ? "还没回填数据" : "片子太少，分不出最差"));
      return;
    }
    list.forEach((x, i) => {
      const row = el("div", "revItem");
      const top = el("div", "revTop");
      top.appendChild(el("span", "revRank mono", "#" + (i + 1)));
      top.appendChild(el("b", null, x.title || "(未命名)"));
      top.appendChild(el("span", "bd", PLAT_NAME[x.platform] || x.platform || ""));
      row.appendChild(top);
      const st = el("div", "revStats");
      const S2 = [
        ["播放", x.view],
        ["赞", x.like],
        ["评", x.comment],
        ["涨粉", x.follow],
      ];
      if (x.complete) S2.push(["完播", x.complete + "%"]);
      if (x.dm) S2.push(["私信", x.dm]);
      S2.forEach(([k, v]) => {
        const c2 = el("span", "revStat");
        c2.appendChild(el("i", null, k));
        c2.appendChild(el("em", "mono " + (tone === "good" ? "up" : ""), String(v || 0)));
        st.appendChild(c2);
      });
      row.appendChild(st);
      // 归因：这条用了什么风格/文案规则
      const tags = [];
      if (x.style) tags.push("风格：" + x.style);
      if (x.script_rule) tags.push("文案：" + x.script_rule);
      if (tags.length) {
        const tl = el("div", "revTags");
        tags.forEach((t) => tl.appendChild(el("span", "revTag", t)));
        row.appendChild(tl);
      }
      row.appendChild(el("div", "revDate mono", x.published_at || ""));
      row.onclick = () => editPublish({ id: x.id, platform: x.platform,
        title: x.title, published_at: x.published_at, stats: x });
      box.appendChild(row);
    });
  }

  function paintRevPatterns(patterns) {
    const box = $("revPatterns");
    if (!box) return;
    box.innerHTML = "";
    if (!patterns.length) {
      box.appendChild(el("div", "pEmpty",
        "数据还不够分组。至少要有 2 条片子标了同一个维度（风格/文案规则/时长），才看得出规律。"));
      return;
    }
    patterns.forEach((p) => {
      const g = el("div", "revPatGroup");
      const gh = el("div", "revPatHead");
      gh.appendChild(el("span", null, p.label));
      gh.appendChild(el("span", "dim mono", p.groups.length + " 组"));
      g.appendChild(gh);
      const maxV = Math.max(1, ...p.groups.map((x) => x.avg_view));
      p.groups.forEach((x, i) => {
        const row = el("div", "revPatRow");
        const nm = el("span", "revPatKey", x.key);
        nm.style.cssText = "min-width:110px";
        row.appendChild(nm);
        const track = el("div", "revPatTrack");
        const fill = el("i");
        fill.style.width = Math.max(2, (x.avg_view / maxV) * 100) + "%";
        // 第一名用强调色，其余用中性
        fill.style.background = i === 0 ? "var(--acc)" : "var(--line2)";
        track.appendChild(fill);
        row.appendChild(track);
        row.appendChild(el("span", "revPatVal mono",
          x.avg_view + (x.avg_complete ? " · 完播 " + x.avg_complete + "%" : "")));
        row.appendChild(el("span", "revPatN mono", x.n + " 条"));
        g.appendChild(row);
      });
      box.appendChild(g);
    });
  }

  /* 评论 / 私信 */
  function paintComments(cm) {
    const box = $("cmList");
    if (!box) return;
    const items = cm.items || [];
    $("cmCount").textContent = items.length ? items.length + " 条" : "";
    box.innerHTML = "";
    if (!items.length) {
      box.appendChild(el("div", "pEmpty",
        "还没记。去抖音/视频号后台把评论区和私信里反复出现的问题抄几条进来，"
        + "这些就是下一条片子该讲的内容。"));
      return;
    }
    items.slice().reverse().forEach((x) => {
      const row = el("div", "cmItem");
      const head = el("div", "cmHead");
      head.appendChild(el("span", "cmKind", x.kind === "dm" ? "私信" : "评论"));
      if (x.tag) head.appendChild(el("span", "cmTag", x.tag));
      if (x.from) head.appendChild(el("span", "cmFrom mono", x.from));
      const rm = el("span", "cmX", "\u2715");
      rm.onclick = async (ev) => {
        ev.stopPropagation();
        try {
          const r = await post("/api/comment/remove", { id: x.id });
          paintComments(r); loadReview();
        } catch (e) { toast(e.message, "bad"); }
      };
      head.appendChild(rm);
      row.appendChild(head);
      row.appendChild(el("div", "cmText", x.text || ""));
      box.appendChild(row);
    });
  }

  function addCommentFlow() {
    modal("记一条评论 / 私信", `
      <div class="row"><span class="lbl">类型</span>
        <select class="sel" id="mcKind">
          <option value="comment">评论</option>
          <option value="dm">私信</option></select>
        <span class="lbl" style="margin-left:12px">标签</span>
        <select class="sel" id="mcTag">
          <option value="">未分类</option>
          <option value="需求">需求</option>
          <option value="疑问">疑问</option>
          <option value="夸奖">夸奖</option>
          <option value="吐槽">吐槽</option>
          <option value="选题">选题</option>
        </select></div>
      <div class="dim" style="margin:9px 0 4px;font-size:13px">原文（照抄，别改写）</div>
      <textarea class="editor" id="mcText" placeholder="用户原话" style="min-height:100px"></textarea>
      <div class="dim" style="margin:9px 0 4px;font-size:13px">来自哪条片子（可选）</div>
      <input class="inp" id="mcFrom" placeholder="填片子名或链接" style="width:100%">`,
      async () => {
        const text = ($("mcText").value || "").trim();
        if (!text) return toast("写点原话", "bad");
        try {
          const r = await post("/api/comment/add", {
            item: {
              kind: $("mcKind").value,
              tag: $("mcTag").value,
              text,
              from: ($("mcFrom").value || "").trim(),
            },
          });
          closeModal();
          paintComments(r);
          toast("已记录");
        } catch (e) { toast(e.message, "bad"); }
      }, "记录");
  }

  /* ====== 运行日志 ======
     目的：出错不用截图口述，直接看/复制这个文件给外部排查。 */
  ST.logLv = ST.logLv || "";

  async function loadLog() {
    const q = ST.logLv ? ("?level=" + encodeURIComponent(ST.logLv)) : "";
    let d = { items: [], counts: {} };
    try { d = await api("/api/log" + q); } catch (e) { /* 空 */ }
    ST.log = d;

    if ($("logPath")) {
      $("logPath").textContent = String(d.path || "").replace(/\\/g, "/");
    }
    const box = $("logList");
    if (!box) return;
    box.innerHTML = "";
    const nErr = (d.counts && d.counts.error) || 0;
    if ($("cLog")) {
      $("cLog").textContent = nErr ? String(nErr) : "";
      $("cLog").className = "cnt" + (nErr ? " bad" : "");
    }
    document.querySelectorAll("#p-log .logBar .mbtn").forEach((b) => {
      b.classList.toggle("on", b.dataset.lv === ST.logLv);
    });

    const items = d.items || [];
    if (!items.length) {
      const em = el("div", "pEmpty",
        "还没有日志。跑一次渲染或自检，记录会自动写进来。");
      box.appendChild(em);
      return;
    }
    items.slice().reverse().forEach((it) => {
      const row = el("div", "logRow lv-" + (it.level || "info"));
      const head = el("div", "lgHead");
      const LV = ({ info: "信息", warn: "警告", error: "错误" });
      head.appendChild(el("span", "lgLv", LV[it.level] || it.level || "信息"));
      head.appendChild(el("span", "lgAt mono", it.at || ""));
      head.appendChild(el("span", "lgWhere mono", it.where || ""));
      row.appendChild(head);
      row.appendChild(el("div", "lgMsg", it.msg || ""));
      if (it.extra && Object.keys(it.extra).length) {
        row.appendChild(el("div", "lgExtra mono", JSON.stringify(it.extra)));
      }
      box.appendChild(row);
    });
  }

  /* ═══════════════ 账号 · 发布后台 ═══════════════
     两件事分清楚：
     ① 本软件没有云端账号，纯本地单机，不假装有登录。
     ② 用户真正需要的是「发布账号」——出片后去抖音/视频号后台发片，
        这里给直达入口，省得每次自己找网址。 */
  const PUBLISH_PLATFORMS = [
    { id: "douyin", name: "抖音创作者中心", url: "https://creator.douyin.com/",
      note: "发作品、看数据、管评论" },
    { id: "channels", name: "微信视频号助手", url: "https://channels.weixin.qq.com/login.html",
      note: "发视频号、看播放与涨粉" },
  ];

  /* 外部链接交给系统默认浏览器打开（桌面壳里 window.open 不可靠） */
  async function openExternal(url) {
    try {
      if (window.pywebview && window.pywebview.api && window.pywebview.api.open_url) {
        await window.pywebview.api.open_url(url);
        return;
      }
    } catch (e) { /* 落下去 */ }
    window.open(url, "_blank");
  }

  function openAccount() {
    const rows = PUBLISH_PLATFORMS.map((p) => `
      <div class="pfRow" data-url="${p.url}">
        <div class="pfMain">
          <b>${p.name}</b>
          <span class="pfUrl mono">${p.url.replace("https://", "")}</span>
        </div>
        <span class="pfNote">${p.note}</span>
        <button class="primary pfGo" data-url="${p.url}">打开后台</button>
      </div>`).join("");

    modal("账号 · 发布后台", `
      <div style="display:flex;align-items:center;gap:12px;margin-bottom:14px">
        <div style="width:44px;height:44px;border-radius:12px;background:var(--btnBg);color:var(--btnFg);
          display:flex;align-items:center;justify-content:center;font-size:18px;font-weight:600">本</div>
        <div>
          <div style="font-size:13px;font-weight:600">本地模式</div>
          <div style="font-size:11.5px;color:var(--txt3);margin-top:2px">数据全在本机，不上云，不需要登录</div>
        </div>
      </div>
      <div class="acctRow"><span>素材与任务</span><b>本机磁盘</b></div>
      <div class="acctRow"><span>模型 Key</span><b>config/ark.key（不上传）</b></div>
      <div class="acctRow"><span>用量统计</span><b>workbench/data/usage.jsonl</b></div>

      <div class="pfTitle">发布后台 <span class="dim">出片后从这里发，登录态在浏览器里</span></div>
      ${rows}
      <div class="pfFoot">
        这些平台的登录在它们自己的网页里完成，软件不保存你的平台密码。
        要自动上传发片得走各平台开放接口（需申请资质），现阶段先做跳转。
      </div>`,
      () => closeModal(), "关闭");

    // 绑定打开按钮
    document.querySelectorAll(".pfGo").forEach((b) => {
      b.onclick = (ev) => {
        ev.stopPropagation();
        openExternal(b.dataset.url);
      };
    });
    document.querySelectorAll(".pfRow").forEach((r) => {
      r.onclick = () => openExternal(r.dataset.url);
    });
  }

  /* ═══════════════ ⑩ 设置 ═══════════════ */
  async function loadSettings() {
    const s = await api("/api/settings");
    if (ST.boot) ST.boot.settings = s;
    $("setRoot").value = s.storage_root || "";
    $("setTrash").value = s.keep_trash != null ? s.keep_trash : 3;
    $("setFilmsDir").value = s.films_dir || "";
    $("setWorkDir").value = s.work_dir || "";
    $("setFeedDir").value = s.feed_dir || "";
    $("setLibDir").value = s.library_dir || "";
    $("setPreset").value = s.default_preset || "quality";
    $("setAutoPreview").checked = !!s.auto_preview;
    $("setConfirm").checked = !!s.confirm_before_render;
    $("setPort").textContent = (ST.boot && ST.boot.ports && ST.boot.ports.this) || "—";
    $("setProjPath").textContent = (ST.project && ST.project.path) || "—";
    await paintTts();
  }

  /* ── 存储位置选择器（2026-11-26 拍板：四类位置用户自选）──
     浏览 = /api/storage/list（空 path 列盘符，只返回目录）；
     「使用此目录」回填输入框，最后点右上保存生效。 */
  function pickDir(inputId) {
    const inp = $(inputId);
    let cur = inp.value.trim();
    const ov = document.createElement("div");
    ov.style.cssText = "position:fixed;inset:0;background:rgba(0,0,0,.45);z-index:999;display:flex;align-items:center;justify-content:center;";
    const box = document.createElement("div");
    box.style.cssText = "background:#fff;color:#111;border-radius:12px;padding:16px;width:540px;max-height:72vh;display:flex;flex-direction:column;gap:8px;";
    box.innerHTML = '<div style="font-weight:700">选择存储位置</div>' +
      '<div class="mono" id="pkPath" style="font-size:12px;color:#555;word-break:break-all"></div>' +
      '<div id="pkList" style="overflow:auto;flex:1;border:1px solid #e2e8f0;border-radius:8px;min-height:220px"></div>' +
      '<div style="display:flex;gap:8px;justify-content:flex-end">' +
      '<button class="btn" id="pkUp">上一级</button>' +
      '<button class="btn" id="pkHere">使用此目录</button>' +
      '<button class="btn" id="pkClose">取消</button></div>';
    ov.appendChild(box);
    document.body.appendChild(ov);
    const list = box.querySelector("#pkList"), pathEl = box.querySelector("#pkPath");
    const add = (label, go) => {
      const b = document.createElement("button");
      b.className = "btn";
      b.style.cssText = "display:block;width:100%;text-align:left;margin:2px 0";
      b.textContent = label;
      b.onclick = () => go();
      list.appendChild(b);
    };
    async function show(p) {
      const d = await api("/api/storage/list?path=" + encodeURIComponent(p || ""));
      cur = d.path;
      pathEl.textContent = d.path || "（选盘符）";
      list.innerHTML = "";
      if (d.parent) add("↩ 上一级", () => show(d.parent));
      (d.dirs || []).forEach((x) => add("📁 " + x.name, () => show(x.path)));
      if (!(d.dirs || []).length && !d.parent)
        list.innerHTML = "<div style='padding:10px;color:#888'>（没有子目录）</div>";
    }
    box.querySelector("#pkUp").onclick = () => show(cur.replace(/[^\\\/]+[\\\/]?$/, ""));
    box.querySelector("#pkHere").onclick = () => { inp.value = cur; document.body.removeChild(ov); };
    box.querySelector("#pkClose").onclick = () => document.body.removeChild(ov);
    show(cur);
  }
  [["pickFilmsDir", "setFilmsDir"], ["pickWorkDir", "setWorkDir"],
   ["pickFeedDir", "setFeedDir"], ["pickLibDir", "setLibDir"]]
    .forEach(([b, i]) => { if ($(b)) $(b).onclick = () => pickDir(i); });
  if ($("migrateLib")) $("migrateLib").onclick = async () => {
    const t = $("setLibDir").value.trim();
    if (!t) { alert("先选「库与素材位置」再点迁移"); return; }
    if (!confirm("把内置 library/ 的存量文件全部迁到\n" + t +
                 "\n？原位置留链接，功能不断链。确认迁移？")) return;
    const r = await post("/api/storage/migrate", { target: t, confirm: true });
    const hint = $("storageHint");
    if (hint) {
      hint.style.display = "block";
      hint.textContent = r.ok ? ("✅ 迁移完成：搬了 " + r.moved + " 项，原位留链接")
                              : ("❌ 迁移失败：" + (r.error || "未知错误"));
    }
  };

  /* ── 工作区按「路线」变形 ──
     三个任务看着一样的根因：工作区只有一套（分段/渲染/自检），
     反拆任务、蒸馏任务也套同一套，当然长得一样。
     这里按 route 换掉：头部标签、按钮组、空态措辞、直达动作。
     ★ 只动「显示什么」，不动渲染/自检本身的能力，做片流程完全不受影响。 */
  const ROUTE_META = {
    clip:    { t: "做片",     sub: "选题 → 文案 → 剪辑", act: "",        actL: "",
               empty: "刚建·还没素材" },
    reverse: { t: "拆对标",   sub: "反拆画面 / 版式",    act: "reverse", actL: "开始拆解",
               empty: "还没有拆解结果 · 发我一条对标链接" },
    distill: { t: "蒸馏风格", sub: "归纳写作规则",       act: "distill", actL: "开始蒸馏",
               empty: "还没有蒸馏结果 · 发我一条素材链接" },
    scratch: { t: "临时快拆", sub: "拆完可删",           act: "reverse", actL: "拆一条",
               empty: "临时任务 · 拆完可以删掉" },
  };
  /* 临时快拆任务本身不记「拆画面还是拆文案」，写在 note 里，从那里读 */
  function _routeAct(p) {
    const r = (p && p.route) || "clip";
    if (r === "scratch") {
      return String((p && p.note) || "").indexOf("拆文案") >= 0 ? "distill" : "reverse";
    }
    return (ROUTE_META[r] || {}).act || "";
  }

  function paintRouteWork(p) {
    p = p || ST.project || {};
    const r = ROUTE_META[p.route] ? p.route : "clip";
    const M = ROUTE_META[r];
    const isClip = r === "clip";

    if ($("routeTag")) {
      $("routeTag").textContent = M.t;
      $("routeTag").dataset.r = r;
      $("routeTag").title = "这个任务干什么：" + M.sub;
    }
    // 「生成配音 / 直接渲染 / 五项自检」只对做片任务有意义，
    // 反拆、蒸馏任务挂着这些按钮＝三个任务看起来一模一样。
    ["btnVoiceover", "btnRender", "btnCheck"].forEach((id) => {
      if ($(id)) $(id).style.display = isClip ? "" : "none";
    });
    // 「形态」「背景」是给成片用的概念，反拆/蒸馏任务上只会误导
    ["kindTag", "bgTag"].forEach((id) => {
      if ($(id)) $(id).style.display = isClip ? "" : "none";
    });
    // 反拆/蒸馏：把这条路线真正的第一步变成一个按钮
    const bt = $("btnRouteAct");
    if (bt) {
      const act = _routeAct(p);
      bt.style.display = act ? "" : "none";
      bt.textContent = M.actL || "开始";
      bt.title = act === "distill" ? "填素材链接 → 转写口播 → 归纳规则" : "填对标链接 → 抽帧 → 拆成组件";
      bt.onclick = () => { if (ST.panel !== "work") showPanel("work"); linkFlow(act); };
    }
    // 空任务的副标题按路线说人话（workSub2 是工作区头部，workSub 在概览面板）
    if (!(p.segments || []).length && !p.total && $("workSub")) {
      $("workSub").textContent = M.empty;
    }
    if ($("workSub2")) {
      let sub = M.sub;
      if ((p.segments || []).length) sub += " · " + p.segments.length + " 段";
      if (p.total) sub += " · " + fmtSec(p.total);
      $("workSub2").textContent = sub;
    }
    return M;
  }

  /* ── 这一期是哪种形态 + 背景素材状态 ──
     用户不该去猜「我传的音频/背景到底有没有被用上」，所以直接写在头上。
     ★ 背景只对人像形态有意义（用户定：只有人像需要背景），
       无人像时明确显示「不需要」，而不是让它看起来像在用。 */
  async function paintVoiceKind() {
    if (!$("kindTag")) return;
    try {
      const k = await api("/api/task/kind" + (ST.curId ? "?task=" + encodeURIComponent(ST.curId) : ""));
      ST.kind = k;
      $("kindTag").textContent = k.label;
      let tip = k.why + (k.audio ? "\n音轨：" + k.audio : "");
      const bg = (ST.project && ST.project.bgWhy) || "";
      if (bg) tip += "\n背景：" + bg;
      $("kindTag").title = tip;
      $("kindTag").className = "pill " + (
        k.kind === "person" ? "ok" : k.kind === "audio" ? "ok" : k.kind === "tts" ? "" : "bad");
      // 「生成配音」只在没有音轨时才有意义，其他情况藏起来减少干扰；
      // 反拆/蒸馏任务根本不需要配音，一律不显示（否则又跟做片任务一个样）
      const _isClip = ((ST.project && ST.project.route) || "clip") === "clip";
      if ($("btnVoiceover")) $("btnVoiceover").style.display =
        (_isClip && (k.kind === "tts" || k.kind === "none")) ? "" : "none";
      // 背景素材标签：有人像才显示，无人像说清楚不需要
      if ($("bgTag")) {
        const hasBg = !!(ST.project && ST.project.bgUrl);
        const isPerson = k.kind === "person" || k.has_person;
        if (hasBg && isPerson) {
          $("bgTag").textContent = "背景 ✓";
          $("bgTag").className = "pill ok";
          $("bgTag").title = bg || "已用背景素材";
        } else if (isPerson) {
          $("bgTag").textContent = "背景 · 无";
          $("bgTag").className = "pill bad";
          $("bgTag").title = bg || "人像片要有背景：把 bg_xxx.png 丢进 assets/ 即可";
        } else {
          $("bgTag").textContent = "背景 · 不需要";
          $("bgTag").className = "pill";
          $("bgTag").title = "这一期没有真人画面，画面由排版动效构成，不用人像背景素材";
        }
      }
    } catch (e) { /* 标签读不到不影响主流程 */ }
  }

  /* 一键生成配音：给形态③ 用。会先报字数，用户确认后再花钱 */
  async function doVoiceover() {
    const b = $("btnVoiceover");
    b.disabled = true; b.textContent = "配音中…";
    try {
      const r = await post("/api/tts/voiceover", { task: ST.curId || "" });
      if (!r.ok) throw new Error(r.error || "失败");
      const res = r.result || {};
      toast(`配音好了：${res.total ? res.total.toFixed(1) : "?"}s · ${res.chars || 0} 字`);
      await paintVoiceKind();
      await loadWork();
    } catch (e) {
      toast("配音失败：" + e.message, "bad");
    }
    b.disabled = false; b.textContent = "生成配音";
  }

  /* ── 配音（形态③）：音色、状态、测一句 ──
     key 不在这里配 —— 用户要求「和大模型的 key 一致」，
     所以读的是 Agent Plan 那把 key 的状态，不提供第二个输入框。 */
  async function paintTts() {
    if (!$("ttsState")) return;
    let t;
    try { t = await api("/api/tts/state"); }
    catch (e) { $("ttsState").textContent = "读不到"; return; }
    ST.tts = t;
    $("ttsState").textContent = t.has_key ? "● 可用（key 已载 " + t.masked + "）" : "● 没有 key";
    $("ttsState").className = "pill " + (t.has_key ? "ok" : "bad");
    const sel = $("setVoice");
    if (sel && !sel.options.length) {
      sel.innerHTML = (t.voices || []).map((v) =>
        `<option value="${esc(v.id)}">${esc(v.name)}${v.note ? " · " + esc(v.note) : ""}</option>`).join("");
      sel.value = t.voice || t.default_voice;
      if ($("setVoiceSpeed")) {
        $("setVoiceSpeed").value = t.speed || 1;
        $("voiceSpeedVal").textContent = Number(t.speed || 1).toFixed(2);
      }
    }
  }

  async function testTts() {
    const b = $("btnTtsTest");
    b.disabled = true; b.textContent = "合成中…";
    try {
      const r = await post("/api/tts/test", {
        voice: $("setVoice").value, speed: Number($("setVoiceSpeed").value) || 1,
      });
      if (!r.ok) throw new Error(r.error || "失败");
      $("ttsPreview").style.display = "";
      $("ttsAudio").src = r.url + "?_=" + Date.now();
      $("ttsAudio").play().catch(() => {});
      toast("出声了，听一下音色");
    } catch (e) {
      toast("配音失败：" + e.message, "bad");
    }
    b.disabled = false; b.textContent = "测一句";
  }


  async function saveSettings() {
    try {
      const r = await post("/api/settings/save", {
        storage_root: $("setRoot").value.trim(),
        keep_trash: Number($("setTrash").value) || 0,
        films_dir: $("setFilmsDir").value.trim(),
        work_dir: $("setWorkDir").value.trim(),
        feed_dir: $("setFeedDir").value.trim(),
        library_dir: $("setLibDir").value.trim(),
        default_preset: $("setPreset").value,
        auto_preview: $("setAutoPreview").checked,
        confirm_before_render: $("setConfirm").checked,
      });
      if (ST.boot) ST.boot.settings = r.settings;
      // 配音音色/语速跟设置一起存（存在 config/ai.json 的 tts 段）
      if ($("setVoice")) {
        try {
          await post("/api/tts/save", {
            voice: $("setVoice").value,
            speed: Number($("setVoiceSpeed").value) || 1,
          });
        } catch (e) { /* 配音保存失败不该挡住宿主设置的保存 */ }
      }
      toast("设置已保存");
      paintHeader();
    } catch (e) { toast(e.message, "bad"); }
  }

  /* ═══════════════ 对话（只承担交流，不做唯一入口）═══════════════ */
  const STEP_CN = {
    dispatch: "总调度", script: "写稿", arrange: "编排",
    ingest: "查素材", decorate: "包装", voiceover: "配音",
    review_shots: "审镜头", render: "渲染", check: "自检",
    distill: "文案蒸馏", reverse: "视觉反拆",
  };
  const chatLines = {};   // step → 元素
  let progEl = null;

  /* ═══════ 本轮执行过程折叠块 ═══════
     抄 WorkBuddy：执行时的步骤/进度都进这个块，
     跑完后自动收起，只留一行「本次执行 N 步」可点开回看。 */
  let runBlock = null;      // { box, list, head, n }

  function ensureRunBlock() {
    if (runBlock) return runBlock;
    const box = el("div", "runBlock");
    const head = el("div", "rbHead");
    const ic = el("span", "rbIc", "▸");
    const lb = el("span", "rbLb", "执行过程");
    const n = el("span", "rbN mono", "0 步");
    head.append(ic, lb, n);
    head.onclick = () => {
      box.classList.toggle("open");
      ic.textContent = box.classList.contains("open") ? "▾" : "▸";
    };
    const list = el("div", "rbList");
    box.append(head, list);
    chatAppend(box);
    runBlock = { box, list, head, n, count: 0 };
    return runBlock;
  }

  function runBlockAdd(node) {
    const r = ensureRunBlock();
    r.list.appendChild(node);
    r.count += 1;
    r.n.textContent = r.count + " 步";
    r.box.classList.add("open");          // 执行中自动展开
    r.box.querySelector(".rbIc").textContent = "▾";
  }

  /* 一轮结束：收起执行过程，只留结果 */
  function runBlockFinish(okText) {
    if (!runBlock) return;
    runBlock.box.classList.remove("open");
    runBlock.box.querySelector(".rbIc").textContent = "▸";
    runBlock.box.querySelector(".rbLb").textContent =
      (okText || "执行完成") + " · " + runBlock.count + " 步";
    runBlock = null;
  }

  /* 2026-11-27 他拍板：对话内容 100% 绑定当前面板——
     每条消息落 DOM 时打 panel 标；一轮对话期间面板可能被切走，
     所以发送时锁进 chatActivePanel，流式回复也归发起面板，绝不串。 */
  let chatActivePanel = null;      // 一轮对话进行中锁定的面板名；空闲=null
  function chatAppend(node) {
    if (!node.dataset.panel) node.dataset.panel = chatActivePanel || ST.panel || "work";
    const log = $("chatLog");
    log.appendChild(node);
    log.scrollTop = log.scrollHeight;
    return node;
  }
  function chatMsg(text, who) {
    const m = el("div", "msg " + (who || "ai"), text);
    return chatAppend(m);
  }

  /* ── 对话贴图（2026-11-26 他提）：桌面截图 Ctrl+V 直接粘进对话框发给总调度。
     流程：粘贴 → 预览条挂起（objectURL，本地零请求）→ 发送时才上传换绝对路径
     → 带 images 数组进 /api/chat，brain 把图内联进本轮请求给多模态调度模型看。
     挂起的图点 × 可撤；只发图不打字也行（Enter 直发）。 ── */
  const chatPend = [];               // {file, url, name}
  /* 引用卡（2026-11-27 他提）：点零件卡/规则卡=卡片进挂起条变成引用标签，
     用户在输入框写意见一起发给总调度——比手抄 id 准得多。 */
  const chatRefs = [];               // {id, name, kindLabel}
  function addChatRef(ref) {
    if (!ref || !ref.id) return;
    if (chatRefs.some((r) => r.id === ref.id)) { toast("已引用过：" + (ref.name || ref.id)); return; }
    chatRefs.push({ id: ref.id, name: ref.name || "", kindLabel: ref.kindLabel || "卡片" });
    paintChatPend();
    setGlobalChat(true);             // 引用即对话：对话栏收着就展开
    const t = $("chatText");
    if (t) t.focus();
  }
  function paintChatPend() {
    const box = $("chatPend");
    if (!box) return;
    box.innerHTML = "";
    const n = chatPend.length + chatRefs.length;
    box.style.display = n ? "" : "none";
    chatRefs.forEach((r, i) => {
      const chip = el("div", "pendRef");
      chip.appendChild(el("span", "prName", "〔" + r.kindLabel + "〕" + r.id + (r.name ? "「" + r.name + "」" : "")));
      const x = el("button", "pendX", "×");
      x.title = "移除这个引用";
      x.onclick = () => { chatRefs.splice(i, 1); paintChatPend(); };
      chip.appendChild(x);
      box.appendChild(chip);
    });
    chatPend.forEach((p, i) => {
      const chip = el("div", "pendChip");
      const img = document.createElement("img");
      img.src = p.url;
      img.alt = p.name;
      img.title = p.name;
      const x = el("button", "pendX", "×");
      x.title = "移除这张";
      x.onclick = () => { URL.revokeObjectURL(p.url); chatPend.splice(i, 1); paintChatPend(); };
      chip.append(img, x);
      box.appendChild(chip);
    });
  }
  function addChatImages(files) {
    let added = 0;
    for (const f of (files || [])) {
      if (!f || !f.type || !f.type.startsWith("image/")) continue;
      if (f.size > 12 * 1024 * 1024) { toast("图片太大（上限 12MB）：" + (f.name || "粘贴图片")); continue; }
      chatPend.push({ file: f, url: URL.createObjectURL(f), name: f.name || "粘贴图片" });
      added++;
    }
    if (added) paintChatPend();
    else if (files && files.length) toast("剪贴板里没有可发的图片");
    return added;
  }
  /* 粘贴/拖入分流（2026-11-27）：图片进挂起条；其它文件直接上传进任务素材区，
     输入框补一行〔附件〕路径——总调度能按路径直接取用。 */
  /* 从剪贴板事件里收文件（2026-11-28 抽公共：textarea/document 两级 handler 共用） */
  function collectPasteFiles(cd) {
    const files = [];
    for (const item of ((cd && cd.items) || [])) {
      if (item.kind === "file") {
        const f = item.getAsFile();
        if (f) files.push(f);
      }
    }
    return files;
  }
  async function pasteFiles(files) {
    try { return await _pasteFiles(files); }
    catch (e) {
      toast("粘贴处理失败：" + e.message, "bad");
      fetch("/api/log/write", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ level: "error", where: "pasteFiles", msg: String(e && e.message || e) }) }).catch(() => {});
    }
  }
  async function _pasteFiles(files) {
    const imgs = [], others = [];
    for (const f of (files || [])) {
      if (f.type && f.type.startsWith("image/")) imgs.push(f); else others.push(f);
    }
    if (imgs.length) addChatImages(imgs);
    for (const f of others) {
      try {
        const fd = new FormData();
        fd.append("task", ST.curId || "");
        fd.append("file", f, f.name);
        const r = await fetch("/api/upload", { method: "POST", body: fd });
        const j = await r.json();
        if (!r.ok || j.error) throw new Error(j.error || r.status);
        const t = $("chatText");
        t.value = (t.value ? t.value.replace(/\s*$/, "\n") : "") +
                  "〔附件〕assets/" + j.name + "（已传进任务素材区）\n";
        toast("已上传进任务素材：" + j.name);
      } catch (e) {
        toast("上传失败：" + (f.name || "文件") + " " + e.message, "bad");
      }
    }
    if (!imgs.length && !others.length) toast("剪贴板里没有可用的文件");
  }
  async function uploadChatImages() {
    const paths = [];
    for (const p of chatPend) {
      const r = await fetch("/api/chat/image", {
        method: "POST",
        headers: { "Content-Type": p.file.type || "application/octet-stream" },
        body: p.file,
      });
      const j = await r.json();
      if (!j.ok || !j.path) throw new Error(j.error || ("上传失败：" + p.name));
      paths.push(j.path);
    }
    return paths;
  }
  /* 历史回放里的贴图缩略图：图片本体在任务 assets/chat/ 下，拼可回看的 URL */
  function chatImgUrl(name) {
    return ST.curId ? "/t/" + encodeURIComponent(ST.curId) + "/assets/chat/" + encodeURIComponent(name)
                    : "/attach/" + encodeURIComponent(name);
  }

  /* 对话记忆回放 —— 后端把每轮人话落在 _tasks/<id>/chat.jsonl，
     重开窗/换任务时读回来。不读出来等于白存，用户还得自己回忆聊到哪了。
     2026-11-27 他拍板：对话按面板 100% 隔离——
     work 只铺任务流；功能面板只铺各自面板的记录，一条都不串。 */
  let chatRestoredFor = null;
  /* 功能面板的开场白：进来就知道这个面板能跟总调度说什么 */
  const PANEL_OPENING = {
    work: null,   // 任务流按 route 出开场白（CHAT_OPENING）
    overview: "这是「概览」面板。\n聊数据就行：哪条片值得再投、投入产出比怎么看、要登记新片子数据……",
    material: "这是「素材」面板。\n聊素材就行：要传什么素材、转写对不对、挂载的文件夹怎么用、缺什么背景/配音……",
    output: "这是「产物」面板。\n聊产物就行：某个产物是什么、自检报告哪里有问题、成片确认/转正试验件……",
    library: "这是「规则·库」面板。\n聊库就行：点零件卡会自动引用到下面输入条，写微调意见或要新动效都行；文案规则、模板库也在这里管。",
    stats: "这是「数据复盘」面板。\n聊复盘就行：发布数据怎么解读、哪类选题该多投、下一步优化方向……",
  };
  async function loadChatHistory() {
    const log = $("chatLog");
    if (!log) return;
    const panel = chatActivePanel || ST.panel || "work";
    const key = (ST.curId || "") + "|" + panel;
    if (chatRestoredFor === key) return;   // 同一任务+面板不重复铺，免得打断正在流式写入的内容
    let msgs = [];
    try {
      const q = "panel=" + encodeURIComponent(panel) +
                (ST.curId ? "&task=" + encodeURIComponent(ST.curId) : "");
      const r = await api("/api/chat/history?" + q);
      msgs = r.msgs || [];
    } catch (e) { return; }
    log.innerHTML = "";
    Object.keys(chatLines).forEach((k) => delete chatLines[k]);   // 上一个任务的步骤行不能带过来
    runBlock = null;
    if (!msgs.length) {
      // 各面板各用自己的开场白；任务工作台按路线出
      const open = panel === "work" ? _chatOpening((ST.project && ST.project.route) || "clip")
                                    : (PANEL_OPENING[panel] || PANEL_OPENING.work);
      chatMsg(open, "ai");
    } else {
      msgs.forEach((m) => {
        const hasImg = m.role === "user" && (m.images || []).length;
        if (!hasImg) { chatMsg(m.text, m.role === "user" ? "user" : "ai"); return; }
        // 带图历史：文字 + 缩略图（图在任务 assets/chat/ 下，走 /t/ 路由回看）
        const um = el("div", "msg user");
        if (m.text && m.text !== "（图片）") um.appendChild(el("div", "uTxt", m.text));
        const im = el("div", "uImgs");
        (m.images || []).forEach((n) => {
          const t = document.createElement("img");
          t.src = chatImgUrl(n);
          t.loading = "lazy";
          im.appendChild(t);
        });
        um.appendChild(im);
        chatAppend(um);
      });
    }
    chatRestoredFor = key;
  }

  /* 各路线任务的开场白：切任务时一眼能看出「这是另一个任务、另一类活」 */
  const CHAT_OPENING = {
    clip: "说说你想剪什么。\n也可以只问不管——改模型、传素材、看产物、建任务，左边面板都能直接干。",
    reverse: "这是「拆对标片」任务。\n把抖音分享文案整段发我，我拆它的画面和版式；也可以点上面「开始拆解」。",
    distill: "这是「蒸馏风格」任务。\n把素材的抖音分享文案发我，我把它的写作规则归纳出来，存成风格。",
    scratch: "临时快拆任务。\n发一条抖音分享文案，拆完看完就删掉，不占正式任务位。",
  };
  function _chatOpening(route) {
    return CHAT_OPENING[route] || CHAT_OPENING.clip;
  }
  function stepRow(step) {
    if (chatLines[step]) return chatLines[step];
    const r = el("div", "stepLine run");
    r.dataset.step = step;
    const ic = el("span", "st", "◐");
    const nm = el("span", null, STEP_CN[step] || step);
    const info = el("span", "info", "");
    r.append(ic, nm, info);
    runBlockAdd(r);            // 进折叠块，不进主对话流
    chatLines[step] = r;
    return r;
  }
  /* ═══════════ 常驻执行进度（不依赖对话栏是否可见）═══════════
     解决：长任务时用户不知道 AI 在干什么，以为软件卡死。
     三个信息源：
       ① SSE 的 step 事件 → 当前在哪一步
       ② SSE 的 progress 事件 → 完成多少
       ③ 本地心跳计时 → 即使模型长时间无输出，"已跑 X 秒"仍在跳 */
  const RUN = { active: false, step: "", pct: 0, t0: 0, timer: null, lastEv: 0, info: "" };

  function rbPaint() {
    const rb = $("runBar");
    if (!rb || $("rbTitle") == null) return;
    const el1 = $("rbTitle"), st = $("rbStep"), fill = $("rbFill"),
          pct = $("rbPct"), pulse = $("rbPulse"), jump = $("rbJump");
    if (!RUN.active) {
      rb.classList.remove("on");
      el1.textContent = "空闲";
      st.textContent = "—";
      fill.style.width = "0%";
      pct.textContent = "—";
      pulse.className = "rbPulse";
      if (jump) jump.style.display = "none";
      const dc = $("dispatchChip");
      if (dc) dc.style.display = "none";
      return;
    }
    rb.classList.add("on");
    const secs = Math.max(0, Math.round((Date.now() - RUN.t0) / 1000));
    const stepCn = STEP_CN[RUN.step] || RUN.step || "启动中";
    // 心跳：距上次事件多久没动静
    const idle = Math.round((Date.now() - RUN.lastEv) / 1000);
    el1.textContent = `正在跑 · ${stepCn}（${secs}s）`;
    // 当前动作用人话显示：总调度指派了什么、现在干到哪，别只给英文键（他报黑箱）
    st.textContent = RUN.info || (RUN.step ? (STEP_CN[RUN.step] || RUN.step) + "中" : "—");
    st.title = RUN.info || "";
    // 总调度动态同步到任务工作区头部（他报：汇报在任务工作区找不到）——
    // 工作区中央一眼可见"正在改这页改什么"，每步 done 还会自动刷新内容
    const dchip = $("dispatchChip");
    if (dchip) {
      const txt = RUN.info || (stepCn + "中");
      dchip.textContent = "⚡ " + (txt.length > 24 ? txt.slice(0, 24) + "…" : txt);
      dchip.style.display = "";
    }
    fill.style.width = (RUN.pct || 0) + "%";
    pct.textContent = RUN.pct ? RUN.pct + "%" : (idle > 8 ? `等待 ${idle}s` : "运行中");
    // 长任务心跳：超过 8 秒没新事件就改为呼吸态，让用户知道没死
    pulse.className = "rbPulse" + (idle > 8 ? " idle" : " live");
    if (jump) jump.style.display = "";
    ledgerPaint();   // 面板开着就每秒刷新计时/等待行
  }

  function rbStart() {
    RUN.active = true;
    RUN.step = "";
    RUN.pct = 0;
    RUN.info = "总调度接收指令中…";
    RUN.t0 = Date.now();
    RUN.lastEv = Date.now();
    ledgerReset();            // 发送那一刻就立账：面板立刻有「接收指令中」可看
    rbPaint();
    if (RUN.timer) clearInterval(RUN.timer);
    RUN.timer = setInterval(rbPaint, 1000);   // 每秒刷新计时
  }

  function rbStep(step, pct, info) {
    RUN.lastEv = Date.now();
    if (step) RUN.step = step;
    if (pct != null) RUN.pct = pct;
    if (info != null) RUN.info = info;
    rbPaint();
  }

  function rbEnd() {
    RUN.active = false;
    if (RUN.timer) { clearInterval(RUN.timer); RUN.timer = null; }
    // 收尾：还在跑的行标记结束；面板保留为「上轮记录」，点看过程可回看
    LEDGER.active = false;
    for (const r of LEDGER.rows) if (r.state === "run") r.state = "done";
    rbPaint();
    ledgerPaint();
  }

  /* ═══════════ 执行过程面板（他最初定义：看过程=打开面板）═══════════
     正在发生 / 已完成 / 即将执行 / 实时日志，全记在 LEDGER 里，
     面板只是它的渲染。发送那一刻就有内容（总调度接收指令中…），
     不依赖后端事件到达 —— 后端没重启/网络慢也不会空。 */
  let LEDGER = { rows: [], logs: [], t0: 0, active: false };
  let procPane = null;   // 面板 DOM，懒建

  function ledgerRow(key, state, info) {
    let r = LEDGER.rows.find((x) => x.key === key);
    if (!r) {
      r = { key, state: "run", info: "", from: Date.now(), at: Date.now() };
      LEDGER.rows.push(r);
    }
    if (state && r.state !== state) { r.state = state; r.at = Date.now(); }
    if (info) r.info = info;
    return r;
  }
  /* 调度报「指派 N 个动作：写稿 → 配音 → 渲染」时，把还没执行的挂成等待行 */
  function ledgerPlan(info) {
    const i = info.indexOf("：");
    if (i < 0) return;
    for (const nm of info.slice(i + 1).split(" → ")) {
      const name = nm.trim();
      if (name && !LEDGER.rows.some((x) => x.key === name)) {
        LEDGER.rows.push({ key: name, state: "wait", info: "待执行",
                           from: 0, at: Date.now() });
      }
    }
  }
  function ledgerReset() {
    LEDGER = { rows: [], logs: [], t0: Date.now(), active: true };
    ledgerRow("dispatch", "run", "接收指令 · 理解任务与需求中…");
    ledgerPaint();
  }
  function ledgerLog(line) {
    LEDGER.logs.push({ ts: new Date().toTimeString().slice(0, 8), line });
    if (LEDGER.logs.length > 300) LEDGER.logs.shift();
    ledgerPaint();
  }
  function ensureProcPane() {
    if (procPane) return procPane;
    procPane = el("div", "procPane");
    procPane.innerHTML =
      '<div class="plHead"><b>执行过程</b><span class="plTime mono"></span>' +
      '<span class="spacer"></span><button class="mini rBtn plClose" title="关闭">✕</button></div>' +
      '<div class="plSteps"></div>' +
      '<div class="plLogHead">实时日志</div>' +
      '<div class="plLog mono"></div>';
    document.body.appendChild(procPane);
    procPane.querySelector(".plClose").onclick = () => procPane.classList.remove("on");
    return procPane;
  }
  function openProc() {
    const p = ensureProcPane();
    const rb = $("runBar");                 // 定位：运行条正下方、右对齐
    if (rb) {
      const rc = rb.getBoundingClientRect();
      p.style.top = (rc.bottom + 8) + "px";
      p.style.right = Math.max(12, window.innerWidth - rc.right) + "px";
    }
    p.classList.add("on");
    ledgerPaint();
  }
  function ledgerPaint() {
    if (!procPane || !procPane.classList.contains("on")) return;
    const IC = { run: "◐", done: "✓", fail: "✗", warn: "!", wait: "○" };
    const list = procPane.querySelector(".plSteps");
    list.innerHTML = "";
    if (!LEDGER.rows.length) {
      list.appendChild(el("div", "plHint",
        "还没有执行记录 —— 在对话里发一条需求，每一步都会实时记在这里。"));
    }
    for (const r of LEDGER.rows) {
      const d = el("div", "plRow " + r.state);
      d.append(el("span", "plIc", IC[r.state] || "○"),
               el("span", "plNm", STEP_CN[r.key] || r.key),
               el("span", "plInfo", r.info || ""));
      if (r.state === "run" && r.from) {
        d.append(el("span", "plSec mono",
          Math.round((Date.now() - r.from) / 1000) + "s"));
      }
      list.appendChild(d);
    }
    const tEl = procPane.querySelector(".plTime");
    if (LEDGER.active && LEDGER.t0) {
      tEl.textContent = "已 " + Math.round((Date.now() - LEDGER.t0) / 1000) + "s";
    } else if (LEDGER.rows.length) tEl.textContent = "上轮记录";
    else tEl.textContent = "";
    const lg = procPane.querySelector(".plLog");
    lg.innerHTML = "";
    for (const L of LEDGER.logs.slice(-120)) {
      lg.appendChild(el("div", "plLine", L.ts + "  " + L.line));
    }
    if (!LEDGER.logs.length) lg.appendChild(el("div", "plHint", "—"));
    lg.scrollTop = lg.scrollHeight;
  }

  function stepUpdate(step, state, info) {
    rbStep(step, null, info);
    // 过程面板记账：调度报「指派…」时把待办挂出来；正式步骤行来了就顶掉对应的等待行
    if (info && info.indexOf("指派") === 0) ledgerPlan(info);
    const cn = STEP_CN[step] || step;
    const wi = LEDGER.rows.findIndex((x) => x.state === "wait" && x.key === cn);
    if (wi >= 0) LEDGER.rows.splice(wi, 1);
    ledgerRow(step, state, info);
    const r = stepRow(step);
    r.className = "stepLine " + (state || "run");
    r.querySelector(".st").textContent =
      state === "done" ? "✓" : state === "fail" ? "✗" : state === "warn" ? "!" : "◐";
    if (info != null) r.querySelector(".info").textContent = info;
  }
  function progressUpdate(step, done, total) {
    const pct = total ? Math.round(done / total * 100) : 0;
    rbStep(step, pct);
    ledgerRow(step, "run", (STEP_CN[step] || step) + " " + pct + "%（" + done + "/" + total + "）");
    if (!progEl) {
      progEl = el("div", "progress");
      const bar = el("div", "bar");
      const i = el("i");
      bar.appendChild(i);
      const txt = el("span", null, "");
      progEl.append(el("span", null, (STEP_CN[step] || step) + " "), bar, txt);
      progEl.dataset.i = "0";
      runBlockAdd(progEl);
    }
    progEl.querySelector(".bar i").style.width = pct + "%";
    progEl.lastChild.textContent = `${done}/${total}`;
  }
  function showPreview(url, label) {
    if (!url) return;
    const wrap = el("div");
    wrap.style.cssText = "margin-top:4px";
    const vid = el("video");
    vid.controls = true; vid.playsInline = true; vid.src = url;
    vid.style.cssText = "width:100%;border-radius:8px;background:#000";
    wrap.appendChild(vid);
    if (label) {
      const b = el("button", "primary", "在「工作」面板看");
      b.style.cssText = "margin-top:6px;font-size:11px;padding:4px 10px";
      b.onclick = () => { showPanel("work"); };
      wrap.appendChild(b);
    }
    chatAppend(wrap);
  }

  function resetChatTurn() {
    Object.keys(chatLines).forEach((k) => delete chatLines[k]);
    progEl = null;
    runBlock = null;      // 新一轮 = 新折叠块
  }

  function handle(ev) {
    const k = ev.kind;
    if (k === "say") {
      if (ev.text) chatMsg(ev.text, "ai");
    } else if (k === "step") {
      stepUpdate(ev.step, ev.state, ev.info || ev.error || "");
      // 任一步骤跑完就刷新工作区（他报：总调度在跑，工作区一直是老内容）——
      // script/storyboard/cut/render 任一落地，中间面板立刻跟上，不等整轮收工
      if (ev.state === "done") loadWork().catch(() => {});
    } else if (k === "progress") {
      progressUpdate(ev.step, ev.done, ev.total);
    } else if (k === "log") {
      // 工具执行中的实时日志行（渲染输出等）：进执行块 + 过程面板（他报黑箱）
      if (ev.line) {
        ledgerLog(ev.line);
        const now = new Date();
        const ts = now.toTimeString().slice(0, 8);
        runBlockAdd(el("div", "logLine", ts + " " + ev.line));
      }
    } else if (k === "preview") {
      showPreview(ev.url);
    } else if (k === "cost") {
      if (ev.text) runBlockAdd(el("div", "costLine", ev.text));
    } else if (k === "final") {
      const parts = [];
      if (ev.check) parts.push(`自检 ${ev.check}`);
      if (ev.total) parts.push(fmtSec(ev.total));
      if (ev.seg_n) parts.push(`${ev.seg_n} 段`);
      // 先收起执行过程，再出结果（结果要显眼地留在对话流里）
      runBlockFinish("收工");
      const line = el("div", "doneCard");
      line.appendChild(el("div", "dcTitle",
        parts.length ? "收工 · " + parts.join(" · ") : "本轮完成"));
      // 本轮产物：点一下直接开右侧产物面板
      const prods = ST.pvTabs || [];
      if (prods.length) {
        const pl = el("div", "dcProds");
        prods.forEach((t) => {
          const b = el("button", "dcProd", t.label);
          b.onclick = () => openPvTab(t.key, true);
          pl.appendChild(b);
        });
        line.appendChild(pl);
      }
      chatAppend(line);
      if (ev.fails && ev.fails.length) {
        chatAppend(el("div", "logLine", "未通过：" + ev.fails.join(" / ")));
      }
      if (ev.url) showPreview(ev.url, ev.name);
      loadWork().catch(() => {});
    } else if (k === "end") {
      ST.busy = false;
      $("chatSend").disabled = false;
      rbEnd();
      runBlockFinish("本轮结束");
      syncProductTabs().catch(() => {});   // 一轮跑完刷新产物标签
      loadWork().catch(() => {});          // 工作区也跟上（调度轮常常只有 end 没有 final）
    }
  }

  /* ── 输入框高度：拖动条调高矮，双击复位，记忆上次高度 ──
     用户写长需求时 52px 只看得到两行，很难受。这里让输入区上沿可拖，
     内容超出框高就在框内滚动（textarea 自己的滚动条），不在页面上撑。 */
  const CHAT_H_KEY = "dj.chatH";
  const CHAT_H_MIN = 46;     // 至少两行
  const CHAT_H_DEF = 52;     // 双击复位到这个高度

  function chatHMax() {
    // 上限：不能把对话流水挤没，且不超过窗口可视区的 56%
    const col = $("chatCol");
    const colH = col ? col.clientHeight : 600;
    const byCol = colH - 200;                       // 给日志/快捷条/标题留位置
    const byWin = Math.round(window.innerHeight * 0.56);
    return Math.max(CHAT_H_MIN + 40, Math.min(byCol, byWin));
  }

  function setChatH(h, save) {
    const t = $("chatText");
    if (!t) return;
    const v = Math.max(CHAT_H_MIN, Math.min(chatHMax(), Math.round(h || CHAT_H_DEF)));
    t.style.height = v + "px";
    if (save) { try { localStorage.setItem(CHAT_H_KEY, String(v)); } catch (_) {} }
  }

  function initChatResize() {
    const grip = $("chatGrip"), t = $("chatText");
    if (!grip || !t) return;
    // 恢复上次的高度
    let h0 = CHAT_H_DEF;
    try {
      const v = Number(localStorage.getItem(CHAT_H_KEY));
      if (v > 0) h0 = v;
    } catch (_) {}
    setChatH(h0, false);

    let dragging = false, y0 = 0, h1 = 0;
    const move = (e) => {
      if (!dragging) return;
      // 往上拖 = 变大（e.clientY 减小 → 高度增加）
      setChatH(h1 + (y0 - e.clientY), false);
    };
    const up = () => {
      if (!dragging) return;
      dragging = false;
      grip.classList.remove("drag");
      document.body.classList.remove("gripDrag");
      window.removeEventListener("mousemove", move);
      window.removeEventListener("mouseup", up);
      setChatH(t.getBoundingClientRect().height, true);   // 落定后记住
    };
    grip.addEventListener("mousedown", (e) => {
      if (e.button !== 0) return;
      e.preventDefault();
      dragging = true;
      y0 = e.clientY;
      h1 = t.getBoundingClientRect().height;
      grip.classList.add("drag");
      document.body.classList.add("gripDrag");
      window.addEventListener("mousemove", move);
      window.addEventListener("mouseup", up);
    });
    grip.addEventListener("dblclick", () => setChatH(CHAT_H_DEF, true));
    // 窗口变矮时回收高度，别把输入区顶出可视区
    window.addEventListener("resize", () => {
      if (t.style.height) setChatH(t.getBoundingClientRect().height, false);
    });
  }

  async function submitChat() {
    if (ST.busy) return toast("上一轮还没跑完");
    const sendPanel = ST.panel || "work";      // 发起面板：这轮对话全归它，中途切面板不串
    const text = $("chatText").value.trim();
    const refs = chatRefs.slice();             // 引用卡（零件等）随消息发给总调度
    const refLines = refs.map((r) => "〔引用" + (r.kindLabel || "卡片") + "〕" + r.id + (r.name ? "「" + r.name + "」" : ""));
    const fullText = (refLines.length ? refLines.join("\n") + "\n" : "") + text;
    if (!fullText.trim() && !chatPend.length) return;
    // 贴图先上传：拿到服务端路径才能进 /api/chat（失败的图留在挂起条上可重试）
    let imagePaths = [];
    if (chatPend.length) {
      try { imagePaths = await uploadChatImages(); }
      catch (e) { return toast("贴图上传失败：" + e.message); }
    }
    chatActivePanel = sendPanel;               // 流式回复期间的 append 全归发起面板
    // 用户气泡：文字 + 缩略图（objectURL 还活着，直接用）
    const um = el("div", "msg user");
    um.dataset.panel = sendPanel;
    if (refLines.length) um.appendChild(el("div", "uTxt dim", refLines.join("\n")));
    if (text) um.appendChild(el("div", "uTxt", text));
    if (chatPend.length) {
      const im = el("div", "uImgs");
      chatPend.forEach((p) => { const t = document.createElement("img"); t.src = p.url; t.alt = p.name; im.appendChild(t); });
      um.appendChild(im);
    }
    chatAppend(um);
    chatPend.forEach((p) => URL.revokeObjectURL(p.url));
    chatPend.length = 0;
    chatRefs.length = 0;
    paintChatPend();
    $("chatText").value = "";
    resetChatTurn();
    ST.busy = true;
    $("chatSend").disabled = true;
    rbStart();

    try {
      const r = await fetch("/api/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text: fullText, images: imagePaths, task: ST.curId || "", panel: sendPanel }),
      });
      if (!r.ok || !r.body) throw new Error(`${r.status} ${r.statusText}`);
      const reader = r.body.getReader();
      const dec = new TextDecoder();
      let buf = "";
      for (;;) {
        const { done, value } = await reader.read();
        if (done) break;
        buf += dec.decode(value, { stream: true });
        const frames = buf.split("\n\n");
        buf = frames.pop() || "";
        for (const f of frames) {
          for (const ln of f.split("\n")) {
            if (!ln.startsWith("data:")) continue;
            const raw = ln.slice(5).trim();
            if (!raw) continue;
            try { handle(JSON.parse(raw)); }
            catch (e) { chatAppend(el("div", "logLine", raw.slice(0, 200))); }
          }
        }
      }
    } catch (e) {
      chatMsg("连接断了：" + e.message + "\n（这些操作也可以直接点左边面板干，不必依赖对话。）", "ai");
    } finally {
      ST.busy = false;
      chatActivePanel = null;      // 一轮结束，解锁面板归属
      $("chatSend").disabled = false;
      rbEnd();              // 无论成功失败，进度条一定收掉，不留假运行态
      loadTasks().catch(() => {});
      paintHeader();
    }
  }

  /* ═══════════════ 事件绑定 ═══════════════ */
  function bind() {
    // 左导航
    document.querySelectorAll(".railBtn").forEach((b) => {
      b.onclick = () => showPanel(b.dataset.panel);
    });

    // 顶栏
    $("btnTaskPick").onclick = taskPicker;
    $("btnNewTaskQuick").onclick = quickNewTask;
    $("railNewTask").onclick = quickNewTask;

    /* 对话框 ➕ 菜单：本地文件入口收进一个弹出菜单（2026-11-26 改版） */
    const plusBtn = $("chatPlus"), plusMenu = $("plusMenu");
    if (plusBtn && plusMenu) {
      plusBtn.onclick = (ev) => {
        ev.stopPropagation();
        plusMenu.classList.toggle("on");
      };
      // 点菜单外面收起
      document.addEventListener("click", (ev) => {
        if (!plusMenu.classList.contains("on")) return;
        if (plusMenu.contains(ev.target)) return;
        plusMenu.classList.remove("on");
      });
    }

    /* 对话栏底部：图片 / 视频 / 文件 / 文件夹 四个上传入口（收进 ➕ 菜单后仍走这里） */
    const closePlusMenu = () => { if ($("plusMenu")) $("plusMenu").classList.remove("on"); };
    if ($("upImage")) $("upImage").onchange = (ev) => {
      closePlusMenu(); uploadFiles(ev.target.files); ev.target.value = "";
    };
    if ($("upVideo")) $("upVideo").onchange = (ev) => {
      closePlusMenu(); uploadFiles(ev.target.files); ev.target.value = "";
    };
    if ($("upFile")) $("upFile").onchange = (ev) => {
      closePlusMenu(); uploadFiles(ev.target.files); ev.target.value = "";
    };
    if ($("upFolder")) $("upFolder").onchange = (ev) => {
      closePlusMenu(); uploadFolder(ev.target.files); ev.target.value = "";
    };

    /* 配置抽屉：模型/能力/开源/日志/设置 全归这里，不占导航主区 */
    const setDrawer = (on) => {
      const d = $("cfgDrawer");
      if (!d) return;
      d.classList.toggle("on", on);
      if ($("btnCfgDrawer")) $("btnCfgDrawer").classList.toggle("on", on);
    };
    if ($("btnCfgDrawer")) {
      $("btnCfgDrawer").onclick = () => setDrawer(!$("cfgDrawer").classList.contains("on"));
    }
    if ($("btnCfgClose")) $("btnCfgClose").onclick = () => setDrawer(false);
    document.querySelectorAll(".cfgItem").forEach((b) => {
      b.onclick = () => {
        setDrawer(false);
        showPanel(b.dataset.panel);
      };
    });
    // 点抽屉外面收起
    document.addEventListener("click", (ev) => {
      const d = $("cfgDrawer");
      if (!d || !d.classList.contains("on")) return;
      if (d.contains(ev.target) || ($("btnCfgDrawer") && $("btnCfgDrawer").contains(ev.target))) return;
      setDrawer(false);
    });
    $("btnModelQuick").onclick = () => showPanel("models");
    $("btnSettings").onclick = () => showPanel("settings");
    $("btnAccount").onclick = openAccount;
    document.querySelectorAll("#rightTabs .rTab").forEach((b) => {
      b.onclick = () => {
        if (curRightWidth() === 0) rightWidth(2);
        setRightTab(b.dataset.r);
      };
    });
    // 关闭整栏
    $("btnRightClose").onclick = () => {
      // 全屏/分屏时先恢复普通状态，否则 width:0 无效（fixed 定位不受 flex 宽度约束）
      const c = $("rightCol");
      if (c.classList.contains("full") || c.classList.contains("split")) {
        c.classList.remove("full", "split", "focusChat", "focusPv");
        localStorage.setItem("luojian.rightFull", "0");
        localStorage.setItem("luojian.rightSplit", "0");
        $("btnRightFull").classList.remove("on");
        $("btnPvSplit").classList.remove("on");
        $("btnRightFull").title = "全屏（铺满工作区，保留左侧导航）";
        setRightTab(ST.rightTab || "chat");
      }
      rightWidth(0);
      $("btnChatToggle").classList.remove("on");
    };
    $("btnRightFull").onclick = toggleRightFull;
    if ($("rbJump")) $("rbJump").onclick = () => {
      /* 他最初定义：看过程 = 打开过程面板——正在发生/已完成/即将执行/实时日志
         都在面板里，不滚对话 */
      openProc();
    };
    $("btnPvSplit").onclick = toggleSplit;
    // Esc 退出全屏
    document.addEventListener("keydown", (ev) => {
      if (ev.key === "Escape" && $("rightCol").classList.contains("full")) {
        toggleRightFull();
      }
    });
    // 恢复全屏状态
    if (localStorage.getItem("luojian.rightFull") === "1") toggleRightFull();
    // 预览面板自己的三个按钮
    $("btnPvSmall").onclick = () => {
      const n = curRightWidth();
      if (n <= 1) rightWidth(0);            // 已到最窄，再缩就关
      else rightWidth(n - 1);
    };
    $("btnPvBig").onclick = () => rightWidth(Math.min(4, curRightWidth() + 1));
    $("btnPvClose").onclick = () => { setRightTab("chat"); };
    // 对话栏头部的 ⇥：收起全局对话栏（任何面板都可用，靠顶栏「对话」再展开）
    if ($("btnChatFold")) $("btnChatFold").onclick = () => setGlobalChat(false);
    $("btnPvOpenOut").onclick = () => showPanel("output");
    // 顶栏总开关
    $("btnPubAdd").onclick = () => editPublish(null);
    $("btnPlanAdd").onclick = addPlanFlow;
    // 顶栏「对话」：全局对话栏总开关（任务工作台常开；其它面板默认收起，这里点开）
    $("btnChatGlobal").onclick = () => setGlobalChat(!globalChatOpen());
    $("btnChatToggle").onclick = () => {
      if (curRightWidth() === 0) { openRight("preview"); $("btnChatToggle").classList.add("on"); }
      else { rightWidth(0); $("btnChatToggle").classList.remove("on"); }
    };
    // 任务工作区里对话已提升为全局栏（14:35 他拍板）——
    // 初始面板是任务工作台 → 对话栏常开；切换面板时 showPanel 统一管开合
    setGlobalChat(true);
    rightWidth(Number(localStorage.getItem("luojian.rightW") || 0));
    setRightTab(localStorage.getItem("luojian.rightTab") || "preview");
    // 大屏上的发布后台按钮
    document.querySelectorAll(".dPubBtn").forEach((b) => {
      b.onclick = () => openExternal(b.dataset.url);
    });

    // （2026-12-01）精剪台/剪映导出均已砍：要改什么直接对话里说，总调度改完重渲
    // （2026-11-27 14:35）零件库对话条已砍：点零件卡直接引用进全局对话栏
    $("btnTaskPick");

    // ① 工作
    if ($("btnTmProducts")) {
      $("btnTmProducts").onclick = () => toggleProductPanel();
    }
    $("btnRender").onclick = () => actStart("render");
    if ($("btnVoiceover")) $("btnVoiceover").onclick = doVoiceover;
    $("btnCheck").onclick = () => actStart("check");
    $("btnReload").onclick = () => Promise.all([loadWork(), paintDash()])
      .then(() => toast("已刷新")).catch((e) => toast(e.message, "bad"));
    if ($("btnPubAddTop")) $("btnPubAddTop").onclick = () => editPublish(null);
    $("btnPublish").onclick = () => {
      const url = ST.project && ST.project.proxyUrl;
      if (url) window.open(url, "_blank");
    };

    // ② 素材
    $("btnMatReload").onclick = () => loadMaterial().then(() => toast("已刷新")).catch((e) => toast(e.message, "bad"));
    $("btnMountAdd").onclick = addMountFlow;
    $("btnSaveText").onclick = saveText;
    $("textInput").oninput = updateChars;
    const dz = $("dropZone"), fi = $("fileInput");
    fi.onchange = () => uploadFiles(fi.files);
    ["dragenter", "dragover"].forEach((ev) => {
      dz.addEventListener(ev, (e) => { e.preventDefault(); dz.classList.add("hot"); });
    });
    ["dragleave", "drop"].forEach((ev) => {
      dz.addEventListener(ev, (e) => { e.preventDefault(); dz.classList.remove("hot"); });
    });
    dz.addEventListener("drop", (e) => {
      if (e.dataTransfer && e.dataTransfer.files) uploadFiles(e.dataTransfer.files);
    });
    dz.addEventListener("click", (e) => {
      if (e.target.tagName !== "LABEL" && e.target.tagName !== "INPUT") fi.click();
    });

    // ③ 产物
    $("btnOutReload").onclick = () => loadOutput().then(() => toast("已刷新")).catch((e) => toast(e.message, "bad"));
    $("btnCopyText").onclick = () => {
      if (!lastViewText) return toast("先选一个文本文件", "bad");
      navigator.clipboard.writeText(lastViewText)
        .then(() => toast("全文已复制"))
        .catch(() => toast("复制被浏览器拦了", "bad"));
    };

    // ④ 规则·库
    $("btnLibReload").onclick = () => loadLibrary().then(() => toast("已刷新")).catch((e) => toast(e.message, "bad"));
    if ($("btnEvoSnap")) $("btnEvoSnap").onclick = async () => {
      try {
        const r = await post("/api/evolve/snapshot",
          { tag: "manual", note: "手动快照（用户点）" });
        toast("已拍快照 " + (r.id || ""));
        await loadEvolve();
      } catch (e) { toast(e.message, "bad"); }
    };
    if ($("btnMakeStyle")) $("btnMakeStyle").onclick = makeStyleFlow;
    if ($("btnPendingClear")) $("btnPendingClear").onclick = () => {
      ST.pending = []; paintParts(); toast("待选已清空");
    };
    $("btnPartAdd").onclick = addPartFlow;
    document.querySelectorAll("#libSwitch .libTab").forEach((b) => {
      b.onclick = () => switchLib(b.dataset.lib);
    });
    // S13 配方库子视图切换
    if ($("recSubCards")) $("recSubCards").onclick = () => setRecSub("cards");
    if ($("recSubParts")) $("recSubParts").onclick = () => setRecSub("parts");
    if ($("btnTplCopy")) $("btnTplCopy").onclick = () => {
      if (!ST.tplText) return toast("先点一个文件", "bad");
      navigator.clipboard.writeText(ST.tplText)
        .then(() => toast("源码已复制"))
        .catch(() => toast("复制被拦", "bad"));
    };
    if ($("btnRuleAdd")) $("btnRuleAdd").onclick = addScriptRuleFlow;
    // 运行日志
    if ($("btnStatsReload")) $("btnStatsReload").onclick = () => loadReview().then(() => toast("已刷新"));
    if ($("btnReviewAdd")) $("btnReviewAdd").onclick = () => editPublish(null);
    if ($("btnCmAdd")) $("btnCmAdd").onclick = addCommentFlow;
    if ($("btnLogReload")) {
      $("btnLogReload").onclick = () => loadLog().then(() => toast("已刷新"));
    }
    document.querySelectorAll("#p-log .logBar .mbtn").forEach((b) => {
      b.onclick = () => { ST.logLv = b.dataset.lv; loadLog(); };
    });
    if ($("btnLogClear")) {
      $("btnLogClear").onclick = () => {
        modal("清空运行日志",
          "<p>会先把当前日志备份成 <code>runtime.log.bak</code>，再清空。可还原。</p>",
          async () => {
            try {
              const r = await post("/api/log/clear", {});
              closeModal(); loadLog();
              toast("已清空 " + (r.cleared || 0) + " 条，备份在 runtime.log.bak");
            } catch (e) { toast(e.message, "bad"); }
          }, "清空");
      };
    }
    if ($("btnLogOpenDir")) {
      $("btnLogOpenDir").onclick = () => {
        const lp = (ST.log && ST.log.path) || "";
        if (!lp) return toast("还没有日志文件", "bad");
        post("/api/reveal", { path: lp.replace(/[^\\/]*$/, "") })
          .catch((e) => toast(e.message, "bad"));
      };
    }
    // partTabs 点击绑定已移入 paintParts()（页签动态生成，2026-11-26）
    // 2026-11-27 修：btnLibReveal 属已删的「已存风格」栏（12:37 风格库下线），
    // 直接 .onclick 会 null 崩掉整个初始化（对话面板报「后端连不上」的真正原因）。
    if ($("btnLibReveal")) $("btnLibReveal").onclick = () => {
      const lib = (ST.lib && ST.lib.dir) || "";
      if (!lib) return toast("还没有代码库目录", "bad");
      post("/api/reveal", { path: lib }).catch((e) => toast(e.message, "bad"));
    };
    // 两个按钮走同一套流程：填链接 → 跑 → 命名保存（用户 2026-11-24 要求对齐）
    $("btnDoDistill").onclick = () => linkFlow("distill");
    $("btnDoReverse").onclick = () => linkFlow("reverse");
    if ($("btnRuleSave")) $("btnRuleSave").onclick = saveRule;

    // ⑤ 任务

    // ⑥ 复盘


    // ⑦ 模型
    // 面板重建后 id 可能变（btnModelsSave / btnKeyWrite），两个都试一遍
    const bindFirst = (names, fn) => {
      for (const n of names) { if ($(n)) { $(n).onclick = fn; return; } }
    };
    bindFirst(["btnModelsSave", "btnModelSave"], saveModels);
    bindFirst(["btnKeyWrite", "btnKeySave"], writeChannelKey);
    if ($("btnEpSave")) $("btnEpSave").onclick = saveEndpoint;
    if ($("btnEpReset")) $("btnEpReset").onclick = resetEndpoint;
    // 输入框里敲回车 = 点保存，少一次鼠标
    if ($("mEndpoint")) $("mEndpoint").onkeydown = (e) => {
      if (e.key === "Enter") { e.preventDefault(); saveEndpoint(); }
    };
    if ($("btnChTest")) $("btnChTest").onclick = testChannel;
    if ($("btnChOpenKeyPage")) $("btnChOpenKeyPage").onclick = () => {
      const c = (CHS.channels || []).find((x) => x.is_current);
      if (!c || !c.key_page) return toast("这个渠道没登记取 key 页面", "bad");
      openExternal(c.key_page);
      toast("已打开：" + (c.key_page_label || c.key_page));
    };
    $("presetSel").onchange = () => applyPreset($("presetSel").value);

    // ⑧ 能力
    document.querySelectorAll("#capTabs .mbtn").forEach((b) => {
      b.onclick = () => {
        ST.capTab = b.dataset.t;
        paintCaps();
      };
    });
    $("btnCapAdd").onclick = capAdd;
    $("btnCapsSave").onclick = saveCaps;

    // ⑨ 开源
    $("btnOssAdd").onclick = ossAdd;
    $("btnOssPrompt").onclick = ossPrompt;
    $("btnOssBundle").onclick = ossBundle;
    $("btnCopyPrompt").onclick = () => {
      const t = $("ossPrompt").value;
      if (!t) return toast("先生成提示词", "bad");
      navigator.clipboard.writeText(t)
        .then(() => toast("提示词已复制，直接粘给别人的 Agent"))
        .catch(() => toast("复制被浏览器拦了", "bad"));
    };

    // ⑩ 设置
    $("btnSetSave").onclick = saveSettings;
    // 配音：音色和语速跟着保存走，测一句单独触发
    if ($("btnTtsTest")) $("btnTtsTest").onclick = testTts;
    if ($("setVoiceSpeed")) $("setVoiceSpeed").oninput = () => {
      $("voiceSpeedVal").textContent = Number($("setVoiceSpeed").value).toFixed(2);
    };

    // 对话
    $("chatSend").onclick = submitChat;
    initChatResize();          // 输入框高度可拖

    /* ── 对话语音输入（2026-11-26）──
       点一下开始 → 再点一下结束 → /api/asr 转文字 → 填进输入框（不自动发送）。
       点击必须立刻有视觉反馈（红按钮 + 录音计时条）：之前监听挂在 chat.js 里，
       而 index.html 根本没加载 chat.js → 点了毫无反应（他报）。
       授权中也不能无反馈，先亮红再等 getUserMedia。 ── */
    const micEl = $("chatMic");
    const recHint = $("recHint"), recSec = $("recSec");
    let recRec = null, recT0 = 0, recTimer = null;
    const setRecUI = (on, pending) => {
      micEl.classList.toggle("rec", !!on);
      micEl.textContent = on ? "⏺" : "🎙";
      micEl.disabled = !!pending;               // 授权/转文字中禁点，录音中可点（再点结束）
      if (recHint) recHint.classList.toggle("on", !!on);
      if (on) {
        recT0 = Date.now();
        if (recSec) recSec.textContent = "0";
        recTimer = setInterval(() => {
          if (recSec) recSec.textContent = String(Math.floor((Date.now() - recT0) / 1000));
        }, 500);
      } else {
        clearInterval(recTimer);
      }
    };
    if (micEl) micEl.onclick = async () => {
      if (recRec) { recRec.stop(); return; }    // 录音中：再点就是结束
      if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia ||
          typeof MediaRecorder === "undefined") {
        toast("这个浏览器不支持录音——可用系统语音输入（Win+H）或换 Edge / Chrome");
        return;
      }
      setRecUI(true, true);                     // 先亮红：授权中也看得见
      let stream;
      try { stream = await navigator.mediaDevices.getUserMedia({ audio: true }); }
      catch (e) { setRecUI(false); toast("拿不到麦克风：" + e.message); return; }
      try { recRec = new MediaRecorder(stream); }
      catch (e) {
        stream.getTracks().forEach((t) => t.stop());
        recRec = null; setRecUI(false); toast("录音初始化失败：" + e.message); return;
      }
      const chunks = [];
      recT0 = Date.now();
      recRec.ondataavailable = (e) => { if (e.data && e.data.size) chunks.push(e.data); };
      recRec.onstop = async () => {
        stream.getTracks().forEach((t) => t.stop());
        const secs = (Date.now() - recT0) / 1000;
        const mime = (recRec && recRec.mimeType) || "audio/webm";
        recRec = null;
        setRecUI(false);
        if (secs < 1) { toast("太短了（不到 1 秒），点一下再说话"); return; }
        if (secs > 115) { toast("超过 2 分钟上限，请分几段说"); return; }
        micEl.disabled = true; micEl.textContent = "…";   // 转文字中
        try {
          const r = await fetch("/api/asr", {
            method: "POST",
            headers: { "Content-Type": mime },
            body: new Blob(chunks, { type: mime }),
          });
          const j = await r.json();
          if (j.ok && j.text) {
            const t = $("chatText");
            t.value = t.value ? t.value + "\n" + j.text : j.text;
            t.focus();
            toast("已转文字，确认没问题再点发送");
          } else {
            toast("识别失败：" + (j.error || "没出文字"));
          }
        } catch (e) {
          toast("语音服务连不上：" + e.message);
        }
        micEl.disabled = false; micEl.textContent = "🎙";
      };
      recRec.start();
      micEl.disabled = false;                   // 录音中：可再点结束
    };
    $("chatText").onkeydown = (e) => {
      if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); submitChat(); }
    };
    // 粘贴收全（2026-11-27 他提「本地文件包括截图都要能粘」）：
    //   截图/图片文件 → 贴图挂起条（发送走 /api/chat/image 给多模态调度看）
    //   其它本地文件 → 立即上传进任务素材区（/api/upload），输入框补〔附件〕路径行
    //  从资源管理器 Ctrl+C 复制的文件、微信/QQ 里复制的图，都能直接 Ctrl+V 进来。
    $("chatText").addEventListener("paste", (e) => {
      const files = collectPasteFiles(e.clipboardData);
      if (files.length) { e.preventDefault(); pasteFiles(files); }
    });
    // 输入框里拖文件/图进来也收（同一管道），不拖到素材区就不算素材上传
    ["dragover", "drop"].forEach((evn) => {
      $("chatText").addEventListener(evn, (e) => {
        const dt = e.dataTransfer;
        if (!dt || !(dt.types || []).includes("Files")) return;
        e.preventDefault();
        if (evn === "drop") pasteFiles(Array.from(dt.files || []));
      });
    });
    // ══ 粘贴兜底（2026-11-28 他报「对话框还是不支持截图/复制图片粘贴」）══
    // WebView2 里 paste 事件偶尔不带文件项 / 焦点不在输入框就丢——两路兜底：
    // ① document 级捕获：任何位置 Ctrl+V 带文件都收进对话挂起条（跳过 textarea 自己已处理的）
    document.addEventListener("paste", (e) => {
      if (e.target === $("chatText")) return;   // textarea 自己的 handler 管了，防双收
      const files = collectPasteFiles(e.clipboardData);
      if (!files.length) return;
      e.preventDefault();
      setGlobalChat(true);
      pasteFiles(files);
    }, true);
    // ② Clipboard API 兜底：paste 事件没带文件项时，按 Ctrl+V 主动读剪贴板
    //    （截图工具/复制的图片在部分 WebView2 版本里 items 为空但剪贴板里确有位图）
    $("chatText").addEventListener("keydown", async (e) => {
      if (!(e.ctrlKey && (e.key === "v" || e.key === "V"))) return;
      // 延后判定：等原生 paste 事件跑完，若挂起条没变化且剪贴板里有图，补收
      setTimeout(async () => {
        if (chatPend.length) return;   // 原生路径已经收到东西了
        const t = $("chatText");
        if (document.activeElement !== t) return;
        const before = t.value;
        await new Promise((r) => setTimeout(r, 60));
        if (t.value !== before && t.value !== "") return;   // 粘进了纯文本，别打扰
        if (chatPend.length) return;
        try {
          if (!navigator.clipboard || !navigator.clipboard.read) return;
          const items = await navigator.clipboard.read().catch(() => null);
          if (!items) return;
          const blobs = [];
          for (const it of items) {
            const tp = (it.types || []).find((x) => x.startsWith("image/"));
            if (tp) { const b = await it.getType(tp); blobs.push(new File([b], "粘贴图片.png", { type: tp })); }
          }
          if (blobs.length) { addChatImages(blobs); toast("已从剪贴板收图（兜底通道）"); }
        } catch (err) { /* 无权限/无图：静默，不打扰正常文字粘贴 */ }
      }, 120);
    });
    $("btnChatClear").onclick = () => {
      // 2026-11-27 面板隔离：清空=只清当前面板这份对话流，别的面板不动
      $("chatLog").innerHTML = "";
      const panel = ST.panel || "work";
      post("/api/chat/clear", { task: ST.curId || "", panel }).catch(() => {});
      chatRestoredFor = null;
      const open = panel === "work" ? _chatOpening((ST.project && ST.project.route) || "clip")
                                    : (PANEL_OPENING[panel] || PANEL_OPENING.work);
      chatMsg(open, "ai");
    };
    // 鼠标移到窗口右缘唤出对话栏（2026-11-27 他拍板：功能面板默认收起，
    // hover 右缘 12px 也能开；开与关都由用户主动，不自动收）
    let edgeHint = false;
    try { edgeHint = localStorage.getItem("dj.edgeHint") === "1"; } catch (_) {}
    document.addEventListener("mousemove", (ev) => {
      if (ev.clientX < window.innerWidth - 12) return;
      if (ST.panel === "work") return;       // 任务工作台常开，无需唤出
      if (globalChatOpen()) return;
      setGlobalChat(true);
      if (!edgeHint) {
        edgeHint = true;
        try { localStorage.setItem("dj.edgeHint", "1"); } catch (_) {}
        toast("对话栏已唤出：鼠标移到窗口右缘随时可开，⇥ 收起");
      }
    });

    // modal
    $("modalX").onclick = closeModal;
    $("modalCancel").onclick = closeModal;
    $("modalOk").onclick = () => { if (modalOkFn) modalOkFn(); else closeModal(); };
    $("modal").onclick = (e) => { if (e.target.id === "modal") closeModal(); };
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && $("modal").classList.contains("on")) closeModal();
    });

    updateChars();
  }

  /* ═══════════════ 启动 ═══════════════ */
  async function boot() {
    // 桌面壳里禁掉右键菜单：pywebview 右键会弹调试面板/原生菜单，
    // 用户点到会以为软件坏了。输入框里保留右键（要粘贴）。
    document.addEventListener("contextmenu", (ev) => {
      const t = ev.target;
      const inField = t && (t.tagName === "INPUT" || t.tagName === "TEXTAREA");
      if (!inField) ev.preventDefault();
    });
    // 屏蔽 F12 / Ctrl+Shift+I 这类会开开发者工具的快捷键
    document.addEventListener("keydown", (ev) => {
      if (ev.key === "F12") { ev.preventDefault(); return; }
      if (ev.ctrlKey && ev.shiftKey && /[ijc]/i.test(ev.key)) { ev.preventDefault(); }
    });

    // 前端错误自动上报：后端看不到 JS 报错，必须由前端主动写日志，
    // 否则出问题只能靠用户截图。
    function reportErr(where, msg) {
      try {
        fetch("/api/log/write", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ level: "error", where: where, msg: String(msg).slice(0, 1500) }),
        });
      } catch (e) { /* 上报失败绝不能影响主流程 */ }
    }
    window.addEventListener("error", (ev) => {
      reportErr("frontend:js",
        (ev.message || "") + " @ " + (ev.filename || "") + ":" + (ev.lineno || 0));
    });
    window.addEventListener("unhandledrejection", (ev) => {
      const r = ev.reason;
      reportErr("frontend:promise", (r && (r.message || r)) || "unknown");
    });
    initFontScale();   // 字号滑块要在界面画出来之前生效，避免闪一下
    try {
      const b = await api("/api/bootstrap");
      ST.boot = b;
      ST.project = b.project;
      ST.tasks = b.tasks || [];
      ST.models = b.models;
      ST.caps = b.caps;
      ST.oss = b.oss || [];
      ST.curId = b.cur || (b.project && b.project.name) || "";
      paintHeader();
      await loadTasks();     // 任务列表挂在左侧导航，必须开机就加载
      await loadWork();
      bind();
      // 起始页 = 概览，不是某个具体任务（用户定的）。
      // 任务工作区是靠「点任务」或「新建任务」才进的，开机不该默认钻到某个任务里。
      // 概览的 loader 就是 loadWork，上面已经 await 过了，不用再拉一次。
      showPanel("overview");
      // 开机把上次聊过的话铺回对话框（后端 chat.jsonl）
      loadChatHistory().catch(() => {});
      if (!(b.models && b.models.key && b.models.key.ok)) {
        toast("key 还没载上，改模型或发消息前先去「模型·Key」贴一下", "bad");
      }
    } catch (e) {
      $("projName").textContent = "启动失败";
      $("healthTag").textContent = "● 后端没通";
      $("healthTag").className = "pill bad";
      chatMsg("后端连不上：" + e.message + "\n确认 python -m workbench.server 还在跑。", "ai");
      bind();
    }
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot);
  } else {
    boot();
  }
})();


/* ═══════════════════════════════════════════════════════════════════
   桌面壳（pywebview frameless）：窗口控制按钮 + 边缘缩放 + 最大化态
   浏览器打开时 window.pywebview 不存在，一切不生效、按钮被 CSS 隐藏。
   ═══════════════════════════════════════════════════════════════════ */
(function(){
  function getApi(){
    return new Promise(function(resolve){
      if (window.pywebview && window.pywebview.api) return resolve(window.pywebview.api);
      window.addEventListener('pywebviewready', function(){ resolve(window.pywebview && window.pywebview.api || null); });
      var n = 0;
      var t = setInterval(function(){
        if (window.pywebview && window.pywebview.api){ clearInterval(t); resolve(window.pywebview.api); }
        else if (++n > 100){ clearInterval(t); resolve(null); }
      }, 100);
    });
  }
  getApi().then(function(api){
    if (!api || !api.win_min) return;
    document.body.classList.add('is-desk');

    // 四边 + 四角的缩放命中条
    var zones = [['n','top'],['s','bottom'],['w','left'],['e','right'],
                 ['nw','topleft'],['ne','topright'],['sw','bottomleft'],['se','bottomright']];
    zones.forEach(function(z){
      var d = document.createElement('div');
      d.className = 'win-edge we-' + z[0];
      d.addEventListener('mousedown', function(e){
        if (document.body.classList.contains('is-max')) return;
        e.preventDefault(); e.stopPropagation();
        api.win_resize(z[1]);
      });
      document.body.appendChild(d);
    });

    // 自绘控制按钮
    var m = document.getElementById('winMin');
    var x = document.getElementById('winMax');
    var c = document.getElementById('winClose');
    if (m) m.addEventListener('click', function(){ api.win_min(); });
    if (c) c.addEventListener('click', function(){ api.win_close(); });
    if (x) x.addEventListener('click', function(){
      api.win_max_toggle();
      // 最大化态驱动边缘条显隐（本按钮是主要来源，够用）
      setTimeout(function(){
        document.body.classList.toggle('is-max', !document.body.classList.contains('is-max'));
      }, 150);
    });

    // 双击拖动区 = 最大化/还原
    document.querySelectorAll('.pywebview-drag-region').forEach(function(el){
      el.addEventListener('dblclick', function(){ if (x) x.click(); });
    });

    /* ── 左栏宽度拖拽（2026-11-27 13:17 他拍板）── */
    (function () {
      var grip = document.getElementById('railGrip');
      if (!grip) return;
      var saved = 0;
      try { saved = parseInt(localStorage.getItem('railW') || '0', 10); } catch (e) {}
      if (saved >= 110 && saved <= 340) {
        document.documentElement.style.setProperty('--rail-w', saved + 'px');
      }
      var dragging = false;
      grip.addEventListener('mousedown', function (e) {
        e.preventDefault();
        dragging = true;
        grip.classList.add('on');
        document.body.style.cursor = 'col-resize';
        document.body.style.userSelect = 'none';
      });
      document.addEventListener('mousemove', function (e) {
        if (!dragging) return;
        var w = Math.min(340, Math.max(110, e.clientX));
        document.documentElement.style.setProperty('--rail-w', w + 'px');
      });
      document.addEventListener('mouseup', function () {
        if (!dragging) return;
        dragging = false;
        grip.classList.remove('on');
        document.body.style.cursor = '';
        document.body.style.userSelect = '';
        var w = parseInt(getComputedStyle(document.documentElement)
          .getPropertyValue('--rail-w')) || 150;
        try { localStorage.setItem('railW', String(w)); } catch (e) {}
      });
      grip.addEventListener('dblclick', function () {
        document.documentElement.style.setProperty('--rail-w', '150px');
        try { localStorage.removeItem('railW'); } catch (e) {}
      });
    })();
  });
})();
