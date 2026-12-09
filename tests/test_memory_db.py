import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import memory_db  # noqa: E402
import memory_facts  # noqa: E402
import seed_memory_db as seed  # noqa: E402

HOE = "people.role.head-of-engineering"


def kinds(conn, as_of):
    return {i.kind for i in memory_db.integrity_report(conn, as_of)}


def test_round1_clean():
    c = seed.build_round1()
    assert [i for i in memory_db.integrity_report(c, "2026-01-15") if i.severity == "error"] == []


def test_round2_supersession_clean():
    c = seed.build_round1_round2()
    assert [i for i in memory_db.integrity_report(c, "2026-12-09") if i.severity == "error"] == []
    t = memory_db.current_value(c, "pol.prod-access.readonly.tenure", "2026-12-09")
    assert "3 working days" in t["claim"]
    old = c.execute("SELECT * FROM facts WHERE id='pol.prod-access.readonly.tenure@2026-01-01'").fetchone()
    assert old["status"] == "superseded" and old["superseded_by"] == t["id"] and old["valid_until"] == "2026-05-15"
    assert memory_db.current_value(c, "pol.prod-access.urgent-exception", "2026-12-09")["claim"].startswith("UNCLEAR:")


def test_as_of_head_of_engineering():
    c = seed.build_round1_round2()
    assert "Anika" in memory_db.current_value(c, HOE, "2026-01-15")["claim"]
    assert "Anika" in memory_db.current_value(c, HOE, "2026-04-14")["claim"]
    assert "Yuki" in memory_db.current_value(c, HOE, "2026-12-09")["claim"]
    assert [r["id"] for r in memory_db.history(c, HOE)] == [HOE + "@2023-01-01", HOE + "@2026-04-15"]


def test_views_follow_as_of():
    c = seed.build_round1_round2()
    memory_db.set_as_of(c, "2026-01-15")
    assert c.execute("SELECT person FROM current_org_chart WHERE role='Head Of Engineering'").fetchone()[0] == "Anika Reddy"
    assert c.execute("SELECT COUNT(*) FROM current_facts WHERE subject=?", (HOE,)).fetchone()[0]
    memory_db.set_as_of(c, "2026-12-09")
    assert c.execute("SELECT person FROM current_org_chart WHERE role='Head Of Engineering'").fetchone()[0] == "Yuki Tanaka"
    assert c.execute("SELECT claim FROM current_facts WHERE subject=?", (HOE,)).fetchone()[0].startswith("Yuki")


def test_expired_active_detected():
    c = seed.build_round1()
    assert "expired_active" in kinds(c, "2026-12-09")
    assert "expired_active" not in kinds(c, "2026-01-15")
    assert [r["id"] for r in memory_db.stale_facts(c, "2026-12-09")] == ["people.diego-sanchez.availability@2026-01-01"]


def test_conflicting_active_and_dangling():
    c = seed.build_round1()
    c.execute("DROP INDEX uq_facts_active_subject")
    memory_db.insert_rows(c, "facts", [{**seed._f("pol.prod-access.readonly.tenure", "1 week.", seed.R1_HAND, "2026-03-01", "2026-03-02")}])
    ks = kinds(c, "2026-03-02")
    assert "conflicting_active" in ks and "authority_inversion" not in ks
    c.execute("UPDATE facts SET status='superseded', superseded_by='nope' WHERE id='svc.frontend.owner@2026-01-01'")
    c.execute("INSERT INTO facts (id,subject,claim,status,source) VALUES ('x@1','x','c','active','ghost')")
    ks = kinds(c, "2026-03-02")
    assert "dangling_supersession" in ks and "fk_violation" in ks


def test_flagged_conflict_is_warning():
    c = seed.build_round1()
    a = seed._f("svc.x.owner", "A", seed.R1_DIR, "2026-01-01", "2026-01-02")
    b = {**seed._f("svc.x.owner", "B", seed.R1_DIR, "2026-01-01", "2026-01-02"), "id": "svc.x.owner@2026-01-01b"}
    a["conflict_with"], b["conflict_with"] = b["id"], a["id"]
    memory_db.insert_rows(c, "facts", [a, b])
    issues = [i for i in memory_db.integrity_report(c, "2026-01-15") if i.kind.endswith("conflict") or i.kind == "conflicting_active"]
    assert [i.kind for i in issues] == ["flagged_conflict"]


def test_enforced_unique_active():
    import sqlite3
    c = memory_db.connect(enforce=True)
    memory_db.insert_rows(c, "facts", [{"id": "a@1", "subject": "a", "claim": "x"}])
    try:
        memory_db.insert_rows(c, "facts", [{"id": "a@2", "subject": "a", "claim": "y"}])
        raise AssertionError("expected IntegrityError")
    except sqlite3.IntegrityError:
        pass


