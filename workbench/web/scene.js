/* CutDesk · scene.js —— 版式的唯一来源
 *
 * 工作台预览（app.js）和离线渲染（film.js）都从这里取版式。
 * 为什么必须共用：只要有两份，预览迟早和成片不一致，那就等于骗自己。
 *
 * 这份文件里只有「像素怎么摆」，没有任何状态、没有 DOM 操作、没有事件。
 * 所有函数都是纯函数：给定 (段数据, 段号, 段内时间) 就返回确定结果。
 *
 * ── 版式的两条硬规矩（2026-11-22 定） ──
 *   1. 人像只有两种形态：**全屏铺满** 或 **左下角小窗悬浮**。
 *      不做左右分屏。分屏是「左边一块图、右边一块字」的 PPT 思维，
 *      真人出镜要的是存在感，把他挤成半幅竖条等于自废。
 *   2. 人像永远在左侧或左下角，不放右侧。右侧放人是「访谈节目」的语法，
 *      第一人称口播要盯着观众，视线在左边更顺。
 */

const FPS = 30;

/* ── 人像形态库 ──
 * 每个形态 = 一块矩形 + 它在画面里的位置 + 文字区跟着去哪。
 * mode 只有 cover：矩形给多大，人像就裁着填满多大，绝不留黑边。
 *
 * full  全屏铺满 —— 1920×1080 整幅，最有压迫感，适合开场 / 卖点 / 收尾
 * pip   左下角小窗 —— 560×348 悬浮，留出画面让文字和素材呼吸，适合背景陈述
 * left  人像在左   —— 贴左边缘竖条。**语义：对话感**，适合互动性高的片段
 * right 人像在右   —— 贴右边缘竖条。**语义：教学感**，适合教学/操作步骤演示
 *
 * left/right 不是两个对称的几何选项（用户 2026-11-23 明确定义）：
 *   人像在左 → 空间上有对话感 → 互动类内容
 *   人像在右 → 更强的教学感 → 教学内容、操作步骤演示
 * 改这两个数值前先想清楚是不是在破坏这个语义。
 */
/* ★★★ 版式库已清空（2026-11-24 22:15，用户拍板「这 11 个都不是我要的，都删除」）★★★
 *
 * 原来这里有 4 个版式（full / pip / left / right），是拍脑袋定的几何方案，
 * 不是从对标学来的 —— 用户明确要求全部删除。**它们不再是资产。**
 *
 * 只留一个 **中性占位**：满幅铺满、无装饰、文字下半幅。
 * 它不是"版式"，是渲染兜底：删干净了人像就没有落脚点，画面根本出不来。
 * 判断标准：占位不表达任何审美主张，学来的版式才表达。
 *
 * 学来的版式 → 由投喂蒸馏入库后写进 library/assets.json，运行时合并进 FORM，
 * 命名带来源样本 id，可溯源、可淘汰。代码里**不许再手写版式**。
 */
const NEUTRAL_FORM = { mode: 'cover', bx: 0, by: 0, bw: 1920, bh: 1080, zone: 'full' };

const FORM = {
  neutral: { name: '中性占位（未学到版式）', ...NEUTRAL_FORM },
  // ★ 审计 P1-1 方案A（2026-11-26）：补 full/pip 两个人像窗口几何。
  //   原来只有 neutral，检查器「全屏/小窗」按钮点了没反应（FORM 没键，
  //   formOf 回落 undefined→白屏，editor 回落 neutral→成片不变）。
  //   这里是人像窗口矩形（结构），不是审美版式——配色标题仍只从学来的版式读。
  //   pip = 右下小窗 30%×40%（576×432），边距 40px，文字区仍占全宽。
  full: { name: '全屏', mode: 'cover', bx: 0, by: 0, bw: 1920, bh: 1080, zone: 'full' },
  pip: { name: '小窗', mode: 'contain', bx: 1304, by: 608, bw: 576, bh: 432, zone: 'full' },
};

/* 段落类型 → 默认形态。库是空的，所以一切落到中性占位。 */
const LAYOUT = {
  talking: NEUTRAL_FORM,
  broll: NEUTRAL_FORM,
  wide: NEUTRAL_FORM,
};

