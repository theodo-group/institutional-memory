CREATE TABLE IF NOT EXISTS memory_hits (
  id         INTEGER PRIMARY KEY AUTOINCREMENT,
  ts         TEXT NOT NULL,
  session_id TEXT NOT NULL,
  tenant     TEXT,
  user       TEXT,
  store      TEXT,
  path       TEXT,
  fact_id    TEXT,
  subject    TEXT,
  kind       TEXT NOT NULL CHECK (kind IN ('read','query','grep')),
  tool       TEXT,
  command    TEXT,
  question   TEXT
);
CREATE INDEX IF NOT EXISTS ix_hits_subject ON memory_hits (subject);
CREATE INDEX IF NOT EXISTS ix_hits_fact ON memory_hits (fact_id);

CREATE TABLE IF NOT EXISTS usage_sessions (
  session_id TEXT PRIMARY KEY,
  ts         TEXT NOT NULL,
  tenant     TEXT,
  user       TEXT,
  question   TEXT
);

CREATE VIEW IF NOT EXISTS usage_scores AS
SELECT COALESCE(fact_id, subject) AS key,
       MIN(subject) AS subject,
       COUNT(*) AS hits,
       COUNT(DISTINCT COALESCE(question, command)) AS distinct_queries,
       COUNT(DISTINCT session_id) AS sessions,
       MIN(ts) AS first_ts,
       MAX(ts) AS last_ts
FROM memory_hits
WHERE fact_id IS NOT NULL OR subject IS NOT NULL
GROUP BY COALESCE(fact_id, subject);
