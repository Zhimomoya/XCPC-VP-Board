/* Legacy numeric flags must agree across filters, ranking, medals and workers. */
const fs=require('fs'),vm=require('vm'),assert=require('assert');
const source=fs.readFileSync('static/app.js','utf8'),context={};
vm.runInNewContext(source.slice(0,source.indexOf("$('catalogSearch').oninput"))+
  '\nglobalThis.test={normalize,teamGroups,compute,medal,projectedOfficialRank,calculationFunctions};',context);
const app=context.test,plain=value=>JSON.parse(JSON.stringify(value));
for(const[flags,expected]of[
  [{official:1},['official']],[{official:' 1 '},['official']],[{official:'TRUE'},['official']],
  [{official:0},['unofficial']],[{official:'0'},['unofficial']],[{official:'false'},['unofficial']],
  [{unofficial:1},['unofficial']],[{unofficial:'true'},['unofficial']],
  [{unofficial:0},[]],[{unofficial:'false'},[]],[{official:2},[]],[{official:'unknown'},[]],
  [{official:1,unofficial:1},['unofficial']],
  [{official:true,group:['official','unofficial','girl','unofficial']},['girl','unofficial']],
  [{official:false,group:['official','girl']},['girl','unofficial']],
  [{official:1,group:['vocation']},['vocation','official']],
]){
  const before=JSON.stringify(flags),groups=app.teamGroups(flags);
  assert.deepEqual(plain(groups),expected,JSON.stringify(flags));
  assert.deepEqual(plain(app.teamGroups({...flags,group:groups})),expected);
  assert.equal(JSON.stringify(flags),before,'classification changed source data');
}
const raw={config:{contest_name:'Team group regression',start_time:0,end_time:600,problems:[{id:'A',label:'A'}],
  group:{official:'正式队伍',unofficial:'打星队伍'},medal:{official:{gold:1,silver:0,bronze:0}}},
  team:[{id:'f1',name:'Formal 1',official:1},{id:'f2',name:'Formal 2',official:'true'},
    {id:'star',name:'Star',unofficial:1},{id:'zero',name:'Zero',official:0},
    {id:'both',name:'Both',official:1,group:['official','unofficial']}],
  run:[['star',1],['both',2],['zero',30],['f1',60],['f2',120]].map(([team_id,timestamp],i)=>({id:String(i),team_id,problem_id:'A',timestamp,status:'AC'}))};
const data=app.normalize(raw),session={mode:'icpc',own_name:'VP',start_at_ms:0};
const own=[{id:'own',problem:'A',status:'correct',contest_time_seconds:150,submitted_at_ms:150000,judged_at_ms:151000}];
const result=app.compute(data,data.runs,own,session,600,true);
assert.equal(result.ordered.filter(row=>!row.starred).length,2);
for(const row of result.ordered){
  if(['star','zero','both','__vp_team__'].includes(row.id)){
    assert(row.starred);assert.equal(row.rankLabel,'*');assert(!app.medal(data,row));
  }
}
assert.equal(result.ordered.find(row=>row.id==='f1').rankLabel,'1');
assert.equal(result.ordered.find(row=>row.id==='f2').rankLabel,'2');
assert(app.medal(data,result.ordered.find(row=>row.id==='f1')).includes('gold'));
assert.equal(app.projectedOfficialRank(result.ordered,result.ordered.find(row=>row.id==='__vp_team__')),2);
const worker={};
vm.runInNewContext('const ownId="__vp_team__";'+Object.entries(app.calculationFunctions).map(([name,fn])=>`const ${name}=${fn.toString()};`).join('\n')+
  '\nglobalThis.normalize=normalize;',worker);
assert.deepEqual(plain(worker.normalize(raw).teams),plain(data.teams),'background normalizer did not include group helpers');
console.log('PASS: booleans/numeric/string flags, contradictory tags, false values, idempotency, source preservation, official ranks, medals and worker parity.');
