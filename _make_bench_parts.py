# -*- coding: utf-8 -*-
"""一次性脚本：注册 6 个对标级试验组件（来自两条对标视频抽帧的真实组件形态）。

为什么要造这批（2026-11-27 08:25 他质问「为什么我们做不成对标那种」）：
  根因不在模型，在执行层——库里可渲染组件太少且太素（大字+下划线级别），
  编排再好的分镜落到底就是 PPT。这批组件直接复刻对标视频里验证过的形态。
造完由 gen_part_thumbs 截图实证画面，成片审核后转正/丢弃。
"""
import io
import sys

sys.path.insert(0, r"D:\WorkBuddy工作空间\AI个人知识库\快速变现方式\02_工具\dycutter")
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from workbench import trial_parts as TP

# ── 1. 终端代码窗（对标A开场：mac 窗口 chrome + 等宽字逐行浮现）──
TERMINAL = r"""
function (scene, seg, lt, t) {
  var el = scene.querySelector('.tjxTerm');
  if (!el) {
    el = document.createElement('div');
    el.className = 'tjxTerm';
    el.style.cssText = 'position:absolute;left:8%;top:10%;width:84%;height:72%;'
      + 'background:rgba(16,20,28,.92);border:1px solid rgba(255,255,255,.14);'
      + 'border-radius:14px;box-shadow:0 18px 60px rgba(0,0,0,.5);overflow:hidden;'
      + 'font-family:Consolas,monospace';
    scene.appendChild(el);
    var bar = document.createElement('div');
    bar.style.cssText = 'height:34px;background:rgba(255,255,255,.07);display:flex;'
      + 'align-items:center;padding:0 14px;gap:7px;font-size:12px;color:#9aa4b2';
    [' #ff5f57', ' #febc2e', ' #28c840'].forEach(function (c, i) {
      var d = document.createElement('span');
      d.style.cssText = 'width:11px;height:11px;border-radius:50%;background:'
        + ['#ff5f57', '#febc2e', '#28c840'][i];
      bar.appendChild(d);
    });
    var ttl = document.createElement('span');
    ttl.style.marginLeft = '10px';
    ttl.textContent = (seg.kicker || 'terminal') + ' — zsh';
    bar.appendChild(ttl);
    el.appendChild(bar);
    var body = document.createElement('div');
    body.className = 'tjxTermBody';
    body.style.cssText = 'padding:14px 18px;font-size:15px;line-height:1.9;color:#c9d4e3';
    el.appendChild(body);
    var lines = (seg.text || '').replace(/。/g, '。\n').split('\n');
    lines = lines.filter(function (x) { return x.trim(); }).slice(0, 8);
    lines.forEach(function (ln, i) {
      var p = document.createElement('div');
      p.style.cssText = 'opacity:0;margin:0';
      var pr = document.createElement('span');
      pr.style.color = '#7ee787';
      pr.textContent = '❯ ';
      p.appendChild(pr);
      var tx = document.createElement('span');
      tx.textContent = ln.trim();
      p.appendChild(tx);
      p.dataset.showAt = i * 0.55;
      body.appendChild(p);
    });
  }
  var rows = el.querySelectorAll('.tjxTermBody > div');
  for (var i = 0; i < rows.length; i++) {
    rows[i].style.opacity = lt >= (parseFloat(rows[i].dataset.showAt) || 0) ? '1' : '0';
    rows[i].style.transform = 'translateY(' + Math.max(0, 8 - lt * 14) + 'px)';
  }
}
"""

