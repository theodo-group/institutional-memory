export const meta = { id: "curator", title: "Curator", icon: "shield", order: 40 };

const OPS = {
  add: { g: "+", c: "var(--good)", t: "add" },
  supersede: { g: "⇧", c: "var(--info)", t: "supersede" },
  retract: { g: "⊘", c: "var(--bad)", t: "retract" },
  merge: { g: "⋈", c: "var(--violet)", t: "merge" },
  summary: { g: "≡", c: "var(--teal)", t: "summary" },
  promote: { g: "★", c: "var(--warn)", t: "promote" },
  prune: { g: "✂", c: "var(--accent)", t: "prune" },
};
const COLS = ["staged", "accepted", "rejected", "applied"];
const STATE_C = { idle: "var(--muted)", running: "var(--info)", done: "var(--good)", blocked: "var(--bad)" };

const CSS = `
.cur{--c-bg:var(--panel,#fff);--c-fg:var(--ink,#1f2430);--c-mut:var(--muted,#6b7480);--c-line:var(--line,#e3e6ea);--c-card:var(--bg,#f7f8fa);font:14px/1.4 system-ui,sans-serif;color:var(--c-fg);padding:16px;max-width:1280px;margin:0 auto;position:relative}
.cur *{box-sizing:border-box}
.cur h3{margin:0 0 8px;font-size:13px;text-transform:uppercase;letter-spacing:.06em;color:var(--c-mut);display:flex;gap:8px;align-items:center}
.cur .sec{margin:18px 0}
.cur .bar{display:flex;gap:10px;align-items:center;flex-wrap:wrap}
.cur .bar .sp{flex:1}
.cur button{font:inherit;border:1px solid var(--c-line);background:var(--c-card);color:inherit;border-radius:8px;padding:6px 12px;cursor:pointer}
.cur button.pri{background:var(--accent);border-color:var(--accent);color:#fff}
.cur button.dng{background:var(--bad);border-color:var(--bad);color:#fff}
.cur button:disabled{opacity:.5;cursor:default}
.cur button.sm{padding:2px 8px;font-size:12px}
.cur input,.cur select{font:inherit;border:1px solid var(--c-line);background:var(--c-bg);color:inherit;border-radius:6px;padding:4px 8px}
.cur .hint{color:var(--c-mut);font-size:12px}
.cur .pipe{display:flex;align-items:stretch;gap:0;flex-wrap:wrap}
.cur .node{flex:1;min-width:180px;border:2px solid var(--c-line);border-radius:12px;padding:12px;background:var(--c-card);display:flex;gap:10px;align-items:center;transition:border-color .2s,box-shadow .2s}
.cur .node .ic{width:36px;height:36px;border-radius:50%;display:grid;place-items:center;color:#fff;flex:none}
.cur .node b{display:block;font-size:15px}
.cur .node.running{box-shadow:0 0 0 4px color-mix(in srgb,var(--info) 25%,transparent);animation:curpulse 1.2s infinite}
@keyframes curpulse{50%{box-shadow:0 0 0 8px transparent}}
.cur .arrow{align-self:center;color:var(--c-mut);padding:0 6px;font-size:20px}
.cur .chip{display:inline-flex;align-items:center;gap:3px;font-size:11px;border-radius:999px;padding:1px 8px;border:1px solid var(--c-line);background:var(--c-bg);white-space:nowrap}
.cur .chip.warn{border-color:var(--bad);color:var(--bad)}
.cur .chip.fill{color:#fff;border-color:transparent}
.cur .board{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:10px}
@media (max-width:900px){.cur .board{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media (max-width:520px){.cur .board{grid-template-columns:1fr}}
.cur .col{background:var(--c-card);border:1px solid var(--c-line);border-radius:10px;padding:8px;min-height:80px}
.cur .col>h4{margin:2px 4px 8px;font-size:12px;color:var(--c-mut);display:flex;justify-content:space-between}
.cur .card{background:var(--c-bg);border:1px solid var(--c-line);border-left:4px solid var(--oc,#999);border-radius:8px;padding:8px;margin-bottom:8px;cursor:pointer}
.cur .card:hover{border-color:var(--oc,#999)}
.cur .card .top{display:flex;gap:8px;align-items:center}
.cur .card .opi{width:22px;height:22px;border-radius:50%;background:var(--oc);color:#fff;display:grid;place-items:center;font-size:12px;flex:none}
.cur .card .sub{font-weight:600;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.cur .card .chips{display:flex;flex-wrap:wrap;gap:4px;margin-top:6px}
.cur .card .acts{display:flex;gap:6px;margin-top:6px}
.cur .meter{height:6px;border-radius:3px;background:var(--c-line);overflow:hidden;margin-top:6px}
.cur .meter>i{display:block;height:100%;background:var(--info)}
.cur .grid2{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:14px}
.cur .panel{background:var(--c-card);border:1px solid var(--c-line);border-radius:10px;padding:12px}
.cur .viol{margin:8px 0 0;padding:0;list-style:none;font-size:13px}
.cur .viol li{padding:4px 0;border-top:1px solid var(--c-line);display:flex;gap:6px}
.cur .snap{display:flex;gap:8px;align-items:center;padding:6px 0;border-top:1px solid var(--c-line)}
.cur .snap:first-of-type{border-top:0}
.cur .hbar{display:flex;align-items:center;gap:8px;margin:5px 0;font-size:13px}
.cur .hbar .lab{width:120px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.cur .hbar .tr{flex:1;height:10px;background:var(--c-line);border-radius:5px;overflow:hidden}
.cur .hbar .tr>i{display:block;height:100%}
.cur .themes{display:grid;grid-template-columns:repeat(auto-fill,minmax(240px,1fr));gap:10px}
.cur .theme{background:var(--c-bg);border:1px solid var(--c-line);border-radius:10px;padding:10px}
.cur .theme b{display:flex;justify-content:space-between;gap:6px}
.cur .drawer{position:fixed;top:0;right:0;bottom:0;width:min(440px,100vw);background:var(--c-bg);border-left:1px solid var(--c-line);box-shadow:-8px 0 24px rgba(0,0,0,.2);padding:16px;overflow:auto;z-index:50}
.cur .drawer dl{display:grid;grid-template-columns:90px 1fr;gap:6px 10px;margin:12px 0}
.cur .drawer dt{color:var(--c-mut)}
.cur .drawer dd{margin:0;word-break:break-word}
.cur .banner{padding:6px 10px;border-radius:8px;background:color-mix(in srgb,var(--warn) 15%,transparent);border:1px solid var(--warn);font-size:12px}
.cur .empty{color:var(--c-mut);font-size:12px;padding:6px}
`;

