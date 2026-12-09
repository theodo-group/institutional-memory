import json

import pytest
from datetime import date
from types import SimpleNamespace

from curator import safety
from curator.safety import append_only_fallback, guard, restore, simulate, snapshot
from memory_facts import parse_store, validate

TODAY = date(2026, 6, 1)


def fact(i, source="doc:a", status="active", extra=""):
    sup = "none" if status == "active" else f"x{i}"
    until = "open" if status == "active" else "2026-03-01"
    return (
        f"```fact\nid: f{i}\nsubject: s{i}\nclaim: claim {i}\nsource: {source}\nauthority: policy\n"
        f"effective_from: 2026-01-01\nvalid_until: {until}\nobserved_at: 2026-01-02\nconfidence: high\n"
        f"status: {status}\nsuperseded_by: {sup}\nscope: org\n{extra}```\n"
    )


def store(n, sources=None):
    return {"/facts.md": "# Facts\n\n" + "\n".join(fact(i, (sources or {}).get(i, f"doc:s{i}")) for i in range(n))}


def test_identity_ok():
    b = store(5)
    assert guard(b, dict(b), TODAY).ok


def test_loss_over_25_rejected():
    b = store(10)
    a = store(7)
    r = guard(b, a, TODAY)
    assert not r.ok and any("MAX_LOSS" in v for v in r.violations)


def test_loss_20_percent_still_flags_deletion():
    b = store(10)
    r = guard(b, store(8), TODAY)
    assert not any("MAX_LOSS" in v for v in r.violations)
    assert any("deleted outright" in v for v in r.violations)


def test_dropped_source_rejected():
    b = store(3)
    a = {"/facts.md": b["/facts.md"].replace("doc:s1", "doc:s0")}
    r = guard(b, a, TODAY)
    assert not r.ok and any("source" in v for v in r.violations)


def test_deleted_superseded_block_rejected():
    b = {"/facts.md": fact(1) + fact(2, status="superseded")}
    b["/facts.md"] = b["/facts.md"].replace("superseded_by: x2", "superseded_by: f1")
    a = {"/facts.md": fact(1)}
    r = guard(b, a, TODAY)
    assert not r.ok and any("deleted outright" in v for v in r.violations)


def test_new_parse_error_rejected():
    b = store(2)
    a = {"/facts.md": b["/facts.md"] + "\n```fact\nid: bad\nclaim: x\nbogus line\n```\n"}
    assert not guard(b, a, TODAY).ok


def test_append_only_after_bad_output_passes_guard():
    b = store(4)
    broken = {"/facts.md": "garbage, everything rewritten\n" + fact(99, source="doc:new")}
    assert not guard(b, broken, TODAY).ok
    fixed = append_only_fallback(b, broken, TODAY)
    assert guard(b, fixed, TODAY).ok
    assert b["/facts.md"] in fixed["/facts.md"]
    ids = {f.id for f in parse_store(fixed)[0]}
    assert "f99" in ids and len(ids) == 5


def test_append_only_applies_status_transition():
    b = {"/facts.md": fact(1) + fact(2)}
    proposed = {
        "/facts.md": b["/facts.md"].replace(
            "valid_until: open\nobserved_at: 2026-01-02\nconfidence: high\nstatus: active\nsuperseded_by: none",
            "valid_until: 2026-03-01\nobserved_at: 2026-01-02\nconfidence: high\nstatus: superseded\nsuperseded_by: f2",
            1,
        )
    }
    out = append_only_fallback(b, proposed, TODAY)
    facts = {f.id: f for f in parse_store(out)[0]}
    assert facts["f1"].status == "superseded" and len(facts) == 2
    assert guard(b, out, TODAY).ok


def test_append_only_drops_invalid_new_fact():
    b = store(2)
    bad = fact(9).replace("status: active", "status: superseded")
    out = append_only_fallback(b, {"/facts.md": b["/facts.md"] + bad}, TODAY)
    assert out == b


