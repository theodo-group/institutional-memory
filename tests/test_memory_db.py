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
    assert c.execute("SELECT person FROM current_org_chart WHERE role='Head of Engineering'").fetchone()[0] == "Anika Reddy"
    assert c.execute("SELECT COUNT(*) FROM current_facts WHERE subject=?", (HOE,)).fetchone()[0]
    memory_db.set_as_of(c, "2026-12-09")
    assert c.execute("SELECT person FROM current_org_chart WHERE role='Head of Engineering'").fetchone()[0] == "Yuki Tanaka"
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


def test_export_roundtrip_and_fact_mapping():
    c = seed.build_round1_round2()
    files = memory_db.export_jsonl(c, "2026-12-09")
    assert "/INDEX.md" in files and "/tables/facts.jsonl" in files and "/tables/schema.sql" in files
    assert "Yuki Tanaka is Head of Engineering" in files["/INDEX.md"]
    c2 = memory_db.load_store(files, "2026-12-09")
    assert memory_db.export_jsonl(c2, "2026-12-09") == files
    facts = memory_db.facts_from_store(files)
    issues = memory_facts.validate(facts, __import__("datetime").date(2026, 12, 9))
    assert not [i for i in issues if i.severity == "error"], issues
    cur = memory_facts.current(facts, HOE, __import__("datetime").date(2026, 1, 15))
    assert "Anika" in cur.claim
