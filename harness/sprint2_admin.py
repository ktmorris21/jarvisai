"""Operator-only administration of the dedicated Jarvis simulator database."""
import hashlib
import json
from datetime import datetime, timezone
from pydantic import BaseModel, ConfigDict, Field, model_validator
from typing import Literal
from .sprint1_events import FIELDS, TABLE, MAX_EVENTS

RUNTIME_CONTEXT = 16384
DEFAULT_OUTPUT = 2048
PROFILE_TABLE = "jarvis_admin_profile_v1"

class Conflict(Exception):
    pass

class ProfileUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    revision: int = Field(ge=0)
    system_prompt: str = Field(max_length=12000)
    operational_instructions: str = Field(max_length=12000)
    context_window: int = Field(ge=4096, le=RUNTIME_CONTEXT)
    max_output_tokens: int = Field(ge=128, le=4096)

    @model_validator(mode="after")
    def check_budget(self):
        if self.context_window - self.max_output_tokens < 512:
            raise ValueError("Reserve at least 512 tokens for input")
        return self

class DeleteEvents(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    mode: Literal["selected", "all"]
    ids: list[str] = Field(default_factory=list, max_length=100)
    snapshot: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    confirm: Literal["DELETE SELECTED", "DELETE ALL"]

    @model_validator(mode="after")
    def check_selection(self):
        import re
        if self.mode == "selected":
            if self.confirm != "DELETE SELECTED" or not self.ids or self.snapshot is not None:
                raise ValueError("Select records and confirm deletion")
            if len(set(self.ids)) != len(self.ids) or any(not re.fullmatch(r"[a-f0-9]{32}", x) for x in self.ids):
                raise ValueError("Invalid or duplicate command IDs")
        elif self.confirm != "DELETE ALL" or self.ids or not self.snapshot:
            raise ValueError("Bulk deletion requires the current snapshot and confirmation")
        return self

def estimated_input_tokens(payload):
    """Heuristic, not the model tokenizer; includes tools and framing."""
    raw = json.dumps({"messages":payload["messages"], "tools":payload.get("tools",[])},
                     ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return (len(raw) + 1) // 2 + 256

class AdminStore:
    def __init__(self, store, shipped_prompt, shipped_operations):
        self.store = store
        self.db = store.connection
        self.p = store.placeholder
        self.default = {"system_prompt":shipped_prompt, "operational_instructions":shipped_operations,
                        "context_window":RUNTIME_CONTEXT,
                        "max_output_tokens":DEFAULT_OUTPUT}
        with self.db:
            self.db.execute(f"""CREATE TABLE IF NOT EXISTS {PROFILE_TABLE} (
                id INTEGER PRIMARY KEY CHECK (id = 1), revision INTEGER NOT NULL,
                profile TEXT NOT NULL, updated_at TEXT NOT NULL)""")
            self.db.execute(f"INSERT INTO {PROFILE_TABLE} (id,revision,profile,updated_at) "
                            f"VALUES (1,0,{self.p},{self.p}) ON CONFLICT (id) DO NOTHING",
                            (json.dumps(self.default), self.timestamp()))
            # Upgrade existing profile JSON without replacing the operator's persona or budgets.
            row = self.db.execute(f"SELECT revision,profile FROM {PROFILE_TABLE} WHERE id=1").fetchone()
            data = json.loads(row[1])
            if "operational_instructions" not in data:
                data["operational_instructions"] = shipped_operations
                ProfileUpdate(revision=row[0], **data)
                cursor = self.db.execute(
                    f"UPDATE {PROFILE_TABLE} SET revision=revision+1,profile={self.p},updated_at={self.p} "
                    f"WHERE id=1 AND revision={self.p}", (json.dumps(data),self.timestamp(),row[0]))
                if cursor.rowcount != 1:
                    raise Conflict("Profile changed during migration")


    @staticmethod
    def timestamp():
        return datetime.now(timezone.utc).isoformat()

    def profile(self):
        with self.db:
            row = self.db.execute(f"SELECT revision,profile,updated_at FROM {PROFILE_TABLE} WHERE id=1").fetchone()
        if row is None:
            raise RuntimeError("Profile missing")
        data = ProfileUpdate(revision=row[0], **json.loads(row[1])).model_dump()
        return {**data, "updated_at":row[2]}

    def update_profile(self, update):
        data = update.model_dump(exclude={"revision"})
        stamp = self.timestamp()
        with self.db:
            cursor = self.db.execute(
                f"UPDATE {PROFILE_TABLE} SET revision=revision+1, profile={self.p}, updated_at={self.p} "
                f"WHERE id=1 AND revision={self.p}", (json.dumps(data),stamp,update.revision))
            if cursor.rowcount != 1:
                raise Conflict("Profile changed; reload before saving")
        return {**data, "revision":update.revision+1, "updated_at":stamp}

    @staticmethod
    def snapshot(rows):
        return hashlib.sha256("\n".join(sorted(r[0] for r in rows)).encode()).hexdigest()

    def events(self, offset, limit):
        with self.db:
            rows = self.db.execute(f"SELECT {','.join(FIELDS)} FROM {TABLE} "
                                   f"ORDER BY timestamp DESC, command_id DESC LIMIT {MAX_EVENTS+1}").fetchall()
        if len(rows) > MAX_EVENTS:
            raise RuntimeError("Event table exceeds development retention limit")
        return {"table":TABLE, "count":len(rows), "snapshot":self.snapshot(rows),
                "offset":offset, "limit":limit,
                "items":[dict(zip(FIELDS, row)) for row in rows[offset:offset+limit]]}

    def delete_events(self, request):
        with self.db:
            if self.store.backend == "postgresql":
                self.db.execute(f"LOCK TABLE {TABLE} IN SHARE ROW EXCLUSIVE MODE")
            if request.mode == "all":
                rows = self.db.execute(f"SELECT command_id FROM {TABLE} LIMIT {MAX_EVENTS+1}").fetchall()
                if len(rows) > MAX_EVENTS or self.snapshot(rows) != request.snapshot:
                    raise Conflict("Event list changed; reload before deleting all")
                result = self.db.execute(f"DELETE FROM {TABLE}")
                if result.rowcount != len(rows):
                    raise Conflict("Event list changed")
            else:
                result = self.db.execute(
                    f"DELETE FROM {TABLE} WHERE command_id IN ({','.join([self.p]*len(request.ids))})",
                    tuple(request.ids))
                if result.rowcount != len(request.ids):
                    raise Conflict("Selected events changed; reload before deleting")
            count = result.rowcount
        return count
