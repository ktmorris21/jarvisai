"""Bounded, opt-in inspector snapshots and provider-reported telemetry."""
import json
import math
import re
from copy import deepcopy

MAX_SNAPSHOT = 96 * 1024
# Defense in depth only: arbitrary private content cannot be reliably detected.
SECRET_TEXT = re.compile(r"(?i)\b(bearer\s+)[A-Za-z0-9._~+/=-]+|\b((?:api[_ -]?key|password|secret|token)\s*[:=]\s*)[^\s,;\"']+")
SECRET_FIELDS = {"authorization", "api_key", "apikey", "password", "secret", "token", "access_token", "refresh_token", "cookie", "set-cookie"}
REASONING_FIELDS = {"reasoning", "reasoning_content"}


def snapshot(value, secrets=()):
    """Copy a JSON payload, omit reasoning, redact known secrets and cap size."""
    secrets = tuple(s for s in secrets if s)
    def scrub(v):
        if isinstance(v, dict):
            return {k: ("[omitted reasoning]" if k.lower() in REASONING_FIELDS else
                        "[redacted]" if k.lower() in SECRET_FIELDS else scrub(x))
                    for k, x in v.items()}
        if isinstance(v, list):
            return [scrub(x) for x in v]
        if isinstance(v, str):
            for secret in secrets:
                v = v.replace(secret, "[redacted]")
            return SECRET_TEXT.sub(lambda m: (m.group(1) or m.group(2))+"[redacted]", v)
        return v
    safe = scrub(value)
    if len(json.dumps(safe, ensure_ascii=True).encode()) > MAX_SNAPSHOT:
        return {"omitted": True, "reason": "snapshot_size_limit"}
    return safe


def count(value):
    return value if type(value) is int and 0 <= value <= 10**12 else None


def number(value):
    return value if type(value) in (int,float) and 0 <= value <= 1e15 and math.isfinite(value) else None


def statistics(usage=None, timings=None):
    """Adapted from Reinsmith telemetry; missing data stays unavailable."""
    u, t = usage or {}, timings or {}
    prompt = count(u.get("prompt_tokens"))
    evaluated, cached = count(t.get("prompt_n")), count(t.get("cache_n"))
    if prompt is None and evaluated is not None and cached is not None:
        prompt = evaluated + cached
    generated = count(u.get("completion_tokens"))
    if generated is None:
        generated = count(t.get("predicted_n"))
    total = count(u.get("total_tokens"))
    if total is None and prompt is not None and generated is not None:
        total = prompt + generated
    return {"prompt_tokens": prompt, "completion_tokens": generated, "total_tokens": total,
            "evaluated_prompt_tokens": evaluated, "cached_prompt_tokens": cached,
            "prompt_ms": number(t.get("prompt_ms")), "generation_ms": number(t.get("predicted_ms")),
            "generation_tokens_per_second": number(t.get("predicted_per_second"))}


def evidence_summary(result, registry):
    """Keep inspection status distinct from the status of the inspected operation."""
    body = result.get("result")
    body = body if isinstance(body, dict) else {}
    # These values come from fixed simulator fixtures, not provider text.
    return {"name": result["name"] if result["name"] in registry else "unregistered",
            "status": result["status"], "duration_ms": result["duration_ms"],
            "timestamp": result["timestamp"], "reason_code": result.get("reason_code"),
            "observed_status": body.get("status"), "observed_reason_code": body.get("reason_code"),
            "command_id": body.get("command_id") or body.get("last_command_id")}
