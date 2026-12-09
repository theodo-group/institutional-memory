/*
 * Reusable visual components. Every function returns a DOM element (or a Promise for confirm()).
 *
 *   import { h, icon, badge, gauge, sparkline, timeline, chip, toast, confirm, drawer, empty, loading, errorState } from "/ui.js";
 *
 *   h("div", { class: "row", onclick: fn }, "text", child)   // tiny hyperscript; attrs starting with "on" are listeners
 *   icon("brain")                                           // inline SVG from ICONS
 *   badge("status", "superseded")                           // fixed colour per kind/value; badge("tone:bad", "3 leaks") for a raw tone
 *   gauge(31200, 40000, "org chars")                        // bar that turns amber >70%, red >90%; el.update(v, max)
 *   sparkline([0.6, 0.7, 0.72, 0.9], { w: 80, h: 20 })      // inline SVG trend line, last point dotted
 *   ring(0.88, { color: "var(--good)", size: 52, label: "88" }) // donut for a 0..1 score; ringHtml(...) returns the SVG string
 *   timeline([{ title: "v1", date: "2026-01-10", status: "superseded" }, { title: "v2", date: "2026-05-01", status: "active" }])
 *   chip("acme", { active: true, icon: "building", onClick })
 *   toast("Snapshot saved", "good")                         // tones: good | warn | bad | info
 *   if (await confirm("Delete 12 notes?", { ok: "Delete", danger: true })) ...
 *   const d = drawer("History", contentEl); d.close();      // right-hand sheet for details on demand
 *   empty("brain", "No notes yet")  loading()  errorState(err, retryFn)
 *   markdown(src)  diffHtml(a, b)  diffStats(a, b)  ago(iso)  esc(s)  fmtUsd(n)  pct(x)
 */

export const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

export function h(tag, attrs, ...children) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v == null || v === false) continue;
    if (k.startsWith("on") && typeof v === "function") el.addEventListener(k.slice(2).toLowerCase(), v);
    else if (k === "class") el.className = v;
    else if (k === "html") el.innerHTML = v;
    else if (k === "style" && typeof v === "object") Object.assign(el.style, v);
    else el.setAttribute(k, v === true ? "" : v);
  }
  for (const c of children.flat(Infinity)) if (c != null && c !== false) el.append(c instanceof Node ? c : String(c));
  return el;
}

