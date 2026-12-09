export const meta = { id: "memory", title: "Memory", icon: "brain", order: 20, group: "Knowledge",
  sections: [{ id: "facts", title: "Facts" }, { id: "graph", title: "Graph & history" }, { id: "stores", title: "Stores" }] };

const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const DAY = 86400000;
const t = (d) => Date.parse(d + "T00:00:00Z");
const iso = (ms) => new Date(ms).toISOString().slice(0, 10);

const STATE_VAR = { live: "--good", expired: "--bad", future: "--info", superseded: "--muted", retracted: "--bad" };
const CONF_VAR = { high: "--good", medium: "--warn", low: "--bad" };
const sv = (st) => `var(${STATE_VAR[st] || "--muted"})`;
const GROUPS = { pol: "Policies", proc: "Processes", people: "People", svc: "Services", cust: "Customers", gap: "Gaps" };
const KIND_ORDER = ["person", "role", "team", "service", "policy", "process", "customer"];

const CSS = `
.mm{display:flex;flex-direction:column;gap:12px;padding:12px;overflow:auto;flex:1;min-height:0;font-size:13px}
.mm .row{display:flex;gap:8px;align-items:center;flex-wrap:wrap}
.mm h3{margin:0;font-size:11px;text-transform:uppercase;letter-spacing:.06em;color:var(--muted);display:flex;gap:8px;align-items:center}
.mm .stores{display:grid;grid-template-columns:repeat(auto-fill,minmax(190px,1fr));gap:8px}
.mm .store{border:1px solid var(--line);border-radius:10px;padding:7px 10px;background:var(--panel);cursor:pointer;display:flex;flex-direction:column;gap:5px;text-align:left}
.mm .store.sel{border-color:var(--accent);box-shadow:0 0 0 2px var(--accent-soft)}
.mm .scrub{display:flex;gap:6px;align-items:center;flex:1;min-width:200px}
.mm .scrub input[type=range]{flex:1;accent-color:var(--accent)}
.mm select{border:1px solid var(--line);border-radius:8px;background:var(--panel);padding:2px 6px;font-size:12px}
.mm .grp{border:1px solid var(--line);border-radius:10px;background:var(--panel);overflow:hidden}
.mm .gh{padding:4px 10px;font-weight:600;background:var(--code);font-size:12px;display:flex;gap:8px;align-items:center}
.mm .fact{display:grid;grid-template-columns:4px 1fr auto;gap:8px;padding:6px 10px;border-top:1px solid var(--line);cursor:pointer;align-items:center;width:100%;text-align:left}
.mm .fact:hover{background:var(--accent-soft)}
.mm .fact.dead{opacity:.55}
.mm .claim{font-weight:500;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.mm .sub{display:flex;gap:5px;align-items:center;flex-wrap:wrap;margin-top:2px}
.mm .heat{width:4px;align-self:stretch;border-radius:2px}
.mm .vb{width:90px;height:8px;position:relative;background:var(--code);border-radius:4px}
.mm .vb i{position:absolute;top:0;bottom:0;border-radius:4px}
.mm .vb b{position:absolute;top:-2px;bottom:-2px;width:2px;background:var(--accent)}
.mm .cols{display:grid;grid-template-columns:minmax(0,1fr);gap:12px}
.mm.wide .cols{grid-template-columns:repeat(2,minmax(0,1fr))}
.mm .blk{display:flex;flex-direction:column;gap:8px}
.mm .card{border:1px solid var(--line);border-radius:10px;background:var(--panel);padding:8px;overflow:auto}
.mm svg text{fill:var(--ink2)}
.mm .lnk{color:var(--accent);cursor:pointer;text-decoration:underline}
.mm .cnt.t-good,.mm .cnt.t-warn,.mm .cnt.t-bad{background:var(--ts);color:var(--t);border-color:var(--t)}
.mmd{display:flex;flex-direction:column;gap:10px;font-size:13px}
.mmd pre{background:var(--code);padding:8px;border-radius:8px;overflow:auto;font:11px/1.4 var(--mono);white-space:pre-wrap}
.mmd .iss{display:flex;gap:8px;align-items:flex-start;padding:6px 0;border-bottom:1px solid var(--line);cursor:pointer}
.mmd .lnk{color:var(--accent);cursor:pointer;text-decoration:underline}
.mmd svg text{fill:var(--ink2)}
.mmd td{padding:2px 8px 2px 0;vertical-align:top}
`;


