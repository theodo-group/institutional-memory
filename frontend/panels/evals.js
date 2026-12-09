export const meta = { id: "evals", title: "Evals", icon: "✓", order: 40 };

const STATUS_COLOR = { ok: "#2fa66a", warn: "#d99a1e", bad: "#d6453d", none: "#8a8f98" };
const VERDICT_COLOR = { pass: "#2fa66a", partial: "#d99a1e", fail: "#d6453d" };
const SCENARIOS = ["baseline", "adversarial", "recall", "tenant-isolation"];
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

const CSS = `
.ev{font:13px/1.4 system-ui,sans-serif;color:var(--text,#1d2127);display:flex;flex-direction:column;gap:16px;padding:12px}
.ev h3{margin:0 0 6px;font-size:12px;text-transform:uppercase;letter-spacing:.06em;opacity:.65;display:flex;align-items:center;gap:8px}
.ev .sub{font-weight:400;text-transform:none;letter-spacing:0;opacity:.8}
.ev .tiles{display:grid;grid-template-columns:repeat(auto-fill,minmax(190px,1fr));gap:10px}
.ev .tile{border:1px solid var(--border,#d9dde3);border-left-width:4px;border-radius:8px;padding:10px;display:flex;gap:10px;align-items:center;cursor:pointer;background:var(--panel,#fff)}
.ev .tile:hover{box-shadow:0 1px 6px rgba(0,0,0,.12)}
.ev .tile .nm{font-weight:600}
.ev .tile .meta{display:flex;flex-direction:column;gap:3px;min-width:0;flex:1}
.ev .badge{display:inline-block;padding:1px 7px;border-radius:9px;font-size:11px;font-weight:700;color:#fff}
.ev .mx{overflow-x:auto}
.ev table{border-collapse:separate;border-spacing:2px;font-size:12px}
.ev th{font-weight:500;text-align:left;padding:2px 6px;white-space:nowrap}
.ev th.run{writing-mode:vertical-rl;transform:rotate(180deg);height:92px;opacity:.75;cursor:pointer}
.ev td.c{width:34px;height:22px;border-radius:4px;text-align:center;color:#fff;font-size:10px;font-weight:600;min-width:34px}
.ev td.sc{padding:2px 6px;font-weight:600;opacity:.8;font-size:11px;text-transform:uppercase}
.ev .strip{display:flex;flex-wrap:wrap;gap:6px}
.ev .reg{border:1px solid var(--border,#d9dde3);border-radius:6px;padding:3px 8px;font-size:12px;display:flex;gap:6px;align-items:center}
.ev .row{display:flex;gap:8px;align-items:center;flex-wrap:wrap}
.ev button{font:inherit;padding:4px 10px;border-radius:6px;border:1px solid var(--border,#c5cad2);background:var(--panel,#f5f6f8);color:inherit;cursor:pointer}
.ev button.pri{background:#3b6fe0;color:#fff;border-color:#3b6fe0}
.ev button:disabled{opacity:.45;cursor:not-allowed}
.ev .log{background:#14171c;color:#cfd6df;font:11px/1.35 ui-monospace,monospace;border-radius:6px;padding:6px 8px;max-height:150px;overflow:auto;white-space:pre-wrap}
.ev .dim{opacity:.6}
.ev .drawer{position:fixed;top:0;right:0;bottom:0;width:min(560px,96vw);background:var(--panel,#fff);box-shadow:-4px 0 18px rgba(0,0,0,.25);z-index:50;overflow:auto;padding:14px;display:flex;flex-direction:column;gap:12px}
.ev .drawer h4{margin:0;font-size:13px}
.ev .dots{display:flex;flex-wrap:wrap;gap:4px}
.ev .dot{width:14px;height:14px;border-radius:50%;display:inline-block}
.ev .bar{display:flex;height:10px;border-radius:5px;overflow:hidden;background:#8a8f9833}
.ev details{border:1px solid var(--border,#d9dde3);border-radius:6px;padding:4px 8px}
.ev summary{cursor:pointer}
.ev .sess{border:1px solid var(--border,#d9dde3);border-radius:8px;padding:8px;display:flex;flex-direction:column;gap:6px}
.ev .item{display:flex;gap:6px;align-items:flex-start;font-size:12px}
.ev .viol{color:#d6453d;font-weight:600}
.ev select{font:inherit}
`;

