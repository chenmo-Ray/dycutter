const {chromium} = require('playwright-core');
const EXE='C:/Users/Administrator/AppData/Local/ms-playwright/chromium-1255/chrome-win64/chrome.exe';
const OUT='D:/WorkBuddy工作空间/AI个人知识库/快速变现方式/02_工具/dycutter/_ui_shots';
(async()=>{
const b=await chromium.launch({executablePath:EXE,headless:true});
const pg=await b.newPage({viewport:{width:1560,height:940}});
const errs=[]; pg.on('pageerror',e=>errs.push('ERR: '+e.message));
await pg.goto('http://127.0.0.1:5190',{waitUntil:'networkidle'});
await pg.waitForTimeout(2500);
await pg.screenshot({path:OUT+'/v1_start.png'});
// 打开新建任务弹层（看选题表单）
await pg.evaluate(()=>{ document.getElementById('btnNewTaskQuick').click(); });
await pg.waitForTimeout(900);
await pg.screenshot({path:OUT+'/v2_newtask.png'});
console.log('errs:', errs.length?errs.join('|'):'无');
await b.close();})();