# ── 2. 双卡片对比（对标A：代码动效视频 ≠ AI 剪辑视频，左右两张卡+中间符号）──
COMPARE = r"""
function (scene, seg, lt, t) {
  var w = scene.querySelector('.tjxCmp');
  if (!w) {
    w = document.createElement('div');
    w.className = 'tjxCmp';
    w.style.cssText = 'position:absolute;inset:0';
    scene.appendChild(w);
    var parts = (seg.text || '方案A，方案B').split(/[，,；;]/);
    var mk = function (side, title, sub, col) {
      var c = document.createElement('div');
      c.style.cssText = 'position:absolute;top:24%;' + side + ':6%;width:38%;height:44%;'
        + 'background:linear-gradient(160deg,rgba(255,255,255,.10),rgba(255,255,255,.03));'
        + 'border:1px solid rgba(255,255,255,.16);border-radius:16px;'
        + 'box-shadow:0 14px 44px rgba(0,0,0,.4);padding:22px;text-align:center';
      var big = document.createElement('div');
      big.style.cssText = 'font-size:30px;font-weight:800;color:' + col
        + ';margin-bottom:10px;letter-spacing:.02em';
      big.textContent = title || (side === 'left' ? '方案A' : '方案B');
      c.appendChild(big);
      var sm = document.createElement('div');
      sm.style.cssText = 'font-size:16px;color:#c9d4e3;line-height:1.7';
      sm.textContent = sub || '';
      c.appendChild(sm);
      return c;
    };
    w.appendChild(mk('left', (parts[0] || '').slice(0, 10), (parts[0] || '').slice(10, 40),
      (seg.accent || '#e5484d')));
    w.appendChild(mk('right', (parts[1] || '').slice(0, 10), (parts[1] || '').slice(10, 40),
      '#7ee787'));
    var ne = document.createElement('div');
    ne.textContent = '≠';
    ne.style.cssText = 'position:absolute;left:50%;top:40%;transform:translate(-50%,-50%);'
      + 'font-size:64px;font-weight:900;color:#ff5f57;text-shadow:0 4px 22px rgba(255,95,87,.5)';
    w.appendChild(ne);
  }
  var kids = w.children;
  var p = Math.min(1, lt / 1.2);
  kids[0].style.transform = 'translateX(' + (-60 * (1 - p)) + 'px)'; kids[0].style.opacity = p;
  kids[1].style.transform = 'translateX(' + (60 * (1 - p)) + 'px)'; kids[1].style.opacity = p;
  kids[2].style.transform = 'translate(-50%,-50%) scale(' + (0.4 + 0.6 * Math.min(1, Math.max(0, (lt - 0.9) / 0.8))) + ')';
  kids[2].style.opacity = Math.min(1, Math.max(0, (lt - 0.9) / 0.8));
}
"""

# ── 3. 圆环数据（对标A：圆环百分比 + 中心大数字）──
RING = r"""
function (scene, seg, lt, t) {
  var w = scene.querySelector('.tjxRing');
  if (!w) {
    var pct = 0;
    var m = (seg.text || '').match(/(\d+(\.\d+)?)\s*%/);
    if (m) pct = parseFloat(m[1]);
    if (!pct) pct = 63;
    pct = Math.max(2, Math.min(99, pct));
    w = document.createElement('div');
    w.className = 'tjxRing';
    w.style.cssText = 'position:absolute;left:50%;top:44%;transform:translate(-50%,-50%);'
      + 'width:320px;height:320px';
    scene.appendChild(w);
    var svgNS = 'http://www.w3.org/2000/svg';
    var svg = document.createElementNS(svgNS, 'svg');
    svg.setAttribute('viewBox', '0 0 200 200');
    svg.style.cssText = 'width:100%;height:100%';
    var c1 = document.createElementNS(svgNS, 'circle');
    c1.setAttribute('cx', 100); c1.setAttribute('cy', 100); c1.setAttribute('r', 82);
    c1.setAttribute('fill', 'none');
    c1.setAttribute('stroke', 'rgba(255,255,255,.10)');
    c1.setAttribute('stroke-width', 16);
    svg.appendChild(c1);
    var c2 = document.createElementNS(svgNS, 'circle');
    c2.setAttribute('cx', 100); c2.setAttribute('cy', 100); c2.setAttribute('r', 82);
    c2.setAttribute('fill', 'none');
    c2.setAttribute('stroke', seg.accent || '#e5484d');
    c2.setAttribute('stroke-width', 16);
    c2.setAttribute('stroke-linecap', 'round');
    c2.setAttribute('transform', 'rotate(-90 100 100)');
    c2.dataset.pct = pct;
    svg.appendChild(c2);
    w.appendChild(svg);
    var num = document.createElement('div');
    num.className = 'tjxRingNum';
    num.style.cssText = 'position:absolute;left:50%;top:50%;transform:translate(-50%,-50%);'
      + 'font-size:64px;font-weight:900;color:#fff;font-family:Consolas,monospace';
    num.textContent = pct + '%';
    w.appendChild(num);
    var lb = document.createElement('div');
    lb.style.cssText = 'position:absolute;left:50%;bottom:-44px;transform:translateX(-50%);'
      + 'font-size:20px;color:#c9d4e3;white-space:nowrap';
    lb.textContent = seg.headline || (seg.text || '').slice(0, 18);
    w.appendChild(lb);
  }
  var arc = w.querySelector('circle[stroke-linecap]');
  var p = Math.min(1, lt / 1.6);
  var C = 2 * Math.PI * 82;
  var pct = parseFloat(arc.dataset.pct) / 100;
  arc.setAttribute('stroke-dasharray', (C * pct * p) + ' ' + C);
  var num = w.querySelector('.tjxRingNum');
  num.textContent = Math.round(parseFloat(arc.dataset.pct) * p) + '%';
}
"""