/* 文字区。人像形状一变，文字就得换一块地方，否则一定撞。
 *
 * full：文字落在画面下半部，画在人像**后面**。字被头挡住一截是这个版式的
 *       本来面目（字在人后），不做任何补救 —— 蒙版、描边、投影全都不用。
 *       想更清楚就调字号或挪位置，不往人像上糊东西。
 * pip ：**角落小窗**（64,760 起，420×236）→ 文字走上方整幅，避开小窗。
 *       高度到 700 就收：小窗上沿在 y=760，字幕要落在它之上，
 *       给 60px 安全间隙，否则字幕会压住正文最后一行。
 * left：人像侧栏在左（14~514），文字全走右边 560 起，宽到 1824。
 * right：镜像 —— 人像占 1406~1906，文字走左边 96 起，宽到 1310。
 */
/* 文字区。库空了，只剩中性占位那一块区域。 */
const ZONE = {
  full: { x: 96, y: 448, w: 1120, h: 508 },
};

const ROLE_COLOR = {
  hook: '#f2653b',
  twist: '#e8b93a',
  context: '#8d9199',
  feature: '#4ea1ff',
  material: '#3ecf8e',
  proof: '#a78bfa',
  season: '#f2653b',
  cta: '#f2653b',
};

const ROLE_CN = {
  hook: '开场', twist: '反转', context: '背景', feature: '卖点',
  material: '材质', proof: '实证', season: '季节', cta: '收尾',
};

const SHOT_CN = { talking: '人像', broll: '特写', wide: '远景' };
const FORM_CN = { neutral: '中性占位（未学到版式）', full: '全屏',
  pip: '小窗', left: '人像在左', right: '人像在右' };

/* ★ 强调词表已清空（2026-11-24 22:23 用户拍板）：原来 14 个词
   （智商税/漏水/保温…）是拍脑袋挑的，决定哪些字被高亮 —— 这是一种审美预设。
   现在一律不高亮；学来的强调规则从投喂资产里来（带来源样本）。 */
const EMPHASIS = [];

/* ── 零件库 → 画面效果 ──
 * 这张表是「零件到底能画出什么」的**唯一真值**。
 * ai/knowledge.py 的 rendered_part_ids() 会直接正则读这张表，
 * 所以：新加零件必须在这里登记一行，否则编排环节会认为它不可渲染、
 * 直接拒绝，用户永远选不到「点了没反应」的零件。
 *
 * 每个零件给出它的**参数**，不是一句说明：
 *   in   = [延迟秒, 时长秒, 方向]      → 入场动画（走 animOf）
 *   theme= 该零件要求的视觉基调        → 影响配色/背景
 *   hold = 额外停留秒（>0 时 __motionRanges 会把静态段也当动效）
 *   fx   = 特殊绘制（划线/闪白/数字）   → sceneHTML 里按这个画
 */
/* ★★★ 零件库已清空（2026-11-24 22:15，用户拍板）★★★
 *
 * 原来这里登记了 6 个零件（上浮淡入 / 缩放弹出 / 数字滚动 / 闪白转场 /
 * 长停留 / 划线强调）+ 3 个画幅级开关（底部字幕 / HUD / 网格底纹）。
 * 全部是拍脑袋定的，没有一个是从对标拆出来的 —— 用户要求全删。
 *
 * 空表是**正确状态**，不是故障：
 *   - ai/knowledge.py 的 rendered_part_ids() 会读出空集 → 编排环节知道
 *     「现在没有任何可用零件」，不会瞎选、也不会给用户一个点了没反应的选项
 *   - 零件从投喂来：反拆一条对标 → 生成组件代码 → 用户确认 → 写进
 *     library/assets.json → 这里运行时合并进来。**代码里不许再手写零件。**
 *   - 渲染器本身不依赖零件：没有零件时画面就是中性占位 + 文字，能出片。
 */
const PART_FX = {
  /* mt_chat_bubble（2026-11-26 进库，来源：vibe-motion 社区 wechat-2d-render 模式蒸馏，
     暂存区 _lab/vibemotion_upstream/skills/_kline与chat模式蒸馏.md）：
     聊天气泡逐条弹出 —— 知识分享口播里的「对话演示 / 用户原话」场景。
     文案只用段脚本自身（s.bubbles 优先，缺省按标点把 s.text 拆开），不编内容。
     hold 2.3s：4 条气泡错峰入场（0.4s 间隔）+ 0.5s 动效，静态帧判定必须盖住全程。 */
  "mt_chat_bubble": { fx: "chatBubbles", hold: 2.3, note: "聊天气泡逐条弹出（对话演示/用户原话）" },
};

