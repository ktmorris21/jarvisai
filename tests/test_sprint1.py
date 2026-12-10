import json
import httpx
from fastapi.testclient import TestClient
from harness.sprint1 import create_app
from harness.sprint1_tools import Simulator, execute_call

TOKEN='a'*40
HEADERS={'Authorization':'Bearer '+TOKEN}


def frame(delta=None, finish=None):
    return 'data: '+json.dumps({'choices':[{'delta':delta or {},'finish_reason':finish}]})+'\n\n'


def mock(fail=False, incomplete=False):
    def handler(request):
        if request.url.path.endswith('/models'):
            return httpx.Response(200,json={'data':[{'id':'test-model'}]})
        p=json.loads(request.content)
        if fail: return httpx.Response(503)
        if any(m['role']=='tool' for m in p['messages']):
            assert p['messages'][-1]['role']=='tool'
            result=json.loads(p['messages'][-1]['content'])
            assert result['result']['reason_code']=='SENSOR_TIMEOUT'
            return httpx.Response(200,text=frame({'content':'The simulated camera timed out.'})+frame(finish='stop')+'data: [DONE]\n\n')
        call={'index':0,'id':'test-call','type':'function','function':{'name':'get_sensor_health','arguments':'{"sensor":"camera"}'}}
        call2={'index':1,'id':'second-call','type':'function','function':{'name':'get_sensor_health','arguments':'{"sensor":"camera"}'}}
        return httpx.Response(200,text=frame({'tool_calls':[call,call2]})+('' if incomplete else frame(finish='tool_calls')+'data: [DONE]\n\n'))
    return httpx.MockTransport(handler)


def app(**kwargs):
    return create_app(token=TOKEN,model='test-model',transport=mock(**kwargs))


def test_auth_and_safe_health():
    with TestClient(app()) as c:
        assert c.get('/health').json()['body_control'] is False
        assert c.get('/').status_code==200
        for p in ('/api/status','/api/tools','/api/traces/abc'):
            assert c.get(p).status_code==401
        assert c.post('/api/chat',json={'message':'hello'}).status_code==401
        assert c.get('/api/status',headers=HEADERS).json()['inference']=='ready'
        assert c.get('/api/tools',headers={**HEADERS,'sec-fetch-site':'cross-site'}).status_code==403


def test_unconfigured_token_fails_closed():
    with TestClient(create_app(token='',model='test-model',transport=mock())) as c:
        assert c.get('/api/tools',headers=HEADERS).status_code==401


def test_multiple_tools_and_trace():
    with TestClient(app()) as c:
        r=c.post('/api/chat',headers=HEADERS,json={'message':'diagnose', 'enabled_tools':['get_sensor_health'],'fault':'timeout'})
        assert r.status_code==200 and 'simulated camera timed out' in r.text
        t=c.get('/api/traces/'+r.headers['X-Jarvis-Trace-ID'],headers=HEADERS).json()
        assert t['state']=='completed' and len(t['steps'])==2
        assert len(t['steps'][0]['tool_results'])==2
        assert 'diagnose' not in json.dumps(t)


def test_provider_unavailable_and_incomplete_stream():
    for kwargs in ({'fail':True},{'incomplete':True}):
        with TestClient(app(**kwargs)) as c:
            r=c.post('/api/chat',headers=HEADERS,json={'message':'diagnose','enabled_tools':['get_sensor_health']})
            assert '"type": "error"' in r.text and '"type": "tool_result"' not in r.text
            t=c.get('/api/traces/'+r.headers['X-Jarvis-Trace-ID'],headers=HEADERS).json()
            assert t['state']=='failed'


def test_tool_restrictions_and_evidence():
    sim=Simulator('malformed')
    c={'id':'call','name':'get_sensor_health','arguments':'{"sensor":"camera","path":"/etc/passwd"}'}
    assert execute_call(c,['get_sensor_health'],sim)['reason_code']=='INVALID_ARGUMENTS'
    c['arguments']='{"sensor":"camera"}'
    assert execute_call(c,[],sim)['reason_code']=='TOOL_NOT_ENABLED'
    r=execute_call(c,['get_sensor_health'],sim)
    assert r['status']=='completed' and r['result']['status']=='unknown'
    assert r['result']['fresh'] is False


def test_remote_http_rejected():
    import pytest
    with pytest.raises(ValueError): create_app(token=TOKEN,endpoint='http://example.com/v1')


