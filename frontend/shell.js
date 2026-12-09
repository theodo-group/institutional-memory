import * as ui from "/ui.js";

const { h, icon, chip, toast } = ui;
const LS_KEY = "im.shell";

const saved = (() => { try { return JSON.parse(localStorage.getItem(LS_KEY)) || {}; } catch { return {}; } })();
const state = {
  status: null,
  ready: false,
  tenant: saved.tenant ?? null,
  user: saved.user ?? null,
  today: saved.today ?? null,
  max_cost_cents: saved.max_cost_cents ?? 200,
  main: saved.main || "chat",
  side: saved.side === undefined ? null : saved.side,
  sections: saved.sections || {},
  navCollapsed: !!saved.navCollapsed,
  boot: null,
};
Object.defineProperty(state, "maxCostCents", { get: () => state.max_cost_cents, set: (v) => setState({ max_cost_cents: v }) });
const persist = () => {
  try {
    const { tenant, user, today, max_cost_cents, main, side, sections, navCollapsed } = state;
    localStorage.setItem(LS_KEY, JSON.stringify({ tenant, user, today, max_cost_cents, main, side, sections, navCollapsed }));
  } catch {}
};

/* ------------------------------------------------------------ event bus */

const listeners = new Map();
function on(evt, fn) {
  if (!listeners.has(evt)) listeners.set(evt, new Set());
  listeners.get(evt).add(fn);
  return () => listeners.get(evt)?.delete(fn);
}
function emit(evt, data) {
  if (evt === "state" && data && !data.changed) return setState(data);
  for (const fn of [...(listeners.get(evt) || [])]) {
    try { fn(data); } catch (e) { console.error(`[${evt}]`, e); }
  }
}
function setState(patch) {
  if ("today" in patch && patch.today && patch.today === state.status?.today) patch = { ...patch, today: null };
  const changed = Object.keys(patch).filter((k) => state[k] !== patch[k]);
  if (!changed.length) return;
  Object.assign(state, patch);
  persist();
  for (const k of changed) emit(`state:${k}`, state[k]);
  emit("state", { changed, state });
}

/* ------------------------------------------------------------ http */

// WARNING: global fetch wrapper. Idempotent GETs that fail at the network level are retried
// for ~6 s so panels ride out a hot-reload server restart without showing "Failed to fetch".
const rawFetch = window.fetch.bind(window);
window.fetch = async (input, init = {}) => {
  const verb = (init.method || (input instanceof Request ? input.method : "GET")).toUpperCase();
  for (let attempt = 0; ; attempt++) {
    try { return await rawFetch(input, init); }
    catch (e) {
      if (verb !== "GET" || init.signal?.aborted || e.name === "AbortError" || attempt >= 12) throw e;
      await new Promise((r) => setTimeout(r, 500));
    }
  }
};

async function api(path, opts = {}) {
  const { body, query, method, signal } = opts;
  let url = path;
  if (query) {
    const qs = new URLSearchParams(Object.entries(query).filter(([, v]) => v != null && v !== "")).toString();
    if (qs) url += (url.includes("?") ? "&" : "?") + qs;
  }
  const res = await fetch(url, {
    method: method || (body !== undefined ? "POST" : "GET"),
    headers: { "Content-Type": "application/json" },
    body: body === undefined ? undefined : typeof body === "string" ? body : JSON.stringify(body),
    signal,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const err = new Error(data.error || res.statusText || `HTTP ${res.status}`);
    err.status = res.status; err.data = data;
    throw err;
  }
  return data;
}

async function stream(path, body, onEvent, { signal, method = "POST" } = {}) {
  const res = await fetch(path, {
    method, headers: { "Content-Type": "application/json" },
    body: method === "GET" ? undefined : JSON.stringify(body ?? {}), signal,
  });
  if (!res.ok) {
    const d = await res.json().catch(() => ({}));
    const err = new Error(d.error || res.statusText); err.status = res.status;
    throw err;
  }
  const reader = res.body.getReader(), dec = new TextDecoder();
  let buf = "", last = null;
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buf += dec.decode(value, { stream: true });
    let nl;
    while ((nl = buf.indexOf("\n")) >= 0) {
      const line = buf.slice(0, nl).trim(); buf = buf.slice(nl + 1);
      if (line) { last = JSON.parse(line); onEvent?.(last); }
    }
  }
  if (buf.trim()) { last = JSON.parse(buf); onEvent?.(last); }
  return last;
}