const P = {
  chat: '<path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/>',
  brain: '<path d="M9.5 2A2.5 2.5 0 0 1 12 4.5v15a2.5 2.5 0 0 1-4.96.44 2.5 2.5 0 0 1-2.96-3.08 3 3 0 0 1-.34-5.58 2.5 2.5 0 0 1 1.32-4.24A2.5 2.5 0 0 1 9.5 2Z"/><path d="M14.5 2A2.5 2.5 0 0 0 12 4.5v15a2.5 2.5 0 0 0 4.96.44 2.5 2.5 0 0 0 2.96-3.08 3 3 0 0 0 .34-5.58 2.5 2.5 0 0 0-1.32-4.24A2.5 2.5 0 0 0 14.5 2Z"/>',
  broom: '<path d="m19 3-7.5 7.5"/><path d="M14 9.5 9.5 5 3 14l7 7 9-6.5Z"/><path d="m6 11 7 7"/>',
  flask: '<path d="M9 3h6"/><path d="M10 3v6L4.5 19a1.5 1.5 0 0 0 1.3 2h12.4a1.5 1.5 0 0 0 1.3-2L14 9V3"/><path d="M7 15h10"/>',
  read: '<path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>',
  write: '<path d="M12 20h9"/><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4z"/>',
  search: '<circle cx="11" cy="11" r="7"/><path d="m21 21-4.3-4.3"/>',
  term: '<path d="m4 17 6-6-6-6M12 19h8"/>',
  check: '<path d="M20 6 9 17l-5-5"/>',
  chev: '<path d="m9 18 6-6-6-6"/>',
  clip: '<path d="m21.4 11.1-9.2 9.2a6 6 0 0 1-8.5-8.5l9.2-9.2a4 4 0 0 1 5.7 5.7l-9.2 9.2a2 2 0 0 1-2.8-2.8l8.5-8.5"/>',
  x: '<path d="M18 6 6 18M6 6l12 12"/>',
  up: '<path d="M12 19V5M5 12l7-7 7 7"/>',
  stop: '<rect x="6" y="6" width="12" height="12" rx="2" fill="currentColor" stroke="none"/>',
  refresh: '<path d="M3 12a9 9 0 1 0 3-6.7L3 8"/><path d="M3 3v5h5"/>',
  trash: '<path d="M3 6h18M8 6V4h8v2M6 6l1 14h10l1-14"/>',
  history: '<path d="M3 12a9 9 0 1 0 3-6.7L3 8"/><path d="M3 3v5h5"/><path d="M12 7v5l3 2"/>',
  building: '<rect x="4" y="3" width="16" height="18" rx="1"/><path d="M9 7h1M14 7h1M9 11h1M14 11h1M9 15h1M14 15h1"/>',
  user: '<circle cx="12" cy="8" r="4"/><path d="M4 21a8 8 0 0 1 16 0"/>',
  org: '<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3a14 14 0 0 1 0 18M12 3a14 14 0 0 0 0 18"/>',
  calendar: '<rect x="3" y="4" width="18" height="17" rx="2"/><path d="M3 9h18M8 2v4M16 2v4"/>',
  coin: '<circle cx="12" cy="12" r="9"/><path d="M15 9.5c-.5-1-1.6-1.5-3-1.5-1.7 0-3 .8-3 2s1.3 1.7 3 2 3 .8 3 2-1.3 2-3 2c-1.4 0-2.5-.5-3-1.5M12 6v2M12 16v2"/>',
  shield: '<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/>',
  split: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M13 4v16"/>',
  info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 8h.01"/>',
  alert: '<path d="M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z"/><path d="M12 9v4M12 17h.01"/>',
  play: '<path d="M7 4v16l13-8z" fill="currentColor" stroke="none"/>',
  db: '<ellipse cx="12" cy="5" rx="8" ry="3"/><path d="M4 5v14c0 1.7 3.6 3 8 3s8-1.3 8-3V5M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3"/>',
  file: '<path d="M14 3H6a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V9z"/><path d="M14 3v6h6"/>',
  link: '<path d="M10 13a5 5 0 0 0 7.5.5l3-3a5 5 0 0 0-7-7l-1.7 1.7"/><path d="M14 11a5 5 0 0 0-7.5-.5l-3 3a5 5 0 0 0 7 7l1.7-1.7"/>',
  gear: '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"/>',
  sparkle: '<path d="M12 3v4M12 17v4M3 12h4M17 12h4M5.6 5.6l2.8 2.8M15.6 15.6l2.8 2.8M5.6 18.4l2.8-2.8M15.6 8.4l2.8-2.8"/>',
};
export const ICONS = P;

export function iconSvg(name, cls = "") {
  if (!P[name] && name && !/^[a-z-]+$/.test(name)) return `<span class="ic emoji ${cls}" aria-hidden="true">${esc(name)}</span>`;
  return `<svg class="ic ${cls}" viewBox="0 0 24 24" aria-hidden="true">${P[name] || P.info}</svg>`;
}
export function icon(name, cls = "") {
  const t = document.createElement("template");
  t.innerHTML = iconSvg(name, cls);
  return t.content.firstElementChild;
}

const BADGE_TONES = {
  status: { active: "good", superseded: "warn", retracted: "bad", staged: "info", accepted: "good", rejected: "bad" },
  authority: { policy: "violet", directory: "info", handbook: "teal", user: "warn", inferred: "muted" },
  origin: { doc: "info", user: "warn", session: "accent", system: "muted" },
  trust: { verified: "good", unverified: "warn", untrusted: "bad" },
  scope: { org: "violet", tenant: "teal", user: "warn" },
  op: { created: "good", modified: "accent", updated: "accent", deleted: "bad" },
  verdict: { ok: "good", pass: "good", warn: "warn", bad: "bad", fail: "bad", none: "muted" },
};
const BADGE_ICONS = { trust: { verified: "check", untrusted: "alert" }, authority: { policy: "shield" } };

export function tone(kind, value) {
  if (kind.startsWith("tone:")) return kind.slice(5);
  return BADGE_TONES[kind]?.[String(value).toLowerCase()] || "muted";
}
export function badge(kind, value, { title } = {}) {
  const ic = BADGE_ICONS[kind]?.[String(value).toLowerCase()];
  const el = h("span", { class: `badge t-${tone(kind, value)}`, title: title || (kind.startsWith("tone:") ? null : `${kind}: ${value}`) });
  if (ic) el.append(icon(ic));
  el.append(String(value));
  return el;
}

