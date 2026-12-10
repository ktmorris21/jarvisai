"""Bounded model-managed key/value memory, separate from diagnostic evidence."""
import json
import hashlib
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4
from pydantic import BaseModel, ConfigDict, Field, model_validator
from .sprint1_inspector import snapshot
from .sprint2_admin import Conflict, DeleteEvents

TABLE = "jarvis_model_memory_v1"
MAX_RECORDS = 256
MAX_VALUE_BYTES = 4096
FIELDS = ("id","memory_key","value_json","created_at","updated_at","revision")

class MemoryKey(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    key: str = Field(min_length=1,max_length=100,pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_.:-]*$")

class MemorySet(MemoryKey):
    value: Any = Field(..., description="JSON value containing a useful memory, not credentials or raw sensor logs.")
    @model_validator(mode="after")
    def bounded(self):
        try:
            raw=json.dumps(self.value,ensure_ascii=False,allow_nan=False)
            if len(raw.encode()) > MAX_VALUE_BYTES:
                raise ValueError("Memory value exceeds byte limit")
        except (TypeError, RecursionError, UnicodeError) as exc:
            raise ValueError("Invalid memory value") from exc
        return self

class MemoryList(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    prefix: str = Field(default="",max_length=100,pattern=r"^[a-zA-Z0-9_.:-]*$")
    offset: int = Field(default=0,ge=0,le=MAX_RECORDS)
    limit: int = Field(default=20,ge=1,le=50)

class MemoryStore:
    def __init__(self, store, secrets=()):
        self.db=store.connection
        self.backend=store.backend
        self.p=store.placeholder
        self.secrets=tuple(s for s in secrets if s and len(s)>=16)
        with self.db:
            self.db.execute(f"""CREATE TABLE IF NOT EXISTS {TABLE} (
                id TEXT PRIMARY KEY, memory_key TEXT NOT NULL UNIQUE, value_json TEXT NOT NULL,
                created_at TEXT NOT NULL, updated_at TEXT NOT NULL, revision INTEGER NOT NULL)""")

    @staticmethod
    def record(row):
        if row is None:
            return None
        d=dict(zip(FIELDS,row))
        d["key"]=d.pop("memory_key")
        d["value"]=json.loads(d.pop("value_json"))
        return d

    def lock(self):
        if self.backend=="postgresql":
            self.db.execute(f"LOCK TABLE {TABLE} IN SHARE ROW EXCLUSIVE MODE")

    def get(self,key):
        with self.db:
            row=self.db.execute(f"SELECT {','.join(FIELDS)} FROM {TABLE} WHERE memory_key={self.p}",(key,)).fetchone()
        return self.record(row)

    def set(self,key,value):
        raw=json.dumps(value,ensure_ascii=False,allow_nan=False)
        if len(raw.encode())>MAX_VALUE_BYTES or any(s in key or s in raw for s in self.secrets):
            raise ValueError("Memory value too large or contains known credentials")
        # Reject obvious credential fields/text instead of storing redacted fragments.
        if snapshot(value,self.secrets)!=value:
            raise ValueError("Do not store credentials or raw reasoning")
        stamp=datetime.now(timezone.utc).isoformat()
        with self.db:
            self.lock()
            row=self.db.execute(f"SELECT id FROM {TABLE} WHERE memory_key={self.p}",(key,)).fetchone()
            if row is None:
                if self.db.execute(f"SELECT COUNT(*) FROM {TABLE}").fetchone()[0]>=MAX_RECORDS:
                    return {"status":"rejected","reason_code":"MEMORY_QUOTA_EXCEEDED"}
                self.db.execute(f"INSERT INTO {TABLE} ({','.join(FIELDS)}) VALUES ({','.join([self.p]*6)})",
                                (uuid4().hex,key,raw,stamp,stamp,1))
            else:
                self.db.execute(f"UPDATE {TABLE} SET value_json={self.p},updated_at={self.p},revision=revision+1 WHERE memory_key={self.p}",(raw,stamp,key))
            updated=self.db.execute(f"SELECT {','.join(FIELDS)} FROM {TABLE} WHERE memory_key={self.p}",(key,)).fetchone()
        record=self.record(updated)
        return {"status":"stored","key":key,"revision":record["revision"],"updated_at":record["updated_at"]}

    def delete(self,key):
        with self.db:
            count=self.db.execute(f"DELETE FROM {TABLE} WHERE memory_key={self.p}",(key,)).rowcount
        return {"status":"deleted" if count else "not_found","key":key}

    def rows(self):
        return self.db.execute(f"SELECT {','.join(FIELDS)} FROM {TABLE} ORDER BY updated_at DESC,id DESC LIMIT {MAX_RECORDS+1}").fetchall()

    def list(self,args):
        with self.db:
            rows=self.db.execute(f"SELECT id,memory_key,created_at,updated_at,revision FROM {TABLE} ORDER BY updated_at DESC,id DESC LIMIT {MAX_RECORDS+1}").fetchall()
        if len(rows)>MAX_RECORDS:
            raise RuntimeError("Memory quota exceeded")
        rows=[r for r in rows if r[1].startswith(args.prefix)]
        return {"count":len(rows),"offset":args.offset,"limit":args.limit,"items":[dict(zip(("id","key","created_at","updated_at","revision"),r)) for r in rows[args.offset:args.offset+args.limit]]}

    @staticmethod
    def fingerprint(rows):
        return hashlib.sha256("\n".join(sorted(f"{r[0]}:{r[5]}" for r in rows)).encode()).hexdigest()

    def admin_page(self,offset,limit):
        with self.db:
            rows=self.rows()
        if len(rows)>MAX_RECORDS:
            raise RuntimeError("Memory quota exceeded")
        return {"table":TABLE,"count":len(rows),"offset":offset,"limit":limit,
                "snapshot":self.fingerprint(rows),"items":[self.record(r) for r in rows[offset:offset+limit]]}

    def admin_delete(self,request):
        with self.db:
            self.lock()
            rows=self.rows()
            if len(rows)>MAX_RECORDS or self.fingerprint(rows)!=request.snapshot:
                raise Conflict("Memory changed; reload before deleting")
            if request.mode=="all":
                result=self.db.execute(f"DELETE FROM {TABLE}")
                expected=len(rows)
            else:
                result=self.db.execute(f"DELETE FROM {TABLE} WHERE id IN ({','.join([self.p]*len(request.ids))})",tuple(request.ids))
                expected=len(request.ids)
            if result.rowcount!=expected:
                raise Conflict("Selected memories changed")
            return result.rowcount

class DeleteMemory(DeleteEvents):
    # Selected deletion also needs revision-sensitive snapshot, unlike immutable events.
    @model_validator(mode="after")
    def check_selection(self):
        import re
        if not self.snapshot:
            raise ValueError("Current memory snapshot required")
        if self.mode=="all":
            if self.ids or self.confirm!="DELETE ALL":
                raise ValueError("Confirm bulk deletion")
        elif self.confirm!="DELETE SELECTED" or not self.ids or len(set(self.ids))!=len(self.ids) or any(not re.fullmatch(r"[a-f0-9]{32}",x) for x in self.ids):
            raise ValueError("Select valid records and confirm")
        return self
