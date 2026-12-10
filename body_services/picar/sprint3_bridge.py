"""Outbound-only read-only bridge. No ROS, camera, audio or actuator imports."""
import asyncio
import json
import os
import platform
import re
from pathlib import Path
from time import time, monotonic
from urllib.parse import urlsplit
from websockets.asyncio.client import connect
from websockets.exceptions import WebSocketException
from harness.sprint3_bridge import (Command, BodyStatus, DEVICE_PATTERN, MAX_FRAME,
                                    VERSION, decode)


def read_status():
    return BodyStatus(system=platform.system(),machine=platform.machine(),
                      boot_id=Path("/proc/sys/kernel/random/boot_id").read_text().strip(),
                      uptime_seconds=float(Path("/proc/uptime").read_text().split()[0]))


def handle(raw, previous_sequence):
    command = decode(raw, Command)
    base = {"type":"result","command_id":command.command_id}
    if command.sequence <= previous_sequence:
        return {**base,"status":"rejected","reason_code":"DUPLICATE"}, previous_sequence
    sequence = command.sequence
    # Reject expired requests and implausibly far future deadlines (clock skew).
    remaining = command.deadline-time()
    if not 0 < remaining <= 10:
        return {**base,"status":"rejected","reason_code":"EXPIRED"}, sequence
    try:
        result = read_status().model_dump()
    except (OSError, ValueError, IndexError):
        return {**base,"status":"failed","reason_code":"READ_FAILED"}, sequence
    return {**base,"status":"completed","result":result}, sequence


async def session(url, token, device_id):
    async with connect(url, additional_headers={"Authorization":"Bearer "+token},
                       max_size=MAX_FRAME, max_queue=4, open_timeout=10,
                       close_timeout=3, ping_interval=10, ping_timeout=10,
                       proxy=None) as ws:
        await ws.send(json.dumps({"type":"hello","version":VERSION,"device_id":device_id}))
        welcome = json.loads(await asyncio.wait_for(ws.recv(),5))
        if not isinstance(welcome,dict) or welcome.get("type")!="welcome" or welcome.get("version")!=VERSION:
            raise ValueError("Invalid handshake")
        print("Physical bridge connected",flush=True)
        sequence = 0
        heartbeat_at = monotonic()
        while True:
            if monotonic() >= heartbeat_at:
                await ws.send('{"type":"heartbeat"}')
                heartbeat_at = monotonic()+5
            try:
                raw = await asyncio.wait_for(ws.recv(),max(0.01,heartbeat_at-monotonic()))
            except TimeoutError:
                continue
            reply, sequence = handle(raw, sequence)
            await ws.send(json.dumps(reply))


async def main():
    url = os.environ.get("JARVIS_BODY_URL","")
    token = os.environ.get("JARVIS_BODY_TOKEN","")
    device = os.environ.get("JARVIS_BODY_DEVICE_ID","")
    parsed = urlsplit(url)
    if (parsed.scheme!="wss" or not parsed.hostname or parsed.username or parsed.password
            or parsed.query or parsed.fragment or parsed.path!="/body/v1"
            or len(token)<32 or not re.fullmatch(DEVICE_PATTERN,device)):
        raise SystemExit("Invalid isolated body configuration")
    while True:
        try:
            await session(url,token,device)
        except (WebSocketException,OSError,TimeoutError,ValueError):
            print("Physical bridge disconnected; reconnecting",flush=True)
        await asyncio.sleep(5)


if __name__=="__main__":
    asyncio.run(main())
