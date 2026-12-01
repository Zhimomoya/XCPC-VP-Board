/* Request budgets and delivery gates with simulated QOJ latency; no network. */
const fs=require('fs'),vm=require('vm'),assert=require('assert'),{execFileSync}=require('child_process');
const current=fs.readFileSync('qoj-bridge/submit-worker.js','utf8');
const delay=ms=>new Promise(resolve=>setTimeout(resolve,ms));
function fixture(source){
  let steady=1000,posts=0,account='team',wrongSource=false;
  let relay=false,claimedRead=false,claimedSend=false,releaseSource;
  const requests=[],storage={},sender={url:'http://127.0.0.1:9999/home',tab:{id:1}};
  const session={session_id:'perf-session',qoj_url:'https://qoj.ac/contest/12'};
  const code='int main() { return 0; }';
  const context={URL,FormData,TextEncoder,AbortSignal,crypto:require('crypto').webcrypto,setTimeout,clearTimeout,
    performance:{now:()=>steady},qojSubmitPage:()=>{},xcpcQojPageIssue:()=>null,
    chrome:{runtime:{onMessage:{addListener(){}}},tabs:{get:async()=>({url:sender.url})},
      storage:{local:{get:async()=>({...storage}),set:async value=>Object.assign(storage,value),remove:async key=>delete storage[key]}},
      scripting:{executeScript:async({args:[action,data]})=>{
        let result;
        if(action==='problem')result={handle:'team',problem_id:data.label==='B'?'20':'10',problems:{A:'10',B:'20'}};
        else if(action==='inspect')result={ready:true,handle:'team',target:data.url,languages:[{value:'C++17',label:'GNU C++17'}],
          selected:'C++17',fields:[['token','private-token']],editor_name:'source',language_name:'language'};
        else if(action==='list')result={handle:account,ids:['100']};
        else if(action==='source')result={source:code};
        else throw Error('unexpected parser action '+action);
        return[{result}];
      }}},
    xcpcReadQojPage:async(url,options)=>{
      requests.push({url,method:'GET',options});await delay(35);
      if(relay&&url.endsWith('/submission/999'))await new Promise(resolve=>releaseSource=resolve);
      return{url,ok:true,status:200,html:'fixture',redirected:false};
    },
    fetch:async(url,options={})=>{
      if(url.startsWith('https://qoj.ac')){
        requests.push({url,method:options.method});await delay(35);posts++;
        return{url:'https://qoj.ac/submission/'+(1000+posts),ok:true,status:200,redirected:true,
          headers:{get:()=>null},text:async()=>'<html>receipt</html>'};
      }
      if(relay&&url.endsWith('/api/submit-relay/claim')){
        const lane=JSON.parse(options.body).lane;
        let job=null;
        if(lane==='read'&&!claimedRead){claimedRead=true;job={id:'5'.repeat(32),claim:'read',action:'source',qoj_id:'999',session}}
        if(lane==='send'&&!claimedSend){claimedSend=true;job={id:'4'.repeat(32),claim:'send',action:'send',source:code,language:'C++17',handle:'team',problem_id:'10',session}}
        return{ok:true,status:200,json:async()=>({job})};
      }
      return{ok:true,status:200,json:async()=>url.endsWith('/api/session')?
        {can_manage:true,session,submission_window:{can_submit:true}}:url.endsWith('/api/submit/begin')?
          {source:wrongSource?'wrong source':code}:url.endsWith('/api/submit-relay/begin')?{source:code}:{ok:true}};
    },
  };
  vm.createContext(context);vm.runInContext(source,context);
  const open=label=>context.handleQojSubmit({type:'VP_OPEN_SUBMIT_FORM',payload:{session_id:session.session_id,problem:label}},sender);
  const send=(form,id)=>context.handleQojSubmit({type:'VP_SEND_SOLUTION',payload:{session_id:session.session_id,form_key:form.form_key,
    request_id:id.repeat(32),language:'C++17',source:code}},sender);
  return{context,requests,open,send,sender,get posts(){return posts},advance:ms=>steady+=ms,setAccount:value=>account=value,setWrongSource:value=>wrongSource=value,
    enableRelay:()=>relay=true,get releaseSource(){return releaseSource}};
}
async function measure(source){
  const f=fixture(source);
  let at=f.requests.length;
  const first=await f.open('A'),coldPreparation=f.requests.length-at;
  at=f.requests.length;
  assert.equal((await f.send(first,'a')).outcome,'accepted');
  const coldSend=f.requests.length-at;
  const began=performance.now();at=f.requests.length;
  const next=await f.open('B'),warmPreparation=f.requests.length-at;
  at=f.requests.length;
  assert.equal((await f.send(next,'b')).outcome,'accepted');
  return{coldPreparation,coldSend,warmPreparation,warmSend:f.requests.length-at,warmMs:Math.round(performance.now()-began)};
}
(async()=>{
  if(process.argv.includes('--compare-head')){
    const before=execFileSync('git',['show','HEAD:qoj-bridge/submit-worker.js'],{encoding:'utf8'});
    console.log('HEAD (35ms simulated QOJ RTT):',await measure(before));
  }
  const measured=await measure(current);
  assert.equal(measured.coldPreparation,2,'cold preparation exceeded contest + problem GET budget');
  assert.equal(measured.warmPreparation,1,'known contest mapping was fetched again');
  assert.equal(measured.coldSend,2,'a fresh selected form was fetched again before POST');
  assert.equal(measured.warmSend,2,'send exceeded fresh account-list GET + code POST budget');
  console.log('Current (35ms simulated QOJ RTT):',measured);
  const f=fixture(current),form=await f.open('A');
  const sent=await f.send(form,'c');assert.equal(sent.outcome,'accepted');assert.equal(f.posts,1);
  assert.equal((await f.send(form,'c')).qoj_id,sent.qoj_id);assert.equal(f.posts,1,'retry repeated the code POST');
  await assert.rejects(f.send(form,'d'),/已经用于提交/);assert.equal(f.posts,1,'a consumed form accepted a new request');
  const old=await f.open('A');f.advance(30001);
  let at=f.requests.length;await f.send(old,'e');
  assert.equal(f.requests.length-at,3,'expired preparation did not refresh native fields');
  const account=await f.open('A');f.setAccount('other_user');
  let posts=f.posts;assert.equal((await f.send(account,'f')).outcome,'failed');assert.equal(f.posts,posts,'cached form skipped the current-account check');
  f.setAccount('team');f.setWrongSource(true);
  const mismatch=await f.open('A');posts=f.posts;
  assert.equal((await f.send(mismatch,'1')).outcome,'failed');assert.equal(f.posts,posts,'source backup gate was bypassed');
  const parallel=fixture(current);parallel.enableRelay();
  const pending=parallel.context.processRemoteSubmissions(parallel.sender);
  const deadline=performance.now()+1500;
  while((!parallel.posts||!parallel.releaseSource)&&performance.now()<deadline)await delay(10);
  assert.equal(parallel.posts,1,'an unrelated source read held a prepared send in the relay queue');
  assert(parallel.releaseSource);parallel.releaseSource();await pending;
  console.log('PASS: warm request budgets, private native fields, expiry, fresh account check, one-use forms, idempotent send and saved-source gate.');
  console.log('PASS: a stalled source read does not block a queued code submission.');
})().catch(error=>{console.error(error);process.exitCode=1});
