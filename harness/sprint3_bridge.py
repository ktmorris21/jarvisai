"""Read-only physical body channel, independent of the simulator."""
import asyncio
import hmac
import json
import os
import re
from datetime import datetime, timezone
from time import monotonic, time
from uuid import uuid4
from fastapi import WebSocket, WebSocketDisconnect
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from typing import Literal

VERSION = 1
MAX_FRAME = 4096
HEARTBEAT_TIMEOUT = 16
COMMAND_TIMEOUT = 5
DEVICE_PATTERN = r"^[a-z][a-z0-9-]{0,31}$"
ID_PATTERN = r"^[a-f0-9]{32}$"


def utc_now():
    return datetime.now(timezone.utc).isoformat()


class Wire(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Hello(Wire):
    type: Literal["hello"]
    version: Literal[1]
    device_id: str = Field(pattern=DEVICE_PATTERN)


class Heartbeat(Wire):
    type: Literal["heartbeat"]


class Command(Wire):
    type: Literal["command"]
    command_id: str = Field(pattern=ID_PATTERN)
    sequence: int = Field(ge=1)
    operation: Literal["body_status"]
    deadline: float


class BodyStatus(Wire):
    system: Literal["Linux"]
    machine: Literal["aarch64", "armv7l", "x86_64"]
    boot_id: str = Field(pattern=r"^[a-f0-9-]{36}$")
    uptime_seconds: float = Field(ge=0, le=1e9)


class Reply(Wire):
    type: Literal["result"]
    command_id: str = Field(pattern=ID_PATTERN)
    status: Literal["completed", "failed", "rejected"]
    result: BodyStatus | None = None
    reason_code: Literal["READ_FAILED", "EXPIRED", "DUPLICATE"] | None = None


def decode(raw, schema):
    if not isinstance(raw, str) or len(raw.encode()) > MAX_FRAME:
        raise ValueError("Invalid frame")
    return schema.model_validate_json(raw)


class Bridge:
    def __init__(self, token="", device_id="", other_secrets=()):
        self.token = token
        self.device_id = device_id
        self.enabled = (len(token) >= 32 and bool(re.fullmatch(DEVICE_PATTERN, device_id))
                        and not any(token == s for s in other_secrets if s))
        self.socket = None
        self.session_id = None
        self.last_seen = None
        self.last_known = None
        self.pending = None
        self.sequence = 0
        self.connections = 0
        self.last_error = None

    def status(self):
        age = None if self.last_seen is None else round(monotonic()-self.last_seen, 3)
        connected = self.socket is not None and age is not None and age <= HEARTBEAT_TIMEOUT
        return {"source":"physical_bridge", "status":"connected" if connected else
                ("offline" if self.enabled else "not_configured"), "connected":connected,
                "device_id":self.device_id if self.enabled else None,
                "heartbeat_age_seconds":age, "connections":self.connections,
                "session_id":self.session_id if connected else None,
                "capabilities":["body_status"] if connected else [],
                "last_error":self.last_error, "motion_control_available":False,
                "last_known":self.last_known, "last_known_is_historical":True}

    async def serve(self, ws: WebSocket):
        supplied = ws.headers.getlist("authorization")
        if (not self.enabled or len(supplied) != 1 or
                not hmac.compare_digest(supplied[0].encode(), ("Bearer "+self.token).encode())):
            await ws.close(code=1008)
            return
        await ws.accept()
        owned = False
        try:
            hello = decode(await asyncio.wait_for(ws.receive_text(), 5), Hello)
            if hello.device_id != self.device_id or self.socket is not None:
                await ws.close(code=1008)
                return
            self.socket = ws
            owned = True
            self.session_id = uuid4().hex
            self.sequence = 0
            self.connections += 1
            self.last_seen = monotonic()
            self.last_error = None
            await asyncio.wait_for(ws.send_json({"type":"welcome","version":VERSION,
                                                "session_id":self.session_id}), 3)
            while True:
                remaining = HEARTBEAT_TIMEOUT - (monotonic() - self.last_seen)
                if remaining <= 0:
                    raise TimeoutError
                raw = await asyncio.wait_for(ws.receive_text(), remaining)
                if len(raw.encode()) > MAX_FRAME:
                    raise ValueError("Oversize frame")
                message = json.loads(raw)
                if not isinstance(message, dict):
                    raise ValueError("Invalid frame")
                if message.get("type") == "heartbeat":
                    decode(raw, Heartbeat)
                    self.last_seen = monotonic()
                elif message.get("type") == "result":
                    reply = decode(raw, Reply)
                    if ((reply.status == "completed") != (reply.result is not None)
                            or (reply.status == "completed") == (reply.reason_code is not None)):
                        raise ValueError("Invalid result")
                    if self.pending is not None:
                        command_id, future = self.pending
                        if command_id == reply.command_id and not future.done():
                            future.set_result(reply)
                else:
                    raise ValueError("Unexpected frame")
        except (WebSocketDisconnect, TimeoutError, ValueError, ValidationError, RuntimeError, OSError, KeyError):
            if owned:
                self.last_error = "CONNECTION_ENDED"
        finally:
            if owned and self.socket is ws:
                self.socket = None
                if self.pending is not None:
                    _, future = self.pending
                    if not future.done():
                        future.set_result(None)
            try:
                await ws.close()
            except (RuntimeError, OSError):
                pass

    async def probe(self):
        command_id = uuid4().hex
        def outcome(status, reason=None, **extra):
            return {"source":"physical_body","command_id":command_id,"status":status,
                    "reason_code":reason,"timestamp":utc_now(), **extra}
        if not self.status()["connected"]:
            return outcome("unavailable","BODY_OFFLINE" if self.enabled else "BODY_NOT_CONFIGURED")
        if self.pending is not None:
            return outcome("rejected","BRIDGE_BUSY")
        ws = self.socket
        session_id = self.session_id
        self.sequence += 1
        future = asyncio.get_running_loop().create_future()
        self.pending = (command_id, future)
        try:
            async with asyncio.timeout(COMMAND_TIMEOUT):
                await ws.send_json({"type":"command","command_id":command_id,
                                    "sequence":self.sequence,"operation":"body_status",
                                    "deadline":time()+COMMAND_TIMEOUT})
                reply = await future
            if reply is None or self.socket is not ws:
                return outcome("unknown","BODY_DISCONNECTED")
            if reply.status != "completed":
                return outcome(reply.status,reply.reason_code)
            result = outcome("completed",device_id=self.device_id,session_id=session_id,
                             observation=reply.result.model_dump())
            self.last_known = result
            return result
        except TimeoutError:
            return outcome("timed_out","BODY_TIMEOUT")
        except (WebSocketDisconnect, RuntimeError, OSError):
            return outcome("unknown","BODY_DISCONNECTED")
        finally:
            self.pending = None
            if not future.done():
                future.cancel()


def configured_bridge(operator_token, inference_key):
    return Bridge(os.getenv("JARVIS_BODY_TOKEN",""), os.getenv("JARVIS_BODY_DEVICE_ID",""),
                  (operator_token,inference_key))
