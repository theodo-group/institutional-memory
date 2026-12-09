export const meta = { id: "chat", title: "Chat", icon: "💬", order: 10 };

const SCOPE_COLOR = { org: "#4f8cff", tenant: "#2fb36d", user: "#f08a24" };
const STOP_BADGE = {
  end_turn: ["ok", "done"], running: ["run", "running"], budget_reached: ["warn", "budget cap"],
  retries_exhausted: ["bad", "retries"], terminated: ["bad", "terminated"], stream_closed: ["warn", "stream closed"],
  error: ["bad", "error"],
};
const TOOL_ICON = { read: "📖", view: "📖", write: "✏️", edit: "✏️", str_replace: "✏️", create: "✏️", bash: "⌨️", grep: "🔎", glob: "🔎", memq: "🧮" };

const CSS = `
.chat{display:grid;grid-template-columns:1fr 280px;gap:14px;height:100%;color:var(--fg,inherit);font:14px/1.45 system-ui,sans-serif}
.chat *{box-sizing:border-box}
.chat .col{display:flex;flex-direction:column;gap:10px;min-height:0}
.chat .card{border:1px solid var(--border,#8884);border-radius:10px;padding:10px;background:var(--panel,#8881)}
.chat .row{display:flex;gap:6px;flex-wrap:wrap;align-items:center}
.chat .hint{opacity:.6;font-size:12px}
.chat textarea{width:100%;min-height:64px;resize:vertical;border-radius:8px;border:1px solid var(--border,#8886);padding:8px;background:transparent;color:inherit;font:inherit}
.chat button,.chat .chip{border:1px solid var(--border,#8886);background:transparent;color:inherit;border-radius:999px;padding:3px 10px;cursor:pointer;font:inherit;font-size:12px}
.chat button.primary{background:#4f8cff;border-color:#4f8cff;color:#fff;padding:5px 16px;font-size:13px}
.chat button:disabled{opacity:.5;cursor:default}
.chat .chip.on{background:#4f8cff22;border-color:#4f8cff}
.chat .tr{flex:1;overflow:auto;display:flex;flex-direction:column;gap:8px;min-height:160px}
.chat .msg{white-space:pre-wrap;padding:8px 10px;border-radius:8px;background:var(--panel,#8881)}
.chat .msg.q{background:#4f8cff22}
.chat .tool{display:inline-flex;gap:5px;align-items:center;max-width:100%;border-left:3px solid #8886;padding:2px 8px;border-radius:6px;background:#8881;cursor:pointer;font-size:12px;font-family:ui-monospace,monospace}
.chat .tool span.p{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;max-width:480px}
.chat .tool.w{background:#2fb36d22}.chat .tool.err{border-left-color:#e5484d}
.chat .badge{display:inline-block;border-radius:999px;padding:1px 8px;font-size:11px;font-weight:600}
.chat .badge.ok{background:#2fb36d33;color:#2fb36d}.chat .badge.warn{background:#f5a62333;color:#d98a00}.chat .badge.bad{background:#e5484d33;color:#e5484d}.chat .badge.run{background:#4f8cff33;color:#4f8cff}
.chat .strip{display:flex;gap:10px;flex-wrap:wrap;align-items:center;font-size:12px;padding:6px 10px;border-top:1px solid var(--border,#8886)}
.chat .gauge{margin:6px 0}.chat .bar{height:6px;border-radius:3px;background:#8883;overflow:hidden}.chat .bar i{display:block;height:100%;transition:width .4s}
.chat .over{color:#e5484d;font-weight:700}
.chat .hist{cursor:default;display:flex;justify-content:space-between;gap:6px;font-size:12px;padding:3px 0;border-bottom:1px solid #8882}
.chat .hist b{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font-weight:500}
.chat input[type=number],.chat input[type=text]{width:70px;background:transparent;color:inherit;border:1px solid var(--border,#8886);border-radius:6px;padding:2px 6px}
.chat pre{white-space:pre-wrap;word-break:break-word;font-size:12px;max-height:50vh;overflow:auto}
.chat-drawer{position:fixed;top:0;right:0;width:min(560px,90vw);height:100%;background:var(--bg,#1e1e22);color:var(--fg,#eee);border-left:1px solid #8886;padding:16px;overflow:auto;z-index:50;font:13px system-ui}
.chat-drawer pre{white-space:pre-wrap;word-break:break-word;font-size:12px;background:#8881;padding:8px;border-radius:6px}
`;

