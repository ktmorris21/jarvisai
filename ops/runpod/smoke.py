import base64, json, time, struct, zlib, requests
from pathlib import Path
base='http://127.0.0.1:18081/v1'
key=Path('local-api-key').read_text().strip()
headers={'Authorization':'Bearer '+key}
for _ in range(180):
    try:
        r=requests.get(base+'/models',headers=headers,timeout=3)
        if r.ok: break
    except requests.RequestException: pass
    time.sleep(3)
else: raise RuntimeError('Readiness deadline exceeded')
model=r.json()['data'][0]['id']
print('READY',model,flush=True)
assert requests.get(base+'/models',timeout=10).status_code in (401,403)
print('AUTH PASS',flush=True)
def chat(messages,**kw):
    t=time.monotonic()
    r=requests.post(base+'/chat/completions',headers=headers,json={'model':model,'messages':messages,'max_tokens':512,'temperature':0,'reasoning_effort':'low',**kw},timeout=180)
    r.raise_for_status()
    j=r.json()
    c=j['choices'][0]
    print('RESPONSE',round(time.monotonic()-t,2),'s',c['finish_reason'],'usage',j.get('usage'),flush=True)
    return c['message']
r=requests.post(base+'/chat/completions',headers=headers,json={'model':model,'messages':[{'role':'user','content':'Reply with exactly CLOUD_READY'}],'max_tokens':128,'temperature':0,'reasoning_effort':'low','stream':True},stream=True,timeout=180)
r.raise_for_status()
out=[]; done=False; start=time.monotonic()
for line in r.iter_lines(chunk_size=1):
    if not line.startswith(b'data: '): continue
    if line[6:]==b'[DONE]': done=True; break
    j=json.loads(line[6:]); choices=j.get('choices',[])
    if choices: out.append(choices[0].get('delta',{}).get('content') or '')
assert done and 'CLOUD_READY' in ''.join(out), repr(''.join(out)[:128])
print('STREAM PASS',round(time.monotonic()-start,2),'s',flush=True)
tool={'type':'function','function':{'name':'get_sensor_health','description':'Get current camera health.','parameters':{'type':'object','properties':{},'additionalProperties':False}}}
msgs=[{'role':'user','content':'Use get_sensor_health to check the camera. Then report its status.'}]
m=chat(msgs,tools=[tool]); calls=m.get('tool_calls') or []
assert calls and calls[0]['function']['name']=='get_sensor_health'
print('NATIVE TOOL PASS',flush=True)
msgs.append({'role':'assistant','content':m.get('content'),'tool_calls':calls})
for c in calls: msgs.append({'role':'tool','tool_call_id':c['id'],'content':'{"camera":"timeout","reason":"SENSOR_TIMEOUT"}'})
m=chat(msgs,tools=[tool])
assert 'timeout' in (m.get('content') or '').lower()
print('TOOL HISTORY PASS',flush=True)
def chunk(t,d): return struct.pack('>I',len(d))+t+d+struct.pack('>I',zlib.crc32(t+d)&0xffffffff)
w=h=128
raw=(b'\x00'+b'\xff\x00\x00'*w)*h
png=b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',w,h,8,2,0,0,0))+chunk(b'IDAT',zlib.compress(raw))+chunk(b'IEND',b'')
m=chat([{'role':'user','content':[{'type':'text','text':'What color is this image? Answer with one color.'},{'type':'image_url','image_url':{'url':'data:image/png;base64,'+base64.b64encode(png).decode()}}]}])
assert 'red' in (m.get('content') or '').lower()
print('VISION PASS',flush=True)
