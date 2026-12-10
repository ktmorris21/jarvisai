import asyncio
import json
import httpx
import pytest
from harness.sprint1_provider import OpenAICompatibleProvider, ProviderError, MAX_TOOL_CALLS_PER_TURN

def frame(delta=None, finish=None):
    return 'data: '+json.dumps({'choices':[{'delta':delta or {},'finish_reason':finish}]})+'\n\n'

def tool_frames(count, bad_type=None):
    frames=[]
    for i in range(count):
        header={'index':i,'id':f'call-{i}','type':bad_type or 'function','function':{'name':'get_sensor_health'}}
        frames.append(frame({'tool_calls':[header]}))
        frames.append(frame({'tool_calls':[{'index':i,'function':{'arguments':'{"sensor":'}}]}))
        frames.append(frame({'tool_calls':[{'index':i,'function':{'arguments':'"camera"}'}}]}))
    return ''.join(frames)+frame(finish='tool_calls')+'data: [DONE]\n\n'

async def collect(body, events):
    async with httpx.AsyncClient(base_url='http://test.invalid/v1/',transport=httpx.MockTransport(lambda r:httpx.Response(200,text=body))) as client:
        async for event in OpenAICompatibleProvider(client).stream_chat({}):
            events.append(event)

@pytest.mark.parametrize('count',[4,5,MAX_TOOL_CALLS_PER_TURN])
def test_parallel_stream(count):
    events=[]
    asyncio.run(collect(tool_frames(count),events))
    calls=[e['call'] for e in events if e['type']=='tool_call']
    assert len(calls)==count
    assert all(c['id']==f'call-{i}' and c['arguments']=='{"sensor":"camera"}' for i,c in enumerate(calls))
    assert events[-1]=={'type':'done','finish_reason':'tool_calls'}

def test_excessive_stream_fails_before_dispatch():
    events=[]
    with pytest.raises(ProviderError,match='exceeds turn limit'):
        asyncio.run(collect(tool_frames(MAX_TOOL_CALLS_PER_TURN+1),events))
    assert not any(e['type']=='tool_call' for e in events)

def test_bad_type_fails_before_dispatch():
    events=[]
    with pytest.raises(ProviderError,match='Unsupported tool call type'):
        asyncio.run(collect(tool_frames(1,'unknown'),events))
    assert not any(e['type']=='tool_call' for e in events)
