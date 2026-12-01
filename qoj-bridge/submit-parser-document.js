/* Extension-only DOM work. Native QOJ HTML is never attached or executed. */
chrome.runtime.onMessage.addListener((message,sender,reply)=>{
  if(message?.type!=='VP_PARSE_QOJ')return false;
  if(sender.id!==chrome.runtime.id||sender.tab)return false;
  try{
    if(!['problem','inspect','list','receipt','source','rejudge_list','rejudge_detail'].includes(message.action))throw Error('Unsupported parser action');
    if(typeof message.data?.html!=='string'||message.data.html.length>5000000)throw Error('Invalid QOJ page');
    const target=new URL(message.data.url);
    if(target.protocol!=='https:'||target.port||target.username||target.password||!['qoj.ac','training.qoj.ac','pjudge.ac'].includes(target.hostname))throw Error('Invalid QOJ origin');
    reply({parsed:qojSubmitPage(message.action,{...message.data,host_origin:undefined})});
  }catch(error){reply({parsed:{error:error.message}})}
  return false;
});
