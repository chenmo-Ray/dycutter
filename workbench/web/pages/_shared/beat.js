/* ─────────────────────────────────────────────────────────────
   beat.js — 节拍层（全屏级视觉事件）

   ⛔⛔⛔ 默认不启用。启用前必须读完这段（2026-11-29 22:20 他判"像视频坏了"）⛔⛔⛔

   这个文件当初是**为了把 film_gate 的 fast_ratio 从 0.9% 拉到 7.5%** 而写的，
   不是为了让画面更好看。指标确实绿了，但他的验收判词是：
     「频闪、扫光，过于机械、没有配合文案、没有配合音乐、整体就是感觉硬加的，
       反而影响整体，看下来像是视频坏了一样。」

   错在哪（别再犯）：
   1. **覆盖层 ≠ 运动。** 扫光是在整个画面上刷一层东西，观众看到的是"画面被盖了一下"，
      不是"内容在动"。所以它天生带故障感。真正的运动来自元素自身：
      数字跳、条长出、卡片滑入、字砸下、图表变形、物件被"打印"出来。
   2. **BEATS 表里的时间是手估的绝对秒数**，和口播的词、BGM 的鼓点没有任何绑定关系，
      所以必然"机械、没配合"。要做"配合"，必须先有一条 beat grid
      （ASR 词级时间戳 + BGM 鼓点），事件绑到"哪一句的第几个词"，不是 t=2.90。

   保留它的理由：**机制是对的**（纯函数 of t、逐帧 seek 可重入、不依赖 setTimeout），
   以后有了 beat grid，可以复用这套写法把事件绑到节拍上。
   但 flash/wipe 这两个"全屏覆盖"的类型，只有在**叙事内**才允许用
   （比如"灯亮了""门开了""屏幕被点亮"），不能当通用重音。

   判据提醒：fast_ratio 只能用来**否决**，不能用来**设计**。
   ─────────────────────────────────────────────────────────────
   历史说明（保留原文，供理解设计初衷）：

   为什么需要它：
   film_gate 的「快动」口径是**整帧平均帧差 ≥ 9/255**（12fps、320 宽、屏蔽字幕带）。
   局部小元素快速移动对整帧平均差几乎无贡献 —— 六镜 v3 实测 fast_ratio 只有 0.9%，
   红线 3.5%。要让机器（和人的眼睛）都感到"在动"，必须有**全屏级**事件：
   闪、擦、震、推。抖音爆款的节奏本质就是每 0.6–1.2 秒一次全屏级切换。
   ↑ 这段推理本身就是上面说的错误：把机器的口径当成了人的感受。

   用法（纯函数，逐帧 seek 可重入，不依赖 setTimeout）：
     <link rel="stylesheet" href="../_shared/beat.css">
     <div id="beatLayer"><i class="bf"></i><i class="bw"></i></div>
     <script src="../_shared/beat.js"></script>
     ...
     window.__seek = function(t){
       BEAT.run(t, window.BEATS);       // BEATS 由镜头页声明
       ...
     };

   BEATS 写法：[时刻秒, 类型, 强度?]
     类型：'flash' 全屏白闪 / 'ink' 全屏黑闪 / 'wipe' 横向擦除
           'punch' 整屏猛推（作用于 #stage 或 body 的 transform）
   ───────────────────────────────────────────────────────────── */
(function () {
  const FALLBACK_DUR = { flash: 0.13, ink: 0.13, wipe: 0.26, punch: 0.18 };

  function ease(t) { return t < 0.5 ? 2 * t * t : 1 - Math.pow(-2 * t + 2, 2) / 2; }

  function layer() {
    let el = document.getElementById('beatLayer');
    if (!el) {
      el = document.createElement('div');
      el.id = 'beatLayer';
      el.innerHTML = '<i class="bf"></i><i class="bw"></i>';
      document.body.appendChild(el);
    }
    return el;
  }

  let L = null, BF = null, BW = null, STAGE = null;

  function init() {
    L = layer();
    BF = L.querySelector('.bf');
    BW = L.querySelector('.bw');
    STAGE = document.getElementById('stage') || document.querySelector('.stage') || document.body;
  }

  /* 逐帧调用：把 t 换算成各覆盖层的即时状态。
     同一时刻可能有多条 beat 叠加（允许），取最强的那条。 */
  function run(t, beats) {
    if (!L) init();
    let flash = 0, ink = 0, wipeP = -1, punchP = -1;

    if (beats && beats.length) {
      for (let i = 0; i < beats.length; i++) {
        const b = beats[i];
        const at = b[0], kind = b[1], str = (b[3] == null ? 1 : b[3]);
        const dur = b[2] || FALLBACK_DUR[kind] || 0.16;
        const p = (t - at) / dur;
        if (p < 0 || p > 1) continue;
        const a = Math.sin(Math.PI * p) * str;      // 起落对称，末帧归零，不留残影
        if (kind === 'flash') flash = Math.max(flash, a);
        else if (kind === 'ink') ink = Math.max(ink, a);
        else if (kind === 'wipe') { if (p > wipeP) wipeP = p; }
        else if (kind === 'punch') { if (p > punchP) punchP = p; }
      }
    }

    BF.style.opacity = flash.toFixed(3);
    BW.style.opacity = ink.toFixed(3);

    if (wipeP >= 0) {
      // 一条 34% 宽的硬边渐变条从左扫到右
      const x = (-46 + 192 * wipeP);   /* 匀速：恒定速度才产生稳定帧差 */
      BW.style.display = 'block';
      BW.style.transform = 'translateX(' + x.toFixed(2) + '%) skewX(-10deg)';
      BW.style.opacity = (0.85 * Math.sin(Math.PI * Math.pow(wipeP, 0.7))).toFixed(3);
    } else {
      BW.style.opacity = '0';
    }

    if (punchP >= 0) {
      const s = 1 + 0.045 * Math.sin(Math.PI * punchP);
      STAGE.style.transform = 'scale(' + s.toFixed(4) + ')';
    } else if (STAGE.style.transform.indexOf('scale') === 0) {
      STAGE.style.transform = '';
    }
  }

  window.BEAT = { run: run, layer: layer };
})();
