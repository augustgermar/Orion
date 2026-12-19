from __future__ import annotations
import hashlib, json, re
from collections import defaultdict
from datetime import date

def _id(p,v): return f"{p}_{hashlib.sha256(v.encode()).hexdigest()[:12]}"
def _parse(s):
    try: return date.fromisoformat(s + ("-01" if len(s)==7 else "-01-01" if len(s)==4 else ""))
    except (TypeError,ValueError): return None
def _mode(c): return c.get("modality",{}).get("mode",c.get("mode","asserted"))
def _eligible(c): return c.get("date_precision") in {"month","day"} and _parse(c.get("asserted_as_of")) and not c.get("refers_to_period")
def cluster_mentions(mentions,generation=1):
    groups=defaultdict(list)
    for m in mentions:
        if m.get("speaker_role","asserts") not in {"asserts","assents"}: continue
        groups[(m["topic_key"],re.sub(r"\W+"," ",m["stance_fragment"].casefold()).strip())].append(m)
    out=[]
    for (topic,_),ms in sorted(groups.items()):
        ms=sorted(ms,key=lambda x:x["id"]); qm={}
        for m in ms:
            for q in m.get("qualifiers",[]): qm.setdefault((q["text"].casefold(),q["kind"],q["governs"]),{"text":q["text"],"kind":q["kind"],"governs":q["governs"],"mention_ids":[]})["mention_ids"].append(m["id"])
        for q in qm.values(): q["scope"]="always" if len(q["mention_ids"])==len(ms) else ("most" if len(q["mention_ids"])>len(ms)/2 else "some-sources")
        dates=[m.get("asserted_as_of") for m in ms if m.get("asserted_as_of")]; spread=len({m["evidence"]["source_id"] for m in ms}); variance=any(len(q["mention_ids"])<len(ms) for q in qm.values()); fp=_id("fp",topic+"|"+ms[0]["stance_fragment"])
        ev=[]
        for m in ms[:5]:
            e=dict(m["evidence"]); e.setdefault("role",m.get("speaker_role","asserts")); e.setdefault("speaker",m.get("speaker","author")); ev.append(e)
        out.append({"id":_id("clm",fp),"topic":topic,"type":"position","stance":ms[0]["stance_fragment"],"reasoning":ms[0].get("reasoning_fragment") or "","qualifiers":sorted(qm.values(),key=lambda q:(q["kind"],q["text"])),"basis":"documented" if any(_mode(m) in {"asserted","hedged"} for m in ms) else "inferred","lifecycle":"current","review":"pending","tier":"T1" if len(ms)>=3 else "T2","privacy":"author-only","asserted_as_of":dates[-1] if dates else None,"date_precision":ms[-1].get("date_precision","unknown"),"valid_from":dates[0] if dates else None,"valid_to":None,"relations":[],"mention_ids":[m["id"] for m in ms],"mention_count":len(ms),"source_spread":spread,"first_seen":min(dates) if dates else None,"last_seen":max(dates) if dates else None,"qualifier_variance":variance,"evidence":ev,"fingerprint":fp,"lineage":{"prior_ids":[],"match_score":0.0,"match_kind":"new"},"derived":{"mention_count":len(ms),"source_spread":spread,"recency":dates[-1] if dates else None,"qualifier_variance":variance,"speaker_min_confidence":min(m.get("speaker_confidence",0) for m in ms),"anchor_resolved":True,"modality_mix":{},"importance":0.0},"notes":""})
    return out
def position_timelines(claims):
    out=[]
    for topic in sorted({c["topic"] for c in claims}):
        cs=sorted((c for c in claims if c["topic"]==topic),key=lambda c:(_parse(c.get("asserted_as_of")) or date.max,c["id"])); edges=[]
        for old,new in zip(cs,cs[1:]):
            safe=bool(_eligible(old) and _eligible(new) and _parse(old["asserted_as_of"]) < _parse(new["asserted_as_of"]) and {_mode(old),_mode(new)} <= {"asserted","hedged"})
            edges.append({"from":old["id"],"to":new["id"],"relation":"evolution" if safe else ("refines" if "hypothetical" in {_mode(old),_mode(new)} else "contrasts_with"),"auto_supersede":safe,"confirmed":False})
        t={"id":_id("tl",topic),"topic":topic,"claim_ids":[c["id"] for c in cs],"edges":edges,"confirmed":False}; t["fingerprint"]=_id("tl",json.dumps(t,sort_keys=True)); out.append(t)
    return out