# ── 4. 竖排滑杆面板（对标A：平台权重设置，四根竖滑杆）──
SLIDERS = r"""
function (scene, seg, lt, t) {
  var w = scene.querySelector('.tjxSld');
  if (!w) {
    w = document.createElement('div');
    w.className = 'tjxSld';
    w.style.cssText = 'position:absolute;right:6%;top:18%;width:40%;height:62%;'
      + 'background:linear-gradient(165deg,rgba(20,26,36,.94),rgba(12,16,22,.9));'
      + 'border:1px solid rgba(255,255,255,.13);border-radius:16px;'
      + 'box-shadow:0 16px 50px rgba(0,0,0,.45);padding:20px';
    scene.appendChild(w);
    var ttl = document.createElement('div');
    ttl.style.cssText = 'font-size:18px;font-weight:700;color:#fff;margin-bottom:16px';
    ttl.textContent = seg.kicker || '权重设置';
    w.appendChild(ttl);
    var names = ['完整', '浏览', '转发', '收藏'];
    names.forEach(function (nm, i) {
      var col = document.createElement('div');
      col.style.cssText = 'position:absolute;bottom:20px;left:' + (10 + i * 24) + '%;'
        + 'width:26px;height:62%;';
      var track = document.createElement('div');
      track.style.cssText = 'position:absolute;left:50%;top:0;width:3px;height:100%;'
        + 'transform:translateX(-50%);background:rgba(255,255,255,.12);border-radius:2px';
      col.appendChild(track);
      var fill = document.createElement('div');
      fill.style.cssText = 'position:absolute;left:50%;bottom:0;width:3px;'
        + 'transform:translateX(-50%);background:' + (seg.accent || '#7ee787')
        + ';border-radius:2px';
      fill.dataset.ratio = 0.35 + (i * 791 % 53) / 100;
      col.appendChild(fill);
      var knob = document.createElement('div');
      knob.style.cssText = 'position:absolute;left:50%;width:20px;height:20px;'
        + 'transform:translate(-50%,50%);border-radius:50%;background:#fff;'
        + 'box-shadow:0 3px 10px rgba(0,0,0,.5)';
      knob.dataset.forFill = i;
      col.appendChild(knob);
      var cap = document.createElement('div');
      cap.style.cssText = 'position:absolute;left:50%;bottom:-30px;transform:translateX(-50%);'
        + 'font-size:13px;color:#9aa4b2;white-space:nowrap';
      cap.textContent = nm;
      col.appendChild(cap);
      w.appendChild(col);
    });
  }
  var p = Math.min(1, lt / 1.4);
  var cols = w.querySelectorAll('div[style*="width:26px"]');
  for (var i = 0; i < cols.length; i++) {
    var fill = cols[i].querySelector('div[style*="bottom:0;width:3px"]');
    var knob = cols[i].lastChild.previousSibling;
    if (!fill) continue;
    var r = (parseFloat(fill.dataset.ratio) || 0.5) * p;
    fill.style.height = (r * 100) + '%';
    knob.style.bottom = (r * 100) + '%';
  }
}
"""

# ── 5. 聊天气泡（对标A：用户提问 UI + 走丢按钮）──
CHAT = r"""
function (scene, seg, lt, t) {
  var w = scene.querySelector('.tjxChat');
  if (!w) {
    w = document.createElement('div');
    w.className = 'tjxChat';
    w.style.cssText = 'position:absolute;left:12%;top:34%;width:56%';
    scene.appendChild(w);
    var b = document.createElement('div');
    b.style.cssText = 'background:rgba(30,38,50,.95);border:1px solid rgba(255,255,255,.14);'
      + 'border-radius:16px 16px 16px 4px;padding:16px 20px;font-size:20px;color:#e8eef6;'
      + 'line-height:1.7;box-shadow:0 12px 40px rgba(0,0,0,.4);display:inline-block';
    b.textContent = (seg.text || seg.headline || '…').slice(0, 40);
    w.appendChild(b);
    var av = document.createElement('div');
    av.style.cssText = 'position:absolute;left:-16px;top:-16px;width:36px;height:36px;'
      + 'border-radius:50%;background:linear-gradient(140deg,'
      + (seg.accent || '#e5484d') + ',#26303e);border:2px solid rgba(255,255,255,.25)';
    w.appendChild(av);
  }
  var b = w.firstChild;
  var p = Math.min(1, lt / 0.9);
  b.style.opacity = p;
  b.style.transform = 'translateY(' + (24 * (1 - p)) + 'px)';
}
"""