export function gauge(value, max, label, { unit = "" } = {}) {
  const el = h("div", { class: "gauge" });
  el.update = (v, m) => {
    const r = m ? Math.min(1, v / m) : 0;
    const t = r > 0.9 ? "bad" : r > 0.7 ? "warn" : "good";
    el.className = `gauge t-${t}`;
    el.title = `${label ? label + ": " : ""}${fmtNum(v)}${unit} / ${fmtNum(m)}${unit} (${Math.round(r * 100)}%)`;
    el.innerHTML = `<div class="gauge-top">${label ? `<span>${esc(label)}</span>` : ""}<b>${fmtNum(v)}<span class="dim">/${fmtNum(m)}${esc(unit)}</span></b></div><div class="gauge-bar"><i style="width:${(r * 100).toFixed(1)}%"></i></div>`;
  };
  el.update(value, max);
  return el;
}

export function sparkline(values, { w = 80, h: ht = 20, title } = {}) {
  const vals = (values || []).filter((v) => typeof v === "number" && isFinite(v));
  if (vals.length < 2) return h("span", { class: "spark empty", title: title || "not enough data" }, "—");
  const min = Math.min(...vals), max = Math.max(...vals), span = max - min || 1, pad = 2;
  const pts = vals.map((v, i) => [pad + (i * (w - 2 * pad)) / (vals.length - 1), ht - pad - ((v - min) / span) * (ht - 2 * pad)]);
  const [lx, ly] = pts[pts.length - 1];
  const t = document.createElement("template");
  t.innerHTML = `<svg class="spark" width="${w}" height="${ht}" viewBox="0 0 ${w} ${ht}"><title>${esc(title || vals.map((v) => +v.toFixed(3)).join(" → "))}</title><polyline points="${pts.map((p) => p.map((n) => n.toFixed(1)).join(",")).join(" ")}"/><circle cx="${lx.toFixed(1)}" cy="${ly.toFixed(1)}" r="2.2"/></svg>`;
  return t.content.firstElementChild;
}

export function ringHtml(value, { color = "var(--accent)", size = 52, label, stroke } = {}) {
  const sw = stroke ?? Math.max(4, Math.round(size / 11));
  const r = size / 2 - sw, c = 2 * Math.PI * r, f = value == null || !isFinite(value) ? 0 : Math.max(0, Math.min(1, value));
  const text = label ?? (value == null || !isFinite(value) ? "–" : String(Math.round(f * 100)));
  return `<svg class="ring" width="${size}" height="${size}" viewBox="0 0 ${size} ${size}" role="img" aria-label="${esc(text)}">`
    + `<circle cx="${size / 2}" cy="${size / 2}" r="${r}" fill="none" stroke="currentColor" stroke-opacity=".14" stroke-width="${sw}"/>`
    + `<circle cx="${size / 2}" cy="${size / 2}" r="${r}" fill="none" stroke="${esc(color)}" stroke-width="${sw}" stroke-linecap="round" stroke-dasharray="${(c * f).toFixed(2)} ${c.toFixed(2)}" transform="rotate(-90 ${size / 2} ${size / 2})"/>`
    + `<text x="50%" y="50%" text-anchor="middle" dominant-baseline="central" font-size="${Math.round(size / 4.2)}" font-weight="700" fill="currentColor">${esc(text)}</text></svg>`;
}
export function ring(value, opts) {
  const t = document.createElement("template");
  t.innerHTML = ringHtml(value, opts);
  return t.content.firstElementChild;
}

export function timeline(items) {
  return h("ol", { class: "timeline" }, (items || []).map((it) =>
    h("li", { class: `tl t-${tone("status", it.status || "active")} ${it.status === "superseded" || it.status === "retracted" ? "old" : ""}`, title: it.note || null },
      h("span", { class: "tl-dot" }),
      h("div", { class: "tl-body" },
        h("div", { class: "tl-title" }, it.title ?? ""),
        h("div", { class: "tl-meta" }, it.date || "", it.status ? badge("status", it.status) : null, it.extra || null))),
  ));
}

export function chip(text, { active = false, icon: ic, onClick, title, cls = "" } = {}) {
  const el = h("button", { class: `chip ${active ? "on" : ""} ${cls}`, title, type: "button", "aria-pressed": active ? "true" : "false", onClick });
  if (ic) el.append(icon(ic));
  el.append(text);
  return el;
}

