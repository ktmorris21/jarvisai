"""OpenAI-compatible streaming adapter, adapted from Reinsmith's provider.
Retains only bounded normalized output; never captures raw reasoning or headers.
"""
import json
import math
from typing import Protocol, AsyncIterator
import httpx


MAX_TOOL_CALLS_PER_TURN = 12


class ProviderError(Exception):
    pass


class InferenceProvider(Protocol):
    async def list_models(self) -> list[str]: ...
    def stream_chat(self, payload: dict) -> AsyncIterator[dict]: ...


class OpenAICompatibleProvider:
    def __init__(self, client):
        self.client = client

    async def list_models(self):
        try:
            response = await self.client.get('models')
            response.raise_for_status()
            return [x['id'] for x in response.json()['data'] if isinstance(x['id'], str)][:100]
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
            raise ProviderError('Inference readiness unavailable') from exc

    async def stream_chat(self, payload):
        pending, finish = {}, None
        total_bytes = 0
        output_started = False
        try:
            async with self.client.stream('POST', 'chat/completions', json=payload) as response:
                yield {'type':'http_status','status':response.status_code}
                response.raise_for_status()
                lines = []
                async for line in response.aiter_lines():
                    total_bytes += len(line.encode())
                    if total_bytes > 2 * 1024 * 1024:
                        raise ProviderError('Inference stream exceeds size limit')
                    if line.startswith('data:'):
                        lines.append(line[5:].lstrip(' '))
                        continue
                    if line or not lines:
                        continue
                    data = '\n'.join(lines)
                    lines.clear()
                    if data == '[DONE]':
                        if pending:
                            if finish != 'tool_calls' or any(not c['id'] or not c['name'] for c in pending.values()):
                                raise ProviderError('Incomplete tool calls; nothing executed')
                            if len({c['id'] for c in pending.values()}) != len(pending):
                                raise ProviderError('Duplicate tool call ID')
                            for _, call in sorted(pending.items()):
                                yield {'type':'tool_call', 'call':call}
                        elif finish == 'tool_calls':
                            raise ProviderError('Missing tool calls')
                        if finish is None:
                            raise ProviderError('Missing finish reason')
                        yield {'type':'done', 'finish_reason':finish}
                        return
                    chunk = json.loads(data)
                    if not isinstance(chunk, dict) or chunk.get('error'):
                        raise ProviderError('Inference streaming error')
                    usage = chunk.get('usage')
                    if isinstance(usage, dict):
                        yield {'type':'usage','usage':{k:v for k,v in usage.items() if k in ('prompt_tokens','completion_tokens','total_tokens') and type(v) is int and v >= 0}}
                    timings = chunk.get('timings')
                    if isinstance(timings, dict):
                        allowed = ('prompt_n','cache_n','predicted_n','prompt_ms','predicted_ms','prompt_per_second','predicted_per_second')
                        yield {'type':'timings','timings':{k:v for k,v in timings.items() if k in allowed and type(v) in (int,float) and 0 <= v <= 1e15 and math.isfinite(v)}}
                    choices = chunk.get('choices', [])
                    if not choices:
                        continue
                    choice = choices[0]
                    delta = choice.get('delta') or {}
                    if not output_started and (delta.get('tool_calls') or delta.get('reasoning_content') or delta.get('reasoning') or delta.get('content')):
                        output_started = True
                        yield {'type':'output_started'}
                    for part in delta.get('tool_calls') or []:
                        index = part.get('index')
                        if type(index) is not int or index < 0:
                            raise ProviderError('Invalid tool call index')
                        if index >= MAX_TOOL_CALLS_PER_TURN:
                            raise ProviderError('Tool call index exceeds turn limit')
                        if part.get('type') not in (None,'function'):
                            raise ProviderError('Unsupported tool call type')
                        call = pending.setdefault(index, {'id':'','name':'','arguments':''})
                        if part.get('id'):
                            if call['id'] and call['id'] != part['id']:
                                raise ProviderError('Conflicting tool call IDs')
                            call['id'] = part['id']
                        for key in ('name','arguments'):
                            fragment = (part.get('function') or {}).get(key)
                            if fragment is not None:
                                if not isinstance(fragment,str):
                                    raise ProviderError('Invalid tool call fragment')
                                call[key] += fragment
                        if not isinstance(call['id'],str) or len(call['id']) > 256 or len(call['name']) > 128 or len(call['arguments'].encode()) > 8192:
                            raise ProviderError('Tool call exceeds size limit')
                    reasoning = delta.get('reasoning_content') or delta.get('reasoning')
                    if isinstance(reasoning,str) and reasoning:
                        yield {'type':'reasoning','text':reasoning}
                    content = delta.get('content')
                    if isinstance(content,str) and content:
                        yield {'type':'content','text':content}
                    if choice.get('finish_reason') is not None:
                        finish = str(choice['finish_reason'])
                raise ProviderError('Inference stream ended before completion')
        except httpx.TimeoutException as exc:
            raise ProviderError('Inference timed out') from exc
        except httpx.HTTPError as exc:
            raise ProviderError('Inference unavailable') from exc
        except (ValueError, TypeError, KeyError, AttributeError, IndexError) as exc:
            raise ProviderError('Invalid inference stream') from exc
