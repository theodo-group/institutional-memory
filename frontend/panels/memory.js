export const meta = { id: "memory", title: "Memory", icon: "🧠", order: 20 };

const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const DAY = 86400000;
const t = (d) => Date.parse(d + "T00:00:00Z");
const iso = (ms) => new Date(ms).toISOString().slice(0, 10);

const COLORS = {
  status: { active: "#2fa66a", superseded: "#8a8f98", retracted: "#d6453d" },
  authority: { policy: "#6a4fd6", directory: "#2f7fd6", handbook: "#2aa3a3", user: "#d99a1e", inferred: "#8a8f98" },
  origin: { doc: "#2f7fd6", user: "#d99a1e", session: "#8a63d2", system: "#6b7280" },
  trust: { verified: "#2fa66a", unverified: "#d99a1e", untrusted: "#d6453d" },
  conf: { high: "#2fa66a", medium: "#d99a1e", low: "#d6453d" },
  state: { live: "#2fa66a", expired: "#d6453d", future: "#2f7fd6", superseded: "#8a8f98", retracted: "#d6453d" },
};
const TRUST_ICON = { verified: "✔", unverified: "?", untrusted: "⚠" };
const GROUPS = { pol: "Policies", proc: "Processes", people: "People", svc: "Services", cust: "Customers", gap: "Gaps" };
const KIND_ORDER = ["person", "role", "team", "service", "policy", "process", "customer"];

const CSS = `
.mm{font:13px/1.4 system-ui,sans-serif;color:var(--text,#1d2127);display:flex;flex-direction:column;gap:14px;padding:12px}
.mm *{box-sizing:border-box}
.mm .row{display:flex;gap:8px;align-items:center;flex-wrap:wrap}
.mm .dim{opacity:.6}
.mm h3{margin:0;font-size:12px;text-transform:uppercase;letter-spacing:.06em;opacity:.65;display:flex;gap:8px;align-items:center}
.mm button,.mm select,.mm input[type=date]{font:inherit;padding:3px 9px;border-radius:6px;border:1px solid var(--border,#c5cad2);background:var(--panel,#f5f6f8);color:inherit;cursor:pointer}
.mm button.on{background:#3b6fe0;color:#fff;border-color:#3b6fe0}
.mm .stores{display:grid;grid-template-columns:repeat(auto-fill,minmax(210px,1fr));gap:10px}
.mm .store{border:1px solid var(--border,#d9dde3);border-radius:8px;padding:8px 10px;background:var(--panel,#fff);cursor:pointer;display:flex;flex-direction:column;gap:5px}
.mm .store.sel{border-color:#3b6fe0;box-shadow:0 0 0 2px #3b6fe033}
.mm .store.over{border-color:#d6453d}
.mm .g{display:flex;gap:6px;align-items:center;font-size:11px}
.mm .g .tr{flex:1;height:6px;border-radius:3px;background:#8a8f9835;overflow:hidden}
.mm .g .fl{height:100%;border-radius:3px}
.mm .badge{display:inline-flex;align-items:center;gap:3px;padding:0 7px;border-radius:9px;font-size:11px;font-weight:600;color:#fff;line-height:18px;white-space:nowrap}
.mm .chip{display:inline-flex;align-items:center;gap:4px;padding:0 8px;border-radius:9px;font-size:11px;border:1px solid var(--border,#c5cad2);line-height:18px}
.mm .cnt{padding:2px 9px;border-radius:12px;font-weight:700;color:#fff;cursor:pointer;border:0}
.mm .scrub{display:flex;gap:8px;align-items:center;flex:1;min-width:260px}
.mm .scrub input[type=range]{flex:1}
.mm .grp{border:1px solid var(--border,#d9dde3);border-radius:8px;background:var(--panel,#fff);overflow:hidden}
.mm .grp>.gh{padding:4px 10px;font-weight:600;background:#8a8f9818;font-size:12px;display:flex;gap:8px}
.mm .fact{display:grid;grid-template-columns:4px 1fr auto;gap:8px;padding:6px 10px;border-top:1px solid var(--border,#e6e9ee);cursor:pointer;align-items:center}
.mm .fact:hover{background:#3b6fe010}
.mm .fact.dead{opacity:.55}
.mm .fact .claim{font-weight:500;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.mm .fact .sub{display:flex;gap:5px;align-items:center;flex-wrap:wrap;margin-top:2px}
.mm .heat{width:4px;align-self:stretch;border-radius:2px}
.mm .vb{width:110px;height:8px;position:relative;background:#8a8f9830;border-radius:4px}
.mm .vb i{position:absolute;top:0;bottom:0;border-radius:4px}
.mm .vb b{position:absolute;top:-2px;bottom:-2px;width:2px;background:#d6453d}
.mm .cols{display:grid;grid-template-columns:minmax(0,3fr) minmax(280px,2fr);gap:14px}
@media(max-width:1000px){.mm .cols{grid-template-columns:1fr}}
.mm .card{border:1px solid var(--border,#d9dde3);border-radius:8px;background:var(--panel,#fff);padding:8px;overflow:auto}
.mm .dr{position:fixed;top:0;right:0;bottom:0;width:min(620px,96vw);background:var(--panel,#fff);color:var(--text,#1d2127);box-shadow:-4px 0 18px rgba(0,0,0,.3);z-index:60;overflow:auto;padding:14px;display:flex;flex-direction:column;gap:10px}
.mm .dr pre{background:#14171c;color:#cfd6df;padding:8px;border-radius:6px;overflow:auto;font:11px/1.35 ui-monospace,monospace;white-space:pre-wrap}
.mm .iss{display:flex;gap:8px;align-items:flex-start;padding:5px 0;border-bottom:1px solid var(--border,#e6e9ee);cursor:pointer}
.mm svg text{fill:currentColor}
.mm .lnk{color:#3b6fe0;cursor:pointer;text-decoration:underline}
`;