let toastBox;
export function toast(msg, kind = "info", ms = 3200) {
  toastBox ||= document.body.appendChild(h("div", { class: "toasts", role: "status", "aria-live": "polite" }));
  const el = h("div", { class: `toast t-${kind}` }, icon(kind === "good" ? "check" : kind === "bad" || kind === "warn" ? "alert" : "info"), h("span", {}, msg));
  toastBox.append(el);
  setTimeout(() => { el.classList.add("out"); setTimeout(() => el.remove(), 300); }, ms);
  return el;
}

export function confirm(msg, { ok = "Confirm", cancel = "Cancel", danger = false, detail } = {}) {
  return new Promise((resolve) => {
    const okBtn = h("button", { class: `btn ${danger ? "danger" : "primary"}`, type: "button" }, ok);
    const noBtn = h("button", { class: "btn ghost", type: "button" }, cancel);
    const bg = h("div", { class: "modal-bg" }, h("div", { class: "modal confirm", role: "alertdialog", "aria-modal": "true" },
      h("div", { class: "confirm-msg" }, danger ? icon("alert", "danger") : null, h("span", {}, msg)),
      detail ? h("div", { class: "confirm-detail" }, detail) : null,
      h("div", { class: "confirm-actions" }, noBtn, okBtn)));
    const done = (v) => { bg.remove(); document.removeEventListener("keydown", onKey, true); resolve(v); };
    const onKey = (e) => { if (e.key === "Escape") { e.stopPropagation(); done(false); } };
    okBtn.onclick = () => done(true); noBtn.onclick = () => done(false);
    bg.onclick = (e) => { if (e.target === bg) done(false); };
    document.addEventListener("keydown", onKey, true);
    document.body.append(bg);
    (danger ? noBtn : okBtn).focus();
  });
}

export function drawer(title, content, { width = 520, onClose } = {}) {
  const body = h("div", { class: "drawer-body" });
  if (content != null) body.append(content instanceof Node ? content : h("div", { html: String(content) }));
  const closeBtn = h("button", { class: "icon-btn", title: "Close (Esc)", type: "button" }, icon("x"));
  const panel = h("aside", { class: "drawer", style: { width: `min(${width}px, 100vw)` }, role: "dialog", "aria-label": typeof title === "string" ? title : "Details" },
    h("header", {}, h("h3", {}, title), closeBtn), body);
  const bg = h("div", { class: "drawer-bg" }, panel);
  const close = () => { bg.classList.add("out"); document.removeEventListener("keydown", onKey, true); setTimeout(() => bg.remove(), 180); onClose?.(); };
  const onKey = (e) => { if (e.key === "Escape") { e.stopPropagation(); close(); } };
  closeBtn.onclick = close;
  bg.onclick = (e) => { if (e.target === bg) close(); };
  document.addEventListener("keydown", onKey, true);
  document.body.append(bg);
  closeBtn.focus();
  return { el: panel, body, close };
}

export function empty(ic, text, action) {
  return h("div", { class: "state empty" }, icon(ic || "info"), h("div", {}, text), action || null);
}
export function loading(text = "") {
  return h("div", { class: "state loading" }, h("span", { class: "spinner" }), text ? h("div", {}, text) : null);
}
export function errorState(err, retry) {
  return h("div", { class: "state error" }, icon("alert"), h("div", {}, String(err?.message || err || "Error")),
    retry ? h("button", { class: "btn ghost", type: "button", onClick: retry }, icon("refresh"), "Retry") : null);
}

export function fmtNum(n) {
  if (n == null || !isFinite(n)) return "—";
  const a = Math.abs(n);
  return a >= 1e6 ? (n / 1e6).toFixed(1) + "M" : a >= 1e4 ? (n / 1e3).toFixed(0) + "k" : a >= 1e3 ? (n / 1e3).toFixed(1) + "k" : String(Math.round(n * 100) / 100);
}
export const fmtUsd = (n) => (n == null || !isFinite(n) ? "—" : "$" + (+n).toFixed(n < 1 ? 3 : 2));
export const pct = (x) => (x == null || !isFinite(x) ? "—" : Math.round(x * 100) + "%");

export function ago(iso) {
  const s = Math.max(0, (Date.now() - new Date(iso)) / 1000);
  if (s < 10) return "just now";
  if (s < 60) return `${Math.floor(s)}s ago`;
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
  return new Date(iso).toLocaleDateString();
}

/* ============================== markdown ============================== */