function validityBar(f, range, asOf) {
  const lo = t(range.min), hi = t(range.max), span = Math.max(hi - lo, DAY);
  const pos = (ms) => Math.max(0, Math.min(100, ((ms - lo) / span) * 100));
  const a = f.effective_from ? pos(t(f.effective_from)) : 0;
  const b = f.valid_until ? pos(t(f.valid_until)) : 100;
  const col = sv(f.state);
  return `<div class="vb" title="${esc(f.effective_from || "?")} → ${esc(f.valid_until || "open")}"><i style="left:${a}%;width:${Math.max(b - a, 1.5)}%;background:${col}"></i><b style="left:${pos(asOf)}%"></b></div>`;
}

function heatColor(u) {
  if (!u || !u.hits) return "transparent";
  const s = Math.max(0, Math.min(1, u.score));
  return `hsl(${Math.round(210 - s * 190)} 70% 55%)`;
}

function chainSvg(ids, byId, asOf) {
  const items = ids.map((i) => byId[i]).filter(Boolean);
  const w = 560, rowH = 44, pad = 10;
  const dates = items.flatMap((f) => [f.effective_from, f.valid_until]).filter(Boolean).map(t).concat(asOf);
  const lo = Math.min(...dates), hi = Math.max(...dates, lo + DAY), x = (ms) => pad + ((ms - lo) / (hi - lo)) * (w - 2 * pad);
  let s = `<svg width="100%" viewBox="0 0 ${w} ${items.length * rowH + 22}">`;
  items.forEach((f, k) => {
    const y = k * rowH + 6, x0 = x(f.effective_from ? t(f.effective_from) : lo), x1 = x(f.valid_until ? t(f.valid_until) : hi);
    const col = sv(f.state);
    s += `<rect x="${x0}" y="${y}" width="${Math.max(x1 - x0, 4)}" height="16" rx="4" style="fill:${col}" opacity=".85"/>`;
    s += `<text x="${x0}" y="${y + 29}" font-size="10">${esc(f.effective_from || "?")} → ${esc(f.valid_until || "open")} · ${esc(f.authority || "")}</text>`;
    if (k) {
      const p = items[k - 1], px = x(p.valid_until ? t(p.valid_until) : hi);
      s += `<path d="M${px} ${y - 28} L${x0} ${y + 8}" style="stroke:${col}" fill="none" stroke-dasharray="3 2" marker-end="url(#ar)"/>`;
    }
  });
  const ax = x(asOf);
  s += `<line x1="${ax}" x2="${ax}" y1="0" y2="${items.length * rowH}" style="stroke:var(--accent)" stroke-width="1.5"/>`;
  s += `<text x="${ax + 3}" y="${items.length * rowH + 14}" font-size="10" style="fill:var(--accent)">as of ${iso(asOf)}</text>`;
  return s + `<defs><marker id="ar" markerWidth="6" markerHeight="6" refX="5" refY="3" orient="auto"><path d="M0 0 L6 3 L0 6z" style="fill:var(--muted)"/></marker></defs></svg>`;
}

function timelineSvg(snap, byId, asOf) {
  const subs = Object.keys(snap.chains);
  if (!subs.length) return `<span class="dim">—</span>`;
  const lo = t(snap.range.min), hi = Math.max(t(snap.range.max), lo + DAY), w = 760, lw = 230, rowH = 22;
  const x = (ms) => lw + ((Math.max(lo, Math.min(hi, ms)) - lo) / (hi - lo)) * (w - lw - 8);
  let s = `<svg width="100%" viewBox="0 0 ${w} ${subs.length * rowH + 18}" style="min-width:560px">`;
  subs.forEach((sub, r) => {
    const y = r * rowH + 4;
    s += `<text x="0" y="${y + 12}" font-size="11" data-subject="${esc(sub)}" style="cursor:pointer">${esc(sub.length > 36 ? "…" + sub.slice(-35) : sub)}</text>`;
    snap.chains[sub].map((i) => byId[i]).filter(Boolean).forEach((f) => {
      const x0 = x(f.effective_from ? t(f.effective_from) : lo), x1 = x(f.valid_until ? t(f.valid_until) : hi);
      s += `<rect data-fact="${esc(f.id)}" x="${x0}" y="${y}" width="${Math.max(x1 - x0 - 1, 3)}" height="14" rx="3" style="fill:${sv(f.state)};cursor:pointer" opacity="${f.state === "live" ? 1 : 0.5}"><title>${esc(f.claim)}</title></rect>`;
    });
  });
  const ax = x(asOf);
  return s + `<line x1="${ax}" x2="${ax}" y1="0" y2="${subs.length * rowH}" style="stroke:var(--accent)" stroke-width="1.5"/></svg>`;
}

