const {chromium}=require('playwright-core');
const EXE='C:/Users/Administrator/AppData/Local/ms-playwright/chromium-1255/chrome-win64/chrome.exe';
const OUT='D:/WorkBuddy工作空间/AI个人知识库/快速变现方式/02_工具/dycutter/_ui_shots';
(async()=>{
const b=await chromium.launch({executablePath:EXE,headless:true});
const pg=await b.newPage({viewport:{width:1560,height:940}});
const errs=[];pg.on('pageerror',e=>errs.push(e.message));
await pg.goto('http://127.0.0.1:5190',{waitUntil:'networkidle'});
await pg.waitForTimeout(3000);
await pg.screenshot({path:OUT+'/v3_overview.png'});
const panel=await pg.evaluate(()=>{
  const on=document.querySelector('.panel.on');
  const railOn=document.querySelector('.railBtn.on');
  return {panel:on?on.id:'none', rail:railOn?railOn.textContent.trim().slice(0,12):'none'};
});
console.log(JSON.stringify(panel), '| errs:', errs.length?errs.join('|'):'无');
await b.close();})();
