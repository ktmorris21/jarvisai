"""Explicit physical-only tools; never fall back to simulated readings."""
from time import perf_counter
from pydantic import ValidationError
from .sprint1_tools import Empty, Tool, now

BODY_TOOLS = {
    "get_bridge_status": Tool("Inspect actual physical Pi connection, heartbeat and historical last-known status. Never simulated.", Empty),
    "get_body_status": Tool("Request live read-only identity and uptime from the physical Pi. Offline is not a simulated success.", Empty),
}


async def execute_body_call(call, enabled, bridge):
    started = perf_counter()
    name = call["name"]
    result = {"id":call["id"],"name":name,"timestamp":now(),"source":"physical_bridge"}
    try:
        if name not in enabled or name not in BODY_TOOLS or not bridge.enabled:
            result.update(status="rejected",reason_code="TOOL_NOT_ENABLED")
        else:
            Empty.model_validate_json(call["arguments"])
            observed = bridge.status() if name=="get_bridge_status" else await bridge.probe()
            result.update(status="completed",result=observed)
    except (ValueError, TypeError, ValidationError):
        result.update(status="rejected",reason_code="INVALID_ARGUMENTS")
    result["duration_ms"] = round((perf_counter()-started)*1000,2)
    return result
