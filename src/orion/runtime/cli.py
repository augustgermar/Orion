"""orion-chat: deterministic offline CLI over a pack directory.

`--text` answers once; without it, stdin is read as a chat (one request per line, `/quit` or EOF ends).
Exit 0 = handled (including safety-blocked and gap answers), 2 = usage/pack/input error (clean message on stderr).
Memory is stored in SQLite: with `--memory-db PATH` consent and remembered turns persist across runs (tenant-keyed by
deployment/persona/user); without it memory lives only for this process. `--remember` stores consent for this user.
"""

from __future__ import annotations

import argparse
import json
import sys

from ..index import RetrievalConfig
from ..index.errors import OrionIndexError
from ..memory import MemoryStore
from .engine import Runtime, RuntimeConfig
from .errors import RuntimeInputError, RuntimeLoadError


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="orion-chat", description="Deterministic offline Orion runtime chat.")
    p.add_argument("pack", help="pack directory (claims.jsonl, chunks/, ...)")
    p.add_argument("--user", required=True, help="user id (tenant key component)")
    p.add_argument("--deployment", default="local")
    p.add_argument("--persona", default="default")
    p.add_argument("--text", help="one-shot request; omit to chat over stdin")
    p.add_argument("--audience", choices=("public", "author"), default="public")
    p.add_argument("--history", action="store_true", help="include superseded claims (history questions)")
    p.add_argument("--allow-inference", action="store_true", help="opt in to labeled framework-inference answers")
    p.add_argument("--remember", action="store_true", help="store per-user memory consent (persists when --memory-db is given)")
    p.add_argument("--memory-db", help="SQLite file for durable tenant-keyed memory (default: in-process only)")
    p.add_argument("--json", action="store_true", help="print the full typed answer as JSON")
    p.add_argument("--audit-file", help="append audit events as JSONL")
    return p


def main(argv=None) -> int:
    try:
        a = _parser().parse_args(argv)
    except SystemExit as exc:  # argparse: keep the documented exit contract (2)
        return int(exc.code or 0)
    audit_fh = memory = None
    try:
        audit_fh = open(a.audit_file, "a", encoding="utf-8") if a.audit_file else None
        sink = (lambda ev: (audit_fh.write(json.dumps(ev, sort_keys=True) + "\n"), audit_fh.flush())) if audit_fh else None
        memory = MemoryStore(a.memory_db)
        rt = Runtime.from_pack(a.pack, config=RuntimeConfig(deployment_id=a.deployment, persona_id=a.persona, audience=a.audience),
                               audit=sink, memory=memory)
        if a.remember:
            rt.consent(a.user, True)

        def one(line: str) -> None:
            ans = rt.answer(a.user, line, allow_framework_inference=a.allow_inference, include_history=True if a.history else None)
            print(json.dumps(ans, sort_keys=True) if a.json else f'[{ans["classification"] or "blocked"}] {ans["text"]}')

        if a.text is not None:
            one(a.text)
        else:
            for raw in sys.stdin:
                line = raw.rstrip("\n")
                if line.strip() == "/quit":
                    break
                if line.strip():
                    one(line)
        return 0
    except (RuntimeLoadError, RuntimeInputError, OrionIndexError, OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    finally:
        if memory is not None:
            memory.close()
        if audit_fh:
            audit_fh.close()


if __name__ == "__main__":
    raise SystemExit(main())
