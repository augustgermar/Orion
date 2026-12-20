from __future__ import annotations
import hashlib, json, re
from collections import defaultdict
from datetime import date

def _id(p,v): return f"{p}_{hashlib.sha256(v.encode()).hexdigest()[:12]}"
def _parse(s):
    try: return date.fromisoformat(s + ("-01" if len(s)==7 else "-01-01" if len(s)==4 else ""))
    except (TypeError,ValueError): return None
def _mode(c):
    try: modes=json.loads(c.get("notes") or "{}").get("modes", [])
    except (TypeError, ValueError): modes=[]
    modes=modes or [c.get("modality",{}).get("mode",c.get("mode","asserted"))]
    return modes[0] if len(modes)==1 else "mixed"
def _eligible(c):
    try: meta=json.loads(c.get("notes") or "{}")
    except (TypeError, ValueError): meta={}
    return c.get("date_precision") in {"month","day"} and _parse(c.get("asserted_as_of")) and not meta.get("refs")
def _tokens(s): return {x for x in re.findall(r"[a-z]{4,}", s.casefold()) if x not in {"with","that","this","when","from","into","should"}}
def _continuous(a,b):
    # A topic alone is not a position. Require meaningful lexical continuity.
    x,y=_tokens(a.get("stance", "")),_tokens(b.get("stance", ""))
    return bool(x and y and (len(x & y) >= 2 or len(x & y)/min(len(x),len(y)) >= .35))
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
        dates=sorted({m.get("asserted_as_of") for m in ms if m.get("asserted_as_of")}); spread=len({m["evidence"]["source_id"] for m in ms}); variance=any(len(q["mention_ids"])<len(ms) for q in qm.values()); fp=_id("fp",topic+"|"+ms[0]["stance_fragment"])
        ev=[]
        for m in ms[:5]:
            e=dict(m["evidence"]); e.setdefault("role",m.get("speaker_role","asserts")); e.setdefault("speaker",m.get("speaker","author")); ev.append(e)
        modes=sorted({_mode(m) for m in ms}); refs=sorted({m.get("refers_to_period") for m in ms if m.get("refers_to_period")}); roles=sorted({m.get("speaker_role","asserts") for m in ms})
        metadata=json.dumps({"modes":modes,"refs":refs,"roles":roles},sort_keys=True,separators=(",",":"))
        content={"topic":topic,"stance":ms[0]["stance_fragment"],"reasoning":ms[0].get("reasoning_fragment") or "","qualifiers":sorted(qm.values(),key=lambda q:(q["kind"],q["text"])),"dates":dates,"modes":modes,"refs":refs,"roles":roles,"edges":[]}
        fp=_id("fp",json.dumps(content,sort_keys=True,separators=(",",":")))
        out.append({"id":_id("clm",fp),"topic":topic,"type":"position","stance":ms[0]["stance_fragment"],"reasoning":ms[0].get("reasoning_fragment") or "","qualifiers":sorted(qm.values(),key=lambda q:(q["kind"],q["text"])),"basis":"documented" if any(_mode(m) in {"asserted","hedged"} for m in ms) else "inferred","lifecycle":"current","review":"pending","tier":"T1" if len(ms)>=3 else "T2","privacy":"author-only","asserted_as_of":dates[-1] if dates else None,"date_precision":ms[-1].get("date_precision","unknown"),"valid_from":dates[0] if dates else None,"valid_to":None,"relations":[],"mention_ids":[m["id"] for m in ms],"mention_count":len(ms),"source_spread":spread,"first_seen":dates[0] if dates else None,"last_seen":dates[-1] if dates else None,"qualifier_variance":variance,"evidence":ev,"fingerprint":fp,"lineage":{"prior_ids":[],"match_score":0.0,"match_kind":"new"},"derived":{"mention_count":len(ms),"source_spread":spread,"recency":dates[-1] if dates else None,"qualifier_variance":variance,"speaker_min_confidence":min(m.get("speaker_confidence",0) for m in ms),"anchor_resolved":True,"modality_mix":{x:sum(_mode(m)==x for m in ms) for x in modes},"importance":0.0},"notes":metadata})
    return out
def position_timelines(claims, confirmed_fingerprints=None):
    out=[]
    for topic in sorted({c["topic"] for c in claims}):
        cs=sorted((c for c in claims if c["topic"]==topic),key=lambda c:(_parse(c.get("asserted_as_of")) or date.max,c["id"])); edges=[]
        for old,new in zip(cs,cs[1:]):
            continuous=_continuous(old,new)
            confident=min(old.get("derived",{}).get("speaker_min_confidence",0),new.get("derived",{}).get("speaker_min_confidence",0)) >= .8
            safe=bool(continuous and confident and _eligible(old) and _eligible(new) and _parse(old["asserted_as_of"]) < _parse(new["asserted_as_of"]) and {_mode(old),_mode(new)} <= {"asserted","hedged"})
            if continuous:
                relation="evolution" if safe else "refines"
                edges.append({"from":old["id"],"to":new["id"],"relation":relation,"auto_supersede":safe,"confirmed":False})
        t={"id":_id("tl",topic),"topic":topic,"claim_ids":[c["id"] for c in cs],"edges":edges,"confirmed":False}; t["fingerprint"]=_id("tl",json.dumps({"topic":topic,"claims":cs,"edges":edges},sort_keys=True)); t["confirmed"]=t["fingerprint"] in (confirmed_fingerprints or set()); out.append(t)
    return out
