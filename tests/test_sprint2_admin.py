import json
import httpx
from fastapi.testclient import TestClient
from harness.sprint1 import create_app
from harness.sprint2_cloud import OperatorIngress

TOKEN="test-operator-"+"a"*40
HEADERS={"Authorization":"Bearer "+TOKEN}
PROFILE="/api/admin/profile"
EVENTS="/api/admin/events"
DELETE=EVENTS+"/delete"

def frame(content="OK"):
    return 'data: '+json.dumps({"choices":[{"delta":{"content":content},"finish_reason":None}]})+'\n\ndata: {"choices":[{"delta":{},"finish_reason":"stop"}]}\n\ndata: [DONE]\n\n'

def make_app(db, seen):
    def upstream(request):
        if request.url.path.endswith("/models"):
            return httpx.Response(200,json={"data":[{"id":"test-model"}]})
        seen.append(json.loads(request.content))
        return httpx.Response(200,text=frame())
    app=create_app(token=TOKEN,model="test-model",transport=httpx.MockTransport(upstream),event_db=db)
    app.add_middleware(OperatorIngress,token=TOKEN)
    return app

def post(c,path,payload):
    return c.post(path,headers=HEADERS,json=payload)

def get(c,path):
    response=c.get(path,headers=HEADERS)
    assert response.status_code==200,response.text
    return response.json()

def save(c,prompt,context=8192,output=512,operations=None):
    p=get(c,PROFILE)["profile"]
    return post(c,PROFILE,{"revision":p["revision"],"system_prompt":prompt,"operational_instructions":p["operational_instructions"] if operations is None else operations,"context_window":context,"max_output_tokens":output})

def events(response):
    return [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]

def test_admin_auth_and_profile_persistence(tmp_path):
    db=tmp_path/"events.db"
    seen=[]
    with TestClient(make_app(db,seen)) as c:
        for path in (PROFILE,EVENTS):
            assert c.get(path).status_code==401
        assert c.post(PROFILE,json={}).status_code==401
        assert c.post(DELETE,json={}).status_code==401
        assert c.post(PROFILE,headers={**HEADERS,"Sec-Fetch-Site":"cross-site"},json={}).status_code==403
        original=get(c,PROFILE)
        assert original["profile"]["context_window"]==16384
        assert save(c,"New deployed persona").status_code==200
        assert post(c,PROFILE,{"revision":0,"system_prompt":"stale","operational_instructions":"stale","context_window":8192,"max_output_tokens":512}).status_code==409
        assert save(c,TOKEN).status_code==422
        assert save(c,"bad context",32768).status_code==422
        assert save(c,"bad reserve",4096,4096).status_code==422
        result=post(c,"/api/chat",{"message":"hello","session_instructions":"Speak tersely","context_window":4096,"max_output_tokens":256})
        assert events(result)[-1]["type"]=="done"
        payload=seen[-1]
        assert payload["max_tokens"]==256
        system=payload["messages"][0]["content"]
        assert system.startswith("New deployed persona") and "Speak tersely" in system
        assert original["profile"]["operational_instructions"] in system
        assert get(c,PROFILE)["profile"]["context_window"]==8192
        trace=get(c,"/api/traces/"+result.headers["X-Jarvis-Trace-ID"])
        assert trace["steps"][0]["context_window"]==4096
        assert trace["steps"][0]["max_output_tokens"]==256
    with TestClient(make_app(db,seen)) as c:
        p=get(c,PROFILE)["profile"]
        assert p["system_prompt"]=="New deployed persona" and p["revision"]==1
        assert events(post(c,"/api/chat",{"message":"hello"}))[-1]["type"]=="done"
        assert seen[-1]["max_tokens"]==512
        assert "Speak tersely" not in seen[-1]["messages"][0]["content"]

def test_context_budget_trims_complete_history_and_rejects_oversize(tmp_path):
    seen=[]
    with TestClient(make_app(tmp_path/"test.db",seen)) as c:
        payload={"message":"hello","history":[{"user":"old "+("a"*6500),"assistant":"answer"},{"user":"recent","assistant":"yes"}],"context_window":4096,"max_output_tokens":512}
        result=post(c,"/api/chat",payload)
        assert events(result)[-1]["type"]=="done"
        messages=seen[-1]["messages"]
        assert [m["role"] for m in messages]==["system","user","assistant","user"]
        assert messages[1]["content"]=="recent"
        before=len(seen)
        result=post(c,"/api/chat",{"message":"a"*9000,"context_window":4096,"max_output_tokens":512})
        assert events(result)[-1]["type"]=="error"
        assert "Estimated context budget exceeded" in events(result)[-1]["text"]
        assert len(seen)==before

