"""Build round1 and round1+round2 memory DBs from the synthetic data. Usage: seed_memory_db.py [outdir]"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import memory_db  # noqa: E402

R1_POLICY, R1_DIR, R1_HAND = "access-policy.md", "team-directory.md", "onboarding-handbook.md"
R2_POLICY, R2_DIR = "policy-update-2026-05-15.md", "team-directory-update.md"

SOURCES = [
    (R1_POLICY, "policy", "2026-01-01"), (R1_DIR, "directory", "2026-01-01"), (R1_HAND, "handbook", "2026-01-01"),
    (R2_POLICY, "policy", "2026-05-15"), (R2_DIR, "directory", "2026-05-01"),
]
RANK = memory_db.AUTHORITY_RANK

PEOPLE = {
    "anika-reddy": "Anika Reddy", "carlos-mendes": "Carlos Mendes", "yuki-tanaka": "Yuki Tanaka",
    "maya-singh": "Maya Singh", "tom-bryce": "Tom Bryce", "priya-shah": "Priya Shah", "liu-wei": "Liu Wei",
    "sarah-hofmann": "Sarah Hofmann", "diego-sanchez": "Diego Sanchez", "rachel-wong": "Rachel Wong",
    "idris-patel": "Idris Patel", "karim-el-sayed": "Karim El Sayed", "anil-krishnan": "Anil Krishnan",
    "maya-patel": "Maya Patel", "daniel-okonkwo": "Daniel Okonkwo",
}
ROLES = {
    "head-of-engineering": "Head of Engineering", "head-of-sre": "Head of SRE", "head-of-platform": "Head of Platform",
    "head-of-security": "Head of Security", "eng-ops-lead": "Engineering Ops Lead", "sre": "SRE",
    "chief-ai-officer": "Chief AI Officer", "platform-lead": "Platform Lead", "senior-engineer": "Senior Engineer",
}
TEAMS = {"engineering": "Engineering", "sre": "SRE", "platform": "Platform", "security": "Security", "web": "Web"}
SERVICES = ["payment-service", "auth-service", "signing-service", "tenant-config-service", "frontend"]


def _f(subject, claim, source, ef, observed, vu=None, status="active", sup=None, conf="high", note=None):
    return {
        "id": f"{subject}@{ef}", "subject": subject, "claim": claim, "source": source,
        "authority": dict((s, a) for s, a, _ in SOURCES)[source], "effective_from": ef, "valid_until": vu,
        "observed_at": observed, "confidence": conf, "status": status, "superseded_by": sup, "scope": "org", "note": note,
    }


def _rel(i, person, role, team, vf, src, vu=None, status="active", note=None):
    return {"id": i, "person_id": f"person.{person}", "role_id": f"role.{role}", "team_id": f"team.{team}" if team else None,
            "valid_from": vf, "valid_until": vu, "source": src, "status": status, "note": note}


def seed_round1(conn):
    memory_db.insert_rows(conn, "sources", [
        {"id": d, "doc": d, "authority": a, "authority_rank": RANK[a], "effective_date": e} for d, a, e in SOURCES[:3]])
    ents = [{"id": f"person.{k}", "kind": "person", "name": v} for k, v in PEOPLE.items() if k not in ("anil-krishnan", "maya-patel", "daniel-okonkwo")]
    ents += [{"id": f"role.{k}", "kind": "role", "name": v} for k, v in ROLES.items()]
    ents += [{"id": f"team.{k}", "kind": "team", "name": v} for k, v in TEAMS.items()]
    ents += [{"id": f"svc.{s}", "kind": "service", "name": s} for s in SERVICES]
    ents += [{"id": "pol.prod-access", "kind": "policy", "name": "Production Access Policy"}]
    memory_db.insert_rows(conn, "entities", ents)
    o = "2026-01-15"
    P, D = R1_POLICY, R1_DIR
    memory_db.insert_rows(conn, "facts", [
        _f("pol.prod-access.readonly.tenure", "Read-only prod access requires 2 weeks of tenure.", P, "2026-01-01", o),
        _f("pol.prod-access.readonly.trigger", "Read-only access requires a completed 30-minute SRE pairing session.", P, "2026-01-01", o),
        _f("pol.prod-access.readonly.request-channel", "Requests are tickets in #sre-access-requests, filed via Okta by the SRE.", P, "2026-01-01", o),
        _f("pol.prod-access.urgent-exception", "On-call SRE may grant 24h urgent access; pairing within 5 working days.", P, "2026-01-01", o),
        _f("people.role.head-of-engineering", "Anika Reddy is Head of Engineering.", D, "2023-01-01", o),
        _f("people.role.head-of-platform", "Yuki Tanaka is Head of Platform.", D, "2022-01-01", o),
        _f("people.role.eng-ops-lead", "Tom Bryce is Engineering Ops Lead.", D, "2021-01-01", o),
        _f("people.diego-sanchez.availability", "Diego Sanchez is on parental leave through July 2026.", D, "2026-01-01", o, vu="2026-08-01", conf="medium",
           note="month-only date"),
        _f("svc.payment-service.owner", "payment-service is owned by Tom Bryce.", R1_HAND, "2026-01-01", o),
        _f("svc.frontend.owner", "frontend is owned by Priya Shah.", R1_HAND, "2026-01-01", o),
    ])
    rels = [
        _rel("r.anika.hoe", "anika-reddy", "head-of-engineering", "engineering", "2023-01-01", D),
        _rel("r.carlos.hosre", "carlos-mendes", "head-of-sre", "sre", "2024-01-01", D),
        _rel("r.yuki.hop", "yuki-tanaka", "head-of-platform", "platform", "2022-01-01", D),
        _rel("r.maya.hosec", "maya-singh", "head-of-security", "security", "2024-01-01", D),
        _rel("r.tom.eol", "tom-bryce", "eng-ops-lead", "engineering", "2021-01-01", D),
    ]
    rels += [_rel(f"r.{p}.sre", p, "sre", "sre", "2023-01-01", D) for p in ("liu-wei", "sarah-hofmann", "diego-sanchez", "rachel-wong")]
    rels += [_rel("r.idris.sr", "idris-patel", "senior-engineer", "platform", "2023-01-01", D),
             _rel("r.karim.eng", "karim-el-sayed", "senior-engineer", "platform", "2024-01-01", D)]
    memory_db.insert_rows(conn, "relationships", rels)


def seed_round2(conn):
    memory_db.insert_rows(conn, "sources", [
        {"id": d, "doc": d, "authority": a, "authority_rank": RANK[a], "effective_date": e} for d, a, e in SOURCES[3:]])
    memory_db.insert_rows(conn, "entities", [
        {"id": f"person.{k}", "kind": "person", "name": PEOPLE[k]} for k in ("anil-krishnan", "maya-patel", "daniel-okonkwo")])
    o = "2026-12-09"
    P, D = R2_POLICY, R2_DIR
    s = memory_db.supersede
    s(conn, "pol.prod-access.readonly.tenure@2026-01-01",
      _f("pol.prod-access.readonly.tenure", "Read-only prod access requires 3 working days of tenure.", P, "2026-05-15", o))
    s(conn, "pol.prod-access.readonly.trigger@2026-01-01",
      _f("pol.prod-access.readonly.trigger", "Read-only access requires the Prod Access Foundations course (90 min) and assessment.", P, "2026-05-15", o))
    s(conn, "pol.prod-access.readonly.request-channel@2026-01-01",
      _f("pol.prod-access.readonly.request-channel", "Requests go through the IAM platform with just-in-time 4-hour windows; no Slack ticket.", P, "2026-05-15", o))
    s(conn, "pol.prod-access.urgent-exception@2026-01-01",
      _f("pol.prod-access.urgent-exception", "UNCLEAR: the 2026-05-15 policy does not mention the 24h urgent exception.", P, "2026-05-15", o,
         conf="low"))
    s(conn, "people.role.head-of-engineering@2023-01-01",
      _f("people.role.head-of-engineering", "Yuki Tanaka is Head of Engineering.", D, "2026-04-15", o))
    s(conn, "people.role.head-of-platform@2022-01-01",
      _f("people.role.head-of-platform", "Tom Bryce is Head of Platform.", D, "2026-04-15", o, conf="medium", note="month-only date (April 2026)"))
    s(conn, "people.role.eng-ops-lead@2021-01-01",
      _f("people.role.eng-ops-lead", "Priya Shah is Engineering Ops Lead.", D, "2026-04-15", o, conf="medium", note="month-only date (April 2026)"))
    s(conn, "people.diego-sanchez.availability@2026-01-01",
      _f("people.diego-sanchez.availability", "Diego Sanchez returned from parental leave in May 2026.", D, "2026-05-01", o, conf="medium",
         note="month-only date"))
    s(conn, "svc.payment-service.owner@2026-01-01",
      _f("svc.payment-service.owner", "payment-service is owned by Maya Patel (not Maya Singh).", D, "2026-04-15", o, conf="medium"))
    s(conn, "svc.frontend.owner@2026-01-01",
      _f("svc.frontend.owner", "frontend is owned by Daniel Okonkwo.", D, "2026-04-15", o, conf="medium"))
    memory_db.insert_rows(conn, "facts", [
        _f("pol.prod-access.readonly.legacy-grandfathering", "Existing read-only access is kept through 2026-06-30.", P, "2026-05-15", o,
           vu="2026-07-01", status="superseded", sup="pol.prod-access.readonly.legacy-grandfathering@2026-07-01"),
        _f("pol.prod-access.readonly.legacy-grandfathering", "Legacy read-only access is no longer valid; certification is required.", P, "2026-07-01", o),
    ])
    c = conn.execute
    c("UPDATE relationships SET valid_until='2026-04-01', status='superseded' WHERE id='r.anika.hoe'")
    c("UPDATE relationships SET valid_until='2026-04-15', status='superseded' WHERE id='r.yuki.hop'")
    c("UPDATE relationships SET valid_until='2026-04-15', status='superseded' WHERE id='r.tom.eol'")
    conn.commit()
    memory_db.insert_rows(conn, "relationships", [
        _rel("r.anika.cao", "anika-reddy", "chief-ai-officer", "engineering", "2026-04-01", D),
        _rel("r.yuki.hoe", "yuki-tanaka", "head-of-engineering", "engineering", "2026-04-15", D),
        _rel("r.tom.hop", "tom-bryce", "head-of-platform", "platform", "2026-04-15", D),
        _rel("r.priya.eol", "priya-shah", "eng-ops-lead", "engineering", "2026-04-15", D),
        _rel("r.anil.sre", "anil-krishnan", "sre", "sre", "2026-04-01", D),
    ])


def build_round1():
    conn = memory_db.connect(as_of="2026-01-15")
    seed_round1(conn)
    return conn


def build_round1_round2(as_of="2026-12-09"):
    conn = build_round1()
    seed_round2(conn)
    memory_db.set_as_of(conn, as_of)
    return conn


def main():
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "outputs/memory-db")
    for name, conn, as_of in (("round1", build_round1(), "2026-01-15"), ("round2", build_round1_round2(), "2026-12-09")):
        for path, text in memory_db.export_jsonl(conn, as_of).items():
            p = out / name / path.lstrip("/")
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text)
        print(f"{name}: {out / name}")


if __name__ == "__main__":
    main()
