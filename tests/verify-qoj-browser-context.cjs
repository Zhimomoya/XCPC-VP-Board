const fs=require('fs'),vm=require('vm'),assert=require('assert');
const source=fs.readFileSync('qoj-bridge/qoj-browser-context.js','utf8');
function fixture(saved={},handshake=false){
  const calls=[],tabs=new Map([[7,{id:7,url:'https://qoj.ac/submission/42'}]]);
  const clock={value:1000};
  let startedListener;
  let networkError=false;
  const doc={title:'Submission - QOJ.ac',readyState:'complete',documentElement:{outerHTML:'<table><th>Result</th><td>AC</td></table>'},querySelector:()=>null};
  const page={URL,document:doc,location:{origin:'https://qoj.ac',href:tabs.get(7).url},AbortSignal,
    fetch:async(url,options)=>{calls.push({context:'qoj',url,options});if(networkError)throw Error('offline');return{url,status:200,ok:true,headers:{get:key=>key==='Content-Type'?'text/html':null},text:async()=>'<table>fresh AC</table>'}},
  };
  vm.createContext(page);
  const context={URL,AbortSignal,setTimeout,clearTimeout,performance:{now:()=>clock.value},fetch:async(url,options)=>{calls.push({context:'worker',url,options});return{url,status:200,ok:true,headers:{get:()=>null},text:async()=>'<html>worker</html>'}},
    chrome:{runtime:handshake?{onMessage:{addListener:fn=>startedListener=fn}}:undefined,storage:{session:{get:async()=>structuredClone(saved),set:async value=>Object.assign(saved,structuredClone(value))}},tabs:{get:async id=>tabs.get(id),onRemoved:{addListener(){}}},scripting:{executeScript:async options=>{
      assert.equal(options.target.tabId,7);assert(!options.world||options.world==='ISOLATED');
      page.args=options.args;return[{result:await vm.runInContext('('+options.func.toString()+')(...args)',page)}];
    }}},
  };
  if(handshake)page.chrome={runtime:{sendMessage:async message=>startedListener(message,{tab:{id:7,url:tabs.get(7).url},url:tabs.get(7).url})}};
  vm.createContext(context);vm.runInContext(source,context);
  return{context,calls,tabs,doc,page,saved,clock,setNetworkError:value=>networkError=value};
}
(async()=>{
  const f=fixture(),c=f.context,url='https://qoj.ac/submission/42';
  await c.xcpcFetchQojResponse(url);assert.equal(f.calls[0].context,'worker');
  await c.xcpcRegisterQojBrowserContext(7,url);
  const loaded=await c.xcpcFetchQojResponse(url);assert((await loaded.text()).includes('AC'));assert.equal(f.calls.length,1,'a manually loaded result was fetched again');
  await c.xcpcFetchQojResponse(url);assert.equal(f.calls.at(-1).context,'qoj','verified browser context was not used');
  await c.xcpcFetchQojResponse('https://qoj.ac/contest/123/submissions?page=1');assert.equal(f.calls.at(-1).context,'qoj');
  assert(f.calls.every(call=>call.options.credentials==='include'&&call.options.cache==='no-store'));
  const restart=fixture(f.saved);await restart.context.xcpcFetchQojResponse('https://qoj.ac/contest/123');assert.equal(restart.calls.at(-1).context,'qoj','worker restart forgot its verified browser context');
  const interactive=fixture();await interactive.context.xcpcRegisterQojBrowserContext(7,url);
  const fresh=await interactive.context.xcpcFetchQojResponse(url,{fresh:true,networkOnly:true});
  assert.equal(await fresh.text(),'<table>fresh AC</table>','Submit reused a previously loaded document');
  const suspended=fixture();await suspended.context.xcpcRegisterQojBrowserContext(7,url);
  suspended.context.chrome.scripting.executeScript=()=>new Promise(()=>{});
  suspended.context.setTimeout=(callback,delay)=>{assert.equal(delay,1200);queueMicrotask(callback);return 1};
  suspended.context.clearTimeout=()=>{};
  await suspended.context.xcpcFetchQojResponse(url,{fresh:true});
  assert.equal(suspended.calls.at(-1).context,'worker','a suspended QOJ tab blocked the interactive read');
  let delayedDispatches=0;
  suspended.context.chrome.scripting.executeScript=()=>{delayedDispatches++;return new Promise(()=>{})};
  await suspended.context.xcpcFetchQojResponse(url,{fresh:true});
  assert.equal(delayedDispatches,0,'successive reads kept trying an asleep tab');
  suspended.context.Date={now:()=>-18_000_000};suspended.clock.value+=30001;
  await suspended.context.xcpcFetchQojResponse(url,{fresh:true});
  assert.equal(delayedDispatches,1,'OS clock changes prolonged the suspended-tab cooldown');
  const running=fixture({},true);await running.context.xcpcRegisterQojBrowserContext(7,url);
  let release;
  running.page.fetch=()=>new Promise(resolve=>release=()=>resolve({url,ok:true,status:200,headers:{get:()=>null},text:async()=>'<html>running request</html>'}));
  const runningRead=running.context.xcpcFetchQojResponse(url,{fresh:true,networkOnly:true});
  await new Promise(resolve=>setImmediate(resolve));
  assert(release);assert.equal(running.calls.length,0,'running network request triggered a duplicate worker GET');
  release();assert.equal(await(await runningRead).text(),'<html>running request</html>');
  for(const flag of ['frozen','discarded']){
    const inactive=fixture();await inactive.context.xcpcRegisterQojBrowserContext(7,url);
    inactive.tabs.get(7)[flag]=true;
    inactive.context.chrome.scripting.executeScript=()=>{throw Error('inactive tab should be skipped')};
    await inactive.context.xcpcFetchQojResponse(url,{fresh:true});
    assert.equal(inactive.calls.at(-1).context,'worker',flag+' tab was used for a live request');
  }
  f.setNetworkError(true);const before=f.calls.length;await assert.rejects(c.xcpcFetchQojResponse(url),/offline/);assert.equal(f.calls.length,before+1,'failed browser GET was immediately duplicated in the worker');
  f.tabs.set(7,{id:7,url:'https://example.com/'});await c.xcpcFetchQojResponse(url);assert.equal(f.calls.at(-1).context,'worker','cross-origin tab was reused');
  await assert.rejects(c.xcpcFetchQojResponse('http://qoj.ac/submission/42'));
  await assert.rejects(c.xcpcFetchQojResponse('https://example.com/submission/42'));
  console.log('PASS: verified same-origin browser GETs, immediate manual-result use, interactive fresh reads, suspended-tab fallback, worker restart, no duplicated network failure and tab/origin validation.');
})().catch(error=>{console.error(error);process.exitCode=1});