/* 取这一段用到的所有零件效果（段数据里没写 parts 就返回空） */
function segFx(s) {
  const out = {};
  for (const id of (s.parts || [])) {
    const f = PART_FX[id];
    if (f) for (const k in f) if (k !== 'note') out[k] = f[k];
  }
  return out;
}

/* 取这一段该用哪个形态。
 *
 * ★ 优先级：零件 > 段上写死的 form > 按镜头类型取默认。
 *   为什么零件排第一（2026-11-24 改）：零件是用户在库里**明确选的那一条**，
 *   「选了左下小窗、画面还是全屏」是最糟的体验（看着像没生效）。
 *   段上的 form 是编排时的默认建议，可以被用户的选择覆盖。
 */
function formOf(s) {
  const X = segFx(s);
  if (X.form && FORM[X.form]) return FORM[X.form];
  if (s.form && FORM[s.form]) return FORM[s.form];
  return LAYOUT[s.shot] || FORM.neutral;   // 审计 P2-1：FORM.full 不存在时白屏，兜底回中性
}

function esc(s) {
  return String(s).replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
}

/* 关键词高亮：数字 + 人工挑的强调词。精品片子的强调色只出现在一两处 */
function hl(text) {
  let out = esc(text);
  if (out.indexOf('\u0001') >= 0) return out;   // 已经标过就不再标
  const words = EMPHASIS.slice().sort((a, b) => b.length - a.length);
  for (const w of words) {
    const re = new RegExp(esc(w));
    if (re.test(out)) return out.replace(re, `\u0001${w}\u0002`)
      .replace(/\u0001/g, '<em>').replace(/\u0002/g, '</em>');
  }
  const m = out.match(/(\d+(?:\.\d+)?\s*(?:秒|档|度|小时|cm|mm|ml|L)?)/);
  if (m) return out.replace(m[1], `\u0001${m[1]}\u0002`)
    .replace(/\u0001/g, '<em>').replace(/\u0002/g, '</em>');
  return out;
}

/* 按语义断行：标点后断，每行不超过 n 个字 */
function wrapText(text, n = 11) {
  const parts = text.split(/(?<=[，。、；：！？,])/);
  const lines = [];
  let cur = '';
  for (const p of parts) {
    if ((cur + p).length > n && cur) { lines.push(cur); cur = p; }
    else cur += p;
  }
  if (cur) lines.push(cur);
  return lines.map((l) => l.replace(/[，。]$/, '')).filter(Boolean);
}

/* 断行字数按「容器宽 ÷ 字号」算，换形态（文字区变宽变窄）时自动适配。
 * 写死 9 字的话，全屏形态下每行只占半幅，右边空一大块。 */
function fitLines(text, width, size) {
  const n = Math.max(4, Math.floor(width / (size * 1.04)));
  return wrapText(text, n);
}

/* ── 一段的设计层 HTML ──
 *
 * 结构：蒙版（可选） + 文字容器
 * 文字容器是 flex 竖排，子元素按顺序往下流，不再逐个写死 top。
 * 为什么改流式：换形态时文字区尺寸会变，绝对定位的 top 全都得重算，
 * 迟早算错。流式只需要给容器一个矩形。
 */
/* 按标点把一句话拆成 2~4 条气泡。纪律：只切标点、不改一个字 ——
 * 气泡里出现的必须是脚本原文，不许 AI 顺手"润色"。过短的碎片并回前一条。 */
function splitBubbles(text) {
  const t = String(text || '').trim();
  if (!t) return [];
  let parts = t.split(/(?<=[。！？；!?;，,、])\s*/).filter(Boolean);
  const out = [];
  for (const p of parts) {
    if (out.length && p.length < 4) out[out.length - 1] += p;
    else out.push(p);
  }
  // 不足两条不拆 —— 单句没有对话感。超过 4 条时，第 4 条吞掉所有尾巴，
  // 不丢一个字（丢字 = 口播字幕和设计层对不上，观众看得出来）。
  if (out.length >= 2 && out.length > 4) {
    return out.slice(0, 3).concat([out.slice(3).join('')]);
  }
  return out.length >= 2 ? out : [];
}