/** Common params every panel can forward to the backend: scope, as-of date and spend cap. */
const scopeParams = () => ({
  tenant: state.tenant, user: state.user,
  today: state.today || undefined, max_cost_cents: state.max_cost_cents,
});

/* ------------------------------------------------------------ panels */

const panels = new Map();  // id -> { id, js, css, mod, meta, view, root, inst, off: Set, error }
const $nav = document.getElementById("tabs");
const $views = document.getElementById("views");
const $crumbs = document.getElementById("crumbs");
const $subnav = document.getElementById("subnav");
const GROUP_ORDER = ["Workspace", "Knowledge", "Maintenance"];

const sectionsOf = (p) => p?.meta?.sections || [];
function sectionOf(p) {
  const secs = sectionsOf(p);
  if (!secs.length) return null;
  const cur = state.sections[p.id];
  return secs.some((s) => s.id === cur) ? cur : secs[0].id;
}

function makeCtx(p) {
  const offs = p.off;
  return {
    id: p.id,
    api, stream, state, setState, emit, ui, scopeParams,
    on(evt, fn) { const off = on(evt, fn); offs.add(off); return off; },
    visible: () => state.main === p.id || state.side === p.id,
    show: (id = p.id, section) => select(id, section),
    section: () => sectionOf(p),
    onSection(fn) { const off = on(`section:${p.id}`, fn); offs.add(off); return off; },
  };
}

function ensureCss(p) {
  if (!p.css) return;
  if (!document.querySelector(`link[data-panel="${p.id}"]`)) {
    document.head.append(h("link", { rel: "stylesheet", href: `${p.css}?v=${Date.now()}`, "data-panel": p.id }));
  }
}

// Panels tag blocks with data-sec="a b"; this sheet hides the blocks not in the active section.
const $secCss = document.head.appendChild(h("style", { id: "section-css" }));
function renderSectionCss() {
  $secCss.textContent = [...panels.values()].flatMap((p) => sectionsOf(p).map((s) =>
    `.view[data-panel="${p.id}"][data-section="${s.id}"] [data-sec]:not([data-sec~="${s.id}"]){display:none!important}`)).join("\n");
}

function mountPanel(p) {
  if (p.inst || p.error || !p.mod) return;
  if (!p.view) {
    p.root = h("div", { class: "panel-root" });
    p.view = h("section", { class: "view", "data-panel": p.id, role: "tabpanel", "aria-label": p.meta.title, hidden: true }, p.root);
    $views.append(p.view);
  }
  ensureCss(p);
  try {
    p.inst = p.mod.mount(p.root, makeCtx(p)) || {};
  } catch (e) {
    console.error(`panel ${p.id} mount failed`, e);
    p.root.replaceChildren(ui.errorState(e, () => { p.error = null; unmountPanel(p); mountPanel(p); layout(); }));
    p.inst = { unmount() {} };
  }
}

function unmountPanel(p) {
  try { p.inst?.unmount?.(); } catch (e) { console.error(e); }
  p.inst = null;
  for (const off of p.off) off();
  p.off.clear();
  p.root?.replaceChildren();
}

async function importPanel(info, bust) {
  const p = panels.get(info.id) || { id: info.id, off: new Set() };
  Object.assign(p, info);
  try {
    p.mod = await import(`${info.js}?v=${bust || info.v}`);
    p.meta = { id: info.id, title: info.id, icon: "info", order: 99, group: "Workspace", ...(p.mod.meta || {}) };
    p.error = null;
  } catch (e) {
    console.error(`panel ${info.id} failed to load`, e);
    p.mod = null;
    p.error = e;
    p.meta = p.meta || { id: info.id, title: info.id, icon: "alert", order: 99, group: "Workspace" };
  }
  panels.set(info.id, p);
  return p;
}

async function loadPanels() {
  const { panels: list, boot } = await api("/api/dev/panels");
  state.boot = boot;
  await Promise.all(list.map((info) => importPanel(info)));
  for (const id of [...panels.keys()]) if (!list.some((x) => x.id === id)) { unmountPanel(panels.get(id)); panels.get(id).view?.remove(); panels.delete(id); }
  renderSectionCss();
  applyRoute(false);
}

