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
from fastapi import FastAPI, HTTPException, Request, Depends, Query, WebSocket
from fastapi.responses import HTMLResponse, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field
from typing import Literal
from .sprint1_provider import OpenAICompatibleProvider, ProviderError, MAX_TOOL_CALLS_PER_TURN
from .sprint2_memory import MemoryStore, DeleteMemory, MAX_RECORDS
from .sprint1_tools import REGISTRY, Simulator, execute_call, now
from .sprint3_bridge import configured_bridge
from .sprint3_tools import BODY_TOOLS, execute_body_call
from .sprint1_inspector import snapshot, statistics, evidence_summary
from .sprint1_events import sqlite_store, postgres_store
from .sprint1_conversations import Conversations, encoded_size
from .sprint2_admin import (AdminStore, ProfileUpdate, DeleteEvents, Conflict, RUNTIME_CONTEXT,
                            estimated_input_tokens)

ROOT = Path(__file__).resolve().parent


class PreviousTurn(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    user: str = Field(min_length=1,max_length=12000)
    assistant: str = Field(min_length=1,max_length=16000)


class Turn(BaseModel):
    model_config = ConfigDict(extra='forbid')
    message: str = Field(min_length=1,max_length=12000)
    conversation_id: str | None = Field(default=None,pattern=r'^[a-f0-9]{32}$')
    history: list[PreviousTurn] = Field(default_factory=list,max_length=8)
    capture: bool = False
    enabled_tools: list[str] = Field(default_factory=list,max_length=len(REGISTRY)+len(BODY_TOOLS))
    fault: Literal['none','timeout','unavailable','malformed'] | None = None
    session_instructions: str = Field(default='', max_length=8000)
    session_system_prompt: str | None = Field(default=None, max_length=12000)
    session_operational_instructions: str | None = Field(default=None, max_length=12000)
    context_window: int | None = Field(default=None, ge=4096, le=RUNTIME_CONTEXT)
    max_output_tokens: int | None = Field(default=None, ge=128, le=4096)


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
    bridge = configured_bridge(token, key)
    registry = {**REGISTRY, **BODY_TOOLS} if bridge.enabled else REGISTRY

    @asynccontextmanager
    async def lifespan(app):
        store = postgres_store(database_url) if database_url else sqlite_store(event_db)
        try:
            app.state.admin = AdminStore(store, identity, operations)
            app.state.memory = MemoryStore(store, (token,key,bridge.token))
            app.state.simulator = Simulator(store=store, memory=app.state.memory)
            app.state.store_backend = store.backend
            async with httpx.AsyncClient(base_url=endpoint.rstrip('/')+'/',
                    headers={'Authorization':f'Bearer {key}'} if key else {},
                    timeout=httpx.Timeout(30,connect=5),follow_redirects=False,trust_env=False,transport=transport) as client:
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

    @app.websocket('/body/v1')
    async def body_socket(ws: WebSocket):
        await bridge.serve(ws)

    @app.get('/api/body/status', dependencies=[Depends(auth)])
    async def body_status():
        return await bridge.probe()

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
        try:
            retained = app.state.simulator.last_command_retained
        except Exception:
            retained = None
        return {'inference':readiness,'model':model or None,'simulator':True,'armed':False,
                'trace_count':len(traces),'persistence':app.state.store_backend,
                'fault':app.state.simulator.fault,'last_command_id':app.state.simulator.last_command,
                'last_command_retained':retained,
                'conversation_persistence':'bounded server memory','physical_bridge':bridge.status()}

    def contains_secret(text):
        return any(secret and len(secret) >= 16 and secret in text for secret in (token,key,bridge.token))

    @app.get('/api/admin/profile', dependencies=[Depends(auth)])
    async def admin_profile():
        try:
            return {"profile":app.state.admin.profile(), "shipped_defaults":app.state.admin.default,
                    "runtime_context":RUNTIME_CONTEXT,
                    "backend":app.state.store_backend}
        except Exception:
            raise HTTPException(503, "Configuration unavailable") from None

    @app.post('/api/admin/profile', dependencies=[Depends(auth)])
    async def admin_save_profile(update: ProfileUpdate):
        if any(contains_secret(text) for text in (update.system_prompt, update.operational_instructions)):
            raise HTTPException(422, "Do not store credentials in prompts")
        if gate.locked():
            raise HTTPException(409, "Finish or stop the active chat first")
        async with gate:
            try:
                return app.state.admin.update_profile(update)
            except Conflict as exc:
                raise HTTPException(409, str(exc)) from None
            except Exception:
                raise HTTPException(503, "Configuration update unavailable") from None

    @app.get('/api/admin/events', dependencies=[Depends(auth)])
    async def admin_events(offset: int = Query(0, ge=0, le=1000),
                           limit: int = Query(50, ge=1, le=100)):
        try:
            return {**app.state.admin.events(offset, limit), "backend":app.state.store_backend}
        except Exception:
            raise HTTPException(503, "Event database unavailable") from None

    @app.post('/api/admin/events/delete', dependencies=[Depends(auth)])
    async def admin_delete_events(request: DeleteEvents):
        if gate.locked():
            raise HTTPException(409, "Finish or stop the active chat first")
        async with gate:
            try:
                count = app.state.admin.delete_events(request)
                return {"deleted":count}
            except Conflict as exc:
                raise HTTPException(409, str(exc)) from None
            except Exception:
                raise HTTPException(503, "Event deletion unavailable") from None

    @app.get('/api/admin/memory', dependencies=[Depends(auth)])
    async def admin_memory(offset: int = Query(0, ge=0, le=MAX_RECORDS),
                           limit: int = Query(50, ge=1, le=50)):
        try:
            return {**app.state.memory.admin_page(offset,limit), "backend":app.state.store_backend}
        except Exception:
            raise HTTPException(503, "Memory database unavailable") from None

    @app.post('/api/admin/memory/delete', dependencies=[Depends(auth)])
    async def admin_delete_memory(request: DeleteMemory):
        if gate.locked():
            raise HTTPException(409, "Finish or stop the active chat first")
        async with gate:
            try:
                return {"deleted":app.state.memory.admin_delete(request)}
            except Conflict as exc:
                raise HTTPException(409, str(exc)) from None
            except Exception:
                raise HTTPException(503, "Memory deletion unavailable") from None

    @app.get('/api/tools',dependencies=[Depends(auth)])
    def tools():
        return [v.definition(k) for k,v in registry.items()]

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
        if any(contains_secret(text or "") for text in (turn.session_instructions, turn.session_system_prompt, turn.session_operational_instructions)):
            raise HTTPException(422,'Do not put credentials in instructions')
        if set(turn.enabled_tools)-registry.keys():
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
                try:
                    profile = app.state.admin.profile()
                except Exception:
                    yield 'data: '+json.dumps({'type':'error','text':'Configuration unavailable'})+'\n\n'
                    return
                window = turn.context_window if turn.context_window is not None else profile['context_window']
                output_limit = turn.max_output_tokens if turn.max_output_tokens is not None else profile['max_output_tokens']
                if window-output_limit < 512:
                    yield 'data: '+json.dumps({'type':'error','text':'Context budget must reserve at least 512 input tokens'})+'\n\n'
                    return
                persona = profile['system_prompt'] if turn.session_system_prompt is None else turn.session_system_prompt
                operational = profile['operational_instructions'] if turn.session_operational_instructions is None else turn.session_operational_instructions
                # Legacy additive field remains supported for older clients only.
                if turn.session_instructions:
                    persona += '\n\nSession instructions:\n'+turn.session_instructions
                system = '\n\n'.join(text for text in (persona,operational) if text)
                if bridge.enabled:
                    system += '\n\nRuntime evidence boundary: get_body_status and get_bridge_status inspect the real read-only Pi connection. All legacy sensor and robot status tools are simulator-only. Never substitute simulation or last-known data for current physical evidence. No physical motion or service changes are available.'
                previous_groups = conversations.context_groups(conversation_id,user_message)
                previous = [m for group in previous_groups for m in group]
                previous_count = len(previous_groups)
                sim = app.state.simulator
                t = {'id':trace_id,'started_at':now(),'state':'running','steps':[],'model':model,'capture':turn.capture,'retention_minutes':30,'fault':sim.fault,'conversation_id':conversation_id,'context_turns':previous_count,'context_window':window,'profile_revision':profile['revision'],'max_output_tokens':output_limit,
                     'system_prompt_source':'deployed' if turn.session_system_prompt is None else 'session',
                     'operational_instructions_source':'deployed' if turn.session_operational_instructions is None else 'session'}
                traces[trace_id]=t
                start=perf_counter()
                messages=[{'role':'system','content':system},*previous,user_message]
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
                                     'temperature':0.7,'max_tokens':output_limit}
                            if turn.enabled_tools:
                                payload.update(tools=[registry[n].definition(n) for n in sorted(set(turn.enabled_tools))],tool_choice='auto')
                            # Evict complete historical exchanges, never a partial tool pair or current turn.
                            estimate = estimated_input_tokens(payload)
                            while previous_groups and estimate+output_limit > window:
                                size = len(previous_groups.pop(0))
                                del messages[1:1+size]
                                turn_start -= size
                                estimate = estimated_input_tokens(payload)
                            step.update(estimated_input_tokens=estimate, context_window=window,
                                        max_output_tokens=output_limit, context_turns=len(previous_groups))
                            t['context_turns'] = len(previous_groups)
                            if estimate+output_limit > window:
                                raise ProviderError('Estimated context budget exceeded; shorten instructions or message, reduce output reserve, or increase context')
                            if encoded_size(payload) > 192000:
                                raise ProviderError('Inference request exceeds byte limit')
                            if turn.capture:
                                step['request']=snapshot(payload,(token,key,bridge.token))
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
                            if index==5 or len(seen)+len(calls)>MAX_TOOL_CALLS_PER_TURN or any(c['id'] in seen or c['id'] in previous_ids for c in calls):
                                raise ProviderError('Tool execution bound or repeated call ID')
                            seen.update(c['id'] for c in calls)
                            assistant={'role':'assistant','content':content or None,'tool_calls':[{'id':c['id'],'type':'function','function':{'name':c['name'],'arguments':c['arguments']}} for c in calls]}
                            if reasoning:
                                assistant['reasoning_content']=reasoning
                            messages.append(assistant)
                            for call in calls:
                                await asyncio.sleep(0)
                                result = (await execute_body_call(call,turn.enabled_tools,bridge)
                                          if call['name'] in BODY_TOOLS else execute_call(call,turn.enabled_tools,sim))
                                entry=evidence_summary(result,registry)
                                if turn.capture:
                                    entry['detail']=snapshot(result,(token,key,bridge.token))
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