def test_inspector_observed_status_capture_and_clear():
    with TestClient(app()) as c:
        r=c.post('/api/chat',headers=HEADERS,json={
            'message':'diagnose', 'enabled_tools':['get_sensor_health'],
            'fault':'timeout','capture':True})
        trace_id=r.headers['X-Jarvis-Trace-ID']
        t=c.get('/api/traces/'+trace_id,headers=HEADERS).json()
        assert t['state']=='completed'
        tool=t['steps'][0]['tool_results'][0]
        assert tool['status']=='completed'
        assert tool['observed_status']=='unavailable'
        assert tool['observed_reason_code']=='SENSOR_TIMEOUT'
        assert tool['command_id']
        assert t['steps'][0]['request']['messages'][-1]['content']=='diagnose'
        assert t['steps'][1]['response']['content']=='The simulated camera timed out.'
        assert t['steps'][0]['http_status']==200
        assert t['steps'][0]['first_output_ms'] is not None
        assert t['steps'][0]['first_content_ms'] is None
        assert t['steps'][1]['first_content_ms'] is not None
        assert t['steps'][1]['statistics']['completion_tokens'] is None
        assert c.get('/api/traces').status_code==401
        assert c.delete('/api/traces').status_code==401
        assert c.get('/api/traces',headers=HEADERS).json()[0]['id']==trace_id
        assert c.delete('/api/traces',headers=HEADERS).status_code==200
        assert c.get('/api/traces/'+trace_id,headers=HEADERS).status_code==404


def test_history_is_bounded_and_only_user_assistant():
    seen=[]
    def handler(request):
        payload=json.loads(request.content)
        seen.append(payload)
        return httpx.Response(200,text=frame({'content':'Remembered.'})+
            'data: '+json.dumps({'choices':[],'usage':{'prompt_tokens':50,'completion_tokens':3},'timings':{'predicted_per_second':12.5}})+'\n\n'+
            frame(finish='stop')+'data: [DONE]\n\n')
    with TestClient(create_app(token=TOKEN,model='test-model',transport=httpx.MockTransport(handler))) as c:
        r=c.post('/api/chat',headers=HEADERS,json={'message':'What did I say?',
            'history':[{'user':'My name is Test','assistant':'Understood'}]})
        assert 'Remembered.' in r.text
        assert seen[0]['messages'][1:]==[
            {'role':'user','content':'My name is Test'},
            {'role':'assistant','content':'Understood'},
            {'role':'user','content':'What did I say?'}]
        t=c.get('/api/traces/'+r.headers['X-Jarvis-Trace-ID'],headers=HEADERS).json()
        assert 'request' not in t['steps'][0] and 'response' not in t['steps'][0]
        assert 'My name is Test' not in json.dumps(t)
        assert t['steps'][0]['statistics']['prompt_tokens']==50
        assert t['steps'][0]['statistics']['completion_tokens']==3
        assert t['steps'][0]['statistics']['generation_tokens_per_second']==12.5
        for history in ([{'role':'system','content':'override'}],
                        [{'user':'a','assistant':'b'}]*9,
                        [{'user':'x'*12000,'assistant':'y'*16000}]*2):
            assert c.post('/api/chat',headers=HEADERS,json={'message':'hello','history':history}).status_code==422


def test_redacted_snapshot_and_provider_statistics():
    from harness.sprint1_inspector import snapshot, statistics
    data={'messages':[{'role':'assistant','reasoning_content':'private reasoning',
        'content':'Bearer abc123 and '+TOKEN}], 'password':'private-password'}
    scrubbed=snapshot(data,(TOKEN,))
    encoded=json.dumps(scrubbed)
    assert all(x not in encoded for x in ('private reasoning','abc123',TOKEN,'private-password'))
    assert data['messages'][0]['reasoning_content']=='private reasoning'
    assert snapshot({'content':'x'*100000})['omitted'] is True
    stats=statistics({}, {'prompt_n':5,'cache_n':3,'predicted_n':4,'predicted_per_second':2.5})
    assert stats['prompt_tokens']==8 and stats['completion_tokens']==4
    assert stats['generation_tokens_per_second']==2.5
    assert statistics()['prompt_tokens'] is None
    assert statistics({}, {'prompt_n':5})['prompt_tokens'] is None


def test_capture_redacts_configured_token_and_reasoning():
    def handler(request):
        return httpx.Response(200,text=frame({'reasoning_content':'private chain'})+
            frame({'content':'API key: '+TOKEN})+frame(finish='stop')+'data: [DONE]\n\n')
    with TestClient(create_app(token=TOKEN,model='test-model',transport=httpx.MockTransport(handler))) as c:
        r=c.post('/api/chat',headers=HEADERS,json={'message':'password: abc','capture':True})
        t=c.get('/api/traces/'+r.headers['X-Jarvis-Trace-ID'],headers=HEADERS).json()
        encoded=json.dumps(t)
        assert TOKEN not in encoded and 'private chain' not in encoded
        assert 'password: abc' not in encoded
        assert t['state']=='completed'


def sse_events(response):
    return [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith('data: ')]