function sceneHTML(s, i) {
  const role = s.role || 'feature';
  const c = ROLE_COLOR[role] || '#8d9199';
  /* chatBubbles 且没写 headline 时：气泡就是这段的主体，标题不再截文本前 10 字
   * （否则标题和第一条气泡重复，一屏两遍同样的话）。 */
  const _xfxEarly = segFx(s);
  const H = s.headline || (_xfxEarly.fx === 'chatBubbles' ? '' : (s.text || '').slice(0, 10));
  const SUB = s.sub || '';
  const n = String(i + 1).padStart(2, '0');
  /* isNum 只认「真数字」：标题是一个短数字/百分比/计数（如 "3"、"89%"、"19分钟"）
   * 才走大数字版式。句子以数字开头（"3条爆款制作铁律"）不算——
   * 旧写法 /^\d/ 让这种句子同时进 num() 大数字和 head() 标题，同屏两份重叠
   * （2026-11-27 金格06 45s 帧实锤，用户差评问题③）。 */
  const isNum = /^\d{1,4}([.．]\d+)?\s*(%|％|万|亿|倍|分钟|秒|天|条|个|步|招)?\.?$/.test(String(H).trim());

  const F = formOf(s);
  const z = ZONE[F.zone] || ZONE.full;

  /* 零件生效：段数据里的 parts 决定入场方式、特殊绘制、停留时长。
   * 没选零件时走原来的默认（0.12s/0.6s/up），保证老 cut.json 行为不变。 */
  const X = segFx(s);
  const IN = X.in || null;                 // [延迟, 时长, 方向]
  const d0 = IN ? IN[0] : null;
  const d1 = IN ? IN[1] : null;

  const kicker = `
    <div class="k" data-in="${d0 == null ? 0 : d0},${d1 || 0.45},left"><b style="color:${c}">${n}</b><span>${ROLE_CN[role] || role}</span></div>
    <div class="krule" style="width:64px;background:${c}" data-in="${d0 == null ? 0.06 : d0 + 0.06},${d1 || 0.5},left"></div>`;

  const head = (cls, size, delay = 0.12) => `
    <div class="${cls}" data-in="${d0 != null ? d0 + 0.12 : delay},${d1 || 0.6},up"${
      X.scale ? ' data-scale="1"' : ''}${wantCount ? ' data-count="1"' : ''}>${
      fitLines(H, z.w, size).map((x) => `<span class="ln">${hl(x)}</span>`).join('')}</div>`;

  const num = (delay = 0.08) => `
    <div class="num" style="color:${c}" data-in="${d0 != null ? d0 + 0.08 : delay},${d1 || 0.55},up"${
      wantCount ? ' data-count="1"' : ''}>${esc(H)}</div>`;

  const note = (txt, cls = 'note', delay = 0.5) => txt
    ? `<div class="${cls}" data-in="${d0 != null ? d0 + delay : delay},0.5,up">${esc(txt)}</div>` : '';

  /* 零件专属绘制。这些不是装饰，是用户在库里选的那一条：
   *   line  = 重点句下方划一条线（从左长出来）
   *   bar   = 左侧强调色竖条（标当前段）
   *   number= 数字滚动（给 head() 里的数字加 data-count，见下）
   *   wipe  = 段首闪白（film.js 里按段内时间淡出）
   *
   * ★ 数字滚动这条踩过：原来只在 role=hook 用 num() 时打 data-count，
   *   但开场大字走的是 head('h1', 84)，于是「给开场选数字滚动」什么都不变。
   *   现在改成：只要这段选了 mt_number_roll，且标题里有数字，就给那一屏打标记。
   */
  const wantCount = X.fx === 'number' && /\d/.test(H);
  const fxLayer = [];
  if (X.fx === 'line') {
    fxLayer.push(`<div class="fxLine" style="background:${c}" data-in="${d0 != null ? d0 + 0.18 : 0.3},0.55,left"></div>`);
  }
  if (X.fx === 'bar') {
    fxLayer.push(`<div class="fxBar" style="background:${c}"></div>`);
  }
  if (X.fx === 'wipe') {
    fxLayer.push(`<div class="fxWipe"></div>`);
  }
  /* chatBubbles：气泡错峰弹出（左→右交替，像两个人在对话）。
   * 条数 ≤4，间隔 0.4s，最后一条入场完成 ≈ 2.3s —— 和 PART_FX 的 hold 对齐。 */
  if (X.fx === 'chatBubbles') {
    const msgs = (Array.isArray(s.bubbles) && s.bubbles.length ? s.bubbles : splitBubbles(s.text)).slice(0, 4);
    if (msgs.length) {
      const b0 = (d0 != null ? d0 : 0.3) + 0.15;
      fxLayer.push(`<div class="fxChat">${msgs.map((m, idx) =>
        `<div class="fxChatB ${idx % 2 ? 'r' : 'l'}" data-in="${(b0 + idx * 0.4).toFixed(2)},0.5,pop">${esc(String(m))}</div>`
      ).join('')}</div>`);
    }
  }

  let body = '';

  if (role === 'hook') {
    body = kicker + head('h1', 84, 0.1) + note(SUB)
      + note('19 分钟素材 · 剪到 75 秒', 'note dim', 0.7);
  } else if (role === 'twist') {
    body = kicker + `<div class="quote" data-in="0.04,0.5,up">“</div>`
      + head('h1 sm', 64, 0.14) + note('先承认它像智商税', 'note', 0.56);
  } else if (role === 'context') {
    body = kicker + head('h2 big', 56, 0.12)
      + (SUB ? `<div class="tagbox" data-in="0.5,0.5,up">${esc(SUB)}</div>` : '');
  } else if (role === 'feature') {
    body = isNum
      ? kicker + num() + head('h2', 50, 0.26)
      : kicker + head('h2 big', 56, 0.12) + note(SUB);
  } else if (role === 'material') {
    body = kicker + (isNum ? num() : head('h2 big', 56, 0.12))
      + `<div class="row" data-in="0.5,0.5,left">
           <div class="swatch" style="background:${c}"></div>
           <div class="note">${esc(SUB)}</div>
         </div>`;
  } else if (role === 'proof') {
    body = kicker + head('h2 big', 56, 0.12)
      + `<div class="proofbar" style="width:560px" data-in="0.5,0.6,left"></div>`
      + note(SUB, 'note', 0.6);
  } else if (role === 'season') {
    body = kicker + head('h2 big', 56, 0.12)
      + (SUB ? `<div class="tagbox" style="border-color:${c}" data-in="0.5,0.5,up">${esc(SUB)}</div>` : '');
  } else {  // cta
    body = kicker + head('h1', 84, 0.08) + note(SUB)
      + `<div class="ctarule" style="width:300px;background:${c}" data-in="0.52,0.5,left"></div>`;
  }

  body += fxLayer.join('');

  /* ★ 故意不给人像盖蒙版（针对下层文字）。
   * 全屏形态下文字画在人像**后面**，被头挡住一截是设计的一部分（字在人后），
   * 不是可读性缺陷。小窗形态下人像是一块干净画面，上面什么都不叠。
   * 想让文字更清楚，只能改位置或改字号，不能往人像上糊一层渐变。
   *
   * ★ 但要区分「字在人后」和「蒙版型大字」两种意图：
   *   layer="under"（默认）→ 这套文字走人像之后，被头挡住是对的
   *   layer="over"        → 「剪」字那种大字走人像之前，它就是靠盖住人物产生效果
   *   window.__LAYER__ 由渲染端指定；预览默认 under，两端用同一份数据不同投影。
   */
  const LAYER = (typeof window !== 'undefined' && window.__LAYER__) || 'under';
  const segLayer = s.layer || 'under';
  if (segLayer !== LAYER) return '';

  // 蒙版型大字：不走 .txt 那套排版流，而是铺满画幅、居中、巨大 ——
  // 它的目的不是「读」，是「用字形作为图形盖住人物」。
  if (LAYER === 'over') {
    const big = esc(s.headline || (s.text || '').slice(0, 2));
    return `<div class="overMask">
        <span class="omTxt">${big}</span>
      </div>`;
  }

  return `<div class="txt" style="left:${z.x}px;top:${z.y}px;width:${z.w}px;height:${z.h}px">
      ${body}
    </div>`;
}

