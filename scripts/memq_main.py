import argparse
import json
import os
import sys
from datetime import date


def collect(root):
    files = {}
    for dirpath, _, names in os.walk(root):
        for n in sorted(names):
            if n.endswith(".md") and n != "INDEX.md":
                full = os.path.join(dirpath, n)
                with open(full, encoding="utf-8") as fh:
                    files["/" + os.path.relpath(full, root)] = fh.read()
    return files


def main():
    ap = argparse.ArgumentParser(description="Read-only SQL over im-facts/1 memory (.md fact blocks)")
    ap.add_argument("args", nargs="*", help="[root] [sql]")
    ap.add_argument("--root", default="/mnt/memory")
    ap.add_argument("--as-of", default=date.today().isoformat())
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_intermixed_args()
    rest = list(a.args)
    if rest and os.path.isdir(rest[0]):
        a.root = rest.pop(0)
    a.sql = rest[0] if rest else None
    files = collect(a.root)
    if not files:
        print(f"no .md memory files under {a.root}", file=sys.stderr)
        return 2
    conn = memory_db.load(files, a.as_of)
    if a.check:
        bad = 0
        for e in conn.parse_errors:
            print(f"error parse {e.path}:{e.line} {e.message}")
            bad += 1
        for i in memory_facts.validate(memory_facts.parse_store(files)[0], date.fromisoformat(a.as_of)):
            print(f"{i.severity} {i.kind} {i.fact_id} {i.message}")
            bad += i.severity == "error"
        for i in memory_db.integrity_report(conn, a.as_of):
            print(f"{i.severity} {i.kind} {i.fact_id} {i.message}")
            bad += i.severity == "error"
        print(f"{len(files)} files, {conn.execute('SELECT COUNT(*) FROM facts').fetchone()[0]} facts, {bad} errors (as of {a.as_of})")
        return 1 if bad else 0
    if not a.sql:
        ap.error("give an SQL query or --check")
    conn.execute("PRAGMA query_only = ON")
    cur = conn.execute(a.sql)
    cols = [d[0] for d in cur.description or []]
    rows = cur.fetchall()
    if a.json:
        print(json.dumps([dict(zip(cols, r)) for r in rows], indent=1))
    else:
        print("\t".join(cols))
        for r in rows:
            print("\t".join("" if v is None else str(v) for v in r))
    return 0


if __name__ == "__main__":
    sys.exit(main())