def test_database_browser_delete_and_stale_snapshot(tmp_path):
    seen=[]
    with TestClient(make_app(tmp_path/"events.db",seen)) as c:
        initial=get(c,EVENTS)
        assert initial["count"]==1
        assert events(post(c,"/api/chat",{"message":"hello","fault":"timeout"}))[-1]["type"]=="done"
        current=get(c,EVENTS)
        assert current["count"]==2
        assert get(c,EVENTS+"?limit=1&offset=1")["items"][0]["command_id"]==initial["items"][0]["command_id"]
        assert post(c,DELETE,{"mode":"all","snapshot":initial["snapshot"],"confirm":"DELETE ALL"}).status_code==409
        assert post(c,DELETE,{"mode":"all","snapshot":current["snapshot"],"confirm":"DELETE SELECTED"}).status_code==422
        old=initial["items"][0]["command_id"]
        assert post(c,DELETE,{"mode":"selected","ids":[old,"0"*32],"confirm":"DELETE SELECTED"}).status_code==409
        assert get(c,EVENTS)["count"]==2
        assert post(c,DELETE,{"mode":"selected","ids":[old],"confirm":"DELETE SELECTED"}).json()=={"deleted":1}
        remaining=get(c,EVENTS)
        assert remaining["count"]==1 and remaining["items"][0]["fault"]=="timeout"
        assert post(c,DELETE,{"mode":"all","snapshot":remaining["snapshot"],"confirm":"DELETE ALL"}).json()=={"deleted":1}
        assert get(c,EVENTS)["count"]==0
        assert get(c,"/api/status")["fault"]=="timeout"
        assert get(c,"/api/status")["last_command_retained"] is False
        assert get(c,PROFILE)["profile"]["revision"]==0
        assert events(post(c,"/api/chat",{"message":"hello","fault":"timeout"}))[-1]["type"]=="done"
        assert get(c,EVENTS)["count"]==0
        assert events(post(c,"/api/chat",{"message":"hello","fault":"none"}))[-1]["type"]=="done"
        assert get(c,EVENTS)["count"]==1
        assert all(not t["function"]["name"].startswith("admin") for t in get(c,"/api/tools"))


def test_independent_prompt_overrides_and_persistence(tmp_path):
    db=tmp_path/"prompts.db"
    seen=[]
    with TestClient(make_app(db,seen)) as c:
        assert save(c,"Default persona",operations="Default operations").status_code==200
        for settings,expected in [
            ({}, "Default persona\n\nDefault operations"),
            ({"session_system_prompt":"Experimental persona"}, "Experimental persona\n\nDefault operations"),
            ({"session_operational_instructions":"Experimental operations"}, "Default persona\n\nExperimental operations"),
            ({"session_system_prompt":"A","session_operational_instructions":"B"}, "A\n\nB"),
            ({"session_system_prompt":""}, "Default operations"),
            ({"session_operational_instructions":""}, "Default persona"),
            ({"session_system_prompt":"","session_operational_instructions":""}, ""),
        ]:
            result=post(c,"/api/chat",{"message":"hello",**settings})
            assert events(result)[-1]["type"]=="done"
            assert seen[-1]["messages"][0]=={"role":"system","content":expected}
        assert save(c,"persona",operations=TOKEN).status_code==422
        assert post(c,"/api/chat",{"message":"hello","session_operational_instructions":TOKEN}).status_code==422
        assert get(c,PROFILE)["profile"]["operational_instructions"]=="Default operations"
    with TestClient(make_app(db,seen)) as c:
        assert get(c,PROFILE)["profile"]["operational_instructions"]=="Default operations"
        assert events(post(c,"/api/chat",{"message":"hello"}))[-1]["type"]=="done"
        assert seen[-1]["messages"][0]["content"]=="Default persona\n\nDefault operations"

def test_legacy_profile_migration_preserves_saved_values(tmp_path):
    import sqlite3
    from harness.sprint1_events import sqlite_store
    db=tmp_path/"legacy.db"
    store=sqlite_store(db)
    with store.connection:
        store.connection.execute("CREATE TABLE jarvis_admin_profile_v1 (id INTEGER PRIMARY KEY,revision INTEGER NOT NULL,profile TEXT NOT NULL,updated_at TEXT NOT NULL)")
        store.connection.execute("INSERT INTO jarvis_admin_profile_v1 VALUES (1,7,?,?)",
            (json.dumps({"system_prompt":"Existing custom persona","context_window":8192,"max_output_tokens":512}),"old timestamp"))
    store.close()
    with TestClient(make_app(db,[])) as c:
        data=get(c,PROFILE)
        profile=data["profile"]
        assert profile["system_prompt"]=="Existing custom persona"
        assert profile["context_window"]==8192 and profile["max_output_tokens"]==512
        assert profile["operational_instructions"]==data["shipped_defaults"]["operational_instructions"]
        assert profile["revision"]==8
    with sqlite3.connect(db) as connection:
        revision,raw=connection.execute("SELECT revision,profile FROM jarvis_admin_profile_v1 WHERE id=1").fetchone()
        assert revision==8 and "operational_instructions" in json.loads(raw)
    with TestClient(make_app(db,[])) as c:
        assert get(c,PROFILE)["profile"]["revision"]==8