/* ── HUD 骨架（纯字符串，预览和渲染共用） ──
 * HUD 是「工具感」的来源：它让人相信这是一台机器在剪，而不是一堆装饰。
 * 位置固定，不随形态变 —— 它代表画幅本身，动了就不像画幅了。
 */
function hudHTML() {
  let s = `
    <div class="h" style="left:96px;top:56px">LUOJIAN / KOUBO</div>
    <div class="h dim" style="left:96px;top:84px" id="hudRole">—</div>
    <div class="h" style="left:1824px;top:56px;transform:translateX(-100%)">1920×1080 · 30FPS</div>
    <div class="h live" style="left:1824px;top:84px;transform:translateX(-100%)" id="hudLive">#00000</div>

    <div class="rule" style="left:96px;top:1000px;width:1728px;height:1px"></div>
    <div class="h dim" style="left:96px;top:1012px" id="hudSeg">01 / 15</div>
    <div class="h dim" style="left:1824px;top:1012px;transform:translateX(-100%)" id="hudTime">T+0.00 / 0.00s</div>

    <div class="bar" style="left:96px;top:990px;width:1728px"><i id="hudProg"></i></div>

    <div class="rule" style="left:1884px;top:132px;width:1px;height:816px"></div>`;

  // 右侧竖排刻度：让它真的随时间动，静态装饰一眼就假
  for (let k = 0; k <= 10; k++) {
    const y = 132 + k * 81.6;
    s += `<div class="tick" style="right:12px;top:${y.toFixed(1)}px;width:${k % 5 === 0 ? 20 : 10}px;height:1px"></div>`;
  }
  return s;
}

