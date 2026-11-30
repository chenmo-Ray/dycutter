/* ★ 本文件由 workbench/trial_parts.py 自动生成 —— 不要手改。
 * 试验/自造零件（2026-11-26 他拍板：先用后入库）：造完直接渲染，
 * 成片人工审核效果好才转正入库。代码真值在 data/parts_trial.json。
 * 加载时机必须在 scene.js 之后（这里要往 PART_FX 上合并）。
 * apply 契约见 trial_parts.py 模块头。 */
window.__TRIAL_PARTS__ = {
  "trial_20261126_214913": {
    hold: 1.0,
    note: "强调下划线扫入：标题区下方的强调下划线从左往右扫入（0.9s）。适合卖点/结论段的关键词强调。",
    apply: function (scene, seg, lt, t) {
  var bar = scene.querySelector(':scope > .trialUl');
  if (!bar) {
    bar = document.createElement('div');
    bar.className = 'trialUl';
    bar.style.cssText = 'position:absolute;left:6%;bottom:18%;height:6px;width:38%;'
      + 'background:var(--acc,#e04d24);border-radius:3px;transform-origin:left center;';
    scene.appendChild(bar);
  }
  var p = Math.min(1, Math.max(0, lt / 0.9));
  var e = 1 - Math.pow(1 - p, 3);
  bar.style.opacity = (p >= 1 ? 1 : 0.95).toFixed(3);
  bar.style.transform = 'scaleX(' + e.toFixed(4) + ')';
},
  },
  "trial_topchapterprogress": {
    hold: 0.6,
    note: "topChapterProgress：顶部横向章节进度导航条。3章（或seg.chapterTabs指定）等分排列，当前章高亮放大，章下细进度条按全片时间t实时填充；已过章节100%、未来章节0%。锁在画面最顶部安全区，与下方标题/字幕物理隔离。适合口播教程分段提示进度。数据优先读seg.chapterTabs(数组)与seg.chapterIndex(0基)，缺省按总时长三等分。",
    apply: function apply(scene, seg, lt, t) {
  var W = scene.clientWidth || 1080;
  var H = scene.clientHeight || 1920;
  var ID = "trial_topchap";
  var root = document.getElementById(ID);
  if (!root) {
    root = document.createElement("div");
    root.id = ID;
    scene.appendChild(root);
  }
  var tabs = (seg && seg.chapterTabs && seg.chapterTabs.length) ? seg.chapterTabs : ["01 开场", "02 拆解", "03 收尾"];
  var n = tabs.length;
  var total = (seg && seg.totalSec) || 91;
  var idx = (seg && typeof seg.chapterIndex === "number") ? seg.chapterIndex : Math.min(n - 1, Math.floor(t / total * n));
  var padX = Math.round(W * 0.05);
  var gap = Math.round(W * 0.022);
  var padTop = Math.round(H * 0.032);
  root.style.cssText = "position:absolute;left:0;top:0;width:100%;box-sizing:border-box;padding:" + padTop + "px " + padX + "px " + Math.round(H*0.01) + "px;display:flex;gap:" + gap + "px;z-index:60;pointer-events:none;font-family:'PingFang SC','Microsoft YaHei',sans-serif;";
  if (root.childNodes.length !== n) {
    root.innerHTML = "";
    for (var b = 0; b < n; b++) {
      var cell = document.createElement("div");
      cell.dataset.i = b;
      var lab = document.createElement("div"); lab.className = "lab";
      var track = document.createElement("div"); track.className = "track";
      var fill = document.createElement("div"); fill.className = "fill";
      track.appendChild(fill); cell.appendChild(lab); cell.appendChild(track);
      root.appendChild(cell);
    }
  }
  var chapDur = total / n;
  var cells = root.childNodes;
  for (var i = 0; i < n; i++) {
    var c = cells[i];
    var active = (i === idx);
    var p = (i < idx) ? 1 : (i > idx ? 0 : Math.max(0, Math.min(1, (t - i * chapDur) / chapDur)));
    c.style.cssText = "flex:1;display:flex;flex-direction:column;gap:" + Math.round(H*0.006) + "px;opacity:" + (active ? "1" : "0.42") + ";transition:opacity .25s;";
    var lab = c.childNodes[0];
    lab.textContent = tabs[i];
    lab.style.cssText = "color:" + (active ? "#E63946" : "#9AA0A6") + ";font-size:" + (active ? Math.round(W*0.034) : Math.round(W*0.028)) + "px;font-weight:" + (active ? "800" : "600") + ";letter-spacing:1px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;";
    var track = c.childNodes[1];
    track.style.cssText = "width:100%;height:" + Math.max(3, Math.round(H*0.004)) + "px;border-radius:99px;background:rgba(255,255,255,0.16);overflow:hidden;";
    var fill = track.childNodes[0];
    fill.style.cssText = "height:100%;width:" + (p*100) + "%;border-radius:99px;background:" + (active ? "#E63946" : "#C7CCD1") + ";";
  }
},
  },
  "trial_20261127_023045": {
    hold: 4.9,
    note: "代码逐行高亮：源：remotion-code-hike（代码逐行高亮动画）。逐行入场+当前行绿条高亮，行内容取 seg.text 换行分段",
    apply: function (scene, seg, lt, t) {
  var box = scene.querySelector(':scope > .trialCode');
  if (!box) {
    var raw = (seg.text || seg.headline || 'function demo() {\n  return "hello world";\n}');
    var lines = raw.split('\n').slice(0, 8);
    box = document.createElement('div');
    box.className = 'trialCode';
    box.style.cssText = 'position:absolute;left:8%;top:14%;width:84%;padding:2.2% 2.6%;'
      + 'background:rgba(10,14,22,.88);border-radius:12px;font-family:Consolas,monospace;'
      + 'font-size:3.2vh;line-height:1.75;color:#c9d1d9;box-shadow:0 10px 40px rgba(0,0,0,.35);';
    box.innerHTML = lines.map(function (ln) {
      return '<div class="cl" style="opacity:0;white-space:pre;border-left:3px solid transparent;padding-left:10px;">'
        + ln.replace(/&/g, '&amp;').replace(/</g, '&lt;') + '</div>';
    }).join('');
    scene.appendChild(box);
  }
  var rows = box.querySelectorAll('.cl'), per = 0.55;
  var active = Math.min(rows.length - 1, Math.floor(lt / per));
  for (var i = 0; i < rows.length; i++) {
    var p = Math.min(1, Math.max(0, (lt - i * per) / 0.3));
    var e = 1 - Math.pow(1 - p, 3);
    rows[i].style.opacity = e.toFixed(3);
    rows[i].style.borderLeftColor = (i <= active) ? '#3fb950' : 'transparent';
    rows[i].style.background = (i === active && p < 1) ? 'rgba(63,185,80,.12)' : 'transparent';
    rows[i].style.transform = 'translateX(' + ((1 - e) * 14).toFixed(1) + 'px)';
  }
},
  },
  "trial_20261127_023045_2": {
    hold: 3.0,
    note: "频谱条可视化：源：remotion-music-viz（频谱可视化）。28 根频谱条贴底起舞，双正弦叠加确定性伪频谱（无音频数据也确定可复现）",
    apply: function (scene, seg, lt, t) {
  var wrap = scene.querySelector(':scope > .trialSpec');
  if (!wrap) {
    wrap = document.createElement('div');
    wrap.className = 'trialSpec';
    wrap.style.cssText = 'position:absolute;left:0;right:0;bottom:0;height:26%;display:flex;align-items:flex-end;gap:1.1%;padding:0 4%;opacity:.9;';
    for (var i = 0; i < 28; i++) {
      var b = document.createElement('div');
      b.style.cssText = 'flex:1;border-radius:4px 4px 0 0;'
        + 'background:linear-gradient(180deg,var(--acc,#e04d24),rgba(224,77,36,.25));height:10%;';
      wrap.appendChild(b);
    }
    scene.appendChild(wrap);
  }
  var bars = wrap.children;
  for (var i = 0; i < bars.length; i++) {
    var h = 0.18 + 0.62 * Math.abs(Math.sin(i * 1.7 + lt * 4.6) * 0.6 + Math.sin(i * 0.53 - lt * 2.3) * 0.4);
    bars[i].style.height = (h * 100).toFixed(1) + '%';
  }
},
  },
  "trial_20261127_023045_3": {
    hold: 3.0,
    note: "声波跳动条：源：remotion-audiogram（声波可视化片）。中下部位 36 根圆头声波条随节拍跳动，适合配音段落点缀",
    apply: function (scene, seg, lt, t) {
  var box = scene.querySelector(':scope > .trialWave');
  if (!box) {
    box = document.createElement('div');
    box.className = 'trialWave';
    box.style.cssText = 'position:absolute;left:50%;bottom:12%;transform:translateX(-50%);width:70%;height:12%;display:flex;align-items:center;gap:0.45%;';
    for (var i = 0; i < 36; i++) {
      var b = document.createElement('div');
      b.style.cssText = 'flex:1;border-radius:99px;background:var(--acc,#e04d24);height:14%;';
      box.appendChild(b);
    }
    scene.appendChild(box);
  }
  var bars = box.children;
  for (var i = 0; i < bars.length; i++) {
    var h = 0.14 + 0.8 * Math.abs(Math.sin(i * 0.9 + lt * 7.2)) * (0.55 + 0.45 * Math.sin(lt * 2.1 + i * 0.31));
    bars[i].style.height = Math.min(100, h * 100).toFixed(1) + '%';
  }
},
  },
  "trial_20261127_023045_4": {
    hold: 3.5,
    note: "字级卡点字幕：源：revideo-youtube-shorts + remotion-tiktok（字级卡点/字幕分页）。逐字弹出带过冲回弹，卡点间隔 0.22s/字",
    apply: function (scene, seg, lt, t) {
  var box = scene.querySelector(':scope > .trialBounce');
  if (!box) {
    var txt = seg.text || seg.headline || '';
    if (!txt) return;
    box = document.createElement('div');
    box.className = 'trialBounce';
    box.style.cssText = 'position:absolute;left:50%;bottom:20%;transform:translateX(-50%);display:flex;flex-wrap:wrap;justify-content:center;max-width:86%;font-size:5.6vh;font-weight:800;color:#fff;text-shadow:0 4px 18px rgba(0,0,0,.5);';
    for (var i = 0; i < txt.length; i++) {
      var sp = document.createElement('span');
      sp.textContent = txt[i];
      sp.style.cssText = 'display:inline-block;opacity:0;will-change:transform;';
      box.appendChild(sp);
    }
    scene.appendChild(box);
  }
  var sps = box.children, per = 0.22;
  for (var i = 0; i < sps.length; i++) {
    var p = Math.min(1, Math.max(0, (lt - i * per) / 0.26));
    var sc = p < 1 ? (0.4 + 0.6 * p + 0.3 * Math.sin(p * Math.PI)) : 1;
    sps[i].style.opacity = Math.min(1, p * 2.5).toFixed(3);
    sps[i].style.transform = 'scale(' + sc.toFixed(3) + ')';
  }
},
  },
  "trial_20261127_023046": {
    hold: 2.8,
    note: "扫光叠加层：源：remotion-overlay（透明叠加层）。斜向高光扫过全画面，2.6s 一循环，给静态画面加高级感",
    apply: function (scene, seg, lt, t) {
  var ov = scene.querySelector(':scope > .trialSweep');
  if (!ov) {
    ov = document.createElement('div');
    ov.className = 'trialSweep';
    ov.style.cssText = 'position:absolute;inset:0;pointer-events:none;overflow:hidden;';
    var gl = document.createElement('div');
    gl.style.cssText = 'position:absolute;top:-20%;left:-40%;width:34%;height:140%;'
      + 'background:linear-gradient(105deg,rgba(255,255,255,0) 0%,rgba(255,255,255,.16) 45%,rgba(255,255,255,0) 100%);'
      + 'transform:skewX(-18deg);';
    ov.appendChild(gl);
    scene.appendChild(ov);
  }
  var gl = ov.firstChild;
  var p = (lt % 2.6) / 2.6;
  gl.style.left = (-45 + p * 150).toFixed(1) + '%';
  gl.style.opacity = (p < 0.12 ? p / 0.12 : (p > 0.85 ? (1 - p) / 0.15 : 1)).toFixed(3);
},
  },
  "trial_3d": {
    hold: 1.6,
    note: "3D 翻转卡片：源：revideo-three（3D 场景，转 CSS 3D 等价实现）。白卡 rotateY 翻转入场，信息卡对比场景用",
    apply: function (scene, seg, lt, t) {
  var card = scene.querySelector(':scope > .trialFlip');
  if (!card) {
    card = document.createElement('div');
    card.className = 'trialFlip';
    card.style.cssText = 'position:absolute;left:50%;top:24%;'
      + 'min-width:46%;max-width:78%;padding:3.4% 4%;background:rgba(255,255,255,.96);'
      + 'border-radius:18px;box-shadow:0 24px 70px rgba(0,0,0,.38);'
      + 'font-size:4.6vh;font-weight:800;color:#111;text-align:center;';
    card.textContent = seg.headline || seg.text || '';
    scene.appendChild(card);
  }
  var p = Math.min(1, lt / 0.8);
  var e = 1 - Math.pow(1 - p, 3);
  card.style.opacity = e.toFixed(3);
  card.style.transform = 'translateX(-50%) perspective(900px) rotateY(' + ((1 - e) * -78).toFixed(2) + 'deg) translateY(' + ((1 - e) * 26).toFixed(1) + 'px)';
},
  },
  "trial_20261127_023046_2": {
    hold: 2.6,
    note: "曲线描线动画：源：manim-lib（数学动画，SVG 描线等价实现）。坐标轴+增长曲线逐步画出，笔尖圆点跟随，数据增长叙事用",
    apply: function (scene, seg, lt, t) {
  var svg = scene.querySelector(':scope > .trialDraw');
  if (!svg) {
    svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    svg.setAttribute('class', 'trialDraw');
    svg.setAttribute('viewBox', '0 0 1000 400');
    svg.style.cssText = 'position:absolute;left:6%;right:6%;top:30%;height:42%;overflow:visible;';
    var path = document.createElementNS('http://www.w3.org/2000/svg', 'path');
    path.setAttribute('d', 'M 60 340 L 60 60 M 60 340 L 940 340 M 60 340 C 260 320 420 180 560 150 S 880 120 940 90');
    path.setAttribute('fill', 'none');
    path.setAttribute('stroke-width', '7');
    path.setAttribute('stroke-linecap', 'round');
    path.setAttribute('pathLength', '100');
    path.style.stroke = 'var(--acc,#e04d24)';
    path.style.strokeDasharray = '100';
    svg.appendChild(path);
    var dot = document.createElementNS('http://www.w3.org/2000/svg', 'circle');
    dot.setAttribute('r', '12');
    dot.setAttribute('fill', '#ffffff');
    dot.setAttribute('stroke-width', '6');
    dot.style.stroke = 'var(--acc,#e04d24)';
    svg.appendChild(dot);
    scene.appendChild(svg);
  }
  var path = svg.querySelector('path'), dot = svg.querySelector('circle');
  var p = Math.min(1, Math.max(0, lt / 2.2));
  var e = 1 - Math.pow(1 - p, 2);
  path.style.strokeDashoffset = (100 - e * 100).toFixed(2);
  try {
    var L = path.getTotalLength();
    var pt = path.getPointAtLength(e * L * 0.75);
    dot.setAttribute('cx', pt.x);
    dot.setAttribute('cy', pt.y);
    dot.style.opacity = (p > 0.02 && p < 0.995) ? '1' : '0';
  } catch (err) {}
},
  },
  "trial_20261127_023046_3": {
    hold: 2.4,
    note: "低音脉冲光晕：源：remotion-music-viz BassOverlay（低音叠层）。底部径向光晕随节拍外扩消散，强调/重音时刻用",
    apply: function (scene, seg, lt, t) {
  var ring = scene.querySelector(':scope > .trialPulse');
  if (!ring) {
    ring = document.createElement('div');
    ring.className = 'trialPulse';
    ring.style.cssText = 'position:absolute;left:50%;bottom:8%;width:30vh;height:30vh;'
      + 'margin-left:-15vh;border-radius:50%;pointer-events:none;'
      + 'background:radial-gradient(circle,rgba(224,77,36,.28) 0%,rgba(224,77,36,0) 62%);';
    scene.appendChild(ring);
  }
  var ph = (lt % 1.2) / 1.2;
  ring.style.transform = 'scale(' + (0.6 + ph * 1.15).toFixed(3) + ')';
  ring.style.opacity = (0.75 * (1 - ph)).toFixed(3);
},
  },
  "trial_20261127_082350": {
    hold: 6.0,
    note: "动态粒子金格背景：深底科技感动态背景：缓慢漂移的蓝青粒子+近距连线、淡金色蜂窝网格、两团缓慢游移的蓝/金辉光。学自小丹科技粒子底+深底金格蜂窝底。全片铺底层，纯代码逐帧驱动、无随机。",
    apply: function apply(scene, seg, lt, t){
  var W=1920,H=1080;
  var cv=scene.querySelector('[data-pbg]');
  if(!cv){
    cv=document.createElement('canvas');
    cv.setAttribute('data-pbg','1');
    cv.width=W; cv.height=H;
    cv.style.cssText='position:absolute;left:0;top:0;width:100%;height:100%;z-index:0;pointer-events:none;';
    scene.appendChild(cv);
  }
  var ctx=cv.getContext('2d');
  var g=ctx.createLinearGradient(0,0,W,H);
  g.addColorStop(0,'#070b16');g.addColorStop(0.55,'#0b1226');g.addColorStop(1,'#0a0f20');
  ctx.fillStyle=g;ctx.fillRect(0,0,W,H);
  // drifting glow blobs
  var blobs=[['#1d4ed8',0.22,0.30,0.9],['#0e7490',0.75,0.62,0.7],['#b8860b',0.82,0.22,0.5]];
  for(var b=0;b<blobs.length;b++){
    var bd=blobs[b],bx=(bd[1]+Math.sin(t*0.05+b*2.1)*0.06)*W, by=(bd[2]+Math.cos(t*0.04+b*1.7)*0.05)*H;
    var rg=ctx.createRadialGradient(bx,by,0,bx,by,560);
    rg.addColorStop(0,bd[0]);rg.addColorStop(1,'rgba(0,0,0,0)');
    ctx.globalAlpha=bd[3]*0.16;ctx.fillStyle=rg;ctx.fillRect(0,0,W,H);
  }
  ctx.globalAlpha=1;
  // faint honeycomb
  function hex(cx,cy,r){ctx.beginPath();for(var k=0;k<6;k++){var a=Math.PI/3*k+Math.PI/6;var px=cx+r*Math.cos(a),py=cy+r*Math.sin(a);if(k===0)ctx.moveTo(px,py);else ctx.lineTo(px,py);}ctx.closePath();ctx.stroke();}
  ctx.strokeStyle='rgba(245,197,66,0.055)';ctx.lineWidth=1;
  var hr=46,hw=Math.sqrt(3)*hr;
  var off=(t*4)%hw;
  for(var row=-1;row<H/(hr*1.5)+2;row++){
    for(var col=-1;col<W/hw+2;col++){
      var hx=col*hw+(row%2?hw/2:0)-off;
      var hy=row*hr*1.5;
      hex(hx,hy,hr);
    }
  }
  // particles
  var N=64,ps=[];
  for(var i=0;i<N;i++){
    var sd=i*127.13;
    var bx2=((Math.sin(sd)*0.5+0.5)*W + t*(8+(i%5)*4))%W;
    var by2=((Math.cos(sd*1.7)*0.5+0.5)*H + Math.sin(t*0.3+i)*14+H)%H;
    var gold=(i%9===0);
    ps.push({x:bx2,y:by2,g:gold});
  }
  for(var i2=0;i2<N;i2++){
    for(var j=i2+1;j<N;j++){
      var dx=ps[i2].x-ps[j].x,dy=ps[i2].y-ps[j].y,d2=dx*dx+dy*dy;
      if(d2<150*150){
        var al=(1-Math.sqrt(d2)/150)*0.16;
        ctx.strokeStyle='rgba(96,185,255,'+al.toFixed(3)+')';ctx.lineWidth=1;
        ctx.beginPath();ctx.moveTo(ps[i2].x,ps[i2].y);ctx.lineTo(ps[j].x,ps[j].y);ctx.stroke();
      }
    }
  }
  for(var p=0;p<N;p++){
    var pt=ps[p],tw=0.5+0.5*Math.sin(t*1.5+p);
    ctx.beginPath();ctx.arc(pt.x,pt.y,pt.g?2.4:1.7,0,7);
    ctx.fillStyle=pt.g?('rgba(245,197,66,'+(0.5+0.4*tw)+')'):('rgba(120,200,255,'+(0.45+0.4*tw)+')');
    ctx.fill();
  }
},
  },
  "trial_20261127_082419": {
    hold: 6.0,
    note: "音频波形频谱：中下部一排随音频节奏跳动的圆角频谱柱（蓝→金渐变，从左到右有\"播放进度\"高亮扫过），中线金色基线。学自代码生猛花园音频波形图，用于口播/语音/AI识别语境。纯代码逐帧、无随机。",
    apply: function apply(scene, seg, lt, t){
  var W=1920,H=1080,cv=scene.querySelector('[data-wave]');
  if(!cv){
    cv=document.createElement('canvas');cv.setAttribute('data-wave','1');cv.width=W;cv.height=H;
    cv.style.cssText='position:absolute;left:0;top:0;width:100%;height:100%;z-index:2;pointer-events:none;';
    scene.appendChild(cv);
  }
  var ctx=cv.getContext('2d');ctx.clearRect(0,0,W,H);
  var baseY=H*0.62,bars=72,gap=10,bw=(W*0.7-(bars-1)*gap)/bars,x0=W*0.15;
  for(var i=0;i<bars;i++){
    var env=Math.sin((i/bars)*Math.PI);
    var v=0.35+0.65*Math.abs(Math.sin(t*3.2+i*0.55)*Math.sin(t*1.7+i*0.23));
    var bh=Math.max(6,env*v*230);
    var x=x0+i*(bw+gap);
    var grd=ctx.createLinearGradient(0,baseY-bh,0,baseY+bh);
    var hot=i/bars<((t*0.25)%1);
    grd.addColorStop(0,hot?'#f5c542':'#38bdf8');grd.addColorStop(1,'#1d4ed8');
    ctx.fillStyle=grd;
    var r=bw/2;
    ctx.beginPath();
    ctx.moveTo(x+r,baseY-bh);ctx.arcTo(x+bw,baseY-bh,x+bw,baseY-bh+r,r);ctx.lineTo(x+bw,baseY+bh-r);
    ctx.arcTo(x+bw,baseY+bh,x+r,baseY+bh,r);ctx.arcTo(x,baseY+bh,x,baseY+bh-r,r);ctx.lineTo(x,baseY-bh+r);
    ctx.arcTo(x,baseY-bh,x+r,baseY-bh,r);ctx.closePath();ctx.fill();
  }
  ctx.strokeStyle='rgba(245,197,66,0.5)';ctx.lineWidth=2;
  ctx.beginPath();ctx.moveTo(x0,baseY);ctx.lineTo(x0+bars*(bw+gap),baseY);ctx.stroke();
},
  },
  "trial_terminal_window": {
    hold: 2.6,
    note: "terminal_window：仿终端窗口：红黄绿窗控+标题栏，口播文字按行逐条浮现（等宽字）。终端代码窗",
    apply: function (scene, seg, lt, t) {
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
},
  },
  "trial_ring_stat": {
    hold: 1.7,
    note: "ring_stat：SVG 圆环从0长到文案里的百分比，中心大数字滚动，适合数据佐证。圆环数据",
    apply: function (scene, seg, lt, t) {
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
},
  },
  "trial_stepnodechain": {
    hold: 2.4,
    note: "stepNodeChain：横向串联多步骤工具，清晰展示工作流顺序（来源：规格卡 pt_02_awangjiaer_5skills_stepNodeChain 按需转换）",
    apply: function apply(scene, seg, lt, t) {
  const params = {
    nodeCount: 5,
    accentColor: '#E6392B',
    nodeBgColor: '#1F293B',
    lineWidth: 3
  };
  const DUR = 2.4;

  // 幂等容器
  let root = scene.querySelector('.stepNodeChain');
  if (!root) {
    root = document.createElement('div');
    root.className = 'stepNodeChain';
    root.style.cssText = 'position:absolute;inset:0;display:flex;align-items:center;justify-content:center;';
    scene.appendChild(root);
  }

  let wrap = root.querySelector('.snc-wrap');
  if (!wrap) {
    wrap = document.createElement('div');
    wrap.className = 'snc-wrap';
    wrap.style.cssText = 'position:relative;display:flex;align-items:center;justify-content:space-between;width:86%;max-width:900px;';
    root.appendChild(wrap);
  }

  const n = Math.max(2, Math.floor(params.nodeCount));
  const accent = params.accentColor;
  const nodeBg = params.nodeBgColor;
  const lw = params.lineWidth;

  // 进度
  const p = Math.min(1, Math.max(0, lt / DUR));
  const ease = 1 - Math.pow(1 - p, 3);

  // 节点尺寸
  const nodeSize = 64;
  const gap = 24;

  // 清理旧节点（数量变化时）
  const existing = wrap.querySelectorAll('.snc-node');
  if (existing.length !== n) {
    wrap.innerHTML = '';
  }

  // 连线层（SVG）
  let svg = wrap.querySelector('.snc-svg');
  if (!svg) {
    svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    svg.setAttribute('class', 'snc-svg');
    svg.style.cssText = 'position:absolute;left:0;top:50%;transform:translateY(-50%);pointer-events:none;overflow:visible;';
    wrap.appendChild(svg);
  }

  // 节点
  const nodes = [];
  for (let i = 0; i < n; i++) {
    let node = wrap.querySelector('.snc-node[data-i="' + i + '"]');
    if (!node) {
      node = document.createElement('div');
      node.className = 'snc-node';
      node.setAttribute('data-i', i);
      node.style.cssText = 'position:relative;z-index:2;border-radius:14px;display:flex;align-items:center;justify-content:center;font-family:system-ui,sans-serif;font-weight:600;color:#fff;box-sizing:border-box;';
      wrap.appendChild(node);
    }
    nodes.push(node);
  }

  // 布局宽度
  const totalW = n * nodeSize + (n - 1) * gap;
  wrap.style.width = totalW + 'px';
  wrap.style.maxWidth = 'none';

  // 节点入场：逐个弹出
  nodes.forEach((node, i) => {
    const start = i * 0.18;
    const local = Math.min(1, Math.max(0, (lt - start) / 0.6));
    const e = 1 - Math.pow(1 - local, 3);
    const scale = 0.6 + 0.4 * e;
    const opacity = e;
    node.style.width = nodeSize + 'px';
    node.style.height = nodeSize + 'px';
    node.style.background = nodeBg;
    node.style.border = '2px solid ' + (local > 0.9 ? accent : 'rgba(255,255,255,0.15)');
    node.style.boxShadow = local > 0.9 ? '0 0 18px ' + hexToRgba(accent, 0.35) : 'none';
    node.style.transform = 'scale(' + scale + ')';
    node.style.opacity = opacity;
    node.style.transition = 'none';
    node.textContent = String(i + 1);
    node.style.fontSize = '20px';
  });

  // 连线：SVG 直线，随进度绘制
  svg.setAttribute('width', totalW);
  svg.setAttribute('height', nodeSize);
  svg.style.width = totalW + 'px';
  svg.style.height = nodeSize + 'px';

  // 清空并重建路径（幂等）
  while (svg.firstChild) svg.removeChild(svg.firstChild);

  const cy = nodeSize / 2;
  for (let i = 0; i < n - 1; i++) {
    const x1 = i * (nodeSize + gap) + nodeSize;
    const x2 = (i + 1) * (nodeSize + gap);
    const segStart = 0.5 + i * 0.22;
    const segLocal = Math.min(1, Math.max(0, (lt - segStart) / 0.5));
    const segEase = 1 - Math.pow(1 - segLocal, 3);
    const xEnd = x1 + (x2 - x1) * segEase;

    // 底线（暗色）
    const base = document.createElementNS('http://www.w3.org/2000/svg', 'line');
    base.setAttribute('x1', x1);
    base.setAttribute('y1', cy);
    base.setAttribute('x2', x2);
    base.setAttribute('y2', cy);
    base.setAttribute('stroke', 'rgba(255,255,255,0.12)');
    base.setAttribute('stroke-width', lw);
    base.setAttribute('stroke-linecap', 'round');
    svg.appendChild(base);

    // 激活线
    if (segLocal > 0) {
      const line = document.createElementNS('http://www.w3.org/2000/svg', 'line');
      line.setAttribute('x1', x1);
      line.setAttribute('y1', cy);
      line.setAttribute('x2', xEnd);
      line.setAttribute('y2', cy);
      line.setAttribute('stroke', accent);
      line.setAttribute('stroke-width', lw);
      line.setAttribute('stroke-linecap', 'round');
      svg.appendChild(line);

      // 流动光点
      if (segLocal >= 1) {
        const dot = document.createElementNS('http://www.w3.org/2000/svg', 'circle');
        const flow = ((lt - segStart - 0.5) % 0.9) / 0.9;
        const fx = x1 + (x2 - x1) * Math.min(1, Math.max(0, flow));
        dot.setAttribute('cx', fx);
        dot.setAttribute('cy', cy);
        dot.setAttribute('r', lw + 1);
        dot.setAttribute('fill', accent);
        dot.setAttribute('opacity', 0.9);
        svg.appendChild(dot);
      }
    }
  }

  function hexToRgba(hex, a) {
    const h = hex.replace('#', '');
    const r = parseInt(h.substring(0, 2), 16);
    const g = parseInt(h.substring(2, 4), 16);
    const b = parseInt(h.substring(4, 6), 16);
    return 'rgba(' + r + ',' + g + ',' + b + ',' + a + ')';
  }
},
  },
  "trial_floatingcontentcard": {
    hold: 2.4,
    note: "floatingContentCard：承载截图、标题等内容，与背景形成层级（来源：规格卡 pt_02_awangjiaer_5skills_floatingContentCard 按需转换）",
    apply: function apply(scene, seg, lt, t) {
  const P = {
    borderRadius: 16,
    shadowBlur: 24,
    tiltDeg: -4,
    padding: 20
  };

  let card = scene.querySelector('.floatingContentCard');
  if (!card) {
    card = document.createElement('div');
    card.className = 'floatingContentCard';
    scene.appendChild(card);
  }

  const dur = 2.4;
  let p = lt / dur;
  if (p < 0) p = 0;
  if (p > 1) p = 1;
  const ease = 1 - Math.pow(1 - p, 3);

  const tilt = P.tiltDeg * (0.3 + 0.7 * ease);
  const lift = (1 - ease) * 40;
  const scale = 0.92 + 0.08 * ease;
  const opacity = Math.min(1, p * 1.6);

  card.style.position = 'absolute';
  card.style.left = '50%';
  card.style.top = '50%';
  card.style.width = 'min(72%, 520px)';
  card.style.boxSizing = 'border-box';
  card.style.padding = P.padding + 'px';
  card.style.background = '#ffffff';
  card.style.borderRadius = P.borderRadius + 'px';
  card.style.boxShadow = '0 ' + (P.shadowBlur * 0.5) + 'px ' + P.shadowBlur + 'px rgba(0,0,0,0.18), 0 2px 6px rgba(0,0,0,0.08)';
  card.style.transform = 'translate(-50%, calc(-50% + ' + lift + 'px)) rotate(' + tilt + 'deg) scale(' + scale + ')';
  card.style.opacity = String(opacity);
  card.style.willChange = 'transform, opacity';
  card.style.overflow = 'hidden';
  card.style.color = '#1a1a1a';
  card.style.fontFamily = 'system-ui, -apple-system, "Segoe UI", sans-serif';

  const headline = seg && (seg.headline || seg.title || seg.text) ? String(seg.headline || seg.title || seg.text) : '';
  const body = seg && seg.text && seg.headline ? String(seg.text) : '';

  let inner = card.querySelector('.fcc-inner');
  if (!inner) {
    inner = document.createElement('div');
    inner.className = 'fcc-inner';
    card.appendChild(inner);
  }

  let titleEl = inner.querySelector('.fcc-title');
  if (!titleEl) {
    titleEl = document.createElement('div');
    titleEl.className = 'fcc-title';
    inner.appendChild(titleEl);
  }
  titleEl.textContent = headline;
  titleEl.style.fontSize = '20px';
  titleEl.style.fontWeight = '600';
  titleEl.style.lineHeight = '1.3';
  titleEl.style.marginBottom = body ? '10px' : '0';
  titleEl.style.opacity = String(Math.min(1, Math.max(0, (p - 0.15) / 0.5)));

  let bodyEl = inner.querySelector('.fcc-body');
  if (!bodyEl) {
    bodyEl = document.createElement('div');
    bodyEl.className = 'fcc-body';
    inner.appendChild(bodyEl);
  }
  bodyEl.textContent = body;
  bodyEl.style.fontSize = '14px';
  bodyEl.style.lineHeight = '1.6';
  bodyEl.style.color = '#555';
  bodyEl.style.opacity = String(Math.min(1, Math.max(0, (p - 0.35) / 0.5)));
  bodyEl.style.display = body ? 'block' : 'none';

  let shot = inner.querySelector('.fcc-shot');
  if (!shot) {
    shot = document.createElement('div');
    shot.className = 'fcc-shot';
    inner.appendChild(shot);
  }
  shot.style.height = '120px';
  shot.style.borderRadius = Math.max(4, P.borderRadius - 6) + 'px';
  shot.style.background = 'linear-gradient(135deg, #eef1f6 0%, #dfe4ec 100%)';
  shot.style.marginBottom = (headline || body) ? '14px' : '0';
  shot.style.opacity = String(Math.min(1, Math.max(0, (p - 0.05) / 0.5)));
  shot.style.transform = 'translateY(' + ((1 - Math.min(1, Math.max(0, (p - 0.05) / 0.5))) * 12) + 'px)';
},
  },
  "trial_redstickertag": {
    hold: 2.4,
    note: "redStickerTag：高饱和红块标注当前步骤/核心关键词（来源：规格卡 pt_02_awangjiaer_5skills_redStickerTag 按需转换）",
    apply: function apply(scene, seg, lt, t) {
  const params = {
    labelText: seg.text || seg.headline || seg.role || '',
    bgColor: '#E6392B',
    borderRadius: 12,
    tiltDeg: -3
  };

  const DUR = 2.4;
  const p = Math.min(1, Math.max(0, lt / DUR));

  // 缓动
  const easeOutBack = (x) => {
    const c1 = 1.70158, c3 = c1 + 1;
    return 1 + c3 * Math.pow(x - 1, 3) + c1 * Math.pow(x - 1, 2);
  };
  const easeOutCubic = (x) => 1 - Math.pow(1 - x, 3);

  // 幂等自建容器
  let root = scene.querySelector('.redStickerTag-root');
  if (!root) {
    root = document.createElement('div');
    root.className = 'redStickerTag-root';
    root.style.position = 'absolute';
    root.style.left = '0';
    root.style.top = '0';
    root.style.pointerEvents = 'none';
    root.style.willChange = 'transform, opacity';
    scene.appendChild(root);
  }

  // 贴纸本体
  let sticker = root.querySelector('.redStickerTag-sticker');
  if (!sticker) {
    sticker = document.createElement('div');
    sticker.className = 'redStickerTag-sticker';
    sticker.style.position = 'absolute';
    sticker.style.display = 'inline-flex';
    sticker.style.alignItems = 'center';
    sticker.style.justifyContent = 'center';
    sticker.style.padding = '10px 18px';
    sticker.style.whiteSpace = 'nowrap';
    sticker.style.fontFamily = 'system-ui, -apple-system, "Segoe UI", sans-serif';
    sticker.style.fontWeight = '700';
    sticker.style.fontSize = '20px';
    sticker.style.lineHeight = '1.2';
    sticker.style.color = '#FFFFFF';
    sticker.style.border = '2px solid #FFFFFF';
    sticker.style.boxSizing = 'border-box';
    sticker.style.transformOrigin = '50% 50%';
    sticker.style.willChange = 'transform, opacity, box-shadow';
    root.appendChild(sticker);
  }

  // 文字
  let textEl = sticker.querySelector('.redStickerTag-text');
  if (!textEl) {
    textEl = document.createElement('span');
    textEl.className = 'redStickerTag-text';
    textEl.style.display = 'block';
    sticker.appendChild(textEl);
  }
  if (textEl.textContent !== params.labelText) {
    textEl.textContent = params.labelText;
  }

  // 样式
  sticker.style.background = params.bgColor;
  sticker.style.borderRadius = params.borderRadius + 'px';

  // 入场动效：0~0.6s 缩放弹出 + 旋转归位；0.6~1.2s 轻微回弹；之后稳定
  const popP = Math.min(1, lt / 0.6);
  const settleP = Math.min(1, Math.max(0, (lt - 0.6) / 0.6));

  const scaleIn = easeOutBack(popP);
  const scale = 0.6 + 0.4 * scaleIn;

  // 倾斜：从 tiltDeg*2 收敛到 tiltDeg
  const tiltFrom = params.tiltDeg * 2.2;
  const tiltTo = params.tiltDeg;
  const tilt = tiltFrom + (tiltTo - tiltFrom) * easeOutCubic(popP);

  // 轻微回弹抖动（确定性正弦，非随机）
  const wobble = settleP < 1 ? Math.sin(settleP * Math.PI * 2) * 1.2 * (1 - settleP) : 0;

  // 透明度
  const opacity = Math.min(1, lt / 0.25);

  // 软投影（不干胶效果）
  const shadowBlur = 10 + 6 * easeOutCubic(popP);
  const shadowY = 4 + 2 * easeOutCubic(popP);
  const shadowAlpha = 0.28 * easeOutCubic(popP);

  sticker.style.opacity = String(opacity);
  sticker.style.transform = `rotate(${tilt + wobble}deg) scale(${scale})`;
  sticker.style.boxShadow = `0 ${shadowY}px ${shadowBlur}px rgba(0,0,0,${shadowAlpha}), 0 1px 2px rgba(0,0,0,${shadowAlpha * 0.6})`;

  // 定位：居中偏上
  const sceneW = scene.clientWidth || 0;
  const sceneH = scene.clientHeight || 0;
  const stickerW = sticker.offsetWidth || 0;
  const stickerH = sticker.offsetHeight || 0;
  const left = Math.max(0, (sceneW - stickerW) / 2);
  const top = Math.max(0, (sceneH - stickerH) / 2 - sceneH * 0.05);
  sticker.style.left = left + 'px';
  sticker.style.top = top + 'px';
},
  },
  "trial_dotgridbackground": {
    hold: 2.4,
    note: "dotGridBackground：做低干扰有细节的浅灰教程页面背景（来源：规格卡 pt_02_awangjiaer_5skills_dotGridBackground 按需转换）",
    apply: function apply(scene, seg, lt, t) {
  const P = {
    bgColor: '#EEF1F3',
    dotColor: '#D9DDE1',
    dotSize: 2,
    dotGap: 22
  };
  const DUR = 2.4;

  // 幂等自建容器
  let root = scene.querySelector('.dotGridBackground');
  if (!root) {
    root = document.createElement('div');
    root.className = 'dotGridBackground';
    root.style.position = 'absolute';
    root.style.inset = '0';
    root.style.pointerEvents = 'none';
    root.style.overflow = 'hidden';
    scene.appendChild(root);
  }

  // 进度（0→1，2.4s 内完成）
  const p = Math.min(1, Math.max(0, lt / DUR));
  const ease = 1 - Math.pow(1 - p, 3);

  // 点阵尺寸随进度轻微放大（入场感）
  const size = P.dotSize * (0.6 + 0.4 * ease);
  const gap = P.dotGap;

  // 用 radial-gradient 平铺生成点阵
  const dotLayer =
    `radial-gradient(circle at center, ${P.dotColor} ${size / 2}px, transparent ${size / 2 + 0.5}px)`;

  root.style.backgroundColor = P.bgColor;
  root.style.backgroundImage = dotLayer;
  root.style.backgroundSize = `${gap}px ${gap}px`;
  root.style.backgroundPosition = '0 0';
  root.style.opacity = String(0.4 + 0.6 * ease);

  // 轻微视差漂移（确定性，基于 t）
  const drift = Math.sin(t * 0.4) * 2;
  root.style.backgroundPosition = `${drift}px ${drift}px`;
},
  },
  "trial_chaptertabs": {
    hold: 2.4,
    note: "chapterTabs：标示当前章节，并用激活色统一整段视觉主题。（来源：规格卡 pt_03_chenchaoge_longvideo_chapterTabs 按需转换）",
    apply: function apply(scene, seg, lt, t) {
  const DUR = 2.4;
  const p = Math.max(0, Math.min(1, lt / DUR));
  const ease = 1 - Math.pow(1 - p, 3);

  const labels = (seg.tabs || seg.tabLabels || "01 成本,02 成果,03 执行,04 工具")
    .split(",").map(s => s.trim()).filter(Boolean);
  const activeIndex = typeof seg.activeIndex === "number" ? seg.activeIndex : 0;
  const accent = seg.accentColor || "#d98233";
  const showIndicator = seg.showIndicator !== false;

  let root = scene.querySelector(".chapterTabs-root");
  if (!root) {
    root = document.createElement("div");
    root.className = "chapterTabs-root";
    root.style.cssText = "display:flex;align-items:center;gap:10px;flex-wrap:wrap;padding:8px 0;font-family:inherit;";
    scene.appendChild(root);
  }

  // 幂等重建标签
  const existing = root.querySelectorAll(".chapterTabs-tab");
  if (existing.length !== labels.length) {
    root.innerHTML = "";
    labels.forEach((label, i) => {
      const tab = document.createElement("div");
      tab.className = "chapterTabs-tab";
      tab.dataset.idx = String(i);
      const txt = document.createElement("span");
      txt.className = "chapterTabs-label";
      txt.textContent = label;
      tab.appendChild(txt);
      const bar = document.createElement("div");
      bar.className = "chapterTabs-bar";
      tab.appendChild(bar);
      root.appendChild(tab);
    });
  }

  const tabs = root.querySelectorAll(".chapterTabs-tab");
  tabs.forEach((tab, i) => {
    const isActive = i === activeIndex;
    const delay = i * 0.08;
    const localP = Math.max(0, Math.min(1, (lt - delay) / (DUR - 0.4)));
    const localEase = 1 - Math.pow(1 - localP, 3);

    tab.style.display = "inline-flex";
    tab.style.flexDirection = "column";
    tab.style.alignItems = "center";
    tab.style.padding = "6px 14px";
    tab.style.borderRadius = "999px";
    tab.style.fontSize = "13px";
    tab.style.lineHeight = "1.2";
    tab.style.whiteSpace = "nowrap";
    tab.style.transition = "none";
    tab.style.opacity = String(localEase);
    tab.style.transform = "translateY(" + (8 * (1 - localEase)) + "px)";

    if (isActive) {
      tab.style.background = accent;
      tab.style.color = "#fff";
      tab.style.boxShadow = "0 2px 8px " + hexToRgba(accent, 0.35 * localEase);
    } else {
      tab.style.background = "rgba(0,0,0,0.04)";
      tab.style.color = "rgba(0,0,0,0.55)";
      tab.style.boxShadow = "none";
    }

    const bar = tab.querySelector(".chapterTabs-bar");
    if (bar) {
      if (isActive && showIndicator) {
        const bp = Math.max(0, Math.min(1, (lt - 0.3) / (DUR - 0.6)));
        const be = 1 - Math.pow(1 - bp, 3);
        bar.style.display = "block";
        bar.style.height = "3px";
        bar.style.marginTop = "4px";
        bar.style.borderRadius = "2px";
        bar.style.background = "#fff";
        bar.style.width = (18 * be) + "px";
        bar.style.opacity = String(be);
      } else {
        bar.style.display = "none";
      }
    }
  });

  function hexToRgba(hex, a) {
    let h = hex.replace("#", "");
    if (h.length === 3) h = h.split("").map(c => c + c).join("");
    const r = parseInt(h.slice(0, 2), 16);
    const g = parseInt(h.slice(2, 4), 16);
    const b = parseInt(h.slice(4, 6), 16);
    return "rgba(" + r + "," + g + "," + b + "," + a + ")";
  }
},
  },
  "trial_themedbackground": {
    hold: 2.4,
    note: "themedBackground：用章节色光晕和细微点阵建立统一深色科技底。（来源：规格卡 pt_03_chenchaoge_longvideo_themedBackground 按需转换）",
    apply: function apply(scene, seg, lt, t) {
  const P = {
    accentColor: '#2fe6c1',
    glowPositionX: '50%',
    glowPositionY: '20%',
    showDotGrid: true
  };

  // 幂等自建根节点
  let root = scene.querySelector('[data-themed-bg]');
  if (!root) {
    root = document.createElement('div');
    root.setAttribute('data-themed-bg', '1');
    root.style.position = 'absolute';
    root.style.inset = '0';
    root.style.overflow = 'hidden';
    root.style.pointerEvents = 'none';
    root.style.zIndex = '0';

    const glow = document.createElement('div');
    glow.setAttribute('data-glow', '1');
    glow.style.position = 'absolute';
    glow.style.inset = '0';
    glow.style.willChange = 'opacity, transform';

    const dots = document.createElement('div');
    dots.setAttribute('data-dots', '1');
    dots.style.position = 'absolute';
    dots.style.inset = '0';
    dots.style.willChange = 'opacity';

    root.appendChild(glow);
    root.appendChild(dots);
    scene.appendChild(root);
  }

  const glow = root.querySelector('[data-glow]');
  const dots = root.querySelector('[data-dots]');

  // 入场进度 0..1，约 2.4s
  const dur = 2.4;
  const p = Math.max(0, Math.min(1, lt / dur));
  const ease = 1 - Math.pow(1 - p, 3);

  // 深色底
  root.style.background = '#05070a';

  // 主光晕：多层 radial-gradient
  const c = P.accentColor;
  const gx = P.glowPositionX;
  const gy = P.glowPositionY;
  const glowOpacity = 0.55 * ease;
  const glowScale = 0.85 + 0.15 * ease;
  glow.style.background =
    'radial-gradient(60% 55% at ' + gx + ' ' + gy + ', ' +
      'rgba(47,230,193,0.00) 0%, ' +
      'rgba(47,230,193,0.00) 0%, ' +
      'rgba(47,230,193,0.00) 0%)';
  // 用 accentColor 构造带透明度的色标
  const hexToRgb = (hex) => {
    const h = hex.replace('#', '');
    const n = h.length === 3
      ? h.split('').map(x => x + x).join('')
      : h;
    return {
      r: parseInt(n.slice(0, 2), 16),
      g: parseInt(n.slice(2, 4), 16),
      b: parseInt(n.slice(4, 6), 16)
    };
  };
  const rgb = hexToRgb(c);
  const rgba = (a) => 'rgba(' + rgb.r + ',' + rgb.g + ',' + rgb.b + ',' + a + ')';

  glow.style.background =
    'radial-gradient(55% 50% at ' + gx + ' ' + gy + ', ' + rgba(0.28) + ' 0%, ' + rgba(0.10) + ' 35%, ' + rgba(0.0) + ' 70%),' +
    'radial-gradient(40% 35% at ' + gx + ' ' + gy + ', ' + rgba(0.18) + ' 0%, ' + rgba(0.0) + ' 60%),' +
    'radial-gradient(80% 70% at 50% 100%, rgba(10,20,30,0.6) 0%, rgba(5,7,10,0.0) 60%)';
  glow.style.opacity = String(glowOpacity);
  glow.style.transform = 'scale(' + glowScale + ')';
  glow.style.transformOrigin = gx + ' ' + gy;

  // 点阵纹理
  if (P.showDotGrid) {
    dots.style.display = 'block';
    const dotOpacity = 0.35 * ease;
    dots.style.backgroundImage =
      'radial-gradient(circle, rgba(255,255,255,0.55) 1px, rgba(255,255,255,0) 1px)';
    dots.style.backgroundSize = '18px 18px';
    dots.style.backgroundRepeat = 'repeat';
    dots.style.opacity = String(dotOpacity);
    dots.style.maskImage =
      'radial-gradient(70% 60% at ' + gx + ' ' + gy + ', rgba(0,0,0,1) 0%, rgba(0,0,0,0.6) 50%, rgba(0,0,0,0) 100%)';
    dots.style.webkitMaskImage = dots.style.maskImage;
  } else {
    dots.style.display = 'none';
  }
},
  },
  "trial_glasspanel": {
    hold: 2.4,
    note: "glassPanel：承载代码、图表、对话等模块，并与深色背景分离。（来源：规格卡 pt_03_chenchaoge_longvideo_glassPanel 按需转换）",
    apply: function apply(scene, seg, lt, t) {
  const ACCENT = '#2fe6c1';
  const RADIUS = 18;
  const PADDING = 28;
  const DUR = 2.4;

  // 幂等自建容器
  let card = scene.querySelector('.glassPanel');
  if (!card) {
    card = document.createElement('div');
    card.className = 'glassPanel';
    card.style.position = 'absolute';
    card.style.left = '50%';
    card.style.top = '50%';
    card.style.transform = 'translate(-50%, -50%)';
    card.style.boxSizing = 'border-box';
    card.style.overflow = 'hidden';
    card.style.willChange = 'opacity, transform, filter';
    scene.appendChild(card);

    const inner = document.createElement('div');
    inner.className = 'glassPanel-inner';
    inner.style.position = 'relative';
    inner.style.zIndex = '2';
    card.appendChild(inner);

    const glow = document.createElement('div');
    glow.className = 'glassPanel-glow';
    glow.style.position = 'absolute';
    glow.style.inset = '0';
    glow.style.pointerEvents = 'none';
    glow.style.zIndex = '1';
    card.appendChild(glow);
  }

  const inner = card.querySelector('.glassPanel-inner');
  const glow = card.querySelector('.glassPanel-glow');

  // 进度
  const p = Math.max(0, Math.min(1, lt / DUR));
  const ease = 1 - Math.pow(1 - p, 3); // easeOutCubic
  const easeBack = p < 1 ? (1 - Math.pow(1 - p, 4)) : 1;

  // 入场：透明度 + 轻微上浮 + 缩放 + 模糊
  const opacity = Math.min(1, p * 1.6);
  const translateY = (1 - ease) * 18;
  const scale = 0.96 + ease * 0.04;
  const blur = (1 - ease) * 6;

  // 描边亮色随进度渐显
  const borderAlpha = 0.15 + ease * 0.55;
  const glowAlpha = 0.08 + ease * 0.22;

  // 卡片样式
  card.style.width = 'min(560px, 82%)';
  card.style.minHeight = '180px';
  card.style.borderRadius = RADIUS + 'px';
  card.style.padding = PADDING + 'px';
  card.style.background = 'rgba(16, 22, 28, 0.62)';
  card.style.backdropFilter = 'blur(14px) saturate(140%)';
  card.style.webkitBackdropFilter = 'blur(14px) saturate(140%)';
  card.style.border = '1px solid rgba(47, 230, 193, ' + borderAlpha.toFixed(3) + ')';
  card.style.boxShadow =
    '0 18px 48px rgba(0,0,0,0.55), ' +
    '0 0 0 1px rgba(255,255,255,0.04) inset, ' +
    '0 0 ' + (24 + ease * 20) + 'px rgba(47,230,193,' + glowAlpha.toFixed(3) + ')';
  card.style.opacity = opacity.toFixed(3);
  card.style.transform =
    'translate(-50%, -50%) translateY(' + translateY.toFixed(2) + 'px) scale(' + scale.toFixed(3) + ')';
  card.style.filter = blur > 0.05 ? 'blur(' + blur.toFixed(2) + 'px)' : 'none';

  // 内部光晕
  glow.style.background =
    'radial-gradient(120% 80% at 50% 0%, rgba(47,230,193,' + (0.10 * ease).toFixed(3) + ') 0%, rgba(47,230,193,0) 60%)';

  // 内容：标题 + 正文（只取段数据）
  const title = (seg && (seg.headline || seg.title)) || '';
  const body = (seg && (seg.text || seg.body)) || '';

  let titleEl = inner.querySelector('.glassPanel-title');
  if (title) {
    if (!titleEl) {
      titleEl = document.createElement('div');
      titleEl.className = 'glassPanel-title';
      titleEl.style.display = 'flex';
      titleEl.style.alignItems = 'center';
      titleEl.style.gap = '10px';
      titleEl.style.marginBottom = '14px';
      titleEl.style.fontFamily = 'system-ui, -apple-system, "Segoe UI", sans-serif';
      titleEl.style.fontSize = '15px';
      titleEl.style.fontWeight = '600';
      titleEl.style.letterSpacing = '0.02em';
      titleEl.style.color = '#e8f6f2';
      inner.insertBefore(titleEl, inner.firstChild);

      const dot = document.createElement('span');
      dot.className = 'glassPanel-dot';
      dot.style.display = 'inline-block';
      dot.style.width = '8px';
      dot.style.height = '8px';
      dot.style.borderRadius = '50%';
      dot.style.background = ACCENT;
      dot.style.boxShadow = '0 0 10px ' + ACCENT;
      titleEl.appendChild(dot);

      const label = document.createElement('span');
      label.className = 'glassPanel-label';
      titleEl.appendChild(label);
    }
    const label = titleEl.querySelector('.glassPanel-label');
    label.textContent = title;
    // 标题随进度轻微上移淡入
    const tp = Math.min(1, Math.max(0, (lt - 0.15) / 1.2));
    titleEl.style.opacity = tp.toFixed(3);
    titleEl.style.transform = 'translateY(' + ((1 - tp) * 6).toFixed(2) + 'px)';
  } else if (titleEl) {
    titleEl.remove();
  }

  let bodyEl = inner.querySelector('.glassPanel-body');
  if (body) {
    if (!bodyEl) {
      bodyEl = document.createElement('div');
      bodyEl.className = 'glassPanel-body';
      bodyEl.style.fontFamily = 'system-ui, -apple-system, "Segoe UI", sans-serif';
      bodyEl.style.fontSize = '14px';
      bodyEl.style.lineHeight = '1.6';
      bodyEl.style.color = 'rgba(220, 236, 232, 0.82)';
      bodyEl.style.whiteSpace = 'pre-wrap';
      inner.appendChild(bodyEl);
    }
    bodyEl.textContent = body;
    const bp = Math.min(1, Math.max(0, (lt - 0.3) / 1.4));
    bodyEl.style.opacity = bp.toFixed(3);
    bodyEl.style.transform = 'translateY(' + ((1 - bp) * 8).toFixed(2) + 'px)';
  } else if (bodyEl) {
    bodyEl.remove();
  }

  // 底部强调线（随进度展开）
  let line = inner.querySelector('.glassPanel-line');
  if (!line) {
    line = document.createElement('div');
    line.className = 'glassPanel-line';
    line.style.position = 'absolute';
    line.style.left = PADDING + 'px';
    line.style.right = PADDING + 'px';
    line.style.bottom = '0';
    line.style.height = '1px';
    line.style.background = 'linear-gradient(90deg, transparent, ' + ACCENT + ', transparent)';
    line.style.opacity = '0.5';
    inner.appendChild(line);
  }
  const lp = Math.min(1, Math.max(0, (lt - 0.5) / 1.4));
  line.style.transform = 'scaleX(' + lp.toFixed(3) + ')';
  line.style.transformOrigin = 'center';
  line.style.opacity = (0.5 * lp).toFixed(3);
},
  },
  "trial_accentmetricwidget": {
    hold: 2.4,
    note: "accentMetricWidget：通过发光高对比图形突出权重、难度或概率差异。（来源：规格卡 pt_03_chenchaoge_longvideo_accentMetricWidget 按需转换）",
    apply: function apply(scene, seg, lt, t) {
  const NS = 'http://www.w3.org/2000/svg';
  const DUR = 2.4;
  const p = Math.min(1, Math.max(0, lt / DUR));
  const ease = 1 - Math.pow(1 - p, 3);

  const accent = '#2fe6c1';
  const itemsStr = '点赞,评论,长视频,收藏';
  const names = itemsStr.split(',').map(s => s.trim()).filter(Boolean);
  const widgetType = 'slider';
  const animate = true;

  // 确定性数值（不随机）
  const values = names.map((_, i) => {
    const base = [0.85, 0.55, 0.72, 0.4, 0.62, 0.9, 0.35, 0.5];
    return base[i % base.length];
  });

  // 幂等容器
  let root = scene.querySelector('[data-accent-metric]');
  if (!root) {
    root = document.createElement('div');
    root.setAttribute('data-accent-metric', '1');
    root.style.position = 'absolute';
    root.style.inset = '0';
    root.style.display = 'flex';
    root.style.alignItems = 'center';
    root.style.justifyContent = 'center';
    root.style.pointerEvents = 'none';
    scene.appendChild(root);
  }

  let svg = root.querySelector('svg');
  if (!svg) {
    svg = document.createElementNS(NS, 'svg');
    svg.setAttribute('viewBox', '0 0 400 300');
    svg.setAttribute('preserveAspectRatio', 'xMidYMid meet');
    svg.style.width = '100%';
    svg.style.height = '100%';
    root.appendChild(svg);
  }

  // 清空重建（幂等）
  while (svg.firstChild) svg.removeChild(svg.firstChild);

  const cx = 200, cy = 150;

  if (widgetType === 'radial') {
    const R = 100;
    const total = names.length;
    const gap = 0.06;
    const segAngle = (Math.PI * 2) / total;
    names.forEach((name, i) => {
      const a0 = -Math.PI / 2 + i * segAngle + gap / 2;
      const a1 = -Math.PI / 2 + (i + 1) * segAngle - gap / 2;
      const sweep = (a1 - a0) * ease * values[i];
      const active = values[i] >= 0.7;
      const path = document.createElementNS(NS, 'path');
      const steps = 24;
      let d = '';
      for (let s = 0; s <= steps; s++) {
        const a = a0 + (sweep * s) / steps;
        const x = cx + Math.cos(a) * R;
        const y = cy + Math.sin(a) * R;
        d += (s === 0 ? 'M ' : 'L ') + x.toFixed(2) + ' ' + y.toFixed(2) + ' ';
      }
      for (let s = steps; s >= 0; s--) {
        const a = a0 + (sweep * s) / steps;
        const x = cx + Math.cos(a) * (R - 22);
        const y = cy + Math.sin(a) * (R - 22);
        d += 'L ' + x.toFixed(2) + ' ' + y.toFixed(2) + ' ';
      }
      d += 'Z';
      path.setAttribute('d', d);
      path.setAttribute('fill', active ? accent : 'rgba(255,255,255,0.18)');
      path.setAttribute('opacity', String(active ? 0.95 : 0.7));
      if (active) {
        path.setAttribute('filter', 'url(#amwGlow)');
      }
      svg.appendChild(path);
    });
  } else if (widgetType === 'bar') {
    const barW = 40;
    const gapX = 24;
    const totalW = names.length * barW + (names.length - 1) * gapX;
    const startX = cx - totalW / 2;
    const baseY = 250;
    const maxH = 180;
    names.forEach((name, i) => {
      const x = startX + i * (barW + gapX);
      const h = maxH * values[i] * ease;
      const active = values[i] >= 0.7;
      const rect = document.createElementNS(NS, 'rect');
      rect.setAttribute('x', String(x));
      rect.setAttribute('y', String(baseY - h));
      rect.setAttribute('width', String(barW));
      rect.setAttribute('height', String(h));
      rect.setAttribute('rx', '6');
      rect.setAttribute('fill', active ? accent : 'rgba(255,255,255,0.18)');
      rect.setAttribute('opacity', String(active ? 0.95 : 0.7));
      if (active) rect.setAttribute('filter', 'url(#amwGlow)');
      svg.appendChild(rect);
    });
  } else {
    // slider
    const trackW = 280;
    const startX = cx - trackW / 2;
    const rowH = 44;
    const startY = cy - (names.length * rowH) / 2 + rowH / 2;
    names.forEach((name, i) => {
      const y = startY + i * rowH;
      const active = values[i] >= 0.7;
      const track = document.createElementNS(NS, 'rect');
      track.setAttribute('x', String(startX));
      track.setAttribute('y', String(y - 4));
      track.setAttribute('width', String(trackW));
      track.setAttribute('height', '8');
      track.setAttribute('rx', '4');
      track.setAttribute('fill', 'rgba(255,255,255,0.12)');
      svg.appendChild(track);

      const fillW = trackW * values[i] * ease;
      const fill = document.createElementNS(NS, 'rect');
      fill.setAttribute('x', String(startX));
      fill.setAttribute('y', String(y - 4));
      fill.setAttribute('width', String(fillW));
      fill.setAttribute('height', '8');
      fill.setAttribute('rx', '4');
      fill.setAttribute('fill', active ? accent : 'rgba(255,255,255,0.35)');
      fill.setAttribute('opacity', String(active ? 0.95 : 0.7));
      if (active) fill.setAttribute('filter', 'url(#amwGlow)');
      svg.appendChild(fill);

      const knob = document.createElementNS(NS, 'circle');
      knob.setAttribute('cx', String(startX + fillW));
      knob.setAttribute('cy', String(y));
      knob.setAttribute('r', '7');
      knob.setAttribute('fill', active ? accent : 'rgba(255,255,255,0.5)');
      if (active) knob.setAttribute('filter', 'url(#amwGlow)');
      svg.appendChild(knob);
    });
  }

  // 发光滤镜
  let defs = svg.querySelector('defs');
  if (!defs) {
    defs = document.createElementNS(NS, 'defs');
    svg.appendChild(defs);
  }
  let filt = defs.querySelector('#amwGlow');
  if (!filt) {
    filt = document.createElementNS(NS, 'filter');
    filt.setAttribute('id', 'amwGlow');
    const blur = document.createElementNS(NS, 'feGaussianBlur');
    blur.setAttribute('stdDeviation', '4');
    blur.setAttribute('result', 'b');
    const merge = document.createElementNS(NS, 'feMerge');
    const m1 = document.createElementNS(NS, 'feMergeNode');
    m1.setAttribute('in', 'b');
    const m2 = document.createElementNS(NS, 'feMergeNode');
    m2.setAttribute('in', 'SourceGraphic');
    merge.appendChild(m1);
    merge.appendChild(m2);
    filt.appendChild(blur);
    filt.appendChild(merge);
    defs.appendChild(filt);
  }
},
  },
  "trial_fixedbrandwatermark": {
    hold: 2.4,
    note: "fixedBrandWatermark：全程固定展示博主身份，强化品牌识别不被内容遮挡（来源：规格卡 pt_04_chenchaoge_seo_skill_fixedBrandWatermark 按需转换）",
    apply: function apply(scene, seg, lt, t) {
  if (!scene) return;
  const params = (seg && seg.params) || {};
  const avatarUrl = params.avatarUrl || "";
  const accountName = params.accountName || (seg && (seg.accountName || seg.role || seg.headline)) || "";
  const accentColor = params.accentColor || "#f9c43f";

  const DUR = 2.4;
  const p = Math.max(0, Math.min(1, lt / DUR));
  const ease = 1 - Math.pow(1 - p, 3);

  let root = scene.querySelector(".fixedBrandWatermark");
  if (!root) {
    root = document.createElement("div");
    root.className = "fixedBrandWatermark";
    root.style.position = "fixed";
    root.style.left = "0";
    root.style.top = "0";
    root.style.zIndex = "2147483647";
    root.style.pointerEvents = "none";
    root.style.display = "flex";
    root.style.alignItems = "center";
    root.style.gap = "10px";
    root.style.padding = "12px 16px";
    root.style.boxSizing = "border-box";

    const avatar = document.createElement("div");
    avatar.className = "fbw-avatar";
    avatar.style.width = "44px";
    avatar.style.height = "44px";
    avatar.style.borderRadius = "50%";
    avatar.style.border = "2px solid " + accentColor;
    avatar.style.backgroundSize = "cover";
    avatar.style.backgroundPosition = "center";
    avatar.style.backgroundRepeat = "no-repeat";
    avatar.style.flex = "0 0 auto";
    avatar.style.boxShadow = "0 2px 8px rgba(0,0,0,0.25)";
    root.appendChild(avatar);

    const name = document.createElement("div");
    name.className = "fbw-name";
    name.style.fontWeight = "700";
    name.style.fontSize = "16px";
    name.style.lineHeight = "1.2";
    name.style.color = accentColor;
    name.style.textShadow = "0 1px 3px rgba(0,0,0,0.35)";
    name.style.whiteSpace = "nowrap";
    root.appendChild(name);

    scene.appendChild(root);
  }

  const avatar = root.querySelector(".fbw-avatar");
  const name = root.querySelector(".fbw-name");

  if (avatar) {
    if (avatarUrl) {
      avatar.style.backgroundImage = "url(" + avatarUrl + ")";
    } else {
      avatar.style.backgroundImage = "none";
      avatar.style.background = "linear-gradient(135deg," + accentColor + ",rgba(0,0,0,0.6))";
    }
    avatar.style.borderColor = accentColor;
    avatar.style.opacity = String(ease);
    avatar.style.transform = "scale(" + (0.6 + 0.4 * ease) + ")";
  }

  if (name) {
    name.textContent = accountName;
    name.style.color = accentColor;
    name.style.opacity = String(ease);
    name.style.transform = "translateX(" + (-12 * (1 - ease)) + "px)";
  }

  root.style.opacity = String(ease);
  root.style.transform = "translateY(" + (-8 * (1 - ease)) + "px)";
},
  },
  "trial_chaptercornertag": {
    hold: 2.4,
    note: "chapterCornerTag：右上角标注章节序号和主题，让观众明确内容进度（来源：规格卡 pt_04_chenchaoge_seo_skill_chapterCornerTag 按需转换）",
    apply: function apply(scene, seg, lt, t) {
  const DUR = 2.4;
  const accent = (seg && (seg.accentColor || seg.accent)) || '#f9c43f';
  const num = (seg && (seg.chapterNumber != null ? seg.chapterNumber : seg.chapter)) != null
    ? String(seg.chapterNumber != null ? seg.chapterNumber : seg.chapter)
    : '1';
  const title = (seg && (seg.chapterTitle || seg.headline || seg.text)) || '';

  let root = scene.querySelector('.chapterCornerTag');
  if (!root) {
    root = document.createElement('div');
    root.className = 'chapterCornerTag';
    root.style.position = 'absolute';
    root.style.top = '0';
    root.style.right = '0';
    root.style.display = 'flex';
    root.style.alignItems = 'center';
    root.style.gap = '10px';
    root.style.padding = '14px 22px';
    root.style.pointerEvents = 'none';
    root.style.zIndex = '10';
    root.style.fontFamily = 'system-ui, -apple-system, "Segoe UI", Roboto, sans-serif';
    root.style.whiteSpace = 'nowrap';

    const dash = document.createElement('span');
    dash.className = 'cct-dash';
    dash.style.display = 'inline-block';
    dash.style.height = '2px';
    dash.style.background = accent;
    dash.style.transformOrigin = 'left center';

    const numEl = document.createElement('span');
    numEl.className = 'cct-num';
    numEl.style.color = accent;
    numEl.style.fontWeight = '700';
    numEl.style.fontSize = '26px';
    numEl.style.lineHeight = '1';
    numEl.style.letterSpacing = '0.5px';

    const titleEl = document.createElement('span');
    titleEl.className = 'cct-title';
    titleEl.style.color = '#ffffff';
    titleEl.style.fontWeight = '500';
    titleEl.style.fontSize = '18px';
    titleEl.style.lineHeight = '1';
    titleEl.style.letterSpacing = '0.5px';
    titleEl.style.textShadow = '0 1px 6px rgba(0,0,0,0.45)';

    root.appendChild(dash);
    root.appendChild(numEl);
    root.appendChild(titleEl);
    scene.appendChild(root);
  }

  const dash = root.querySelector('.cct-dash');
  const numEl = root.querySelector('.cct-num');
  const titleEl = root.querySelector('.cct-title');

  // 进度
  const p = Math.max(0, Math.min(1, lt / DUR));
  const easeOut = 1 - Math.pow(1 - p, 3);

  // 整体入场：从右上滑入 + 淡入
  const enterP = Math.min(1, p * 1.6);
  const enterEase = 1 - Math.pow(1 - enterP, 3);
  root.style.opacity = String(enterEase);
  root.style.transform = 'translate(' + (1 - enterEase) * 40 + 'px,' + (1 - enterEase) * -20 + 'px)';

  // 短横线展开
  const dashP = Math.min(1, Math.max(0, (p - 0.1) / 0.5));
  const dashEase = 1 - Math.pow(1 - dashP, 3);
  dash.style.width = (dashEase * 28) + 'px';
  dash.style.opacity = String(dashEase);

  // 序号弹入
  const numP = Math.min(1, Math.max(0, (p - 0.25) / 0.45));
  const numEase = 1 - Math.pow(1 - numP, 3);
  const numScale = 0.6 + 0.4 * numEase + (numP > 0.85 ? 0.06 * Math.sin((numP - 0.85) / 0.15 * Math.PI) : 0);
  numEl.textContent = num;
  numEl.style.opacity = String(numEase);
  numEl.style.transform = 'scale(' + numScale + ')';
  numEl.style.display = 'inline-block';

  // 标题淡入
  const titleP = Math.min(1, Math.max(0, (p - 0.45) / 0.45));
  const titleEase = 1 - Math.pow(1 - titleP, 3);
  titleEl.textContent = title;
  titleEl.style.opacity = String(titleEase);
  titleEl.style.transform = 'translateX(' + ((1 - titleEase) * 8) + 'px)';
  titleEl.style.display = title ? 'inline-block' : 'none';

  // 颜色同步（幂等更新）
  dash.style.background = accent;
  numEl.style.color = accent;
},
  },
  "trial_nodeflowconnector": {
    hold: 2.4,
    note: "nodeFlowConnector：可视化多步骤操作、多源汇总的逻辑关系（来源：规格卡 pt_04_chenchaoge_seo_skill_nodeFlowConnector 按需转换）",
    apply: function apply(scene, seg, lt, t) {
  const P = {
    nodeCount: 5,
    activeNodeIndex: 0,
    activeColor: '#22d066',
    direction: 'horizontal'
  };
  const DUR = 2.4;

  // 幂等容器
  let root = scene.querySelector('.nodeFlowConnector');
  if (!root) {
    root = document.createElement('div');
    root.className = 'nodeFlowConnector';
    root.style.cssText = 'position:relative;width:100%;height:100%;display:flex;align-items:center;justify-content:center;overflow:hidden;';
    scene.appendChild(root);
  }
  root.innerHTML = '';

  const nodes = Math.max(1, P.nodeCount);
  const activeIdx = Math.min(nodes - 1, Math.max(0, P.activeNodeIndex));
  const horizontal = P.direction !== 'vertical';

  // 进度
  const p = Math.min(1, Math.max(0, lt / DUR));
  const ease = 1 - Math.pow(1 - p, 3);

  // 布局
  const wrap = document.createElement('div');
  wrap.style.cssText = horizontal
    ? 'position:relative;display:flex;flex-direction:row;align-items:center;justify-content:space-between;width:86%;height:100%;'
    : 'position:relative;display:flex;flex-direction:column;align-items:center;justify-content:space-between;height:86%;width:100%;';
  root.appendChild(wrap);

  const nodeSize = 44;
  const nodeEls = [];
  for (let i = 0; i < nodes; i++) {
    const n = document.createElement('div');
    const isActive = i === activeIdx;
    const appear = Math.min(1, Math.max(0, (p * nodes * 1.2) - i * 0.6));
    const scale = 0.6 + 0.4 * appear;
    const glow = isActive ? (0.5 + 0.5 * Math.sin(p * Math.PI * 2)) : 0;
    n.style.cssText = [
      'position:relative',
      'width:' + nodeSize + 'px',
      'height:' + nodeSize + 'px',
      'border-radius:50%',
      'background:' + (isActive ? P.activeColor : '#2a2f36'),
      'border:2px solid ' + (isActive ? P.activeColor : '#4a525c'),
      'box-shadow:' + (isActive
        ? '0 0 ' + (10 + 14 * glow) + 'px ' + P.activeColor + ', 0 0 ' + (4 + 8 * glow) + 'px ' + P.activeColor
        : '0 0 0 rgba(0,0,0,0)'),
      'transform:scale(' + scale + ')',
      'opacity:' + appear,
      'transition:none',
      'display:flex',
      'align-items:center',
      'justify-content:center',
      'color:' + (isActive ? '#fff' : '#8a939c'),
      'font:600 13px/1 system-ui,sans-serif',
      'z-index:2'
    ].join(';');
    n.textContent = String(i + 1);
    wrap.appendChild(n);
    nodeEls.push(n);
  }

  // SVG 连线
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  svg.setAttribute('width', '100%');
  svg.setAttribute('height', '100%');
  svg.style.cssText = 'position:absolute;inset:0;pointer-events:none;z-index:1;';
  wrap.appendChild(svg);

  // 用相对坐标绘制（百分比）
  const lineProgress = ease;
  for (let i = 0; i < nodes - 1; i++) {
    const segP = Math.min(1, Math.max(0, (lineProgress * (nodes - 1)) - i));
    if (segP <= 0) continue;
    const line = document.createElementNS('http://www.w3.org/2000/svg', 'line');
    const a = (i + 0.5) / nodes * 100;
    const b = (i + 1.5) / nodes * 100;
    const isActiveSeg = (i === activeIdx || i + 1 === activeIdx);
    if (horizontal) {
      line.setAttribute('x1', a + '%');
      line.setAttribute('y1', '50%');
      line.setAttribute('x2', (a + (b - a) * segP) + '%');
      line.setAttribute('y2', '50%');
    } else {
      line.setAttribute('x1', '50%');
      line.setAttribute('y1', a + '%');
      line.setAttribute('x2', '50%');
      line.setAttribute('y2', (a + (b - a) * segP) + '%');
    }
    line.setAttribute('stroke', isActiveSeg ? P.activeColor : '#3a424c');
    line.setAttribute('stroke-width', isActiveSeg ? '3' : '2');
    line.setAttribute('stroke-linecap', 'round');
    line.setAttribute('opacity', isActiveSeg ? '0.9' : '0.55');
    svg.appendChild(line);
  }

  // 激活节点脉冲环
  if (activeIdx >= 0 && activeIdx < nodes) {
    const ring = document.createElementNS('http://www.w3.org/2000/svg', 'circle');
    const cx = horizontal ? ((activeIdx + 0.5) / nodes * 100) + '%' : '50%';
    const cy = horizontal ? '50%' : ((activeIdx + 0.5) / nodes * 100) + '%';
    ring.setAttribute('cx', cx);
    ring.setAttribute('cy', cy);
    ring.setAttribute('r', (nodeSize / 2 + 6 + 10 * Math.sin(p * Math.PI * 2)) + 'px');
    ring.setAttribute('fill', 'none');
    ring.setAttribute('stroke', P.activeColor);
    ring.setAttribute('stroke-width', '2');
    ring.setAttribute('opacity', String(0.6 * (1 - Math.abs(Math.sin(p * Math.PI * 2)) * 0.5)));
    svg.appendChild(ring);
  }
},
  },
  "trial_focushighlightcallout": {
    hold: 2.4,
    note: "focusHighlightCallout：在界面截图上圈出重点区域，强制引导观众视线（来源：规格卡 pt_04_chenchaoge_seo_skill_focusHighlightCallout 按需转换）",
    apply: function apply(scene, seg, lt, t) {
  const DUR = 2.4;
  const p = Math.max(0, Math.min(1, lt / DUR));

  // 参数（从 seg 读取，带默认值）
  const highlightColor = (seg && seg.highlightColor) || '#22ff77';
  const calloutText = (seg && seg.calloutText) || (seg && seg.text) || '';
  const borderRadius = (seg && typeof seg.borderRadius === 'number') ? seg.borderRadius : 12;

  // 幂等自建容器
  let root = scene.querySelector('.focusHighlightCallout');
  if (!root) {
    root = document.createElement('div');
    root.className = 'focusHighlightCallout';
    root.style.position = 'absolute';
    root.style.inset = '0';
    root.style.pointerEvents = 'none';
    root.style.overflow = 'hidden';
    scene.appendChild(root);
  }
  root.style.position = 'absolute';
  root.style.inset = '0';
  root.style.pointerEvents = 'none';
  root.style.overflow = 'hidden';

  // 高亮框（幂等）
  let box = root.querySelector('.fhc-box');
  if (!box) {
    box = document.createElement('div');
    box.className = 'fhc-box';
    box.style.position = 'absolute';
    box.style.boxSizing = 'border-box';
    box.style.borderStyle = 'solid';
    box.style.borderWidth = '3px';
    box.style.borderRadius = borderRadius + 'px';
    box.style.willChange = 'transform, opacity, box-shadow';
    root.appendChild(box);
  }
  box.style.borderRadius = borderRadius + 'px';
  box.style.borderColor = highlightColor;
  box.style.boxShadow = '0 0 0 0 ' + highlightColor;

  // 定位：优先 seg.rect / seg.area，否则居中偏上
  const rect = (seg && (seg.rect || seg.area)) || null;
  let bx, by, bw, bh;
  if (rect && typeof rect === 'object') {
    bx = (rect.x != null ? rect.x : 0) + '%';
    by = (rect.y != null ? rect.y : 0) + '%';
    bw = (rect.w != null ? rect.w : 60) + '%';
    bh = (rect.h != null ? rect.h : 40) + '%';
  } else {
    bx = '20%'; by = '25%'; bw = '60%'; bh = '40%';
  }
  box.style.left = bx;
  box.style.top = by;
  box.style.width = bw;
  box.style.height = bh;

  // 入场：0~0.6 缩放淡入，0.6~1.2 发光脉冲，1.2~2.4 呼吸
  const inP = Math.min(1, p / 0.25);
  const ease = 1 - Math.pow(1 - inP, 3);
  const scale = 0.85 + 0.15 * ease;
  const opacity = ease;

  // 发光脉冲（0.25~0.5 段）
  let glow = 0;
  if (p > 0.25 && p < 0.5) {
    const gp = (p - 0.25) / 0.25;
    glow = Math.sin(gp * Math.PI) * 18;
  } else if (p >= 0.5) {
    // 呼吸
    glow = 8 + Math.sin((p - 0.5) * Math.PI * 4) * 6;
  }

  box.style.opacity = String(opacity);
  box.style.transform = 'scale(' + scale.toFixed(4) + ')';
  box.style.transformOrigin = 'center center';
  box.style.boxShadow = '0 0 ' + glow.toFixed(2) + 'px ' + highlightColor +
    ', 0 0 ' + (glow * 2).toFixed(2) + 'px ' + highlightColor +
    ', inset 0 0 ' + (glow * 0.6).toFixed(2) + 'px ' + highlightColor;

  // 胶囊文字标签（幂等）
  let label = root.querySelector('.fhc-label');
  if (!label) {
    label = document.createElement('div');
    label.className = 'fhc-label';
    label.style.position = 'absolute';
    label.style.display = 'inline-block';
    label.style.padding = '6px 14px';
    label.style.borderRadius = '999px';
    label.style.fontSize = '14px';
    label.style.fontWeight = '600';
    label.style.whiteSpace = 'nowrap';
    label.style.color = '#ffffff';
    label.style.willChange = 'transform, opacity';
    root.appendChild(label);
  }
  label.style.background = highlightColor;
  label.style.boxShadow = '0 2px 10px rgba(0,0,0,0.25)';
  label.textContent = calloutText;

  // 标签位置：框右侧外挂，若超出则放框下方
  const bxNum = parseFloat(bx);
  const bwNum = parseFloat(bw);
  const byNum = parseFloat(by);
  const bhNum = parseFloat(bh);
  const rightEdge = bxNum + bwNum;
  if (rightEdge < 70) {
    label.style.left = (rightEdge + 1.5) + '%';
    label.style.top = (byNum + bhNum / 2) + '%';
    label.style.transform = 'translateY(-50%)';
    label.style.transformOrigin = 'left center';
  } else {
    label.style.left = bxNum + '%';
    label.style.top = (byNum + bhNum + 1.5) + '%';
    label.style.transform = 'translateY(0)';
    label.style.transformOrigin = 'left top';
  }

  // 标签入场：0.5~0.9 淡入上浮
  let lp = 0;
  if (p > 0.5) lp = Math.min(1, (p - 0.5) / 0.4);
  const lEase = 1 - Math.pow(1 - lp, 3);
  const baseTransform = label.style.transform.indexOf('translateY(-50%)') >= 0
    ? 'translateY(-50%)' : 'translateY(0)';
  label.style.opacity = String(lEase);
  label.style.transform = baseTransform + ' translateY(' + ((1 - lEase) * 8).toFixed(2) + 'px) scale(' + (0.9 + 0.1 * lEase).toFixed(3) + ')';
},
  },
  "trial_hexgridbackground": {
    hold: 2.4,
    note: "hexGridBackground：给深色信息页提供科技感纹理，避免纯黑背景空洞（来源：规格卡 pt_06_claude_jianji_shenmei_hexGridBackground 按需转换）",
    apply: function apply(scene, seg, lt, t) {
  const P = {
    gridColor: '#C9A227',
    cellSize: 120,
    lineOpacity: 0.55,
    backgroundColor: '#05070D'
  };
  const DUR = 2.4;
  const p = Math.min(1, Math.max(0, lt / DUR));
  const ease = 1 - Math.pow(1 - p, 3);

  let root = scene.querySelector('[data-hexgrid]');
  if (!root) {
    root = document.createElement('div');
    root.setAttribute('data-hexgrid', '1');
    root.style.position = 'absolute';
    root.style.inset = '0';
    root.style.overflow = 'hidden';
    root.style.pointerEvents = 'none';
    root.style.zIndex = '0';

    const bg = document.createElement('div');
    bg.className = 'hex-bg';
    bg.style.position = 'absolute';
    bg.style.inset = '0';
    root.appendChild(bg);

    const grid = document.createElement('div');
    grid.className = 'hex-grid';
    grid.style.position = 'absolute';
    grid.style.inset = '-10%';
    root.appendChild(grid);

    const vignette = document.createElement('div');
    vignette.className = 'hex-vignette';
    vignette.style.position = 'absolute';
    vignette.style.inset = '0';
    root.appendChild(vignette);

    scene.appendChild(root);
  }

  const bg = root.querySelector('.hex-bg');
  const grid = root.querySelector('.hex-grid');
  const vignette = root.querySelector('.hex-vignette');

  const size = P.cellSize;
  const w = size * Math.sqrt(3);
  const h = size * 2;
  const hexPath = 'M0,' + (-size) +
    ' L' + (w / 2) + ',' + (-size / 2) +
    ' L' + (w / 2) + ',' + (size / 2) +
    ' L0,' + size +
    ' L' + (-w / 2) + ',' + (size / 2) +
    ' L' + (-w / 2) + ',' + (-size / 2) + ' Z';

  const svg =
    '<svg xmlns="http://www.w3.org/2000/svg" width="' + w + '" height="' + (h * 0.75) + '" viewBox="0 0 ' + w + ' ' + (h * 0.75) + '">' +
    '<path d="' + hexPath + '" fill="none" stroke="' + P.gridColor + '" stroke-width="1.2" stroke-opacity="' + P.lineOpacity + '"/>' +
    '</svg>';
  const url = 'url("data:image/svg+xml;utf8,' + encodeURIComponent(svg) + '")';

  bg.style.background = P.backgroundColor;

  grid.style.backgroundImage = url;
  grid.style.backgroundSize = w + 'px ' + (h * 0.75) + 'px';
  grid.style.backgroundRepeat = 'repeat';
  grid.style.opacity = String(ease);
  grid.style.transform = 'translate3d(0,' + (12 * (1 - ease)) + 'px,0) scale(' + (1.02 - 0.02 * ease) + ')';
  grid.style.willChange = 'opacity, transform';

  vignette.style.background =
    'radial-gradient(ellipse at 50% 45%, rgba(0,0,0,0) 0%, rgba(0,0,0,0.35) 55%, rgba(0,0,0,0.85) 100%)';
  vignette.style.opacity = String(0.6 + 0.4 * ease);

  const head = seg && (seg.headline || seg.text);
  if (head) {
    let cap = root.querySelector('.hex-cap');
    if (!cap) {
      cap = document.createElement('div');
      cap.className = 'hex-cap';
      cap.style.position = 'absolute';
      cap.style.left = '0';
      cap.style.right = '0';
      cap.style.bottom = '8%';
      cap.style.textAlign = 'center';
      cap.style.font = '600 14px/1.4 system-ui, sans-serif';
      cap.style.letterSpacing = '0.18em';
      cap.style.textTransform = 'uppercase';
      cap.style.color = P.gridColor;
      root.appendChild(cap);
    }
    cap.textContent = String(head).slice(0, 120);
    cap.style.opacity = String(ease);
    cap.style.transform = 'translateY(' + (10 * (1 - ease)) + 'px)';
  }
},
  },
  "trial_giantoverlaytitle": {
    hold: 2.4,
    note: "giantOverlayTitle：用超大关键词压在人物上方制造口播节奏重音（来源：规格卡 pt_06_claude_jianji_shenmei_giantOverlayTitle 按需转换）",
    apply: function apply(scene, seg, lt, t) {
  const params = {
    titleText: (seg && (seg.text || seg.headline)) || "",
    accentColor: "#F5C400",
    fontSizeVw: 18,
    showCenterLine: true
  };

  const DUR = 2.4;

  let root = scene.querySelector('[data-giant-overlay-title]');
  if (!root) {
    root = document.createElement('div');
    root.setAttribute('data-giant-overlay-title', '1');
    root.style.position = 'absolute';
    root.style.left = '0';
    root.style.top = '0';
    root.style.width = '100%';
    root.style.height = '100%';
    root.style.pointerEvents = 'none';
    root.style.overflow = 'hidden';
    root.style.zIndex = '10';

    const textEl = document.createElement('div');
    textEl.setAttribute('data-got-text', '1');
    textEl.style.position = 'absolute';
    textEl.style.left = '50%';
    textEl.style.top = '38%';
    textEl.style.transform = 'translate(-50%, -50%)';
    textEl.style.whiteSpace = 'nowrap';
    textEl.style.fontWeight = '900';
    textEl.style.lineHeight = '1';
    textEl.style.letterSpacing = '-0.02em';
    textEl.style.textAlign = 'center';
    textEl.style.willChange = 'transform, opacity';
    root.appendChild(textEl);

    const lineEl = document.createElement('div');
    lineEl.setAttribute('data-got-line', '1');
    lineEl.style.position = 'absolute';
    lineEl.style.left = '0';
    lineEl.style.top = '38%';
    lineEl.style.width = '100%';
    lineEl.style.height = '2px';
    lineEl.style.background = 'rgba(255,255,255,0.85)';
    lineEl.style.transformOrigin = 'center center';
    lineEl.style.willChange = 'transform, opacity';
    root.appendChild(lineEl);

    scene.appendChild(root);
  }

  const textEl = root.querySelector('[data-got-text]');
  const lineEl = root.querySelector('[data-got-line]');

  const text = params.titleText;
  if (textEl.textContent !== text) textEl.textContent = text;

  const fs = params.fontSizeVw;
  textEl.style.fontSize = fs + 'vw';
  textEl.style.color = params.accentColor;
  textEl.style.textShadow = '0 0.06em 0.12em rgba(0,0,0,0.35)';

  const p = Math.max(0, Math.min(1, lt / DUR));

  // 入场：弹入（前 0.6s 弹性缩放 + 淡入），随后保持
  const inP = Math.max(0, Math.min(1, lt / 0.6));
  const easeOutBack = (x) => {
    const c1 = 1.70158, c3 = c1 + 1;
    return 1 + c3 * Math.pow(x - 1, 3) + c1 * Math.pow(x - 1, 2);
  };
  const scale = 0.6 + 0.4 * easeOutBack(inP);
  const opacity = Math.min(1, inP * 1.6);

  // 轻微上浮
  const rise = (1 - easeOutBack(inP)) * 4;

  textEl.style.opacity = String(opacity);
  textEl.style.transform =
    'translate(-50%, calc(-50% + ' + rise.toFixed(2) + 'px)) scale(' + scale.toFixed(4) + ')';

  // 横穿细线：延迟 0.15s 展开，0.9s 完成，之后保持
  if (params.showCenterLine) {
    const lp = Math.max(0, Math.min(1, (lt - 0.15) / 0.75));
    const le = 1 - Math.pow(1 - lp, 3);
    lineEl.style.opacity = String(le * 0.9);
    lineEl.style.transform = 'scaleX(' + le.toFixed(4) + ')';
    lineEl.style.display = '';
  } else {
    lineEl.style.opacity = '0';
    lineEl.style.display = 'none';
  }

  // 出场：最后 0.4s 淡出（若段时长足够）
  const segDur = (seg && (seg.duration || seg.dur)) || DUR;
  const outStart = Math.max(0, segDur - 0.4);
  if (lt > outStart) {
    const op = Math.max(0, 1 - (lt - outStart) / 0.4);
    textEl.style.opacity = String(opacity * op);
    lineEl.style.opacity = String((params.showCenterLine ? 0.9 : 0) * op);
  }
},
  },
  "trial_hudcornerframe": {
    hold: 2.4,
    note: "hudCornerFrame：四角技术参数与L形括线营造科幻仪表界面感（来源：规格卡 pt_06_claude_jianji_shenmei_hudCornerFrame 按需转换）",
    apply: function apply(scene, seg, lt, t) {
  const NS = 'http://www.w3.org/2000/svg';
  const accent = (seg && seg.accentColor) || '#9AA0A6';
  const topLeftLabel = (seg && seg.topLeftLabel) || '';
  const topRightLabel = (seg && seg.topRightLabel) || '';
  const bottomLeftData = (seg && seg.bottomLeftData) || '';

  let root = scene.querySelector('.hudCornerFrame');
  if (!root) {
    root = document.createElement('div');
    root.className = 'hudCornerFrame';
    root.style.position = 'absolute';
    root.style.inset = '0';
    root.style.pointerEvents = 'none';
    root.style.overflow = 'hidden';
    scene.appendChild(root);
  }
  root.style.color = accent;

  const DUR = 2.4;
  const p = Math.min(1, Math.max(0, lt / DUR));
  const ease = 1 - Math.pow(1 - p, 3);

  function ensureEl(cls, styles) {
    let el = root.querySelector('.' + cls);
    if (!el) {
      el = document.createElement('div');
      el.className = cls;
      root.appendChild(el);
    }
    for (const k in styles) el.style[k] = styles[k];
    return el;
  }

  function ensureSvg(cls) {
    let svg = root.querySelector('.' + cls);
    if (!svg) {
      svg = document.createElementNS(NS, 'svg');
      svg.setAttribute('class', cls);
      svg.style.position = 'absolute';
      svg.style.inset = '0';
      svg.style.width = '100%';
      svg.style.height = '100%';
      svg.style.pointerEvents = 'none';
      root.appendChild(svg);
    }
    return svg;
  }

  const pad = 18;
  const cornerLen = 26;
  const strokeW = 1.5;

  const svg = ensureSvg('hudCornerFrame-svg');
  svg.setAttribute('viewBox', '0 0 100 100');
  svg.setAttribute('preserveAspectRatio', 'none');

  function drawCorner(id, x, y, dx, dy, prog) {
    let g = svg.querySelector('#' + id);
    if (!g) {
      g = document.createElementNS(NS, 'g');
      g.setAttribute('id', id);
      svg.appendChild(g);
    }
    g.innerHTML = '';
    const L = cornerLen * prog;
    const hx1 = x, hy1 = y;
    const hx2 = x + dx * L, hy2 = y;
    const vx1 = x, vy1 = y;
    const vx2 = x, vy2 = y + dy * L;
    const mk = (x1, y1, x2, y2) => {
      const ln = document.createElementNS(NS, 'line');
      ln.setAttribute('x1', x1);
      ln.setAttribute('y1', y1);
      ln.setAttribute('x2', x2);
      ln.setAttribute('y2', y2);
      ln.setAttribute('stroke', accent);
      ln.setAttribute('stroke-width', strokeW);
      ln.setAttribute('vector-effect', 'non-scaling-stroke');
      ln.setAttribute('opacity', '0.9');
      return ln;
    };
    g.appendChild(mk(hx1, hy1, hx2, hy2));
    g.appendChild(mk(vx1, vy1, vx2, vy2));
  }

  const c1 = Math.min(1, ease * 1.4);
  const c2 = Math.min(1, Math.max(0, (ease - 0.15) * 1.4));
  const c3 = Math.min(1, Math.max(0, (ease - 0.3) * 1.4));
  const c4 = Math.min(1, Math.max(0, (ease - 0.45) * 1.4));

  drawCorner('tl', pad, pad, 1, 1, c1);
  drawCorner('tr', 100 - pad, pad, -1, 1, c2);
  drawCorner('bl', pad, 100 - pad, 1, -1, c3);
  drawCorner('br', 100 - pad, 100 - pad, -1, -1, c4);

  const textStyle = {
    position: 'absolute',
    fontFamily: 'ui-monospace, SFMono-Regular, Menlo, monospace',
    fontSize: '11px',
    letterSpacing: '0.08em',
    color: accent,
    whiteSpace: 'nowrap',
    opacity: '0',
    transition: 'none'
  };

  const tl = ensureEl('hudCornerFrame-tl', Object.assign({}, textStyle, {
    left: (pad + 8) + 'px',
    top: (pad + 6) + 'px'
  }));
  tl.textContent = topLeftLabel;
  tl.style.opacity = String(Math.min(1, Math.max(0, (ease - 0.1) * 1.6)));

  const tr = ensureEl('hudCornerFrame-tr', Object.assign({}, textStyle, {
    right: (pad + 8) + 'px',
    top: (pad + 6) + 'px',
    textAlign: 'right'
  }));
  tr.textContent = topRightLabel;
  tr.style.opacity = String(Math.min(1, Math.max(0, (ease - 0.2) * 1.6)));

  const bl = ensureEl('hudCornerFrame-bl', Object.assign({}, textStyle, {
    left: (pad + 8) + 'px',
    bottom: (pad + 6) + 'px'
  }));
  bl.textContent = bottomLeftData;
  bl.style.opacity = String(Math.min(1, Math.max(0, (ease - 0.3) * 1.6)));

  let tick = root.querySelector('.hudCornerFrame-tick');
  if (!tick) {
    tick = document.createElement('div');
    tick.className = 'hudCornerFrame-tick';
    root.appendChild(tick);
  }
  tick.style.position = 'absolute';
  tick.style.left = '50%';
  tick.style.bottom = (pad + 2) + 'px';
  tick.style.transform = 'translateX(-50%)';
  tick.style.height = '1px';
  tick.style.background = accent;
  tick.style.opacity = '0.7';
  const tickW = 120 * Math.min(1, Math.max(0, (ease - 0.4) * 1.6));
  tick.style.width = tickW + 'px';

  let ticks = root.querySelector('.hudCornerFrame-ticks');
  if (!ticks) {
    ticks = document.createElement('div');
    ticks.className = 'hudCornerFrame-ticks';
    root.appendChild(ticks);
  }
  ticks.style.position = 'absolute';
  ticks.style.left = '50%';
  ticks.style.bottom = (pad + 2) + 'px';
  ticks.style.transform = 'translateX(-50%)';
  ticks.style.display = 'flex';
  ticks.style.gap = '6px';
  ticks.style.opacity = String(Math.min(1, Math.max(0, (ease - 0.5) * 1.6)));
  const nTicks = 7;
  if (ticks.children.length !== nTicks) {
    ticks.innerHTML = '';
    for (let i = 0; i < nTicks; i++) {
      const d = document.createElement('div');
      d.style.width = '1px';
      d.style.height = (i === Math.floor(nTicks / 2) ? '6px' : '3px');
      d.style.background = accent;
      d.style.opacity = '0.6';
      ticks.appendChild(d);
    }
  }
},
  },
  "trial_splittwocolumncompare": {
    hold: 2.4,
    note: "splitTwoColumnCompare：左右分栏并列展示两个对比概念，降低理解成本（来源：规格卡 pt_12_codeshengmihuayuan_anim_guide_splitTwoColumnCompare 按需转换）",
    apply: function apply(scene, seg, lt, t) {
  const DUR = 2.4;
  const p = Math.max(0, Math.min(1, lt / DUR));
  const ease = 1 - Math.pow(1 - p, 3);

  const splitRatio = typeof seg.splitRatio === 'number' ? seg.splitRatio : 0.5;
  const dividerVisible = seg.dividerVisible !== false;
  const accent = seg.accentColor || '#4A90D9';
  const neutral = '#E8ECF1';

  // 幂等自建容器
  let root = scene.querySelector('.splitTwoColumnCompare');
  if (!root) {
    root = document.createElement('div');
    root.className = 'splitTwoColumnCompare';
    root.style.cssText = 'position:absolute;inset:0;display:flex;flex-direction:row;align-items:stretch;overflow:hidden;';
    scene.appendChild(root);
  }
  root.style.opacity = String(ease);
  root.style.transform = 'translateY(' + (12 * (1 - ease)) + 'px)';

  // 左栏
  let left = root.querySelector('.stcc-left');
  if (!left) {
    left = document.createElement('div');
    left.className = 'stcc-left';
    root.appendChild(left);
  }
  left.style.cssText =
    'flex:0 0 ' + (splitRatio * 100) + '%;' +
    'display:flex;flex-direction:column;justify-content:center;align-items:center;' +
    'padding:24px;box-sizing:border-box;' +
    'background:' + neutral + ';' +
    'transform:translateX(' + (-40 * (1 - ease)) + 'px);' +
    'opacity:' + ease + ';';

  // 右栏
  let right = root.querySelector('.stcc-right');
  if (!right) {
    right = document.createElement('div');
    right.className = 'stcc-right';
    root.appendChild(right);
  }
  right.style.cssText =
    'flex:1 1 0;' +
    'display:flex;flex-direction:column;justify-content:center;align-items:center;' +
    'padding:24px;box-sizing:border-box;' +
    'background:' + accent + ';' +
    'transform:translateX(' + (40 * (1 - ease)) + 'px);' +
    'opacity:' + ease + ';';

  // 分割线
  let divider = root.querySelector('.stcc-divider');
  if (dividerVisible) {
    if (!divider) {
      divider = document.createElement('div');
      divider.className = 'stcc-divider';
      root.appendChild(divider);
    }
    divider.style.cssText =
      'position:absolute;top:0;bottom:0;width:1px;' +
      'left:' + (splitRatio * 100) + '%;' +
      'background:#FFFFFF;' +
      'opacity:' + (0.6 * ease) + ';' +
      'transform:scaleY(' + ease + ');transform-origin:center;';
  } else if (divider) {
    divider.style.display = 'none';
  }

  // 内容填充（只取段数据）
  const leftText = seg.leftContent || seg.left || '';
  const rightText = seg.rightContent || seg.right || '';
  const headline = seg.headline || '';

  function fill(el, text, color) {
    let inner = el.querySelector('.stcc-inner');
    if (!inner) {
      inner = document.createElement('div');
      inner.className = 'stcc-inner';
      el.appendChild(inner);
    }
    inner.style.cssText =
      'text-align:center;color:' + color + ';' +
      'font-size:20px;line-height:1.5;font-weight:600;' +
      'opacity:' + ease + ';' +
      'transform:translateY(' + (10 * (1 - ease)) + 'px);';
    inner.textContent = text;
  }

  fill(left, leftText, '#2C3E50');
  fill(right, rightText, '#FFFFFF');

  // 顶部标题（若段数据提供）
  let title = root.querySelector('.stcc-title');
  if (headline) {
    if (!title) {
      title = document.createElement('div');
      title.className = 'stcc-title';
      root.appendChild(title);
    }
    title.style.cssText =
      'position:absolute;top:16px;left:0;right:0;text-align:center;' +
      'font-size:14px;letter-spacing:2px;color:#7A8899;' +
      'opacity:' + (0.8 * ease) + ';';
    title.textContent = headline;
  } else if (title) {
    title.style.display = 'none';
  }
},
  },
  "trial_pixelheatgrid": {
    hold: 2.4,
    note: "pixelHeatGrid：将数值矩阵转为热力网格，直观解释像素亮度概念（来源：规格卡 pt_12_codeshengmihuayuan_anim_guide_pixelHeatGrid 按需转换）",
    apply: function apply(scene, seg, lt, t) {
  const DUR = 2.4;
  const p = Math.max(0, Math.min(1, lt / DUR));
  const ease = 1 - Math.pow(1 - p, 3);

  const rows = 16, cols = 32;
  const palette = [
    [20, 12, 8], [60, 30, 15], [110, 55, 25], [160, 85, 40],
    [200, 120, 60], [230, 160, 95], [245, 200, 140], [250, 235, 210]
  ];

  // deterministic pseudo matrix
  function val(r, c) {
    const x = c / (cols - 1), y = r / (rows - 1);
    const a = Math.sin(x * 6.28 + y * 3.14) * 0.5 + 0.5;
    const b = Math.cos((x - 0.5) * 4 + (y - 0.5) * 4) * 0.5 + 0.5;
    const d = 1 - Math.sqrt((x - 0.5) ** 2 + (y - 0.5) ** 2) * 1.4;
    return Math.max(0, Math.min(1, a * 0.35 + b * 0.25 + d * 0.4));
  }

  function colorFor(v) {
    const idx = v * (palette.length - 1);
    const i0 = Math.floor(idx), i1 = Math.min(palette.length - 1, i0 + 1);
    const f = idx - i0;
    const c0 = palette[i0], c1 = palette[i1];
    return `rgb(${Math.round(c0[0] + (c1[0] - c0[0]) * f)},${Math.round(c0[1] + (c1[1] - c0[1]) * f)},${Math.round(c0[2] + (c1[2] - c0[2]) * f)})`;
  }

  let root = scene.querySelector('.pixelHeatGrid');
  if (!root) {
    root = document.createElement('div');
    root.className = 'pixelHeatGrid';
    root.style.cssText = 'position:absolute;inset:0;display:flex;align-items:center;justify-content:center;';
    scene.appendChild(root);
  }

  let grid = root.querySelector('.phg-grid');
  if (!grid) {
    grid = document.createElement('div');
    grid.className = 'phg-grid';
    grid.style.cssText = `display:grid;grid-template-columns:repeat(${cols},1fr);grid-template-rows:repeat(${rows},1fr);gap:2px;width:min(80vw,80vh);aspect-ratio:${cols}/${rows};`;
    root.appendChild(grid);
    for (let r = 0; r < rows; r++) {
      for (let c = 0; c < cols; c++) {
        const cell = document.createElement('div');
        cell.className = 'phg-cell';
        cell.style.cssText = 'border-radius:2px;';
        grid.appendChild(cell);
      }
    }
  }

  const cells = grid.children;
  const total = rows * cols;
  for (let i = 0; i < total; i++) {
    const r = Math.floor(i / cols), c = i % cols;
    const v = val(r, c);
    const delay = (r + c) / (rows + cols) * 0.6;
    const local = Math.max(0, Math.min(1, (ease - delay) / (1 - delay || 1)));
    const cell = cells[i];
    cell.style.background = colorFor(v);
    cell.style.opacity = String(local);
    cell.style.transform = `scale(${0.6 + 0.4 * local})`;
  }

  root.style.opacity = String(Math.min(1, p * 3));
},
  },
  "trial_audiowaveformplot": {
    hold: 2.4,
    note: "audioWaveformPlot：可视化音频振幅，解释声音振动的物理本质（来源：规格卡 pt_12_codeshengmihuayuan_anim_guide_audioWaveformPlot 按需转换）",
    apply: function apply(scene, seg, lt, t) {
  const P = {
    sampleData: "[]",
    lineColor: "#1A1A1A",
    amplifyFactor: 10,
    amplifyStartRatio: 0.2
  };
  const params = (seg && seg.params) || {};
  const cfg = Object.assign({}, P, params);

  let samples;
  try {
    samples = typeof cfg.sampleData === "string" ? JSON.parse(cfg.sampleData) : cfg.sampleData;
  } catch (e) {
    samples = [];
  }
  if (!Array.isArray(samples) || samples.length === 0) {
    samples = [];
    for (let i = 0; i < 64; i++) {
      samples.push(Math.sin(i * 0.35) * 0.6 + Math.sin(i * 0.9) * 0.3);
    }
  }

  const lineColor = cfg.lineColor || "#1A1A1A";
  const amplifyFactor = Number(cfg.amplifyFactor) || 10;
  const amplifyStartRatio = Math.max(0, Math.min(1, Number(cfg.amplifyStartRatio) || 0.2));

  let canvas = scene.querySelector("canvas.audioWaveformPlot");
  if (!canvas) {
    canvas = document.createElement("canvas");
    canvas.className = "audioWaveformPlot";
    canvas.style.display = "block";
    canvas.style.width = "100%";
    canvas.style.height = "100%";
    scene.appendChild(canvas);
  }
  canvas.style.background = "transparent";

  const W = scene.clientWidth || 800;
  const H = scene.clientHeight || 300;
  const dpr = (typeof window !== "undefined" && window.devicePixelRatio) || 1;
  if (canvas.width !== Math.round(W * dpr) || canvas.height !== Math.round(H * dpr)) {
    canvas.width = Math.round(W * dpr);
    canvas.height = Math.round(H * dpr);
  }
  const ctx = canvas.getContext("2d");
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, W, H);

  const padX = W * 0.06;
  const padY = H * 0.12;
  const plotW = W - padX * 2;
  const plotH = H - padY * 2;
  const midY = padY + plotH / 2;

  const dur = 2.4;
  const p = Math.max(0, Math.min(1, lt / dur));
  const ease = 1 - Math.pow(1 - p, 3);

  const n = samples.length;
  const ampStartIdx = Math.floor(n * amplifyStartRatio);

  const totalDraw = Math.max(1, Math.floor(n * ease));

  ctx.lineWidth = Math.max(1.5, H * 0.008);
  ctx.strokeStyle = lineColor;
  ctx.lineJoin = "round";
  ctx.lineCap = "round";

  ctx.beginPath();
  for (let i = 0; i < totalDraw; i++) {
    const x = padX + (i / Math.max(1, n - 1)) * plotW;
    let v = Number(samples[i]) || 0;
    if (i >= ampStartIdx) v = v * amplifyFactor;
    v = Math.max(-1, Math.min(1, v));
    const y = midY - v * (plotH / 2);
    if (i === 0) ctx.moveTo(x, y);
    else ctx.lineTo(x, y);
  }
  ctx.stroke();

  if (p < 1 && totalDraw > 0) {
    const headX = padX + ((totalDraw - 1) / Math.max(1, n - 1)) * plotW;
    let v = Number(samples[totalDraw - 1]) || 0;
    if (totalDraw - 1 >= ampStartIdx) v = v * amplifyFactor;
    v = Math.max(-1, Math.min(1, v));
    const headY = midY - v * (plotH / 2);
    ctx.beginPath();
    ctx.arc(headX, headY, Math.max(2, H * 0.012), 0, Math.PI * 2);
    ctx.fillStyle = lineColor;
    ctx.fill();
  }

  ctx.beginPath();
  ctx.strokeStyle = lineColor;
  ctx.globalAlpha = 0.25;
  ctx.lineWidth = 1;
  ctx.moveTo(padX, midY);
  ctx.lineTo(padX + plotW, midY);
  ctx.stroke();
  ctx.globalAlpha = 1;
},
  },
  "trial_bottomfixedcaption": {
    hold: 2.4,
    note: "bottomFixedCaption：底部固定字幕条，同步口播输出核心结论（来源：规格卡 pt_12_codeshengmihuayuan_anim_guide_bottomFixedCaption 按需转换）",
    apply: function apply(scene, seg, lt, t) {
  const params = {
    captionText: (seg && (seg.text || seg.headline)) || "",
    barBgOpacity: 0.9,
    bottomOffset: 40,
    accentColor: "#E6501E"
  };

  const DUR = 2.4;
  const p = Math.max(0, Math.min(1, lt / DUR));

  // 幂等自建容器
  let wrap = scene.querySelector('[data-role="bottomFixedCaption"]');
  if (!wrap) {
    wrap = document.createElement("div");
    wrap.setAttribute("data-role", "bottomFixedCaption");
    wrap.style.position = "fixed";
    wrap.style.left = "50%";
    wrap.style.transform = "translateX(-50%)";
    wrap.style.display = "flex";
    wrap.style.alignItems = "center";
    wrap.style.justifyContent = "center";
    wrap.style.padding = "14px 28px";
    wrap.style.borderRadius = "14px";
    wrap.style.background = "rgba(255,255,255," + params.barBgOpacity + ")";
    wrap.style.boxShadow = "0 6px 24px rgba(0,0,0,0.18)";
    wrap.style.zIndex = "9999";
    wrap.style.pointerEvents = "none";
    wrap.style.whiteSpace = "nowrap";
    wrap.style.maxWidth = "86vw";
    wrap.style.overflow = "hidden";
    wrap.style.textOverflow = "ellipsis";

    const txt = document.createElement("span");
    txt.setAttribute("data-role", "captionText");
    txt.style.fontWeight = "700";
    txt.style.fontSize = "22px";
    txt.style.lineHeight = "1.3";
    txt.style.color = "#1a1a1a";
    txt.style.fontFamily = "system-ui, -apple-system, 'PingFang SC', sans-serif";
    txt.style.letterSpacing = "0.5px";
    wrap.appendChild(txt);

    scene.appendChild(wrap);
  }

  // 更新样式与文案
  wrap.style.bottom = params.bottomOffset + "px";
  wrap.style.background = "rgba(255,255,255," + params.barBgOpacity + ")";

  const txt = wrap.querySelector('[data-role="captionText"]');
  if (txt) {
    txt.textContent = params.captionText;
    txt.style.color = "#1a1a1a";
  }

  // 入场动效：淡入 + 上移 + 轻微缩放
  const ease = 1 - Math.pow(1 - p, 3);
  const opacity = ease;
  const translateY = (1 - ease) * 24;
  const scale = 0.94 + ease * 0.06;

  wrap.style.opacity = opacity.toFixed(3);
  wrap.style.transform = "translateX(-50%) translateY(" + translateY.toFixed(2) + "px) scale(" + scale.toFixed(3) + ")";

  // 强调色：字幕条左侧竖条 + 文字描边高亮（用 accentColor）
  let accent = wrap.querySelector('[data-role="accentBar"]');
  if (!accent) {
    accent = document.createElement("div");
    accent.setAttribute("data-role", "accentBar");
    accent.style.position = "absolute";
    accent.style.left = "0";
    accent.style.top = "50%";
    accent.style.transform = "translateY(-50%)";
    accent.style.width = "4px";
    accent.style.height = "60%";
    accent.style.borderRadius = "2px";
    wrap.style.position = "fixed";
    wrap.appendChild(accent);
  }
  accent.style.background = params.accentColor;
  accent.style.opacity = ease.toFixed(3);

  // 文字中强调色（若文本含「」或 ** 包裹，简单处理：整体用强调色做下划线装饰）
  if (txt) {
    txt.style.textDecoration = "none";
    txt.style.borderBottom = "2px solid " + params.accentColor;
    txt.style.paddingBottom = "2px";
    txt.style.borderBottomColor = params.accentColor;
    txt.style.borderBottomWidth = (ease * 2).toFixed(2) + "px";
  }
},
  },
  "trial_hudcornerframe_2": {
    hold: 2.4,
    note: "hudCornerFrame：给画面加监视器录制质感，统一品牌角标与帧号时间信息。（来源：规格卡 pt_13_shuangge_daima_dapian_hudCornerFrame 按需转换）",
    apply: function apply(scene, seg, lt, t) {
  const P = {
    logoText: (seg && seg.logoText) || "爽哥说",
    accentColor: (seg && seg.accentColor) || "#ff4d14",
    frameColor: (seg && seg.frameColor) || "#b8b8b8",
    showTimecode: seg && seg.showTimecode !== undefined ? seg.showTimecode : true
  };

  const DUR = 2.4;
  const p = Math.max(0, Math.min(1, lt / DUR));
  const ease = 1 - Math.pow(1 - p, 3);

  let root = scene.querySelector(".hudCornerFrame");
  if (!root) {
    root = document.createElement("div");
    root.className = "hudCornerFrame";
    root.style.cssText = "position:absolute;inset:0;pointer-events:none;overflow:hidden;";
    scene.appendChild(root);
  }

  const pad = 18;
  const armLen = 34;
  const armW = 2;

  function corner(name, x, y, sx, sy) {
    let el = root.querySelector("." + name);
    if (!el) {
      el = document.createElement("div");
      el.className = name;
      el.style.cssText = "position:absolute;";
      root.appendChild(el);
    }
    const grow = ease;
    const len = armLen * grow;
    const w = armW;
    el.style.left = x + "px";
    el.style.top = y + "px";
    el.style.width = (sx > 0 ? len : w) + "px";
    el.style.height = (sy > 0 ? len : w) + "px";
    el.style.borderLeft = sx < 0 ? w + "px solid " + P.frameColor : "none";
    el.style.borderRight = sx > 0 ? w + "px solid " + P.frameColor : "none";
    el.style.borderTop = sy < 0 ? w + "px solid " + P.frameColor : "none";
    el.style.borderBottom = sy > 0 ? w + "px solid " + P.frameColor : "none";
    el.style.opacity = ease;
    el.style.boxSizing = "border-box";
  }

  corner("hudTL", pad, pad, 1, 1);
  corner("hudTR", 0, pad, -1, 1);
  corner("hudBL", pad, 0, 1, -1);
  corner("hudBR", 0, 0, -1, -1);

  // 定位右下/左下需要 right/bottom 而非 left/top
  const tr = root.querySelector(".hudTR");
  if (tr) { tr.style.left = "auto"; tr.style.right = pad + "px"; }
  const bl = root.querySelector(".hudBL");
  if (bl) { bl.style.top = "auto"; bl.style.bottom = pad + "px"; }
  const br = root.querySelector(".hudBR");
  if (br) { br.style.left = "auto"; br.style.top = "auto"; br.style.right = pad + "px"; br.style.bottom = pad + "px"; }

  // 右上 logo
  let logo = root.querySelector(".hudLogo");
  if (!logo) {
    logo = document.createElement("div");
    logo.className = "hudLogo";
    logo.style.cssText = "position:absolute;display:flex;align-items:center;gap:8px;font-family:system-ui,-apple-system,sans-serif;font-weight:600;font-size:15px;letter-spacing:0.5px;";
    root.appendChild(logo);
  }
  logo.style.right = (pad + 6) + "px";
  logo.style.top = (pad + 6) + "px";
  logo.style.opacity = ease;
  logo.style.transform = "translateY(" + (-6 * (1 - ease)) + "px)";
  logo.innerHTML = "";
  const dot = document.createElement("span");
  dot.style.cssText = "width:8px;height:8px;border-radius:50%;background:" + P.accentColor + ";box-shadow:0 0 8px " + P.accentColor + ";display:inline-block;";
  const txt = document.createElement("span");
  txt.style.cssText = "color:#fff;text-shadow:0 1px 3px rgba(0,0,0,0.6);";
  txt.textContent = P.logoText;
  logo.appendChild(dot);
  logo.appendChild(txt);

  // 底部时间码 / 帧号
  if (P.showTimecode) {
    let tc = root.querySelector(".hudTimecode");
    if (!tc) {
      tc = document.createElement("div");
      tc.className = "hudTimecode";
      tc.style.cssText = "position:absolute;font-family:ui-monospace,Menlo,Consolas,monospace;font-size:12px;letter-spacing:1px;color:" + P.frameColor + ";text-shadow:0 1px 2px rgba(0,0,0,0.6);";
      root.appendChild(tc);
    }
    tc.style.left = (pad + 6) + "px";
    tc.style.bottom = (pad + 6) + "px";
    tc.style.opacity = ease;

    const totalFrames = Math.floor(t * 24);
    const ff = String(totalFrames % 24).padStart(2, "0");
    const ss = String(Math.floor(t) % 60).padStart(2, "0");
    const mm = String(Math.floor(t / 60) % 60).padStart(2, "0");
    const hh = String(Math.floor(t / 3600)).padStart(2, "0");
    tc.textContent = "REC " + hh + ":" + mm + ":" + ss + ":" + ff;

    let rec = root.querySelector(".hudRec");
    if (!rec) {
      rec = document.createElement("div");
      rec.className = "hudRec";
      rec.style.cssText = "position:absolute;display:flex;align-items:center;gap:6px;font-family:ui-monospace,Menlo,Consolas,monospace;font-size:12px;letter-spacing:1px;color:" + P.frameColor + ";";
      root.appendChild(rec);
    }
    rec.style.right = (pad + 6) + "px";
    rec.style.bottom = (pad + 6) + "px";
    rec.style.opacity = ease;
    rec.innerHTML = "";
    const rdot = document.createElement("span");
    const blink = 0.5 + 0.5 * Math.sin(t * Math.PI * 2);
    rdot.style.cssText = "width:7px;height:7px;border-radius:50%;background:" + P.accentColor + ";opacity:" + (0.4 + 0.6 * blink) + ";display:inline-block;";
    const rtxt = document.createElement("span");
    rtxt.textContent = "REC";
    rec.appendChild(rdot);
    rec.appendChild(rtxt);
  } else {
    const tc = root.querySelector(".hudTimecode");
    if (tc) tc.style.display = "none";
    const rec = root.querySelector(".hudRec");
    if (rec) rec.style.display = "none";
  }
},
  },
  "trial_promptparseboard": {
    hold: 2.4,
    note: "promptParseBoard：把一句输入拆成成功/错误两张状态卡，可视化解析判定过程。（来源：规格卡 pt_13_shuangge_daima_dapian_promptParseBoard 按需转换）",
    apply: function apply(scene, seg, lt, t) {
  const DUR = 2.4;
  const accent = (seg && seg.accentColor) || '#ff5a1f';
  const promptText = (seg && (seg.text || seg.promptText)) || '';
  const showConnector = seg && seg.showConnector !== undefined ? !!seg.showConnector : true;

  let cardsData = [];
  try {
    const raw = seg && seg.cardsData;
    if (typeof raw === 'string') cardsData = JSON.parse(raw);
    else if (Array.isArray(raw)) cardsData = raw;
  } catch (e) { cardsData = []; }
  if (!Array.isArray(cardsData)) cardsData = [];

  // --- 幂等自建根容器 ---
  let root = scene.querySelector('.ppb-root');
  if (!root) {
    root = document.createElement('div');
    root.className = 'ppb-root';
    scene.appendChild(root);
  }
  root.style.cssText = [
    'position:absolute', 'inset:0', 'display:flex', 'flex-direction:column',
    'align-items:center', 'justify-content:center', 'gap:18px',
    'font-family:ui-monospace,SFMono-Regular,Menlo,monospace',
    'box-sizing:border-box', 'padding:24px', 'overflow:hidden'
  ].join(';');

  // --- 输入框 ---
  let input = root.querySelector('.ppb-input');
  if (!input) {
    input = document.createElement('div');
    input.className = 'ppb-input';
    root.appendChild(input);
  }
  const inputP = Math.min(1, Math.max(0, lt / 0.5));
  const inputEase = 1 - Math.pow(1 - inputP, 3);
  input.style.cssText = [
    'position:relative', 'width:min(560px,86%)', 'min-height:44px',
    'border:1px solid rgba(255,255,255,0.14)', 'border-radius:10px',
    'background:rgba(20,20,24,0.9)', 'color:#e8e8ea',
    'display:flex', 'align-items:center', 'padding:0 14px',
    'font-size:14px', 'letter-spacing:0.2px',
    'opacity:' + inputEase.toFixed(3),
    'transform:translateY(' + ((1 - inputEase) * -10).toFixed(2) + 'px)',
    'box-shadow:0 0 0 1px rgba(255,255,255,0.02) inset'
  ].join(';');

  let prompt = input.querySelector('.ppb-prompt');
  if (!prompt) {
    prompt = document.createElement('span');
    prompt.className = 'ppb-prompt';
    input.appendChild(prompt);
  }
  prompt.style.cssText = 'white-space:nowrap;overflow:hidden;text-overflow:ellipsis;flex:1;';
  prompt.textContent = promptText;

  // 光标
  let caret = input.querySelector('.ppb-caret');
  if (!caret) {
    caret = document.createElement('span');
    caret.className = 'ppb-caret';
    input.appendChild(caret);
  }
  const blink = (Math.sin(lt * Math.PI * 4) > 0) ? 1 : 0.15;
  caret.style.cssText = [
    'display:inline-block', 'width:8px', 'height:16px',
    'background:' + accent, 'border-radius:2px',
    'opacity:' + (lt < 0.5 ? 0 : blink.toFixed(2)),
    'margin-left:2px', 'flex:none'
  ].join(';');

  // --- 连线层 ---
  let conn = root.querySelector('.ppb-conn');
  if (!conn) {
    conn = document.createElement('div');
    conn.className = 'ppb-conn';
    root.appendChild(conn);
  }
  const connP = Math.min(1, Math.max(0, (lt - 0.5) / 0.4));
  const connEase = 1 - Math.pow(1 - connP, 3);
  conn.style.cssText = [
    'position:relative', 'width:min(560px,86%)', 'height:26px',
    'opacity:' + (showConnector ? connEase.toFixed(3) : '0'),
    'pointer-events:none'
  ].join(';');

  // 用两个伪元素画分叉：用真实子元素更稳
  let forkL = conn.querySelector('.ppb-fork-l');
  let forkR = conn.querySelector('.ppb-fork-r');
  if (!forkL) { forkL = document.createElement('div'); forkL.className = 'ppb-fork-l'; conn.appendChild(forkL); }
  if (!forkR) { forkR = document.createElement('div'); forkR.className = 'ppb-fork-r'; conn.appendChild(forkR); }
  const forkStyle = (dir) => [
    'position:absolute', 'top:0', 'width:1px', 'height:100%',
    'background:' + accent, 'opacity:0.75',
    'transform-origin:top center',
    'transform:scaleY(' + connEase.toFixed(3) + ')',
    dir === 'l' ? 'left:25%' : 'right:25%'
  ].join(';');
  forkL.style.cssText = forkStyle('l');
  forkR.style.cssText = forkStyle('r');

  // --- 卡片区 ---
  let cardsWrap = root.querySelector('.ppb-cards');
  if (!cardsWrap) {
    cardsWrap = document.createElement('div');
    cardsWrap.className = 'ppb-cards';
    root.appendChild(cardsWrap);
  }
  cardsWrap.style.cssText = [
    'display:grid', 'grid-template-columns:repeat(' + Math.max(1, cardsData.length) + ',1fr)',
    'gap:16px', 'width:min(560px,86%)', 'align-items:stretch'
  ].join(';');

  // 清理多余卡片
  const existing = cardsWrap.querySelectorAll('.ppb-card');
  for (let i = existing.length - 1; i >= cardsData.length; i--) {
    existing[i].remove();
  }

  cardsData.forEach((c, i) => {
    let card = cardsWrap.children[i];
    if (!card) {
      card = document.createElement('div');
      card.className = 'ppb-card';
      cardsWrap.appendChild(card);
    }
    const isOk = c && c.status === 'ok';
    const statusColor = isOk ? '#3ecf8e' : accent;
    const start = 0.9 + i * 0.35;
    const p = Math.min(1, Math.max(0, (lt - start) / 0.6));
    const e = 1 - Math.pow(1 - p, 3);

    card.style.cssText = [
      'position:relative', 'border-radius:10px',
      'background:rgba(24,24,28,0.92)',
      'border:1px solid rgba(255,255,255,0.10)',
      'padding:12px 14px 12px 18px',
      'opacity:' + e.toFixed(3),
      'transform:translateY(' + ((1 - e) * 16).toFixed(2) + 'px) scale(' + (0.96 + 0.04 * e).toFixed(3) + ')',
      'box-shadow:0 6px 24px rgba(0,0,0,0.35)',
      'overflow:hidden', 'min-height:84px',
      'display:flex', 'flex-direction:column', 'gap:6px'
    ].join(';');

    // 左侧状态色条
    let bar = card.querySelector('.ppb-bar');
    if (!bar) {
      bar = document.createElement('div');
      bar.className = 'ppb-bar';
      card.appendChild(bar);
    }
    bar.style.cssText = [
      'position:absolute', 'left:0', 'top:0', 'bottom:0', 'width:4px',
      'background:' + statusColor,
      'transform-origin:top center',
      'transform:scaleY(' + e.toFixed(3) + ')'
    ].join(';');

    // label
    let label = card.querySelector('.ppb-label');
    if (!label) {
      label = document.createElement('div');
      label.className = 'ppb-label';
      card.appendChild(label);
    }
    label.style.cssText = [
      'font-size:10px', 'letter-spacing:1px', 'text-transform:uppercase',
      'color:' + statusColor, 'opacity:' + (0.5 + 0.5 * e).toFixed(2),
      'font-weight:600'
    ].join(';');
    label.textContent = (c && c.label) || (isOk ? 'OK' : 'ERR');

    // title
    let title = card.querySelector('.ppb-title');
    if (!title) {
      title = document.createElement('div');
      title.className = 'ppb-title';
      card.appendChild(title);
    }
    title.style.cssText = [
      'font-size:14px', 'color:#f2f2f4', 'font-weight:600',
      'line-height:1.35', 'opacity:' + e.toFixed(3)
    ].join(';');
    title.textContent = (c && c.title) || '';

    // meta
    let meta = card.querySelector('.ppb-meta');
    if (!meta) {
      meta = document.createElement('div');
      meta.className = 'ppb-meta';
      card.appendChild(meta);
    }
    meta.style.cssText = [
      'font-size:11px', 'color:rgba(255,255,255,0.55)',
      'line-height:1.4', 'opacity:' + (0.3 + 0.7 * e).toFixed(3)
    ].join(';');
    meta.textContent = (c && c.meta) || '';
  });
},
  },
  "trial_oscilloscopewaveform": {
    hold: 2.4,
    note: "oscilloscopeWaveform：把声音或公式变成示波器测量图形，强化代码生成感。（来源：规格卡 pt_13_shuangge_daima_dapian_oscilloscopeWaveform 按需转换）",
    apply: function apply(scene, seg, lt, t) {
  const DUR = 2.4;
  const p = Math.min(1, Math.max(0, lt / DUR));
  const ease = 1 - Math.pow(1 - p, 3);

  const params = (seg && seg.params) || {};
  const formula = (seg && seg.text) || params.formula || "tanh(2 sin(2πf dt))·e^(-t/τ)";
  const startFreqHz = typeof params.startFreqHz === "number" ? params.startFreqHz : 238;
  const endFreqHz = typeof params.endFreqHz === "number" ? params.endFreqHz : 49;
  const glowColor = params.glowColor || "#ff5a1f";

  // ---- 幂等自建容器 ----
  let root = scene.querySelector(".oscilloscopeWaveform");
  if (!root) {
    root = document.createElement("div");
    root.className = "oscilloscopeWaveform";
    root.style.position = "absolute";
    root.style.inset = "0";
    root.style.overflow = "hidden";
    root.style.background = "#0a0a0c";
    root.style.borderRadius = "6px";
    scene.appendChild(root);
  }
  root.style.opacity = String(ease);

  // ---- canvas ----
  let canvas = root.querySelector("canvas");
  if (!canvas) {
    canvas = document.createElement("canvas");
    canvas.style.position = "absolute";
    canvas.style.inset = "0";
    canvas.style.width = "100%";
    canvas.style.height = "100%";
    root.appendChild(canvas);
  }

  const W = root.clientWidth || 640;
  const H = root.clientHeight || 360;
  const dpr = window.devicePixelRatio || 1;
  if (canvas.width !== Math.round(W * dpr) || canvas.height !== Math.round(H * dpr)) {
    canvas.width = Math.round(W * dpr);
    canvas.height = Math.round(H * dpr);
  }
  const ctx = canvas.getContext("2d");
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, W, H);

  // ---- 网格 ----
  const padX = 24, padY = 24;
  const gw = W - padX * 2, gh = H - padY * 2;
  const midY = padY + gh / 2;

  ctx.strokeStyle = "rgba(255,255,255,0.06)";
  ctx.lineWidth = 1;
  const cols = 12, rows = 6;
  for (let i = 0; i <= cols; i++) {
    const x = padX + (gw / cols) * i;
    ctx.beginPath();
    ctx.moveTo(x, padY);
    ctx.lineTo(x, padY + gh);
    ctx.stroke();
  }
  for (let j = 0; j <= rows; j++) {
    const y = padY + (gh / rows) * j;
    ctx.beginPath();
    ctx.moveTo(padX, y);
    ctx.lineTo(padX + gw, y);
    ctx.stroke();
  }
  // 中轴
  ctx.strokeStyle = "rgba(255,255,255,0.14)";
  ctx.beginPath();
  ctx.moveTo(padX, midY);
  ctx.lineTo(padX + gw, midY);
  ctx.stroke();

  // ---- 波形 ----
  const N = 480;
  const reveal = ease; // 从左到右扫描
  const amp = gh * 0.36;

  ctx.save();
  ctx.shadowBlur = 14;
  ctx.shadowColor = glowColor;
  ctx.strokeStyle = glowColor;
  ctx.lineWidth = 2;
  ctx.lineJoin = "round";
  ctx.lineCap = "round";
  ctx.beginPath();

  let started = false;
  for (let i = 0; i <= N; i++) {
    const u = i / N;
    if (u > reveal) break;
    const x = padX + gw * u;
    // 频率从左到右由 startFreqHz 渐变到 endFreqHz
    const freq = startFreqHz + (endFreqHz - startFreqHz) * u;
    // 相位累积（近似积分）
    const phase = 2 * Math.PI * (startFreqHz * u + (endFreqHz - startFreqHz) * u * u / 2) / 100;
    const env = Math.exp(-u * 2.2);
    const y = midY - Math.tanh(2 * Math.sin(phase)) * env * amp;
    if (!started) {
      ctx.moveTo(x, y);
      started = true;
    } else {
      ctx.lineTo(x, y);
    }
  }
  ctx.stroke();
  ctx.restore();

  // 扫描光点
  if (reveal < 1) {
    const sx = padX + gw * reveal;
    ctx.save();
    ctx.shadowBlur = 18;
    ctx.shadowColor = glowColor;
    ctx.fillStyle = glowColor;
    ctx.beginPath();
    ctx.arc(sx, midY, 3.5, 0, Math.PI * 2);
    ctx.fill();
    ctx.restore();
  }

  // ---- 频率标注 ----
  ctx.save();
  ctx.fillStyle = glowColor;
  ctx.font = "11px ui-monospace, monospace";
  ctx.textBaseline = "top";
  ctx.globalAlpha = 0.85 * ease;
  ctx.fillText(startFreqHz + " Hz", padX + 2, padY + 2);
  ctx.textAlign = "right";
  ctx.fillText(endFreqHz + " Hz", padX + gw - 2, padY + 2);
  ctx.restore();

  // ---- 公式文本 ----
  ctx.save();
  ctx.fillStyle = "rgba(255,255,255,0.72)";
  ctx.font = "12px ui-monospace, monospace";
  ctx.textAlign = "right";
  ctx.textBaseline = "bottom";
  ctx.globalAlpha = 0.9 * ease;
  ctx.fillText(formula, padX + gw - 2, padY + gh - 2);
  ctx.restore();
},
  },
  "trial_giantnumberstomp": {
    hold: 2.4,
    note: "giantNumberStomp：用满版纯色和超大数字做节拍重音，强调章节节点。（来源：规格卡 pt_13_shuangge_daima_dapian_giantNumberStomp 按需转换）",
    apply: function apply(scene, seg, lt, t) {
  const params = (seg && seg.params) || {};
  const value = params.value != null ? String(params.value) : (seg && (seg.text || seg.headline)) ? String(seg.text || seg.headline) : '8';
  const bgColor = params.bgColor || '#ef4a12';
  const fgColor = params.fgColor || '#0b0b0b';
  const totalSteps = typeof params.totalSteps === 'number' ? params.totalSteps : 8;

  const DUR = 2.4;

  // 容器
  let root = scene.querySelector('.giantNumberStomp');
  if (!root) {
    root = document.createElement('div');
    root.className = 'giantNumberStomp';
    scene.appendChild(root);
  }
  root.style.cssText = `
    position:absolute;inset:0;display:flex;flex-direction:column;
    align-items:center;justify-content:center;
    background:${bgColor};overflow:hidden;
    font-family:Helvetica,Arial,sans-serif;
  `;

  // 巨字
  let num = root.querySelector('.gns-num');
  if (!num) {
    num = document.createElement('div');
    num.className = 'gns-num';
    root.appendChild(num);
  }
  num.textContent = value;
  num.style.cssText = `
    color:${fgColor};
    font-size:min(58vw,58vh);
    font-weight:900;
    line-height:0.9;
    letter-spacing:-0.04em;
    transform-origin:50% 50%;
    will-change:transform,opacity;
    user-select:none;
  `;

  // 分页方块
  let dots = root.querySelector('.gns-dots');
  if (!dots) {
    dots = document.createElement('div');
    dots.className = 'gns-dots';
    root.appendChild(dots);
  }
  dots.style.cssText = `
    position:absolute;bottom:6%;left:50%;transform:translateX(-50%);
    display:flex;gap:10px;
  `;
  if (dots.children.length !== totalSteps) {
    dots.innerHTML = '';
    for (let i = 0; i < totalSteps; i++) {
      const d = document.createElement('div');
      d.style.cssText = `
        width:14px;height:14px;border-radius:2px;
        background:${fgColor};opacity:0.35;
      `;
      dots.appendChild(d);
    }
  }
  const activeIdx = Math.min(totalSteps - 1, Math.max(0, Math.floor((lt / DUR) * totalSteps)));
  for (let i = 0; i < dots.children.length; i++) {
    const d = dots.children[i];
    if (i === activeIdx) {
      d.style.background = bgColor;
      d.style.border = `2px solid ${fgColor}`;
      d.style.opacity = '1';
      d.style.transform = 'scale(1.15)';
    } else {
      d.style.background = fgColor;
      d.style.border = 'none';
      d.style.opacity = '0.35';
      d.style.transform = 'scale(1)';
    }
  }

  // 入场节拍缩放：0~0.5s 从 0.6 弹到 1.08，0.5~0.9 回落到 1，之后轻微脉动
  let scale, opacity;
  if (lt < 0.5) {
    const p = lt / 0.5;
    const e = 1 - Math.pow(1 - p, 3);
    scale = 0.6 + e * 0.48;
    opacity = Math.min(1, p * 1.6);
  } else if (lt < 0.9) {
    const p = (lt - 0.5) / 0.4;
    scale = 1.08 - p * 0.08;
    opacity = 1;
  } else {
    const p = (lt - 0.9) / (DUR - 0.9);
    scale = 1 + Math.sin(p * Math.PI * 2) * 0.015;
    opacity = 1;
  }

  num.style.transform = `scale(${scale})`;
  num.style.opacity = String(opacity);
},
  },
  "trial_megavaluegauge": {
    hold: 2.4,
    note: "megaValueGauge：用仪表式巨字、刻度和光条表现数值逼近/超出上限的高潮。（来源：规格卡 pt_13_shuangge_daima_dapian_megaValueGauge 按需转换）",
    apply: function apply(scene, seg, lt, t) {
  const DUR = 2.4;
  const p = Math.min(1, Math.max(0, lt / DUR));
  const ease = 1 - Math.pow(1 - p, 3);

  const labelText = seg.text || seg.headline || '震撼度 SHOCK';
  const value = typeof seg.value === 'number' ? seg.value : 0.97;
  const maxValue = typeof seg.maxValue === 'number' ? seg.maxValue : 1;
  const overflow = !!seg.overflow;
  const accent = seg.accentColor || '#ff6a00';
  const neutral = '#e8e8e8';

  let root = scene.querySelector('.megaValueGauge');
  if (!root) {
    root = document.createElement('div');
    root.className = 'megaValueGauge';
    root.style.cssText = 'position:absolute;inset:0;display:flex;flex-direction:column;align-items:center;justify-content:center;overflow:hidden;font-family:system-ui,-apple-system,sans-serif;';
    scene.appendChild(root);
  }

  let label = root.querySelector('.mvg-label');
  if (!label) {
    label = document.createElement('div');
    label.className = 'mvg-label';
    label.style.cssText = 'font-size:14px;letter-spacing:0.3em;color:#9a9a9a;text-transform:uppercase;margin-bottom:8px;opacity:0;transform:translateY(-8px);';
    root.appendChild(label);
  }
  label.textContent = labelText;
  label.style.opacity = String(ease);
  label.style.transform = 'translateY(' + (-8 * (1 - ease)) + 'px)';

  let gaugeWrap = root.querySelector('.mvg-gauge');
  if (!gaugeWrap) {
    gaugeWrap = document.createElement('div');
    gaugeWrap.className = 'mvg-gauge';
    gaugeWrap.style.cssText = 'position:relative;display:flex;align-items:center;justify-content:center;';
    root.appendChild(gaugeWrap);
  }

  let ticks = gaugeWrap.querySelector('.mvg-ticks');
  if (!ticks) {
    ticks = document.createElement('div');
    ticks.className = 'mvg-ticks';
    ticks.style.cssText = 'position:absolute;left:-28px;top:50%;transform:translateY(-50%);display:flex;flex-direction:column;gap:4px;';
    gaugeWrap.appendChild(ticks);
  }
  const TICK_N = 12;
  if (ticks.childElementCount !== TICK_N) {
    ticks.innerHTML = '';
    for (let i = 0; i < TICK_N; i++) {
      const tk = document.createElement('div');
      tk.style.cssText = 'height:2px;background:' + neutral + ';border-radius:1px;';
      ticks.appendChild(tk);
    }
  }
  const tickEls = ticks.children;
  const litCount = Math.round(ease * TICK_N);
  for (let i = 0; i < TICK_N; i++) {
    const lit = i < litCount;
    tickEls[i].style.width = (lit ? 18 : 10) + 'px';
    tickEls[i].style.background = lit ? accent : neutral;
    tickEls[i].style.opacity = String(lit ? 1 : 0.35);
  }

  let big = gaugeWrap.querySelector('.mvg-big');
  if (!big) {
    big = document.createElement('div');
    big.className = 'mvg-big';
    big.style.cssText = 'font-size:96px;font-weight:800;line-height:1;color:#fff;font-variant-numeric:tabular-nums;position:relative;z-index:2;';
    gaugeWrap.appendChild(big);
  }
  const shown = value * ease;
  big.textContent = shown.toFixed(2);
  big.style.textShadow = '0 0 ' + (24 * ease) + 'px ' + accent;
  big.style.transform = 'scale(' + (0.85 + 0.15 * ease) + ')';

  let bar = root.querySelector('.mvg-bar');
  if (!bar) {
    bar = document.createElement('div');
    bar.className = 'mvg-bar';
    bar.style.cssText = 'position:relative;width:220px;height:6px;border-radius:3px;background:rgba(255,255,255,0.08);margin-top:18px;overflow:hidden;';
    root.appendChild(bar);
  }
  let fill = bar.querySelector('.mvg-fill');
  if (!fill) {
    fill = document.createElement('div');
    fill.className = 'mvg-fill';
    fill.style.cssText = 'position:absolute;left:0;top:0;bottom:0;border-radius:3px;';
    bar.appendChild(fill);
  }
  const ratio = Math.min(1, Math.max(0, shown / (maxValue || 1)));
  fill.style.width = (ratio * 100) + '%';
  fill.style.background = accent;
  fill.style.boxShadow = '0 0 ' + (12 * ease) + 'px ' + accent;

  let stamp = root.querySelector('.mvg-stamp');
  if (overflow) {
    if (!stamp) {
      stamp = document.createElement('div');
      stamp.className = 'mvg-stamp';
      stamp.style.cssText = 'position:absolute;top:50%;left:50%;font-size:22px;font-weight:900;letter-spacing:0.2em;color:' + accent + ';border:3px solid ' + accent + ';padding:6px 14px;border-radius:6px;transform:translate(-50%,-50%) rotate(-12deg);opacity:0;pointer-events:none;z-index:3;';
      root.appendChild(stamp);
    }
    stamp.textContent = 'OVERFLOW';
    const sp = Math.min(1, Math.max(0, (lt - 1.2) / 0.6));
    stamp.style.opacity = String(sp);
    stamp.style.transform = 'translate(-50%,-50%) rotate(-12deg) scale(' + (0.6 + 0.4 * sp) + ')';
  } else if (stamp) {
    stamp.remove();
  }

  let ghost = root.querySelector('.mvg-ghost');
  if (overflow) {
    if (!ghost) {
      ghost = document.createElement('div');
      ghost.className = 'mvg-ghost';
      ghost.style.cssText = 'position:absolute;inset:0;pointer-events:none;z-index:1;overflow:hidden;';
      root.appendChild(ghost);
    }
    const gp = Math.min(1, Math.max(0, (lt - 1.0) / 1.0));
    if (ghost.dataset.built !== '1') {
      ghost.dataset.built = '1';
      ghost.innerHTML = '';
      for (let i = 0; i < 14; i++) {
        const g = document.createElement('div');
        const x = (i * 37) % 100;
        const y = (i * 53) % 100;
        g.style.cssText = 'position:absolute;font-size:' + (18 + (i % 4) * 10) + 'px;font-weight:700;color:' + accent + ';opacity:0;left:' + x + '%;top:' + y + '%;';
        g.textContent = (value * (1 + i * 0.05)).toFixed(2);
        ghost.appendChild(g);
      }
    }
    const kids = ghost.children;
    for (let i = 0; i < kids.length; i++) {
      const local = Math.min(1, Math.max(0, (gp - i * 0.03) / 0.5));
      kids[i].style.opacity = String(local * 0.35);
      kids[i].style.transform = 'translate(' + (i % 2 ? 1 : -1) * (6 * local) + 'px,' + (-4 * local) + 'px)';
    }
  } else if (ghost) {
    ghost.remove();
  }
},
  },
  "trial_neonellipsering": {
    hold: 2.4,
    note: "neonEllipseRing：为暗背景提供品牌化动态装饰，解决空背景单调问题（来源：规格卡 pt_15_teheidong_opus_vibe_neonEllipseRing 按需转换）",
    apply: function apply(scene, seg, lt, t) {
  const P = {
    ringColor: (seg && seg.ringColor) || '#39ff14',
    ringCount: (seg && seg.ringCount) || 8,
    glowBlur: (seg && seg.glowBlur) || 12,
    positionSide: (seg && seg.positionSide) || 'right'
  };
  const DUR = 2.4;
  const p = Math.max(0, Math.min(1, lt / DUR));
  const ease = 1 - Math.pow(1 - p, 3);

  let root = scene.querySelector('[data-neon-ellipse-ring]');
  if (!root) {
    root = document.createElement('div');
    root.setAttribute('data-neon-ellipse-ring', '1');
    root.style.position = 'absolute';
    root.style.top = '0';
    root.style.bottom = '0';
    root.style.width = '60%';
    root.style.pointerEvents = 'none';
    root.style.overflow = 'hidden';
    scene.appendChild(root);
  }
  root.style.left = P.positionSide === 'left' ? '0' : 'auto';
  root.style.right = P.positionSide === 'left' ? 'auto' : '0';

  const cx = P.positionSide === 'left' ? '20%' : '80%';
  const cy = '50%';

  const n = Math.max(1, Math.floor(P.ringCount));
  const baseW = 320;
  const baseH = 200;

  for (let i = 0; i < n; i++) {
    let el = root.querySelector('[data-ring="' + i + '"]');
    if (!el) {
      el = document.createElement('div');
      el.setAttribute('data-ring', String(i));
      el.style.position = 'absolute';
      el.style.borderStyle = 'solid';
      el.style.borderRadius = '50%';
      el.style.boxSizing = 'border-box';
      root.appendChild(el);
    }
    const stagger = i / n;
    const local = Math.max(0, Math.min(1, (p - stagger * 0.35) / (1 - stagger * 0.35)));
    const le = 1 - Math.pow(1 - local, 3);

    const scale = 0.6 + 0.4 * le;
    const w = baseW * (1 + i * 0.14) * scale;
    const h = baseH * (1 + i * 0.14) * scale;
    const rot = (i * 6) * (1 - le * 0.5);
    const alpha = 0.15 + 0.55 * le * (1 - i / (n + 2));

    el.style.width = w + 'px';
    el.style.height = h + 'px';
    el.style.left = 'calc(' + cx + ' - ' + (w / 2) + 'px)';
    el.style.top = 'calc(' + cy + ' - ' + (h / 2) + 'px)';
    el.style.borderWidth = (1 + (i % 2)) + 'px';
    el.style.borderColor = P.ringColor;
    el.style.opacity = String(alpha);
    el.style.transform = 'rotate(' + rot + 'deg)';
    el.style.filter = 'blur(' + (P.glowBlur * 0.15) + 'px) drop-shadow(0 0 ' + P.glowBlur + 'px ' + P.ringColor + ')';
    el.style.boxShadow = '0 0 ' + P.glowBlur + 'px ' + P.ringColor + ' inset, 0 0 ' + (P.glowBlur * 0.6) + 'px ' + P.ringColor;
  }
},
  },
  "trial_boldtitlewithbadge": {
    hold: 2.4,
    note: "boldTitleWithBadge：突出项目名与数据标签，第一时间抓取注意力（来源：规格卡 pt_15_teheidong_opus_vibe_boldTitleWithBadge 按需转换）",
    apply: function apply(scene, seg, lt, t) {
  const P = {
    titleText: (seg && (seg.headline || seg.text)) || '',
    badgeText: (seg && seg.bubbles && seg.bubbles[0]) || '',
    titleFontSize: 96,
    badgeBg: 'rgba(20,80,45,0.7)'
  };

  const DUR = 2.4;
  const ease = (x) => {
    x = Math.max(0, Math.min(1, x));
    return 1 - Math.pow(1 - x, 3);
  };
  const easeOutBack = (x) => {
    x = Math.max(0, Math.min(1, x));
    const c1 = 1.70158, c3 = c1 + 1;
    return 1 + c3 * Math.pow(x - 1, 3) + c1 * Math.pow(x - 1, 2);
  };

  // 容器
  let root = scene.querySelector('[data-role="boldTitleWithBadge"]');
  if (!root) {
    root = document.createElement('div');
    root.setAttribute('data-role', 'boldTitleWithBadge');
    scene.appendChild(root);
  }
  root.style.cssText = [
    'position:absolute',
    'inset:0',
    'display:flex',
    'flex-direction:column',
    'align-items:flex-start',
    'justify-content:center',
    'padding:0 8%',
    'box-sizing:border-box',
    'pointer-events:none',
    'font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Helvetica,Arial,sans-serif'
  ].join(';');

  // 徽章
  let badge = root.querySelector('[data-role="badge"]');
  if (!badge) {
    badge = document.createElement('div');
    badge.setAttribute('data-role', 'badge');
    root.appendChild(badge);
  }
  const badgeP = easeOutBack(lt / 0.6);
  const badgeAlpha = ease(lt / 0.5);
  badge.style.cssText = [
    'display:inline-block',
    'padding:8px 18px',
    'border-radius:999px',
    'background:' + P.badgeBg,
    'color:#fff',
    'font-size:20px',
    'font-weight:600',
    'letter-spacing:0.5px',
    'margin-bottom:18px',
    'backdrop-filter:blur(6px)',
    'transform:translateY(' + ((1 - badgeP) * -24) + 'px) scale(' + (0.6 + 0.4 * badgeP) + ')',
    'opacity:' + badgeAlpha,
    'white-space:nowrap'
  ].join(';');
  badge.textContent = P.badgeText;

  // 标题
  let title = root.querySelector('[data-role="title"]');
  if (!title) {
    title = document.createElement('div');
    title.setAttribute('data-role', 'title');
    root.appendChild(title);
  }
  const titleP = ease((lt - 0.25) / 0.9);
  const titleAlpha = ease((lt - 0.25) / 0.6);
  title.style.cssText = [
    'font-size:' + P.titleFontSize + 'px',
    'font-weight:900',
    'letter-spacing:-0.04em',
    'line-height:1.02',
    'color:#ffffff',
    'text-shadow:0 4px 24px rgba(0,0,0,0.35)',
    'transform:translateY(' + ((1 - titleP) * 40) + 'px)',
    'opacity:' + titleAlpha,
    'will-change:transform,opacity',
    'max-width:100%',
    'word-break:break-word'
  ].join(';');
  title.textContent = P.titleText;

  // 轻微呼吸收尾（确定性，基于 lt）
  const settle = Math.min(1, Math.max(0, (lt - 1.6) / 0.8));
  const breathe = 1 + 0.012 * Math.sin(settle * Math.PI) * (1 - settle);
  title.style.transform = 'translateY(' + ((1 - titleP) * 40) + 'px) scale(' + breathe + ')';
},
  },
  "trial_centeredmediaframe": {
    hold: 2.4,
    note: "centeredMediaFrame：嵌入录屏/参考素材，形成屏中屏展示结构（来源：规格卡 pt_15_teheidong_opus_vibe_centeredMediaFrame 按需转换）",
    apply: function apply(scene, seg, lt, t) {
  const params = {
    mediaUrl: (seg && (seg.mediaUrl || seg.media || seg.src)) || "",
    cornerRadius: 16,
    glowColor: "rgba(57,255,20,0.25)",
    frameScale: 0.85
  };
  if (seg && seg.params) {
    if (typeof seg.params.cornerRadius === "number") params.cornerRadius = seg.params.cornerRadius;
    if (typeof seg.params.glowColor === "string") params.glowColor = seg.params.glowColor;
    if (typeof seg.params.frameScale === "number") params.frameScale = seg.params.frameScale;
    if (typeof seg.params.mediaUrl === "string") params.mediaUrl = seg.params.mediaUrl;
  }

  const DUR = 2.4;
  const p = Math.max(0, Math.min(1, lt / DUR));
  const ease = 1 - Math.pow(1 - p, 3);

  let root = scene.querySelector(".cmf-root");
  if (!root) {
    root = document.createElement("div");
    root.className = "cmf-root";
    root.style.position = "absolute";
    root.style.inset = "0";
    root.style.display = "flex";
    root.style.alignItems = "center";
    root.style.justifyContent = "center";
    root.style.overflow = "hidden";
    scene.appendChild(root);
  }

  let dim = root.querySelector(".cmf-dim");
  if (!dim) {
    dim = document.createElement("div");
    dim.className = "cmf-dim";
    dim.style.position = "absolute";
    dim.style.inset = "0";
    dim.style.background = "#000";
    dim.style.pointerEvents = "none";
    root.appendChild(dim);
  }
  dim.style.opacity = String(0.55 * ease);

  let card = root.querySelector(".cmf-card");
  if (!card) {
    card = document.createElement("div");
    card.className = "cmf-card";
    card.style.position = "relative";
    card.style.overflow = "hidden";
    card.style.background = "#0b0f0b";
    card.style.willChange = "transform, opacity, box-shadow";
    root.appendChild(card);
  }

  const scale = params.frameScale * (0.9 + 0.1 * ease);
  const opacity = ease;
  const radius = params.cornerRadius;
  const glow = params.glowColor;

  card.style.width = "min(78%, 900px)";
  card.style.aspectRatio = "16 / 9";
  card.style.borderRadius = radius + "px";
  card.style.transform = "scale(" + scale.toFixed(4) + ")";
  card.style.opacity = String(opacity);
  card.style.boxShadow =
    "0 0 " + (18 + 26 * ease).toFixed(1) + "px " + glow +
    ", 0 0 " + (40 + 60 * ease).toFixed(1) + "px " + glow +
    ", 0 12px 40px rgba(0,0,0,0.6)";

  let media = card.querySelector(".cmf-media");
  if (!media) {
    media = document.createElement("div");
    media.className = "cmf-media";
    media.style.position = "absolute";
    media.style.inset = "0";
    media.style.display = "flex";
    media.style.alignItems = "center";
    media.style.justifyContent = "center";
    media.style.color = "#9fe89f";
    media.style.fontFamily = "system-ui, sans-serif";
    media.style.fontSize = "14px";
    media.style.letterSpacing = "0.08em";
    card.appendChild(media);
  }

  if (params.mediaUrl) {
    let img = media.querySelector("img, video");
    const isVideo = /\.(mp4|webm|mov|m4v)(\?|$)/i.test(params.mediaUrl);
    if (!img || (isVideo && img.tagName !== "VIDEO") || (!isVideo && img.tagName !== "IMG")) {
      if (img) img.remove();
      img = document.createElement(isVideo ? "video" : "img");
      img.style.width = "100%";
      img.style.height = "100%";
      img.style.objectFit = "cover";
      img.style.display = "block";
      if (isVideo) {
        img.muted = true;
        img.playsInline = true;
        img.loop = true;
        img.autoplay = true;
      }
      img.src = params.mediaUrl;
      media.appendChild(img);
    } else if (img.src !== params.mediaUrl) {
      img.src = params.mediaUrl;
    }
    media.style.background = "transparent";
  } else {
    const existing = media.querySelector("img, video");
    if (existing) existing.remove();
    media.style.background =
      "repeating-linear-gradient(45deg, #0e140e 0 12px, #0a0f0a 12px 24px)";
    if (!media.dataset.placeholder) {
      media.dataset.placeholder = "1";
      media.textContent = (seg && (seg.headline || seg.text)) ? String(seg.headline || seg.text) : "";
    }
  }

  let ring = card.querySelector(".cmf-ring");
  if (!ring) {
    ring = document.createElement("div");
    ring.className = "cmf-ring";
    ring.style.position = "absolute";
    ring.style.inset = "0";
    ring.style.borderRadius = "inherit";
    ring.style.pointerEvents = "none";
    ring.style.border = "1px solid " + glow;
    ring.style.boxSizing = "border-box";
    card.appendChild(ring);
  }
  ring.style.opacity = String(0.35 + 0.45 * ease);
  ring.style.borderRadius = radius + "px";
},
  },
  "trial_casegridgallery": {
    hold: 2.4,
    note: "caseGridGallery：多案例卡片并列，高密度展示能力覆盖范围（来源：规格卡 pt_15_teheidong_opus_vibe_caseGridGallery 按需转换）",
    apply: function apply(scene, seg, lt, t) {
  const P = {
    columnCount: 2,
    gap: 18,
    dimLevel: 0.35,
    cardRadius: 8,
    accentColor: '#4a90e2'
  };
  const params = (seg && seg.params) || {};
  const columnCount = Math.max(1, Math.round(params.columnCount != null ? params.columnCount : P.columnCount));
  const gap = params.gap != null ? params.gap : P.gap;
  const dimLevel = params.dimLevel != null ? params.dimLevel : P.dimLevel;
  const cardRadius = params.cardRadius != null ? params.cardRadius : P.cardRadius;
  const accent = params.accentColor || P.accentColor;

  // 幂等根容器
  let root = scene.querySelector('.caseGridGallery-root');
  if (!root) {
    root = document.createElement('div');
    root.className = 'caseGridGallery-root';
    scene.appendChild(root);
  }
  root.style.position = 'absolute';
  root.style.inset = '0';
  root.style.display = 'grid';
  root.style.gridTemplateColumns = 'repeat(' + columnCount + ', 1fr)';
  root.style.gap = gap + 'px';
  root.style.padding = gap + 'px';
  root.style.boxSizing = 'border-box';
  root.style.alignContent = 'center';
  root.style.justifyContent = 'center';
  root.style.overflow = 'hidden';

  // 卡片数据：优先 seg.bubbles / seg.form / seg.text
  let items = [];
  if (Array.isArray(seg && seg.bubbles) && seg.bubbles.length) {
    items = seg.bubbles.map(function (b, i) {
      if (typeof b === 'string') return { title: b, sub: '' };
      return { title: (b && (b.title || b.text || b.label)) || ('案例 ' + (i + 1)), sub: (b && (b.sub || b.desc)) || '' };
    });
  } else if (Array.isArray(seg && seg.form) && seg.form.length) {
    items = seg.form.map(function (f, i) {
      if (typeof f === 'string') return { title: f, sub: '' };
      return { title: (f && (f.title || f.label || f.text)) || ('案例 ' + (i + 1)), sub: (f && (f.sub || f.desc)) || '' };
    });
  } else if (seg && typeof seg.text === 'string' && seg.text.trim()) {
    items = seg.text.split(/[，,、\n]/).filter(function (s) { return s.trim(); }).map(function (s) {
      return { title: s.trim(), sub: '' };
    });
  }
  if (!items.length) {
    items = [{ title: '案例 A', sub: '' }, { title: '案例 B', sub: '' }, { title: '案例 C', sub: '' }, { title: '案例 D', sub: '' }];
  }

  // 卡片数量与列数匹配：至少填满一行
  const total = items.length;

  // 高亮索引：随时间轮转（确定性）
  const cycle = 2.4;
  const phase = Math.min(1, Math.max(0, lt / cycle));
  const highlightIdx = Math.floor((lt / (cycle / Math.max(1, total))) % total);

  // 幂等卡片
  const existing = root.querySelectorAll('.caseGridGallery-card');
  // 清理多余
  for (let i = existing.length - 1; i >= total; i--) {
    root.removeChild(existing[i]);
  }
  for (let i = 0; i < total; i++) {
    let card = existing[i];
    if (!card) {
      card = document.createElement('div');
      card.className = 'caseGridGallery-card';
      card.style.position = 'relative';
      card.style.borderRadius = cardRadius + 'px';
      card.style.overflow = 'hidden';
      card.style.display = 'flex';
      card.style.flexDirection = 'column';
      card.style.justifyContent = 'center';
      card.style.alignItems = 'flex-start';
      card.style.padding = '14px 16px';
      card.style.boxSizing = 'border-box';
      card.style.minHeight = '64px';
      card.style.transition = 'none';
      const titleEl = document.createElement('div');
      titleEl.className = 'caseGridGallery-title';
      titleEl.style.fontSize = '15px';
      titleEl.style.fontWeight = '600';
      titleEl.style.lineHeight = '1.3';
      titleEl.style.color = '#fff';
      titleEl.style.whiteSpace = 'nowrap';
      titleEl.style.overflow = 'hidden';
      titleEl.style.textOverflow = 'ellipsis';
      titleEl.style.maxWidth = '100%';
      const subEl = document.createElement('div');
      subEl.className = 'caseGridGallery-sub';
      subEl.style.fontSize = '11px';
      subEl.style.marginTop = '4px';
      subEl.style.color = 'rgba(255,255,255,0.7)';
      subEl.style.whiteSpace = 'nowrap';
      subEl.style.overflow = 'hidden';
      subEl.style.textOverflow = 'ellipsis';
      subEl.style.maxWidth = '100%';
      card.appendChild(titleEl);
      card.appendChild(subEl);
      root.appendChild(card);
    }
    const titleEl = card.querySelector('.caseGridGallery-title');
    const subEl = card.querySelector('.caseGridGallery-sub');
    const item = items[i];
    if (titleEl) titleEl.textContent = item.title;
    if (subEl) subEl.textContent = item.sub;

    // 入场进度：每张卡错峰 0.08s，总时长约 2.4s
    const stagger = 0.08;
    const dur = 0.6;
    const start = i * stagger;
    const p = Math.min(1, Math.max(0, (lt - start) / dur));
    const ease = 1 - Math.pow(1 - p, 3);

    // 高亮：轮转 + 入场时首卡高亮
    const isHi = (i === highlightIdx) || (lt < 0.4 && i === 0);
    const targetDim = isHi ? 1 : dimLevel;
    // 入场时从 dimLevel 过渡到目标
    const dim = dimLevel + (targetDim - dimLevel) * ease;

    const scale = 0.92 + 0.08 * ease;
    const ty = (1 - ease) * 12;

    card.style.opacity = String(dim);
    card.style.transform = 'translateY(' + ty.toFixed(2) + 'px) scale(' + scale.toFixed(3) + ')';
    card.style.background = isHi
      ? 'linear-gradient(135deg, ' + accent + ', rgba(74,144,226,0.55))'
      : 'rgba(255,255,255,0.06)';
    card.style.border = isHi
      ? '1px solid ' + accent
      : '1px solid rgba(255,255,255,0.12)';
    card.style.boxShadow = isHi
      ? '0 6px 18px rgba(74,144,226,0.35)'
      : '0 2px 6px rgba(0,0,0,0.25)';
    card.style.filter = isHi ? 'none' : 'saturate(0.6)';
  }
},
  },
  "trial_topchapternav": {
    hold: 2.4,
    note: "topChapterNav：让观众随时知道视频处于哪个章节，并看到整体结构。（来源：规格卡 pt_16_xiaodan_zimu_to_video_topChapterNav 按需转换）",
    apply: function apply(scene, seg, lt, t) {
  const params = {
    chapters: "章节1,章节2,章节3",
    activeIndex: 0,
    barHeight: 60,
    showDividers: true
  };
  // 从 seg 中读取可覆盖参数（若存在）
  if (seg && seg.params) {
    for (const k in params) {
      if (seg.params[k] !== undefined) params[k] = seg.params[k];
    }
  }
  const names = String(params.chapters).split(",").map(s => s.trim()).filter(Boolean);
  const activeIndex = Math.max(0, Math.min(names.length - 1, Number(params.activeIndex) || 0));
  const barHeight = Number(params.barHeight) || 60;
  const showDividers = params.showDividers !== false;

  // 幂等自建容器
  let root = scene.querySelector(".topChapterNav");
  if (!root) {
    root = document.createElement("div");
    root.className = "topChapterNav";
    scene.appendChild(root);
  }
  root.style.position = "fixed";
  root.style.top = "0";
  root.style.left = "0";
  root.style.width = "100%";
  root.style.height = barHeight + "px";
  root.style.display = "flex";
  root.style.alignItems = "stretch";
  root.style.boxSizing = "border-box";
  root.style.zIndex = "1000";
  root.style.background = "rgba(20,20,20,0.92)";
  root.style.overflow = "hidden";
  root.style.fontFamily = "system-ui, -apple-system, sans-serif";

  // 入场进度（0~1），约 2.4s
  const dur = 2.4;
  const p = Math.max(0, Math.min(1, lt / dur));
  const ease = 1 - Math.pow(1 - p, 3);
  root.style.opacity = String(ease);
  root.style.transform = "translateY(" + (-(1 - ease) * barHeight * 0.6) + "px)";

  // 构建/更新章节项
  const existing = root.querySelectorAll(".tcn-item");
  const need = names.length;
  // 清理多余
  for (let i = existing.length - 1; i >= need; i--) {
    existing[i].remove();
  }
  // 创建/更新
  for (let i = 0; i < need; i++) {
    let item = root.querySelector('.tcn-item[data-idx="' + i + '"]');
    if (!item) {
      item = document.createElement("div");
      item.className = "tcn-item";
      item.setAttribute("data-idx", String(i));
      item.style.position = "relative";
      item.style.flex = "1 1 0";
      item.style.display = "flex";
      item.style.alignItems = "center";
      item.style.justifyContent = "center";
      item.style.boxSizing = "border-box";
      item.style.padding = "0 12px";
      item.style.overflow = "hidden";
      item.style.whiteSpace = "nowrap";
      item.style.textOverflow = "ellipsis";
      item.style.fontSize = Math.max(11, Math.round(barHeight * 0.28)) + "px";
      item.style.transition = "none";
      root.appendChild(item);
    }
    // 分隔线
    if (showDividers && i > 0) {
      item.style.borderLeft = "1px solid rgba(255,255,255,0.55)";
    } else {
      item.style.borderLeft = "none";
    }
    // 高亮
    const isActive = i === activeIndex;
    item.style.background = isActive ? "rgba(255,255,255,0.16)" : "transparent";
    item.style.color = isActive ? "#ffffff" : "rgba(255,255,255,0.62)";
    item.style.fontWeight = isActive ? "600" : "400";
    // 逐项入场：错峰淡入
    const stagger = 0.12;
    const localP = Math.max(0, Math.min(1, (lt - i * stagger) / (dur - (need - 1) * stagger)));
    const localEase = 1 - Math.pow(1 - localP, 3);
    item.style.opacity = String(localEase);
    item.style.transform = "translateY(" + ((1 - localEase) * 8) + "px)";
    // 文案只取段数据
    const label = names[i];
    if (item.textContent !== label) item.textContent = label;
  }
},
  },
  "trial_glowbordercard": {
    hold: 2.4,
    note: "glowBorderCard：把一组要点装进统一容器，并用描边颜色区分类别。（来源：规格卡 pt_16_xiaodan_zimu_to_video_glowBorderCard 按需转换）",
    apply: function apply(scene, seg, lt, t) {
  const P = {
    accentColor: (seg && seg.accentColor) || '#22D3EE',
    borderRadius: (seg && typeof seg.borderRadius === 'number') ? seg.borderRadius : 16,
    bgOpacity: (seg && typeof seg.bgOpacity === 'number') ? seg.bgOpacity : 0.35,
    glowIntensity: (seg && typeof seg.glowIntensity === 'number') ? seg.glowIntensity : 12
  };

  const DUR = 2.4;
  const p = Math.max(0, Math.min(1, lt / DUR));
  const ease = 1 - Math.pow(1 - p, 3);

  let card = scene.querySelector('.glowBorderCard');
  if (!card) {
    card = document.createElement('div');
    card.className = 'glowBorderCard';
    card.style.position = 'absolute';
    card.style.left = '50%';
    card.style.top = '50%';
    card.style.boxSizing = 'border-box';
    card.style.padding = '18px 22px';
    card.style.minWidth = '220px';
    card.style.maxWidth = '80%';
    card.style.color = '#E6F7FF';
    card.style.fontFamily = 'system-ui, -apple-system, "Segoe UI", sans-serif';
    card.style.fontSize = '15px';
    card.style.lineHeight = '1.5';
    card.style.overflow = 'hidden';
    card.style.willChange = 'transform, opacity, box-shadow';

    const inner = document.createElement('div');
    inner.className = 'glowBorderCard-inner';
    card.appendChild(inner);

    scene.appendChild(card);
  }

  const inner = card.querySelector('.glowBorderCard-inner');

  // 文案只取段数据
  const headline = (seg && (seg.headline || seg.head)) || '';
  const text = (seg && (seg.text || seg.body)) || '';
  const bubbles = (seg && Array.isArray(seg.bubbles)) ? seg.bubbles : null;

  let html = '';
  if (headline) {
    html += '<div class="gbc-head" style="font-weight:600;font-size:17px;margin-bottom:8px;color:' + P.accentColor + ';letter-spacing:0.5px;">' +
      escapeHtml(String(headline)) + '</div>';
  }
  if (bubbles && bubbles.length) {
    html += '<ul class="gbc-list" style="margin:0;padding-left:18px;">';
    for (let i = 0; i < bubbles.length; i++) {
      const b = bubbles[i];
      const label = typeof b === 'string' ? b : (b && (b.text || b.label)) || '';
      html += '<li style="margin:4px 0;">' + escapeHtml(String(label)) + '</li>';
    }
    html += '</ul>';
  } else if (text) {
    html += '<div class="gbc-text">' + escapeHtml(String(text)) + '</div>';
  }
  inner.innerHTML = html;

  // 入场：轻微上浮 + 缩放 + 淡入
  const translateY = (1 - ease) * 14;
  const scale = 0.96 + 0.04 * ease;
  const opacity = 0.15 + 0.85 * ease;

  // 外发光强度随入场渐强，并带轻微呼吸（确定性，基于 lt）
  const breathe = 0.5 + 0.5 * Math.sin(lt * Math.PI * 2 / 2.4);
  const glow = P.glowIntensity * (0.6 + 0.4 * ease) * (0.85 + 0.15 * breathe);

  card.style.borderRadius = P.borderRadius + 'px';
  card.style.background = 'rgba(10, 16, 24, ' + P.bgOpacity + ')';
  card.style.border = '1px solid ' + P.accentColor;
  card.style.boxShadow = '0 0 ' + glow.toFixed(2) + 'px ' + P.accentColor +
    ', 0 0 ' + (glow * 0.4).toFixed(2) + 'px ' + P.accentColor + ' inset';
  card.style.transform = 'translate(-50%, -50%) translateY(' + translateY.toFixed(2) + 'px) scale(' + scale.toFixed(3) + ')';
  card.style.opacity = opacity.toFixed(3);

  function escapeHtml(s) {
    return s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
  }
},
  },
  "trial_gradienttitletext": {
    hold: 2.4,
    note: "gradientTitleText：用渐变色超大标题制造开场冲击力和科技感。（来源：规格卡 pt_19_paomian_jianying_open_gradientTitleText 按需转换）",
    apply: function apply(scene, seg, lt, t) {
  const params = {
    text: (seg && (seg.text || seg.headline)) || "",
    fromColor: "#bff3ff",
    toColor: "#8b9cf0",
    fontSize: 120
  };

  let el = scene.querySelector(".gradient-title-text");
  if (!el) {
    el = document.createElement("div");
    el.className = "gradient-title-text";
    el.style.position = "absolute";
    el.style.left = "0";
    el.style.top = "0";
    el.style.width = "100%";
    el.style.height = "100%";
    el.style.display = "flex";
    el.style.alignItems = "center";
    el.style.justifyContent = "center";
    el.style.pointerEvents = "none";
    el.style.overflow = "hidden";
    el.style.whiteSpace = "nowrap";
    el.style.fontWeight = "800";
    el.style.letterSpacing = "-0.02em";
    el.style.lineHeight = "1";
    el.style.fontFamily = "system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif";
    scene.appendChild(el);
  }

  const dur = 2.4;
  const p = Math.max(0, Math.min(1, lt / dur));

  // 缓动
  const easeOut = 1 - Math.pow(1 - p, 3);
  const easeInOut = p < 0.5 ? 2 * p * p : 1 - Math.pow(-2 * p + 2, 2) / 2;

  // 入场：缩放 + 透明度 + 轻微上移
  const scale = 0.82 + 0.18 * easeOut;
  const opacity = Math.min(1, p * 1.6);
  const translateY = (1 - easeOut) * 40;

  // 渐变位置扫动（0 -> 100%）
  const gradPos = 20 + 80 * easeInOut;

  el.textContent = params.text;
  el.style.fontSize = params.fontSize + "px";
  el.style.opacity = String(opacity);
  el.style.transform = `translateY(${translateY}px) scale(${scale})`;
  el.style.backgroundImage = `linear-gradient(100deg, ${params.fromColor} 0%, ${params.toColor} 50%, ${params.fromColor} 100%)`;
  el.style.backgroundSize = "200% 100%";
  el.style.backgroundPosition = `${gradPos}% 0`;
  el.style.webkitBackgroundClip = "text";
  el.style.backgroundClip = "text";
  el.style.color = "transparent";
  el.style.webkitTextFillColor = "transparent";
  el.style.filter = `drop-shadow(0 0 ${18 * easeOut}px rgba(139,156,240,${0.35 * easeOut}))`;
},
  },
  "trial_hudframeoverlay": {
    hold: 2.4,
    note: "hudFrameOverlay：给实拍画面叠加摄像机取景框与元数据，营造纪实拍摄感（来源：规格卡 pt_20_river_nocut_hudFrameOverlay 按需转换）",
    apply: function apply(scene, seg, lt, t) {
  const P = {
    accentColor: '#E63946',
    showRec: true,
    metaItems: 'CAM A · DAY 01',
    cornerSize: 28
  };
  const params = (seg && seg.params) || {};
  const accent = params.accentColor || P.accentColor;
  const showRec = params.showRec !== undefined ? params.showRec : P.showRec;
  const metaItems = params.metaItems || P.metaItems;
  const cornerSize = params.cornerSize !== undefined ? params.cornerSize : P.cornerSize;

  const DUR = 2.4;
  const p = Math.max(0, Math.min(1, lt / DUR));
  const ease = 1 - Math.pow(1 - p, 3);

  let root = scene.querySelector('.hudFrameOverlay');
  if (!root) {
    root = document.createElement('div');
    root.className = 'hudFrameOverlay';
    root.style.cssText = 'position:absolute;inset:0;pointer-events:none;overflow:hidden;';
    scene.appendChild(root);
  }
  root.style.opacity = String(ease);

  const pad = 18;
  const cs = cornerSize;
  const lw = 2;

  const corners = [
    { pos: 'top:0;left:0;', h: 'top:0;left:0;width:' + cs + 'px;height:' + lw + 'px;', v: 'top:0;left:0;width:' + lw + 'px;height:' + cs + 'px;' },
    { pos: 'top:0;right:0;', h: 'top:0;right:0;width:' + cs + 'px;height:' + lw + 'px;', v: 'top:0;right:0;width:' + lw + 'px;height:' + cs + 'px;' },
    { pos: 'bottom:0;left:0;', h: 'bottom:0;left:0;width:' + cs + 'px;height:' + lw + 'px;', v: 'bottom:0;left:0;width:' + lw + 'px;height:' + cs + 'px;' },
    { pos: 'bottom:0;right:0;', h: 'bottom:0;right:0;width:' + cs + 'px;height:' + lw + 'px;', v: 'bottom:0;right:0;width:' + lw + 'px;height:' + cs + 'px;' }
  ];

  corners.forEach((c, i) => {
    let wrap = root.querySelector('.hudCorner' + i);
    if (!wrap) {
      wrap = document.createElement('div');
      wrap.className = 'hudCorner' + i;
      wrap.style.cssText = 'position:absolute;' + c.pos + 'width:' + cs + 'px;height:' + cs + 'px;';
      const h = document.createElement('div');
      h.className = 'hudCornerH' + i;
      h.style.cssText = 'position:absolute;' + c.h + 'background:' + accent + ';';
      const v = document.createElement('div');
      v.className = 'hudCornerV' + i;
      v.style.cssText = 'position:absolute;' + c.v + 'background:' + accent + ';';
      wrap.appendChild(h);
      wrap.appendChild(v);
      root.appendChild(wrap);
    } else {
      const h = wrap.querySelector('.hudCornerH' + i);
      const v = wrap.querySelector('.hudCornerV' + i);
      if (h) { h.style.cssText = 'position:absolute;' + c.h + 'background:' + accent + ';'; }
      if (v) { v.style.cssText = 'position:absolute;' + c.v + 'background:' + accent + ';'; }
    }
    const s = 0.6 + 0.4 * ease;
    wrap.style.transform = 'scale(' + s + ')';
    wrap.style.transformOrigin = c.pos.indexOf('top') >= 0 ? (c.pos.indexOf('left') >= 0 ? 'top left' : 'top right') : (c.pos.indexOf('left') >= 0 ? 'bottom left' : 'bottom right');
  });

  let rec = root.querySelector('.hudRec');
  if (showRec) {
    if (!rec) {
      rec = document.createElement('div');
      rec.className = 'hudRec';
      rec.style.cssText = 'position:absolute;top:' + pad + 'px;left:' + pad + 'px;display:flex;align-items:center;gap:6px;font-family:monospace;font-size:12px;letter-spacing:1px;color:' + accent + ';';
      const dot = document.createElement('div');
      dot.className = 'hudRecDot';
      dot.style.cssText = 'width:8px;height:8px;border-radius:50%;background:' + accent + ';';
      const label = document.createElement('span');
      label.className = 'hudRecLabel';
      label.textContent = 'REC';
      rec.appendChild(dot);
      rec.appendChild(label);
      root.appendChild(rec);
    } else {
      rec.style.color = accent;
      const dot = rec.querySelector('.hudRecDot');
      if (dot) dot.style.background = accent;
    }
    const blink = 0.5 + 0.5 * Math.sin(lt * Math.PI * 2 * 1.2);
    const dot = rec.querySelector('.hudRecDot');
    if (dot) dot.style.opacity = String(0.35 + 0.65 * blink);
    rec.style.opacity = String(ease);
  } else if (rec) {
    rec.style.display = 'none';
  }

  const metaPositions = [
    { cls: 'hudMetaTL', css: 'top:' + (pad + 14) + 'px;left:' + pad + 'px;' },
    { cls: 'hudMetaTR', css: 'top:' + (pad + 14) + 'px;right:' + pad + 'px;text-align:right;' },
    { cls: 'hudMetaBL', css: 'bottom:' + (pad + 14) + 'px;left:' + pad + 'px;' },
    { cls: 'hudMetaBR', css: 'bottom:' + (pad + 14) + 'px;right:' + pad + 'px;text-align:right;' }
  ];
  metaPositions.forEach((m, i) => {
    let el = root.querySelector('.' + m.cls);
    if (!el) {
      el = document.createElement('div');
      el.className = m.cls;
      el.style.cssText = 'position:absolute;' + m.css + 'font-family:monospace;font-size:11px;letter-spacing:1px;color:rgba(255,255,255,0.85);text-shadow:0 1px 2px rgba(0,0,0,0.6);white-space:nowrap;';
      root.appendChild(el);
    }
    el.textContent = metaItems;
    el.style.opacity = String(ease);
  });

  let line = root.querySelector('.hudLine');
  if (!line) {
    line = document.createElement('div');
    line.className = 'hudLine';
    line.style.cssText = 'position:absolute;left:50%;top:50%;width:0;height:1px;background:' + accent + ';opacity:0.35;transform:translate(-50%,-50%);';
    root.appendChild(line);
  } else {
    line.style.background = accent;
  }
  line.style.width = String(60 * ease) + 'px';
  line.style.opacity = String(0.35 * ease);
},
  },
  "trial_giantslantedtitle": {
    hold: 2.4,
    note: "giantSlantedTitle：用超大倾斜粗体标题在片头制造视觉冲击与动感（来源：规格卡 pt_20_river_nocut_giantSlantedTitle 按需转换）",
    apply: function apply(scene, seg, lt, t) {
  const P = {
    titleText: (seg && (seg.headline || seg.text)) || "INTO THE WHITE",
    fontSizePx: 200,
    skewDeg: -3,
    trackingPx: -7,
    accentColor: (seg && seg.accentColor) || "#ffffff"
  };

  const DUR = 2.4;
  const p = Math.max(0, Math.min(1, lt / DUR));

  // 缓动
  const easeOutCubic = x => 1 - Math.pow(1 - x, 3);
  const easeOutExpo = x => x === 1 ? 1 : 1 - Math.pow(2, -10 * x);
  const easeInOutQuad = x => x < 0.5 ? 2 * x * x : 1 - Math.pow(-2 * x + 2, 2) / 2;

  // 幂等自建容器
  let root = scene.querySelector(".giantSlantedTitle");
  if (!root) {
    root = document.createElement("div");
    root.className = "giantSlantedTitle";
    scene.appendChild(root);
  }

  // 幂等自建文本节点
  let titleEl = root.querySelector(".gst-title");
  if (!titleEl) {
    titleEl = document.createElement("div");
    titleEl.className = "gst-title";
    root.appendChild(titleEl);
  }

  // 容器样式
  Object.assign(root.style, {
    position: "absolute",
    inset: "0",
    display: "flex",
    alignItems: "center",
    justifyContent: "center",
    overflow: "hidden",
    pointerEvents: "none",
    zIndex: "2"
  });

  // 文本内容（只取段数据）
  if (titleEl.textContent !== P.titleText) titleEl.textContent = P.titleText;

  // 字号：约画面宽 80% 的视觉冲击，按字符数自适应
  const vw = scene.clientWidth || 1920;
  const vh = scene.clientHeight || 1080;
  const chars = Math.max(1, P.titleText.length);
  const baseFont = Math.min(P.fontSizePx, (vw * 0.8) / (chars * 0.62));
  const fontSize = Math.max(24, baseFont);

  // 入场进度
  const slideP = easeOutExpo(Math.min(1, p * 1.15));
  const skewP = easeOutCubic(Math.min(1, p * 1.4));
  const trackP = easeInOutQuad(Math.min(1, p * 1.2));
  const fadeP = Math.min(1, p * 2.2);

  // 倾斜：从 0 到目标角度
  const skew = P.skewDeg * skewP;
  // 字距：从 0 到目标负值
  const tracking = P.trackingPx * trackP;
  // 位移：从下方滑入
  const translateY = (1 - slideP) * (vh * 0.35);
  // 轻微缩放
  const scale = 0.85 + 0.15 * slideP;

  Object.assign(titleEl.style, {
    fontFamily: "'Helvetica Neue', Arial, 'PingFang SC', sans-serif",
    fontWeight: "800",
    fontSize: fontSize + "px",
    lineHeight: "1",
    letterSpacing: tracking + "px",
    color: P.accentColor,
    textTransform: "uppercase",
    whiteSpace: "nowrap",
    transformOrigin: "center center",
    transform: `translate3d(0, ${translateY}px, 0) scale(${scale}) skewY(${skew}deg)`,
    opacity: String(fadeP),
    willChange: "transform, opacity",
    userSelect: "none"
  });
},
  },
  "trial_particleassembledtext": {
    hold: 2.4,
    note: "particleAssembledText：让文字由发光粒子聚合而成，呈现科技与生成感（来源：规格卡 pt_20_river_nocut_particleAssembledText 按需转换）",
    apply: function apply(scene, seg, lt, t) {
  const P = {
    particleText: seg.text || seg.headline || "becomes",
    particleCount: 4000,
    glowColor: "#F5D9A8",
    scatterAmount: 300,
    duration: 2.4
  };

  // 幂等自建容器
  let root = scene.querySelector('[data-particle-assembled-text]');
  if (!root) {
    root = document.createElement('div');
    root.setAttribute('data-particle-assembled-text', '1');
    root.style.position = 'absolute';
    root.style.inset = '0';
    root.style.display = 'flex';
    root.style.alignItems = 'center';
    root.style.justifyContent = 'center';
    root.style.pointerEvents = 'none';
    root.style.overflow = 'hidden';
    scene.appendChild(root);
  }
  root.style.background = 'transparent';

  let canvas = root.querySelector('canvas');
  if (!canvas) {
    canvas = document.createElement('canvas');
    canvas.style.display = 'block';
    canvas.style.width = '100%';
    canvas.style.height = '100%';
    root.appendChild(canvas);
  }

  const W = Math.max(1, scene.clientWidth || 800);
  const H = Math.max(1, scene.clientHeight || 400);
  const dpr = Math.min(window.devicePixelRatio || 1, 2);
  if (canvas.width !== W * dpr || canvas.height !== H * dpr) {
    canvas.width = W * dpr;
    canvas.height = H * dpr;
  }
  const ctx = canvas.getContext('2d');
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, W, H);

  // 离屏绘制文字取像素坐标
  const off = document.createElement('canvas');
  off.width = W;
  off.height = H;
  const octx = off.getContext('2d');
  const fontSize = Math.min(H * 0.5, W / Math.max(4, P.particleText.length) * 1.4);
  octx.font = `700 ${fontSize}px "Helvetica Neue", Arial, sans-serif`;
  octx.textAlign = 'center';
  octx.textBaseline = 'middle';
  octx.fillStyle = '#fff';
  octx.fillText(P.particleText, W / 2, H / 2);
  const img = octx.getImageData(0, 0, W, H).data;

  // 采样目标点（确定性伪随机）
  const targets = [];
  const step = 2;
  for (let y = 0; y < H; y += step) {
    for (let x = 0; x < W; x += step) {
      const a = img[(y * W + x) * 4 + 3];
      if (a > 128) targets.push([x, y]);
    }
  }
  if (targets.length === 0) targets.push([W / 2, H / 2]);

  // 确定性伪随机
  let seed = 1234567;
  const rnd = () => {
    seed = (seed * 1103515245 + 12345) & 0x7fffffff;
    return seed / 0x7fffffff;
  };

  const N = P.particleCount;
  const particles = [];
  for (let i = 0; i < N; i++) {
    const tgt = targets[Math.floor(rnd() * targets.length)];
    const ang = rnd() * Math.PI * 2;
    const rad = P.scatterAmount * (0.3 + rnd() * 0.7);
    const sx = W / 2 + Math.cos(ang) * rad;
    const sy = H / 2 + Math.sin(ang) * rad;
    particles.push({
      sx, sy,
      tx: tgt[0] + (rnd() - 0.5) * 1.5,
      ty: tgt[1] + (rnd() - 0.5) * 1.5,
      delay: rnd() * 0.5,
      size: 0.6 + rnd() * 1.4,
      phase: rnd() * Math.PI * 2
    });
  }

  // 缓动
  const easeOutCubic = (x) => 1 - Math.pow(1 - x, 3);

  const progress = Math.min(1, Math.max(0, lt / P.duration));
  const globalEase = easeOutCubic(progress);

  // 解析发光色
  const hex = P.glowColor.replace('#', '');
  const cr = parseInt(hex.substring(0, 2), 16);
  const cg = parseInt(hex.substring(2, 4), 16);
  const cb = parseInt(hex.substring(4, 6), 16);

  ctx.globalCompositeOperation = 'lighter';

  for (let i = 0; i < N; i++) {
    const p = particles[i];
    const localT = Math.min(1, Math.max(0, (progress - p.delay * 0.2) / (1 - p.delay * 0.2)));
    const e = easeOutCubic(localT);
    const x = p.sx + (p.tx - p.sx) * e;
    const y = p.sy + (p.ty - p.sy) * e;

    const alpha = 0.15 + 0.85 * e;
    const size = p.size * (0.5 + 0.5 * e);

    // 发光光晕
    const glowR = size * 4;
    const grad = ctx.createRadialGradient(x, y, 0, x, y, glowR);
    grad.addColorStop(0, `rgba(${cr},${cg},${cb},${alpha * 0.9})`);
    grad.addColorStop(0.4, `rgba(${cr},${cg},${cb},${alpha * 0.35})`);
    grad.addColorStop(1, `rgba(${cr},${cg},${cb},0)`);
    ctx.fillStyle = grad;
    ctx.beginPath();
    ctx.arc(x, y, glowR, 0, Math.PI * 2);
    ctx.fill();

    // 核心亮点
    ctx.fillStyle = `rgba(255,255,255,${alpha * 0.9})`;
    ctx.beginPath();
    ctx.arc(x, y, size * 0.6, 0, Math.PI * 2);
    ctx.fill();
  }

  ctx.globalCompositeOperation = 'source-over';

  // 聚合完成后轻微呼吸光
  if (progress >= 1) {
    const pulse = 0.5 + 0.5 * Math.sin(t * 2);
    ctx.globalCompositeOperation = 'lighter';
    ctx.fillStyle = `rgba(${cr},${cg},${cb},${0.04 * pulse})`;
    ctx.fillRect(0, 0, W, H);
    ctx.globalCompositeOperation = 'source-over';
  }
},
  },
  "trial_floatingthumbnailfield": {
    hold: 2.4,
    note: "floatingThumbnailField：在深色3D空间中漂浮展示多个视频卡片，表现素材库（来源：规格卡 pt_20_river_nocut_floatingThumbnailField 按需转换）",
    apply: function apply(scene, seg, lt, t) {
  const params = {
    cardCount: 30,
    depthRange: 800,
    floatSpeed: 0.3,
    bgColor: '#050608'
  };
  const accent = '#7fd4ff';
  const DUR = 2.4;

  // 幂等自建容器
  let root = scene.querySelector('.ftf-root');
  if (!root) {
    root = document.createElement('div');
    root.className = 'ftf-root';
    root.style.cssText = 'position:absolute;inset:0;overflow:hidden;perspective:900px;perspective-origin:50% 50%;';
    scene.appendChild(root);
  }
  root.style.background = params.bgColor;

  // 微光层
  let glow = root.querySelector('.ftf-glow');
  if (!glow) {
    glow = document.createElement('div');
    glow.className = 'ftf-glow';
    glow.style.cssText = 'position:absolute;inset:0;pointer-events:none;background:radial-gradient(ellipse at 50% 45%, rgba(127,212,255,0.10), rgba(5,6,8,0) 60%);';
    root.appendChild(glow);
  }

  // 卡片层
  let stage = root.querySelector('.ftf-stage');
  if (!stage) {
    stage = document.createElement('div');
    stage.className = 'ftf-stage';
    stage.style.cssText = 'position:absolute;inset:0;transform-style:preserve-3d;';
    root.appendChild(stage);
  }

  // 确定性伪随机
  function hash(i, s) {
    let x = Math.sin(i * 12.9898 + s * 78.233) * 43758.5453;
    return x - Math.floor(x);
  }

  const N = params.cardCount;
  const cards = stage.children;
  const need = N;
  while (stage.children.length < need) {
    const c = document.createElement('div');
    c.className = 'ftf-card';
    c.style.cssText = 'position:absolute;left:50%;top:50%;width:120px;height:76px;margin:-38px 0 0 -60px;border-radius:8px;transform-style:preserve-3d;will-change:transform;backface-visibility:hidden;';
    const inner = document.createElement('div');
    inner.style.cssText = 'position:absolute;inset:0;border-radius:8px;border:1px solid rgba(127,212,255,0.35);box-shadow:0 0 18px rgba(127,212,255,0.18), inset 0 0 22px rgba(127,212,255,0.08);background:linear-gradient(135deg, rgba(127,212,255,0.10), rgba(5,6,8,0.6));';
    c.appendChild(inner);
    const bar = document.createElement('div');
    bar.style.cssText = 'position:absolute;left:10px;right:10px;bottom:10px;height:3px;border-radius:2px;background:rgba(127,212,255,0.45);';
    c.appendChild(bar);
    stage.appendChild(c);
  }
  while (stage.children.length > need) stage.removeChild(stage.lastChild);

  // 入场进度
  const p = Math.min(1, Math.max(0, lt / DUR));
  const ease = 1 - Math.pow(1 - p, 3);

  const W = root.clientWidth || 800;
  const H = root.clientHeight || 450;

  for (let i = 0; i < N; i++) {
    const c = cards[i];
    const h1 = hash(i, 1);
    const h2 = hash(i, 2);
    const h3 = hash(i, 3);
    const h4 = hash(i, 4);
    const h5 = hash(i, 5);

    const baseX = (h1 - 0.5) * W * 1.4;
    const baseY = (h2 - 0.5) * H * 1.4;
    const baseZ = -h3 * params.depthRange;

    const driftX = Math.sin(t * params.floatSpeed + h4 * 6.283) * 22;
    const driftY = Math.cos(t * params.floatSpeed * 0.8 + h5 * 6.283) * 18;
    const driftZ = Math.sin(t * params.floatSpeed * 0.5 + h1 * 6.283) * 30;

    const rotX = Math.sin(t * params.floatSpeed * 0.6 + h2 * 6.283) * 8;
    const rotY = Math.cos(t * params.floatSpeed * 0.7 + h3 * 6.283) * 10;

    const enterScale = 0.6 + 0.4 * ease;
    const enterZ = baseZ + (1 - ease) * 260;
    const enterOpacity = 0.15 + 0.85 * ease;

    const x = baseX + driftX;
    const y = baseY + driftY;
    const z = enterZ + driftZ;

    c.style.transform = `translate3d(${x}px, ${y}px, ${z}px) rotateX(${rotX}deg) rotateY(${rotY}deg) scale(${enterScale})`;
    c.style.opacity = String(enterOpacity);
    const glowAmt = 0.15 + 0.35 * (0.5 + 0.5 * Math.sin(t * params.floatSpeed * 1.2 + h4 * 6.283));
    c.style.filter = `brightness(${0.85 + glowAmt})`;
  }

  glow.style.opacity = String(0.4 + 0.6 * ease);
},
  },
  "trial_chapternumberbadge": {
    hold: 2.4,
    note: "chapterNumberBadge：在画面左上角建立统一的章节序号标识，强化段落结构。（来源：规格卡 pt_21_fredtalk_400wan_finance_chapterNumberBadge 按需转换）",
    apply: function apply(scene, seg, lt, t) {
  const params = {
    chapterNo: (seg && (seg.chapterNo || seg.number)) || "02",
    chapterTitle: (seg && (seg.chapterTitle || seg.headline || seg.text)) || "图表",
    tone: (seg && seg.tone) || "dark"
  };

  const DUR = 2.4;
  const easeOut = (x) => 1 - Math.pow(1 - Math.min(1, Math.max(0, x)), 3);
  const clamp01 = (x) => Math.min(1, Math.max(0, x));

  // 幂等自建容器
  let root = scene.querySelector(".chapterNumberBadge");
  if (!root) {
    root = document.createElement("div");
    root.className = "chapterNumberBadge";
    scene.appendChild(root);
  }

  // 幂等自建数字框
  let numBox = root.querySelector(".cnb-num");
  if (!numBox) {
    numBox = document.createElement("div");
    numBox.className = "cnb-num";
    root.appendChild(numBox);
  }

  // 幂等自建标题
  let title = root.querySelector(".cnb-title");
  if (!title) {
    title = document.createElement("div");
    title.className = "cnb-title";
    root.appendChild(title);
  }

  // 文案只取段数据
  numBox.textContent = String(params.chapterNo);
  title.textContent = String(params.chapterTitle);

  // tone 配色
  const isDark = params.tone === "dark";
  const bg = isDark ? "rgba(20,20,24,0.92)" : "rgba(245,245,247,0.95)";
  const fg = isDark ? "#ffffff" : "#141418";
  const borderCol = isDark ? "#ffffff" : "#141418";

  // 容器布局
  root.style.position = "absolute";
  root.style.left = "32px";
  root.style.top = "28px";
  root.style.display = "flex";
  root.style.alignItems = "center";
  root.style.gap = "12px";
  root.style.padding = "8px 16px 8px 8px";
  root.style.background = bg;
  root.style.borderRadius = "10px";
  root.style.boxSizing = "border-box";
  root.style.pointerEvents = "none";
  root.style.zIndex = "10";

  // 数字框：等宽方框 border:2px
  numBox.style.display = "flex";
  numBox.style.alignItems = "center";
  numBox.style.justifyContent = "center";
  numBox.style.width = "44px";
  numBox.style.height = "44px";
  numBox.style.border = "2px solid " + borderCol;
  numBox.style.borderRadius = "6px";
  numBox.style.boxSizing = "border-box";
  numBox.style.color = fg;
  numBox.style.fontFamily = "ui-monospace, SFMono-Regular, Menlo, monospace";
  numBox.style.fontWeight = "800";
  numBox.style.fontSize = "22px";
  numBox.style.lineHeight = "1";

  // 标题：字重 900
  title.style.color = fg;
  title.style.fontFamily = "system-ui, -apple-system, 'PingFang SC', sans-serif";
  title.style.fontWeight = "900";
  title.style.fontSize = "20px";
  title.style.lineHeight = "1";
  title.style.whiteSpace = "nowrap";

  // 入场动效（lt 相对时间，约 2.4s）
  const pRoot = easeOut(clamp01(lt / 0.6));
  const pNum = easeOut(clamp01((lt - 0.25) / 0.7));
  const pTitle = easeOut(clamp01((lt - 0.55) / 0.8));

  root.style.opacity = String(pRoot);
  root.style.transform = "translateX(" + (-24 * (1 - pRoot)) + "px)";

  numBox.style.opacity = String(pNum);
  numBox.style.transform = "scale(" + (0.6 + 0.4 * pNum) + ")";

  title.style.opacity = String(pTitle);
  title.style.transform = "translateX(" + (-12 * (1 - pTitle)) + "px)";

  // 轻微持续呼吸（确定性，基于 t）
  const breathe = 1 + 0.015 * Math.sin(t * Math.PI * 2 * 0.5);
  numBox.style.transform = "scale(" + (0.6 + 0.4 * pNum) * breathe + ")";
},
  },
  "trial_infocalloutcard": {
    hold: 2.4,
    note: "infoCalloutCard：用白色圆角浮层压在素材上，呈现标签行加一句结论。（来源：规格卡 pt_21_fredtalk_400wan_finance_infoCalloutCard 按需转换）",
    apply: function apply(scene, seg, lt, t) {
  const P = {
    eyebrowText: (seg && (seg.eyebrow || seg.label || seg.kicker)) || '栏目标签',
    bodyText: (seg && (seg.text || seg.headline || seg.body)) || '主要结论',
    highlightText: (seg && (seg.highlight || seg.keyword)) || '关键词',
    accentColor: (seg && seg.accentColor) || '#7C3AED'
  };

  const DUR = 2.4;
  const easeOut = (x) => 1 - Math.pow(1 - Math.min(1, Math.max(0, x)), 3);
  const easeOutBack = (x) => {
    const c = 1.70158, c3 = c + 1;
    const p = Math.min(1, Math.max(0, x));
    return 1 + c3 * Math.pow(p - 1, 3) + c * Math.pow(p - 1, 2);
  };

  let root = scene.querySelector('[data-info-callout-card]');
  if (!root) {
    root = document.createElement('div');
    root.setAttribute('data-info-callout-card', '1');
    root.style.position = 'absolute';
    root.style.left = '50%';
    root.style.bottom = '8%';
    root.style.transformOrigin = '50% 100%';
    root.style.pointerEvents = 'none';
    root.style.willChange = 'transform, opacity';

    const card = document.createElement('div');
    card.setAttribute('data-icc-card', '1');
    card.style.background = '#FFFFFF';
    card.style.borderRadius = '22px';
    card.style.padding = '18px 24px 20px';
    card.style.boxShadow = '0 12px 36px rgba(17,24,39,0.18), 0 2px 8px rgba(17,24,39,0.08)';
    card.style.minWidth = '220px';
    card.style.maxWidth = 'min(78vw, 420px)';
    card.style.boxSizing = 'border-box';
    card.style.display = 'flex';
    card.style.flexDirection = 'column';
    card.style.gap = '6px';

    const eyebrow = document.createElement('div');
    eyebrow.setAttribute('data-icc-eyebrow', '1');
    eyebrow.style.fontSize = '12px';
    eyebrow.style.letterSpacing = '0.08em';
    eyebrow.style.fontWeight = '600';
    eyebrow.style.color = '#9CA3AF';
    eyebrow.style.textTransform = 'uppercase';
    eyebrow.style.whiteSpace = 'nowrap';
    eyebrow.style.overflow = 'hidden';
    eyebrow.style.textOverflow = 'ellipsis';

    const body = document.createElement('div');
    body.setAttribute('data-icc-body', '1');
    body.style.fontSize = '20px';
    body.style.lineHeight = '1.35';
    body.style.fontWeight = '700';
    body.style.color = '#111827';
    body.style.whiteSpace = 'pre-wrap';
    body.style.wordBreak = 'break-word';

    card.appendChild(eyebrow);
    card.appendChild(body);
    root.appendChild(card);
    scene.appendChild(root);
  }

  const card = root.querySelector('[data-icc-card]');
  const eyebrow = root.querySelector('[data-icc-eyebrow]');
  const body = root.querySelector('[data-icc-body]');

  // 文案：标签 + 正文（关键词高亮）
  eyebrow.textContent = P.eyebrowText;

  const full = P.bodyText;
  const hl = P.highlightText;
  let idx = -1;
  if (hl) {
    idx = full.indexOf(hl);
  }
  body.innerHTML = '';
  if (idx >= 0) {
    const before = full.slice(0, idx);
    const after = full.slice(idx + hl.length);
    if (before) body.appendChild(document.createTextNode(before));
    const span = document.createElement('span');
    span.setAttribute('data-icc-hl', '1');
    span.textContent = hl;
    span.style.color = P.accentColor;
    body.appendChild(span);
    if (after) body.appendChild(document.createTextNode(after));
  } else {
    body.textContent = full;
  }

  // 入场动效：0 -> 2.4s
  const pIn = easeOutBack(lt / 0.55);
  const pFade = easeOut(lt / 0.45);
  const pEyebrow = easeOut((lt - 0.25) / 0.5);
  const pBody = easeOut((lt - 0.4) / 0.6);
  const pHl = easeOut((lt - 0.9) / 0.7);

  const scale = 0.86 + 0.14 * pIn;
  const translateY = 28 * (1 - pIn);
  root.style.opacity = String(pFade);
  root.style.transform = 'translate(-50%, ' + translateY.toFixed(2) + 'px) scale(' + scale.toFixed(4) + ')';

  eyebrow.style.opacity = String(pEyebrow);
  eyebrow.style.transform = 'translateY(' + (8 * (1 - pEyebrow)).toFixed(2) + 'px)';

  body.style.opacity = String(pBody);
  body.style.transform = 'translateY(' + (10 * (1 - pBody)).toFixed(2) + 'px)';

  const hlSpan = body.querySelector('[data-icc-hl]');
  if (hlSpan) {
    hlSpan.style.opacity = String(pHl);
    hlSpan.style.display = 'inline-block';
    hlSpan.style.transform = 'translateY(' + (6 * (1 - pHl)).toFixed(2) + 'px)';
    hlSpan.style.transition = 'none';
  }

  // 轻微呼吸（确定性，基于 lt）
  const breathe = 1 + 0.006 * Math.sin(lt * 2.2) * (lt > 0.9 ? 1 : 0);
  card.style.transform = 'scale(' + breathe.toFixed(4) + ')';
  card.style.transformOrigin = '50% 100%';
},
  },
  "trial_flowpathcompare": {
    hold: 2.4,
    note: "flowPathCompare：上下两条路径对比旧做法与新做法，突出直线最短方案。（来源：规格卡 pt_21_fredtalk_400wan_finance_flowPathCompare 按需转换）",
    apply: function apply(scene, seg, lt, t) {
  const P = {
    nodeLabels: "AI,写代码,成片",
    accentColor: "#8B5CF6",
    dimColor: "#D1D5DB",
    winnerText: "最短的那条路"
  };
  const labels = (seg && seg.text ? seg.text : P.nodeLabels).split(",").map(s => s.trim()).filter(Boolean);
  const accent = (seg && seg.accentColor) || P.accentColor;
  const dim = (seg && seg.dimColor) || P.dimColor;
  const winner = (seg && seg.winnerText) || P.winnerText;

  const W = 640, H = 360;
  let root = scene.querySelector(".fpc-root");
  if (!root) {
    root = document.createElement("div");
    root.className = "fpc-root";
    root.style.cssText = "position:relative;width:" + W + "px;height:" + H + "px;overflow:hidden;font-family:system-ui,sans-serif;";
    scene.appendChild(root);
  }
  root.innerHTML = "";

  const svgNS = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(svgNS, "svg");
  svg.setAttribute("width", W);
  svg.setAttribute("height", H);
  svg.style.cssText = "position:absolute;left:0;top:0;";
  root.appendChild(svg);

  const n = labels.length;
  const padX = 70;
  const topY = 120, botY = 240;
  const xs = labels.map((_, i) => padX + (W - padX * 2) * (n > 1 ? i / (n - 1) : 0.5));

  const dur = 2.4;
  const p = Math.max(0, Math.min(1, lt / dur));

  // 旧路径：灰色曲线（波浪）
  const oldPath = document.createElementNS(svgNS, "path");
  let dOld = "M " + xs[0] + " " + topY;
  for (let i = 1; i < n; i++) {
    const x0 = xs[i - 1], x1 = xs[i];
    const mx = (x0 + x1) / 2;
    const amp = 34;
    dOld += " C " + mx + " " + (topY - amp) + ", " + mx + " " + (topY + amp) + ", " + x1 + " " + topY;
  }
  oldPath.setAttribute("d", dOld);
  oldPath.setAttribute("stroke", dim);
  oldPath.setAttribute("stroke-width", "3");
  oldPath.setAttribute("fill", "none");
  oldPath.setAttribute("stroke-linecap", "round");
  oldPath.setAttribute("opacity", String(0.35 + 0.35 * Math.min(1, p * 2)));
  svg.appendChild(oldPath);

  // 新路径：紫色直线
  const newPath = document.createElementNS(svgNS, "path");
  const dNew = "M " + xs[0] + " " + botY + " L " + xs[n - 1] + " " + botY;
  newPath.setAttribute("d", dNew);
  newPath.setAttribute("stroke", accent);
  newPath.setAttribute("stroke-width", "4");
  newPath.setAttribute("fill", "none");
  newPath.setAttribute("stroke-linecap", "round");
  const drawP = Math.max(0, Math.min(1, (p - 0.15) / 0.7));
  newPath.setAttribute("stroke-dasharray", "1000");
  newPath.setAttribute("stroke-dashoffset", String(1000 * (1 - drawP)));
  svg.appendChild(newPath);

  // 节点
  for (let i = 0; i < n; i++) {
    const appear = Math.max(0, Math.min(1, (p - 0.05 - i * 0.08) / 0.25));
    const nodeTop = document.createElement("div");
    nodeTop.style.cssText =
      "position:absolute;left:" + (xs[i] - 44) + "px;top:" + (topY - 18) + "px;width:88px;height:36px;" +
      "display:flex;align-items:center;justify-content:center;border-radius:18px;" +
      "background:#fff;border:2px solid " + dim + ";color:#374151;font-size:13px;font-weight:600;" +
      "opacity:" + appear + ";transform:scale(" + (0.8 + 0.2 * appear) + ");";
    nodeTop.textContent = labels[i];
    root.appendChild(nodeTop);

    const nodeBot = document.createElement("div");
    nodeBot.style.cssText =
      "position:absolute;left:" + (xs[i] - 44) + "px;top:" + (botY - 18) + "px;width:88px;height:36px;" +
      "display:flex;align-items:center;justify-content:center;border-radius:18px;" +
      "background:#fff;border:2px solid " + accent + ";color:#111827;font-size:13px;font-weight:600;" +
      "opacity:" + appear + ";transform:scale(" + (0.8 + 0.2 * appear) + ");";
    nodeBot.textContent = labels[i];
    root.appendChild(nodeBot);
  }

  // 结论标签
  const tagP = Math.max(0, Math.min(1, (p - 0.7) / 0.3));
  const tag = document.createElement("div");
  tag.style.cssText =
    "position:absolute;left:50%;top:" + (botY + 40) + "px;transform:translateX(-50%) translateY(" + (8 * (1 - tagP)) + "px);" +
    "padding:6px 16px;border-radius:14px;background:" + accent + ";color:#fff;font-size:13px;font-weight:600;" +
    "opacity:" + tagP + ";white-space:nowrap;";
  tag.textContent = winner;
  root.appendChild(tag);
},
  },
  "trial_honeycombgridbg": {
    hold: 2.4,
    note: "honeycombGridBg：为深底版面提供统一的科技感纹理背景（来源：规格卡 pt_公开蒸馏·深底金格_honeycombGridBg 按需转换）",
    apply: function apply(scene, seg, lt, t) {
  const params = {
    gridColor: '#d4af00',
    bgColor: '#0a0f0d',
    lineWidth: 1,
    glowStrength: 0.3
  };

  // 幂等自建容器
  let root = scene.querySelector('.honeycombGridBg');
  if (!root) {
    root = document.createElement('div');
    root.className = 'honeycombGridBg';
    root.style.position = 'absolute';
    root.style.inset = '0';
    root.style.overflow = 'hidden';
    root.style.pointerEvents = 'none';
    root.style.zIndex = '0';

    const bg = document.createElement('div');
    bg.className = 'honeycombGridBg-bg';
    bg.style.position = 'absolute';
    bg.style.inset = '0';
    root.appendChild(bg);

    const canvas = document.createElement('canvas');
    canvas.className = 'honeycombGridBg-canvas';
    canvas.style.position = 'absolute';
    canvas.style.inset = '0';
    canvas.style.width = '100%';
    canvas.style.height = '100%';
    root.appendChild(canvas);

    scene.appendChild(root);
  }

  const bg = root.querySelector('.honeycombGridBg-bg');
  const canvas = root.querySelector('.honeycombGridBg-canvas');

  // 背景色
  bg.style.background = params.bgColor;

  // 入场进度（约 2.4s）
  const dur = 2.4;
  const p = Math.min(1, Math.max(0, lt / dur));
  const ease = 1 - Math.pow(1 - p, 3);

  // 尺寸
  const w = scene.clientWidth || 800;
  const h = scene.clientHeight || 600;
  const dpr = Math.min(2, (typeof window !== 'undefined' && window.devicePixelRatio) || 1);

  if (canvas.width !== Math.floor(w * dpr) || canvas.height !== Math.floor(h * dpr)) {
    canvas.width = Math.floor(w * dpr);
    canvas.height = Math.floor(h * dpr);
  }

  const ctx = canvas.getContext('2d');
  if (!ctx) return;

  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, w, h);

  // 六边形网格参数
  const hexR = 28; // 六边形外接圆半径
  const hexW = hexR * 2;
  const hexH = Math.sqrt(3) * hexR;
  const stepX = hexW * 0.75;
  const stepY = hexH;

  const cols = Math.ceil(w / stepX) + 2;
  const rows = Math.ceil(h / stepY) + 2;

  const glow = params.glowStrength;
  const lw = params.lineWidth;

  // 发光：用 shadowBlur 模拟 drop-shadow
  ctx.lineWidth = lw;
  ctx.strokeStyle = params.gridColor;
  ctx.shadowColor = params.gridColor;
  ctx.shadowBlur = glow * 12;
  ctx.globalAlpha = 0.85 * ease;

  // 绘制六边形平铺
  for (let row = -1; row < rows; row++) {
    for (let col = -1; col < cols; col++) {
      const cx = col * stepX;
      const cy = row * stepY + (col % 2 === 0 ? 0 : stepY / 2);

      // 入场：从中心向外扩散，按距离延迟
      const dx = cx - w / 2;
      const dy = cy - h / 2;
      const dist = Math.sqrt(dx * dx + dy * dy);
      const maxDist = Math.sqrt(w * w + h * h) / 2;
      const localP = Math.min(1, Math.max(0, (ease * maxDist - dist) / (maxDist * 0.6)));
      if (localP <= 0) continue;

      ctx.globalAlpha = 0.85 * localP;

      // 六边形顶点（尖顶朝上）
      ctx.beginPath();
      for (let i = 0; i < 6; i++) {
        const angle = (Math.PI / 3) * i - Math.PI / 2;
        const px = cx + hexR * Math.cos(angle);
        const py = cy + hexR * Math.sin(angle);
        if (i === 0) ctx.moveTo(px, py);
        else ctx.lineTo(px, py);
      }
      ctx.closePath();
      ctx.stroke();
    }
  }

  // 中心径向渐隐，让纹理更柔和
  ctx.globalAlpha = 1;
  ctx.shadowBlur = 0;
  const grad = ctx.createRadialGradient(w / 2, h / 2, 0, w / 2, h / 2, Math.max(w, h) * 0.7);
  grad.addColorStop(0, 'rgba(0,0,0,0)');
  grad.addColorStop(1, params.bgColor);
  ctx.fillStyle = grad;
  ctx.fillRect(0, 0, w, h);
},
  },
  "trial_boldcontrasttitle": {
    hold: 2.4,
    note: "boldContrastTitle：通过色彩撞色突出核心关键词，拉开信息层级（来源：规格卡 pt_公开蒸馏·深底金格_boldContrastTitle 按需转换）",
    apply: function apply(scene, seg, lt, t) {
  const P = {
    mainText: (seg && (seg.headline || seg.text || seg.title)) || "",
    accentRange: (seg && (seg.accentRange || seg.accent || seg.keyword)) || "",
    fontSize: 120,
    showCrossLine: false,
    accentColor: "#E8B84B",
    baseColor: "#FFFFFF",
    bgColor: "#0E0E10"
  };
  if (seg && seg.params) {
    for (const k in seg.params) if (k in P) P[k] = seg.params[k];
  }

  let root = scene.querySelector(".bct-root");
  if (!root) {
    root = document.createElement("div");
    root.className = "bct-root";
    root.style.cssText =
      "position:absolute;inset:0;display:flex;align-items:center;justify-content:center;" +
      "overflow:hidden;pointer-events:none;";
    scene.appendChild(root);
  }
  root.style.background = P.bgColor;

  let wrap = root.querySelector(".bct-wrap");
  if (!wrap) {
    wrap = document.createElement("div");
    wrap.className = "bct-wrap";
    wrap.style.cssText =
      "position:relative;display:inline-block;white-space:nowrap;" +
      "font-family:'Helvetica Neue',Arial,'PingFang SC',sans-serif;" +
      "font-weight:900;letter-spacing:-0.02em;line-height:1.05;" +
      "will-change:transform,opacity;";
    root.appendChild(wrap);
  }
  wrap.style.fontSize = P.fontSize + "px";

  const full = String(P.mainText);
  const acc = String(P.accentRange);
  let idx = -1;
  if (acc && full) idx = full.indexOf(acc);

  const key = full + "|" + acc + "|" + idx;
  if (wrap.dataset.key !== key) {
    wrap.dataset.key = key;
    wrap.innerHTML = "";
    if (idx >= 0) {
      const pre = full.slice(0, idx);
      const mid = full.slice(idx, idx + acc.length);
      const post = full.slice(idx + acc.length);
      if (pre) {
        const s = document.createElement("span");
        s.textContent = pre;
        s.style.color = P.baseColor;
        wrap.appendChild(s);
      }
      const m = document.createElement("span");
      m.className = "bct-accent";
      m.textContent = mid;
      m.style.color = P.accentColor;
      m.style.display = "inline-block";
      m.style.willChange = "transform,opacity,filter";
      wrap.appendChild(m);
      if (post) {
        const s = document.createElement("span");
        s.textContent = post;
        s.style.color = P.baseColor;
        wrap.appendChild(s);
      }
    } else {
      const s = document.createElement("span");
      s.textContent = full;
      s.style.color = P.baseColor;
      wrap.appendChild(s);
    }
  }

  let line = wrap.querySelector(".bct-line");
  if (P.showCrossLine) {
    if (!line) {
      line = document.createElement("div");
      line.className = "bct-line";
      line.style.cssText =
        "position:absolute;left:-6%;right:-6%;top:50%;height:2px;" +
        "background:#FFFFFF;transform-origin:left center;pointer-events:none;" +
        "will-change:transform,opacity;";
      wrap.appendChild(line);
    }
    line.style.display = "block";
  } else if (line) {
    line.style.display = "none";
  }

  // ---- 入场动效：约 2.4s，基于 lt 的确定性进度 ----
  const D = 2.4;
  const p = Math.max(0, Math.min(1, lt / D));
  const easeOut = 1 - Math.pow(1 - p, 3);
  const easeOutBack = (x) => {
    const c1 = 1.70158, c3 = c1 + 1;
    return 1 + c3 * Math.pow(x - 1, 3) + c1 * Math.pow(x - 1, 2);
  };

  // 整体：轻微上浮 + 淡入
  const wrapIn = Math.min(1, lt / 0.9);
  const wrapEase = 1 - Math.pow(1 - wrapIn, 3);
  wrap.style.opacity = String(wrapEase);
  wrap.style.transform = "translateY(" + (1 - wrapEase) * 24 + "px)";

  // 高亮段：延迟 0.35s 起，弹性放大 + 金色辉光
  const accEl = wrap.querySelector(".bct-accent");
  if (accEl) {
    const ap = Math.max(0, Math.min(1, (lt - 0.35) / 1.1));
    const ae = easeOutBack(ap);
    const scale = 0.6 + 0.4 * ae;
    const glow = Math.max(0, Math.min(1, (lt - 0.9) / 0.9));
    accEl.style.opacity = String(Math.min(1, ap * 1.6));
    accEl.style.transform = "scale(" + scale + ")";
    accEl.style.filter =
      "drop-shadow(0 0 " + (glow * 18) + "px " + P.accentColor + ")";
  }

  // 横穿白线：延迟 1.0s 起，从左向右扫出
  if (line && P.showCrossLine) {
    const lp = Math.max(0, Math.min(1, (lt - 1.0) / 1.0));
    const le = 1 - Math.pow(1 - lp, 3);
    line.style.transform = "scaleX(" + le + ")";
    line.style.opacity = String(le);
  }

  // 收尾：整体轻微回稳（2.0s 后）
  const settle = Math.max(0, Math.min(1, (lt - 2.0) / 0.4));
  if (settle > 0) {
    wrap.style.transform =
      "translateY(" + (1 - wrapEase) * 24 * (1 - settle) + "px)";
  }
},
  },
  "trial_floatingspeakercard": {
    hold: 2.4,
    note: "floatingSpeakerCard：讲解时保留人物画面，避免遮挡主视觉内容（来源：规格卡 pt_公开蒸馏·深底金格_floatingSpeakerCard 按需转换）",
    apply: function apply(scene, seg, lt, t) {
  const params = {
    speakerName: (seg && (seg.speakerName || seg.name || seg.role)) || '',
    position: (seg && seg.position) || 'bottomLeft',
    showCornerMark: seg && typeof seg.showCornerMark === 'boolean' ? seg.showCornerMark : true,
    borderRadius: seg && typeof seg.borderRadius === 'number' ? seg.borderRadius : 8
  };

  const DUR = 2.4;
  const p = Math.max(0, Math.min(1, lt / DUR));
  const ease = 1 - Math.pow(1 - p, 3);

  let card = scene.querySelector('[data-floating-speaker-card]');
  if (!card) {
    card = document.createElement('div');
    card.setAttribute('data-floating-speaker-card', '1');
    scene.appendChild(card);
  }

  const posMap = {
    bottomLeft: { left: '24px', bottom: '24px', right: 'auto', top: 'auto' },
    bottomRight: { right: '24px', bottom: '24px', left: 'auto', top: 'auto' },
    topLeft: { left: '24px', top: '24px', right: 'auto', bottom: 'auto' },
    topRight: { right: '24px', top: '24px', left: 'auto', bottom: 'auto' }
  };
  const pos = posMap[params.position] || posMap.bottomLeft;

  card.style.position = 'absolute';
  card.style.left = pos.left;
  card.style.right = pos.right;
  card.style.top = pos.top;
  card.style.bottom = pos.bottom;
  card.style.width = '180px';
  card.style.height = '120px';
  card.style.borderRadius = params.borderRadius + 'px';
  card.style.border = '1px solid rgba(180, 140, 60, 0.85)';
  card.style.background = 'rgba(20, 18, 14, 0.92)';
  card.style.boxShadow = '0 6px 24px rgba(0,0,0,0.45)';
  card.style.overflow = 'hidden';
  card.style.opacity = String(ease);
  card.style.transform = 'translateY(' + (1 - ease) * 16 + 'px) scale(' + (0.94 + 0.06 * ease) + ')';
  card.style.transformOrigin = params.position.indexOf('top') === 0 ? 'top center' : 'bottom center';
  card.style.pointerEvents = 'none';
  card.style.zIndex = '10';

  let mark = card.querySelector('[data-fsc-mark]');
  if (params.showCornerMark) {
    if (!mark) {
      mark = document.createElement('div');
      mark.setAttribute('data-fsc-mark', '1');
      card.appendChild(mark);
    }
    mark.style.position = 'absolute';
    mark.style.left = '8px';
    mark.style.top = '8px';
    mark.style.width = '10px';
    mark.style.height = '10px';
    mark.style.background = '#c9a24a';
    mark.style.borderRadius = '2px';
    mark.style.opacity = String(ease);
  } else if (mark) {
    mark.remove();
  }

  let nameBar = card.querySelector('[data-fsc-name]');
  if (!nameBar) {
    nameBar = document.createElement('div');
    nameBar.setAttribute('data-fsc-name', '1');
    card.appendChild(nameBar);
  }
  nameBar.textContent = params.speakerName;
  nameBar.style.position = 'absolute';
  nameBar.style.left = '0';
  nameBar.style.right = '0';
  nameBar.style.bottom = '0';
  nameBar.style.padding = '6px 10px';
  nameBar.style.fontSize = '12px';
  nameBar.style.lineHeight = '1.2';
  nameBar.style.color = '#e8dcc0';
  nameBar.style.background = 'linear-gradient(to top, rgba(0,0,0,0.75), rgba(0,0,0,0))';
  nameBar.style.whiteSpace = 'nowrap';
  nameBar.style.overflow = 'hidden';
  nameBar.style.textOverflow = 'ellipsis';
  nameBar.style.opacity = String(ease);
  nameBar.style.transform = 'translateY(' + (1 - ease) * 8 + 'px)';
},
  },
  "trial_hudcornermeta": {
    hold: 2.4,
    note: "hudCornerMeta：添加元数据与角标，强化科技纪录片包装感（来源：规格卡 pt_公开蒸馏·深底金格_hudCornerMeta 按需转换）",
    apply: function apply(scene, seg, lt, t) {
  const P = {
    cornerLength: 24,
    metaText: "",
    accentColor: "#d4af00",
    showBrackets: true
  };
  const DUR = 2.4;
  const p = Math.max(0, Math.min(1, lt / DUR));
  const ease = 1 - Math.pow(1 - p, 3);

  let root = scene.querySelector(".hudCornerMeta");
  if (!root) {
    root = document.createElement("div");
    root.className = "hudCornerMeta";
    root.style.cssText = "position:absolute;inset:0;pointer-events:none;overflow:hidden;";
    scene.appendChild(root);
  }

  const metaText = P.metaText || (seg && (seg.text || seg.headline)) || "";
  const accent = P.accentColor;

  const corners = [
    { key: "tl", top: 0, left: 0, bx: "left", by: "top" },
    { key: "tr", top: 0, right: 0, bx: "right", by: "top" },
    { key: "bl", bottom: 0, left: 0, bx: "left", by: "bottom" },
    { key: "br", bottom: 0, right: 0, bx: "right", by: "bottom" }
  ];

  const L = P.cornerLength;
  const grow = ease * L;

  corners.forEach((c, i) => {
    let el = root.querySelector(".hcm-" + c.key);
    if (!el) {
      el = document.createElement("div");
      el.className = "hcm-" + c.key;
      root.appendChild(el);
    }
    const delay = i * 0.08;
    const cp = Math.max(0, Math.min(1, (lt - delay) / (DUR - 0.4)));
    const ce = 1 - Math.pow(1 - cp, 3);
    const g = ce * L;

    el.style.cssText =
      "position:absolute;" +
      (c.top !== undefined ? "top:" + c.top + "px;" : "bottom:" + c.bottom + "px;") +
      (c.left !== undefined ? "left:" + c.left + "px;" : "right:" + c.right + "px;") +
      "width:" + g + "px;height:" + g + "px;" +
      "opacity:" + (P.showBrackets ? ce : 0) + ";" +
      "border-" + c.by + ":2px solid " + accent + ";" +
      "border-" + c.bx + ":2px solid " + accent + ";" +
      "box-sizing:border-box;";

    if (P.showBrackets) {
      el.style.borderTopWidth = c.by === "top" ? "2px" : "0";
      el.style.borderBottomWidth = c.by === "bottom" ? "2px" : "0";
      el.style.borderLeftWidth = c.bx === "left" ? "2px" : "0";
      el.style.borderRightWidth = c.bx === "right" ? "2px" : "0";
    } else {
      el.style.borderWidth = "0";
    }
  });

  let meta = root.querySelector(".hcm-meta");
  if (!meta) {
    meta = document.createElement("div");
    meta.className = "hcm-meta";
    root.appendChild(meta);
  }
  const mp = Math.max(0, Math.min(1, (lt - 0.6) / 1.2));
  const me = 1 - Math.pow(1 - mp, 3);
  meta.textContent = metaText;
  meta.style.cssText =
    "position:absolute;bottom:8px;left:12px;" +
    "font-family:ui-monospace,Menlo,Consolas,monospace;" +
    "font-size:11px;letter-spacing:0.12em;text-transform:uppercase;" +
    "color:" + accent + ";opacity:" + me + ";" +
    "transform:translateY(" + (1 - me) * 6 + "px);" +
    "white-space:nowrap;";
},
  },
  "trial_toolnodecard": {
    hold: 2.4,
    note: "toolNodeCard：把一堆并列的工具压成等距可扫读的节点块，让观众一眼记住名称与编号。（来源：规格卡 pt_02_awangjiaer_m2_toolNodeCard 按需转换）",
    apply: function apply(scene, seg, lt, t) {
  const P = {
    abbrevText: (seg && seg.abbrevText) || "Hf",
    indexText: (seg && seg.indexText) || "01",
    cardSizePct: (seg && typeof seg.cardSizePct === "number") ? seg.cardSizePct : 11,
    cornerRadiusPx: (seg && typeof seg.cornerRadiusPx === "number") ? seg.cornerRadiusPx : 16,
    accentColor: (seg && seg.accentColor) || "#123a6b",
    labelText: (seg && (seg.text || seg.label || seg.headline)) || ""
  };

  const DUR = 2.4;
  const p = Math.max(0, Math.min(1, lt / DUR));

  // easing helpers (deterministic)
  const easeOutCubic = x => 1 - Math.pow(1 - x, 3);
  const easeOutBack = x => {
    const c1 = 1.70158, c3 = c1 + 1;
    return 1 + c3 * Math.pow(x - 1, 3) + c1 * Math.pow(x - 1, 2);
  };
  const clamp01 = x => x < 0 ? 0 : x > 1 ? 1 : x;

  // root container
  let root = scene.querySelector(".toolNodeCard-root");
  if (!root) {
    root = document.createElement("div");
    root.className = "toolNodeCard-root";
    scene.appendChild(root);
  }
  root.style.position = "absolute";
  root.style.inset = "0";
  root.style.display = "flex";
  root.style.flexDirection = "column";
  root.style.alignItems = "center";
  root.style.justifyContent = "center";
  root.style.pointerEvents = "none";
  root.style.fontFamily = "system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif";

  // measure scene
  const W = scene.clientWidth || 800;
  const H = scene.clientHeight || 600;
  const size = Math.max(40, (P.cardSizePct / 100) * W);

  // card wrapper (for entrance transform)
  let card = root.querySelector(".toolNodeCard-card");
  if (!card) {
    card = document.createElement("div");
    card.className = "toolNodeCard-card";
    root.appendChild(card);
  }

  // entrance: scale + fade + slight rise
  const enterP = clamp01(p / 0.55);
  const eScale = 0.6 + 0.4 * easeOutBack(enterP);
  const eOpacity = easeOutCubic(enterP);
  const eRise = (1 - easeOutCubic(enterP)) * size * 0.35;

  card.style.width = size + "px";
  card.style.height = size + "px";
  card.style.position = "relative";
  card.style.borderRadius = P.cornerRadiusPx + "px";
  card.style.background = P.accentColor;
  card.style.border = "2px solid #ffffff";
  card.style.boxSizing = "border-box";
  card.style.display = "flex";
  card.style.alignItems = "center";
  card.style.justifyContent = "center";
  card.style.opacity = String(eOpacity);
  card.style.transform = `translateY(${eRise}px) scale(${eScale})`;
  card.style.transformOrigin = "center center";
  card.style.boxShadow = "0 6px 18px rgba(0,0,0,0.28)";

  // index (top-left)
  let idx = card.querySelector(".toolNodeCard-index");
  if (!idx) {
    idx = document.createElement("div");
    idx.className = "toolNodeCard-index";
    card.appendChild(idx);
  }
  idx.textContent = P.indexText;
  idx.style.position = "absolute";
  idx.style.top = Math.max(4, size * 0.08) + "px";
  idx.style.left = Math.max(6, size * 0.1) + "px";
  idx.style.color = "rgba(255,255,255,0.62)";
  idx.style.fontSize = Math.max(9, size * 0.14) + "px";
  idx.style.fontWeight = "500";
  idx.style.letterSpacing = "0.04em";
  idx.style.lineHeight = "1";
  idx.style.opacity = String(clamp01((p - 0.15) / 0.35));

  // abbreviation (center)
  let abbr = card.querySelector(".toolNodeCard-abbr");
  if (!abbr) {
    abbr = document.createElement("div");
    abbr.className = "toolNodeCard-abbr";
    card.appendChild(abbr);
  }
  abbr.textContent = P.abbrevText;
  abbr.style.color = "#ffffff";
  abbr.style.fontSize = Math.max(16, size * 0.42) + "px";
  abbr.style.fontWeight = "800";
  abbr.style.lineHeight = "1";
  abbr.style.letterSpacing = "-0.01em";
  abbr.style.textAlign = "center";
  abbr.style.userSelect = "none";
  const abbrP = clamp01((p - 0.2) / 0.4);
  abbr.style.opacity = String(easeOutCubic(abbrP));
  abbr.style.transform = `scale(${0.85 + 0.15 * easeOutCubic(abbrP)})`;

  // label below
  let label = root.querySelector(".toolNodeCard-label");
  if (!label) {
    label = document.createElement("div");
    label.className = "toolNodeCard-label";
    root.appendChild(label);
  }
  label.textContent = P.labelText;
  label.style.marginTop = Math.max(8, size * 0.14) + "px";
  label.style.color = "#111111";
  label.style.fontSize = Math.max(11, size * 0.16) + "px";
  label.style.fontWeight = "600";
  label.style.textAlign = "center";
  label.style.maxWidth = (size * 1.6) + "px";
  label.style.lineHeight = "1.25";
  label.style.whiteSpace = "nowrap";
  label.style.overflow = "hidden";
  label.style.textOverflow = "ellipsis";
  const labelP = clamp01((p - 0.4) / 0.45);
  label.style.opacity = String(easeOutCubic(labelP));
  label.style.transform = `translateY(${(1 - easeOutCubic(labelP)) * 8}px)`;

  // subtle pulse settle at end
  const settle = clamp01((p - 0.75) / 0.25);
  if (settle > 0) {
    const pulse = 1 + 0.02 * Math.sin(settle * Math.PI);
    card.style.transform = `translateY(${eRise}px) scale(${eScale * pulse})`;
  }
},
  },
  "trial_connectorline": {
    hold: 2.4,
    note: "connectorLine：把并列卡片串成有先后顺序的流程，视觉上表达「串起来用」。（来源：规格卡 pt_02_awangjiaer_m2_connectorLine 按需转换）",
    apply: function apply(scene, seg, lt, t) {
  const P = {
    lineColor: '#D73729',
    strokePx: 3,
    elbowRadiusPx: 16,
    segmentGapPct: 3
  };
  const DUR = 2.4;

  // 幂等容器
  let root = scene.querySelector('[data-connector-line]');
  if (!root) {
    root = document.createElement('div');
    root.setAttribute('data-connector-line', '1');
    root.style.position = 'absolute';
    root.style.inset = '0';
    root.style.pointerEvents = 'none';
    root.style.overflow = 'visible';
    scene.appendChild(root);
  }

  // 卡片布局：从 seg 里取卡片信息（bubbles / form 等），只读
  const cards = (seg && (seg.bubbles || seg.form || seg.cards)) || [];
  const n = Array.isArray(cards) ? cards.length : 0;

  // 清理旧 svg
  let svg = root.querySelector('svg');
  if (!svg) {
    svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    svg.style.position = 'absolute';
    svg.style.inset = '0';
    svg.style.width = '100%';
    svg.style.height = '100%';
    svg.style.overflow = 'visible';
    root.appendChild(svg);
  }
  while (svg.firstChild) svg.removeChild(svg.firstChild);

  if (n < 2) return;

  const W = scene.clientWidth || 800;
  const H = scene.clientHeight || 400;
  svg.setAttribute('viewBox', `0 0 ${W} ${H}`);
  svg.setAttribute('preserveAspectRatio', 'none');

  // 卡片几何：横向等分排列，卡片宽 = W / n 的 80%
  const cardW = (W / n) * 0.8;
  const gap = (W / n) * 0.2;
  const cardH = Math.min(H * 0.5, 120);
  const cardY = (H - cardH) / 2;
  const gapPx = cardW * (P.segmentGapPct / 100);

  // 构造折线路径：从卡片 i 右侧 -> 向下/向上到下一卡片左侧
  // 每段：水平出 -> 圆弧转折 -> 竖直 -> 圆弧转折 -> 水平入
  const r = P.elbowRadiusPx;
  const sw = P.strokePx;

  // 计算每段路径
  const segments = [];
  for (let i = 0; i < n - 1; i++) {
    const x1 = (W / n) * i + (W / n - cardW) / 2 + cardW + gapPx;
    const x2 = (W / n) * (i + 1) + (W / n - cardW) / 2 - gapPx;
    const y1 = cardY + cardH / 2;
    const y2 = cardY + cardH / 2;
    // 交替上下错位，让折线有转折感
    const midY = i % 2 === 0 ? cardY + cardH + 30 : cardY - 30;
    const dir = i % 2 === 0 ? 1 : -1;

    const xm = (x1 + x2) / 2;
    // 水平 -> 圆弧 -> 竖直 -> 圆弧 -> 水平
    const d = [
      `M ${x1} ${y1}`,
      `L ${xm - r} ${y1}`,
      `Q ${xm} ${y1} ${xm} ${y1 + dir * r}`,
      `L ${xm} ${midY - dir * r}`,
      `Q ${xm} ${midY} ${xm + r} ${midY}`,
      `L ${x2 - r} ${midY}`,
      `Q ${x2} ${midY} ${x2} ${midY - dir * r}`,
      `L ${x2} ${y2 + dir * r}`,
      `Q ${x2} ${y2} ${x2 - r} ${y2}`,
      `L ${x2} ${y2}`
    ].join(' ');

    segments.push({ d, x1, x2, y1, y2, midY });
  }

  // 逐段生长动画：总时长 DUR，每段分到 DUR / segments.length
  const segDur = DUR / segments.length;
  const totalLen = segments.reduce((acc, s) => acc + estimateLen(s), 0);

  let elapsed = 0;
  segments.forEach((s, idx) => {
    const localStart = idx * segDur;
    const localEnd = localStart + segDur;
    const p = lt <= localStart ? 0 : lt >= localEnd ? 1 : (lt - localStart) / segDur;
    // easeOut
    const e = 1 - Math.pow(1 - p, 3);

    const path = document.createElementNS('http://www.w3.org/2000/svg', 'path');
    path.setAttribute('d', s.d);
    path.setAttribute('fill', 'none');
    path.setAttribute('stroke', P.lineColor);
    path.setAttribute('stroke-width', sw);
    path.setAttribute('stroke-linecap', 'round');
    path.setAttribute('stroke-linejoin', 'round');

    // 用 dash 实现生长
    const len = estimateLen(s);
    path.setAttribute('stroke-dasharray', `${len}`);
    path.setAttribute('stroke-dashoffset', `${len * (1 - e)}`);

    svg.appendChild(path);
    elapsed += len;
  });

  function estimateLen(s) {
    // 粗略估算路径长度
    const dx = Math.abs(s.x2 - s.x1);
    const dy = Math.abs(s.midY - s.y1) + Math.abs(s.y2 - s.midY);
    return dx + dy + 40;
  }
},
  },
  "trial_stepheaderbar": {
    hold: 2.4,
    note: "stepHeaderBar：给整段视频装一个编辑部式的目录条，观众随时知道当前在第几步。（来源：规格卡 pt_02_awangjiaer_m2_stepHeaderBar 按需转换）",
    apply: function apply(scene, seg, lt, t) {
  const ACCENT = "#D73729";
  const DUR = 2.4;
  const p = Math.max(0, Math.min(1, lt / DUR));

  // 幂等自建容器
  let bar = scene.querySelector('[data-role="stepHeaderBar"]');
  if (!bar) {
    bar = document.createElement("div");
    bar.setAttribute("data-role", "stepHeaderBar");
    bar.style.cssText = [
      "position:absolute",
      "left:0",
      "right:0",
      "top:0",
      "display:flex",
      "align-items:center",
      "justify-content:space-between",
      "box-sizing:border-box",
      "padding:14px 28px",
      "font-family:system-ui,-apple-system,'Helvetica Neue',Arial,sans-serif",
      "pointer-events:none",
      "z-index:10"
    ].join(";");
    scene.appendChild(bar);
  }

  // 左侧：红方块 + 粗体标题
  let left = bar.querySelector('[data-role="shb-left"]');
  if (!left) {
    left = document.createElement("div");
    left.setAttribute("data-role", "shb-left");
    left.style.cssText = "display:flex;align-items:center;gap:10px;";
    bar.appendChild(left);
  }

  let sq = left.querySelector('[data-role="shb-square"]');
  if (!sq) {
    sq = document.createElement("div");
    sq.setAttribute("data-role", "shb-square");
    sq.style.cssText = "width:10px;height:10px;flex:0 0 auto;";
    left.appendChild(sq);
  }
  sq.style.background = ACCENT;
  sq.style.transform = "scale(" + (0.6 + 0.4 * Math.min(1, p * 2)) + ")";
  sq.style.opacity = String(Math.min(1, p * 2));

  let title = left.querySelector('[data-role="shb-title"]');
  if (!title) {
    title = document.createElement("div");
    title.setAttribute("data-role", "shb-title");
    title.style.cssText = [
      "font-weight:700",
      "font-size:16px",
      "letter-spacing:0.5px",
      "color:#111",
      "white-space:nowrap"
    ].join(";");
    left.appendChild(title);
  }
  const titleText = (seg && (seg.headline || seg.text)) ? String(seg.headline || seg.text) : "01 想 · 工具名";
  title.textContent = titleText;
  title.style.opacity = String(Math.min(1, p * 2.5));
  title.style.transform = "translateX(" + (-8 * (1 - Math.min(1, p * 2.5))) + "px)";

  // 右侧：等分步骤标签
  let right = bar.querySelector('[data-role="shb-right"]');
  if (!right) {
    right = document.createElement("div");
    right.setAttribute("data-role", "shb-right");
    right.style.cssText = "display:flex;align-items:stretch;gap:0;";
    bar.appendChild(right);
  }

  const labels = ["01 想", "02 听", "03 剪", "04 动"];
  const activeIndex = 0;

  // 清理多余/补齐
  while (right.children.length > labels.length) right.removeChild(right.lastChild);
  while (right.children.length < labels.length) {
    const cell = document.createElement("div");
    cell.style.cssText = [
      "position:relative",
      "display:flex",
      "align-items:center",
      "justify-content:center",
      "padding:4px 14px",
      "font-size:12px",
      "font-weight:400",
      "letter-spacing:0.5px",
      "white-space:nowrap"
    ].join(";");
    const txt = document.createElement("span");
    txt.setAttribute("data-role", "shb-label");
    cell.appendChild(txt);
    const ul = document.createElement("div");
    ul.setAttribute("data-role", "shb-underline");
    ul.style.cssText = [
      "position:absolute",
      "left:8px",
      "right:8px",
      "bottom:0",
      "height:2px",
      "transform-origin:left center"
    ].join(";");
    cell.appendChild(ul);
    right.appendChild(cell);
  }

  for (let i = 0; i < labels.length; i++) {
    const cell = right.children[i];
    const txt = cell.querySelector('[data-role="shb-label"]');
    const ul = cell.querySelector('[data-role="shb-underline"]');
    const isActive = i === activeIndex;

    txt.textContent = labels[i];
    txt.style.color = isActive ? "#111" : "#888";
    txt.style.fontWeight = isActive ? "600" : "400";

    // 逐段入场：每段延迟 0.15s
    const local = Math.max(0, Math.min(1, (p - i * 0.06) / 0.5));
    cell.style.opacity = String(local);
    cell.style.transform = "translateY(" + (-6 * (1 - local)) + "px)";

    ul.style.background = ACCENT;
    if (isActive) {
      const up = Math.max(0, Math.min(1, (p - 0.35) / 0.6));
      ul.style.transform = "scaleX(" + up + ")";
      ul.style.opacity = "1";
    } else {
      ul.style.transform = "scaleX(0)";
      ul.style.opacity = "0";
    }
  }
},
  },
  "trial_floatinglabeltag": {
    hold: 2.4,
    note: "floatingLabelTag：在满屏信息里插一个短口播关键词，让注意力落到一句话上。（来源：规格卡 pt_02_awangjiaer_m2_floatingLabelTag 按需转换）",
    apply: function apply(scene, seg, lt, t) {
  const params = {
    labelText: (seg && (seg.text || seg.headline || seg.keyword)) || "关键词",
    fillColor: "#FFFFFF",
    shadowBlurPx: 18,
    tiltDeg: 0
  };

  const DURATION = 2.4;
  const p = Math.max(0, Math.min(1, lt / DURATION));

  // 缓动：入场用 easeOutCubic，出场用 easeInCubic
  const easeOut = 1 - Math.pow(1 - p, 3);
  const easeIn = p * p * p;

  // 入场 0~0.35 上升淡入，0.35~0.85 保持，0.85~1 淡出
  let opacity, scale, offsetY;
  if (p < 0.35) {
    const q = p / 0.35;
    opacity = easeOut * q;
    scale = 0.85 + 0.15 * easeOut;
    offsetY = 24 * (1 - easeOut);
  } else if (p < 0.85) {
    opacity = 1;
    scale = 1;
    offsetY = 0;
  } else {
    const q = (p - 0.85) / 0.15;
    opacity = 1 - easeIn * q;
    scale = 1 - 0.08 * easeIn * q;
    offsetY = -12 * easeIn * q;
  }

  // 轻微浮动（确定性正弦，基于 lt）
  const floatY = Math.sin(lt * 2.2) * 3 * (p > 0.35 && p < 0.85 ? 1 : 0);

  // 幂等自建容器
  let el = scene.querySelector('[data-floating-label-tag]');
  if (!el) {
    el = document.createElement('div');
    el.setAttribute('data-floating-label-tag', '1');
    scene.appendChild(el);
  }

  const fontSize = Math.max(14, Math.round(scene.clientHeight * 0.04)) || 22;

  el.style.cssText = [
    'position:absolute',
    'left:50%',
    'top:50%',
    'transform:translate(-50%,-50%) translateY(' + (offsetY + floatY) + 'px) rotate(' + params.tiltDeg + 'deg) scale(' + scale + ')',
    'opacity:' + opacity,
    'background:' + params.fillColor,
    'color:' + (params.fillColor === '#FFFFFF' || params.fillColor === '#ffffff' ? '#111111' : '#FFFFFF'),
    'font-size:' + fontSize + 'px',
    'font-weight:600',
    'font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif',
    'letter-spacing:0.02em',
    'padding:' + Math.round(fontSize * 0.5) + 'px ' + Math.round(fontSize * 1.1) + 'px',
    'border-radius:8px',
    'box-shadow:0 ' + Math.round(params.shadowBlurPx * 0.4) + 'px ' + params.shadowBlurPx + 'px rgba(0,0,0,0.28)',
    'white-space:nowrap',
    'pointer-events:none',
    'will-change:transform,opacity',
    'z-index:10'
  ].join(';');

  el.textContent = params.labelText;
},
  },
  "trial_dotgridbackground_2": {
    hold: 2.4,
    note: "dotGridBackground：给图形讲解页提供统一浅色底纹和网格秩序感。（来源：规格卡 pt_ui20261125_duibiaoshijue_dotGridBackground 按需转换）",
    apply: function apply(scene, seg, lt, t) {
  const params = {
    bgColor: '#EDF0F2',
    dotColor: '#D5DBE0',
    dotSize: 2,
    gap: 20
  };

  // 幂等自建容器
  let root = scene.querySelector('.dotGridBackground');
  if (!root) {
    root = document.createElement('div');
    root.className = 'dotGridBackground';
    root.style.position = 'absolute';
    root.style.inset = '0';
    root.style.pointerEvents = 'none';
    root.style.overflow = 'hidden';
    scene.appendChild(root);
  }

  // 入场进度（约 2.4s）
  const dur = 2.4;
  const p = Math.min(1, Math.max(0, lt / dur));
  const ease = 1 - Math.pow(1 - p, 3);

  // 底色
  root.style.backgroundColor = params.bgColor;

  // 点阵层
  let layer = root.querySelector('.dotGridLayer');
  if (!layer) {
    layer = document.createElement('div');
    layer.className = 'dotGridLayer';
    layer.style.position = 'absolute';
    layer.style.inset = '0';
    root.appendChild(layer);
  }

  const size = params.dotSize;
  const gap = params.gap;
  const r = size / 2;

  // 用 radial-gradient 画圆点，background-size 控制间距
  const grad = `radial-gradient(circle at ${r}px ${r}px, ${params.dotColor} ${r}px, transparent ${r}px)`;
  layer.style.backgroundImage = grad;
  layer.style.backgroundSize = `${gap}px ${gap}px`;
  layer.style.backgroundRepeat = 'repeat';

  // 入场：整体淡入 + 轻微缩放，确定性
  layer.style.opacity = String(ease);
  layer.style.transform = `scale(${0.96 + 0.04 * ease})`;
  layer.style.transformOrigin = 'center center';
},
  },
  "trial_processnodechain": {
    hold: 2.4,
    note: "processNodeChain：用编号方块和红线表达步骤先后及与上层卡片的归属。（来源：规格卡 pt_ui20261125_duibiaoshijue_processNodeChain 按需转换）",
    apply: function apply(scene, seg, lt, t) {
  const DUR = 2.4;
  const p = Math.max(0, Math.min(1, lt / DUR));

  // 参数
  const nodeColor = "#1F2A44";
  const lineColor = "#E63B2E";
  const activeIndex = 0;

  // 解析节点
  let nodes = [];
  try {
    const raw = seg && seg.nodes ? seg.nodes : "[]";
    nodes = typeof raw === "string" ? JSON.parse(raw) : raw;
  } catch (e) { nodes = []; }
  if (!Array.isArray(nodes) || nodes.length === 0) {
    nodes = [
      { abbr: "01", name: "准备" },
      { abbr: "02", name: "处理" },
      { abbr: "03", name: "校验" },
      { abbr: "04", name: "完成" }
    ];
  }

  // 幂等容器
  let root = scene.querySelector(".processNodeChain");
  if (!root) {
    root = document.createElement("div");
    root.className = "processNodeChain";
    scene.appendChild(root);
  }
  root.style.cssText =
    "position:relative;display:flex;align-items:center;justify-content:flex-start;" +
    "gap:0;padding:24px 16px;box-sizing:border-box;width:100%;height:100%;" +
    "font-family:system-ui,-apple-system,'Segoe UI',sans-serif;";

  // 清空重建（幂等）
  root.innerHTML = "";

  const NODE_W = 64, NODE_H = 64, GAP = 56;
  const totalW = nodes.length * NODE_W + (nodes.length - 1) * GAP;
  const startX = 16;
  const centerY = 24 + NODE_H / 2;

  // SVG 连线层
  const svgNS = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(svgNS, "svg");
  svg.setAttribute("width", totalW + startX * 2);
  svg.setAttribute("height", NODE_H + 48);
  svg.style.cssText =
    "position:absolute;left:0;top:0;pointer-events:none;overflow:visible;";
  root.appendChild(svg);

  // 节点方块
  const nodeEls = [];
  nodes.forEach((n, i) => {
    const el = document.createElement("div");
    el.style.cssText =
      "position:relative;width:" + NODE_W + "px;height:" + NODE_H + "px;" +
      "border-radius:12px;background:" + nodeColor + ";" +
      "color:#fff;display:flex;flex-direction:column;align-items:center;" +
      "justify-content:center;box-sizing:border-box;z-index:2;" +
      "box-shadow:0 2px 6px rgba(0,0,0,0.18);" +
      "transition:none;";
    const abbr = document.createElement("div");
    abbr.textContent = n.abbr || String(i + 1).padStart(2, "0");
    abbr.style.cssText =
      "font-size:18px;font-weight:700;line-height:1;letter-spacing:0.5px;";
    const name = document.createElement("div");
    name.textContent = n.name || "";
    name.style.cssText =
      "font-size:11px;opacity:0.75;margin-top:4px;line-height:1;";
    el.appendChild(abbr);
    el.appendChild(name);
    root.appendChild(el);
    nodeEls.push(el);
  });

  // 布局：用绝对定位保证确定性
  nodeEls.forEach((el, i) => {
    el.style.position = "absolute";
    el.style.left = (startX + i * (NODE_W + GAP)) + "px";
    el.style.top = "24px";
  });

  // 入场：节点逐个缩放淡入
  nodeEls.forEach((el, i) => {
    const local = Math.max(0, Math.min(1, (p * nodes.length - i) / 0.6));
    const e = 1 - Math.pow(1 - local, 3);
    el.style.opacity = String(e);
    el.style.transform = "scale(" + (0.6 + 0.4 * e) + ")";
  });

  // 高亮当前节点
  nodeEls.forEach((el, i) => {
    if (i === activeIndex) {
      el.style.boxShadow =
        "0 0 0 3px " + lineColor + ", 0 4px 12px rgba(230,59,46,0.35)";
    } else {
      el.style.boxShadow = "0 2px 6px rgba(0,0,0,0.18)";
    }
  });

  // 连线：红色直角折线，按进度逐段绘制
  const segCount = nodes.length - 1;
  const drawP = Math.max(0, Math.min(1, (p - 0.35) / 0.65));
  for (let i = 0; i < segCount; i++) {
    const x1 = startX + i * (NODE_W + GAP) + NODE_W;
    const x2 = startX + (i + 1) * (NODE_W + GAP);
    const y1 = centerY;
    const y2 = centerY;
    const midX = (x1 + x2) / 2;

    // 直角折线：右 -> 下/上 -> 右（这里水平对齐，用轻微下折表现归属感）
    const dip = 10;
    const d = "M " + x1 + " " + y1 +
              " L " + midX + " " + y1 +
              " L " + midX + " " + (y1 + dip) +
              " L " + x2 + " " + (y2 + dip) +
              " L " + x2 + " " + y2;

    const path = document.createElementNS(svgNS, "path");
    path.setAttribute("d", d);
    path.setAttribute("fill", "none");
    path.setAttribute("stroke", lineColor);
    path.setAttribute("stroke-width", "2.5");
    path.setAttribute("stroke-linecap", "round");
    path.setAttribute("stroke-linejoin", "round");
    path.style.opacity = String(drawP);
    svg.appendChild(path);

    // 箭头
    if (drawP > 0.85) {
      const arrow = document.createElementNS(svgNS, "path");
      const ax = x2, ay = y2;
      arrow.setAttribute("d",
        "M " + (ax - 6) + " " + (ay - 4) +
        " L " + ax + " " + ay +
        " L " + (ax - 6) + " " + (ay + 4));
      arrow.setAttribute("fill", "none");
      arrow.setAttribute("stroke", lineColor);
      arrow.setAttribute("stroke-width", "2.5");
      arrow.setAttribute("stroke-linecap", "round");
      arrow.style.opacity = String((drawP - 0.85) / 0.15);
      svg.appendChild(arrow);
    }
  }
},
  },
  "trial_stickerlabel": {
    hold: 2.4,
    note: "stickerLabel：给关键词或界面对象加醒目的贴纸式批注。（来源：规格卡 pt_ui20261125_duibiaoshijue_stickerLabel 按需转换）",
    apply: function apply(scene, seg, lt, t) {
  const params = {
    text: "标签",
    bgColor: "#E63B2E",
    rotateDeg: -3,
    whiteBorder: true
  };

  const text = (seg && (seg.text || seg.headline)) || params.text;
  const bgColor = params.bgColor;
  const rotateDeg = params.rotateDeg;
  const whiteBorder = params.whiteBorder;

  const DUR = 2.4;

  // 幂等自建容器
  let root = scene.querySelector(".stickerLabel-root");
  if (!root) {
    root = document.createElement("div");
    root.className = "stickerLabel-root";
    root.style.position = "absolute";
    root.style.left = "50%";
    root.style.top = "50%";
    root.style.pointerEvents = "none";
    root.style.willChange = "transform, opacity";
    scene.appendChild(root);
  }

  // 幂等自建贴纸
  let sticker = root.querySelector(".stickerLabel-sticker");
  if (!sticker) {
    sticker = document.createElement("div");
    sticker.className = "stickerLabel-sticker";
    sticker.style.position = "absolute";
    sticker.style.left = "0";
    sticker.style.top = "0";
    sticker.style.transformOrigin = "center center";
    sticker.style.whiteSpace = "nowrap";
    sticker.style.display = "inline-block";
    sticker.style.padding = "10px 22px";
    sticker.style.borderRadius = "14px";
    sticker.style.fontFamily = "system-ui, -apple-system, 'Segoe UI', sans-serif";
    sticker.style.fontWeight = "800";
    sticker.style.fontSize = "28px";
    sticker.style.letterSpacing = "0.5px";
    sticker.style.color = "#FFFFFF";
    sticker.style.boxSizing = "border-box";
    sticker.style.willChange = "transform, opacity";
    root.appendChild(sticker);
  }

  // 文案只取段数据
  if (sticker.textContent !== text) sticker.textContent = text;

  // 样式
  sticker.style.background = bgColor;
  if (whiteBorder) {
    sticker.style.border = "5px solid #FFFFFF";
    sticker.style.boxShadow =
      "0 6px 18px rgba(0,0,0,0.28), 0 2px 6px rgba(0,0,0,0.18)";
  } else {
    sticker.style.border = "none";
    sticker.style.boxShadow =
      "0 6px 18px rgba(0,0,0,0.28), 0 2px 6px rgba(0,0,0,0.18)";
  }

  // 入场进度（lt 相对时间，确定性）
  const p = lt <= 0 ? 0 : lt >= DUR ? 1 : lt / DUR;

  // 弹性缩放：0 -> 1.15 -> 1（用确定性缓动）
  const easeOutBack = (x) => {
    const c1 = 1.70158;
    const c3 = c1 + 1;
    return 1 + c3 * Math.pow(x - 1, 3) + c1 * Math.pow(x - 1, 2);
  };
  const scale = p < 0.55
    ? easeOutBack(p / 0.55) * 1.0
    : 1 + 0.15 * Math.sin(((p - 0.55) / 0.45) * Math.PI) * (1 - p);

  // 透明度：前 0.35 快速淡入
  const opacity = p < 0.35 ? p / 0.35 : 1;

  // 轻微上浮
  const rise = (1 - Math.min(1, p / 0.6)) * 18;

  // 微旋转 + 入场时额外摆动
  const wobble = p < 0.7 ? Math.sin(p * Math.PI * 3) * 4 * (1 - p) : 0;
  const rot = rotateDeg + wobble;

  // 居中定位：用 translate(-50%,-50%) 结合缩放与旋转
  sticker.style.opacity = String(opacity);
  sticker.style.transform =
    "translate(-50%, calc(-50% + " + rise.toFixed(2) + "px)) " +
    "rotate(" + rot.toFixed(2) + "deg) " +
    "scale(" + scale.toFixed(4) + ")";
},
  },
  "trial_chapterprogressnav": {
    hold: 2.4,
    note: "chapterProgressNav：标示当前章节并展示全片步骤进度。（来源：规格卡 pt_ui20261125_duibiaoshijue_chapterProgressNav 按需转换）",
    apply: function apply(scene, seg, lt, t) {
  const DUR = 2.4;
  const accent = (seg && seg.accentColor) || '#E63B2E';
  const steps = (seg && Array.isArray(seg.steps) && seg.steps.length)
    ? seg.steps
    : (seg && seg.bubbles && seg.bubbles.length ? seg.bubbles.map(b => typeof b === 'string' ? b : (b.text || b.label || '')) : []);
  const activeIndex = (seg && typeof seg.activeIndex === 'number') ? seg.activeIndex : 0;
  const showEnglish = (seg && seg.showEnglish !== undefined) ? seg.showEnglish : true;

  // 幂等自建容器
  let root = scene.querySelector('.chapterProgressNav');
  if (!root) {
    root = document.createElement('div');
    root.className = 'chapterProgressNav';
    scene.appendChild(root);
  }
  root.style.cssText = [
    'position:absolute',
    'left:0',
    'right:0',
    'top:0',
    'display:flex',
    'justify-content:space-between',
    'align-items:flex-start',
    'padding:16px 24px',
    'box-sizing:border-box',
    'font-family:system-ui,-apple-system,sans-serif',
    'pointer-events:none',
    'z-index:10'
  ].join(';');

  // 清理旧子节点（保持幂等）
  while (root.firstChild) root.removeChild(root.firstChild);

  const n = steps.length || 1;
  const p = Math.min(1, Math.max(0, lt / DUR));
  const ease = 1 - Math.pow(1 - p, 3);

  for (let i = 0; i < n; i++) {
    const item = document.createElement('div');
    item.style.cssText = [
      'position:relative',
      'flex:1 1 0',
      'text-align:center',
      'padding:6px 4px 10px',
      'box-sizing:border-box',
      'opacity:' + (ease * (i === activeIndex ? 1 : 0.55)).toFixed(3),
      'transform:translateY(' + ((1 - ease) * 8).toFixed(2) + 'px)',
      'transition:none'
    ].join(';');

    const label = document.createElement('div');
    const text = steps[i] != null ? String(steps[i]) : '';
    label.textContent = text;
    label.style.cssText = [
      'font-size:13px',
      'line-height:1.3',
      'color:' + (i === activeIndex ? accent : '#333'),
      'font-weight:' + (i === activeIndex ? '600' : '400'),
      'white-space:nowrap',
      'overflow:hidden',
      'text-overflow:ellipsis'
    ].join(';');
    item.appendChild(label);

    if (showEnglish) {
      const en = document.createElement('div');
      en.textContent = 'CH ' + String(i + 1).padStart(2, '0');
      en.style.cssText = [
        'font-size:10px',
        'letter-spacing:0.08em',
        'margin-top:2px',
        'color:' + (i === activeIndex ? accent : '#999'),
        'opacity:0.85'
      ].join(';');
      item.appendChild(en);
    }

    // 当前项下划线（用 ::after 等效：绝对定位伪元素）
    if (i === activeIndex) {
      const bar = document.createElement('div');
      const w = ease * 100;
      bar.style.cssText = [
        'position:absolute',
        'left:50%',
        'bottom:0',
        'height:2px',
        'width:' + w.toFixed(2) + '%',
        'transform:translateX(-50%)',
        'background:' + accent,
        'border-radius:1px',
        'opacity:' + ease.toFixed(3)
      ].join(';');
      item.appendChild(bar);
    }

    root.appendChild(item);
  }
},
  },
  "trial_20261127_112820": {
    hold: 2.4,
    note: "聊天气泡逐条弹出：知识口播里的对话演示/用户原话场景：气泡左→右交替错峰弹出，过冲回稳（disney settle）。文案只取段脚本自身，不编内容。（来源：规格卡 mt_chat_bubble 按需转换）",
    apply: function apply(scene, seg, lt, t) {
  const DUR = 2.4;
  const HOLD = 2.3;
  const ACCENT = (seg && (seg.accentColor || seg.color)) || '#4A90D9';
  const NEUTRAL = '#F2F4F7';
  const TEXT_COLOR = '#1F2933';

  // 幂等自建容器
  let layer = scene.querySelector('.fxChat');
  if (!layer) {
    layer = document.createElement('div');
    layer.className = 'fxChat';
    scene.appendChild(layer);
  }
  layer.style.position = 'absolute';
  layer.style.inset = '0';
  layer.style.display = 'flex';
  layer.style.flexDirection = 'column';
  layer.style.justifyContent = 'center';
  layer.style.alignItems = 'stretch';
  layer.style.gap = '10px';
  layer.style.padding = '24px';
  layer.style.boxSizing = 'border-box';
  layer.style.pointerEvents = 'none';

  // 取气泡文案：优先 seg.bubbles，否则按标点拆 seg.text（≤4条，只切不改字）
  let bubbles = [];
  if (seg && Array.isArray(seg.bubbles) && seg.bubbles.length) {
    bubbles = seg.bubbles.slice(0, 4).map(b => (typeof b === 'string' ? { text: b } : b));
  } else if (seg && typeof seg.text === 'string' && seg.text.trim()) {
    const parts = seg.text
      .split(/(?<=[。！？!?；;，,])/)
      .map(s => s.trim())
      .filter(Boolean);
    bubbles = parts.slice(0, 4).map(s => ({ text: s }));
  }
  if (!bubbles.length) return;

  // 每条气泡错峰时间
  const STAGGER = 0.28;
  const POP_DUR = 0.9;

  // 缓动：过冲回稳（disney settle）
  function settle(p) {
    if (p <= 0) return 0;
    if (p >= 1) return 1;
    // back-out with slight overshoot
    const c1 = 1.70158;
    const c3 = c1 + 1;
    return 1 + c3 * Math.pow(p - 1, 3) + c1 * Math.pow(p - 1, 2);
  }
  function easeOutCubic(p) {
    return 1 - Math.pow(1 - p, 3);
  }

  // 幂等更新每条气泡
  const existing = Array.from(layer.children);
  // 清理多余
  for (let i = existing.length - 1; i >= bubbles.length; i--) {
    layer.removeChild(existing[i]);
  }

  bubbles.forEach((b, i) => {
    let el = layer.children[i];
    if (!el) {
      el = document.createElement('div');
      el.className = 'fxChatBubble';
      layer.appendChild(el);
    }
    const isLeft = i % 2 === 0;
    const text = b.text != null ? String(b.text) : '';
    const role = b.role || (isLeft ? 'left' : 'right');

    // 样式
    el.style.alignSelf = isLeft ? 'flex-start' : 'flex-end';
    el.style.maxWidth = '72%';
    el.style.padding = '10px 14px';
    el.style.borderRadius = '16px';
    el.style.fontSize = '15px';
    el.style.lineHeight = '1.4';
    el.style.color = TEXT_COLOR;
    el.style.background = isLeft ? NEUTRAL : ACCENT;
    el.style.color = isLeft ? TEXT_COLOR : '#FFFFFF';
    el.style.boxShadow = '0 2px 8px rgba(0,0,0,0.08)';
    el.style.whiteSpace = 'pre-wrap';
    el.style.wordBreak = 'break-word';
    el.style.transformOrigin = isLeft ? 'left bottom' : 'right bottom';
    el.style.willChange = 'transform, opacity';
    el.textContent = text;

    // 入场进度
    const start = i * STAGGER;
    const local = lt - start;
    let p = 0;
    if (local > 0) p = Math.min(1, local / POP_DUR);

    // 过冲回稳：scale + 位移
    const s = settle(p);
    const scale = 0.6 + 0.4 * s;
    const ty = (1 - s) * 14;
    const tx = (1 - s) * (isLeft ? -10 : 10);
    const opacity = easeOutCubic(Math.min(1, p * 1.4));

    el.style.opacity = String(opacity);
    el.style.transform = `translate(${tx}px, ${ty}px) scale(${scale})`;

    // hold 后轻微淡出（保持确定性）
    if (lt > HOLD) {
      const fade = Math.min(1, (lt - HOLD) / 0.3);
      el.style.opacity = String(opacity * (1 - fade * 0.15));
    }
  });
},
  },
  "trial_darkfeaturecard": {
    hold: 2.4,
    note: "darkFeatureCard：把多个卖点整理成等宽卡片，降低信息阅读压力。（来源：规格卡 pt_19_paomian_jianying_open_darkFeatureCard 按需转换）",
    apply: function apply(scene, seg, lt, t) {
  const DUR = 2.4;
  const p = Math.max(0, Math.min(1, lt / DUR));
  const ease = 1 - Math.pow(1 - p, 3);

  const accent = (seg && seg.accentColor) || '#38bdf8';
  const title = (seg && (seg.title || seg.headline)) || '';
  const desc = (seg && (seg.desc || seg.text)) || '';
  const icon = (seg && seg.icon) || '';

  let root = scene.querySelector('.darkFeatureCard');
  if (!root) {
    root = document.createElement('div');
    root.className = 'darkFeatureCard';
    root.style.cssText = 'position:relative;display:flex;align-items:flex-start;gap:14px;' +
      'padding:18px 20px;border-radius:16px;box-sizing:border-box;' +
      'background:rgba(15,23,42,0.72);border:1px solid rgba(255,255,255,0.08);' +
      'backdrop-filter:blur(8px);-webkit-backdrop-filter:blur(8px);' +
      'font-family:system-ui,-apple-system,sans-serif;overflow:hidden;';
    const iconBox = document.createElement('div');
    iconBox.className = 'dfc-icon';
    iconBox.style.cssText = 'flex:0 0 auto;width:44px;height:44px;border-radius:12px;' +
      'display:flex;align-items:center;justify-content:center;' +
      'font-size:20px;line-height:1;box-sizing:border-box;';
    const body = document.createElement('div');
    body.className = 'dfc-body';
    body.style.cssText = 'flex:1 1 auto;min-width:0;display:flex;flex-direction:column;gap:6px;';
    const titleEl = document.createElement('div');
    titleEl.className = 'dfc-title';
    titleEl.style.cssText = 'font-size:16px;font-weight:600;color:#f1f5f9;line-height:1.3;' +
      'white-space:nowrap;overflow:hidden;text-overflow:ellipsis;';
    const descEl = document.createElement('div');
    descEl.className = 'dfc-desc';
    descEl.style.cssText = 'font-size:13px;font-weight:400;color:#94a3b8;line-height:1.45;';
    body.appendChild(titleEl);
    body.appendChild(descEl);
    root.appendChild(iconBox);
    root.appendChild(body);
    scene.appendChild(root);
  }

  const iconBox = root.querySelector('.dfc-icon');
  const titleEl = root.querySelector('.dfc-title');
  const descEl = root.querySelector('.dfc-desc');

  // 入场：整体上浮 + 淡入
  root.style.opacity = String(ease);
  root.style.transform = 'translateY(' + (14 * (1 - ease)) + 'px)';
  root.style.borderColor = 'rgba(255,255,255,' + (0.08 * ease) + ')';

  // 图标方块：强调色描边 + 底色，缩放弹入
  const iconScale = 0.7 + 0.3 * ease;
  iconBox.style.transform = 'scale(' + iconScale + ')';
  iconBox.style.opacity = String(ease);
  iconBox.style.background = 'rgba(56,189,248,' + (0.12 * ease) + ')';
  iconBox.style.border = '1px solid ' + accent;
  iconBox.style.color = accent;
  iconBox.style.boxShadow = '0 0 ' + (12 * ease) + 'px rgba(56,189,248,' + (0.25 * ease) + ')';
  iconBox.textContent = icon;

  // 文字：错峰淡入
  const tp = Math.max(0, Math.min(1, (lt - 0.15) / (DUR - 0.15)));
  const te = 1 - Math.pow(1 - tp, 3);
  titleEl.textContent = title;
  titleEl.style.opacity = String(te);
  titleEl.style.transform = 'translateX(' + (10 * (1 - te)) + 'px)';

  const dp = Math.max(0, Math.min(1, (lt - 0.35) / (DUR - 0.35)));
  const de = 1 - Math.pow(1 - dp, 3);
  descEl.textContent = desc;
  descEl.style.opacity = String(de);
  descEl.style.transform = 'translateX(' + (10 * (1 - de)) + 'px)';
},
  },
  "trial_20261128_164503": {
    hold: 2.5,
    note: "真实截图动效基座：用户提供的真实截图/界面图做底图，叠加三种动效：模拟点击（光标移动+波纹+按下感）、放大缩小（Ken Burns）、逐字输入（底部输入条+光标闪烁）。参数走 seg：mediaUrl=底图、shotMotion=click|zoom|typing、clickAt=[x,y] 相对坐标、typeText、zoomTo。适用：软件讲解/界面演示/产品截图——真实感+动感结合（2026-11-28 他拍板）。",
    apply: function (scene, seg, lt, t) {
  /* 真实截图动效基座（2026-11-28 他拍板：用户真实素材=底图，动效叠加）。
     三模式：click=模拟点击（光标移动+波纹+按下感）/ zoom=放大缩小（Ken Burns）
     / typing=逐字输入（底部输入条+光标闪烁）。
     参数：seg.mediaUrl 底图；seg.shotMotion 模式；seg.clickAt [0-1,0-1]；
     seg.typeText；seg.zoomTo；时长取 seg.cut_out-seg.cut_in。
     铁律遵守：无 Date.now/Math.random/CSS animation，__seek(t) 逐帧安全。 */
  var H = Math.max(0.8, ((+seg.cut_out || 0) - (+seg.cut_in || 0)) || 2);
  var img = seg.mediaUrl || (seg.data && seg.data.img) || '';
  var motion = seg.shotMotion || (seg.data && seg.data.motion) || 'zoom';
  var box = scene.querySelector('.shotBase');
  if (!box) {
    box = document.createElement('div');
    box.className = 'shotBase';
    box.style.cssText = 'position:absolute;inset:5% 6%;display:flex;align-items:center;justify-content:center;';
    var frame = document.createElement('div');
    frame.className = 'shotFrame';
    frame.style.cssText = 'position:relative;width:100%;height:100%;border-radius:14px;overflow:hidden;'
      + 'background:linear-gradient(160deg,#171a20,#222733);'
      + 'box-shadow:0 24px 60px -28px rgba(0,0,0,.55), inset 0 0 0 1px rgba(255,255,255,.08);';
    var im = document.createElement('img');
    im.className = 'shotImg';
    im.style.cssText = 'position:absolute;inset:0;width:100%;height:100%;object-fit:cover;display:block;';
    frame.appendChild(im);
    var ph = document.createElement('div');
    ph.className = 'shotPh';
    ph.style.cssText = 'position:absolute;inset:0;display:none;align-items:center;justify-content:center;'
      + 'color:rgba(255,255,255,.5);font:600 26px/1.6 system-ui,"Microsoft YaHei",sans-serif;letter-spacing:.06em;';
    frame.appendChild(ph);
    var cur = document.createElement('div');
    cur.className = 'shotCursor';
    cur.style.cssText = 'position:absolute;left:0;top:0;width:34px;height:34px;opacity:0;'
      + 'filter:drop-shadow(0 4px 10px rgba(0,0,0,.5));';
    cur.innerHTML = '<svg viewBox="0 0 24 24" width="34" height="34">'
      + '<path d="M5 3l14 8-6.2 1.6L16 20l-3 1.3-3.2-7.4L5 18z" fill="#ffffff" stroke="#171a20" stroke-width="1.2"/></svg>';
    frame.appendChild(cur);
    var rip = document.createElement('div');
    rip.className = 'shotRipple';
    rip.style.cssText = 'position:absolute;width:64px;height:64px;margin:-32px 0 0 -32px;border-radius:50%;'
      + 'border:3px solid #ffffff;opacity:0;left:-9999px;top:-9999px;';
    frame.appendChild(rip);
    var tbox = document.createElement('div');
    tbox.className = 'shotType';
    tbox.style.cssText = 'position:absolute;left:7%;right:7%;bottom:7%;display:none;'
      + 'background:rgba(14,17,23,.88);border:1px solid rgba(255,255,255,.16);border-radius:10px;'
      + 'padding:10px 14px;font:600 20px/1.5 system-ui,"Microsoft YaHei",sans-serif;color:#eef2f8;'
      + 'box-shadow:0 10px 30px -14px rgba(0,0,0,.5);white-space:nowrap;overflow:hidden;';
    var ttxt = document.createElement('span');
    ttxt.className = 'shotTypeTxt';
    var tcar = document.createElement('span');
    tcar.className = 'shotTypeCaret';
    tcar.style.cssText = 'display:inline-block;width:2px;height:1.15em;margin-left:3px;'
      + 'background:#7cb8ff;vertical-align:text-bottom;';
    tbox.appendChild(ttxt); tbox.appendChild(tcar);
    frame.appendChild(tbox);
    box.appendChild(frame);
    scene.appendChild(box);
  }
  var frame2 = box.querySelector('.shotFrame');
  var im2 = box.querySelector('.shotImg');
  var ph2 = box.querySelector('.shotPh');
  var cur2 = box.querySelector('.shotCursor');
  var rip2 = box.querySelector('.shotRipple');
  var tbox2 = box.querySelector('.shotType');
  var ttxt2 = box.querySelector('.shotTypeTxt');
  var tcar2 = box.querySelector('.shotTypeCaret');
  var url = String(img || '');
  if (url && im2.getAttribute('src') !== url) im2.setAttribute('src', url);
  im2.style.display = url ? 'block' : 'none';
  ph2.style.display = url ? 'none' : 'flex';
  if (!url) ph2.textContent = (seg.headline || seg.text || '真实截图待补');

  var fin = Math.min(1, lt / 0.5), fout = Math.min(1, Math.max(0, (H - lt) / 0.4));
  box.style.opacity = String(Math.min(fin, fout));
  box.style.transform = 'translateY(' + ((1 - fin) * 26 - (1 - fout) * 18) + 'px)';

  if (motion === 'zoom') {
    var z0 = 1.02, z1 = +(seg.zoomTo || (seg.data && seg.data.zoomTo) || 1.22);
    var p = Math.min(1, lt / H);
    var z = z0 + (z1 - z0) * (0.5 - 0.5 * Math.cos(Math.PI * p));
    im2.style.transform = 'scale(' + z.toFixed(4) + ')';
    cur2.style.opacity = '0';
    rip2.style.opacity = '0';
    tbox2.style.display = 'none';
  } else if (motion === 'click') {
    im2.style.transform = 'scale(1.02)';
    var ca = seg.clickAt || (seg.data && seg.data.clickAt) || [0.62, 0.5];
    var cx = ca[0] * frame2.clientWidth, cy = ca[1] * frame2.clientHeight;
    var start = Math.min(0.35, H * 0.18);
    var hitAt = Math.max(start + 0.5, H * 0.45);
    if (lt < start) {
      cur2.style.opacity = '0';
      rip2.style.opacity = '0';
    } else if (lt < hitAt) {
      var p2 = (lt - start) / (hitAt - start);
      var sx = cx + (1 - p2) * frame2.clientWidth * 0.45;
      var sy = cy + (1 - p2) * frame2.clientHeight * 0.55;
      cur2.style.opacity = String(0.55 + p2 * 0.45);
      cur2.style.transform = 'translate(' + sx.toFixed(1) + 'px,' + sy.toFixed(1) + 'px)';
      rip2.style.opacity = '0';
    } else {
      cur2.style.opacity = '1';
      cur2.style.transform = 'translate(' + cx.toFixed(1) + 'px,' + cy.toFixed(1) + 'px)';
      rip2.style.left = cx.toFixed(1) + 'px';
      rip2.style.top = cy.toFixed(1) + 'px';
      var rp = Math.min(1, (lt - hitAt) / 0.7);
      rip2.style.opacity = String(rp >= 1 ? 0 : (1 - rp) * 0.9);
      rip2.style.transform = 'scale(' + (0.5 + rp * 1.8).toFixed(3) + ')';
      im2.style.transform = 'scale(' + (rp < 0.35 ? 0.985 : 1.02) + ')';
    }
    tbox2.style.display = 'none';
  } else {
    im2.style.transform = 'scale(1.02)';
    cur2.style.opacity = '0';
    rip2.style.opacity = '0';
    var txt = String(seg.typeText || (seg.data && seg.data.typeText) || seg.headline || seg.text || '');
    var ts = Math.min(0.4, H * 0.15), tdur = Math.max(0.8, H * 0.5);
    var n = txt ? Math.max(0, Math.min(txt.length, Math.floor(((lt - ts) / tdur) * txt.length))) : 0;
    if (lt >= ts && txt) {
      tbox2.style.display = 'block';
      ttxt2.textContent = txt.slice(0, n);
      tcar2.style.opacity = (((t * 2.4) % 1) < 0.55) ? '1' : '0.15';
    } else {
      tbox2.style.display = 'none';
    }
  }
},
  },
};
try { Object.assign(PART_FX, window.__TRIAL_PARTS__); }
catch (e) { console.warn('[trial_parts] PART_FX 合并失败（scene.js 未先加载？）', e); }
