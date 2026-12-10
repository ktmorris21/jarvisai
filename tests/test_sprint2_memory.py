import json
import httpx
from fastapi.testclient import TestClient
from harness.sprint1 import create_app
from harness.sprint1_tools import Simulator, execute_call, REGISTRY
from harness.sprint1_events import sqlite_store
from harness.sprint2_memory import MemoryStore, MAX_RECORDS

TOKEN="test-operator-"+"z"*40
HEADERS={"Authorization":"Bearer "+TOKEN}

def call(sim,name,args,enabled=None):
    return execute_call({"id":"test","name":name,"arguments":json.dumps(args)},enabled if enabled is not None else [name],sim)

def test_memory_crud_persists_without_altering_evidence(tmp_path):
    path=tmp_path/"memory.db"
    store=sqlite_store(path)
    sim=Simulator(store=store)
    command=sim.last_command
    assert call(sim,"memory_set",{"key":"test.fact","value":{"fact":"blue"}})["result"]["status"]=="stored"
    assert call(sim,"memory_set",{"key":"test.fact","value":[1,2]})["result"]["revision"]==2
    assert call(sim,"memory_set",{"key":"disabled","value":1},[])["reason_code"]=="TOOL_NOT_ENABLED"
    assert call(sim,"memory_set",{"key":"oversize","value":"a"*5000})["status"]=="rejected"
    assert call(sim,"memory_set",{"key":"bad","value":{"password":"private"}})["status"]=="rejected"
    store.close()
    store=sqlite_store(path)
    sim=Simulator(store=store)
    assert sim.last_command==command
    record=call(sim,"memory_get",{"key":"test.fact"})["result"]["record"]
    assert record["value"]==[1,2] and record["revision"]==2
    assert call(sim,"memory_list",{"prefix":"test."})["result"]["count"]==1
    assert call(sim,"memory_delete",{"key":"test.fact"})["result"]["status"]=="deleted"
    assert call(sim,"memory_get",{"key":"test.fact"})["result"]["status"]=="not_found"
    assert store.get(command) is not None
    store.close()

def test_memory_quota_and_secret():
    store=sqlite_store(":memory:")
    memory=MemoryStore(store,(TOKEN,))
    for i in range(MAX_RECORDS):
        assert memory.set(f"k{i}",i)["status"]=="stored"
    assert memory.set("extra",1)["reason_code"]=="MEMORY_QUOTA_EXCEEDED"
    assert memory.set("k0",42)["revision"]==2
    import pytest
    with pytest.raises(ValueError): memory.set("k0",TOKEN)
    store.close()

def test_memory_admin_and_native_tool_loop(tmp_path):
    seen=[]
    def frame(delta=None,finish=None):
        return 'data: '+json.dumps({"choices":[{"delta":delta or {},"finish_reason":finish}]})+'\n\n'
    def upstream(request):
        p=json.loads(request.content);seen.append(p)
        if p["messages"][-1]["role"]=="tool":
            assert json.loads(p["messages"][-1]["content"])["result"]["status"]=="stored"
            return httpx.Response(200,text=frame({"content":"Saved."})+frame(finish="stop")+'data: [DONE]\n\n')
        key=p["messages"][-1]["content"]
        tc={"index":0,"id":"call-"+key,"type":"function","function":{"name":"memory_set","arguments":json.dumps({"key":key,"value":"synthetic fact"})}}
        return httpx.Response(200,text=frame({"tool_calls":[tc]})+frame(finish="tool_calls")+'data: [DONE]\n\n')
    app=create_app(token=TOKEN,model="test",transport=httpx.MockTransport(upstream),event_db=tmp_path/"memory.db")
    from harness.sprint2_cloud import OperatorIngress
    app.add_middleware(OperatorIngress,token=TOKEN)
    path="/api/admin/memory"
    with TestClient(app) as c:
        assert c.get(path).status_code==401
        assert c.post(path+"/delete",json={}).status_code==401
        def save(key):
            response=c.post("/api/chat",headers=HEADERS,json={"message":key,"enabled_tools":list(REGISTRY)})
            assert '"type": "done"' in response.text,response.text
        def page():
            return c.get(path,headers=HEADERS).json()
        save("first")
        old=page()
        assert old["count"]==1
        save("second")
        current=page()
        assert current["count"]==2
        assert c.post(path+"/delete",headers=HEADERS,json={"mode":"all","snapshot":old["snapshot"],"confirm":"DELETE ALL"}).status_code==409
        assert c.post(path+"/delete",headers=HEADERS,json={"mode":"selected","snapshot":current["snapshot"],"ids":[old["items"][0]["id"]],"confirm":"DELETE SELECTED"}).json()=={"deleted":1}
        left=page()
        assert left["count"]==1
        assert c.post(path+"/delete",headers=HEADERS,json={"mode":"all","snapshot":left["snapshot"],"confirm":"DELETE ALL"}).json()=={"deleted":1}
        assert page()["count"]==0
        assert c.get("/api/admin/events",headers=HEADERS).json()["count"]==1
