// 诊断用：打开 HTML，捕获 script 运行期异常，探针 __seek 是否挂载
const {spawn}=require('child_process');const http=require('http');const path=require('path');
const CHROME=process.env.CHROME_PATH||'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe';
const PORT=9400+Math.floor(Math.random()*50);
const [,,htmlFile]=process.argv;
const URL='file:///'+path.resolve(htmlFile).replace(/\\/g,'/');
const get=p=>new Promise((res,rej)=>{http.get(`http://127.0.0.1:${PORT}${p}`,r=>{let d='';r.on('data',c=>d+=c);r.on('end',()=>{try{res(JSON.parse(d))}catch(e){rej(e)}})}).on('error',rej)});
(async()=>{
  const prof=path.join(path.dirname(URL.replace('file:///','')),'_prof_probe');
  const ch=spawn(CHROME,['--headless=new',`--remote-debugging-port=${PORT}`,'--user-data-dir='+prof,
    '--no-first-run','--no-default-browser-check','--disable-gpu','--hide-scrollbars',
    '--window-size=1920,1080','--allow-file-access-from-files','--disable-dev-shm-usage',URL],{stdio:'ignore'});
  // 先挂异常捕获，再 reload，确保能拿到解析期/执行期错误
  let tab=null;
  for(let i=0;i<60;i++){try{const t=await get('/json/list');tab=t.find(x=>x.type==='page');if(tab)break}catch(e){}await new Promise(r=>setTimeout(r,200))}
  const sock=new WebSocket(tab.webSocketDebuggerUrl);
  let id=0;const pend={};const logs=[];
  const send=(m,p)=>new Promise(r=>{const i=++id;pend[i]=r;sock.send(JSON.stringify({id:i,method:m,params:p||{}}))});
  await new Promise((r,j)=>{sock.onopen=r;sock.onerror=j});
  sock.onmessage=e=>{const d=JSON.parse(e.data);
    if(d.id&&pend[d.id]){pend[d.id](d.result);delete pend[d.id];return}
    if(d.method==='Runtime.exceptionThrown'){const dt=d.params.exceptionDetails;
      logs.push('EXC line '+(dt.lineNumber+1)+': '+(dt.exception&&dt.exception.description||dt.text));}
    if(d.method==='Runtime.consoleAPICalled'&&d.params.type==='error'){
      logs.push('CONSOLE.ERR '+JSON.stringify(d.params.args.map(a=>a.value||a.description)));}
    if(d.method==='Log.entryAdded'){logs.push('LOG '+d.params.entry.level+' '+d.params.entry.text);}
  };
  await send('Runtime.enable');await send('Log.enable');await send('Page.enable');
  await send('Page.reload',{ignoreCache:true});
  await new Promise(r=>setTimeout(r,1500));
  const ev=async expr=>{const r=await send('Runtime.evaluate',{expression:expr,returnByValue:true,awaitPromise:true});return r.result?r.result.value:'<no result>'};
  console.log('--- exceptions/logs ---');
  logs.forEach(l=>console.log(l));
  console.log('--- probes ---');
  console.log('typeof __seek   :', await ev('typeof window.__seek'));
  console.log('typeof TOTAL    :', await ev('typeof TOTAL'));
  console.log('typeof P        :', await ev('typeof P'));
  console.log('typeof seek0    :', await ev('typeof seek0'));
  console.log('typeof seek1    :', await ev('typeof seek1'));
  console.log('typeof $g       :', await ev('typeof $g'));
  console.log('typeof formatNum:', await ev('typeof formatNum'));
  console.log('page count      :', await ev('document.querySelectorAll(".page").length'));
  console.log('p1 exists       :', await ev('!!document.getElementById("p1")'));
  sock.close();ch.kill();
})().catch(e=>{console.error('DRIVER ERR',e.message);process.exit(1)});