function sorted() { return [...panels.values()].sort((a, b) => (a.meta.order ?? 99) - (b.meta.order ?? 99) || a.id.localeCompare(b.id)); }
function grouped() {
  const groups = new Map();
  for (const p of sorted()) {
    const g = p.meta.group || "Workspace";
    if (!groups.has(g)) groups.set(g, []);
    groups.get(g).push(p);
  }
  const rank = (g) => (GROUP_ORDER.indexOf(g) + 1) || 99;
  return [...groups.entries()].sort((a, b) => rank(a[0]) - rank(b[0]));
}

function renderNav() {
  document.getElementById("app").classList.toggle("collapsed", state.navCollapsed);
  const order = sorted();
  $nav.replaceChildren(...grouped().map(([g, list]) => h("div", { class: "nav-group" },
    h("div", { class: "nav-group-title" }, g),
    ...list.map((p) => {
      const i = order.indexOf(p);
      const isMain = state.main === p.id, isSide = state.side === p.id;
      const item = h("button", {
        class: `nav-item ${p.error ? "broken" : ""} ${isMain ? "active" : ""} ${isSide ? "side" : ""}`,
        "aria-current": isMain ? "page" : null,
        "data-tip": `${p.meta.title}${i < 9 ? `  ⌥${i + 1}` : ""}${p.error ? " — failed to load" : ""}`,
        "data-id": p.id,
        onClick: (e) => (e.altKey || e.shiftKey ? toggleSide(p.id) : select(p.id)),
        onContextmenu: (e) => { e.preventDefault(); toggleSide(p.id); },
      }, icon(p.error ? "alert" : p.meta.icon), h("span", { class: "lbl" }, p.meta.title),
        isSide ? h("span", { class: "pin", title: "Open in split view" }, icon("split")) : i < 9 ? h("kbd", {}, `⌥${i + 1}`) : null);
      if (p.badge) item.append(h("span", { class: "dot" }));
      const secs = sectionsOf(p);
      const cur = sectionOf(p);
      const sub = secs.length > 1 && (isMain || isSide) ? h("div", { class: "nav-sub" }, ...secs.map((s) => h("button", {
        class: `nav-subitem ${cur === s.id ? "active" : ""}`, "data-id": p.id, "data-sec": s.id,
        "aria-current": cur === s.id && isMain ? "page" : null,
        onClick: () => select(p.id, s.id),
      }, h("span", { class: "lbl" }, s.title)))) : null;
      return h("div", { class: "nav-entry" }, item, sub);
    }))));
  document.getElementById("splitBtn").setAttribute("aria-pressed", state.side ? "true" : "false");
}

function renderCrumbs() {
  const p = panels.get(state.main);
  if (!p) return $crumbs.replaceChildren();
  const secs = sectionsOf(p), cur = sectionOf(p);
  $crumbs.replaceChildren(
    h("li", { class: "dim" }, p.meta.group || ""),
    h("li", {}, h("button", { type: "button", onClick: () => select(p.id, secs[0]?.id) }, icon(p.meta.icon), p.meta.title)),
    cur && secs.length > 1 ? h("li", { class: "cur" }, secs.find((s) => s.id === cur).title) : null);
  $subnav.replaceChildren(...(secs.length > 1 ? secs.map((s) => chip(s.title, { active: s.id === cur, onClick: () => select(p.id, s.id) })) : []));
  $subnav.hidden = secs.length < 2;
  document.title = `${cur && secs.length > 1 ? secs.find((s) => s.id === cur).title + " · " : ""}${p.meta.title} · Institutional Memory`;
}

function layout() {
  const ids = [...panels.keys()];
  if (!panels.has(state.main) && ids.length) state.main = sorted()[0].id;
  if (state.side && (!panels.has(state.side) || state.side === state.main)) state.side = null;
  for (const p of panels.values()) {
    const show = p.id === state.main || p.id === state.side;
    if (show) mountPanel(p);
    if (!p.view) continue;
    p.view.hidden = !show;
    p.view.classList.toggle("side", p.id === state.side);
    p.view.style.order = p.id === state.main ? 0 : 1;
    const sec = sectionOf(p);
    if (sec) p.view.dataset.section = sec; else delete p.view.dataset.section;
  }
  persist();
  renderNav();
  renderCrumbs();
}

/* ------------------------------------------------------------ routing: #/<panel>/<section> */