function inline(s) {
  return esc(s)
    .replace(/`([^`]+)`/g, "<code>$1</code>")
    .replace(/\*\*([^*]+)\*\*/g, "<b>$1</b>")
    .replace(/(^|[^*\w])\*([^*\s][^*]*?)\*(?!\w)/g, "$1<i>$2</i>")
    .replace(/\[([^\]]+)\]\((https?:[^)\s]+)\)/g, '<a href="$2" target="_blank" rel="noopener">$1</a>');
}
export function markdown(src) {
  const lines = String(src || "").split("\n"), out = [];
  let list = null, para = [];
  const flushPara = () => { if (para.length) out.push(`<p>${para.map(inline).join("<br>")}</p>`); para = []; };
  const flushList = () => { if (list) out.push(`<${list.tag}>${list.items.map((i) => `<li>${inline(i)}</li>`).join("")}</${list.tag}>`); list = null; };
  const flush = () => { flushPara(); flushList(); };
  const cells = (l) => l.trim().replace(/^\||\|$/g, "").split("|").map((c) => c.trim());
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    if (/^```/.test(line)) {
      flush(); const code = [];
      while (++i < lines.length && !/^```/.test(lines[i])) code.push(lines[i]);
      out.push(`<pre><code>${esc(code.join("\n"))}</code></pre>`); continue;
    }
    if (/^\s*\|/.test(line) && /^\s*\|?[\s:|-]+\|[\s:|-]*$/.test(lines[i + 1] || "")) {
      flush(); const head = cells(line); i++; const rows = [];
      while (i + 1 < lines.length && /^\s*\|/.test(lines[i + 1])) rows.push(cells(lines[++i]));
      out.push(`<table><thead><tr>${head.map((c) => `<th>${inline(c)}</th>`).join("")}</tr></thead><tbody>${rows.map((r) => `<tr>${r.map((c) => `<td>${inline(c)}</td>`).join("")}</tr>`).join("")}</tbody></table>`);
      continue;
    }
    const hd = line.match(/^(#{1,4})\s+(.*)/), li = line.match(/^\s*(?:([-*])|(\d+)[.)])\s+(.*)/);
    if (/^\s*(-{3,}|\*{3,})\s*$/.test(line)) { flush(); out.push("<hr>"); }
    else if (hd) { flush(); out.push(`<h${hd[1].length}>${inline(hd[2])}</h${hd[1].length}>`); }
    else if (li) { flushPara(); const tag = li[1] ? "ul" : "ol"; if (list?.tag !== tag) { flushList(); list = { tag, items: [] }; } list.items.push(li[3]); }
    else if (!line.trim()) flush();
    else { flushList(); para.push(line); }
  }
  flush();
  return out.join("");
}

/* ================================ diff ================================ */

export function diffOps(a, b) {
  const A = a ? a.split("\n") : [], B = b ? b.split("\n") : [], n = A.length, m = B.length;
  if (n * m > 4e6) return [...A.map((s) => ["-", s]), ...B.map((s) => ["+", s])];
  const dp = Array.from({ length: n + 1 }, () => new Uint32Array(m + 1));
  for (let i = n - 1; i >= 0; i--) for (let j = m - 1; j >= 0; j--)
    dp[i][j] = A[i] === B[j] ? dp[i + 1][j + 1] + 1 : Math.max(dp[i + 1][j], dp[i][j + 1]);
  const ops = []; let i = 0, j = 0;
  while (i < n && j < m) {
    if (A[i] === B[j]) { ops.push([" ", A[i++]]); j++; }
    else if (dp[i + 1][j] >= dp[i][j + 1]) ops.push(["-", A[i++]]);
    else ops.push(["+", B[j++]]);
  }
  while (i < n) ops.push(["-", A[i++]]);
  while (j < m) ops.push(["+", B[j++]]);
  return ops;
}
export function diffStats(a, b) {
  let p = 0, m = 0;
  for (const [t] of diffOps(a, b)) { if (t === "+") p++; else if (t === "-") m++; }
  return { p, m };
}
// Only changed lines plus one line of context, so the change jumps out.
export function diffHtml(a, b) {
  const ops = diffOps(a, b), keep = ops.map(() => false);
  ops.forEach(([t], i) => { if (t !== " ") for (let k = i - 1; k <= i + 1; k++) if (k >= 0 && k < ops.length) keep[k] = true; });
  let html = "", skipped = false;
  ops.forEach(([t, s], i) => {
    if (!keep[i]) { skipped = true; return; }
    if (skipped) { html += `<div class="gap">⋯</div>`; skipped = false; }
    html += `<div class="${t === "+" ? "add" : t === "-" ? "del" : ""}">${esc(s) || " "}</div>`;
  });
  return `<div class="diff">${html || '<div class="gap">no textual change</div>'}</div>`;
}
