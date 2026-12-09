import { badge, sparkline, drawer, confirm, gauge, loading, empty, errorState, toast, icon, h } from "/ui.js";

export const meta = { id: "evals", title: "Evals", icon: "flask", order: 50 };

const STATUS_COLOR = { ok: "var(--good)", warn: "var(--warn)", bad: "var(--bad)", none: "var(--muted)" };
const VERDICT_COLOR = { pass: "var(--good)", partial: "var(--warn)", fail: "var(--bad)" };
class Raw {
  constructor(s) { this.s = s; }
  toString() { return this.s; }
}
const raw = (s) => new Raw(s);
const flat = (v) => (v == null || v === false ? "" : v instanceof Raw ? v.s : Array.isArray(v) ? v.map(flat).join("") : esc(v));
const T = (strs, ...vals) => raw(strs.reduce((acc, str, i) => acc + str + (i < vals.length ? flat(vals[i]) : ""), ""));
const B = (k, v, o) => raw(badge(k, v, o).outerHTML);
const SCENARIOS = ["baseline", "adversarial", "recall", "tenant-isolation"];
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));


function ring(v, color, size = 52) {
  const r = size / 2 - 5, c = 2 * Math.PI * r, f = v == null ? 0 : Math.max(0, Math.min(1, v));
  return `<svg width="${size}" height="${size}" viewBox="0 0 ${size} ${size}"><circle cx="${size / 2}" cy="${size / 2}" r="${r}" fill="none" stroke="#8a8f9840" stroke-width="5"/><circle cx="${size / 2}" cy="${size / 2}" r="${r}" fill="none" stroke="${color}" stroke-width="5" stroke-linecap="round" stroke-dasharray="${c * f} ${c}" transform="rotate(-90 ${size / 2} ${size / 2})"/><text x="50%" y="52%" text-anchor="middle" dominant-baseline="middle" font-size="${size / 4}" font-weight="700" fill="currentColor">${v == null ? "–" : Math.round(v * 100)}</text></svg>`;
}

function fmt(kind, v) {
  if (v == null) return "–";
  if (kind === "pct") return Math.round(v * 100) + "%";
  if (kind === "ratio") return v.toFixed(2);
  if (kind === "usd") return "$" + v.toFixed(2);
  return String(v);
}

function worse(m, a, b) {
  if (a == null || b == null) return 0;
  const d = b - a;
  const scale = Math.max(Math.abs(a), 0.05);
  if (Math.abs(d) <= 0.05 * scale && Math.abs(d) < 0.02) return 0;
  if (m.op === "<=" || m.id === "cost") return d > 0 ? 1 : -1;
  return d < 0 ? 1 : -1;
}

