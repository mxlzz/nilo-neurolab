"""NC-C2 isolated administrative adapter. Not a Nilo integration."""
import json
import math
import sqlite3
from neurocore.api_v1 import Config, NeuroCore

CONFIG = Config(("external", "internal"), ("choice",), ("rest", "wait"), 8)
STATUSES = ("verified_success", "verified_failure", "precondition_failed", "no_evaluable", "interrupted")

def canonical(x):
    return json.dumps(x, sort_keys=True, separators=(",", ":"), allow_nan=False)

def require(ok, message="invalid fixture event"):
    if not ok:
        raise ValueError(message)

class Adapter:
    """Single-owner actor. Durable fixture state and journal in one SQLite transaction."""
    def __init__(self, path, actor, seed):
        self.actor = actor
        self.core = NeuroCore(CONFIG, seed)
        self.db = sqlite3.connect(path)
        self.db.execute("CREATE TABLE IF NOT EXISTS states(actor TEXT PRIMARY KEY, payload TEXT NOT NULL)")
        self.db.execute("CREATE TABLE IF NOT EXISTS events(actor TEXT, eid TEXT, event TEXT, answer TEXT, PRIMARY KEY(actor,eid))")
        self.admin = {"version": "NC-C2", "actor": actor, "counter": 0, "pending": None, "effects": 0}
        row = self.db.execute("SELECT payload FROM states WHERE actor=?", (actor,)).fetchone()
        if row:
            self.load(row[0])
        else:
            self.db.execute("INSERT INTO states VALUES (?,?)", (actor, self.snapshot()))
            self.db.commit()

    def snapshot(self):
        return canonical({"admin": self.admin, "core": self.core.snapshot()})

    def load(self, payload):
        data = json.loads(payload)
        require(data["admin"]["actor"] == self.actor and data["admin"]["version"] == "NC-C2")
        self.core.restore(data["core"])
        self.admin = data["admin"]

    def close(self):
        self.db.close()

    def advance_to(self, minute):
        require(type(minute) is int and self.core.tick <= minute <= self.core.tick + 10000, "clock")
        p = self.admin["pending"]
        require(not p or (p["result"] is None and minute <= p["start"] + 30), "pending clock")
        self.core.advance(minute - self.core.tick)

    def dispatch(self, e):
        k = e["kind"]
        p = self.admin["pending"]
        if k == "observe":
            minute = e["minute"]
            require(type(minute) is int and minute > self.core.tick, "observe clock")
            token = tuple(e["token"])
            require(token[0] != "cue" or p is None, "administrative pending")
            self.advance_to(minute - 1)
            require(not p or minute <= p["start"] + 30, "pending clock")
            self.core.observe(token, minute)
        elif k == "advance":
            self.advance_to(e["minute"])
        elif k == "clock_metadata":
            return {"ignored": "wall clock"}
        elif k == "learning":
            require(p is None, "administrative pending")
            self.core.set_learning(e["enabled"])
        elif k == "decide":
            require(p is None, "administrative pending")
            action = self.core.decide()
            self.admin["counter"] += 1
            aid = self.actor + ":" + str(self.admin["counter"])
            self.admin["pending"] = {"id": aid, "op": action, "start": self.core.tick, "result": None, "reward": None}
            return {"action_id": aid, "op": action, "minutes": 30}
        elif k == "result":
            if e["origin"] != "core" or p is None or e["action_id"] != p["id"]:
                return {"ignored": "foreign or stale"}
            require(p["result"] is None and e["op"] == p["op"], "result duplicate or wrong action")
            status = e["status"]
            require(status in STATUSES, "status")
            minute = e["minute"]
            require(type(minute) is int and (minute == p["start"] + 30 or status == "interrupted"), "duration")
            self.advance_to(minute)
            require(type(e["consequence"]) is bool and type(e["feedback"]) is bool, "signal flags")
            measured = status in STATUSES[:2] and type(e["measurement_id"]) is str and bool(e["measurement_id"])
            delta = e["delta"]
            require(not measured or (type(delta) in (int, float) and math.isfinite(delta)), "measurement")
            p["result"] = status
            if measured:
                self.admin["effects"] += 1
                sign = (delta > 0) - (delta < 0)
                if self.core.inspect()["learning"]:
                    if e["consequence"]:
                        self.core.consequence(sign + 1)
                    if e["feedback"]:
                        p["reward"] = sign
            return {"measured": measured, "consequence": self.core.inspect()["consequence_received"], "reward": p["reward"]}
        elif k == "finish":
            require(p is not None and p["result"] is not None and e["action_id"] == p["id"], "finish order")
            if self.core.inspect()["learning"]:
                if p["reward"] is None:
                    self.core.finish_without_feedback()
                else:
                    self.core.feedback(p["reward"])
            self.admin["pending"] = None
        else:
            raise ValueError("unknown event")
        return None

    def apply(self, e, fault=False):
        """Exact idempotence for retries; rollback memory and DB before commit."""
        eid = e["eid"]
        require(type(eid) is str and bool(eid), "event id")
        encoded = canonical(e)
        before = self.snapshot()
        self.db.execute("BEGIN IMMEDIATE")
        try:
            stored = self.db.execute("SELECT payload FROM states WHERE actor=?", (self.actor,)).fetchone()[0]
            require(stored == before, "stale owner")
            row = self.db.execute("SELECT event,answer FROM events WHERE actor=? AND eid=?", (self.actor, eid)).fetchone()
            if row:
                require(row[0] == encoded, "conflicting event id")
                self.db.rollback()
                return json.loads(row[1])
            answer = self.dispatch(e)
            self.db.execute("INSERT INTO events VALUES (?,?,?,?)", (self.actor, eid, encoded, canonical(answer)))
            self.db.execute("UPDATE states SET payload=? WHERE actor=?", (self.snapshot(), self.actor))
            if fault:
                raise sqlite3.OperationalError("injected precommit failure")
            self.db.commit()
            return answer
        except BaseException:
            self.db.rollback()
            if self.snapshot() != before:
                self.load(before)
            raise

    def journal(self):
        return self.db.execute("SELECT eid,event,answer FROM events WHERE actor=? ORDER BY rowid", (self.actor,)).fetchall()