const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

const ICON = {
  lock: '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="5" y="11" width="14" height="9" rx="2"/><path d="M8 11V8a4 4 0 0 1 8 0v3"/></svg>',
  pen: '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M4 20l4-1 11-11-3-3L5 16z"/></svg>',
  check: '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3"><path d="M5 12l5 5 9-10"/></svg>',
  warn: '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><path d="M12 3l10 18H2z"/><path d="M12 10v5M12 18v.5"/></svg>',
  clock: '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/></svg>',
};

export function ring(value, max, label, color = "var(--info)", size = 84) {
  const r = size / 2 - 7, c = 2 * Math.PI * r, f = Math.max(0, Math.min(1, max ? value / max : 0));
  return `<svg width="${size}" height="${size}" viewBox="0 0 ${size} ${size}" role="img" aria-label="${esc(label)}">
<circle cx="${size / 2}" cy="${size / 2}" r="${r}" fill="none" stroke="currentColor" stroke-opacity=".15" stroke-width="7"/>
<circle cx="${size / 2}" cy="${size / 2}" r="${r}" fill="none" stroke="${color}" stroke-width="7" stroke-linecap="round" stroke-dasharray="${c * f} ${c}" transform="rotate(-90 ${size / 2} ${size / 2})"/>
<text x="50%" y="50%" text-anchor="middle" dominant-baseline="central" font-size="${size / 5}" fill="currentColor">${esc(label)}</text></svg>`;
}