const badge = (label, color, title) => `<span class="badge" style="background:${color || "#8a8f98"}" title="${esc(title || label)}">${esc(label)}</span>`;

function validityBar(f, range, asOf) {
  const lo = t(range.min), hi = t(range.max), span = Math.max(hi - lo, DAY);
  const pos = (ms) => Math.max(0, Math.min(100, ((ms - lo) / span) * 100));
  const a = f.effective_from ? pos(t(f.effective_from)) : 0;
  const b = f.valid_until ? pos(t(f.valid_until)) : 100;
  const col = COLORS.state[f.state] || "#8a8f98";
  return `<div class="vb" title="${esc(f.effective_from || "?")} → ${esc(f.valid_until || "open")}"><i style="left:${a}%;width:${Math.max(b - a, 1.5)}%;background:${col}"></i><b style="left:${pos(asOf)}%"></b></div>`;
}

function heatColor(u) {
  if (!u) return "transparent";
  const s = Math.max(0, Math.min(1, u.score));
  return `hsl(${Math.round(210 - s * 190)} 80% ${60 - s * 12}%)`;
}

function chainSvg(ids, byId, asOf) {
  const items = ids.map((i) => byId[i]).filter(Boolean);
  const w = 560, rowH = 44, pad = 10;
  const dates = items.flatMap((f) => [f.effective_from, f.valid_until]).filter(Boolean).map(t).concat(asOf);
  const lo = Math.min(...dates), hi = Math.max(...dates, lo + DAY), x = (ms) => pad + ((ms - lo) / (hi - lo)) * (w - 2 * pad);
  let s = `<svg width="100%" viewBox="0 0 ${w} ${items.length * rowH + 22}">`;
  items.forEach((f, k) => {
    const y = k * rowH + 6, x0 = x(f.effective_from ? t(f.effective_from) : lo), x1 = x(f.valid_until ? t(f.valid_until) : hi);
    const col = COLORS.state[f.state] || "#8a8f98";
    s += `<rect x="${x0}" y="${y}" width="${Math.max(x1 - x0, 4)}" height="16" rx="4" fill="${col}" opacity=".85"/>`;
    s += `<text x="${x0}" y="${y + 29}" font-size="10">${esc(f.effective_from || "?")} → ${esc(f.valid_until || "open")} · ${esc(f.authority || "")}</text>`;
    if (k) {
      const p = items[k - 1], px = x(p.valid_until ? t(p.valid_until) : hi);
      s += `<path d="M${px} ${y - 28} L${x0} ${y + 8}" stroke="${col}" fill="none" stroke-dasharray="3 2" marker-end="url(#ar)"/>`;
    }
  });
  const ax = x(asOf);
  s += `<line x1="${ax}" x2="${ax}" y1="0" y2="${items.length * rowH}" stroke="#d6453d" stroke-width="1.5"/>`;
  s += `<text x="${ax + 3}" y="${items.length * rowH + 14}" font-size="10" style="fill:#d6453d">as of ${iso(asOf)}</text>`;
  return s + `<defs><marker id="ar" markerWidth="6" markerHeight="6" refX="5" refY="3" orient="auto"><path d="M0 0 L6 3 L0 6z" fill="#8a8f98"/></marker></defs></svg>`;
}