/* ── 逐帧求值：把时间 t 变成「这一帧该长什么样」的纯数据 ──
 *
 * 返回结构被三个消费者共用：
 *   预览  → 直接改 DOM 样式
 *   渲染  → 同一份数据写进 film.html 后截帧
 *   导出  → 需要时再叠更多层
 * 之所以返回数值而不是直接改 DOM，是为了让渲染器能在没有 DOM 的地方也用。
 */
function evalFrame(segs, t) {
  t = Math.max(0, Math.min(t, segs[segs.length - 1].cut_out - 1e-4));
  let i = segs.length - 1;
  for (let k = 0; k < segs.length; k++) {
    if (t >= segs[k].cut_in && t < segs[k].cut_out) { i = k; break; }
  }
  const s = segs[i];
  const lt = t - s.cut_in;
  return { i, s, lt };
}

/* 入场动画求值：给定元素延迟/时长/方向，返回 {opacity, tx, ty, scale}
 * scale 只有零件 mt_enter_scale 会开（data-scale="1"），其他走 1 = 不缩放。
 * 多返回一个字段不动老调用方 —— film.js / editor.js 只是不去读它。 */
function animOf(el, lt) {
  const p = Math.min(1, Math.max(0, (lt - el.delay) / Math.max(0.001, el.dur)));
  const e = 1 - Math.pow(1 - p, 3);   // easeOutCubic
  /* pop（2026-11-26，disney 12 原则的 settle 落地）：过冲后回稳。
   * easeOutBack 标准式，峰值 ~1.1，确定性只依赖 p —— 截帧渲染安全。
   * 透明度快进（p*2 封顶）：气泡先"出现"再"落定"，符合权重感。 */
  if (el.dir === 'pop') {
    const c1 = 1.70158, c3 = c1 + 1;
    const b = p <= 0 ? 0 : 1 + c3 * Math.pow(p - 1, 3) + c1 * Math.pow(p - 1, 2);
    return { opacity: Math.min(1, p * 2), tx: 0, ty: (1 - e) * 12, scale: 0.72 + b * 0.28 };
  }
  return {
    opacity: e,
    tx: el.dir === 'left' ? (1 - e) * -22 : 0,
    ty: el.dir === 'up' ? (1 - e) * 26 : 0,
    scale: el.scale ? 0.9 + e * 0.1 : 1,
  };
}
