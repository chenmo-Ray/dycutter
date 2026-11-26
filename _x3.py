import io

P = "D:/WorkBuddy工作空间/AI个人知识库/快速变现方式/02_工具/dycutter/workbench/web/app.js"
s = io.open(P, encoding="utf-8").read()

# 面板路由里 stats 改为 loadReview
OLD = "    overview: loadWork, work: loadWork, material: loadMaterial,\n    output: loadOutput, library: loadLibrary,"
NEW = "    overview: loadWork, work: loadWork, material: loadMaterial,\n    output: loadOutput, library: loadLibrary, stats: loadReview,"
assert OLD in s
s = s.replace(OLD, NEW, 1)

# 加 loadReview 全套
ANCHOR = "  /* ====== 运行日志 ======"
FN = '''  /* ═══════════════ 数据复盘 ═══════════════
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
      note.appendChild(el("span", null, " " + (ins.note || ""));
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
      const rm = el("span", "cmX", "\\u2715");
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

''' + ANCHOR
assert ANCHOR in s, "运行日志锚点未匹配"
s = s.replace(ANCHOR, FN, 1)

# 绑定
OLD4 = """    if ($("btnLogReload")) {
      $("btnLogReload").onclick = () => loadLog().then(() => toast("已刷新"));"""
NEW4 = """    if ($("btnStatsReload")) $("btnStatsReload").onclick = () => loadReview().then(() => toast("已刷新"));
    if ($("btnReviewAdd")) $("btnReviewAdd").onclick = () => editPublish(null);
    if ($("btnCmAdd")) $("btnCmAdd").onclick = addCommentFlow;
    if ($("btnLogReload")) {
      $("btnLogReload").onclick = () => loadLog().then(() => toast("已刷新"));"""
assert OLD4 in s
s = s.replace(OLD4, NEW4, 1)

io.open(P, "w", encoding="utf-8").write(s)
print("复盘前端已加")
