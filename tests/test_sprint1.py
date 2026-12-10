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
