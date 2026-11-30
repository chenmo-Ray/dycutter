/* 落剪 · 剪界面（主时间轴 + 画面台）  2026-11-24
   ─────────────────────────────────────────────
   只做两件事：把口播句列成主轴、把当前这一句的画面摆出来让人判断。
   数据只有一个来源：/api/project 的 script.segments（真稿）。
   拿不到就是空的，界面如实写「还没写稿」——不拿示例句子充数。 */
(function () {
  "use strict";

  var $ = function (id) { return document.getElementById(id); };
  var esc = function (s) {
    return String(s == null ? "" : s)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  };
  var fmtSec = function (s) {
    s = Math.max(0, Math.round(s || 0));
    return Math.floor(s / 60) + ":" + String(s % 60).padStart(2, "0");
  };
  var toast = function (m, k) { (window.__ljToast || function () {})(m, k || ""); };

    var P = null;      // 当前 project payload
    var SEL = 0;       // 选中的第几句（0 基）
    var TAB = "beat";  // beat | seg
    var USE_FORM = true;   // true = 画学到的版式；false = 中性占位（「换一个画面」可切）
    // 版式候选池（2026-11-27 修孤岛：library/ 40 套 form_*.json 直接可换，
    // 不再依赖已废的风格挂载链）。首次点「换一个画面」时拉一次，之后走缓存。
    var FORMS = null;      // /api/forms 的 items 缓存
    var FORM_IDX = 0;      // 当前轮到第几套
    var FORM_PICK = null;  // 用户手动换上的那套（优先于 P.form）

  /* 学到的版式 → 真画面。
     参数全在 form_*.json 里（ai/form.py 从对标帧读出来的百分比），
     这里只负责照数值摆：背景色、标题块、副标、字幕条、装饰条。
     为什么用百分比而不是像素：画面台宽度随窗口变，写死 px 会溢出或缩成一块。 */
  function formFrame(form, s) {
    var pal = form.palette || {};
    var ti = form.title || {};
    var sub = form.subtitle || {};
    var cap = form.caption || {};
    var head = (s.headline || s.text || "").trim();
    var headLong = !s.headline && head.length > 30 ? head.slice(0, 30) + "…" : head;
    var line = (s.text || "").trim();

    var html = '<div class="ljFrame ljF" id="ljFormFrame" ' +
      'style="background:' + esc(pal.bg || "#0d0d12") + '">';

    html += '<div class="ljFTitle" id="ljFTitle" style="' +
      "left:" + num(ti.x, 8) + "%;top:" + num(ti.y, 18) + "%;" +
      "max-width:" + num(ti.max_w, 62) + "%;" +
      "color:" + esc(ti.color || pal.ink || "#f5f5f5") + ";" +
      "font-weight:" + num(ti.weight, 700) + ";" +
      "line-height:" + num(ti.line_h, 1.25) + ";" +
      "letter-spacing:" + num(ti.tracking, 0) + "px;" +
      "text-align:" + esc(ti.align || "left") + '">' +
      esc(headLong || "（这句没有文案）") + "</div>";

    if (sub.show !== false && line && line !== head) {
      html += '<div class="ljFSub" id="ljFSub" style="' +
        "left:" + num(sub.x, 8) + "%;top:" + num(sub.y, 38) + "%;" +
        "max-width:" + num(sub.max_w, 55) + "%;" +
        "color:" + esc(sub.color || pal.sub || "#9aa0aa") + '">' +
        esc(line.length > 60 ? line.slice(0, 60) + "…" : line) + "</div>";
    }

    (form.decor || []).forEach(function (d) {
      if (!d || !d.kind) return;
      // 「区域型」装饰（满版网格、四角框、底纹）不画成实心色块：
      // 版式里它是一整片，照字面填上去等于把文字全盖住（第一版就是这样，
      // 大字标题被 #2B2B2B 的网格块埋了）。只画小面积的点缀。
      var area = num(d.w, 0) * num(d.h, 0);
      if (area > 1200) return;
      html += '<div class="ljFDecor" style="' +
        "left:" + num(d.x, 0) + "%;top:" + num(d.y, 0) + "%;" +
        "width:" + num(d.w, 0.4) + "%;height:" + num(d.h, 12) + "%;" +
        "background:" + esc(d.color || pal.acc || "#4d8dff") +
        ";border-radius:" + (num(d.w, 0.4) < 1 ? "99px" : "4px") + '"></div>';
    });

    // 字幕条：学到的版式如果本来就压字幕，就照它的位置摆一句，让人看清「字幕在哪」
    if (cap.show !== false) {
      var capAlign = cap.align || "center";
      html += '<div class="ljFCap" id="ljFCap" style="' +
        "left:" + num(cap.x, 50) + "%;top:" + num(cap.y, 84) + "%;" +
        "max-width:" + num(cap.max_w, 78) + "%;" +
        "color:" + esc(cap.color || "#fff") + ";" +
        "background:" + esc(cap.bg || "rgba(0,0,0,.42)") + ";" +
        "text-align:" + esc(capAlign) + ";" +
        // 左对齐的字幕不能再用 -50% 往左推，否则半个句子飘到画面外
        "transform:" + (capAlign === "left" ? "translateY(-50%)"
                                            : "translate(-50%,-50%)") + '">' +
        esc(line.length > 26 ? line.slice(0, 26) + "…" : (line || "")) + "</div>";
    }

    html += '<div class="ljFTag">' + esc(form._style || form.name || "学到的版式") + "</div>";
    html += "</div>";
    return html;
  }

  function num(v, d) {
    var f = parseFloat(v);
    return isFinite(f) ? f : d;
  }

  /* 字号按画面高度换算：版式里 size=8.5 表示「占画面高度的 8.5%」。
     窗口一改尺寸就重算一遍，不然大屏上字会小成蚂蚁。 */
  function sizeUp() {
    var fr = $("ljFormFrame");
    if (!fr || !P || !P.form) return;
    var H = fr.clientHeight || 0;
    if (!H) return;
    var f = P.form, t = f.title || {}, sb = f.subtitle || {}, c = f.caption || {};
    var set = function (id, pct) {
      var e = $(id);
      if (e) e.style.fontSize = Math.max(9, (num(pct, 4) / 100) * H) + "px";
    };
    set("ljFTitle", t.size);
    set("ljFSub", sb.size);
    set("ljFCap", c.size);

    // 副标跟标题打架就藏起副标。
    // 版式是模型从截图里读的，两个块的坐标偶尔会重叠（实测 subtitle y=12 压在
    // title 上，字全糊在一起）。重叠时保标题——标题是这句话的主体。
    var ti2 = $("ljFTitle"), su = $("ljFSub");
    if (ti2 && su) {
      var a = ti2.getBoundingClientRect(), b2 = su.getBoundingClientRect();
      var hit = !(b2.right < a.left || b2.left > a.right ||
                  b2.bottom < a.top || b2.top > a.bottom);
      su.style.display = hit ? "none" : "";
    }
  }

  window.addEventListener("resize", sizeUp);


  /* ───────── 左：主时间轴 ───────── */
  function paintBeats(segs) {
    var box = $("ljBeats");
    if (!box) return;
    box.innerHTML = "";
    if (!segs.length) {
      box.innerHTML =
        '<div class="ljAxisEmpty"><b>还没有口播句</b>' +
        "主时间轴 = 这支片子的口播，一句一行。先在右边跟 AI 说主题，" +
        "让它写稿落成 script.json，这里才会出现句子。<br>" +
        "没有稿就没有画面可生成——画面是照着句子做出来的。</div>";
      return;
    }
    segs.forEach(function (s, i) {
      var d = document.createElement("div");
      d.className = "ljBeat" + (i === SEL ? " on" : "");
      d.innerHTML =
        '<div class="ljBi">' + String(i + 1).padStart(2, "0") + "</div>" +
        '<div class="ljBt"><p>' + esc(s.text || s.headline || "（这句是空的）") + "</p>" +
        '<div class="ljSub"><span class="ljDot"></span>画面未生成</div></div>' +
        '<div class="ljThumb"></div>';
      d.title = s.headline ? "标题：" + s.headline : "";
      d.onclick = function () {
        SEL = i;
        paintBeats(segs);
        paintStage(segs);
      };
      box.appendChild(d);
    });
  }

  /* ───────── 中：画面台 ───────── */
  function paintStage(segs) {
    var body = $("ljStageBody"), ti = $("ljStageTitle"), me = $("ljStageMeta");
    if (!body) return;

    if (!segs.length) {
      if (ti) ti.textContent = "画面";
      if (me) me.textContent = "未选句";
      body.innerHTML =
        '<div class="ljEmptyStage"><b>还没有句子，就没有画面</b>' +
        "<span>画面不是先做好再配词，而是照着每一句的话做的。" +
        "先在右边写稿或让 AI 写稿，句子出现在左边，这里才会出来东西。</span></div>";
      return;
    }

    var s = segs[SEL] || {};
    var lib = (P && P.lib) || { parts: 0, forms: 0, rules: 0 };
    var hasBg = P && (P.bgKind === "image" || P.bgKind === "video");
    // 库里有学来的版式，就直接照它画；没有就是中性占位，界面如实说明
    // FORM_PICK 优先：用户点「换一个画面」手动选的那套
    var form = FORM_PICK ||
      ((P && P.form && Object.keys(P.form).length) ? P.form : null);
    var useForm = !!(form && USE_FORM);

    if (ti) ti.textContent = "第 " + (SEL + 1) + " 句 · 画面";
    if (me) {
      me.textContent = useForm
        ? ("版式：" + (form._style || form.name || "学到的版式"))
        : "中性占位 · 未学到版式";
    }

    // 画面上打大字用 headline（稿子里本来就是给画面的标题），没有才退回原句。
    // 原句太长时只显示前半句，不让整段文字把画面糊满。
    var capText = s.headline || s.text || "";
    if (!s.headline && capText.length > 34) capText = capText.slice(0, 34) + "…";
    var cap = capText
      ? '<div class="ljCap">' + esc(capText) + "</div>"
      : '<div class="ljCapNone">这句没有文案</div>';

    var frameHtml = useForm
      ? formFrame(form, s)
      : '<div class="ljFrame"><div class="ljTag">NEUTRAL · 无装饰</div>' + cap + "</div>";

    var nFrames = useForm ? (form._frames || []).length : 0;
    // 内置风格预设（form._preset）不是投喂学来的，文案不能写「照对标学来的」——
    // 那是撒谎。来源不同就说不同的来源。
    var isPreset = !!(form && form._preset);
    var originLine = isPreset ? "当前使用 · 内置风格预设" : "当前使用 · 照对标学来的";
    var cands = useForm
      ? '<div class="ljCand pick"><b>① ' + esc(form._style || form.name || "学到的版式") +
        "</b>" + originLine + "</div>" +
        '<div class="ljCand" data-m="neutral"><b>② 中性占位</b>点一下切过去对照</div>' +
        '<div class="ljCand dim"><b>③ 待生成</b>换素材/换版式还得等编排</div>'
      : '<div class="ljCand pick"><b>① 中性占位</b>当前使用</div>' +
        (form ? '<div class="ljCand" data-m="form"><b>② ' +
          esc(form._style || form.name) + "</b>" + (isPreset ? "内置风格预设" : "学到的版式") + "</div>" : "") +
        '<div class="ljCand dim"><b>③ 待生成</b>还没投喂对标，库里没有版式</div>';

    body.innerHTML = frameHtml +
      '<div class="ljSpec">' +
        '<div class="ljChip">组件 <b>' + (lib.parts || 0) + "</b>" +
          (lib.parts ? "" : "（库空）") + "</div>" +
        '<div class="ljChip">版式 <b>' +
          esc(useForm ? (form._style || form.name || "学到的") : "中性占位") + "</b></div>" +
        '<div class="ljChip">背景 <b>' + (hasBg ? "有" : "无") + "</b></div>" +
        '<div class="ljChip' + (nFrames ? '" id="ljEv"' : ' dim') + '">证据帧 <b>' +
          (nFrames ? nFrames + " 张" : "—") + "</b></div>" +
      "</div>" +
      '<div class="ljActs">' +
        '<button class="ljBtn" id="ljSwap">换一个画面</button>' +
        '<button class="ljBtn" id="ljEdit">改这句</button>' +
        '<button class="ljBtn" id="ljWatch">看原片</button>' +
      "</div>" +
      '<div class="ljSec">其他候选</div>' +
      '<div class="ljCands">' + cands + "</div>" +
      '<div class="ljFoot">渲染 30fps · 1920×1080 · 本片画面由代码生成，不是图生视频</div>';

    if (useForm) sizeUp();

    // 候选行：真能切。切换只影响预览，不改稿、不花 token。
    Array.prototype.forEach.call(body.querySelectorAll(".ljCand[data-m]"), function (n) {
      n.onclick = function () {
        USE_FORM = n.dataset.m === "form";
        paintStage(segs);
        toast(USE_FORM ? "已切到学到的版式" : "已切回中性占位（对照用）", "");
      };
    });

    var ev = $("ljEv");
    if (ev && nFrames) ev.onclick = function () {
      var f0 = form._frames[0] || {};
      if (f0.url) window.open(f0.url, "_blank");
    };

    var bSwap = $("ljSwap"), bEdit = $("ljEdit"), bWatch = $("ljWatch");

    if (bSwap) bSwap.onclick = function () {
      // 2026-11-27 修孤岛：候选池=library/ 全部 form_*.json（/api/forms），
      // 点一次换下一套，循环轮换；不再依赖已废的风格挂载链。
      if (!FORMS) {
        fetch("/api/forms").then(function (r) { return r.json(); }).then(function (d) {
          FORMS = (d && d.items) || [];
          if (!FORMS.length) {
            toast("库里还没有版式：投喂一条对标片，拆完就有得换。", "");
            return;
          }
          swapNext();
        }).catch(function () { toast("版式清单拉取失败", "err"); });
        return;
      }
      if (!FORMS.length) {
        toast("库里还没有版式：投喂一条对标片，拆完就有得换。", "");
        return;
      }
      swapNext();
    };

    function swapNext() {
      FORM_PICK = FORMS[FORM_IDX % FORMS.length].full;
      FORM_IDX++;
      USE_FORM = true;
      paintStage(segs);
      toast("换到版式「" + (FORM_PICK._style || FORM_PICK.name) +
            "」（第 " + FORM_IDX + " / " + FORMS.length + " 套，再点继续换）", "");
    }

    if (bEdit) bEdit.onclick = function () {
      var ta = $("chatText");
      if (!ta) return;
      ta.value = "第 " + (SEL + 1) + " 句改成：" + (s.text || "");
      ta.focus();
      try { ta.setSelectionRange(ta.value.length, ta.value.length); } catch (e) {}
      toast("已经把这一句放进输入框，改完直接发。", "");
    };

    if (bWatch) bWatch.onclick = function () {
      if (P && P.proxyUrl) window.open(P.proxyUrl, "_blank");
      else toast("这个任务还没有成片：先编排 + 渲染，才有原片可看。", "");
    };
  }

  /* ───────── 左下：库卡 ───────── */
  function paintLib() {
    var lib = (P && P.lib) || { parts: 0, forms: 0, rules: 0 };
    var set = function (id, v) { var e = $(id); if (e) e.textContent = v; };
    set("ljLibParts", lib.parts || 0);
    set("ljLibForms", lib.forms || 0);
    set("ljLibRules", lib.rules || 0);
    var b = $("ljLibGo");
    if (!b) return;
    // 组件和版式才是「审美本钱」；光有几条文案规则不算库里有东西，
    // 否则会骗自己「我已经有底子了」。
    var empty = !(lib.parts || lib.forms);
    b.textContent = empty
      ? "库是空的 · 先投喂 8 条对标"
      : ("已有 " + (lib.forms || 0) + " 套版式 · 去投喂 / 看");
  }

  /* ───────── tab 切换 ───────── */
  function paintTabs() {
    var bs = document.querySelectorAll("#ljTabs b");
    for (var i = 0; i < bs.length; i++) {
      bs[i].classList.toggle("on", bs[i].dataset.tab === TAB);
    }
    var beats = $("ljBeats"), seg = $("ljSegPane");
    if (beats) beats.style.display = TAB === "beat" ? "" : "none";
    if (seg) seg.style.display = TAB === "seg" ? "" : "none";
  }

  /* ───────── 对外入口 ───────── */
  function paint(project) {
    P = project || {};
    var segs = (P.script && P.script.segments) || [];
    if (SEL >= segs.length) SEL = 0;

    var meta = $("ljAxisMeta");
    if (meta) {
      meta.textContent = segs.length
        ? ((P.total ? fmtSec(P.total) : "未配音") + " · " + segs.length + " 句")
        : "—";
    }
    paintBeats(segs);
    paintStage(segs);
    paintLib();
    paintTabs();
  }

  function init() {
    var tabs = $("ljTabs");
    if (tabs) {
      tabs.addEventListener("click", function (e) {
        var t = e.target && e.target.dataset && e.target.dataset.tab;
        if (!t) return;
        TAB = t;
        paintTabs();
      });
    }
    var go = $("ljLibGo");
    if (go) {
      go.onclick = function () {
        var b = document.querySelector('.railBtn[data-panel="library"]');
        if (b) b.click();
      };
    }
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }

  window.CUT = { paint: paint };
})();
