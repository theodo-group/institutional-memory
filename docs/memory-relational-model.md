# Relational memory model

Source of truth: `schema.sql` (SQLite). `memory_db.py` loads a store into in-memory SQLite and exports it back. The agent follows `memory_db.PROTOCOL_TEXT` in its container.

## Store layout

- `/tables/{entities,sources,facts,relationships}.jsonl`: one JSON row per line, dates ISO, `null` for open.
- `/tables/schema.sql`: copy of the schema so the container can build the DB.
- `/INDEX.md`: human-readable summary (row counts, current facts, stale facts).

`facts` columns match `memory_facts.Fact` one to one (`id, subject, claim, source, authority, effective_from, valid_until, observed_at, confidence, status, superseded_by, scope, note`), plus optional `entity_id, predicate, object_value, object_id, conflict_with`. `memory_db.facts_from_store(files)` returns `Fact` objects.

## ER diagram

```mermaid
erDiagram
  entities ||--o{ relationships : "person/role/team"
  entities ||--o{ facts : "entity_id, object_id"
  sources  ||--o{ facts : source
  sources  ||--o{ relationships : source
  facts    |o--o| facts : "superseded_by, conflict_with"
  entities { text id PK  text kind  text name }
  sources  { text id PK  text doc  text authority  int authority_rank  text effective_date }
  facts    { text id PK  text subject  text claim  text status  text effective_from  text valid_until  text observed_at  text superseded_by FK }
  relationships { text id PK  text person_id FK  text role_id FK  text team_id FK  text valid_from  text valid_until }
```

## Constraints

FKs everywhere; CHECK on status, authority, confidence, entity kind and date windows; partial unique index `(scope, subject) WHERE status='active' AND conflict_with IS NULL`. Views read the `ctx.as_of` row (`UPDATE ctx SET as_of=...`): `current_facts`, `fact_history`, `current_org_chart`, `stale_facts`.

Loading is lenient (`enforce=False` drops the unique index) so `integrity_report` can describe violations: `fk_violation`, `dangling_supersession`, `missing_superseded_by`, `inconsistent_status`, `conflicting_active`, `flagged_conflict`, `expired_active`, `authority_inversion`.

## Examples

```python
conn = memory_db.load_store(files, as_of="2026-12-09")
memory_db.current_value(conn, "people.role.head-of-engineering", "2026-01-15")  # Anika Reddy
memory_db.current_value(conn, "people.role.head-of-engineering", "2026-12-09")  # Yuki Tanaka
memory_db.integrity_report(conn, "2026-12-09")
memory_db.export_jsonl(conn)   # {"/tables/facts.jsonl": ..., "/INDEX.md": ...}
```

```sql
UPDATE ctx SET as_of='2026-12-09';
SELECT person FROM current_org_chart WHERE role='Head of Engineering';
SELECT status, effective_from, valid_until, claim FROM fact_history WHERE subject='pol.prod-access.readonly.tenure';
```

Demo DBs: `.venv/bin/python scripts/seed_memory_db.py outputs/memory-db` writes `round1/` and `round2/` store snapshots.
