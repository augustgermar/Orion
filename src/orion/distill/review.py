from __future__ import annotations
import json, random, time
from pathlib import Path

class ReviewError(ValueError): pass

class ReviewQueue:
    def __init__(self, claims, *, actor="author", canary_rate=.04, seed=10, budget_hours=20):
        self.claims = list(claims); self.actor = actor; self.events=[]; self.session=None
        self.budget_hours=budget_hours; self.rng=random.Random(seed)
        count=max(1, round(len(self.claims)*canary_rate)) if self.claims else 0
        for c in self.claims[:count]:
            c["_canary"] = True
            c["_canary_expected"] = "reject"
    def start_session(self, session_id, *, started_at=None):
        self.session={"session_id":session_id,"started_at":started_at or time.time(),"decisions":0,"canaries":0,"canary_caught":0}
    def decide(self, claim_id, action, *, dwell_seconds=0, evidence_expanded=False, note="", edit=None):
        c=next((x for x in self.claims if x["id"]==claim_id),None)
        if c is None or action not in {"adopt","edit","reject"}: raise ReviewError("unknown claim or action")
        if self.actor == "editor" and action in {"adopt","edit"} and c.get("type") in {"position","framework","advice-pattern"}: raise ReviewError("editor cannot adopt or edit author positions")
        if action=="edit": c.update(edit or {}); c["basis"]="author-asserted"; c["review"]="edited-pending-confirm"
        else: c["review"]="adopted" if action=="adopt" else "rejected"
        canary=bool(c.pop("_canary",False)); expected=c.pop("_canary_expected","reject"); caught=canary and action==expected
        if self.session:
            self.session["decisions"]+=1; self.session["canaries"]+=int(canary); self.session["canary_caught"]+=int(caught)
        self.events.append({"claim_id":claim_id,"action":action,"actor":self.actor,"timestamp":time.time(),"dwell_seconds":dwell_seconds,"evidence_expanded":evidence_expanded,"note":note,"canary":canary,"canary_caught":caught})
        return c
    def report(self):
        decisions=len(self.events); seconds=sum(e["dwell_seconds"] for e in self.events)
        can=[e for e in self.events if e["canary"]]
        return {"decisions":decisions,"seconds_per_decision":seconds/decisions if decisions else 0,"edit_rate":sum(e["action"]=="edit" for e in self.events)/(decisions or 1),"reject_rate":sum(e["action"]=="reject" for e in self.events)/(decisions or 1),"canary_catch_rate":sum(e["canary_caught"] for e in can)/(len(can) or 1),"claims_remaining":sum(c.get("review")=="pending" for c in self.claims),"budget_hours":self.budget_hours}
    def write_events(self, path):
        p=Path(path); p.parent.mkdir(parents=True,exist_ok=True); p.write_text("".join(json.dumps(e,sort_keys=True)+"\n" for e in self.events))
