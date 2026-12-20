from __future__ import annotations
import copy,json,random
from datetime import datetime,timezone
from pathlib import Path
class ReviewError(ValueError): pass
def _now(): return datetime.now(timezone.utc).isoformat().replace('+00:00','Z')
CANARY_KINDS=('reversed-qualifier','misattributed','superseded-as-current')
def _perturb(claim,kind):
 # Known-bad copy of a real claim (SPEC 5.4). The source claim is never touched.
 x=copy.deepcopy(claim); x['id']='canary_'+x['id']; x['canary_kind']=kind; x['canary_expected']='reject'
 if kind=='reversed-qualifier':
  if x.get('qualifiers'):
   for q in x['qualifiers']: q['text']='the opposite of: '+q['text']
  else: x['qualifiers']=[{'text':'this never applies','kind':'exception','governs':'stance','mention_ids':[]}]
 elif kind=='misattributed':
  for e in x.get('evidence',[]): e['role']='context'; e['speaker']='interviewer'
  if not x.get('evidence'): x['evidence']=[{'role':'context','speaker':'interviewer'}]
 else: x['lifecycle']='current'; x['valid_to']='1999-01'
 return x
class ReviewQueue:
 def __init__(self,claims,*,actor='author',canary_rate=.04,seed=10,budget_hours=20,generation=1):
  if actor not in {'author','editor'}: raise ReviewError('actor must be author or editor')
  self.claims=list(claims); self.actor=actor; self.events=[]; self.canary_events=[]; self.budget_hours=budget_hours; self.generation=generation; self.canaries=[]; rng=random.Random(seed)
  n=round(len(self.claims)*min(.05,max(.03,canary_rate))) if len(self.claims)>=20 else 0
  for i,c in enumerate(rng.sample(self.claims,n)):
   self.canaries.append(_perturb(c,CANARY_KINDS[i%len(CANARY_KINDS)]))
 def start_session(self,session_id,*,started_at=None): self.session={'session_id':session_id,'started_at':started_at or _now(),'decisions':0}
 def decide(self,claim_id,action,*,dwell_seconds=0,evidence_expanded=False,note='',edit=None):
  c=next((x for x in self.claims if x['id']==claim_id),None)
  if c is None:
   canary=next((x for x in self.canaries if x['id']==claim_id),None)
   if canary is not None:
    caught=action=='reject'; self.canary_events.append({'generation':self.generation,'claim_id':claim_id,'canary':True,'canary_kind':canary['canary_kind'],'action':action,'caught':caught,'timestamp':_now()}); return canary
  if c is None or action not in {'adopt','edit','reject'}: raise ReviewError('unknown claim or action')
  if self.actor=='editor' and action in {'adopt','edit'} and c.get('type') in {'position','framework','advice-pattern'}: raise ReviewError('editor cannot adopt or edit author positions')
  before=copy.deepcopy(c)
  if action=='edit':
   if not isinstance(edit,dict): raise ReviewError('edit payload required')
   c.update(edit); c['basis']='author-asserted'; c['review']='edited-pending-confirm'
  else: c['review']='adopted' if action=='adopt' else 'rejected'
  self.events.append({'generation':self.generation,'claim_id':claim_id,'tier':c.get('tier','unknown'),'action':action,'actor':self.actor,'timestamp':_now(),'dwell_seconds':dwell_seconds,'evidence_expanded':evidence_expanded,'note':note,'prior_version':before if action=='edit' else None})
  return c
 def confirm_timeline(self,timeline,*,confirmed_by='author',cache_path=None):
  if confirmed_by!='author': raise ReviewError('only author confirms timelines')
  if not timeline.get('fingerprint'): raise ReviewError('timeline fingerprint is required')
  rec={'fingerprint':timeline['fingerprint'],'confirmed':True,'confirmed_by':confirmed_by,'timestamp':_now()}; timeline['confirmed']=True
  if cache_path:
   p=Path(cache_path); p.parent.mkdir(parents=True,exist_ok=True)
   with p.open('a') as f: f.write(json.dumps(rec,sort_keys=True)+'\n')
  return rec
 @staticmethod
 def confirmed_fingerprints(cache_path):
  p=Path(cache_path)
  if not p.exists(): return set()
  found=set()
  for line in p.read_text().splitlines():
   try:
    r=json.loads(line)
    if r.get('confirmed'): found.add(r['fingerprint'])
   except (ValueError, KeyError): pass
  return found
 def report(self):
  d=len(self.events); by={}
  for e in self.events: by.setdefault(e.get('tier','unknown'),[]).append(e['dwell_seconds'])
  rate=sum(e['caught'] for e in self.canary_events)/len(self.canary_events) if self.canary_events else None; tiers={t:sum(c.get('review')=='pending' and c.get('tier')==t for c in self.claims) for t in {'T1','T2','T3'}}
  return {'decisions':d,'seconds_per_decision':sum(e['dwell_seconds'] for e in self.events)/(d or 1),'seconds_per_decision_by_tier':{k:sum(v)/len(v) for k,v in by.items()},'edit_rate':sum(e['action']=='edit' for e in self.events)/(d or 1),'reject_rate':sum(e['action']=='reject' for e in self.events)/(d or 1),'evidence_expansion_rate':sum(e['evidence_expanded'] for e in self.events)/(d or 1),'mention_to_claim_compression_ratio':sum(c.get('mention_count',1) for c in self.claims)/(len(self.claims) or 1),'claims_remaining':sum(c.get('review')=='pending' for c in self.claims),'burn_down_by_tier':tiers,'budget_hours':self.budget_hours,'budget_signal': 'within-budget' if sum(e['dwell_seconds'] for e in self.events)/3600 <= self.budget_hours else 'over-budget','session_length_seconds':sum(e['dwell_seconds'] for e in self.events),'break_suggested':sum(e['dwell_seconds'] for e in self.events)>=900,'canary_count':len(self.canaries),'canary_decisions':len(self.canary_events),'canary_catch_rate':rate,'slow_down_prompt':bool(self.canary_events and rate<1)}
 def write_events(self,path):
  p=Path(path); p.parent.mkdir(parents=True,exist_ok=True)
  existing=p.read_text().splitlines() if p.exists() else []
  seen=set(existing)
  with p.open('a') as f:
   for e in self.events+self.canary_events:
    line=json.dumps(e,sort_keys=True)
    if line not in seen:
     f.write(line+'\n'); seen.add(line)