function h(tag, attrs = {}, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (k === "class") el.className = v;
    else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (v !== false && v != null) el.setAttribute(k, v === true ? "" : v);
  }
  for (const k of kids.flat()) if (k != null) el.append(k.nodeType ? k : document.createTextNode(k));
  return el;
}

const badge = (kind, text) => h("span", { class: `badge ${kind}` }, text);
const stopBadge = (r) => { const [k, t] = STOP_BADGE[r] || ["warn", r || "?"]; return badge(k, t); };

async function getJSON(url, opts) {
  const res = await fetch(url, opts);
  const data = await res.json().catch(() => ({}));
  if (!res.ok || data.error) throw new Error(data.error || res.statusText);
  return data;
}

async function streamNdjson(url, body, onEvent) {
  const res = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  if (!res.ok || !res.body) throw new Error(`HTTP ${res.status}`);
  const reader = res.body.getReader();
  const dec = new TextDecoder();
  let buf = "";
  for (;;) {
    const { done, value } = await reader.read();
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

function toolPreview(ev) {
  const i = ev.input || {};
  return i.path || i.file_path || i.command || i.pattern || JSON.stringify(i);
}

function toolIcon(ev) {
  if (ev.memq) return TOOL_ICON.memq;
  return TOOL_ICON[ev.name] || "🛠️";
}

export function mount(el, ctx) {
  const style = h("style", {}, CSS);
  const root = h("div", { class: "chat" });
  el.replaceChildren(style, root);
  const S = { info: null, selDocs: new Set(), running: false, stats: {}, tools: new Map(), drawer: null };
  let disposed = false;

  const left = h("div", { class: "col" });
  const right = h("div", { class: "col" });
  root.append(left, right);

  const gaugeBox = h("div", { class: "card" });
  const histBox = h("div", { class: "card" });
  right.append(gaugeBox, histBox);

  function openDrawer(title, sections) {
    S.drawer?.remove();
    const d = h("div", { class: "chat-drawer" },
      h("div", { class: "row" }, h("b", {}, title), h("button", { onclick: () => d.remove(), style: "margin-left:auto" }, "close")),
      sections.map(([label, text]) => [h("div", { class: "hint" }, label), h("pre", {}, text || "(empty)")]));
    S.drawer = d;
    document.body.append(d);
  }

  function renderGauges() {
    const scopes = ["org", "tenant", "user"];
    gaugeBox.replaceChildren(h("div", { class: "row" }, h("b", {}, "Stores"), S.info?.memq ? badge("ok", "memq mounted") : badge("warn", "no memq")));
    for (const scope of scopes) {
      const st = S.stats[scope];
      const b = S.info?.budgets?.[scope];
      if (!b) continue;
      const over = st?.over_budget;
      const bar = (v, max) => h("div", { class: "bar" }, h("i", { style: `width:${Math.min(100, ((v || 0) / max) * 100)}%;background:${over ? "#e5484d" : SCOPE_COLOR[scope]}` }));
      gaugeBox.append(h("div", { class: "gauge" },
        h("div", { class: "row" },
          h("span", { style: `color:${SCOPE_COLOR[scope]};font-weight:600` }, scope),
          h("span", { class: "hint" }, st ? `${st.files}/${b.max_files} files · ${st.chars}/${b.max_chars} chars` : "–"),
          over ? h("span", { class: "over" }, "OVER BUDGET") : null),
        bar(st?.files, b.max_files), h("div", { style: "height:3px" }), bar(st?.chars, b.max_chars)));
    }
  }

  async function refreshHistory() {
    try {
      const { history } = await getJSON("/api/chat/history");
      histBox.replaceChildren(h("b", {}, "Sessions"),
        history.length ? history.slice(0, 12).map((s) => h("div", { class: "hist", title: s.session_id || "" },
          h("b", {}, `${s.tenant || "-"}/${s.user || "-"} · ${s.question}`),
          h("span", { class: "row" }, s.cost != null ? h("span", { class: "hint" }, `$${s.cost.toFixed(2)}`) : null, stopBadge(s.stop_reason))))
          : h("div", { class: "hint" }, "none yet"));
    } catch { /* offline */ }
  }

  async function refreshStats() {
    const st = ctx.state || {};
    const qs = new URLSearchParams({ tenant: st.tenant || "", user: st.user || "" });
    try {
      S.stats = (await getJSON(`/api/chat/stats?${qs}`)).stats || {};
      renderGauges();
    } catch { /* ignore */ }
  }

  function renderSetup() {
    const tenants = h("input", { type: "text", value: "acme,globex", style: "width:160px" });
    const users = h("input", { type: "text", value: "alice,bob", style: "width:160px" });
    const btn = h("button", { class: "primary", onclick: async () => {
      const split = (v) => v.split(",").map((s) => s.trim()).filter(Boolean);
      const body = { tenants: split(tenants.value), users: split(users.value) };
      const ok = ctx.ui?.confirm
        ? await ctx.ui.confirm(`Create 1 agent, 1 environment and ${1 + body.tenants.length + body.users.length} memory stores?`)
        : window.confirm("This creates new agent, environment and memory stores. Continue?");
      if (!ok) return;
      btn.disabled = true;
      try {
        await getJSON("/api/chat/provision", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
        await load();
      } catch (e) { btn.disabled = false; toast(e.message, "bad"); }
    } }, "Provision");
    left.replaceChildren(h("div", { class: "card" },
      h("div", { class: "row" }, h("b", {}, "⚙️ Setup needed"), S.info.api_key ? null : badge("bad", "no API key")),
      h("div", { class: "hint" }, ".stores.json missing: create agent, environment and stores."),
      h("div", { class: "row", style: "margin-top:8px" }, "tenants", tenants, "users", users, btn)));
  }

  function toast(msg, kind) {
    if (ctx.ui?.toast) ctx.ui.toast(msg, kind);
    else console.warn(msg);
  }

  let transcript, input, sendBtn, capInput, docRow, ctxLine;

  function renderComposer() {
    docRow = h("div", { class: "row" });
    const drawDocs = () => {
      docRow.replaceChildren(h("span", { class: "hint" }, "docs"),
        ...Object.keys(S.info.doc_sets).map((name) => h("button", {
          class: "chip" + (S.selDocs.has(name) ? " on" : ""), title: S.info.doc_sets[name].join(", "),
          onclick: () => { S.selDocs.has(name) ? S.selDocs.delete(name) : S.selDocs.add(name); drawDocs(); },
        }, `📄 ${name}`)));
    };
    drawDocs();
    input = h("textarea", { placeholder: "Ask the agent…" }, S.info.default_question);
    input.value = S.info.default_question;
    capInput = h("input", { type: "number", min: "0", value: String(ctx.state?.maxCostCents ?? S.info.default_max_cost_cents) });
    ctxLine = h("span", { class: "hint" });
    sendBtn = h("button", { class: "primary", onclick: send }, "Send");
    transcript = h("div", { class: "tr card" });
    left.replaceChildren(
      h("div", { class: "card col" }, input, docRow,
        h("div", { class: "row" }, ctxLine, h("span", { class: "hint", style: "margin-left:auto" }, "cap ¢"), capInput, sendBtn)),
      transcript);
    updateCtx();
  }

  function updateCtx() {
    const s = ctx.state || {};
    if (ctxLine) ctxLine.textContent = `🏢 ${s.tenant || "-"}  👤 ${s.user || "-"}  📅 ${s.today || "today"}`;
  }
  const iv = setInterval(updateCtx, 1000);

  function scroll() { transcript.scrollTop = transcript.scrollHeight; }

  async function send() {
    if (S.running) return;
    const st = ctx.state || {};
    const body = {
      question: input.value, tenant: st.tenant || null, user: st.user || null, today: st.today || null,
      max_cost_cents: Number(capInput.value || 0), doc_sets: [...S.selDocs], memq: true,
    };
    S.running = true;
    sendBtn.disabled = true;
    S.tools.clear();
    transcript.replaceChildren(h("div", { class: "msg q" }, body.question));
    let textEl = null;
    let strip = null;
    const handle = (ev) => {
      if (disposed) return;
      if (ev.type === "session") {
        const docs = ev.docs.map((d) => h("span", { class: "chip", title: d.cached ? "cache hit" : "uploaded" }, `${d.cached ? "♻️" : "⬆️"} ${d.name}`));
        transcript.append(h("div", { class: "row" }, h("span", { class: "hint", title: ev.session_id }, `session ${ev.session_id.slice(-8)}`),
          ev.memq ? badge("ok", "memq") : null, ...docs));
        refreshHistory();
      } else if (ev.type === "text") {
        if (!textEl) { textEl = h("div", { class: "msg" }); transcript.append(textEl); }
        textEl.append(ev.text);
      } else if (ev.type === "tool_use") {
        textEl = null;
        const chip = h("div", { class: "tool" + (ev.memory_write ? " w" : ""),
          style: ev.memory_write ? "border-left-color:#2fb36d" : "", onclick: () => showTool(ev.id) },
          toolIcon(ev), h("b", {}, ev.name), h("span", { class: "p" }, toolPreview(ev)));
        S.tools.set(ev.id, { ev, chip });
        transcript.append(h("div", {}, chip));
      } else if (ev.type === "tool_result") {
        const t = S.tools.get(ev.id);
        if (t) { t.out = ev; if (ev.is_error) t.chip.classList.add("err"); }
      } else if (ev.type === "store_stats") {
        S.stats[ev.scope] = ev.stats;
        renderGauges();
      } else if (ev.type === "error") {
        transcript.append(h("div", { class: "msg" }, badge("bad", "error"), " ", ev.message));
      } else if (ev.type === "final") {
        const u = ev.usage || {};
        const cost = u.list_cost ? `$${(Number(u.list_cost.amount) / 100).toFixed(3)}` : "–";
        strip = h("div", { class: "strip" }, stopBadge(ev.stop_reason), h("span", {}, `💲 ${cost}`),
          h("span", {}, `⬇️ ${u.input_tokens ?? "?"} in`), h("span", {}, `⬆️ ${u.output_tokens ?? "?"} out`),
          h("span", {}, `✏️ ${ev.memory_writes} writes`), ev.errors?.length ? badge("bad", `${ev.errors.length} errors`) : null);
        transcript.append(strip);
      }
      scroll();
    };
    try {
      if (ctx.stream) await ctx.stream("/api/chat2", body, handle);
      else await streamNdjson("/api/chat2", body, handle);
    } catch (e) {
      handle({ type: "error", message: e.message });
    }
    S.running = false;
    sendBtn.disabled = false;
    refreshHistory();
  }

  function showTool(id) {
    const t = S.tools.get(id);
    if (!t) return;
    const fmt = (v) => JSON.stringify(v, null, 2);
    const sections = [["input", fmt(t.ev.input)], ["output", t.out ? t.out.output : "(pending)"]];
    if (ctx.ui?.drawer) ctx.ui.drawer(`${t.ev.name}`, h("div", {}, sections.map(([l, x]) => [h("div", { class: "hint" }, l), h("pre", {}, x)])));
    else openDrawer(t.ev.name, sections);
  }

  async function load() {
    try {
      S.info = await getJSON("/api/chat/state");
    } catch (e) {
      left.replaceChildren(h("div", { class: "card" }, badge("bad", "error"), " ", e.message));
      return;
    }
    renderGauges();
    refreshHistory();
    if (!S.info.ready) { renderSetup(); return; }
    renderComposer();
    refreshStats();
  }

  load();
  return { unmount() { disposed = true; clearInterval(iv); S.drawer?.remove(); el.replaceChildren(); } };
}
