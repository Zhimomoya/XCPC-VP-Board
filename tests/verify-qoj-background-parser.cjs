/* DOM parsing stays in an extension document, independent of host-page timers. */
const fs=require('fs'),vm=require('vm'),assert=require('assert');
const worker=fs.readFileSync('qoj-bridge/submit-worker.js','utf8');
function fixture({alive=false,fail=false,supported=true}={}){
  let creates=0,injections=0,messages=0;
  const host={tabId:7,origin:'http://127.0.0.1:9999'};
  const chrome={runtime:{id:'test-extension',getURL:path=>'chrome-extension://test-extension/'+path,
    onMessage:{addListener(){}},sendMessage:async message=>{
      messages++;assert.equal(message.type,'VP_PARSE_QOJ');assert.equal(message.data.host_origin,undefined);
      return{parsed:message.data.fixtureError?{error:message.data.fixtureError}:{ready:true,handle:'team'}};
    }},storage:{local:{get:async()=>({})}},tabs:{get:async()=>({url:host.origin+'/home'})},
    scripting:{executeScript:async()=>{injections++;return[{result:{ready:true,handle:'team'}}]}},
  };
  if(supported)chrome.offscreen={hasDocument:async()=>alive,createDocument:async options=>{
    creates++;assert.deepEqual(options.reasons,['DOM_PARSER']);
    assert.equal(options.url,'submit-parser.html');await new Promise(resolve=>setTimeout(resolve,5));
    if(fail)throw Error('offscreen unavailable');alive=true;
  }};
  const context={chrome,URL,setTimeout,clearTimeout,AbortSignal,qojSubmitPage:()=>{}};
  vm.createContext(context);vm.runInContext(worker,context);
  return{context,host,get creates(){return creates},get injections(){return injections},get messages(){return messages}};
}
(async()=>{
  const f=fixture();
  await Promise.all([1,2,3].map(()=>f.context.parseQojInHost(f.host,'inspect',{html:'fixture',url:'https://qoj.ac/contest/1/problem/2'})));
  assert.equal(f.creates,1,'concurrent Submit reads created multiple parser documents');
  assert.equal(f.messages,3);assert.equal(f.injections,0,'host-page DOM was needed for parsing');
  await assert.rejects(f.context.parseQojInHost(f.host,'inspect',{fixtureError:'QOJ verification',html:'fixture',url:'https://qoj.ac/contest/1/problem/2'}),/verification/);
  assert.equal(f.injections,0,'a real parser error was hidden by a second parse');
  const restart=fixture({alive:true});await restart.context.parseQojInHost(restart.host,'list',{});
  assert.equal(restart.creates,0,'worker restart did not reuse its parser document');
  for(const settings of [{fail:true},{supported:false}]){
    const old=fixture(settings);await old.context.parseQojInHost(old.host,'inspect',{});assert.equal(old.injections,1);
  }
  let listener;
  const document={chrome:{runtime:{id:'test-extension',onMessage:{addListener:fn=>listener=fn}}},URL,
    qojSubmitPage:(action,data)=>({action,handle:'team',hadHostOrigin:!!data.host_origin})};
  vm.runInNewContext(fs.readFileSync('qoj-bridge/submit-parser-document.js','utf8'),document);
  const message={type:'VP_PARSE_QOJ',action:'inspect',data:{url:'https://qoj.ac/contest/1/problem/2',html:'<script>not executed</script>',host_origin:'http://127.0.0.1'}};
  let parsed;
  listener(message,{id:'test-extension'},reply=>parsed=reply.parsed);
  assert.equal(parsed.handle,'team');assert.equal(parsed.hadHostOrigin,false);
  for(const sender of [{id:'other-extension'},{id:'test-extension',tab:{id:3}}]){
    let replied=false;listener(message,sender,()=>replied=true);assert.equal(replied,false,'untrusted context could read private native fields');
  }
  listener({...message,data:{...message.data,url:'https://example.com/'}},{id:'test-extension'},reply=>assert(reply.parsed.error));
  console.log('PASS: parser single flight, worker restart, inactive host independence, native errors, old-browser fallback and extension-only origin validation.');
})().catch(error=>{console.error(error);process.exitCode=1});
