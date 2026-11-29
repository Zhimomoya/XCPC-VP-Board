const fs=require('fs');
const vm=require('vm');
const assert=require('assert');

const api={};
const context={URL,globalThis:{__XCPC_QOJ_BACKGROUND_TEST__:api},chrome:{runtime:{onMessage:{addListener(){}}},storage:{local:{get:async()=>({})}}},fetch};
vm.runInNewContext(fs.readFileSync('qoj-bridge/background.js','utf8'),context,{filename:'qoj-bridge/background.js'});
assert.strictEqual(api.safeQojPage('https://qoj.ac/submission/123456789'),'https://qoj.ac/submission/123456789');
assert.strictEqual(api.safeQojPage('https://qoj.ac/contest/123456789/submissions?page=3'),'https://qoj.ac/contest/123456789/submissions?page=3');
assert.strictEqual(api.safeQojPage('https://qoj.ac/submission/123456789?download=1'),'https://qoj.ac/submission/123456789');
assert.throws(()=>api.safeQojPage('https://example.com/submission/123456789'));
console.log('QOJ background fetch accepts safe submission-detail pages and rejects unsafe URLs.');

(async()=>{
  let listener;
  const saved={serverUrl:'http://127.0.0.1:8770'};
  const requests=[];
  let body={can_manage:true},ok=true;
  const runtime={URL,AbortSignal,chrome:{runtime:{onMessage:{addListener(fn){listener=fn}}},storage:{local:{
    get:async()=>({...saved}),set:async value=>Object.assign(saved,value),
  }}},fetch:async(url,options)=>{
    requests.push({url,options});
    return {ok,status:ok?200:503,json:async()=>body};
  }};
  vm.runInNewContext(fs.readFileSync('qoj-bridge/background.js','utf8'),runtime);
  const send=(type,url='http://127.0.0.1:9058/settings')=>new Promise(resolve=>{
    assert.strictEqual(listener({type,payload:{submissions:[]}},{url,tab:{id:1,url}},resolve),true);
  });
  assert.strictEqual((await send('VP_GET_SESSION')).ok,true);
  assert.strictEqual(requests.at(-1).url,'http://127.0.0.1:9058/api/session');
  assert.strictEqual(saved.serverUrl,'http://127.0.0.1:9058');
  await send('VP_POST_SUBMISSIONS');
  assert.strictEqual(requests.at(-1).url,'http://127.0.0.1:9058/api/submissions');
  await send('VP_GET_SESSION','https://qoj.ac/contest/123');
  assert.strictEqual(requests.at(-1).url,'http://127.0.0.1:9058/api/session');

  ok=false;
  assert.strictEqual((await send('VP_GET_SESSION','http://127.0.0.1:8770/home')).ok,false);
  assert.strictEqual(saved.serverUrl,'http://127.0.0.1:9058','a stale tab replaced the working host');
  ok=true;body={can_manage:false};
  await send('VP_GET_SESSION','http://localhost:9999/home');
  assert.strictEqual(saved.serverUrl,'http://127.0.0.1:9058');
  await send('VP_GET_SESSION','http://192.0.2.23:9999/home');
  assert.strictEqual(requests.at(-1).url,'http://127.0.0.1:9058/api/session');
  console.log('PASS: local page port, QOJ routing, persisted host, stale tab and LAN isolation.');
})().catch(error=>{console.error(error);process.exitCode=1});
