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
    a = ap.parse_args(argv)
    if a.cmd == "review":
        from orion.distill.review import ReviewQueue
        claims = [__import__('json').loads(x) for x in open(a.claims) if x.strip()]
        q = ReviewQueue(claims)
        q.decide(a.claim_id, a.action)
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
