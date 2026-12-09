PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS ctx (
  id      INTEGER PRIMARY KEY CHECK (id = 1),
  as_of   TEXT NOT NULL CHECK (as_of GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]')
);
INSERT OR IGNORE INTO ctx (id, as_of) VALUES (1, date('now'));

CREATE TABLE IF NOT EXISTS entities (
  id    TEXT PRIMARY KEY,
  kind  TEXT NOT NULL,
  name  TEXT NOT NULL,
  attrs TEXT
);

CREATE TABLE IF NOT EXISTS sources (
  id             TEXT PRIMARY KEY,
  doc            TEXT NOT NULL,
  authority      TEXT NOT NULL CHECK (authority IN ('policy','directory','handbook','user','inferred')),
  authority_rank INTEGER NOT NULL CHECK (authority_rank BETWEEN 0 AND 4),
  effective_date TEXT
);

CREATE TABLE IF NOT EXISTS facts (
  id            TEXT PRIMARY KEY,
  subject       TEXT NOT NULL,
  claim         TEXT NOT NULL,
  source        TEXT REFERENCES sources(id),
  authority     TEXT CHECK (authority IN ('policy','directory','handbook','user','inferred')),
  effective_from TEXT,
  valid_until   TEXT,
  observed_at   TEXT,
  confidence    TEXT CHECK (confidence IN ('high','medium','low')),
  status        TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active','superseded','retracted')),
  superseded_by TEXT REFERENCES facts(id) DEFERRABLE INITIALLY DEFERRED,
  scope         TEXT NOT NULL DEFAULT 'org',
  note          TEXT,
  entity        TEXT REFERENCES entities(id),
  predicate     TEXT,
  object_ref    TEXT REFERENCES entities(id),
  origin        TEXT CHECK (origin IN ('doc','user','session','system')),
  trust         TEXT CHECK (trust IN ('verified','unverified','untrusted')),
  path          TEXT,
  line          INTEGER,
  conflict_with TEXT REFERENCES facts(id) DEFERRABLE INITIALLY DEFERRED,
  CHECK (superseded_by IS NULL OR superseded_by <> id),
  CHECK (valid_until IS NULL OR effective_from IS NULL OR valid_until > effective_from)
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_facts_active_subject
  ON facts (scope, subject) WHERE status = 'active' AND conflict_with IS NULL;
CREATE INDEX IF NOT EXISTS ix_facts_subject ON facts (subject);

CREATE TABLE IF NOT EXISTS relationships (
  id          TEXT PRIMARY KEY,
  person_id   TEXT NOT NULL REFERENCES entities(id),
  role_id     TEXT NOT NULL REFERENCES entities(id),
  team_id     TEXT REFERENCES entities(id),
  valid_from  TEXT NOT NULL,
  valid_until TEXT,
  source      TEXT REFERENCES sources(id),
  status      TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active','superseded','retracted')),
  note        TEXT,
  CHECK (valid_until IS NULL OR valid_until > valid_from)
);
CREATE INDEX IF NOT EXISTS ix_rel_role ON relationships (role_id, valid_from);

CREATE VIEW IF NOT EXISTS current_facts AS
SELECT f.* FROM facts f, ctx
WHERE f.status <> 'retracted'
  AND (f.effective_from IS NULL OR f.effective_from <= ctx.as_of)
  AND (f.valid_until IS NULL OR ctx.as_of < f.valid_until);

CREATE VIEW IF NOT EXISTS fact_history AS
SELECT subject, scope, id, status, effective_from, valid_until, claim, source, authority,
       observed_at, superseded_by
FROM facts
ORDER BY subject, effective_from, id;

CREATE VIEW IF NOT EXISTS current_org_chart AS
SELECT p.name AS person, r.name AS role, t.name AS team, rel.valid_from, rel.valid_until, rel.source
FROM relationships rel, ctx
JOIN entities p ON p.id = rel.person_id
JOIN entities r ON r.id = rel.role_id
LEFT JOIN entities t ON t.id = rel.team_id
WHERE rel.status <> 'retracted'
  AND rel.valid_from <= ctx.as_of
  AND (rel.valid_until IS NULL OR ctx.as_of < rel.valid_until)
ORDER BY t.name, r.name, p.name;

CREATE VIEW IF NOT EXISTS stale_facts AS
SELECT f.* FROM facts f, ctx
WHERE f.status = 'active' AND f.valid_until IS NOT NULL AND f.valid_until <= ctx.as_of;

CREATE VIEW IF NOT EXISTS facts_as_of AS SELECT * FROM current_facts;
