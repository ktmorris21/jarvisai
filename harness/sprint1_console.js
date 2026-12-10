'use strict';
const el=id=>document.getElementById(id);
let active=null, traceId=null, conversationId=null, contextTurns=0;
const headers=()=>({Authorization:'Bearer '+el('token').value,'Content-Type':'application/json'});
async function api(path,method='GET',body){
  const sentToken=el('token').value;
  const opts={method,headers:headers()};
  if(body!==undefined)opts.body=JSON.stringify(body);
  const r=await fetch(path,opts);
  if(sentToken!==el('token').value)throw Error('Operator token changed; refresh.');
  if(!r.ok){
    let message='HTTP '+r.status;
    try{const problem=await r.json();if(typeof problem.detail==='string')message+=' · '+problem.detail;}catch(_){}
    throw Error(message);
  }
  return r.json();
}
function node(tag,text,cls){const e=document.createElement(tag);if(text!==undefined)e.textContent=text;if(cls)e.className=cls;return e;}
const json=v=>JSON.stringify(v,null,2);
function detail(title,value){const d=node('details');d.append(node('summary',title),node('pre',json(value)));return d;}
function updateContext(){el('context').textContent='Context: '+contextTurns+' retained turns · server memory; body persists';}
function addTurn(role){const t=node('article',undefined,'turn '+role);t.append(node('div',role==='user'?'Operator':'Jarvis','speaker'));el('transcript').append(t);return t;}
function scroll(){el('transcript').scrollTop=el('transcript').scrollHeight;}
function inline(target,text){
  // No innerHTML or URL handling. Model text is never executed.
  const parts=text.split(/(\*\*[^*\n]+\*\*|\x60[^\x60\n]+\x60|\*[^*\n]+\*)/g);
  for(const part of parts){if(part.startsWith('**')&&part.endsWith('**')&&part.length>4)target.append(node('strong',part.slice(2,-2)));
    else if(part.startsWith(String.fromCharCode(96))&&part.endsWith(String.fromCharCode(96)))target.append(node('code',part.slice(1,-1)));
    else if(part.startsWith('*')&&part.endsWith('*')&&part.length>2)target.append(node('em',part.slice(1,-1)));
    else target.append(document.createTextNode(part));}
}
function markdown(target,text){
  target.replaceChildren();let list=null, code=null;
  for(const line of text.split('\n')){
    if(line.startsWith(String.fromCharCode(96).repeat(3))){if(code){code=null;}else{code=node('pre','');target.append(code);}list=null;continue;}
    if(code){code.textContent+=line+'\n';continue;}
    const heading=line.match(/^(#{1,6})\s+(.+)$/), item=line.match(/^(\s*[-*]|\s*\d+\.)\s+(.+)$/);
    if(item){const tag=/\d+\./.test(item[1])?'ol':'ul';if(!list||list.tagName.toLowerCase()!==tag){list=node(tag);target.append(list);}const li=node('li');inline(li,item[2]);list.append(li);continue;}
    list=null;if(!line.trim())continue;const p=node(heading?(heading[1].length<=2?'h3':'h4'):'p');inline(p,heading?heading[2]:line);target.append(p);
  }
}
async function refreshRuns(selected=traceId){
  const runs=await api('/api/traces');el('runs').replaceChildren(node('option','Select a run'));el('runs').firstChild.value='';
  for(const r of runs){const o=node('option',r.started_at+' · '+r.state+' · '+r.id.slice(0,8));o.value=r.id;el('runs').append(o);}
  if(runs.some(r=>r.id===selected))el('runs').value=selected;
}
function renderTrace(t){
  const target=el('trace');target.replaceChildren(node('p',t.state+' · '+(t.duration_ms==null?'Running':(t.duration_ms/1000).toFixed(2)+' s'),'metrics'));
  target.append(node('p',t.id,'muted'),node('p',t.capture?'Redacted content capture enabled':'Metadata only','muted'));
  if(t.profile_revision!==undefined)target.append(node('p','Deployed profile revision '+t.profile_revision+' · system: '+(t.system_prompt_source??'deployed')+' · operational: '+(t.operational_instructions_source??'deployed'),'muted'));
  for(const s of t.steps){const d=node('details');d.open=true;d.append(node('summary','Inference '+s.step+' · '+(s.duration_ms==null?'running':(s.duration_ms/1000).toFixed(2)+' s')+' · '+(s.finish_reason||'—')));
    const stats=s.statistics||{};
    d.append(node('p','First output: '+(s.first_output_ms??'unavailable')+' ms · first answer: '+(s.first_content_ms??'unavailable')+' ms','metrics'));
    d.append(node('p','Input: '+(stats.prompt_tokens??'—')+' · output: '+(stats.completion_tokens??'—')+' tokens · '+(stats.generation_tokens_per_second??'—')+' tok/s','metrics'));
    if(s.context_window)d.append(node('p','Context: '+s.context_window+' · estimated input: '+s.estimated_input_tokens+' · output reserve: '+s.max_output_tokens+' · prior turns: '+s.context_turns,'metrics'));
    for(const tool of s.tool_results||[])d.append(detail(tool.name+' · '+tool.status+(tool.observed_status?' → '+tool.observed_status:'')+(tool.observed_reason_code?' / '+tool.observed_reason_code:''),tool));
    if(s.request)d.append(detail('Upstream request (redacted)',s.request));if(s.response)d.append(detail('Normalized response (redacted)',s.response));
    d.append(detail('Telemetry',{http_status:s.http_status,usage:s.usage,timings:s.timings,statistics:s.statistics}));target.append(d);
  }if(t.error)target.append(node('p',t.error,'err'));
}
async function inspect(id){if(!id)return;traceId=id;try{renderTrace(await api('/api/traces/'+id));}catch(e){el('trace').textContent=e.message;}}
el('status').onclick=async()=>{try{const status=await api('/api/status');el('health').textContent=json(status);el('fault').value=status.fault;const tools=await api('/api/tools');el('tools').replaceChildren();
  for(const t of tools){const label=node('label',undefined,'check'),cb=node('input');cb.type='checkbox';cb.value=t.function.name;cb.checked=true;label.append(cb,document.createTextNode(t.function.name));el('tools').append(label);}await refreshRuns();await loadProfile(false);}catch(e){el('health').textContent=e.message;}};
el('new').onclick=()=>{if(active)return;conversationId=null;contextTurns=0;el('transcript').replaceChildren(node('p','New chat. Simulator and diagnostic event history remain unchanged.','muted'));updateContext();};
el('composer').onsubmit=async e=>{
  e.preventDefault();if(active)return;const message=el('message').value.trim();if(!message)return;
  const encoder=new TextEncoder(),size=s=>encoder.encode(s).length;
  if(size(message)>48000){el('progress').textContent='Message too large';return;}
  const sessionContext=el('session-context'),sessionOutput=el('session-output');
  if(!sessionContext.checkValidity()||!sessionOutput.checkValidity()){el('progress').textContent='Invalid session token budget';return;}
  const controller=new AbortController();active=controller;traceId=null;el('send').disabled=true;el('new').disabled=true;el('stop').disabled=false;el('message').value='';el('progress').textContent='Running';
  addTurn('user').append(node('p',message));const assistant=addTurn('assistant');let answer=null,partial='',finalAnswer=null,terminal=false;
  try{const r=await fetch('/api/chat',{method:'POST',headers:headers(),signal:controller.signal,body:JSON.stringify({message,conversation_id:conversationId,capture:el('capture').checked,fault:el('fault').value,session_system_prompt:el('override-system').checked?el('session-system').value:null,session_operational_instructions:el('override-operations').checked?el('session-operations').value:null,context_window:sessionContext.value?Number(sessionContext.value):null,max_output_tokens:sessionOutput.value?Number(sessionOutput.value):null,enabled_tools:[...el('tools').querySelectorAll('input:checked')].map(x=>x.value)})});
    if(!r.ok){if(r.status===404)throw Error('Conversation expired or server restarted. Select New chat.');throw Error('HTTP '+r.status);}traceId=r.headers.get('X-Jarvis-Trace-ID');
    const reader=r.body.getReader(),decoder=new TextDecoder();let buffer='';
    while(true){const {done,value}=await reader.read();if(done)break;buffer+=decoder.decode(value,{stream:true});let i;
      while((i=buffer.indexOf('\n\n'))>=0){const frame=buffer.slice(0,i);buffer=buffer.slice(i+2);if(!frame.startsWith('data: '))continue;const evt=JSON.parse(frame.slice(6));
        if(evt.type==='step'){answer=null;partial='';assistant.append(node('div','Inference '+evt.index,'step'));}
        else if(evt.type==='content'){if(!answer){answer=node('div',undefined,'answer');assistant.append(answer);}partial+=evt.text;markdown(answer,partial);}
        else if(evt.type==='tool_result'){const t=evt.result,b=t.result||{};assistant.append(detail(t.name+' · '+t.status+(b.status?' → '+b.status:'')+(b.reason_code?' / '+b.reason_code:''),{call:evt.call,result:t}));}
        else if(evt.type==='error'){assistant.append(node('p',evt.text,'err'));terminal=true;el('progress').textContent='Failed';}
        else if(evt.type==='done'){finalAnswer=evt.answer;terminal=true;conversationId=evt.conversation_id;contextTurns=evt.context_turns;updateContext();el('progress').textContent=evt.history_retained?'Completed':'Completed; context exceeded byte budget and was cleared';}scroll();
      }
    }
    if(!terminal)throw Error('Stream interrupted before completion');

  }catch(err){assistant.append(node('p',err.name==='AbortError'?'Stopped by operator':err.message,'err'));el('progress').textContent='Interrupted';}
  finally{active=null;el('send').disabled=false;el('new').disabled=false;el('stop').disabled=true;scroll();try{await refreshRuns();await inspect(traceId);}catch(err){el('trace').textContent=err.message;}}
};
el('stop').onclick=()=>active?.abort();
el('inspect').onclick=async()=>{try{await refreshRuns();await inspect(el('runs').value||traceId);}catch(e){el('trace').textContent=e.message;}};
el('runs').onchange=()=>inspect(el('runs').value);
el('clear').onclick=async()=>{try{await api('/api/traces','DELETE');traceId=null;await refreshRuns(null);el('trace').replaceChildren(node('p','Completed traces cleared.','muted'));}catch(e){el('trace').textContent=e.message;}};

let profileData=null, eventPage=null, adminBusy=false;
const pageSize=50;
function adminMessage(message,failed=false){
  el('admin-status').textContent=message;
  el('admin-status').className=failed?'err':'muted';
}
function adminControls(){
  for(const id of ['default-prompt','default-operations','default-context','default-output','profile-save','profile-reset'])
    el(id).disabled=adminBusy||!profileData;
  for(const id of ['admin-refresh','db-refresh','db-table-kind'])el(id).disabled=adminBusy;
  const count=eventPage?.count||0, offset=eventPage?.offset||0;
  el('db-prev').disabled=adminBusy||!eventPage||offset===0;
  el('db-next').disabled=adminBusy||!eventPage||offset+pageSize>=count;
  el('db-delete-selected').disabled=adminBusy||!eventPage||!el('db-rows').querySelector('input:checked');
  el('db-delete-all').disabled=adminBusy||!count;
}
async function withAdmin(work){
  if(adminBusy)return;
  adminBusy=true;adminControls();
  try{await work();}catch(e){adminMessage(e.message,true);}
  finally{adminBusy=false;adminControls();}
}
function fillProfile(p){
  el('default-prompt').value=p.system_prompt;
  el('default-operations').value=p.operational_instructions;
  el('default-context').value=p.context_window;
  el('default-output').value=p.max_output_tokens;
}
async function loadProfile(fill=true){
  const d=await api('/api/admin/profile');
  // Do not discard unsaved editor text when checking inference.
  if(!fill){
    el('session-context').placeholder='Default: '+d.profile.context_window;
    el('session-output').placeholder='Default: '+d.profile.max_output_tokens;
    return;
  }
  profileData=d;
  fillProfile(d.profile);
  el('profile-meta').textContent=d.backend+' · revision '+d.profile.revision+' · updated '+d.profile.updated_at;
  el('session-context').placeholder='Default: '+d.profile.context_window;
  el('session-output').placeholder='Default: '+d.profile.max_output_tokens;
  adminControls();
}
async function loadEvents(offset=0){
  const kind=el('db-table-kind').value;
  const base='/api/admin/'+kind;
  let d=await api(base+'?limit='+pageSize+'&offset='+offset);
  if(offset&&offset>=d.count)d=await api(base+'?limit='+pageSize+'&offset='+Math.max(0,Math.floor((d.count-1)/pageSize)*pageSize));
  eventPage={...d,kind};
  el('db-meta').textContent=d.backend+' · '+d.table+' · '+d.count+' stored records';
  el('db-page').textContent=d.count?(d.offset+1)+'–'+Math.min(d.offset+d.limit,d.count)+' of '+d.count:'No stored events';
  el('db-select-page').checked=false;
  const fields=kind==='memory'?['key','value','created_at','updated_at','revision','id']:['timestamp','operation','status','reason_code','fault','source','command_id'];
  const labels=kind==='memory'?['Key','JSON value','Created (UTC)','Updated (UTC)','Revision','Record ID']:['Timestamp (UTC)','Operation','Status','Reason','Fault','Source','Command ID'];
  const columns=el('db-columns');
  while(columns.children.length>1)columns.lastChild.remove();
  for(const label of labels)columns.append(node('th',label));
  const rows=el('db-rows');rows.replaceChildren();
  for(const item of d.items){
    const row=node('tr'), cell=node('td'), cb=node('input');
    cb.type='checkbox';cb.value=kind==='memory'?item.id:item.command_id;cb.setAttribute('aria-label','Select record '+cb.value);
    cb.onchange=()=>{el('db-select-page').checked=Array.from(rows.querySelectorAll('input')).every(x=>x.checked);adminControls();};
    cell.append(cb);row.append(cell);
    for(const field of fields){const cell=node('td',field==='value'?JSON.stringify(item[field],null,2):String(item[field]??''));if(field==='value')cell.className='memory-value';row.append(cell);}
    rows.append(row);
  }
  adminControls();
}
async function refreshAdmin(){
  await withAdmin(async()=>{await loadProfile();await loadEvents();adminMessage('Administration loaded.');});
}
function showAdmin(visible){
  el('chat-panel').hidden=visible;el('inspector-panel').hidden=visible;el('admin-panel').hidden=!visible;
  el('view-chat').setAttribute('aria-pressed',String(!visible));el('view-admin').setAttribute('aria-pressed',String(visible));
  if(visible&&!profileData&&el('token').value)refreshAdmin();
}
el('view-chat').onclick=()=>showAdmin(false);
el('view-admin').onclick=()=>showAdmin(true);
el('admin-refresh').onclick=refreshAdmin;
el('profile-reset').onclick=()=>{if(profileData){fillProfile(profileData.shipped_defaults);adminMessage('Shipped defaults loaded into editor. Save to deploy.');}};
el('profile-save').onclick=()=>withAdmin(async()=>{
  const ctx=el('default-context'),out=el('default-output');
  if(!profileData||!ctx.value||!out.value||!ctx.checkValidity()||!out.checkValidity())throw Error('Enter a valid context and output budget.');
  const result=await api('/api/admin/profile','POST',{revision:profileData.profile.revision,
    system_prompt:el('default-prompt').value,operational_instructions:el('default-operations').value,context_window:Number(ctx.value),max_output_tokens:Number(out.value)});
  profileData.profile=result;await loadProfile();adminMessage('Saved deployed profile revision '+result.revision+'.');
});
el('db-table-kind').onchange=()=>withAdmin(async()=>{eventPage=null;el('db-rows').replaceChildren();await loadEvents(0);adminMessage('Records refreshed.');});
el('db-refresh').onclick=()=>withAdmin(async()=>{await loadEvents(eventPage?.offset||0);adminMessage('Records refreshed.');});
el('db-prev').onclick=()=>withAdmin(()=>loadEvents(Math.max(0,eventPage.offset-pageSize)));
el('db-next').onclick=()=>withAdmin(()=>loadEvents(eventPage.offset+pageSize));
el('db-select-page').onchange=()=>{for(const cb of el('db-rows').querySelectorAll('input'))cb.checked=el('db-select-page').checked;adminControls();};
el('db-delete-selected').onclick=()=>withAdmin(async()=>{
  const ids=Array.from(el('db-rows').querySelectorAll('input:checked'),x=>x.value);
  if(!ids.length||!eventPage||!window.confirm('Permanently delete '+ids.length+' selected '+eventPage.kind+' records?'))return;
  const result=await api('/api/admin/'+eventPage.kind+'/delete','POST',{mode:'selected',ids,confirm:'DELETE SELECTED',...(eventPage.kind==='memory'?{snapshot:eventPage.snapshot}:{})});
  await loadEvents(eventPage.offset);adminMessage('Deleted '+result.deleted+' records.');
});
el('db-delete-all').onclick=()=>withAdmin(async()=>{
  if(!eventPage?.count)return;
  const confirmation=window.prompt('Permanently delete all '+eventPage.count+' '+eventPage.kind+' records? Type DELETE ALL to confirm.');
  if(confirmation!=='DELETE ALL')return;
  const result=await api('/api/admin/'+eventPage.kind+'/delete','POST',{mode:'all',snapshot:eventPage.snapshot,confirm:confirmation});
  await loadEvents(0);adminMessage('Deleted '+result.deleted+' records.');
});
el('token').addEventListener('input',()=>{
  // A changed token invalidates previously loaded privileged data.
  profileData=null;eventPage=null;el('default-prompt').value='';el('default-context').value='';el('default-output').value='';
  el('default-operations').value='';el('profile-meta').textContent='Not loaded.';
  el('db-rows').replaceChildren();el('db-meta').textContent='Not loaded.';el('db-page').textContent='No records loaded';
  el('db-select-page').checked=false;adminControls();
});

// Explicit replacement controls; an empty checked override is intentional.
for(const [check,field] of [['override-system','session-system'],['override-operations','session-operations']]){
  el(check).onchange=()=>{el(field).disabled=!el(check).checked;};
}