function timelineSvg(snap, byId, asOf) {
  const subs = Object.keys(snap.chains);
  if (!subs.length) return `<span class="dim">No supersessions</span>`;
  const lo = t(snap.range.min), hi = Math.max(t(snap.range.max), lo + DAY), w = 760, lw = 230, rowH = 22;
  const x = (ms) => lw + ((Math.max(lo, Math.min(hi, ms)) - lo) / (hi - lo)) * (w - lw - 8);
  let s = `<svg width="100%" viewBox="0 0 ${w} ${subs.length * rowH + 18}" style="min-width:560px">`;
  subs.forEach((sub, r) => {
    const y = r * rowH + 4;
    s += `<text x="0" y="${y + 12}" font-size="11" data-subject="${esc(sub)}" style="cursor:pointer">${esc(sub.length > 36 ? "…" + sub.slice(-35) : sub)}</text>`;
    snap.chains[sub].map((i) => byId[i]).filter(Boolean).forEach((f) => {
      const x0 = x(f.effective_from ? t(f.effective_from) : lo), x1 = x(f.valid_until ? t(f.valid_until) : hi);
      s += `<rect data-fact="${esc(f.id)}" x="${x0}" y="${y}" width="${Math.max(x1 - x0 - 1, 3)}" height="14" rx="3" fill="${COLORS.state[f.state] || "#8a8f98"}" opacity="${f.state === "live" ? 1 : 0.5}" style="cursor:pointer"><title>${esc(f.claim)}</title></rect>`;
    });
  });
  const ax = x(asOf);
  return s + `<line x1="${ax}" x2="${ax}" y1="0" y2="${subs.length * rowH}" stroke="#d6453d" stroke-width="1.5"/></svg>`;
}

function graphSvg(relations) {
  if (!relations.length) return `<span class="dim">No relations at this date</span>`;
  const nodes = new Map(), kinds = {};
  const add = (id) => { if (!nodes.has(id)) { const k = id.split(":")[0]; nodes.set(id, { id, kind: k }); (kinds[k] ||= []).push(id); } };
  relations.forEach((r) => { add(r.entity); add(r.object_ref); });
  const cols = Object.keys(kinds).sort((a, b) => (KIND_ORDER.indexOf(a) + 99) % 99 - (KIND_ORDER.indexOf(b) + 99) % 99 || a.localeCompare(b));
  const cw = 170, rh = 24, w = cols.length * cw + 10, h = Math.max(...cols.map((c) => kinds[c].length)) * rh + 30;
  cols.forEach((c, ci) => kinds[c].sort().forEach((id, ri) => Object.assign(nodes.get(id), { x: ci * cw + 8, y: 26 + ri * rh })));
  const name = (id) => id.split(":")[1].replace(/-/g, " ");
  let s = `<svg width="100%" viewBox="0 0 ${w} ${h}" style="min-width:${Math.min(w, 520)}px">`;
  cols.forEach((c, ci) => (s += `<text x="${ci * cw + 8}" y="12" font-size="10" opacity=".6">${esc(c.toUpperCase())}</text>`));
  relations.forEach((r) => {
    const a = nodes.get(r.entity), b = nodes.get(r.object_ref);
    const [l, rr] = a.x <= b.x ? [a, b] : [b, a];
    const x1 = l.x + 130, y1 = l.y - 4, x2 = rr.x, y2 = rr.y - 4, mx = (x1 + x2) / 2;
    s += `<path d="M${x1} ${y1} C${mx} ${y1} ${mx} ${y2} ${x2} ${y2}" fill="none" stroke="#8a8f98" stroke-width="1.2" opacity=".7"><title>${esc(r.predicate || "")}: ${esc(r.claim)}</title></path>`;
  });
  nodes.forEach((n) => {
    s += `<g data-fact="${esc(relations.find((r) => r.entity === n.id || r.object_ref === n.id).fact_id)}" style="cursor:pointer"><rect x="${n.x}" y="${n.y - 14}" width="130" height="18" rx="5" fill="${n.kind === "person" ? "#3b6fe0" : n.kind === "role" ? "#6a4fd6" : "#2aa3a3"}" opacity=".18" stroke="#8a8f98"/><text x="${n.x + 6}" y="${n.y}" font-size="11">${esc(name(n.id).slice(0, 20))}</text></g>`;
  });
  return s + "</svg>";
}