function graphSvg(relations) {
  if (!relations.length) return `<span class="dim">—</span>`;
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
    s += `<path d="M${x1} ${y1} C${mx} ${y1} ${mx} ${y2} ${x2} ${y2}" fill="none" style="stroke:var(--muted)" stroke-width="1.2" opacity=".7"><title>${esc(r.predicate || "")}: ${esc(r.claim)}</title></path>`;
  });
  nodes.forEach((n) => {
    s += `<g data-fact="${esc(relations.find((r) => r.entity === n.id || r.object_ref === n.id).fact_id)}" style="cursor:pointer"><rect x="${n.x}" y="${n.y - 14}" width="130" height="18" rx="5" style="fill:${n.kind === "person" ? "var(--info)" : n.kind === "role" ? "var(--violet)" : "var(--teal)"};stroke:var(--muted)" opacity=".25"/><text x="${n.x + 6}" y="${n.y}" font-size="11">${esc(name(n.id).slice(0, 20))}</text></g>`;
  });
  return s + "</svg>";
}

export function mount(el, ctx) {
  const { badge, iconSvg, drawer } = ctx.ui;
  const B = (kind, value, o) => badge(kind, value, o).outerHTML;
  const realToday = () => ctx.state.status?.today || iso(Date.now());
  const st = { snap: null, source: new URLSearchParams(location.search).get("source") || "live", showAll: false, finger: null, focus: null, range: null, playing: null, err: null };
  const style = document.createElement("style");
  style.textContent = CSS;
  const root = document.createElement("div");
  root.className = "mm";
  el.append(style, root);
  let alive = true, timer = null, seq = 0, dr = null;
  const asOf = () => ctx.state.today || realToday();

  const query = (extra = {}) => ({
    source: st.source, as_of: asOf(), tenant: ctx.state.tenant, user: ctx.state.user,
    scope: st.focus || (ctx.state.tenant || ctx.state.user ? "all" : "org"), ...extra,
  });
  const get = (path, extra) => ctx.api(path, { query: query(extra) });

  async function load() {
    const my = ++seq;
    try {
      const snap = await get("/api/memory/snapshot");
      if (my !== seq || !alive) return;
      st.snap = snap;
      st.err = null;
      const r = snap.range;
      if (r.min) st.range = st.range ? { min: r.min < st.range.min ? r.min : st.range.min, max: r.max > st.range.max ? r.max : st.range.max } : { ...r };
    } catch (e) {
      st.err = e.message;
    }
    render();
  }

  async function poll() {
    if (!alive || document.hidden || !ctx.visible() || st.source.startsWith("fixture:")) return;
    try {
      const f = (await get("/api/memory/fingerprint")).fingerprint;
      const changed = st.finger !== null && f !== st.finger;
      st.finger = f;
      if (changed) await load();
    } catch {}
  }

  const byId = () => Object.fromEntries((st.snap?.facts || []).map((f) => [f.id, f]));
  const chainChip = (f) => (st.snap.chains[f.subject] ? `<span class="chip" title="${st.snap.chains[f.subject].length} versions">${iconSvg("history")}${st.snap.chains[f.subject].length}</span>` : "");

  function factRow(f, range, asOfMs) {
    const u = f.usage;
    const tag = u?.tag === "promote" ? `<span class="badge t-good" title="promote candidate">${iconSvg("up")}promote</span>` : u?.tag === "prune" ? `<span class="badge t-bad" title="prune candidate">${iconSvg("trash")}prune</span>` : "";
    const conflict = f.conflict_with.length ? `<span class="t-bad" style="color:var(--bad)" title="conflicts with ${esc(f.conflict_with.join(", "))}">${iconSvg("alert")}</span>` : "";
    return `<button class="fact ${f.state === "live" ? "" : "dead"}" data-fact="${esc(f.id)}" type="button">
      <div class="heat" style="background:${heatColor(u)}" title="${u ? `usage ${u.score} · ${u.hits} hits` : "no usage data"}"></div>
      <div style="min-width:0"><div class="claim" title="${esc(f.claim)}">${conflict} ${esc(f.claim)}</div>
        <div class="sub">${B("tone:" + (f.state === "live" ? "good" : f.state === "future" ? "info" : f.state === "expired" ? "bad" : "warn"), f.state, { title: "state at as-of" })}
        ${f.authority ? B("authority", f.authority) : ""}${f.origin ? B("origin", f.origin) : ""}${f.trust ? B("trust", f.trust) : ""}
        ${f.confidence ? `<span title="confidence: ${esc(f.confidence)}" style="color:var(${CONF_VAR[f.confidence]})">●</span>` : ""}
        ${chainChip(f)}${tag}${u?.hits ? `<span class="dim" title="hits">${u.hits}×</span>` : ""}</div></div>
      ${validityBar(f, range, asOfMs)}</button>`;
  }

  function renderStores() {
    return `<div class="stores">${st.snap.stores.map((s) => {
      const sel = st.focus === s.scope;
      return `<button class="store ${sel ? "sel" : ""}" data-scope="${s.scope}" type="button" title="${esc(s.id)}">
        <div class="row">${B("scope", s.scope)}<span class="dim">${esc(s.name)}</span>${s.over_budget ? B("tone:bad", "over budget") : ""}</div>
        ${ctx.ui.gauge(s.files, s.max_files || s.files, "files").outerHTML}${ctx.ui.gauge(s.chars, s.max_chars || s.chars, "chars").outerHTML}${s.largest ? `<div data-largest="${esc(s.scope)}"></div>` : ""}</button>`;
    }).join("")}</div>`;
  }

  function renderFacts() {
    const range = st.range || st.snap.range, asOfMs = t(asOf());
    const facts = st.snap.facts.filter((f) => st.showAll || ["live", "expired", "future"].includes(f.state));
    const groups = {};
    facts.forEach((f) => { const g = GROUPS[f.subject.split(".")[0]] || f.subject.split(".")[0]; (groups[g] ||= []).push(f); });
    return Object.keys(groups).sort().map((g) => `<div class="grp"><div class="gh">${esc(g)}<span class="dim">${groups[g].length}</span></div>${groups[g].sort((a, b) => a.subject.localeCompare(b.subject) || (a.effective_from || "").localeCompare(b.effective_from || "")).map((f) => factRow(f, range, asOfMs)).join("")}</div>`).join("") || `<div class="dim">${iconSvg("info")}</div>`;
  }

  function render() {
    if (!alive) return;
    const s = st.snap;
    if (!s) { root.innerHTML = st.err ? `<div class="row" style="color:var(--bad)">${iconSvg("alert")}${esc(st.err)}</div>` : `<span class="dim">…</span>`; return; }
    const range = st.range || s.range, lo = range.min ? t(range.min) : Date.now(), hi = range.max ? t(range.max) : lo;
    const days = Math.max(1, Math.round((hi - lo) / DAY) + 60);
    const val = Math.max(0, Math.min(days, Math.round((t(asOf()) - lo) / DAY)));
    const nErr = s.counts.error || 0, nWarn = s.counts.warning || 0;
    const tone = nErr ? "bad" : nWarn ? "warn" : "good";
    const keep = document.activeElement?.dataset?.keep;
    root.classList.toggle("wide", el.clientWidth > 760);
    root.innerHTML = `
      ${st.err ? `<div class="row" style="color:var(--bad)">${iconSvg("alert")}${esc(st.err)}</div>` : ""}
      <div class="row">
        <div class="scrub" title="as-of ${asOf()}">${iconSvg("calendar")}<input type="range" data-keep="r" min="0" max="${days}" value="${val}"><button class="chip ${st.playing ? "on" : ""}" data-act="play" title="animate">${iconSvg(st.playing ? "stop" : "play")}</button></div>
        <select data-act="source" title="source"><option value="live"${st.source === "live" ? " selected" : ""}>live</option>${["round1", "round2"].map((r) => `<option value="fixture:${r}"${st.source === "fixture:" + r ? " selected" : ""}>fixture ${r}</option>`).join("")}</select>
        <button class="chip ${st.showAll ? "on" : ""}" data-act="all" title="include superseded and retracted">${iconSvg("history")}</button>
        <button class="chip cnt t-${tone}" data-act="issues" title="${nErr} errors, ${nWarn} warnings: click for details">${iconSvg(nErr || nWarn ? "alert" : "check")}${nErr ? nErr + " err" : ""}${nErr && nWarn ? " · " : ""}${nWarn ? nWarn + " warn" : ""}</button>
        <button class="chip" data-act="raw" title="raw markdown files">${iconSvg("file")}</button>
        <span class="dim" title="usage observation">${iconSvg("search")} ${s.usage_observed.sessions || "–"}</span>
      </div>
      <div class="blk" data-sec="stores"><h3>Stores <span style="text-transform:none;font-weight:400">click one to focus facts on it</span></h3>${renderStores()}</div>
      ${st.focus ? `<div class="row" data-sec="facts graph">${B("scope", st.focus)}<span class="dim">focused store</span><button class="chip" data-scope="${esc(st.focus)}" type="button">${iconSvg("x")}clear</button></div>` : ""}
      <div class="blk" data-sec="facts"><h3>Facts <span style="text-transform:none;font-weight:400">${esc(asOf())}</span></h3>${renderFacts()}</div>
      <div class="cols" data-sec="graph">
        <div class="blk"><h3>Relations</h3><div class="card">${graphSvg(s.relations)}</div></div>
        <div class="blk"><h3>Supersessions</h3><div class="card">${timelineSvg(s, byId(), t(asOf()))}</div></div>
      </div>`;
    root.querySelectorAll("[data-largest]").forEach((slot) => {
      const store = s.stores.find((x) => x.scope === slot.dataset.largest);
      const g = ctx.ui.gauge(store.largest[1], store.max_file_chars || store.largest[1], "largest");
      g.title = `${store.largest[0]}: ${store.largest[1]} / ${store.max_file_chars} chars per file`;
      slot.replaceWith(g);
    });
    if (keep) root.querySelector(`[data-keep="${keep}"]`)?.focus();
  }

  function openDrawer(title, html, onClick) {
    dr?.close();
    const node = document.createElement("div");
    node.className = "mmd";
    node.innerHTML = html;
    node.addEventListener("click", (e) => onDrawerClick(e, onClick));
    dr = drawer(title, node, { width: 600, onClose: () => { dr = null; } });
    return dr;
  }
  function onDrawerClick(e) {
    const f = e.target.closest("[data-fact]");
    if (e.target.closest("[data-versions]")) return showVersions(e.target.closest("[data-versions]"));
    if (f) openFact(f.dataset.fact);
  }

  function openFact(id) {
    const f = byId()[id];
    if (!f) return;
    const chain = st.snap.chains[f.subject];
    const rows = ["source", "effective_from", "valid_until", "observed_at", "superseded_by", "scope", "path", "note"]
      .filter((k) => f[k]).map((k) => `<tr><td class="dim">${k}</td><td>${esc(f[k])}</td></tr>`).join("");
    const u = f.usage ? `<div class="row">${iconSvg("search")} <b>${f.usage.score}</b> · ${f.usage.hits} hits · ${f.usage.queries} queries · ${f.usage.sessions} sessions</div>` : "";
    const conf = f.conflict_with.map((c) => `<span class="lnk" data-fact="${esc(c)}">${iconSvg("alert")} ${esc(c)}</span>`).join(" ");
    openDrawer(f.subject, `<b>${esc(f.claim)}</b><div class="sub row">${B("tone:" + (f.state === "live" ? "good" : "warn"), f.state)}${f.authority ? B("authority", f.authority) : ""}${f.origin ? B("origin", f.origin) : ""}${f.trust ? B("trust", f.trust) : ""}</div>${u}${conf}${chain ? chainSvg(chain, byId(), t(asOf())) : ""}<table>${rows}</table>`);
  }

  function openIssues() {
    const list = st.snap.issues.length ? st.snap.issues.map((i) => `<div class="iss" ${i.fact_id ? `data-fact="${esc(i.fact_id)}"` : ""}><span style="color:var(--${i.severity === "error" ? "bad" : "warn"})">${iconSvg("alert")}</span><div><b>${esc(i.kind)}</b> <span class="dim">${esc(i.path || "")}</span><div>${esc(i.message)}</div></div></div>`).join("") : `<span class="dim">${iconSvg("check")}</span>`;
    openDrawer("Integrity", list);
  }

  async function openRaw() {
    const d = openDrawer("Raw files", `<span class="dim">…</span>`);
    try {
      const raw = await get("/api/memory/raw");
      const sid = Object.fromEntries(st.snap.stores.map((x) => [x.scope, x.id]));
      d.body.firstChild.innerHTML = raw.files.map((f) => `<details><summary>${esc(f.scope)}:${esc(f.path)} <span class="dim">${f.content.length}</span>${f.memory_id ? ` <span class="lnk" data-versions="${esc(f.memory_id)}|${esc(sid[f.scope])}">versions</span>` : ""}</summary><pre>${esc(f.content)}</pre><div data-vh></div></details>`).join("");
    } catch (e) {
      d.body.firstChild.textContent = e.message;
    }
  }

  async function showVersions(link) {
    const [mid, sid] = link.dataset.versions.split("|");
    const box = link.closest("details").querySelector("[data-vh]");
    box.textContent = "…";
    try {
      const v = (await get("/api/memory/versions", { memory_id: mid, store_id: sid })).versions;
      box.innerHTML = v.map((x) => `<details><summary>${esc(x.created_at.slice(0, 19))} · ${esc(x.operation)} · ${esc(x.actor || "")}</summary><pre>${esc(x.content || "")}</pre></details>`).join("");
    } catch (e) {
      box.textContent = e.message;
    }
  }

  const setDay = (d) => { if (d && d !== asOf()) ctx.setState({ today: d === realToday() ? null : d }); };

  function togglePlay() {
    if (st.playing) { clearInterval(st.playing); st.playing = null; return render(); }
    const hi = t(st.range.max) + 30 * DAY;
    if (t(asOf()) >= hi) setDay(st.range.min);
    st.playing = setInterval(() => {
      const next = t(asOf()) + 7 * DAY;
      if (next > hi) { clearInterval(st.playing); st.playing = null; return render(); }
      setDay(iso(next));
    }, 500);
    render();
  }

  root.addEventListener("click", (e) => {
    const a = e.target.closest("[data-act]"), f = e.target.closest("[data-fact]"), sc = e.target.closest("[data-scope]"), sub = e.target.closest("[data-subject]");
    if (a) {
      const act = a.dataset.act;
      if (act === "issues") openIssues();
      else if (act === "raw") openRaw();
      else if (act === "all") { st.showAll = !st.showAll; render(); }
      else if (act === "play") togglePlay();
      return;
    }
    if (f) return openFact(f.dataset.fact);
    if (sub) { const last = st.snap.chains[sub.dataset.subject]?.slice(-1)[0]; if (last) openFact(last); return; }
    if (sc) { st.focus = st.focus === sc.dataset.scope ? null : sc.dataset.scope; load(); }
  });
  root.addEventListener("change", (e) => {
    if (e.target.dataset.act === "source") { st.source = e.target.value; st.snap = null; st.finger = null; st.range = null; load(); }
  });
  root.addEventListener("input", (e) => {
    if (e.target.dataset.keep === "r" && st.range) setDay(iso(t(st.range.min) + Number(e.target.value) * DAY));
  });

  ctx.on("state", ({ changed }) => { if (changed.some((k) => ["today", "tenant", "user"].includes(k))) { if (changed.includes("tenant") || changed.includes("user")) st.focus = null; load(); } });
  ctx.on("server:restarted", load);
  ctx.on("memory:changed", load);
  ctx.on("memory:focus", ({ path } = {}) => {
    const f = st.snap?.facts.find((x) => x.path === path || x.path?.endsWith("/" + path));
    if (f) openFact(f.id);
  });
  load();
  timer = setInterval(poll, 4000);

  return {
    unmount() {
      alive = false;
      clearInterval(timer);
      clearInterval(st.playing);
      dr?.close();
      root.remove();
      style.remove();
    },
  };
}