def test_md_projection_matches_direct_db():
    import datetime
    c = seed.build_round1_round2()
    files = memory_db.to_md_store(c)
    assert all(p.endswith(".md") for p in files)
    c2 = memory_db.load(files, "2026-12-09")
    assert c2.parse_errors == []
    assert [i for i in memory_db.integrity_report(c2, "2026-12-09") if i.severity == "error"] == []
    assert "Anika" in memory_db.current_value(c2, HOE, "2026-01-15")["claim"]
    assert "Yuki" in memory_db.current_value(c2, HOE, "2026-12-09")["claim"]
    memory_db.set_as_of(c2, "2026-12-09")
    assert c2.execute("SELECT person FROM current_org_chart WHERE role='Head Of Engineering'").fetchone()[0] == "Yuki Tanaka"
    assert c2.execute("SELECT authority_rank FROM sources WHERE id=?", (seed.R2_POLICY,)).fetchone()[0] == 4
    facts, _ = __import__("memory_facts").parse_store(files)
    assert not [i for i in __import__("memory_facts").validate(facts, datetime.date(2026, 12, 9)) if i.severity == "error"]


def test_md_load_detects_stale_and_conflict():
    c = seed.build_round1()
    files = memory_db.to_md_store(c)
    c2 = memory_db.load(files, "2026-12-09")
    ks = {i.kind for i in memory_db.integrity_report(c2, "2026-12-09")}
    assert "expired_active" in ks


def test_derived_entities():
    assert memory_db.derive_entity("pol.prod-access.readonly.tenure") == ("policy:prod-access", "readonly-tenure")
    assert memory_db.derive_entity("people.role.head-of-engineering") == ("role:head-of-engineering", "holder")
    assert memory_db.derive_entity("people.diego-sanchez.availability") == ("person:diego-sanchez", "availability")


def test_memq_script(tmp_path):
    import subprocess
    sys.path.insert(0, str(ROOT / "scripts"))
    import build_memq
    script = tmp_path / "memq.py"
    script.write_text(build_memq.build())
    store = tmp_path / "mnt" / "institutional-memory"
    store.mkdir(parents=True)
    for path, text in memory_db.to_md_store(seed.build_round1_round2()).items():
        (store / path.lstrip("/")).write_text(text)
    py = [sys.executable, "-I", str(script), "--root", str(tmp_path / "mnt")]
    q = subprocess.run(py + [f"SELECT claim FROM facts_as_of WHERE subject='{HOE}'", "--as-of", "2026-01-15"], capture_output=True, text=True)
    assert "Anika" in q.stdout, q.stderr
    q = subprocess.run(py + [f"SELECT claim FROM facts_as_of WHERE subject='{HOE}'", "--as-of", "2026-12-09"], capture_output=True, text=True)
    assert "Yuki" in q.stdout
    assert subprocess.run(py + ["--check", "--as-of", "2026-12-09"], capture_output=True, text=True).returncode == 0
    w = subprocess.run(py + ["DELETE FROM facts"], capture_output=True, text=True)
    assert w.returncode != 0


def test_memq_positional_root(tmp_path):
    import subprocess
    import build_memq
    (tmp_path / "memq.py").write_text(build_memq.build())
    (tmp_path / "m").mkdir()
    for path, text in memory_db.to_md_store(seed.build_round1()).items():
        (tmp_path / "m" / path.lstrip("/")).write_text(text)
    r = subprocess.run([sys.executable, "-I", str(tmp_path / "memq.py"), str(tmp_path / "m"), "--as-of", "2026-01-15",
                        f"SELECT claim FROM facts_as_of WHERE subject='{HOE}'"], capture_output=True, text=True)
    assert "Anika" in r.stdout, r.stderr


BROKEN_STORE = """
```fact
id: people.x.availability@2026-05-15
subject: people.x.availability
claim: X is on leave, ask in
  #sre-access-requests on Slack.
source: a.md
authority: directory
effective_from: 2026-05-15
valid_until: 2026-05-15
observed_at: 2026-12-09
status: superseded
superseded_by: people.x.availability@2026-05-15
entity: person:x
predicate: holds-role
object_ref: role:y
conflict_with: nope@2026-01-01
```
"""


def test_load_tolerates_facts_that_break_schema_checks():
    conn = memory_db.load({"/people.md": BROKEN_STORE}, "2026-12-09")
    assert conn.execute("SELECT COUNT(*) FROM facts").fetchone()[0] == 1
    kinds = {(i.kind, i.severity) for i in memory_db.integrity_report(conn, "2026-12-09")}
    assert ("self_supersession", "error") in kinds
    assert ("dangling_conflict_with", "warning") in kinds
    assert not any(k == "dangling_supersession" for k, _ in kinds)


def test_dangling_superseded_by_is_still_an_error():
    text = BROKEN_STORE.replace("superseded_by: people.x.availability@2026-05-15", "superseded_by: gone@2026-06-01")
    conn = memory_db.load({"/people.md": text}, "2026-12-09")
    kinds = {(i.kind, i.severity) for i in memory_db.integrity_report(conn, "2026-12-09")}
    assert ("dangling_supersession", "error") in kinds


def test_bundled_memq_is_in_sync_with_sources():
    import build_memq

    bundled = (Path(__file__).resolve().parent.parent / "tools" / "memq.py").read_text()
    assert bundled == build_memq.build(), "tools/memq.py is stale: run scripts/build_memq.py"


def test_origin_trust_projected():
    c = seed.build_round1()
    c.execute("UPDATE facts SET origin='doc', trust='verified' WHERE id='svc.frontend.owner@2026-01-01'")
    c2 = memory_db.load(memory_db.to_md_store(c), "2026-01-15")
    r = c2.execute("SELECT origin, trust FROM facts WHERE id='svc.frontend.owner@2026-01-01'").fetchone()
    assert (r["origin"], r["trust"]) == ("doc", "verified")