const routeHash = () => { const p = panels.get(state.main); const sec = sectionOf(p); return `#/${state.main}${sec && sectionsOf(p).length > 1 ? `/${sec}` : ""}`; };
function writeHash(push) {
  const want = routeHash();
  if (location.hash === want) return;
  history[push ? "pushState" : "replaceState"](null, "", `${location.pathname}${location.search}${want}`);
}
function applyRoute(push = false) {
  const m = /^#\/([^/?]+)(?:\/([^/?]+))?/.exec(location.hash);
  if (m && panels.has(m[1])) {
    const patch = { main: m[1] };
    if (state.side === m[1]) patch.side = state.main;
    if (m[2]) patch.sections = { ...state.sections, [m[1]]: m[2] };
    setState(patch);
  }
  layout();
  writeHash(push);
}
window.addEventListener("popstate", () => applyRoute(false));
window.addEventListener("hashchange", () => applyRoute(false));

function select(id, section) {
  const p = panels.get(id);
  if (!p) return;
  const before = sectionOf(p);
  const patch = { main: id };
  if (state.side === id) patch.side = state.main;
  if (section && sectionsOf(p).some((s) => s.id === section)) patch.sections = { ...state.sections, [id]: section };
  const wasMain = state.main;
  setState(patch);
  layout();
  writeHash(true);
  if (wasMain !== id) emit("panel:show", { id });
  const after = sectionOf(p);
  if (after !== before) emit(`section:${id}`, after);
}
function toggleSide(id) {
  if (id === state.main) return;
  setState({ side: state.side === id ? null : id });
  layout();
  if (state.side) emit("panel:show", { id: state.side });
}
function stepSection(d) {
  const p = panels.get(state.main), secs = sectionsOf(p);
  if (secs.length < 2) return;
  const i = secs.findIndex((s) => s.id === sectionOf(p));
  select(p.id, secs[(i + d + secs.length) % secs.length].id);
}