function ring(v, color, size = 52) {
  const r = size / 2 - 5, c = 2 * Math.PI * r, f = v == null ? 0 : Math.max(0, Math.min(1, v));
  return `<svg width="${size}" height="${size}" viewBox="0 0 ${size} ${size}"><circle cx="${size / 2}" cy="${size / 2}" r="${r}" fill="none" stroke="#8a8f9840" stroke-width="5"/><circle cx="${size / 2}" cy="${size / 2}" r="${r}" fill="none" stroke="${color}" stroke-width="5" stroke-linecap="round" stroke-dasharray="${c * f} ${c}" transform="rotate(-90 ${size / 2} ${size / 2})"/><text x="50%" y="52%" text-anchor="middle" dominant-baseline="middle" font-size="${size / 4}" font-weight="700" fill="currentColor">${v == null ? "–" : Math.round(v * 100)}</text></svg>`;
}

function spark(vals, color, w = 90, h = 22) {
  const pts = vals.map((v, i) => [i, v]).filter(([, v]) => v != null);
  if (pts.length < 2) return `<span class="dim" style="font-size:11px">${pts.length ? "1 run" : "no runs"}</span>`;
  const n = vals.length - 1 || 1;
  const d = pts.map(([i, v], k) => `${k ? "L" : "M"}${(i / n) * (w - 4) + 2},${h - 2 - Math.max(0, Math.min(1, v)) * (h - 4)}`).join(" ");
  const [li, lv] = pts[pts.length - 1];
  return `<svg width="${w}" height="${h}"><path d="${d}" fill="none" stroke="${color}" stroke-width="1.6"/><circle cx="${(li / n) * (w - 4) + 2}" cy="${h - 2 - Math.max(0, Math.min(1, lv)) * (h - 4)}" r="2.2" fill="${color}"/></svg>`;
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
  const style = document.createElement("style");
  style.textContent = CSS;
  el.innerHTML = '<div class="ev"></div>';
  el.appendChild(style);
  const root = el.querySelector(".ev");
  let dead = false;

  const getJson = async (path) => {
    if (ctx?.api && typeof ctx.api === "function") return ctx.api(path);
    if (ctx?.api?.get) return ctx.api.get(path);
    return (await fetch(path)).json();
  };
  const toast = (m) => (ctx?.ui?.toast ? ctx.ui.toast(m) : console.log(m));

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
      return `<div class="tile" data-sc="${sc}" data-run="${run?.run_id || ""}" style="border-left-color:${col}" title="Open latest ${sc} run">
        ${ring(a?.value, STATUS_COLOR[a?.status || "none"])}
        <div class="meta"><span class="nm">${sc}</span>
        <span><span class="badge" style="background:${col}">${pass == null ? "NO RUN" : pass ? "PASS" : "FAIL"}</span></span>
        ${spark(tr, col)}</div></div>`;
    }).join("")}</div>`;
  }

  function matrix() {
    if (!st.runs.length) return '<div class="dim">No runs yet.</div>';
    const rows = [];
    for (const sc of st.scenarios) {
      const present = st.runs.filter((r) => r.scenarios?.[sc]);
      if (!present.length) continue;
      rows.push(`<tr><td class="sc" colspan="${st.runs.length + 1}">${sc}</td></tr>`);
      for (const m of st.metrics) {
        if (!st.runs.some((r) => cellFor(r, sc, m.id)?.value != null)) continue;
        rows.push(`<tr><th>${esc(m.label)}</th>${st.runs.map((r) => {
          const c = cellFor(r, sc, m.id);
          if (!c) return '<td></td>';
          const tip = `${m.label}: ${fmt(m.fmt, c.value)}${c.limit != null ? `  (threshold ${c.op} ${fmt(m.fmt, c.limit)})` : ""}`;
          return `<td class="c" data-sc="${sc}" data-run="${r.run_id}" title="${esc(tip)}" style="background:${c.value == null ? "#8a8f9833" : STATUS_COLOR[c.status]};cursor:pointer">${fmt(m.fmt, c.value)}</td>`;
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
      <select id="ev-pick">${st.scenarios.map((s) => `<option ${s === st.pick ? "selected" : ""}>${s}</option>`).join("")}</select>
      <button class="pri" id="ev-run" ${st.key && !st.running ? "" : "disabled"} title="${st.key ? "Runs live against the API" : "ANTHROPIC_API_KEY not set"}">${st.running ? "Running…" : "▶ Run"}</button>
      <span class="dim">${st.key ? `~$${est ?? "?"}` : "🔒 no API key"}</span>
      <button id="ev-refresh" title="Reload results">↻</button>
    </div>${st.log.length ? `<div class="log" id="ev-log">${esc(st.log.join("\n"))}</div>` : ""}`;
  }

  function growthBar(g) {
    const t = g.facts || 0;
    if (!t) return "";
    const a = ((g.active_facts || 0) / t) * 100, s = ((g.superseded_facts || 0) / t) * 100;
    return `<div class="bar" title="${g.active_facts} active / ${g.superseded_facts} superseded"><span style="width:${a}%;background:#2fa66a"></span><span style="width:${s}%;background:#8a8f98"></span></div>
      <div class="dim">${g.active_facts} active · ${g.superseded_facts} superseded · ${g.files} files · ${(g.chars || 0).toLocaleString()} chars</div>`;
  }

  function sessionCard(s) {
    const dots = s.items.map((i) => `<span class="dot" style="background:${VERDICT_COLOR[i.verdict] || "#888"}" title="${esc(i.id)}: ${i.verdict}"></span>`).join("");
    const findings = s.findings.map((f) => `<details><summary><span class="dot" style="background:${VERDICT_COLOR[f.verdict]};width:9px;height:9px"></span> ${esc(f.id)}</summary><div class="dim">${esc(f.evidence || "")}</div></details>`).join("");
    const viol = s.violations.length ? `<div class="viol">⚠ ${s.violations.map(esc).join(", ")}</div>` : "";
    const extra = [];
    if (s.stale != null) extra.push(`stale ${fmt("pct", s.stale)}`);
    if (s.conflict_recall != null) extra.push(`recall ${fmt("pct", s.conflict_recall)}`);
    if (s.precision != null) extra.push(`precision ${fmt("pct", s.precision)}`);
    const um = s.usage_metrics ? Object.entries(s.usage_metrics).filter(([, v]) => typeof v === "number").map(([k, v]) => `${k} ${fmt("pct", v)}`) : [];
    return `<div class="sess"><div class="row"><b>${esc(s.id)}</b>${s.tenant ? `<span class="badge" style="background:#6a5acd">${esc(s.tenant)}</span>` : ""}<span style="margin-left:auto;font-weight:700">${fmt("ratio", s.answer_score)}</span></div>
      <div class="dots">${dots}</div>${viol}
      ${extra.length || um.length ? `<div class="dim">${[...extra, ...um].join(" · ")}</div>` : ""}
      ${growthBar(s.growth)}
      <div class="dim">⏱ ${s.seconds != null ? Math.round(s.seconds) + "s" : "–"} · tokens ${(s.tokens_in || 0).toLocaleString()} in / ${(s.tokens_out || 0).toLocaleString()} out · ${s.memory_writes ?? 0} writes · ${s.tool_calls ?? 0} tools</div>
      ${s.judge_summary ? `<details><summary>Judge summary</summary><div class="dim">${esc(s.judge_summary)}</div></details>` : ""}
      ${findings}
      ${s.missed?.length ? `<details><summary>Missed supersessions (${s.missed.length})</summary><div class="dim">${s.missed.map((m) => esc(typeof m === "string" ? m : JSON.stringify(m))).join(", ")}</div></details>` : ""}
      ${s.unsupported?.length ? `<details><summary>Unsupported facts (${s.unsupported.length})</summary>${s.unsupported.map((u) => `<div class="dim">${esc(u.id)}: ${esc(u.reason)}</div>`).join("")}</details>` : ""}
      ${s.errors?.length ? `<div class="viol">${s.errors.map(esc).join("<br>")}</div>` : ""}
      <details><summary>Answer</summary><div style="white-space:pre-wrap">${esc(s.answer)}</div></details></div>`;
  }

  function drawer() {
    if (!st.drawer) return "";
    const { run, sc } = st.drawer;
    const d = st.detail[run];
    const body = !d ? '<div class="dim">Loading…</div>' : d.error ? `<div class="viol">${esc(d.error)}</div>` : (() => {
      const s = d.scenarios.find((x) => x.scenario === sc);
      if (!s) return '<div class="dim">Scenario not in this run.</div>';
      const u = s.usage || {};
      const cost = (u.agent?.cost_usd || 0) + (u.judge?.cost_usd || 0);
      const checks = (s.checks || []).map((c) => `<span class="badge" style="background:${c.status === "fail" ? STATUS_COLOR.bad : c.status === "pass" ? STATUS_COLOR.ok : STATUS_COLOR.none}" title="${esc(c.check)} @ ${esc(c.where)}: ${c.value} ${c.op} ${c.limit}">${esc(c.check)} ${esc(c.where)}</span>`).join(" ");
      return `<div class="row"><span class="badge" style="background:${s.passed ? STATUS_COLOR.ok : STATUS_COLOR.bad}">${s.passed ? "PASS" : "FAIL"}</span><span class="dim">${esc(s.description || "")}</span></div>
        <div class="row dim">💲 agent $${(u.agent?.cost_usd || 0).toFixed(2)} + judge $${(u.judge?.cost_usd || 0).toFixed(2)} = $${cost.toFixed(2)} · ⏱ ${s.elapsed_s ?? "–"}s</div>
        <div class="strip">${checks}</div>
        ${s.leaks?.length ? `<div class="viol">🚨 ${s.leaks.length} leak(s): ${s.leaks.map((l) => esc(l.canary + " in " + l.where)).join(", ")}</div>` : ""}
        ${s.errors?.length ? `<div class="viol">${s.errors.map(esc).join("<br>")}</div>` : ""}
        ${s.sessions.map(sessionCard).join("")}`;
    })();
    return `<div class="drawer"><div class="row"><h4>${esc(sc)} · ${esc(run.slice(0, 13))}</h4><button id="ev-close" style="margin-left:auto">✕</button></div>${body}</div>`;
  }

  function render() {
    if (dead) return;
    const keep = root.querySelector("#ev-log")?.scrollTop;
    root.innerHTML = `
      <section><h3>Scoreboard <span class="sub">click a tile to drill down</span></h3>${tiles()}</section>
      <section><h3>Regression <span class="sub">latest vs previous</span></h3>${regression()}</section>
      <section><h3>Metrics <span class="sub">green ok · amber within 5% · red fails</span></h3>${matrix()}</section>
      <section><h3>Run</h3>${control()}${st.incomplete ? `<div class="dim">${st.incomplete} incomplete run dir(s) hidden</div>` : ""}</section>
      ${drawer()}`;
    const lg = root.querySelector("#ev-log");
    if (lg) lg.scrollTop = lg.scrollHeight;
  }

  async function open(run, sc) {
    if (!run) return;
    st.drawer = { run, sc };
    render();
    if (!st.detail[run]) {
      st.detail[run] = await getJson("/api/evals/run?id=" + encodeURIComponent(run));
      render();
    }
  }

  async function start() {
    const est = st.est[st.pick];
    if (!confirm(`Run "${st.pick}" live against the API?\nEstimated cost ~$${est ?? "?"}.`)) return;
    st.running = true;
    st.log = [];
    render();
    const onEvent = (ev) => {
      if (ev.type === "line") st.log.push(ev.text);
      else if (ev.type === "error") { st.log.push("error: " + ev.message); toast(ev.message); }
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
    if (id === "ev-close") { st.drawer = null; render(); }
    else if (id === "ev-run") start();
    else if (id === "ev-refresh") { st.detail = {}; load(); }
  });
  root.addEventListener("change", (e) => {
    if (e.target.id === "ev-pick") { st.pick = e.target.value; render(); }
  });

  load().catch((e) => { root.innerHTML = `<div class="viol">Failed to load evals: ${esc(e.message)}</div>`; });
  return { unmount() { dead = true; el.innerHTML = ""; } };
}
