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
    return c.get("date_precision") in {"month","day"} and _parse(c.get("asserted_as_of")) and not meta.get("refs") and not any(m in {"hypothetical", "quoting-other", "retrospective", "speculative", "humorous"} for m in meta.get("modes", []))
def _tokens(s):
    words={x for x in re.findall(r"[a-z]{4,}", s.casefold()) if x not in {"with","that","this","when","from","into","should"}}
    return {re.sub(r"(ing|ed|s)$", "", x) if len(x)>5 else x for x in words}
def _continuous(a,b):
    # A topic alone is not a position. Require meaningful lexical continuity.
    x,y=_tokens(a.get("stance", "")),_tokens(b.get("stance", ""))
    shared=x & y
    return bool(x and y and (len(shared) >= 2 or len(shared)/min(len(x),len(y)) >= .35 or any(len(token) >= 6 for token in shared)))
def _metadata(c):
    try: return json.loads(c.get("notes") or "{}")
    except (TypeError, ValueError): return {}
def _truthy(value):
    # Extraction metadata may arrive as a bool or a JSON-ish string; "false" is false.
    if isinstance(value, str): return value.strip().casefold() in {"true", "1", "yes"}
    return bool(value)
def _change_marker(c):
    # Markers are extraction metadata, never vocabulary inferred from the corpus.
    return _truthy(_metadata(c).get("change_marker", False))
def _sources(c):
    found = _metadata(c).get("sources")
    return frozenset(found if found else (e.get("source_id") for e in c.get("evidence", [])))
def _claim_signature(c):
    qualifiers=tuple(sorted((q.get("kind"), q.get("governs"), re.sub(r"\W+", " ", q.get("text", "").casefold()).strip()) for q in c.get("qualifiers", [])))
    return (_tokens(c.get("stance", "")), qualifiers)
def cluster_mentions(mentions,generation=1):
    groups=defaultdict(list)
    for m in mentions:
        if m.get("speaker_role","asserts") not in {"asserts"}: continue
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
        marker=any(_truthy(m.get("change_marker")) for m in ms); sources=sorted({m["evidence"]["source_id"] for m in ms})
        metadata=json.dumps({"modes":modes,"refs":refs,"roles":roles,"change_marker":marker,"sources":sources},sort_keys=True,separators=(",",":"))
        out.append({"id":_id("clm",fp),"topic":topic,"type":"position","stance":ms[0]["stance_fragment"],"reasoning":ms[0].get("reasoning_fragment") or "","qualifiers":sorted(qm.values(),key=lambda q:(q["kind"],q["text"])),"basis":"documented" if any(_mode(m) in {"asserted","hedged"} for m in ms) else "inferred","lifecycle":"current","review":"pending","tier":"T1" if len(ms)>=3 else "T2","privacy":"author-only","asserted_as_of":dates[-1] if dates else None,"date_precision":ms[-1].get("date_precision","unknown"),"valid_from":dates[0] if dates else None,"valid_to":None,"relations":[],"mention_ids":[m["id"] for m in ms],"mention_count":len(ms),"source_spread":spread,"first_seen":dates[0] if dates else None,"last_seen":dates[-1] if dates else None,"qualifier_variance":variance,"evidence":ev,"fingerprint":fp,"lineage":{"prior_ids":[],"match_score":0.0,"match_kind":"new"},"derived":{"mention_count":len(ms),"source_spread":spread,"recency":dates[-1] if dates else None,"qualifier_variance":variance,"speaker_min_confidence":min(m.get("speaker_confidence",0) for m in ms),"anchor_resolved":True,"modality_mix":{x:1 for x in modes},"importance":0.0},"notes":metadata})
    return out
def _adjacent_edge(old, new):
    """Edge between claims in *consecutive* date groups (never skips a group)."""
    confident = min(old.get("derived", {}).get("speaker_min_confidence", 0),
                    new.get("derived", {}).get("speaker_min_confidence", 0)) >= .8
    safe = bool(confident and _eligible(old) and _eligible(new)
                and _parse(old["asserted_as_of"]) < _parse(new["asserted_as_of"])
                and {_mode(old), _mode(new)} <= {"asserted", "hedged"})
    # Only a change marker (extraction metadata) can turn a safe edge into evolution.
    evolution = safe and _change_marker(new)
    # Same normalised signature under a different stance text is a restatement,
    # recorded as a non-superseding refinement.
    return {"from": old["id"], "to": new["id"], "relation": "evolution" if evolution else "refines",
            "auto_supersede": evolution, "confirmed": False}

def position_timelines(claims, confirmed_fingerprints=None):
    """Build one position timeline per topic.

    Edge rules (all deterministic, no corpus vocabulary):
    * Claims are grouped by parsed date. Edges join claims only in *consecutive*
      date groups, and only when lexically continuous. No edge skips a group and
      change markers never bridge claims; `evolution` needs a metadata change
      marker plus every supersession gate (see `_adjacent_edge`).
    * Same-date claims are concurrent and never supersede. Concurrent claims that share
      a source are co-held (no edge). Continuous concurrent claims from entirely
      disjoint sources cannot be ordered by date, so they get an author-held
      `refines` tie edge; its direction is canonical by claim id, not temporal.
    * `returns-to` is VERBATIM-ONLY: one cluster (identical normalised stance)
      with mentions on both sides of a later-dated claim that is not a lexical
      refinement of it. Reworded returns are NOT detected; they surface as
      unrelated claims or `refines`, never as an auto-supersession.
    """
    out=[]
    for topic in sorted({c["topic"] for c in claims}):
        cs=sorted((c for c in claims if c["topic"]==topic),key=lambda c:(_parse(c.get("asserted_as_of")) or date.max,c["id"]))
        groups=[]
        for c in cs:
            d=_parse(c.get("asserted_as_of"))
            if groups and groups[-1][0]==d: groups[-1][1].append(c)
            else: groups.append((d,[c]))
        edges=[]
        for d,members in groups:
            if d is None: continue
            for i,a in enumerate(members):
                for b in members[i+1:]:
                    if _continuous(a,b) and not (_sources(a) & _sources(b)):
                        edges.append({"from":a["id"],"to":b["id"],"relation":"refines","auto_supersede":False,"confirmed":False,"author_hold":True,"tie":True})
        for (_,olds),(_,news) in zip(groups,groups[1:]):
            for old in olds:
                for new in news:
                    if _continuous(old,new): edges.append(_adjacent_edge(old,new))
        for claim in cs:
            first,last=_parse(claim.get("first_seen")),_parse(claim.get("last_seen"))
            if not (first and last and first<last): continue
            departures=[m for m in cs if m["id"]!=claim["id"] and _parse(m.get("asserted_as_of")) and first<_parse(m["asserted_as_of"])<last and not _continuous(claim,m)]
            if not departures: continue
            latest=max(_parse(m["asserted_as_of"]) for m in departures)
            for m in departures:
                if _parse(m["asserted_as_of"])==latest:
                    edges.append({"from":m["id"],"to":claim["id"],"relation":"returns-to","auto_supersede":False,"confirmed":False,"author_hold":True})
        t={"id":_id("tl",topic),"topic":topic,"claim_ids":[c["id"] for c in cs],"edges":edges,"confirmed":False}; t["fingerprint"]=_id("tl",json.dumps({"topic":topic,"claims":cs,"edges":edges},sort_keys=True)); t["confirmed"]=t["fingerprint"] in (confirmed_fingerprints or set()); out.append(t)
    return out