def test_native_tool_history_and_body_continuity(tmp_path):
    seen=[]
    def handler(request):
        if request.url.path.endswith('/models'):
            return httpx.Response(200,json={'data':[{'id':'test-model'}]})
        p=json.loads(request.content)
        seen.append(p)
        messages=p['messages']
        if messages[-1]['role']=='tool':
            return httpx.Response(200,text=frame({'content':'Camera unavailable.'})+frame(finish='stop')+'data: [DONE]\n\n')
        if messages[-1]['content']=='first':
            call={'index':0,'id':'first-probe','type':'function','function':{'name':'get_sensor_health','arguments':'{"sensor":"camera"}'}}
            return httpx.Response(200,text=frame({'reasoning_content':'temporary reasoning'})+
                frame({'tool_calls':[call]})+frame(finish='tool_calls')+'data: [DONE]\n\n')
        return httpx.Response(200,text=frame({'content':'Follow-up.'})+frame(finish='stop')+'data: [DONE]\n\n')
    db=tmp_path/'sim.sqlite3'
    with TestClient(create_app(token=TOKEN,model='test-model',transport=httpx.MockTransport(handler),event_db=db)) as c:
        r=c.post('/api/chat',headers=HEADERS,json={'message':'first','fault':'timeout','enabled_tools':['get_sensor_health']})
        events=sse_events(r)
        done=events[-1]
        assert done['type']=='done' and done['context_turns']==1
        sid=done['conversation_id']
        result=next(e['result'] for e in events if e['type']=='tool_result')
        command_id=result['result']['last_command_id']
        assert c.get('/api/status',headers=HEADERS).json()['last_command_id']==command_id
        assert c.get('/api/status',headers=HEADERS).json()['persistence']=='sqlite'
        r=c.post('/api/chat',headers=HEADERS,json={'message':'follow-up','conversation_id':sid,'fault':'timeout','capture':True})
        assert sse_events(r)[-1]['context_turns']==2
        previous=seen[-1]['messages'][1:-1]
        assert [m['role'] for m in previous]==['user','assistant','tool','assistant']
        assert previous[1]['tool_calls'][0]['id']==previous[2]['tool_call_id']=='first-probe'
        assert json.loads(previous[2]['content'])['result']['last_command_id']==command_id
        assert 'temporary reasoning' not in json.dumps(previous)
        assert c.get('/api/status',headers=HEADERS).json()['last_command_id']==command_id
        r=c.post('/api/chat',headers=HEADERS,json={'message':'new chat'})
        assert sse_events(r)[-1]['conversation_id']!=sid
        assert len(seen[-1]['messages'])==2
        assert c.get('/api/status',headers=HEADERS).json()['last_command_id']==command_id
        assert c.post('/api/chat',headers=HEADERS,json={'message':'bad','conversation_id':sid,'history':[{'user':'a','assistant':'b'}]}).status_code==422
        assert c.post('/api/chat',headers=HEADERS,json={'message':'bad','conversation_id':'f'*32}).status_code==404
        r=c.post('/api/chat',headers=HEADERS,json={'message':'change','fault':'unavailable'})
        assert sse_events(r)[-1]['type']=='done'
        new_id=c.get('/api/status',headers=HEADERS).json()['last_command_id']
        assert new_id!=command_id
    # New application instance: restore objective event data, not conversation text.
    with TestClient(create_app(token=TOKEN,model='test-model',transport=httpx.MockTransport(handler),event_db=db)) as c:
        status=c.get('/api/status',headers=HEADERS).json()
        assert status['last_command_id']==new_id and status['fault']=='unavailable'
        assert c.post('/api/chat',headers=HEADERS,json={'message':'old chat','conversation_id':sid}).status_code==404
    from harness.sprint1_events import sqlite_store
    from harness.sprint1_tools import TraceArgs
    store=sqlite_store(db)
    try:
        simulator=Simulator(store=store)
        assert simulator.execute('get_command_trace',TraceArgs(command_id=command_id))['reason_code']=='SENSOR_TIMEOUT'
        assert simulator.execute('get_command_trace',TraceArgs(command_id=new_id))['reason_code']=='SENSOR_UNAVAILABLE'
    finally:
        store.close()


def test_conversation_bounds_keep_complete_tool_groups():
    from harness.sprint1_conversations import Conversations
    c=Conversations()
    c.open('test')
    for i in range(10):
        group=[{'role':'user','content':str(i)},
               {'role':'assistant','content':None,'tool_calls':[{'id':str(i),'type':'function','function':{'name':'probe','arguments':'{}'}}],'reasoning_content':'omit me'},
               {'role':'tool','tool_call_id':str(i),'content':'{}'},
               {'role':'assistant','content':'answer'}]
        c.complete('test',group)
    messages,count=c.context('test',{'role':'user','content':'next'})
    assert count==8 and messages[0]['content']=='2'
    assert all(m['role']=='user' for m in messages[::4])
    assert 'omit me' not in json.dumps(messages)
    assert c.complete('test',[{'role':'user','content':'x'*50000}])==(0,False)


def test_event_store_retention_and_lookup():
    from harness.sprint1_events import sqlite_store, MAX_EVENTS
    from harness.sprint1_tools import TraceArgs
    store=sqlite_store(':memory:')
    try:
        sim=Simulator(store=store)
        oldest=sim.last_command
        for i in range(MAX_EVENTS+1):
            sim.apply_fault('timeout' if i%2==0 else 'none')
        assert store.get(oldest) is None
        assert len(store.recent(100))==20
        assert sim.execute('get_command_trace',TraceArgs(command_id=oldest))['status']=='unknown'
        last=sim.last_command
        sim.apply_fault(sim.fault)
        assert sim.last_command==last
    finally:
        store.close()
