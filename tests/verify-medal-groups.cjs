/* Separate and overlapping award groups must survive workers and filter changes. */
const fs=require('fs'),path=require('path'),vm=require('vm'),assert=require('assert');
const root=path.resolve(__dirname,'..'),source=fs.readFileSync(path.join(root,'static/app.js'),'utf8'),context={};
vm.runInNewContext(source.slice(0,source.indexOf("$('catalogSearch').oninput"))+
  '\nglobalThis.test={normalize,compute,medal,medalNoticeText,packStandingsRows,unpackStandingsRows,calculationFunctions};',context);
const app=context.test,raw={config:{contest_name:'Independent award groups',start_time:1700000000,end_time:1700018000,frozen_time:0,
  problems:[{id:'p',label:'A',balloon_color:{background_color:'#8b5cf6'}}],
  options:{submission_tie_break:'accepted_first'},
  group:{invitational:'邀请赛队伍',provincial:'省赛队伍',Stars:'打星队伍'},
  medal:{invitational:{gold:1,silver:0,bronze:0},provincial:{gold:1,silver:0,bronze:0}}},
  team:[{id:'both',name:'Both groups',group:['invitational','provincial']},{id:'global',name:'Invitational',group:['invitational']},
    {id:'local',name:'Provincial',group:['provincial']},{id:'star',name:'Starred',group:['Stars']}],
  run:[['star',1],['global',60],['both',120],['local',180]].map(([team_id,timestamp],i)=>({id:String(i),team_id,problem_id:'p',timestamp,status:'AC'}))};
raw.run.push({id:'0-before',team_id:'both',problem_id:'p',timestamp:120,status:'WA'});
const data=app.normalize(raw,'fixture/awards'),session={mode:'icpc',own_name:'VP',start_at_ms:0,revealed_at_ms:1};
const result=app.compute(data,data.runs,[],session,18000,true,true),both=result.ordered.find(t=>t.id==='both');
assert.equal(both.medalRanks.invitational,2);assert.equal(both.medalRanks.provincial,1);
assert.equal(both.penalty,2,'XCPCIO same-time AC priority was lost');
assert(!app.medal(data,both));assert(app.medal(data,both,'provincial').includes('gold'));
assert(!app.medal(data,result.ordered.find(t=>t.id==='star'),'invitational'));
assert(app.medalNoticeText(data).includes('省赛队伍'));
const all=app.normalize({...raw,config:{...raw.config,medal:{all:{gold:1,silver:1,bronze:1}}}},'icpc/world-finals');
const allRows=app.compute(all,all.runs,[],session,18000,true,true).ordered;
assert(app.medal(all,allRows.find(t=>t.id==='global')).includes('gold'));
assert(app.medal(all,allRows.find(t=>t.id==='both')).includes('silver'));
assert(app.medal(all,allRows.find(t=>t.id==='local')).includes('bronze'));
assert(!app.medal(all,allRows.find(t=>t.id==='star')));
const own=app.compute(data,data.runs,[{id:'1',problem:'A',status:'incorrect',contest_time_seconds:120,judged_at_ms:120000},
  {id:'2',problem:'A',status:'correct',contest_time_seconds:120,judged_at_ms:120000}],session,18000,true,true).ordered.find(t=>t.id==='__vp_team__');
assert.equal(own.penalty,22,'historical tie policy changed live QOJ submission order');
console.log('PASS: independent/overlapping award pools, all-team quotas, source labels and starred exclusion.');
