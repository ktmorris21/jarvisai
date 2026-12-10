import asyncio
import json
from time import time
from unittest.mock import patch
from fastapi import FastAPI, WebSocket
from fastapi.testclient import TestClient
import pytest
from harness.sprint3_bridge import Bridge, BodyStatus
from harness.sprint3_tools import execute_body_call
from body_services.picar.sprint3_bridge import handle

TOKEN = "x"*40
ID = "jarvis-pi"
BOOT = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"

def test_offline_and_credential_separation():
    assert not Bridge(TOKEN,ID,(TOKEN,)).enabled
    bridge = Bridge(TOKEN,ID)
    assert asyncio.run(bridge.probe())["reason_code"]=="BODY_OFFLINE"
    assert bridge.status()["connected"] is False
    call = {"id":"a","name":"get_body_status","arguments":"{}"}
    result = asyncio.run(execute_body_call(call,["get_body_status"],bridge))
    assert result["result"]["status"]=="unavailable"
    assert result["source"]=="physical_bridge"
    assert asyncio.run(execute_body_call(call,[],bridge))["status"]=="rejected"

def test_client_expiry_dedup_and_schema():
    command = {"type":"command","command_id":"a"*32,"sequence":1,
               "operation":"body_status","deadline":time()+4}
    with patch("body_services.picar.sprint3_bridge.read_status",
               return_value=BodyStatus(system="Linux",machine="aarch64",boot_id=BOOT,uptime_seconds=42.0)):
        result, seq = handle(json.dumps(command),0)
        assert result["result"]["uptime_seconds"]==42
        assert handle(json.dumps(command),seq)[0]["reason_code"]=="DUPLICATE"
        command.update(sequence=2,deadline=time()-1)
        assert handle(json.dumps(command),seq)[0]["reason_code"]=="EXPIRED"
        command.update(operation="shell")
        with pytest.raises(ValueError):
            handle(json.dumps(command),seq)

def test_roundtrip_and_disconnect():
    bridge = Bridge(TOKEN,ID)
    app = FastAPI()
    @app.websocket("/body/v1")
    async def socket(ws:WebSocket):
        await bridge.serve(ws)
    @app.get("/probe")
    async def probe():
        return await bridge.probe()
    @app.get("/status")
    async def status():
        return bridge.status()
    from concurrent.futures import ThreadPoolExecutor
    from starlette.websockets import WebSocketDisconnect
    with TestClient(app) as client:
        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect("/body/v1"):
                pass
        with client.websocket_connect("/body/v1",headers={"Authorization":"Bearer "+TOKEN}) as ws:
            ws.send_json({"type":"hello","version":1,"device_id":ID})
            assert ws.receive_json()["type"]=="welcome"
            ws.send_json({"type":"heartbeat"})
            with ThreadPoolExecutor(max_workers=1) as pool:
                request = pool.submit(client.get,"/probe")
                cmd = ws.receive_json()
                assert cmd["operation"]=="body_status"
                ws.send_json({"type":"result","command_id":cmd["command_id"],"status":"completed",
                              "result":{"system":"Linux","machine":"aarch64","boot_id":BOOT,"uptime_seconds":42.0}})
                assert request.result(timeout=8).json()["observation"]["uptime_seconds"]==42
        status = client.get("/status").json()
        assert status["connected"] is False
        assert status["last_known_is_historical"]
        assert client.get("/probe").json()["reason_code"]=="BODY_OFFLINE"
