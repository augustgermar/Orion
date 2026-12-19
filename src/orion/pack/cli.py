import argparse
import sys

from .validate import validate_pack


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="orion-pack", description="Validate an Orion persona pack (SPEC-v0.1 §4).")
    sub = ap.add_subparsers(dest="cmd", required=True)
    v = sub.add_parser("validate", help="validate a pack directory")
    v.add_argument("pack")
    v.add_argument("--strict", action="store_true", help="treat warnings as errors")
    a = ap.parse_args(argv)
    issues = validate_pack(a.pack)
    for i in issues:
        print(i)
    errs = [i for i in issues if i.severity == "error"]
    warns = [i for i in issues if i.severity == "warning"]
    print(f"{a.pack}: {len(errs)} error(s), {len(warns)} warning(s)")
    return 1 if errs or (a.strict and warns) else 0


if __name__ == "__main__":
    sys.exit(main())