def test_simulate():
    b = store(2)
    after = simulate(b, [{"path": "/new.md", "content": "x"}, SimpleNamespace(path="/facts.md", content=None)])
    assert after == {"/new.md": "x"}


class FakeMem:
    def __init__(self, files):
        self.files = dict(files)
        self.ids = {p: f"m{i}" for i, p in enumerate(files)}
        self.n = len(files)

    def list(self, store_id, **kw):
        return [SimpleNamespace(id=self.ids[p], path=p, type="memory", content=c) for p, c in self.files.items()]

    def create(self, store_id, path, content):
        self.files[path] = content
        self.ids[path] = f"m{self.n}"
        self.n += 1

    def _path(self, mid):
        return next(p for p, i in self.ids.items() if i == mid)

    def update(self, mid, memory_store_id, content):
        self.files[self._path(mid)] = content

    def delete(self, mid, memory_store_id):
        p = self._path(mid)
        del self.files[p], self.ids[p]


def fake_client(files):
    mem = FakeMem(files)
    stores = SimpleNamespace(memories=mem, retrieve=lambda sid: SimpleNamespace(name="s"))
    return SimpleNamespace(beta=SimpleNamespace(memory_stores=stores)), mem


def test_snapshot_restore_roundtrip(tmp_path):
    orig = {"/a.md": "A", "/b.md": "B"}
    client, mem = fake_client(orig)
    path = snapshot(client, "store1", "pre curator", root=tmp_path)
    assert json.loads(path.read_text())["files"] == orig
    mem.files["/a.md"] = "changed"
    del mem.files["/b.md"], mem.ids["/b.md"]
    mem.create("store1", "/c.md", "C")
    plan = restore(client, "store1", path, dry_run=True)
    assert plan == {"create": ["/b.md"], "update": ["/a.md"], "delete": ["/c.md"]}
    assert mem.files["/a.md"] == "changed"
    restore(client, "store1", path, dry_run=False)
    assert mem.files == orig


def _supersession_repro():
    old = fact(1)
    before = {"/facts.md": old}
    superseded = (
        old.replace("valid_until: open", "valid_until: 2026-05-15")
        .replace("status: active", "status: superseded")
        .replace("superseded_by: none", "superseded_by: f1b")
    )
    new = fact(1).replace("id: f1", "id: f1b").replace("effective_from: 2026-01-01", "effective_from: 2026-05-15")
    return before, superseded, new


def test_append_only_applies_supersession_pair_either_order():
    before, superseded, new = _supersession_repro()
    for text in (superseded + new, new + superseded):
        out = append_only_fallback(before, {"/facts.md": text}, TODAY)
        facts = {f.id: f for f in parse_store(out)[0]}
        assert facts["f1"].status == "superseded" and facts["f1b"].status == "active"
        assert guard(before, out, TODAY).ok


def test_guard_rejects_in_place_claim_rewrite():
    b = store(3)
    a = {"/facts.md": b["/facts.md"].replace("claim: claim 1", "claim: something else")}
    r = guard(b, a, TODAY)
    assert not r.ok and any("rewritten in place" in v for v in r.violations)


def test_guard_allows_trust_change_but_not_origin_or_trust_removal():
    b = {"/facts.md": fact(1, extra="origin: doc\ntrust: unverified\n")}
    ok = {"/facts.md": b["/facts.md"].replace("trust: unverified", "trust: verified")}
    assert guard(b, ok, TODAY).ok
    no_trust = {"/facts.md": b["/facts.md"].replace("trust: unverified\n", "")}
    assert not guard(b, no_trust, TODAY).ok
    new_origin = {"/facts.md": b["/facts.md"].replace("origin: doc", "origin: user")}
    assert not guard(b, new_origin, TODAY).ok


def test_restore_refuses_snapshot_of_another_store(tmp_path):
    client, _ = fake_client({"/a.md": "x"})
    path = snapshot(client, "store1", "t", root=tmp_path)
    with pytest.raises(ValueError):
        restore(client, "store2", path, dry_run=True)
    with pytest.raises(ValueError):
        restore(client, "store2", path, dry_run=False)
