/* shell.js —— 桌面壳（pywebview frameless）对 rough/editor 等独立页面的兜底
   自包含：注入顶栏拖动区 + 窗口控制按钮 + 边缘缩放条，全部内联样式。
   浏览器里 window.pywebview 不存在时什么都不做。 */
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

    var st = document.createElement('style');
    st.textContent = [
      '#deskShellBar{position:fixed;top:0;left:0;right:0;height:26px;z-index:99997;',
      '  display:flex;align-items:center;pointer-events:none}',
      '#deskShellBar .dsDrag{flex:1;height:100%;pointer-events:auto;cursor:default}',
      '#deskShellBar .dsCtl{display:flex;align-self:stretch;pointer-events:auto}',
      '#deskShellBar .dsCtl button{width:36px;height:100%;background:rgba(20,22,28,.55);',
      '  color:#e8e8e8;border:0;font-size:12px;cursor:pointer;border-radius:0}',
      '#deskShellBar .dsCtl button:hover{background:rgba(20,22,28,.82);color:#fff}',
      '#deskShellBar .dsCtl button[data-a="close"]:hover{background:#e5484d;color:#fff}',
      '.win-edge{position:fixed;z-index:99998}',
      '.we-n {top:0;left:12px;right:12px;height:5px;cursor:ns-resize}',
      '.we-s {bottom:0;left:12px;right:12px;height:5px;cursor:ns-resize}',
      '.we-w {left:0;top:12px;bottom:12px;width:5px;cursor:ew-resize}',
      '.we-e {right:0;top:12px;bottom:12px;width:5px;cursor:ew-resize}',
      '.we-nw{left:0;top:0;width:14px;height:14px;cursor:nwse-resize}',
      '.we-ne{right:0;top:0;width:14px;height:14px;cursor:nesw-resize}',
      '.we-sw{left:0;bottom:0;width:14px;height:14px;cursor:nesw-resize}',
      '.we-se{right:0;bottom:0;width:14px;height:14px;cursor:nwse-resize}',
      'body.is-max .win-edge{display:none}'
    ].join('');
    document.head.appendChild(st);

    // 顶栏：左侧整条拖动区 + 右侧控制按钮
    var bar = document.createElement('div');
    bar.id = 'deskShellBar';
    bar.innerHTML =
      '<div class="dsDrag pywebview-drag-region" title="拖动窗口"></div>' +
      '<div class="dsCtl">' +
      '<button data-a="min" title="最小化">&#9472;</button>' +
      '<button data-a="max" title="最大化 / 还原">&#9634;</button>' +
      '<button data-a="close" title="关闭">&#10005;</button></div>';
    document.body.appendChild(bar);
    bar.querySelector('[data-a="min"]').addEventListener('click', function(){ api.win_min(); });
    bar.querySelector('[data-a="close"]').addEventListener('click', function(){ api.win_close(); });
    var maxBtn = bar.querySelector('[data-a="max"]');
    maxBtn.addEventListener('click', function(){
      api.win_max_toggle();
      setTimeout(function(){
        document.body.classList.toggle('is-max', !document.body.classList.contains('is-max'));
      }, 150);
    });
    bar.querySelector('.dsDrag').addEventListener('dblclick', function(){ maxBtn.click(); });

    // 四边 + 四角缩放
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
  });
})();