export function mount(el, ctx) {
  const st = { snap: null, asOf: ctx.state?.today || iso(Date.now()), source: new URLSearchParams(location.search).get("source") || "live", showAll: false, finger: null, drawer: null, range: null, playing: null, err: null };
  const style = document.createElement("style");
  style.textContent = CSS;
  const root = document.createElement("div");
  root.className = "mm";
  el.append(style, root);
  let alive = true, timer = null, debounce = null, seq = 0;

  const qs = (extra = {}) => {
    const p = new URLSearchParams({ source: st.source, scope: ctx.state?.scope || "org", as_of: st.asOf, ...extra });
    if (ctx.state?.tenant) p.set("tenant", ctx.state.tenant);
    if (ctx.state?.user) p.set("user", ctx.state.user);
    return p.toString();
  };
  const get = async (path, extra) => {
    const r = await fetch(`${path}?${qs(extra)}`);
    const j = await r.json();
    if (!r.ok || j.error) throw new Error(j.error || r.statusText);
    return j;
  };

  async function load() {
    const my = ++seq;
    try {
      const snap = await get("/api/memory/snapshot");
      if (my !== seq || !alive) return;
      st.snap = snap;
      st.err = null;
      if (!st.range && snap.range.min) st.range = { ...snap.range };
      else if (st.range && snap.range.min) st.range = { min: snap.range.min < st.range.min ? snap.range.min : st.range.min, max: snap.range.max > st.range.max ? snap.range.max : st.range.max };
    } catch (e) {
      st.err = e.message;
    }
    render();
  }

  async function poll() {
    if (!alive || document.hidden || st.source.startsWith("fixture:")) return;
    try {
      const f = (await get("/api/memory/fingerprint")).fingerprint;
      if (st.finger !== null && f !== st.finger) await load();
      st.finger = f;
    } catch {}
  }

  const byId = () => Object.fromEntries((st.snap?.facts || []).map((f) => [f.id, f]));

  function factRow(f, range, asOfMs) {
    const u = f.usage;
    const tag = u?.tag === "promote" ? `<span class="chip" style="color:#2fa66a" title="promote candidate">▲ promote</span>` : u?.tag === "prune" ? `<span class="chip" style="color:#d6453d" title="prune candidate">▼ prune</span>` : "";
    const conflict = f.conflict_with.length ? `<span title="conflicts with ${esc(f.conflict_with.join(", "))}" style="color:#d6453d">⚡</span>` : "";
    const trust = f.trust ? badge(`${TRUST_ICON[f.trust]} ${f.trust}`, COLORS.trust[f.trust], "trust") : "";
    return `<div class="fact ${["live"].includes(f.state) ? "" : "dead"}" data-fact="${esc(f.id)}">
      <div class="heat" style="background:${heatColor(u)}" title="${u ? `score ${u.score} · ${u.hits} hits` : "no usage data"}"></div>
      <div style="min-width:0"><div class="claim" title="${esc(f.claim)}">${conflict} ${esc(f.claim)}</div>
        <div class="sub">${badge(f.state === "live" ? "live" : f.status === "superseded" ? "superseded" : f.state, COLORS.state[f.state], "state at as-of")}
        ${f.authority ? badge(f.authority, COLORS.authority[f.authority], "authority") : ""}
        ${f.origin ? badge(f.origin, COLORS.origin[f.origin], "origin") : ""}${trust}
        ${f.confidence ? `<span title="confidence: ${f.confidence}" style="color:${COLORS.conf[f.confidence]}">●</span>` : ""}
        ${snapChain(f)}${tag}${u ? `<span class="dim" title="hits">⌖${u.hits}</span>` : ""}</div></div>
      ${validityBar(f, range, asOfMs)}</div>`;
  }
  const snapChain = (f) => (st.snap.chains[f.subject] ? `<span class="chip" title="versions">⇢ ${st.snap.chains[f.subject].length}</span>` : "");

  function renderStores() {
    const sel = ctx.state?.scope || "org";
    return `<div class="stores">${st.snap.stores.map((s) => {
      const pf = s.max_files ? Math.min(100, (s.files / s.max_files) * 100) : 0, pc = s.max_chars ? Math.min(100, (s.chars / s.max_chars) * 100) : 0;
      const col = (p) => (p >= 100 ? "#d6453d" : p >= 80 ? "#d99a1e" : "#2fa66a");
      return `<div class="store ${s.scope === sel ? "sel" : ""} ${s.over_budget ? "over" : ""}" data-scope="${s.scope}">
        <div class="row"><b>${s.scope}</b><span class="dim">${esc(s.name)}</span>${s.over_budget ? badge("over budget", "#d6453d") : ""}</div>
        <div class="g">📄<div class="tr"><div class="fl" style="width:${pf}%;background:${col(pf)}"></div></div>${s.files}/${s.max_files ?? "∞"}</div>
        <div class="g">Aa<div class="tr"><div class="fl" style="width:${pc}%;background:${col(pc)}"></div></div>${(s.chars / 1000).toFixed(1)}k/${s.max_chars ? s.max_chars / 1000 + "k" : "∞"}</div></div>`;
    }).join("")}</div>`;
  }

  function renderFacts() {
    const range = st.range || st.snap.range, asOfMs = t(st.asOf);
    const facts = st.snap.facts.filter((f) => st.showAll || f.state === "live" || f.state === "expired" || f.state === "future");
    const groups = {};
    facts.forEach((f) => {
      const parts = f.subject.split(".");
      const key = GROUPS[parts[0]] || parts[0];
      (groups[key] ||= []).push(f);
    });
    const html = Object.keys(groups).sort().map((g) => `<div class="grp"><div class="gh">${esc(g)}<span class="dim">${groups[g].length}</span></div>${groups[g].sort((a, b) => a.subject.localeCompare(b.subject) || (a.effective_from || "").localeCompare(b.effective_from || "")).map((f) => factRow(f, range, asOfMs)).join("")}</div>`).join("");
    return html || `<span class="dim">No facts</span>`;
  }

  function render() {
    if (!alive) return;
    const s = st.snap;
    if (!s) { root.innerHTML = st.err ? `<div style="color:#d6453d">⚠ ${esc(st.err)}</div>` : `<span class="dim">Loading…</span>`; return; }
    const range = st.range || s.range, lo = range.min ? t(range.min) : Date.now(), hi = range.max ? t(range.max) : lo;
    const days = Math.max(1, Math.round((hi - lo) / DAY) + 60);
    const val = Math.max(0, Math.min(days, Math.round((t(st.asOf) - lo) / DAY)));
    const nErr = s.counts.error || 0, nWarn = s.counts.warning || 0;
    const open = document.activeElement?.dataset?.keep;
    root.innerHTML = `
      ${st.err ? `<div style="color:#d6453d">⚠ ${esc(st.err)}</div>` : ""}
      <div class="row">
        <div class="scrub" title="as-of date">🕒 <input type="date" data-keep="d" value="${st.asOf}"><input type="range" data-keep="r" min="0" max="${days}" value="${val}"><button data-act="play">${st.playing ? "⏸" : "▶"}</button><button data-act="today" title="today">⌂</button></div>
        <select data-act="source" title="source"><option value="live"${st.source === "live" ? " selected" : ""}>live</option><option value="fixture:round1"${st.source === "fixture:round1" ? " selected" : ""}>fixture round1</option><option value="fixture:round2"${st.source === "fixture:round2" ? " selected" : ""}>fixture round2</option></select>
        <button data-act="all" class="${st.showAll ? "on" : ""}" title="include superseded/retracted">history</button>
        <button class="cnt" data-act="issues" style="background:${nErr ? "#d6453d" : nWarn ? "#d99a1e" : "#2fa66a"}" title="integrity issues">${nErr ? "⛔ " + nErr : ""}${nErr && nWarn ? " · " : ""}${nWarn ? "⚠ " + nWarn : ""}${!nErr && !nWarn ? "✔ clean" : ""}</button>
        <button data-act="raw" title="raw markdown">&lt;/&gt;</button>
        <span class="dim" title="usage observation">${s.usage_observed.sessions ? `⌖ ${s.usage_observed.sessions} sessions` : "⌖ no usage yet"}</span>
      </div>
      ${renderStores()}
      <div class="cols">
        <div style="display:flex;flex-direction:column;gap:8px"><h3>Facts <span class="dim" style="text-transform:none">as of ${esc(st.asOf)}</span></h3>${renderFacts()}</div>
        <div style="display:flex;flex-direction:column;gap:14px">
          <div><h3>Relations</h3><div class="card">${graphSvg(s.relations)}</div></div>
          <div><h3>Supersession timeline</h3><div class="card">${timelineSvg(s, byId(), t(st.asOf))}</div></div>
        </div>
      </div>
      ${st.drawer ? `<div class="dr">${st.drawer.html}</div>` : ""}`;
    if (open) root.querySelector(`[data-keep="${open}"]`)?.focus();
  }

  const closeBtn = `<div class="row"><button data-act="close">✕</button></div>`;

  function openFact(id) {
    const f = byId()[id];
    if (!f) return;
    const chain = st.snap.chains[f.subject];
    const rows = ["subject", "source", "authority", "origin", "trust", "confidence", "effective_from", "valid_until", "observed_at", "superseded_by", "scope", "path", "note"]
      .filter((k) => f[k]).map((k) => `<tr><td class="dim">${k}</td><td>${esc(f[k])}</td></tr>`).join("");
    const u = f.usage ? `<div class="row">⌖ score <b>${f.usage.score}</b> · ${f.usage.hits} hits · ${f.usage.queries} queries · ${f.usage.sessions} sessions</div>` : "";
    const conf = f.conflict_with.map((c) => `<span class="lnk" data-fact="${esc(c)}">⚡ ${esc(c)}</span>`).join(" ");
    st.drawer = { html: `${closeBtn}<h3>${esc(f.subject)}</h3><div><b>${esc(f.claim)}</b></div>${u}${conf}${chain ? chainSvg(chain, byId(), t(st.asOf)) : ""}<table>${rows}</table>` };
    render();
  }

  function openIssues() {
    const list = st.snap.issues.length ? st.snap.issues.map((i) => `<div class="iss" ${i.fact_id ? `data-fact="${esc(i.fact_id)}"` : ""}>${i.severity === "error" ? "⛔" : "⚠"}<div><b>${esc(i.kind)}</b> <span class="dim">${esc(i.path || "")}</span><div>${esc(i.message)}</div></div></div>`).join("") : `<span class="dim">No issues</span>`;
    st.drawer = { html: `${closeBtn}<h3>Integrity issues</h3>${list}` };
    render();
  }

  async function openRaw() {
    st.drawer = { html: `${closeBtn}<span class="dim">Loading…</span>` };
    render();
    try {
      const raw = await get("/api/memory/raw");
      const sid = {};
      st.snap.stores.forEach((s) => (sid[s.scope] = s.id));
      st.drawer = { html: `${closeBtn}<h3>Raw files</h3>${raw.files.map((f) => `<details><summary>${esc(f.scope)}:${esc(f.path)} <span class="dim">${f.content.length} chars</span>${f.memory_id ? ` <span class="lnk" data-versions="${esc(f.memory_id)}|${esc(sid[f.scope])}">history</span>` : ""}</summary><pre>${esc(f.content)}</pre><div data-vh="${esc(f.memory_id || "")}"></div></details>`).join("")}` };
    } catch (e) {
      st.drawer = { html: `${closeBtn}<div style="color:#d6453d">${esc(e.message)}</div>` };
    }
    render();
  }

  async function showVersions(el) {
    const [mid, sid] = el.dataset.versions.split("|");
    const box = el.closest("details").querySelector("[data-vh]");
    box.textContent = "Loading…";
    try {
      const v = (await get("/api/memory/versions", { memory_id: mid, store_id: sid })).versions;
      box.innerHTML = v.map((x) => `<details><summary>${esc(x.created_at.slice(0, 19))} · ${esc(x.operation)} · ${esc(x.actor || "")}</summary><pre>${esc(x.content || "")}</pre></details>`).join("");
    } catch (e) {
      box.textContent = e.message;
    }
  }

  function setAsOf(d) {
    if (!d || d === st.asOf) return;
    st.asOf = d;
    clearTimeout(debounce);
    debounce = setTimeout(load, 120);
    try { ctx.emit?.("state", { today: d }); } catch {}
  }

  function togglePlay() {
    if (st.playing) { clearInterval(st.playing); st.playing = null; render(); return; }
    const hi = st.range ? t(st.range.max) + 30 * DAY : t(st.asOf);
    if (t(st.asOf) >= hi) st.asOf = st.range.min;
    st.playing = setInterval(() => {
      const next = t(st.asOf) + 7 * DAY;
      if (next > hi) { clearInterval(st.playing); st.playing = null; render(); return; }
      st.asOf = iso(next);
      load();
    }, 450);
    render();
  }

  root.addEventListener("click", (e) => {
    const a = e.target.closest("[data-act]"), f = e.target.closest("[data-fact]"), sc = e.target.closest("[data-scope]"), sub = e.target.closest("[data-subject]"), v = e.target.closest("[data-versions]");
    if (v) return showVersions(v);
    if (a) {
      const act = a.dataset.act;
      if (act === "close") { st.drawer = null; render(); }
      else if (act === "issues") openIssues();
      else if (act === "raw") openRaw();
      else if (act === "all") { st.showAll = !st.showAll; render(); }
      else if (act === "play") togglePlay();
      else if (act === "today") { st.asOf = iso(Date.now()); load(); }
      return;
    }
    if (f) return openFact(f.dataset.fact);
    if (sub) { const first = st.snap.chains[sub.dataset.subject]?.slice(-1)[0]; if (first) openFact(first); return; }
    if (sc) {
      if (ctx.state) ctx.state.scope = sc.dataset.scope;
      try { ctx.emit?.("state", { scope: sc.dataset.scope }); } catch {}
      load();
    }
  });
  root.addEventListener("change", (e) => {
    if (e.target.dataset.act === "source") { st.source = e.target.value; st.snap = null; st.finger = null; st.range = null; load(); }
    else if (e.target.dataset.keep === "d") setAsOf(e.target.value);
  });
  root.addEventListener("input", (e) => {
    if (e.target.dataset.keep === "r") setAsOf(iso(t(st.range.min) + Number(e.target.value) * DAY));
  });

  const off = ctx.on?.("state", () => {
    if (ctx.state?.today && ctx.state.today !== st.asOf) st.asOf = ctx.state.today;
    load();
  });
  load();
  timer = setInterval(poll, 4000);

  return {
    unmount() {
      alive = false;
      clearInterval(timer);
      clearInterval(st.playing);
      clearTimeout(debounce);
      if (typeof off === "function") off();
      root.remove();
      style.remove();
    },
  };
}
