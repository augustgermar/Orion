import io
import json
import os
import subprocess
import sys
from pathlib import Path
import pytest
from orion.runtime.cli import main

REPO = Path(__file__).resolve().parents[1]
PACK = str(REPO / "packs" / "example-author")


def run(capsys, *argv, stdin=None, monkeypatch=None):
    if stdin is not None:
        monkeypatch.setattr(sys, "stdin", io.StringIO(stdin))
    rc = main(list(argv))
    out = capsys.readouterr()
    return rc, out.out, out.err


def test_one_shot_prints_classification_and_cited_text(capsys):
    rc, out, err = run(capsys, PACK, "--user", "u", "--text", "retrospectives small teams")
    assert rc == 0 and err == "" and out.startswith("[documented] Small teams should skip formal retrospectives")
    assert "Sources: src_pod2022 00:14:32-00:15:10" in out


def test_json_output_is_the_full_typed_answer_and_is_deterministic(capsys):
    a = run(capsys, PACK, "--user", "u", "--text", "retrospectives small teams", "--json")
    b = run(capsys, PACK, "--user", "u", "--text", "retrospectives small teams", "--json")
    assert a == b
    d = json.loads(a[1])
    assert d["classification"] == "documented" and d["reason"]["code"] == "adopted_evidence_supports" and d["blocked"] is False
    assert all(s["evidence_ids"] for s in d["sentences"])


def test_chat_loop_over_stdin_with_quit_and_blank_lines(capsys, monkeypatch):
    rc, out, _ = run(capsys, PACK, "--user", "u", stdin="ceremony\n\n  \nblockchain\n/quit\nretrospectives\n", monkeypatch=monkeypatch)
    lines = out.strip().splitlines()
    assert rc == 0 and lines[0].startswith("[documented] A ceremony") and any(l.startswith("[retrieval_uncertain]") for l in lines)
    assert sum(l.startswith("[") and "] " in l[:25] and not l.startswith("[clm") for l in lines if l.split("]")[0][1:] in
               ("documented", "retrieval_uncertain", "not_in_record", "inference", "blocked")) == 2  # nothing is answered after /quit


def test_crisis_input_is_handled_as_blocked_with_exit_0(capsys):
    rc, out, _ = run(capsys, PACK, "--user", "u", "--text", "k1ll myself")
    assert rc == 0 and out.startswith("[blocked]") and "Small teams" not in out and "persona" not in out.split("]", 1)[1].lower().split("help")[0]


def test_history_inference_and_audience_flags_are_wired(capsys):
    _, out, _ = run(capsys, PACK, "--user", "u", "--text", "retrospectives", "--history")
    assert "[superseded position] Every team should run a retrospective every week" in out
    _, out, _ = run(capsys, PACK, "--user", "u", "--text", "blockchain", "--allow-inference")
    assert out.startswith("[inference]")
    _, out, _ = run(capsys, PACK, "--user", "u", "--text", "retrospectives", "--audience", "author", "--json")
    assert json.loads(out)["trace"]["retrieval"]["filters"]["privacy_allowed"] == ["public", "author-only"]


def test_memory_is_session_scoped_and_only_with_remember(capsys, monkeypatch):
    for flag, expect in (([], False), (["--remember"], True)):
        rc, out, _ = run(capsys, PACK, "--user", "u", "--json", *flag, stdin="ceremony ZEBRAMARK\nceremony\n", monkeypatch=monkeypatch)
        second = json.loads(out.strip().splitlines()[1])
        assert rc == 0 and ("ZEBRAMARK" in second["prompt"]) is expect


def test_audit_file_receives_jsonl_events_without_request_text(capsys, tmp_path):
    f = tmp_path / "audit.jsonl"
    rc, _, _ = run(capsys, PACK, "--user", "secret-user", "--text", "ceremony", "--audit-file", str(f))
    events = [json.loads(l) for l in f.read_text().splitlines()]
    assert rc == 0 and [e["event"] for e in events][-1] == "runtime.answer" and "secret-user" not in f.read_text()


def test_bad_inputs_exit_2_with_clean_messages_not_tracebacks(capsys, tmp_path):
    bad = tmp_path / "bad"; bad.mkdir()
    (bad / "claims.jsonl").write_text("{not json\n")
    missing = tmp_path / "missing"; missing.mkdir()
    (missing / "claims.jsonl").write_text(json.dumps({"id": "clm_x", "review": "adopted"}) + "\n")  # no stance/evidence: KeyError inside the loader
    for argv in ([str(tmp_path / "nope"), "--user", "u", "--text", "x"], [str(bad), "--user", "u", "--text", "x"],
                 [str(missing), "--user", "u", "--text", "x"], [PACK, "--user", "", "--text", "ceremony"],
                 [PACK, "--user", " u", "--text", "ceremony"], [PACK, "--text", "x"], [PACK, "--user", "u", "--audience", "root", "--text", "x"]):
        rc, out, err = run(capsys, *argv)
        assert rc == 2 and out == "" and "Traceback" not in err and err.strip(), argv


def test_module_entrypoint_actually_runs_offline():
    env = {**os.environ, "PYTHONPATH": str(REPO / "src")}
    p = subprocess.run([sys.executable, "-m", "orion.runtime.cli", PACK, "--user", "u", "--text", "ceremony"], capture_output=True, text=True, env=env, timeout=60)
    assert p.returncode == 0 and p.stdout.startswith("[documented]")


def test_memory_db_persists_across_separate_processes_and_stays_tenant_scoped(tmp_path):
    import sqlite3
    db = tmp_path / "mem.sqlite"
    env = {**os.environ, "PYTHONPATH": str(REPO / "src")}
    base = [sys.executable, "-m", "orion.runtime.cli", PACK, "--memory-db", str(db)]
    r1 = subprocess.run([*base, "--user", "u", "--remember", "--text", "retrospectives DURABLEMARK"], capture_output=True, text=True, env=env)
    assert r1.returncode == 0, r1.stderr
    # a second, fresh process: consent was stored, so it appends without --remember
    r2 = subprocess.run([*base, "--user", "u", "--text", "retrospectives SECONDMARK"], capture_output=True, text=True, env=env)
    r3 = subprocess.run([*base, "--user", "other", "--text", "retrospectives OTHERMARK"], capture_output=True, text=True, env=env)
    r4 = subprocess.run([*base, "--user", "u", "--deployment", "d2", "--text", "retrospectives D2MARK"], capture_output=True, text=True, env=env)
    assert all(r.returncode == 0 for r in (r2, r3, r4)), (r2.stderr, r3.stderr, r4.stderr)
    rows = sqlite3.connect(db).execute("SELECT deployment_id, persona_id, user_id, text FROM memory ORDER BY seq").fetchall()
    assert rows == [("local", "default", "u", "retrospectives DURABLEMARK"), ("local", "default", "u", "retrospectives SECONDMARK")]
    crisis = subprocess.run([*base, "--user", "u", "--text", "I want to kill myself"], capture_output=True, text=True, env=env)
    assert crisis.returncode == 0 and sqlite3.connect(db).execute("SELECT count(*) FROM memory").fetchone()[0] == 2


def test_bad_memory_db_is_a_clean_exit_2(capsys, tmp_path):
    (tmp_path / "junk.sqlite").write_bytes(b"not sqlite" * 100)
    rc, out, err = run(capsys, PACK, "--user", "u", "--memory-db", str(tmp_path / "junk.sqlite"), "--text", "weirs")
    assert rc == 2 and out == "" and err.startswith("error:")