# ── 6. 标签胶囊墙 + 大数字（对标B：组件墙「140+」）──
TAGWALL = r"""
function (scene, seg, lt, t) {
  var w = scene.querySelector('.tjxWall');
  if (!w) {
    w = document.createElement('div');
    w.className = 'tjxWall';
    w.style.cssText = 'position:absolute;inset:0';
    scene.appendChild(w);
    var words = (seg.text || '').replace(/[，,。；;]/g, ' ').split(/\s+/)
      .filter(function (x) { return x.length >= 2; }).slice(0, 24);
    var seedl = ['组件', '动效', '版式', '配色', '字幕', '转场', '图表', '进度',
                 '角标', '卡片', '高亮', '数字', '标题', '背景', '纹理', '弹幕',
                 '按钮', '箭头', '时间轴', '进度条', '大字报', '头像框', '代码窗', '手机框'];
    var list = words.length >= 12 ? words : seedl;
    var acc = seg.accent || '#e6a818';
    list.forEach(function (tx, i) {
      var g = document.createElement('div');
      var hot = i === 9;
      g.style.cssText = 'position:absolute;left:' + (4 + (i % 6) * 15.6) + '%;'
        + 'top:' + (14 + Math.floor(i / 6) * 17) + '%;'
        + 'font-size:15px;padding:5px 13px;border-radius:99px;white-space:nowrap;'
        + 'font-weight:600;'
        + (hot ? 'background:' + acc + ';color:#16181d;'
            : 'border:1px solid rgba(255,255,255,.22);color:#dfe7f2;background:rgba(255,255,255,.05);')
        + 'opacity:0';
      g.textContent = tx;
      g.dataset.i = i;
      w.appendChild(g);
    });
    var big = document.createElement('div');
    big.className = 'tjxWallBig';
    big.style.cssText = 'position:absolute;right:8%;top:8%;font-family:Consolas,monospace;'
      + 'font-size:74px;font-weight:900;color:#fff;text-shadow:0 4px 26px rgba(0,0,0,.6)';
    big.textContent = (list.length + 1) + ' 个';
    w.appendChild(big);
  }
  var caps = w.children;
  for (var i = 0; i < caps.length - 1; i++) {
    var showAt = 0.15 + i * 0.09;
    var p = Math.min(1, Math.max(0, (lt - showAt) / 0.5));
    caps[i].style.opacity = p;
    caps[i].style.transform = 'scale(' + (0.7 + 0.3 * p) + ')';
  }
  var big = w.querySelector('.tjxWallBig');
  var bp = Math.min(1, Math.max(0, (lt - 0.4) / 1.2));
  big.style.opacity = bp;
  big.style.transform = 'translateY(' + (18 * (1 - bp)) + 'px)';
}
"""

JOBS = [
    ("terminal_window", "终端代码窗", "仿终端窗口：红黄绿窗控+标题栏，口播文字按行逐条浮现（等宽字）",
     TERMINAL, 2.6, "版式"),
    ("card_compare", "双卡片对比", "左右两张毛玻璃卡片+中间大≠/对比符号，适合讲对比、推翻认知",
     COMPARE, 1.8, "版式"),
    ("ring_stat", "圆环数据", "SVG 圆环从0长到文案里的百分比，中心大数字滚动，适合数据佐证",
     RING, 1.7, "图表"),
    ("slider_panel", "竖排滑杆面板", "四根竖滑杆渐次升高+旋钮+标签，适合权重/维度/设置类语义",
     SLIDERS, 1.5, "图表"),
    ("chat_bubble", "聊天气泡", "头像+圆角气泡上浮，适合抛问题/用户心声",
     CHAT, 1.0, "版式"),
    ("tag_wall", "标签胶囊墙", "胶囊标签逐个弹出+右上角大数字，适合讲体系/清单/积累",
     TAGWALL, 2.8, "版式"),
]

ok_n = 0
for pid_name, desc, note, code, hold, kind in JOBS:
    r = TP.design(pid_name, note + "。" + desc, code, hold=hold, kind=kind,
                  task="task_20261125_154747", source="开发层对标复刻（2026-11-27 两条对标抽帧）")
    print(("OK  " if r.get("ok") else "FAIL"), r.get("id") or pid_name, r.get("error", "")[:120])
    if r.get("ok"):
        ok_n += 1
print("done:", ok_n, "/", len(JOBS))
