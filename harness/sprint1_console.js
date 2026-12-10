'use strict';
const el=id=>document.getElementById(id);
let active=null, traceId=null, conversationHistory=[];
const headers=()=>({Authorization:'Bearer '+el('token').value,'Content-Type':'application/json'});
async function api(path,method='GET'){
  const r=await fetch(path,{method,headers:headers()});if(!r.ok)throw Error('HTTP '+r.status);return r.json();
}
function node(tag,text,cls){const e=document.createElement(tag);if(text!==undefined)e.textContent=text;if(cls)e.className=cls;return e;}
const json=v=>JSON.stringify(v,null,2);
function detail(title,value){const d=node('details');d.append(node('summary',title),node('pre',json(value)));return d;}
function updateContext(){el('context').textContent='Context: '+conversationHistory.length+' prior turns · browser memory only';}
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
  for(const s of t.steps){const d=node('details');d.open=true;d.append(node('summary','Inference '+s.step+' · '+(s.duration_ms==null?'running':(s.duration_ms/1000).toFixed(2)+' s')+' · '+(s.finish_reason||'—')));
    const stats=s.statistics||{};
    d.append(node('p','First output: '+(s.first_output_ms??'unavailable')+' ms · first answer: '+(s.first_content_ms??'unavailable')+' ms','metrics'));
    d.append(node('p','Input: '+(stats.prompt_tokens??'—')+' · output: '+(stats.completion_tokens??'—')+' tokens · '+(stats.generation_tokens_per_second??'—')+' tok/s','metrics'));
    for(const tool of s.tool_results||[])d.append(detail(tool.name+' · '+tool.status+(tool.observed_status?' → '+tool.observed_status:'')+(tool.observed_reason_code?' / '+tool.observed_reason_code:''),tool));
    if(s.request)d.append(detail('Upstream request (redacted)',s.request));if(s.response)d.append(detail('Normalized response (redacted)',s.response));
    d.append(detail('Telemetry',{http_status:s.http_status,usage:s.usage,timings:s.timings,statistics:s.statistics}));target.append(d);
  }if(t.error)target.append(node('p',t.error,'err'));
}
async function inspect(id){if(!id)return;traceId=id;try{renderTrace(await api('/api/traces/'+id));}catch(e){el('trace').textContent=e.message;}}
el('status').onclick=async()=>{try{el('health').textContent=json(await api('/api/status'));const tools=await api('/api/tools');el('tools').replaceChildren();
  for(const t of tools){const label=node('label',undefined,'check'),cb=node('input');cb.type='checkbox';cb.value=t.function.name;cb.checked=true;label.append(cb,document.createTextNode(t.function.name));el('tools').append(label);}await refreshRuns();}catch(e){el('health').textContent=e.message;}};
el('new').onclick=()=>{if(active)return;conversationHistory=[];el('transcript').replaceChildren(node('p','New chat. Prior traces remain available until cleared.','muted'));updateContext();};
el('composer').onsubmit=async e=>{
  e.preventDefault();if(active)return;const message=el('message').value.trim();if(!message)return;
  const encoder=new TextEncoder(),size=s=>encoder.encode(s).length;
  if(size(message)>48000){el('progress').textContent='Message too large';return;}
  let prior=conversationHistory.slice(-8);while(prior.length&&size(message)+prior.reduce((n,h)=>n+size(h.user)+size(h.assistant),0)>48000)prior.shift();
  const controller=new AbortController();active=controller;traceId=null;el('send').disabled=true;el('new').disabled=true;el('stop').disabled=false;el('message').value='';el('progress').textContent='Running';
  addTurn('user').append(node('p',message));const assistant=addTurn('assistant');let answer=null,partial='',finalAnswer=null,terminal=false;
  try{const r=await fetch('/api/chat',{method:'POST',headers:headers(),signal:controller.signal,body:JSON.stringify({message,conversationHistory:prior,capture:el('capture').checked,fault:el('fault').value,enabled_tools:[...el('tools').querySelectorAll('input:checked')].map(x=>x.value)})});
    if(!r.ok)throw Error('HTTP '+r.status);traceId=r.headers.get('X-Jarvis-Trace-ID');
    const reader=r.body.getReader(),decoder=new TextDecoder();let buffer='';
    while(true){const {done,value}=await reader.read();if(done)break;buffer+=decoder.decode(value,{stream:true});let i;
      while((i=buffer.indexOf('\n\n'))>=0){const frame=buffer.slice(0,i);buffer=buffer.slice(i+2);if(!frame.startsWith('data: '))continue;const evt=JSON.parse(frame.slice(6));
        if(evt.type==='step'){answer=null;partial='';assistant.append(node('div','Inference '+evt.index,'step'));}
        else if(evt.type==='content'){if(!answer){answer=node('div',undefined,'answer');assistant.append(answer);}partial+=evt.text;markdown(answer,partial);}
        else if(evt.type==='tool_result'){const t=evt.result,b=t.result||{};assistant.append(detail(t.name+' · '+t.status+(b.status?' → '+b.status:'')+(b.reason_code?' / '+b.reason_code:''),{call:evt.call,result:t}));}
        else if(evt.type==='error'){assistant.append(node('p',evt.text,'err'));terminal=true;el('progress').textContent='Failed';}
        else if(evt.type==='done'){finalAnswer=evt.answer;terminal=true;el('progress').textContent='Completed';}scroll();
      }
    }
    if(!terminal)throw Error('Stream interrupted before completion');
    if(typeof finalAnswer==='string'&&finalAnswer.length>0){
      if(finalAnswer.length<=16000){conversationHistory=[...prior,{user:message,assistant:finalAnswer}].slice(-8);updateContext();}
      else{conversationHistory=[];updateContext();el('progress').textContent='Completed; answer exceeded history budget, context reset';}
    }
  }catch(err){assistant.append(node('p',err.name==='AbortError'?'Stopped by operator':err.message,'err'));el('progress').textContent='Interrupted';}
  finally{active=null;el('send').disabled=false;el('new').disabled=false;el('stop').disabled=true;scroll();try{await refreshRuns();await inspect(traceId);}catch(err){el('trace').textContent=err.message;}}
};
el('stop').onclick=()=>active?.abort();
el('inspect').onclick=async()=>{try{await refreshRuns();await inspect(el('runs').value||traceId);}catch(e){el('trace').textContent=e.message;}};
el('runs').onchange=()=>inspect(el('runs').value);
el('clear').onclick=async()=>{try{await api('/api/traces','DELETE');traceId=null;await refreshRuns(null);el('trace').replaceChildren(node('p','Completed traces cleared.','muted'));}catch(e){el('trace').textContent=e.message;}};
