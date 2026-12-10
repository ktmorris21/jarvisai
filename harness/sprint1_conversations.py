"""Server-owned bounded conversation context, separate from the event store."""
from collections import OrderedDict
from copy import deepcopy
import json
from time import monotonic

MAX_TURNS = 8
MAX_BYTES = 48000
MAX_SESSIONS = 20
TTL = 1800


def encoded_size(value):
    return len(json.dumps(value, ensure_ascii=False).encode("utf-8"))


def without_reasoning(messages):
    return deepcopy([{k:v for k,v in m.items() if k not in ("reasoning", "reasoning_content")} for m in messages])


class Conversations:
    def __init__(self):
        self.sessions = OrderedDict()

    def prune(self):
        now = monotonic()
        for sid, item in list(self.sessions.items()):
            if now - item["touched"] >= TTL:
                del self.sessions[sid]

    def exists(self, sid):
        self.prune()
        return sid in self.sessions

    def open(self, sid, legacy=()):
        self.prune()
        if sid not in self.sessions:
            while len(self.sessions) >= MAX_SESSIONS:
                self.sessions.popitem(last=False)
            self.sessions[sid] = {"turns":list(legacy), "touched":monotonic()}
        self.sessions.move_to_end(sid)
        self.sessions[sid]["touched"] = monotonic()

    def context_groups(self, sid, user):
        turns = list(self.sessions[sid]["turns"])
        # Trim whole exchanges only, preserving all native tool-call/result pairs.
        while turns and encoded_size([m for t in turns for m in t]+[user]) > MAX_BYTES:
            turns.pop(0)
        return turns

    def context(self, sid, user):
        turns = self.context_groups(sid, user)
        return [m for t in turns for m in t], len(turns)

    def complete(self, sid, messages):
        item = self.sessions[sid]
        turn = without_reasoning(messages)
        if encoded_size(turn) > MAX_BYTES:
            item["turns"] = []
            item["touched"] = monotonic()
            return 0, False
        turns = (item["turns"]+[turn])[-MAX_TURNS:]
        while encoded_size([m for t in turns for m in t]) > MAX_BYTES:
            turns.pop(0)
        item["turns"] = turns
        item["touched"] = monotonic()
        return len(turns), True