export function hbars(rows, color) {
  const max = Math.max(0.0001, ...rows.map((r) => r.v));
  return rows.map((r) => `<div class="hbar" title="${esc(r.title || "")}"><span class="lab">${esc(r.label)}</span><span class="tr"><i style="width:${(r.v / max) * 100}%;background:${r.color || color}"></i></span><span class="hint">${esc(r.text ?? r.v)}</span></div>`).join("");
}

export function groupByStatus(proposals) {
  const out = Object.fromEntries(COLS.map((c) => [c, []]));
  for (const p of proposals) (out[p.status] || (out[p.status] = [])).push(p);
  return out;
}

function scopeOf(ctx) {
  const st = ctx?.state || {};
  return st.user ? `user:${st.user}` : st.tenant ? `tenant:${st.tenant}` : "org";
}

export function mount(el, ctx) {
  if (!document.getElementById("cur-css")) {
    const st = document.createElement("style");
    st.id = "cur-css";
    st.textContent = CSS;
    document.head.appendChild(st);
  }
  const qs = new URLSearchParams(location.search);
  const S = {
    source: qs.get("source") === "live" ? "live" : "fixture", demoAuto: !qs.get("source"), accepted: new Set(),
    dry: true, approve: "auto", prefix: qs.get("prefix") || "", scope: qs.get("scope") || scopeOf(ctx),
    sessions: qs.get("sessions") || "", running: false, runId: null, error: null,
    phases: { light: "idle", rem: "idle", deep: "idle" }, counts: {},
    proposals: [], guard: null, snapshots: [], usage: null, summaries: [], drawer: null,
  };
  let alive = true;
  el.innerHTML = '<div class="cur"></div>';
  const root = el.firstChild;

  const toast = (m, tone = "bad") => (ctx?.ui?.toast ? ctx.ui.toast(m, tone) : console.log("[curator]", m));
  const ask = async (m, danger = true) => (ctx?.ui?.confirm ? ctx.ui.confirm(m, { ok: "Apply", danger }) : window.confirm(m));
  const base = () => ({ source: S.source, prefix: S.prefix, scope: S.scope });
  const qstr = (o) => new URLSearchParams(Object.entries(o).filter(([, v]) => v !== "" && v != null)).toString();

  async function jget(path, params = {}) {
    const r = await fetch(`${path}?${qstr({ ...base(), ...params })}`);
    const j = await r.json();
    if (!r.ok || j.error) throw new Error(j.error || r.statusText);
    return j;
  }
  async function jpost(path, body) {
    const r = await fetch(path, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ ...base(), ...body }) });
    const j = await r.json();
    if (!r.ok || j.error) throw new Error(j.error || r.statusText);
    return j;
  }
  async function stream(path, body, onEvent) {
    if (ctx?.stream) return ctx.stream(path, body, onEvent);
    const r = await fetch(path, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) });
    const rd = r.body.getReader(), dec = new TextDecoder();
    let buf = "";
    for (;;) {
      const { value, done } = await rd.read();
      if (done) break;
      buf += dec.decode(value, { stream: true });
      let i;
      while ((i = buf.indexOf("\n")) >= 0) {
        const line = buf.slice(0, i).trim();
        buf = buf.slice(i + 1);
        if (line) onEvent(JSON.parse(line));
      }
    }
  }

  const TRUST_KIND = { high: "verified", medium: "unverified", low: "untrusted" };
  function B(kind, value, title) {
    if (ctx?.ui?.badge) return ctx.ui.badge(kind, value, title ? { title } : {}).outerHTML;
    return chip(esc(value));
  }

  function chip(text, cls = "", style = "") {
    return `<span class="chip ${cls}" style="${style}">${text}</span>`;
  }

  function nodeHtml(id, title, mode, sub) {
    const st = S.phases[id], write = mode === "write";
    const n = S.counts[id];
    return `<div class="node ${st}" style="border-color:${st === "idle" ? "" : STATE_C[st]}" data-phase="${id}">
<span class="ic" style="background:${STATE_C[st]}" title="${write ? "can write memory" : "read-only"}">${write ? ICON.pen : ICON.lock}</span>
<div><b>${title}</b><span class="hint">${esc(st)}${n != null ? ` · ${n}` : ""} · ${esc(sub)}</span></div></div>`;
  }

  function cardHtml(p) {
    const o = OPS[p.op] || OPS.add;
    const flags = (p.flags || []).map((f) => chip(esc(f), /untrusted|contradict/.test(f) ? "warn" : "")).join("");
    const trust = B("trust", TRUST_KIND[p.trust] || "untrusted", `trust: ${p.trust || "none"}`);
    const origin = p.origin ? chip(esc(p.origin)) : "";
    const score = p.score != null ? `<div class="meter" title="usage score ${p.score}"><i style="width:${Math.round(p.score * 100)}%"></i></div>` : "";
    const acts = S.approve === "manual" && (p.status === "staged")
      ? `<div class="acts"><button class="sm pri" data-act="accepted">approve</button><button class="sm" data-act="rejected">reject</button></div>` : "";
    return `<div class="card" style="--oc:${o.c}" data-id="${esc(p.id)}" title="${esc(p.reason || p.rationale || "")}">
<div class="top"><span class="opi" title="${o.t}">${o.g}</span><span class="sub">${esc(p.subject)}</span></div>
<div class="chips">${origin}${trust}${flags}</div>${score}${acts}</div>`;
  }

  function guardHtml() {
    const g = S.guard;
    if (!g) return `<div class="empty">no verdict yet</div>`;
    const pct = (g.loss || 0) * 100, lim = g.max_loss * 100;
    const v = (g.violations || []).map((x) => `<li>${ICON.warn}<span>${esc(x)}</span></li>`).join("");
    return `<div class="bar">${B("verdict", g.ok ? "pass" : "fail", g.ok ? "guard passed" : "guard blocked")}
${g.fallback_used ? chip("append-only fallback used", "", "border-color:var(--warn)") : ""}
<span class="sp"></span><span class="hint">facts ${g.facts_before ?? "?"} → ${g.facts_after ?? "?"} · errors ${g.errors_before ?? "?"} → ${g.errors_after ?? "?"}</span></div>
${ctx?.ui?.gauge ? ctx.ui.gauge(+pct.toFixed(1), lim, "fact loss vs limit", { unit: "%" }).outerHTML : `<div class="hint">loss ${pct.toFixed(1)}% of ${lim.toFixed(0)}%</div>`}
<div class="hint">${g.lost}/${g.total} facts</div>
<ul class="viol">${v}</ul>`;
  }

  function snapsHtml() {
    if (!S.snapshots.length) return `<div class="empty">no snapshots</div>`;
    return '<div style="max-height:260px;overflow:auto">' + S.snapshots.map((s, i) => `<div class="snap"><span>${ICON.clock}</span><div style="flex:1;min-width:0"><b>${esc(s.store || s.store_id)}</b>
<div class="hint">${esc((s.created_at || "").replace("T", " ").slice(0, 16))} · ${s.files} files</div></div><button class="sm" data-restore="${i}">restore</button></div>`).join("") + "</div>";
  }

  function usageHtml() {
    const u = S.usage;
    if (!u) return `<div class="empty">no usage data</div>`;
    const o = u.observation;
    const head = u.ready ? "" : `<div class="bar" style="gap:16px">
<div style="text-align:center">${ring(Math.min(o.sessions, o.min_sessions), o.min_sessions, `${o.sessions}/${o.min_sessions}`, "var(--info)")}<div class="hint">sessions</div></div>
<div style="text-align:center">${ring(Math.min(o.days, o.min_days), o.min_days, `${Math.floor(o.days)}/${o.min_days}`, "var(--violet)")}<div class="hint">days</div></div>
<span class="hint" style="flex:1">insufficient data — promote/prune stays off</span></div>`;
    const top = hbars((u.top || []).map((r) => ({ label: r.subject, v: r.score, text: `${r.hits} hits`, title: r.fact_id })), "var(--info)");
    const cands = (u.candidates || []).map((c) => `<div class="hbar"><span class="chip fill" style="background:${OPS[c.op].c}">${OPS[c.op].g} ${c.op}</span><span class="lab" style="flex:1;width:auto">${esc(c.subject)}</span><span class="hint">${c.score ?? ""}</span></div>`).join("");
    return `${head}<h3 style="margin-top:12px">top facts</h3>${top || '<div class="empty">no hits yet</div>'}<h3 style="margin-top:12px">candidates</h3>${cands || '<div class="empty">none</div>'}`;
  }

  function themesHtml() {
    if (!S.summaries.length) return `<div class="empty">no summaries</div>`;
    return S.summaries.map((t) => `<div class="theme"><b><span>${esc(t.entity)}</span>${B("status", t.status)}</b>
<div class="hint" style="margin:4px 0">${t.facts ? `${t.facts} facts` : ""}</div><div>${esc(t.theme)}</div>
<div class="chips" style="margin-top:6px">${(t.tags || []).map((x) => chip(esc(x))).join("")}</div></div>`).join("");
  }

  function drawerHtml() {
    const d = S.drawer;
    if (!d) return "";
    return `<aside class="drawer"><div class="bar"><b style="flex:1">${esc(d.title)}</b><button class="sm" data-close>close</button></div>${d.html}</aside>`;
  }

  function render() {
    if (!alive) return;
    const by = groupByStatus(S.proposals);
    root.innerHTML = `
<div class="bar"><b style="font-size:18px">Curator</b><span class="hint">light → rem → deep, only deep writes</span>${S.source === "fixture" ? chip("demo", "fill", "background:var(--violet)") : ""}<span class="sp"></span>
<select data-f="source" title="data source"><option value="fixture"${S.source === "fixture" ? " selected" : ""}>demo (fixture)</option><option value="live"${S.source === "live" ? " selected" : ""}>live</option></select>
<select data-f="approve" title="approval mode"><option value="auto"${S.approve === "auto" ? " selected" : ""}>auto</option><option value="manual"${S.approve === "manual" ? " selected" : ""}>manual</option></select>
<label class="hint"><input type="checkbox" data-f="dry"${S.dry ? " checked" : ""}> dry-run</label>
${S.approve === "manual" && S.source === "live" && S.accepted.size ? `<button data-deep>Apply ${S.accepted.size} approved</button>` : ""}<button class="${S.dry ? "pri" : "dng"}" data-run ${S.running ? "disabled" : ""}>${S.running ? "running…" : S.dry ? "Run (dry)" : "Run and apply"}</button></div>
${S.source === "live" ? `<div class="bar" style="margin-top:8px"><input data-f="prefix" value="${esc(S.prefix)}" placeholder="prefix (blank = .stores.json)" size="22"><input data-f="scope" value="${esc(S.scope)}" placeholder="org | tenant:id" size="12"><input data-f="sessions" value="${esc(S.sessions)}" placeholder="session ids (comma)" size="28"><button data-reload>load</button></div>` : ""}
${S.error ? `<div class="banner" style="margin-top:8px">${esc(S.error)}</div>` : ""}
<div class="sec"><div class="pipe">${nodeHtml("light", "Light", "read", "dedupe")}<span class="arrow">→</span>${nodeHtml("rem", "REM", "read", "themes")}<span class="arrow">→</span>${nodeHtml("deep", "Deep", "write", "guard + apply")}</div></div>
<div class="sec"><h3>Proposals <span class="hint">${S.proposals.length}</span></h3><div class="board">${COLS.map((c) => `<div class="col"><h4><span>${c}</span><span>${by[c].length}</span></h4>${by[c].map(cardHtml).join("") || '<div class="empty">—</div>'}</div>`).join("")}</div></div>
<div class="grid2 sec"><div class="panel"><h3>Guard</h3>${guardHtml()}</div><div class="panel"><h3>Snapshots</h3>${snapsHtml()}</div></div>
<div class="grid2 sec"><div class="panel"><h3>Usage</h3>${usageHtml()}</div><div class="panel"><h3>REM themes</h3><div class="themes">${themesHtml()}</div></div></div>
${drawerHtml()}`;
  }

  let uiDrawer = null;
  function closeDrawer() {
    S.drawer = null;
    if (uiDrawer) { const d = uiDrawer; uiDrawer = null; d.close(); }
    else render();
  }
  function open(title, html) {
    if (ctx?.ui?.drawer) {
      uiDrawer?.close();
      const d = ctx.ui.drawer(title, html, { onClose: () => { uiDrawer = null; S.drawer = null; } });
      uiDrawer = d;
      d.body.addEventListener("click", (ev) => {
        const t = ev.target.closest("button");
        if (!t) return;
        if ("close" in t.dataset) closeDrawer();
        else if (t.dataset.confirmRestore != null) doRestore(+t.dataset.confirmRestore);
      });
      return;
    }
    S.drawer = { title, html };
    render();
  }

  function proposalDrawer(p) {
    const o = OPS[p.op] || OPS.add;
    open(`${o.g} ${p.op} · ${p.subject}`, `<dl><dt>id</dt><dd>${esc(p.id)}</dd><dt>phase</dt><dd>${esc(p.phase)}</dd><dt>status</dt><dd>${esc(p.status)}</dd>
<dt>origin</dt><dd>${esc(p.origin || "-")}</dd><dt>trust</dt><dd>${esc(p.trust || "none")}</dd><dt>flags</dt><dd>${esc((p.flags || []).join(", ") || "-")}</dd>
<dt>replaces</dt><dd>${esc((p.replaces || []).join(", ") || "-")}</dd><dt>score</dt><dd>${p.score ?? "-"}</dd><dt>target</dt><dd>${esc(p.target_path || "-")}</dd>
<dt>rationale</dt><dd>${esc(p.rationale || "-")}</dd><dt>reason</dt><dd>${esc(p.reason || "-")}</dd></dl>`);
  }

  async function restoreFlow(i) {
    const s = S.snapshots[i];
    try {
      const { plan } = await jpost("/api/curator/restore", { store_id: s.store_id, snapshot: s.path, dry_run: true });
      const rows = [["create", plan.create, "var(--good)"], ["update", plan.update, "var(--info)"], ["delete", plan.delete, "var(--bad)"]];
      const bars = hbars(rows.map(([k, v, c]) => ({ label: k, v: v.length, color: c, text: v.length })), "var(--info)");
      const lists = rows.map(([k, v]) => (v.length ? `<h3 style="margin-top:10px">${k}</h3>${v.map((x) => `<div class="hint">${esc(x)}</div>`).join("")}` : "")).join("");
      open(`Restore ${esc(s.store || s.store_id)}`, `<div class="hint">dry-run: nothing written yet</div>${bars}${lists}<div class="bar" style="margin-top:14px"><button class="dng" data-confirm-restore="${i}">Restore now</button><button data-close>cancel</button></div>`);
    } catch (e) {
      toast(`restore preview failed: ${e.message}`);
    }
  }

  async function doRestore(i) {
    const s = S.snapshots[i];
    if (!(await ask(`Restore ${s.store || s.store_id} from ${s.created_at}? Current content will be overwritten.`))) return;
    try {
      await jpost("/api/curator/restore", { store_id: s.store_id, snapshot: s.path, dry_run: false });
      closeDrawer();
      toast("restored", "good");
      ctx?.emit?.("memory:changed", { scope: S.scope });
    } catch (e) {
      toast(`restore failed: ${e.message}`);
    }
    render();
  }

  async function decide(id, status) {
    const p = S.proposals.find((x) => x.id === id);
    try {
      await jpost("/api/curator/decide", { proposal_id: id, status, run_id: S.runId });
      p.status = status;
      if (status === "accepted") S.accepted.add(id); else S.accepted.delete(id);
    } catch (e) {
      toast(`could not ${status}: ${e.message}`);
    }
    render();
  }

  function onEvent(e) {
    if (!alive) return;
    if (e.type === "start") S.runId = e.run_id;
    else if (e.type === "phase") {
      S.phases[e.phase] = e.state;
      if (e.count != null) S.counts[e.phase] = e.count;
    } else if (e.type === "proposal") {
      const i = S.proposals.findIndex((p) => p.id === e.proposal.id);
      if (i >= 0) S.proposals[i] = e.proposal; else S.proposals.push(e.proposal);
    } else if (e.type === "proposals") S.proposals = e.proposals;
    else if (e.type === "guard") S.guard = e.guard;
    else if (e.type === "usage") S.usage = e.usage;
    else if (e.type === "summaries") S.summaries = e.summaries;
    else if (e.type === "error") S.error = e.message;
    else if (e.type === "done" && e.applied > 0 && !S.dry) ctx?.emit?.("memory:changed", { scope: S.scope });
    render();
  }

  async function run(deepOnly = false) {
    if (!S.dry && !(await ask("Apply mode: the deep pass will write to the target store (snapshot first). Continue?"))) return;
    const keep = deepOnly ? S.proposals : [];
    Object.assign(S, { running: true, error: null, proposals: keep, guard: null, counts: {}, phases: { light: "idle", rem: "idle", deep: "idle" } });
    render();
    try {
      await stream("/api/curator/run", { ...base(), dry_run: S.dry, approve: S.approve, use_llm: true, today: ctx?.state?.today || undefined, max_cost_cents: ctx?.state?.max_cost_cents, deep_only: deepOnly, run_id: deepOnly ? S.runId : undefined, accept: [...S.accepted], sessions: S.sessions.split(/[,\s]+/).filter(Boolean) }, onEvent);
      S.snapshots = (await jget("/api/curator/snapshots")).snapshots;
    } catch (e) {
      S.error = e.message;
    }
    S.running = false;
    render();
  }

  async function load() {
    S.error = null;
    if (S.demoAuto) {
      S.demoAuto = false;
      try { S.source = (await jget("/api/curator/config")).default_source; } catch (e) { S.source = "fixture"; }
    }
    try {
      if (S.source === "fixture") {
        const b = await jget("/api/curator/fixture");
        Object.assign(S, { proposals: b.proposals, guard: b.guard, snapshots: b.snapshots, usage: b.usage, summaries: b.summaries, runId: b.run_id });
        for (const ph of ["light", "rem", "deep"]) S.phases[ph] = "idle";
      } else {
        S.snapshots = (await jget("/api/curator/snapshots")).snapshots;
        S.usage = await jget("/api/curator/usage").catch(() => null);
      }
    } catch (e) {
      S.error = e.message;
    }
    render();
  }

  root.addEventListener("change", (ev) => {
    const f = ev.target.dataset?.f;
    if (!f) return;
    S[f] = ev.target.type === "checkbox" ? ev.target.checked : ev.target.value;
    if (f === "source") { S.proposals = []; S.guard = null; S.summaries = []; load(); } else if (f !== "prefix" && f !== "scope" && f !== "sessions") render();
  });
  root.addEventListener("click", (ev) => {
    const t = ev.target.closest("button, .card");
    if (!t) return;
    if ("run" in t.dataset) run(); else if ("deep" in t.dataset) run(true);
    else if ("reload" in t.dataset) load();
    else if ("close" in t.dataset) closeDrawer();
    else if (t.dataset.restore != null) restoreFlow(+t.dataset.restore);
    else if (t.dataset.confirmRestore != null) doRestore(+t.dataset.confirmRestore);
    else if (t.dataset.act) decide(t.closest(".card").dataset.id, t.dataset.act);
    else if (t.classList.contains("card")) proposalDrawer(S.proposals.find((p) => p.id === t.dataset.id));
  });

  const offs = ["tenant", "user", "today"].map((k) => ctx?.on?.(`state:${k}`, () => {
    if (!qs.get("scope")) S.scope = scopeOf(ctx);
    if (S.source === "live" && !S.running) { S.proposals = []; S.guard = null; S.summaries = []; load(); }
  }));
  render();
  load();
  return { unmount() { alive = false; offs.forEach((f) => typeof f === "function" && f()); closeDrawer(); el.innerHTML = ""; } };
}
