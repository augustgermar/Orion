import argparse, json, sys
from .engine import Runtime, RuntimeConfig

def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="orion-chat"); p.add_argument("records"); p.add_argument("--user", required=True); p.add_argument("--text")
    a = p.parse_args(argv)
    try:
        records = [json.loads(line) for line in open(a.records) if line.strip()]
        text = a.text if a.text is not None else input("orion> ")
        print(json.dumps(Runtime(records, config=RuntimeConfig()).answer(a.user, text), sort_keys=True))
        return 0
    except (OSError, ValueError, TypeError, json.JSONDecodeError) as exc:
        print(f"error: {exc}", file=sys.stderr); return 2