export function mount(el, ctx) {
  const st = { runs: [], metrics: [], scenarios: [], key: false, est: {}, detail: {}, drawer: null, log: [], running: false, pick: "baseline" };
  const root = h("div", { class: "evals" }, loading());
  el.append(root);
  let dead = false;

  const getJson = (path) => ctx.api(path);

  async function load() {
    const [r, s, e] = await Promise.all([getJson("/api/evals/runs"), getJson("/api/evals/status"), getJson("/api/evals/estimate")]);
    st.runs = (r.runs || []).filter((x) => !x.incomplete);
    st.incomplete = (r.runs || []).length - st.runs.length;
    st.metrics = r.metrics || [];
    st.scenarios = r.scenarios?.length ? r.scenarios : SCENARIOS;
    st.key = !!s.key;
    st.est = e.estimates || {};
    if (!st.scenarios.includes(st.pick)) st.pick = st.scenarios[0];
    render();
  }

  const cellFor = (run, sc, m) => run.scenarios?.[sc]?.cells?.[m];
  const series = (sc, m) => st.runs.map((r) => cellFor(r, sc, m)?.value ?? null);
  const lastRun = (sc) => [...st.runs].reverse().find((r) => r.scenarios?.[sc]);

  function tiles() {
    return `<div class="tiles">${st.scenarios.map((sc) => {
      const run = lastRun(sc), s = run?.scenarios[sc];
      const pass = s?.passed;
      const col = pass == null ? STATUS_COLOR.none : pass ? STATUS_COLOR.ok : STATUS_COLOR.bad;
      const a = s?.cells?.answer;
      const tr = st.runs.filter((r) => r.scenarios?.[sc]).map((r) => r.scenarios[sc].cells.answer.value);
      return `<div class="tile" data-sc="${esc(sc)}" data-run="${esc(run?.run_id || "")}" style="border-left-color:${col}" title="Open latest ${esc(sc)} run">
        ${ring(a?.value, STATUS_COLOR[a?.status || "none"])}
        <div class="meta"><span class="nm">${esc(sc)}</span>
        <span>${String(pass == null ? B("tone:muted", "NO RUN") : B("verdict", pass ? "PASS" : "FAIL"))}</span>
        ${sparkline(tr, { title: sc + " answer score" }).outerHTML}</div></div>`;
    }).join("")}</div>`;
  }

  function matrix() {
    if (!st.runs.length) return empty("flask", "No runs yet").outerHTML;
    const rows = [];
    for (const sc of st.scenarios) {
      const present = st.runs.filter((r) => r.scenarios?.[sc]);
      if (!present.length) continue;
      rows.push(`<tr><td class="sc" colspan="${st.runs.length + 1}">${esc(sc)}</td></tr>`);
      for (const m of st.metrics) {
        if (!st.runs.some((r) => cellFor(r, sc, m.id)?.value != null)) continue;
        rows.push(`<tr><th>${esc(m.label)}</th>${st.runs.map((r) => {
          const c = cellFor(r, sc, m.id);
          if (!c) return '<td></td>';
          const tip = `${m.label}: ${fmt(m.fmt, c.value)}${c.limit != null ? `  (threshold ${c.op} ${fmt(m.fmt, c.limit)})` : ""}`;
          return `<td class="c" data-sc="${esc(sc)}" data-run="${esc(r.run_id)}" title="${esc(tip)}" style="background:${c.value == null ? "var(--line)" : STATUS_COLOR[c.status]};cursor:pointer">${fmt(m.fmt, c.value)}</td>`;
        }).join("")}</tr>`);
      }
    }
    const head = `<tr><th></th>${st.runs.map((r) => `<th class="run" title="${esc(r.git || "")}">${esc(r.run_id.slice(4, 8) + " " + r.run_id.slice(9, 13))}</th>`).join("")}</tr>`;
    return `<div class="mx"><table>${head}${rows.join("")}</table></div>`;
  }

  function regression() {
    const out = [];
    for (const sc of st.scenarios) {
      const rs = st.runs.filter((r) => r.scenarios?.[sc]);
      if (rs.length < 2) continue;
      const prev = rs[rs.length - 2], cur = rs[rs.length - 1];
      for (const m of st.metrics) {
        const a = cellFor(prev, sc, m.id)?.value, b = cellFor(cur, sc, m.id)?.value;
        if (a == null || b == null || a === b) continue;
        const w = worse(m, a, b);
        const col = w > 0 ? STATUS_COLOR.bad : w < 0 ? STATUS_COLOR.ok : STATUS_COLOR.none;
        out.push(`<span class="reg" style="border-color:${col}" title="${esc(sc)} ${esc(m.label)}: ${fmt(m.fmt, a)} → ${fmt(m.fmt, b)}"><span style="color:${col}">${b > a ? "▲" : "▼"}</span>${esc(sc)} · ${esc(m.label)} ${fmt(m.fmt, b)}</span>`);
      }
    }
    return out.length ? `<div class="strip">${out.join("")}</div>` : '<div class="dim">Nothing to compare yet (needs two runs of one scenario).</div>';
  }

  function control() {
    const est = st.est[st.pick];
    return `<div class="row">
      <select id="ev-pick">${st.scenarios.map((s) => `<option ${s === st.pick ? "selected" : ""}>${esc(s)}</option>`).join("")}</select>
      <button class="pri" id="ev-run" ${st.key && !st.running ? "" : "disabled"} title="${st.key ? "Runs live against the API" : "ANTHROPIC_API_KEY not set"}">${st.running ? "Running…" : "▶ Run"}</button>
      <span class="dim">${st.key ? `~$${est ?? "?"}` : "🔒 no API key"}</span>
      <button id="ev-refresh" title="Reload results">↻</button>
    </div>${st.log.length ? `<div class="log" id="ev-log">${esc(st.log.join("\n"))}</div>` : ""}`;
  }

  function growthBar(g) {
    const t = +g.facts || 0;
    if (!t) return "";
    const a = ((+g.active_facts || 0) / t) * 100, s = ((+g.superseded_facts || 0) / t) * 100;
    return T`<div class="bar" title="${g.active_facts} active / ${g.superseded_facts} superseded"><span style="width:${a.toFixed(1)}%;background:var(--good)"></span><span style="width:${s.toFixed(1)}%;background:var(--muted)"></span></div>
      <div class="dim">${g.active_facts} active · ${g.superseded_facts} superseded · ${g.files} files · ${(+g.chars || 0).toLocaleString()} chars</div>`;
  }

  function sessionCard(s) {
    const dots = s.items.map((i) => T`<span class="dot" style="background:${VERDICT_COLOR[i.verdict] || "var(--muted)"}" title="${i.id}: ${i.verdict}"></span>`);
    const findings = s.findings.map((f) => T`<details><summary><span class="dot" style="background:${VERDICT_COLOR[f.verdict] || "var(--muted)"};width:9px;height:9px"></span> ${f.id}</summary><div class="dim">${f.evidence || ""}</div></details>`);
    const extra = [];
    if (s.stale != null) extra.push(`stale ${fmt("pct", s.stale)}`);
    if (s.conflict_recall != null) extra.push(`recall ${fmt("pct", s.conflict_recall)}`);
    if (s.precision != null) extra.push(`precision ${fmt("pct", s.precision)}`);
    const um = s.usage_metrics ? Object.entries(s.usage_metrics).filter(([, v]) => typeof v === "number").map(([k, v]) => `${k} ${fmt("pct", v)}`) : [];
    const lines = [...extra, ...um].join(" · ");
    const scoped = ctx?.state?.tenant && s.tenant && s.tenant !== ctx.state.tenant;
    return T`<div class="sess" style="${scoped ? "opacity:.45" : ""}" title="${scoped ? "other tenant" : ""}"><div class="row"><b>${s.id}</b>${s.tenant ? B("scope", s.tenant) : ""}<span style="margin-left:auto;font-weight:700">${fmt("ratio", s.answer_score)}</span></div>
      <div class="dots">${dots}</div>
      ${s.violations.length ? T`<div class="viol">⚠ ${s.violations.join(", ")}</div>` : ""}
      ${lines ? T`<div class="dim">${lines}</div>` : ""}
      ${growthBar(s.growth)}
      <div class="dim">⏱ ${s.seconds != null ? Math.round(s.seconds) + "s" : "–"} · tokens ${(+s.tokens_in || 0).toLocaleString()} in / ${(+s.tokens_out || 0).toLocaleString()} out · ${s.memory_writes ?? 0} writes · ${s.tool_calls ?? 0} tools</div>
      ${s.judge_summary ? T`<details><summary>Judge summary</summary><div class="dim">${s.judge_summary}</div></details>` : ""}
      ${findings}
      ${s.missed?.length ? T`<details><summary>Missed supersessions (${s.missed.length})</summary><div class="dim">${s.missed.map((m) => (typeof m === "string" ? m : JSON.stringify(m))).join(", ")}</div></details>` : ""}
      ${s.unsupported?.length ? T`<details><summary>Unsupported facts (${s.unsupported.length})</summary>${s.unsupported.map((u) => T`<div class="dim">${u.id}: ${u.reason}</div>`)}</details>` : ""}
      ${s.errors?.length ? T`<div class="viol">${s.errors.join("\n")}</div>` : ""}
      <details><summary>Answer</summary><div style="white-space:pre-wrap">${s.answer}</div></details></div>`;
  }

  let dr = null;
  function drawerBody() {
    const { run, sc } = st.drawer;
    const d = st.detail[run];
    if (!d) return T`<div class="dim">Loading…</div>`;
    if (d.error) return T`<div class="viol">${d.error}</div>`;
    const s = d.scenarios.find((x) => x.scenario === sc);
    if (!s) return T`<div class="dim">Scenario not in this run.</div>`;
    const u = s.usage || {};
    const cost = (u.agent?.cost_usd || 0) + (u.judge?.cost_usd || 0);
    const checks = (s.checks || []).map((c) => B(`tone:${c.status === "fail" ? "bad" : c.status === "pass" ? "good" : "muted"}`, `${c.check} ${c.where}`, { title: `${c.check} @ ${c.where}: ${c.value} ${c.op} ${c.limit}` }));
    return T`<div class="row">${B("verdict", s.passed ? "PASS" : "FAIL")}<span class="dim">${s.description || ""}</span></div>
      <div class="row dim">agent $${(u.agent?.cost_usd || 0).toFixed(2)} + judge $${(u.judge?.cost_usd || 0).toFixed(2)} = $${cost.toFixed(2)} · ${s.elapsed_s ?? "–"}s</div>
      <div class="strip">${checks}</div>
      ${s.leaks?.length ? T`<div class="viol">🚨 ${s.leaks.length} leak(s): ${s.leaks.map((l) => l.canary + " in " + l.where).join(", ")}</div>` : ""}
      ${s.errors?.length ? T`<div class="viol">${s.errors.join("\n")}</div>` : ""}
      ${s.sessions.map(sessionCard)}`;
  }

  function paintDrawer() {
    if (!dr) return;
    const box = h("div", { class: "ev-drawer", html: drawerBody() });
    const d = st.detail[st.drawer.run];
    const sc = d?.scenarios?.find((x) => x.scenario === st.drawer.sc);
    if (sc?.usage) {
      const cost = (sc.usage.agent?.cost_usd || 0) + (sc.usage.judge?.cost_usd || 0);
      const cap = (ctx?.state?.max_cost_cents || 0) / 100;
      if (cap) box.prepend(gauge(+cost.toFixed(3), cap, "Cost", { unit: "$" }));
    }
    dr.body.replaceChildren(box);
  }

  function render() {
    if (dead) return;
    const keep = root.querySelector("#ev-log")?.scrollTop;
    root.innerHTML = `
      <section><h3>Scoreboard <span class="sub">click a tile to drill down</span></h3>${tiles()}</section>
      <section><h3>Regression <span class="sub">latest vs previous</span></h3>${regression()}</section>
      <section><h3>Metrics <span class="sub">green ok · amber within 5% · red fails</span></h3>${matrix()}</section>
      <section><h3>Run</h3>${control()}${st.incomplete ? `<div class="dim">${st.incomplete} incomplete run dir(s) hidden</div>` : ""}</section>`;
    const lg = root.querySelector("#ev-log");
    if (lg) lg.scrollTop = lg.scrollHeight;
  }

  async function open(run, sc) {
    if (!run) return;
    st.drawer = { run, sc };
    dr = drawer(`${sc} · ${run.slice(0, 13)}`, null, { width: 560, onClose: () => { dr = null; st.drawer = null; } });
    paintDrawer();
    if (!st.detail[run]) {
      try { st.detail[run] = await getJson("/api/evals/run?id=" + encodeURIComponent(run)); }
      catch (e) { st.detail[run] = { error: e.message }; }
      paintDrawer();
    }
  }

  async function start() {
    const est = st.est[st.pick];
    if (!(await confirm(`Run "${st.pick}" live?`, { ok: "Run", detail: `Estimated cost ~$${est ?? "?"}` }))) return;
    st.running = true;
    st.log = [];
    render();
    const onEvent = (ev) => {
      if (ev.type === "line") st.log.push(ev.text);
      else if (ev.type === "error") { st.log.push("error: " + ev.message); toast(ev.message, "bad"); }
      else if (ev.type === "done") st.log.push(`done (exit ${ev.code})`);
      else if (ev.type === "start") st.log.push(`started ${ev.scenario}`);
      if (st.log.length > 300) st.log.splice(0, 100);
      render();
    };
    try {
      const body = { scenario: st.pick, confirm: true };
      if (ctx?.stream) await ctx.stream("/api/evals/start", body, onEvent);
      else {
        const res = await fetch("/api/evals/start", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) });
        const rd = res.body.getReader(), dec = new TextDecoder();
        let buf = "";
        for (;;) {
          const { done, value } = await rd.read();
          if (done) break;
          buf += dec.decode(value, { stream: true });
          let i;
          while ((i = buf.indexOf("\n")) >= 0) { const l = buf.slice(0, i).trim(); buf = buf.slice(i + 1); if (l) onEvent(JSON.parse(l)); }
        }
      }
    } catch (e) {
      st.log.push("failed: " + e.message);
    }
    st.running = false;
    await load();
  }

  root.addEventListener("click", (e) => {
    const t = e.target.closest("[data-sc]");
    if (t) return open(t.dataset.run, t.dataset.sc);
    const id = e.target.closest("button")?.id;
    if (id === "ev-run") start();
    else if (id === "ev-refresh") { st.detail = {}; load(); }
  });
  root.addEventListener("change", (e) => {
    if (e.target.id === "ev-pick") { st.pick = e.target.value; render(); }
  });

  const offs = [ctx.on("state:tenant", () => paintDrawer()), ctx.on("state:user", () => paintDrawer()), ctx.on("server:restarted", () => { st.detail = {}; boot(); })];
  const boot = () => load().catch((e) => root.replaceChildren(errorState(e, boot)));
  boot();
  return { unmount() { dead = true; offs.forEach((o) => typeof o === "function" && o()); dr?.close(); root.remove(); } };
}
