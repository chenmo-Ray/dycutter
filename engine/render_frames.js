// HTML动效 -> 逐帧PNG  极简渲染器（零第三方依赖，用 Node 22 内置 WebSocket 驱动 CDP）
//
// 契约：
//   node render_frames.js <html> <outDir> <fps> <dur> <w> <h> [startSec] [skipExisting] [alpha]
//
//   startSec     从该秒开始渲（默认 0）。帧号仍按**全局时间**编号，
//                第 f 帧 = round((startSec + f/fps) * fps)，所以多段拼接时帧号连续。
//   skipExisting 1/0，默认 1：目标帧已存在就跳过 → 长片可断点续渲。
//   alpha        1/0，默认 0。1 → 输出 RGBA PNG（透明底），用于叠加在原片上。
//
// ★ 为什么需要 alpha：
//   口播素材是**真人出镜**，设计层不能铺满画幅，否则真人被完全遮住，
//   就变成"给 PPT 配音"。正确结构是两层：
//     底层 = 原片（真人 / 产品 / 空镜，原样保留）
//     上层 = 设计层（HUD / 数据卡 / 下三分之一 / 字幕，透明叠加）
//   所以渲染器必须能出 RGBA PNG，交给 ffmpeg overlay 叠到视频上。
//
// 为什么帧号按全局时间算而不是从 0 数：
//   19 分钟片子 3.4 万帧，单次渲染 80+ 分钟。必须能分块渲、中断后续，
//   否则一次崩溃就全废。用全局帧号 + 跳过已存在文件，是最简单可靠的续渲机制。
const {spawn}=require('child_process');const http=require('http');const fs=require('fs');const path=require('path');
const CHROME=process.env.CHROME_PATH||'C://Program Files\\Google\\Chrome\\Application\\chrome.exe';
// 端口必须能外部指定：长视频要起多个实例并行渲不同帧段，
// 随机端口在 8 个实例下冲突概率接近一半（50 个候选，生日问题）。
const PORT=+(process.env.CDP_PORT||(9400+Math.floor(Math.random()*50)));
const [,,htmlFile,outDir,fpsStr,durStr,wStr,hStr,startStr,skipStr,alphaStr,layersStr]=process.argv;
const FPS=+(fpsStr||30),DUR=+(durStr||3),W=+(wStr||1080),H=+(hStr||1920);
const START=+(startStr||0),SKIP=(skipStr===undefined?1:+skipStr),ALPHA=+(alphaStr||0);
// 分层导出（S10.5）：LAYERS=bg|main 时通知页面只显示目标层。
// 页面契约 window.__layers(map) 只切层容器 visibility；旧页没实现就静默
// 忽略（全可见=渲整片，行为与从前一致）。
const LAYERS=(layersStr||'').trim();
fs.mkdirSync(outDir,{recursive:true});
const absHtml=path.resolve(htmlFile).replace(/\\/g,'/');
const URL='file:///'+absHtml;
const get=p=>new Promise((res,rej)=>{http.get(`http://127.0.0.1:${PORT}${p}`,r=>{let d='';r.on('data',c=>d+=c);r.on('end',()=>{try{res(JSON.parse(d))}catch(e){rej(e)}})}).on('error',rej)});
(async()=>{
  // user-data-dir 必须每实例独立：多实例共用同一个会被 Chrome 的 profile 锁挡死，
  // 表现是除第一个之外全部起不来（实测：8 路并行只有 11/90 帧出了图）。
  const prof=path.join(outDir,'_prof'+PORT);
  const ch=spawn(CHROME,['--headless=new',`--remote-debugging-port=${PORT}`,'--user-data-dir='+prof,
    '--no-first-run','--no-default-browser-check','--disable-gpu','--hide-scrollbars',
    `--window-size=${W},${H}`,'--allow-file-access-from-files','--disable-dev-shm-usage',URL],{stdio:'ignore'});
  let tab=null;
  for(let i=0;i<60;i++){try{const t=await get('/json/list');tab=t.find(x=>x.type==='page'&&x.webSocketDebuggerUrl);if(tab)break}catch(e){}await new Promise(r=>setTimeout(r,200))}
  if(!tab){console.error('NO TAB');ch.kill();process.exit(1)}
  const sock=new WebSocket(tab.webSocketDebuggerUrl);
  let id=0;const pend={};
  const send=(m,p)=>new Promise(r=>{const i=++id;pend[i]=r;sock.send(JSON.stringify({id:i,method:m,params:p||{}}))});
  await new Promise((r,j)=>{sock.onopen=r;sock.onerror=j});
  sock.onmessage=e=>{const d=JSON.parse(e.data);if(d.id&&pend[d.id]){pend[d.id](d.result);delete pend[d.id]}};
  await send('Page.enable');
  await send('Runtime.enable');
  await send('Emulation.setDeviceMetricsOverride',{width:W,height:H,deviceScaleFactor:1,mobile:false});
  // ── alpha 模式：截出带透明通道的 PNG，用于"设计层叠加在原片上面" ──
  //   omitBackground 只关掉页面自身背景，管不到 Chrome 往截图里填的那层默认底。
  //   必须用 setDefaultBackgroundColorOverride 显式把默认底设成全透明，
  //   否则 alpha 恒为 255，叠加时会把真人整块糊掉（实测过）。
  if(ALPHA){
    await send('Emulation.setDefaultBackgroundColorOverride',{color:{r:0,g:0,b:0,a:0}});
  }
  // 等页面稳定（__READY__ 由 canvas.py 的 mux 脚本置位）
  for(let i=0;i<80;i++){const r=await send('Runtime.evaluate',{expression:'window.__READY__===true',returnByValue:true});if(r.result&&r.result.value)break;await new Promise(r=>setTimeout(r,100))}
  // 分层导出（S10.5）：渲染哪层 pass 就只亮哪层。放在 READY 之后：
  // __layers 只切层容器 visibility，__seek 只动层内内容，互不干扰。
  if(LAYERS==='bg'||LAYERS==='main'){
    const vis={bg:LAYERS==='bg',main:LAYERS==='main',text:false};
    await send('Runtime.evaluate',{expression:`(function(){if(window.__layers)window.__layers(${JSON.stringify(vis)});})()`,returnByValue:false});
  }

  // 本段要渲的全局帧号区间
  const f0=Math.round(START*FPS);
  const f1=Math.round((START+DUR)*FPS);
  const total=f1-f0;
  let done=0,skipped=0,reused=0;
  const t0=Date.now();
  // 一次性取「动效区间」，之后全在本地判断。逐帧问要 160ms/帧的 CDP 往返，
  // 300 帧就是 48 秒 —— 比截屏本身还贵。
  let ranges=[];
  try{
    const rr=await send('Runtime.evaluate',
      {expression:'(window.__motionRanges?window.__motionRanges():[])',returnByValue:true});
    ranges=(rr&&rr.result&&rr.result.value)||[];
  }catch(e){}
  const inMotion=ranges.length?((t)=>{
    for(let i=0;i<ranges.length;i++){const r=ranges[i];if(t>=r[0]&&t<r[1])return true}
    return false;
  }):(()=>true);   // 拿不到区间就退化成逐帧渲，宁可慢不要错
  let prev='';
  for(let f=f0;f<f1;f++){
    const out=path.join(outDir,`f${String(f).padStart(5,'0')}.png`);
    if(SKIP&&fs.existsSync(out)){skipped++;prev=out;continue}
    // ★ 静态帧复用：长视频 81% 的帧和上一帧像素完全相同（实测）。
    //   用硬链接而不是复制文件：同一目录下 link 只加一个目录项，零数据拷贝。
    //   实测 copyFileSync 在 8 进程同写一个目录时要 110ms/次（NTFS 元数据争抢），
    //   硬链接 1ms 以内。264 次复用从 29 秒降到 0.3 秒。
    if(prev&&!inMotion(f/FPS)){
      let ok=false;
      try{ fs.linkSync(prev,out); ok=true }
      catch(e){ try{ fs.copyFileSync(prev,out); ok=true }catch(e2){} }
      if(ok){ reused++;
        if((reused+done)%120===0) process.stdout.write(`\r${f}/${f1} shot=${done} reuse=${reused} skip=${skipped}`);
        continue; }
    }
    // 把动画时钟钉到确定时刻（确定性渲染关键）
    await send('Runtime.evaluate',{expression:`(function(){const T=${(f/FPS).toFixed(5)};if(window.__seek)window.__seek(T);})()`,returnByValue:false});
    const shot=await send('Page.captureScreenshot',{format:'png',fromSurface:true,captureBeyondViewport:false,omitBackground:!!ALPHA});
    if(shot&&shot.data) fs.writeFileSync(out,Buffer.from(shot.data,'base64'));
    prev=out;done++;
    if(done%30===0) process.stdout.write(`\r${f}/${f1} shot=${done} reuse=${reused} skip=${skipped}`);
  }
  const dt=(Date.now()-t0)/1000;
  console.log(`\nframes ${total} (shot ${done}, reuse ${reused}, skip ${skipped}) in ${dt.toFixed(1)}s`+(done?`  (${(dt/done*1000).toFixed(0)}ms/shot)`:''));
  sock.close();ch.kill();
})().catch(e=>{console.error('ERR',e.message);process.exit(1)});
