"""Opt-in Sprint 1 development app. Existing Railway entry point unchanged."""
import asyncio
import hmac
import json
import os
from collections import OrderedDict
from contextlib import asynccontextmanager
from pathlib import Path
from time import perf_counter
from urllib.parse import urlsplit
from uuid import uuid4
import httpx
from fastapi import FastAPI, HTTPException, Request, Depends
from fastapi.responses import HTMLResponse, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field
from typing import Literal
from .sprint1_provider import OpenAICompatibleProvider, ProviderError
from .sprint1_tools import REGISTRY, Simulator, execute_call, now
from .sprint1_inspector import snapshot, statistics, evidence_summary
from .sprint1_events import sqlite_store, postgres_store
from .sprint1_conversations import Conversations, encoded_size

ROOT = Path(__file__).resolve().parent


class PreviousTurn(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    user: str = Field(min_length=1,max_length=12000)
    assistant: str = Field(min_length=1,max_length=16000)


class Turn(BaseModel):
    model_config = ConfigDict(extra='forbid')
    message: str = Field(min_length=1,max_length=12000)
    conversation_id: str | None = Field(default=None,pattern=r'^[a-f0-9]{32} = Field(default_factory=list,max_length=8)
    capture: bool = False
    enabled_tools: list[str] = Field(default_factory=list,max_length=5)
    fault: Literal['none','timeout','unavailable','malformed'] | None = None


def create_app(token=None, endpoint=None, model=None, transport=None, event_db=None, database_url=None):
    token = token if token is not None else os.getenv('JARVIS_OPERATOR_TOKEN','')
    endpoint = endpoint or os.getenv('JARVIS_INFERENCE_BASE_URL','http://127.0.0.1:8081/v1')
    model = model or os.getenv('JARVIS_MODEL','')
    key = os.getenv('JARVIS_INFERENCE_API_KEY','')
    url = urlsplit(endpoint)
    if (not url.hostname or url.scheme not in ('http','https') or url.username is not None or url.password is not None
            or url.query or url.fragment or not url.path.rstrip('/').endswith('/v1')
            or (url.scheme == 'http' and url.hostname not in ('localhost','127.0.0.1','::1'))):
        raise ValueError('Invalid inference endpoint; HTTPS required except loopback')
    identity = (ROOT/'sprint1_identity.txt').read_text()
    operations = (ROOT/'sprint1_operations.txt').read_text()
    if event_db is None:
        event_db = ':memory:' if transport is not None else os.getenv('JARVIS_SIM_EVENT_DB', str(Path(os.getenv('XDG_DATA_HOME',str(Path.home()/'.local/share'))) / 'jarvisai/simulator-v1.sqlite3'))
    if database_url is None and transport is None:
        database_url = os.getenv('JARVIS_SIM_DATABASE_URL')
    conversations = Conversations()
    traces = OrderedDict()
    expiry = {}
    def prune():
        for trace_id, deadline in list(expiry.items()):
            if perf_counter() >= deadline:
                traces.pop(trace_id, None)
                expiry.pop(trace_id, None)
    gate = asyncio.Lock()

    @asynccontextmanager
    async def lifespan(app):
        store = postgres_store(database_url) if database_url else sqlite_store(event_db)
        try:
            app.state.simulator = Simulator(store=store)
            app.state.store_backend = store.backend
            async with httpx.AsyncClient(base_url=endpoint.rstrip('/')+'/',
                    headers={'Authorization':f'Bearer {key}'} if key else {},
                    timeout=httpx.Timeout(30,connect=5),follow_redirects=False,transport=transport) as client:
                app.state.provider = OpenAICompatibleProvider(client)
                yield
        finally:
            store.close()

    app = FastAPI(docs_url=None,redoc_url=None,openapi_url=None,lifespan=lifespan)

    @app.middleware('http')
    async def security(request, call_next):
        response = await call_next(request)
        response.headers['Cache-Control'] = 'no-store'
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['Referrer-Policy'] = 'no-referrer'
        response.headers['Content-Security-Policy'] = "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'"
        return response

    def auth(request: Request):
        supplied = request.headers.get('authorization','')
        if not token or len(token) < 32 or not hmac.compare_digest(supplied.encode(),('Bearer '+token).encode()):
            raise HTTPException(401,'Operator authentication required')
        if request.headers.get('sec-fetch-site') == 'cross-site':
            raise HTTPException(403,'Cross-site request rejected')

    @app.get('/health')
    def health():
        return {'status':'ok','service':'jarvis-ai','phase':'sprint-1-development','body_control':False,'database':hasattr(app.state,'store_backend')}

    @app.get('/',response_class=HTMLResponse)
    def console():
        return (ROOT/'sprint1_console.html').read_text()

    @app.get('/console.js')
    def javascript():
        from fastapi.responses import Response
        return Response((ROOT/'sprint1_console.js').read_text(),media_type='application/javascript')

    @app.get('/console.css')
    def stylesheet():
        from fastapi.responses import Response
        return Response((ROOT/'sprint1_console.css').read_text(),media_type='text/css')

    @app.get('/api/status',dependencies=[Depends(auth)])
    async def status():
        try:
            async with asyncio.timeout(6):
                models = await app.state.provider.list_models()
            readiness = 'ready' if model and model in models else 'configured_model_not_listed'
        except (ProviderError,TimeoutError):
            readiness = 'unavailable'
        prune()
        return {'inference':readiness,'model':model or None,'simulator':True,'armed':False,
                'trace_count':len(traces),'persistence':app.state.store_backend,
                'fault':app.state.simulator.fault,'last_command_id':app.state.simulator.last_command,
                'conversation_persistence':'bounded server memory'}

    @app.get('/api/tools',dependencies=[Depends(auth)])
    def tools():
        return [v.definition(k) for k,v in REGISTRY.items()]

    @app.get('/api/traces',dependencies=[Depends(auth)])
    async def trace_list():
        prune()
        return [{k:t.get(k) for k in ('id','started_at','state','duration_ms','capture')} for t in reversed(list(traces.values()))]

    @app.delete('/api/traces',dependencies=[Depends(auth)])
    async def clear_traces():
        for trace_id in list(traces):
            if traces[trace_id]['state'] != 'running':
                del traces[trace_id]
                expiry.pop(trace_id,None)
        return {'status':'completed'}

    @app.get('/api/traces/{trace_id}',dependencies=[Depends(auth)])
    async def trace(trace_id:str):
        prune()
        if trace_id not in traces:
            raise HTTPException(404,'Trace not retained')
        return traces[trace_id]

    @app.post('/api/chat',dependencies=[Depends(auth)])
    async def chat(turn:Turn):
        if not model:
            raise HTTPException(503,'No operator-configured model')
        if set(turn.enabled_tools)-REGISTRY.keys():
            raise HTTPException(422,'Unknown tool')
        if gate.locked():
            raise HTTPException(429,'One active run allowed')
        if len(turn.message.encode()) + sum(len(h.user.encode())+len(h.assistant.encode()) for h in turn.history) > 48000:
            raise HTTPException(422,'Conversation exceeds 48 KB input budget; start a new chat')
        if turn.conversation_id and turn.history:
            raise HTTPException(422,'Server conversation cannot accept client history')
        if turn.conversation_id and not conversations.exists(turn.conversation_id):
            raise HTTPException(404,'Conversation expired or not found; start a new chat')
        conversation_id = turn.conversation_id or uuid4().hex
        legacy = [[{'role':'user','content':h.user},{'role':'assistant','content':h.assistant}] for h in turn.history]
        user_message = {'role':'user','content':turn.message}
        # Content snapshots require explicit per-turn opt-in; no raw reasoning or headers.
        trace_id = uuid4().hex
        async def run():
            if gate.locked():
                yield 'data: '+json.dumps({'type':'error','text':'One active run allowed'})+'\n\n'
                return
            async with gate:
                prune()
                while len(traces)>=20:
                    old_id, _ = traces.popitem(last=False)
                    expiry.pop(old_id,None)
                if turn.conversation_id and not conversations.exists(conversation_id):
                    yield 'data: '+json.dumps({'type':'error','text':'Conversation expired; start a new chat'})+'\n\n'
                    return
                conversations.open(conversation_id,legacy)
                previous, previous_count = conversations.context(conversation_id,user_message)
                sim = app.state.simulator
                t = {'id':trace_id,'started_at':now(),'state':'running','steps':[],'model':model,'capture':turn.capture,'retention_minutes':30,'fault':sim.fault,'conversation_id':conversation_id,'context_turns':previous_count}
                traces[trace_id]=t
                start=perf_counter()
                messages=[{'role':'system','content':identity+'\n'+operations},*previous,user_message]
                turn_start = len(messages)-1
                seen=set()
                previous_ids={c['id'] for m in previous for c in m.get('tool_calls',[])}
                def event(data):
                    return 'data: '+json.dumps({'trace_id':trace_id,**data},ensure_ascii=True)+'\n\n'
                try:
                    async with asyncio.timeout(120):
                        if turn.fault is not None:
                            try:
                                sim.apply_fault(turn.fault)
                            except Exception:
                                raise ProviderError('Simulator event store unavailable; fixture unchanged') from None
                        t['fault']=sim.fault
                        for index in range(1,6):
                            step={'step':index,'started_at':now(),'tool_results':[]}
                            t['steps'].append(step)
                            clock=perf_counter()
                            step.update(first_output_ms=None,first_content_ms=None,usage={},timings={})
                            yield event({'type':'step','index':index})
                            payload={'model':model,'messages':messages,'stream':True,'n':1,
                                     'temperature':0.7,'max_tokens':2048}
                            if turn.enabled_tools:
                                payload.update(tools=[REGISTRY[n].definition(n) for n in sorted(set(turn.enabled_tools))],tool_choice='auto')
                            if encoded_size(payload) > 192000:
                                raise ProviderError('Inference request exceeds byte limit')
                            if turn.capture:
                                step['request']=snapshot(payload,(token,key))
                            calls=[]; content=''; reasoning=''; done=None
                            stream=app.state.provider.stream_chat(payload)
                            try:
                                async for e in stream:
                                    if e['type'] in ('output_started','reasoning','content','tool_call') and step['first_output_ms'] is None:
                                        step['first_output_ms']=round((perf_counter()-clock)*1000,2)
                                    if e['type']=='reasoning':
                                        reasoning+=e['text']
                                    elif e['type']=='content':
                                        if step['first_content_ms'] is None:
                                            step['first_content_ms']=round((perf_counter()-clock)*1000,2)
                                        content+=e['text']
                                        yield event(e)
                                    elif e['type']=='tool_call':
                                        calls.append(e['call'])
                                    elif e['type']=='usage':
                                        step['usage'].update(e['usage'])
                                    elif e['type']=='timings':
                                        step['timings'].update(e['timings'])
                                    elif e['type']=='http_status':
                                        step['http_status']=e['status']
                                    elif e['type']=='done':
                                        done=e['finish_reason']
                                    if len(content)+len(reasoning)>65536:
                                        raise ProviderError('Output limit reached')
                            finally:
                                await stream.aclose()
                                step['duration_ms']=round((perf_counter()-clock)*1000,2)
                                step['statistics']=statistics(step['usage'],step['timings'])
                                if turn.capture:
                                    step['response']=snapshot({'content':content,'tool_calls':calls,'finish_reason':done},(token,key))
                            if done is None:
                                raise ProviderError('Inference did not complete')
                            step['finish_reason']=done
                            if not calls:
                                if done!='stop':
                                    raise ProviderError('Inference ended without a normal stop')
                                messages.append({'role':'assistant','content':content})
                                retained_count, retained = conversations.complete(conversation_id,messages[turn_start:])
                                t['state']='completed'
                                yield event({'type':'done','answer':content,'conversation_id':conversation_id,'context_turns':retained_count,'history_retained':retained})
                                return
                            if index==5 or len(seen)+len(calls)>12 or any(c['id'] in seen or c['id'] in previous_ids for c in calls):
                                raise ProviderError('Tool execution bound or repeated call ID')
                            seen.update(c['id'] for c in calls)
                            assistant={'role':'assistant','content':content or None,'tool_calls':[{'id':c['id'],'type':'function','function':{'name':c['name'],'arguments':c['arguments']}} for c in calls]}
                            if reasoning:
                                assistant['reasoning_content']=reasoning
                            messages.append(assistant)
                            for call in calls:
                                await asyncio.sleep(0)
                                result=execute_call(call,turn.enabled_tools,sim)
                                entry=evidence_summary(result,REGISTRY)
                                if turn.capture:
                                    entry['detail']=snapshot(result,(token,key))
                                step['tool_results'].append(entry)
                                messages.append({'role':'tool','tool_call_id':call['id'],'content':json.dumps(result)})
                                yield event({'type':'tool_result','result':result,'call':call})
                        raise ProviderError('Agent step limit reached')
                except (ProviderError,TimeoutError) as exc:
                    t['state']='failed'; t['error']=str(exc) if isinstance(exc,ProviderError) else 'Run timed out'
                    yield event({'type':'error','text':t['error']})
                finally:
                    if t['state']=='running': t['state']='interrupted'
                    t['duration_ms']=round((perf_counter()-start)*1000,2)
                    if trace_id in traces:
                        expiry[trace_id]=perf_counter()+30*60
        return StreamingResponse(run(),media_type='text/event-stream',headers={'X-Jarvis-Trace-ID':trace_id,'X-Jarvis-Conversation-ID':conversation_id,'X-Accel-Buffering':'no'})
    return app


app=create_app()
)
    history: list[PreviousTurn] = Field(default_factory=list,max_length=8)
    capture: bool = False
    enabled_tools: list[str] = Field(default_factory=list,max_length=5)
    fault: Literal['none','timeout','unavailable','malformed'] = 'none'


def create_app(token=None, endpoint=None, model=None, transport=None):
    token = token if token is not None else os.getenv('JARVIS_OPERATOR_TOKEN','')
    endpoint = endpoint or os.getenv('JARVIS_INFERENCE_BASE_URL','http://127.0.0.1:8081/v1')
    model = model or os.getenv('JARVIS_MODEL','')
    key = os.getenv('JARVIS_INFERENCE_API_KEY','')
    url = urlsplit(endpoint)
    if (not url.hostname or url.scheme not in ('http','https') or url.username is not None or url.password is not None
            or url.query or url.fragment or not url.path.rstrip('/').endswith('/v1')
            or (url.scheme == 'http' and url.hostname not in ('localhost','127.0.0.1','::1'))):
        raise ValueError('Invalid inference endpoint; HTTPS required except loopback')
    identity = (ROOT/'sprint1_identity.txt').read_text()
    operations = (ROOT/'sprint1_operations.txt').read_text()
    traces = OrderedDict()
    expiry = {}
    def prune():
        for trace_id, deadline in list(expiry.items()):
            if perf_counter() >= deadline:
                traces.pop(trace_id, None)
                expiry.pop(trace_id, None)
    gate = asyncio.Lock()

    @asynccontextmanager
    async def lifespan(app):
        async with httpx.AsyncClient(base_url=endpoint.rstrip('/')+'/',
                headers={'Authorization':f'Bearer {key}'} if key else {},
                timeout=httpx.Timeout(30,connect=5),follow_redirects=False,transport=transport) as client:
            app.state.provider = OpenAICompatibleProvider(client)
            yield

    app = FastAPI(docs_url=None,redoc_url=None,openapi_url=None,lifespan=lifespan)

    @app.middleware('http')
    async def security(request, call_next):
        response = await call_next(request)
        response.headers['Cache-Control'] = 'no-store'
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['Referrer-Policy'] = 'no-referrer'
        response.headers['Content-Security-Policy'] = "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'"
        return response

    def auth(request: Request):
        supplied = request.headers.get('authorization','')
        if not token or len(token) < 32 or not hmac.compare_digest(supplied.encode(),('Bearer '+token).encode()):
            raise HTTPException(401,'Operator authentication required')
        if request.headers.get('sec-fetch-site') == 'cross-site':
            raise HTTPException(403,'Cross-site request rejected')

    @app.get('/health')
    def health():
        return {'status':'ok','service':'jarvis-ai','phase':'sprint-1-development','body_control':False,'database':False}

    @app.get('/',response_class=HTMLResponse)
    def console():
        return (ROOT/'sprint1_console.html').read_text()

    @app.get('/console.js')
    def javascript():
        from fastapi.responses import Response
        return Response((ROOT/'sprint1_console.js').read_text(),media_type='application/javascript')

    @app.get('/console.css')
    def stylesheet():
        from fastapi.responses import Response
        return Response((ROOT/'sprint1_console.css').read_text(),media_type='text/css')

    @app.get('/api/status',dependencies=[Depends(auth)])
    async def status():
        try:
            async with asyncio.timeout(6):
                models = await app.state.provider.list_models()
            readiness = 'ready' if model and model in models else 'configured_model_not_listed'
        except (ProviderError,TimeoutError):
            readiness = 'unavailable'
        prune()
        return {'inference':readiness,'model':model or None,'simulator':True,'armed':False,
                'trace_count':len(traces),'persistence':'in-memory only'}

    @app.get('/api/tools',dependencies=[Depends(auth)])
    def tools():
        return [v.definition(k) for k,v in REGISTRY.items()]

    @app.get('/api/traces',dependencies=[Depends(auth)])
    async def trace_list():
        prune()
        return [{k:t.get(k) for k in ('id','started_at','state','duration_ms','capture')} for t in reversed(list(traces.values()))]

    @app.delete('/api/traces',dependencies=[Depends(auth)])
    async def clear_traces():
        for trace_id in list(traces):
            if traces[trace_id]['state'] != 'running':
                del traces[trace_id]
                expiry.pop(trace_id,None)
        return {'status':'completed'}

    @app.get('/api/traces/{trace_id}',dependencies=[Depends(auth)])
    async def trace(trace_id:str):
        prune()
        if trace_id not in traces:
            raise HTTPException(404,'Trace not retained')
        return traces[trace_id]

    @app.post('/api/chat',dependencies=[Depends(auth)])
    async def chat(turn:Turn):
        if not model:
            raise HTTPException(503,'No operator-configured model')
        if set(turn.enabled_tools)-REGISTRY.keys():
            raise HTTPException(422,'Unknown tool')
        if gate.locked():
            raise HTTPException(429,'One active run allowed')
        if len(turn.message.encode()) + sum(len(h.user.encode())+len(h.assistant.encode()) for h in turn.history) > 48000:
            raise HTTPException(422,'Conversation exceeds 48 KB input budget; start a new chat')
        # Content snapshots require explicit per-turn opt-in; no raw reasoning or headers.
        trace_id = uuid4().hex
        async def run():
            if gate.locked():
                yield 'data: '+json.dumps({'type':'error','text':'One active run allowed'})+'\n\n'
                return
            async with gate:
                prune()
                while len(traces)>=20:
                    old_id, _ = traces.popitem(last=False)
                    expiry.pop(old_id,None)
                t = {'id':trace_id,'started_at':now(),'state':'running','steps':[],'model':model,'capture':turn.capture,'retention_minutes':30,'fault':turn.fault}
                traces[trace_id]=t
                start=perf_counter()
                sim=Simulator(turn.fault)
                messages=[{'role':'system','content':identity+'\n'+operations}]
                for h in turn.history:
                    messages.extend([{'role':'user','content':h.user},{'role':'assistant','content':h.assistant}])
                messages.append({'role':'user','content':turn.message})
                seen=set()
                def event(data):
                    return 'data: '+json.dumps({'trace_id':trace_id,**data},ensure_ascii=True)+'\n\n'
                try:
                    async with asyncio.timeout(120):
                        for index in range(1,6):
                            step={'step':index,'started_at':now(),'tool_results':[]}
                            t['steps'].append(step)
                            clock=perf_counter()
                            step.update(first_output_ms=None,first_content_ms=None,usage={},timings={})
                            yield event({'type':'step','index':index})
                            payload={'model':model,'messages':messages,'stream':True,'n':1,
                                     'temperature':0.7,'max_tokens':2048}
                            if turn.enabled_tools:
                                payload.update(tools=[REGISTRY[n].definition(n) for n in sorted(set(turn.enabled_tools))],tool_choice='auto')
                            if turn.capture:
                                step['request']=snapshot(payload,(token,key))
                            calls=[]; content=''; reasoning=''; done=None
                            stream=app.state.provider.stream_chat(payload)
                            try:
                                async for e in stream:
                                    if e['type'] in ('output_started','reasoning','content','tool_call') and step['first_output_ms'] is None:
                                        step['first_output_ms']=round((perf_counter()-clock)*1000,2)
                                    if e['type']=='reasoning':
                                        reasoning+=e['text']
                                    elif e['type']=='content':
                                        if step['first_content_ms'] is None:
                                            step['first_content_ms']=round((perf_counter()-clock)*1000,2)
                                        content+=e['text']
                                        yield event(e)
                                    elif e['type']=='tool_call':
                                        calls.append(e['call'])
                                    elif e['type']=='usage':
                                        step['usage'].update(e['usage'])
                                    elif e['type']=='timings':
                                        step['timings'].update(e['timings'])
                                    elif e['type']=='http_status':
                                        step['http_status']=e['status']
                                    elif e['type']=='done':
                                        done=e['finish_reason']
                                    if len(content)+len(reasoning)>65536:
                                        raise ProviderError('Output limit reached')
                            finally:
                                await stream.aclose()
                                step['duration_ms']=round((perf_counter()-clock)*1000,2)
                                step['statistics']=statistics(step['usage'],step['timings'])
                                if turn.capture:
                                    step['response']=snapshot({'content':content,'tool_calls':calls,'finish_reason':done},(token,key))
                            if done is None:
                                raise ProviderError('Inference did not complete')
                            step['finish_reason']=done
                            if not calls:
                                if done!='stop':
                                    raise ProviderError('Inference ended without a normal stop')
                                t['state']='completed'
                                yield event({'type':'done','answer':content})
                                return
                            if index==5 or len(seen)+len(calls)>12 or any(c['id'] in seen for c in calls):
                                raise ProviderError('Tool execution bound or repeated call ID')
                            seen.update(c['id'] for c in calls)
                            assistant={'role':'assistant','content':content or None,'tool_calls':[{'id':c['id'],'type':'function','function':{'name':c['name'],'arguments':c['arguments']}} for c in calls]}
                            if reasoning:
                                assistant['reasoning_content']=reasoning
                            messages.append(assistant)
                            for call in calls:
                                await asyncio.sleep(0)
                                result=execute_call(call,turn.enabled_tools,sim)
                                entry=evidence_summary(result,REGISTRY)
                                if turn.capture:
                                    entry['detail']=snapshot(result,(token,key))
                                step['tool_results'].append(entry)
                                messages.append({'role':'tool','tool_call_id':call['id'],'content':json.dumps(result)})
                                yield event({'type':'tool_result','result':result,'call':call})
                        raise ProviderError('Agent step limit reached')
                except (ProviderError,TimeoutError) as exc:
                    t['state']='failed'; t['error']=str(exc) if isinstance(exc,ProviderError) else 'Run timed out'
                    yield event({'type':'error','text':t['error']})
                finally:
                    if t['state']=='running': t['state']='interrupted'
                    t['duration_ms']=round((perf_counter()-start)*1000,2)
                    if trace_id in traces:
                        expiry[trace_id]=perf_counter()+30*60
        return StreamingResponse(run(),media_type='text/event-stream',headers={'X-Jarvis-Trace-ID':trace_id,'X-Accel-Buffering':'no'})
    return app


app=create_app()
