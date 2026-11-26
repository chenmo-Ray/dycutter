// 最小探针：Chrome 能不能放这条素材、seek 有多快
// 用与 render_frames.js 完全相同的启动方式（已验证可用），避免环境差异。
const {spawn}=require('child_process');const http=require('http');const fs=require('fs');const path=require('path');
const CHROME=process.env.CHROME_PATH||'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe';
const PORT=9600+Math.floor(Math.random()*80);
const VIDEO=path.resolve(process.argv[2]);   // 必须绝对路径，否则 file:// 拼出来是无效的
const html=path.join(__dirname,'_seek.html');
fs.writeFileSync(html,`<!DOCTYPE html><html><head><meta charset="utf-8"><style>
html,body{margin:0;background:#000}video{width:1080px;height:1920px;object-fit:contain}
</style></head><body><video id="v" muted preload="auto" playsinline></video>
<script>
window.__st={};
const v=document.getElementById('v');
v.src=${JSON.stringify('file:///'+VIDEO.replace(/\\/g,'/'))};
v.addEventListener('loadeddata',()=>{window.__st.loaded=true});
v.addEventListener('error',()=>{window.__st.err=v.error?v.error.code:'?'});
window.__seekAll=async list=>{
  const out=[];
  for(const t of list){
    const t0=performance.now();
    await new Promise(res=>{const on=()=>res();v.addEventListener('seeked',on,{once:true});v.currentTime=t;
      setTimeout(on,3000);});
    out.push(performance.now()-t0);
  }
  return out;
};
window.__fps=()=>new Promise(res=>{
  let n=0;const t0=performance.now();
  v.currentTime=5;v.play().then(()=>{
    const cb=()=>{n++;if(performance.now()-t0<2000)v.requestVideoFrameCallback(cb);else res({fps:n/((performance.now()-t0)/1000),w:v.videoWidth,h:v.videoHeight,dur:v.duration});};
    v.requestVideoFrameCallback(cb);
  });
});
</script></body></html>`);
const get=p=>new Promise((res,rej)=>{http.get(`http://127.0.0.1:${PORT}${p}`,r=>{let d='';r.on('data',c=>d+=c);r.on('end',()=>{try{res(JSON.parse(d))}catch(e){rej(e)}})}).on('error',rej)});
(async()=>{
  const prof=path.join(__dirname,'_prof_seek');
  const ch=spawn(CHROME,['--headless=new',`--remote-debugging-port=${PORT}`,'--user-data-dir='+prof,
    '--no-first-run','--no-default-browser-check','--disable-gpu','--hide-scrollbars',
    '--window-size=1080,1920','--allow-file-access-from-files','--autoplay-policy=no-user-gesture-required',
    '--disable-dev-shm-usage','file:///'+html.replace(/\\/g,'/')],{stdio:'ignore'});
  let tab=null;
  for(let i=0;i<60;i++){try{const t=await get('/json/list');tab=t.find(x=>x.type==='page'&&x.webSocketDebuggerUrl);if(tab)break}catch(e){}await new Promise(r=>setTimeout(r,200))}
  if(!tab){console.log('NO_TAB');ch.kill();process.exit(1)}
  const sock=new WebSocket(tab.webSocketDebuggerUrl);
  let id=0;const pend={};
  const send=(m,p)=>new Promise(r=>{const i=++id;pend[i]=r;sock.send(JSON.stringify({id:i,method:m,params:p||{}}))});
  await new Promise((r,j)=>{sock.onopen=r;sock.onerror=j});
  sock.onmessage=e=>{const d=JSON.parse(e.data);if(d.id&&pend[d.id]){pend[d.id](d.result);delete pend[d.id]}};
  await send('Runtime.enable');
  const ev=async(x,aw)=>{const r=await send('Runtime.evaluate',{expression:x,returnByValue:true,awaitPromise:!!aw});
    if(r.exceptionDetails)return{__err:(r.exceptionDetails.exception||{}).description||r.exceptionDetails.text};
    return r.result&&r.result.value;};

  console.log('编解码支持:', JSON.stringify(await ev(`({hevc:MediaSource.isTypeSupported('video/mp4; codecs="hvc1"'),
    h264:MediaSource.isTypeSupported('video/mp4; codecs="avc1.640028"')})`)));

  // 等 loadeddata，最多 10 秒
  for(let i=0;i<40;i++){const st=await ev('JSON.stringify(window.__st)');if(st&&st!=='{}'){console.log('加载状态:',st);break}await new Promise(r=>setTimeout(r,250))}

  const r1=await ev(`window.__seekAll([${Array.from({length:20},()=>Math.round(Math.random()*10000)/100).join(',')}])`,true);
  if(Array.isArray(r1)){const s=[...r1].sort((a,b)=>a-b);
    console.log(`随机 seek 20 次: 中位 ${s[10].toFixed(0)}ms  P90 ${s[18].toFixed(0)}ms  范围 ${s[0].toFixed(0)}~${s[19].toFixed(0)}ms`);
  } else console.log('seek 失败:',JSON.stringify(r1));

  const step=[];for(let i=0;i<30;i++)step.push(20+i/30);
  const r2=await ev(`window.__seekAll([${step.join(',')}])`,true);
  if(Array.isArray(r2)){const tot=r2.reduce((a,b)=>a+b,0);
    console.log(`顺序 30 帧（1 秒跨度）: 共 ${tot.toFixed(0)}ms  平均 ${(tot/30).toFixed(0)}ms/帧`);}

  const f=await ev('window.__fps()',true);
  console.log('播放实测:', JSON.stringify(f));
  ch.kill();process.exit(0);
})();
setTimeout(()=>{console.log('TIMEOUT');process.exit(2)},90000);