async function hotSwapPanel(path) {
  const id = path.replace(/^panels\//, "").replace(/\.js$/, "");
  const known = panels.get(id);
  if (!known) return loadPanels();
  const wasMounted = !!known.inst;
  unmountPanel(known);
  await importPanel(known, Date.now());
  renderSectionCss();
  if (wasMounted) mountPanel(known);
  layout();
  toast(`${known.meta.title} reloaded`, "info", 1400);
}

/* ------------------------------------------------------------ command palette */

const $pal = document.getElementById("palette"), $palIn = document.getElementById("paletteInput"), $palList = document.getElementById("paletteList");
let palItems = [], palSel = 0;
function paletteEntries() {
  const out = [];
  for (const p of sorted()) {
    const secs = sectionsOf(p);
    if (secs.length > 1) for (const s of secs) out.push({ label: `${p.meta.title} › ${s.title}`, hint: p.meta.group, icon: p.meta.icon, run: () => select(p.id, s.id) });
    else out.push({ label: p.meta.title, hint: p.meta.group, icon: p.meta.icon, run: () => select(p.id) });
    if (p.id !== state.main) out.push({ label: `Open ${p.meta.title} in split view`, hint: "Layout", icon: "split", run: () => { setState({ side: p.id }); layout(); } });
  }
  if (state.side) out.push({ label: "Close split view", hint: "Layout", icon: "split", run: () => { setState({ side: null }); layout(); } });
  out.push({ label: state.navCollapsed ? "Expand sidebar" : "Collapse sidebar", hint: "Layout", icon: "chev", run: toggleNav });
  out.push({ label: "Toggle light / dark", hint: "Appearance", icon: "sparkle", run: toggleTheme });
  if (state.today) out.push({ label: "Reset as-of date to today", hint: "Context", icon: "calendar", run: () => { setState({ today: null }); renderDate(); } });
  out.push({ label: "Use org scope only", hint: "Context", icon: "org", run: () => { setState({ tenant: null, user: null }); renderScope(); } });
  return out;
}
function renderPalette() {
  const q = $palIn.value.trim().toLowerCase().split(/\s+/).filter(Boolean);
  palItems = paletteEntries().filter((e) => q.every((w) => `${e.label} ${e.hint}`.toLowerCase().includes(w)));
  palSel = Math.min(palSel, Math.max(0, palItems.length - 1));
  $palList.replaceChildren(...(palItems.length ? palItems.map((e, i) => h("li", {
    role: "option", "aria-selected": i === palSel ? "true" : "false", class: i === palSel ? "sel" : "",
    onMousemove: () => { if (palSel !== i) { palSel = i; renderPalette(); } },
    onClick: () => runPalette(i),
  }, icon(e.icon), h("span", { class: "lbl" }, e.label), h("span", { class: "dim" }, e.hint))) : [h("li", { class: "dim empty" }, "No match")]));
  $palList.querySelector(".sel")?.scrollIntoView({ block: "nearest" });
}
function openPalette() { closePops(); $pal.hidden = false; $palIn.value = ""; palSel = 0; renderPalette(); $palIn.focus(); }
function closePalette() { $pal.hidden = true; }
function runPalette(i) { const e = palItems[i]; closePalette(); e?.run(); }
$palIn.addEventListener("input", () => { palSel = 0; renderPalette(); });
$palIn.addEventListener("keydown", (e) => {
  if (e.key === "ArrowDown") { e.preventDefault(); palSel = Math.min(palItems.length - 1, palSel + 1); renderPalette(); }
  else if (e.key === "ArrowUp") { e.preventDefault(); palSel = Math.max(0, palSel - 1); renderPalette(); }
  else if (e.key === "Enter") { e.preventDefault(); runPalette(palSel); }
  else if (e.key === "Escape") { e.preventDefault(); closePalette(); }
});
$pal.addEventListener("click", (e) => { if (e.target === $pal) closePalette(); });
document.getElementById("paletteBtn").onclick = openPalette;

/* ------------------------------------------------------------ top bar */

const $scope = document.getElementById("scope");
function renderScope() {
  const s = state.status?.stores || { tenants: {}, users: {} };
  const tenants = Object.keys(s.tenants || {}), users = Object.keys(s.users || {});
  if (state.tenant && !tenants.includes(state.tenant)) state.tenant = null;
  if (state.user && !users.includes(state.user)) state.user = null;
  $scope.replaceChildren(
    chip("org", { active: true, icon: "org", title: `org store ${s.org || "—"} (always mounted)`, cls: "static" }),
    ...tenants.map((t) => chip(t, { active: state.tenant === t, icon: "building", title: `tenant store ${s.tenants[t]}`, onClick: () => { setState({ tenant: state.tenant === t ? null : t }); renderScope(); } })),
    ...users.map((u) => chip(u, { active: state.user === u, icon: "user", title: `user store ${s.users[u]}`, onClick: () => { setState({ user: state.user === u ? null : u }); renderScope(); } })),
    s.org ? chip("+", { cls: "ghost", title: "Add a tenant or user store", onClick: addStorePop }) : null,
  );
}
function addStorePop(e) {
  e.stopPropagation();
  closePops();
  let scope = "tenant";
  const input = h("input", { class: "pop-input", placeholder: "id, e.g. acme", "aria-label": "store id" });
  const seg = h("div", { class: "row-wrap" });
  const renderSeg = () => seg.replaceChildren(
    chip("tenant", { icon: "building", active: scope === "tenant", onClick: (ev) => { ev.stopPropagation(); scope = "tenant"; renderSeg(); } }),
    chip("user", { icon: "user", active: scope === "user", onClick: (ev) => { ev.stopPropagation(); scope = "user"; renderSeg(); } }));
  renderSeg();
  const go = h("button", { class: "btn primary", type: "button" }, "Create");
  const submit = async () => {
    const id = input.value.trim();
    if (!id) return input.focus();
    go.disabled = true;
    try {
      await api("/api/stores", { body: { scope, id } });
      closePops();
      await loadStatus();
      setState({ [scope]: id.toLowerCase() });
      renderScope();
      toast(`${scope} store ${id} created`, "good");
    } catch (err) { toast(err.message, "bad"); go.disabled = false; }
  };
  go.onclick = submit;
  input.onkeydown = (ev) => { if (ev.key === "Enter") submit(); };
  const pop = h("div", { class: "pop scope-pop", style: { left: "0", right: "auto" } }, seg, h("div", { class: "row-wrap", style: { marginTop: "8px" } }, input, go));
  document.getElementById("scopeWrap").append(pop);
  input.focus();
}

const $date = document.getElementById("today");
const $dateReset = document.getElementById("todayReset");
function renderDate() {
  const real = state.status?.today || new Date().toISOString().slice(0, 10);
  $date.value = state.today || real;
  $date.classList.toggle("past", !!state.today && state.today !== real);
  $date.title = state.today ? `As of ${state.today} (sessions see this as "today")` : "Today";
  $dateReset.hidden = !state.today;
}
$date.addEventListener("change", () => {
  const real = state.status?.today || new Date().toISOString().slice(0, 10);
  setState({ today: !$date.value || $date.value === real ? null : $date.value });
  renderDate();
});
$dateReset.onclick = () => { setState({ today: null }); renderDate(); };

const $cap = document.getElementById("cap");
const CAPS = [50, 100, 200, 500, 1000, 0];
function renderCap() {
  const c = state.max_cost_cents;
  $cap.replaceChildren(icon("coin"), c ? `$${(c / 100).toFixed(2)}` : "no cap");
  $cap.classList.toggle("on", !c);
  $cap.title = c ? `Spend cap per session: $${(c / 100).toFixed(2)} list cost` : "No spend cap";
}
$cap.onclick = (e) => {
  e.stopPropagation();
  closePops();
  const pop = h("div", { class: "pop cap-pop" }, h("div", { class: "row-wrap" },
    CAPS.map((c) => chip(c ? `$${(c / 100).toFixed(c % 100 ? 2 : 0)}` : "none", {
      active: state.max_cost_cents === c,
      onClick: () => { setState({ max_cost_cents: c }); renderCap(); closePops(); },
    }))));
  $cap.parentElement.append(pop);
};

const $health = document.getElementById("health");
async function loadStatus() {
  try {
    const s = await api("/api/status");
    state.status = s;
    state.ready = !!(s.api_key && s.agent_id && s.environment_id && s.memory_store_id);
    $health.querySelector(".led").className = `led ${state.ready ? "ok" : s.api_key ? "warn" : "bad"}`;
    $health.querySelector(".lbl").textContent = state.ready ? "Connected" : s.api_key ? "Setup needed" : "No API key";
    $health.dataset.tip = state.ready ? "Connected" : s.api_key ? "Setup needed" : "No API key";
    emit("status", s);
  } catch (e) {
    $health.querySelector(".led").className = "led bad";
    $health.querySelector(".lbl").textContent = "Server error";
  }
  renderScope(); renderDate(); renderCap();
}
$health.onclick = async (e) => {
  e.stopPropagation();
  closePops();
  const s = state.status || {};
  const { routes = [] } = await api("/api/dev/routes").catch(() => ({}));
  const { api_errors = {} } = await api("/api/dev/panels").catch(() => ({}));
  const row = (k, v) => [h("dt", {}, k), h("dd", { title: v || "" }, v || "—")];
  const pop = h("div", { class: "pop up" },
    h("dl", {},
      row("API key", s.api_key ? "set" : "missing"),
      row("Agent", s.agent_id), row("Environment", s.environment_id), row("Org store", s.stores?.org || s.memory_store_id),
      row("Tenants", Object.keys(s.stores?.tenants || {}).join(", ")), row("Users", Object.keys(s.stores?.users || {}).join(", ")),
      row("Routes", String(routes.length)), row("Server", state.boot),
      ...Object.entries(api_errors).map(([m, err]) => row(`⚠ api/${m}`, err))),
    !state.ready && s.api_key ? h("button", { class: "btn primary", style: { marginTop: "10px" }, type: "button", onClick: runSetup }, icon("sparkle"), "Create agent & memory") : null,
    s.console_url ? h("a", { href: s.console_url, target: "_blank", rel: "noopener", style: { display: "inline-block", marginTop: "10px" } }, "Console ↗") : null);
  $health.append(pop);
};
async function runSetup(e) {
  e.stopPropagation();
  const btn = e.currentTarget;
  btn.disabled = true;
  try { await api("/api/setup", { body: {} }); closePops(); await loadStatus(); toast("Agent and memory created", "good"); }
  catch (err) { toast(err.message, "bad"); btn.disabled = false; }
}
function closePops() { document.querySelectorAll(".pop").forEach((p) => p.remove()); }
document.addEventListener("click", (e) => { if (!e.target.closest(".pop")) closePops(); });

document.getElementById("splitBtn").onclick = () => {
  if (state.side) setState({ side: null });
  else setState({ side: sorted().find((p) => p.id !== state.main && p.id === (saved.lastSide || "memory"))?.id || sorted().find((p) => p.id !== state.main)?.id || null });
  layout();
};
function toggleNav() { setState({ navCollapsed: !state.navCollapsed }); renderNav(); }
document.getElementById("collapseBtn").onclick = toggleNav;
function toggleTheme() {
  const cur = document.documentElement.dataset.theme || (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
  document.documentElement.dataset.theme = cur === "dark" ? "light" : "dark";
  try { localStorage.setItem("im.theme", document.documentElement.dataset.theme); } catch {}
}
document.getElementById("themeBtn").onclick = toggleTheme;

on("state:today", () => renderDate());
on("state:tenant", () => renderScope());
on("state:user", () => renderScope());
on("state:max_cost_cents", () => renderCap());

/* ------------------------------------------------------------ keyboard */

$nav.addEventListener("keydown", (e) => {
  const btns = [...$nav.querySelectorAll(".nav-item, .nav-subitem")];
  const i = btns.indexOf(document.activeElement);
  if (i < 0) return;
  let j = null;
  if (e.key === "ArrowDown") j = (i + 1) % btns.length;
  else if (e.key === "ArrowUp") j = (i - 1 + btns.length) % btns.length;
  else if (e.key === "Home") j = 0;
  else if (e.key === "End") j = btns.length - 1;
  if (j == null) return;
  e.preventDefault();
  btns[j].focus();
});
document.addEventListener("keydown", (e) => {
  if ((e.metaKey || e.ctrlKey) && !e.altKey && e.key.toLowerCase() === "k") { e.preventDefault(); $pal.hidden ? openPalette() : closePalette(); return; }
  if (!e.altKey || e.metaKey || e.ctrlKey) return;
  const n = /^Digit([1-9])$/.exec(e.code)?.[1];
  if (n) { const p = sorted()[+n - 1]; if (p) { e.preventDefault(); select(p.id); } }
  else if (e.code === "Backslash") { e.preventDefault(); document.getElementById("splitBtn").click(); }
  else if (e.code === "BracketRight") { e.preventDefault(); stepSection(1); }
  else if (e.code === "BracketLeft") { e.preventDefault(); stepSection(-1); }
  else if (e.code === "KeyB") { e.preventDefault(); toggleNav(); }
});

/* ------------------------------------------------------------ live reload */

const $reconnect = document.getElementById("reconnect");
function connectDev() {
  const es = new EventSource("/api/dev/events");
  es.onmessage = async (m) => {
    const ev = JSON.parse(m.data);
    if (ev.type === "hello") {
      $reconnect.hidden = true;
      if (state.boot && ev.boot !== state.boot) {
        state.boot = ev.boot;
        emit("server:restarted", ev);
        await loadStatus();
        await loadPanels().catch(() => {});
        toast("Server reloaded", "info", 1400);
      }
      state.boot = ev.boot;
    } else if (ev.type === "restart_pending") {
      $reconnect.hidden = false;
      $reconnect.replaceChildren(h("span", { class: "led warn" }), "Server reload waits for the running stream");
    } else if (ev.type === "restarting") {
      $reconnect.hidden = false;
      $reconnect.replaceChildren(h("span", { class: "spinner" }), "Server reloading…");
    } else if (ev.type === "reload") {
      if (ev.kind === "css") {
        const link = [...document.querySelectorAll('link[rel="stylesheet"]')].find((l) => new URL(l.href).pathname === "/" + ev.path);
        if (link) link.href = `/${ev.path}?v=${Date.now()}`;
        else if (ev.path.startsWith("panels/")) loadPanels().then(() => panels.forEach(ensureCss));
      } else if (ev.kind === "panel" && !ev.removed) {
        hotSwapPanel(ev.path);
      } else {
        location.reload();
      }
    }
  };
  es.onerror = () => { $reconnect.hidden = false; $reconnect.replaceChildren(h("span", { class: "spinner" }), "Reconnecting…"); };
}

/* ------------------------------------------------------------ boot */

window.__shell = { state, panels, emit, on, api };
(async () => {
  try { const t = localStorage.getItem("im.theme"); if (t) document.documentElement.dataset.theme = t; } catch {}
  await loadStatus();
  await loadPanels();
  connectDev();
  setInterval(loadStatus, 30000);
})();
