import argparse
import sys

from .validate import validate_pack


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="orion-pack", description="Validate an Orion persona pack (SPEC-v0.1 §4).")
    sub = ap.add_subparsers(dest="cmd", required=True)
    v = sub.add_parser("validate", help="validate a pack directory")
    v.add_argument("pack")
    v.add_argument("--strict", action="store_true", help="treat warnings as errors")
    r = sub.add_parser("review", help="apply a review decision to a JSON claim list")
    r.add_argument("claims")
    r.add_argument("claim_id")
    r.add_argument("action", choices=["adopt", "edit", "reject"])
    r.add_argument("--role", choices=["author", "editor"], default="author")
    r.add_argument("--events", default=None)
    r.add_argument("--edit-json", default=None)
    r.add_argument("--dwell-seconds", type=float, default=0)
    r.add_argument("--evidence-expanded", action="store_true")
    t = sub.add_parser("confirm-timeline", help="confirm a detected timeline fingerprint")
    t.add_argument("timeline_json")
    t.add_argument("--claims", required=True, help="current claims JSONL used to recompute the timeline")
    t.add_argument("--cache", required=True)
    t.add_argument("--role", choices=["author","editor"], default="author")
    a = ap.parse_args(argv)
    if a.cmd == "confirm-timeline":
        from orion.distill.review import ReviewQueue
        import json
        try:
            from orion.distill.cluster import position_timelines
            timeline=json.load(open(a.timeline_json))
            claims=[json.loads(x) for x in open(a.claims) if x.strip()]
            current=next((x for x in position_timelines(claims) if x["topic"] == timeline.get("topic")), None)
            if current is None or current["fingerprint"] != timeline.get("fingerprint"):
                raise ValueError("timeline fingerprint does not match current claims")
            ReviewQueue([] ,actor=a.role).confirm_timeline(current, confirmed_by=a.role, cache_path=a.cache)
        except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError) as exc:
            print(f"error: {exc}", file=sys.stderr); return 2
        print(json.dumps(timeline, sort_keys=True)); return 0
    if a.cmd == "review":
        from orion.distill.review import ReviewQueue
        import json
        try:
            claims = [json.loads(x) for x in open(a.claims) if x.strip()]
            q = ReviewQueue(claims, actor=a.role)
            q.decide(a.claim_id, a.action, dwell_seconds=a.dwell_seconds,
                     evidence_expanded=a.evidence_expanded,
                     edit=json.loads(a.edit_json) if a.edit_json else None)
        except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError) as exc:
            print(f"error: {exc}", file=sys.stderr); return 2
        with open(a.claims, "w") as f:
            for claim in claims: f.write(json.dumps(claim, sort_keys=True) + "\n")
        if a.events: q.write_events(a.events)
        print(__import__('json').dumps(q.report(), sort_keys=True))
        return 0
    issues = validate_pack(a.pack)
    for i in issues:
        print(i)
    errs = [i for i in issues if i.severity == "error"]
    warns = [i for i in issues if i.severity == "warning"]
    print(f"{a.pack}: {len(errs)} error(s), {len(warns)} warning(s)")
    return 1 if errs or (a.strict and warns) else 0


if __name__ == "__main__":
    sys.exit(main())
