export const meta = { id: "chat", title: "Chat", icon: "chat", order: 10 };

import { h, icon, badge, gauge, chip, toast, confirm, drawer, errorState, fmtUsd } from "/ui.js";

const STOP_TONE = { end_turn: "good", running: "info", budget_reached: "warn", retries_exhausted: "bad", terminated: "bad", stream_closed: "warn", error: "bad" };
const STOP_LABEL = { end_turn: "done", budget_reached: "budget cap", retries_exhausted: "retries", stream_closed: "stream closed" };
const SCOPE_TONE = { org: "violet", tenant: "teal", user: "warn" };


const stopBadge = (r) => badge(`tone:${STOP_TONE[r] || "warn"}`, STOP_LABEL[r] || r || "?");

async function getJSON(url, opts) {
  const res = await fetch(url, opts);
  const data = await res.json().catch(() => ({}));
  if (!res.ok || data.error) throw new Error(data.error || res.statusText);
  return data;
}

function timingChip(t) {
  if (!t) return null;
  const f = (v) => (v == null ? "-" : `${v.toFixed(1)}s`);
  const first = t.first_token ?? t.first_message;
  const detail = `uploads ${f(t.uploads)} | session ${f(t.session_created)} | first token ${f(first)} | total ${f(t.total)}`;
  return h("span", { title: detail, class: "timing" }, icon("history"), ` ${f(t.session_created)} / ${f(first)} / ${f(t.total)}`);
}

function toolPreview(ev) {
  const i = ev.input || {};
  return i.path || i.file_path || i.command || i.pattern || JSON.stringify(i);
}

function toolKind(ev) {
  if (ev.memq) return ["term", "q"];
  if (ev.memory_write) return ["write", "w"];
  if (["write", "edit", "str_replace", "create", "insert"].includes(ev.name)) return ["write", ""];
  if (["grep", "glob", "find"].includes(ev.name)) return ["search", "r"];
  if (ev.name === "bash") return ["term", ev.memory_read ? "r" : ""];
  return ["read", "r"];
}

export function mount(el, ctx) {
  const root = h("div", { class: "chat" });
  el.replaceChildren(root);
  const S = { prefetch: false, info: null, selDocs: new Set(), running: false, stats: {}, tools: new Map(), drawer: null };
  let disposed = false;

  const left = h("div", { class: "col" });
  const right = h("div", { class: "col" });
  root.append(left, right);
  const gaugeBox = h("div", { class: "card" });
  const histBox = h("div", { class: "card" });
  right.append(gaugeBox, histBox);

  function renderGauges() {
    gaugeBox.replaceChildren(h("div", { class: "row" }, icon("db"), h("b", {}, "Stores"),
      S.info?.memq ? badge("tone:good", "memq") : badge("tone:warn", "no memq")));
    for (const scope of ["org", "tenant", "user"]) {
      const b = S.info?.budgets?.[scope];
      if (!b) continue;
      const st = S.stats[scope] || { files: 0, chars: 0 };
      gaugeBox.append(h("div", { style: { margin: "8px 0" } },
        h("div", { class: "row" }, badge("scope", scope), st.over_budget ? h("span", { class: "over" }, "OVER BUDGET") : null),
        gauge(st.files, b.max_files, "files"), gauge(st.chars, b.max_chars, "chars")));
    }
  }

  async function refreshHistory() {
    try {
      const { history } = await getJSON("/api/chat/history");
      histBox.replaceChildren(h("div", { class: "row" }, icon("history"), h("b", {}, "Sessions")),
        history.length ? history.slice(0, 12).map((s) => h("div", { class: "hist", title: s.session_id || "" },
          h("b", {}, `${s.tenant || "-"}/${s.user || "-"} · ${s.question}`),
          h("span", { class: "row" }, s.cost != null ? h("span", { class: "hint" }, fmtUsd(s.cost)) : null, stopBadge(s.stop_reason))))
          : h("div", { class: "hint" }, "none yet"));
    } catch { /* offline */ }
  }

  async function refreshStats() {
    try {
      S.stats = (await ctx.api("/api/chat/stats", { query: { tenant: ctx.state.tenant || "", user: ctx.state.user || "" } })).stats || {};
      renderGauges();
    } catch { /* ignore */ }
  }

  function renderSetup() {
    const tenants = h("input", { type: "text", value: "acme,globex", style: { width: "150px" } });
    const users = h("input", { type: "text", value: "alice,bob", style: { width: "150px" } });
    const btn = h("button", { class: "btn primary", type: "button", onClick: async () => {
      const split = (v) => v.split(",").map((s) => s.trim()).filter(Boolean);
      const body = { tenants: split(tenants.value), users: split(users.value) };
      const ok = await confirm(`Create 1 agent, 1 environment and ${1 + body.tenants.length + body.users.length} memory stores?`,
        { ok: "Provision", detail: "New cloud resources are created in your workspace." });
      if (!ok) return;
      btn.disabled = true;
      try {
        await getJSON("/api/chat/provision", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
        await load();
      } catch (e) { btn.disabled = false; toast(e.message, "bad"); }
    } }, "Provision");
    left.replaceChildren(h("div", { class: "card" },
      h("div", { class: "row" }, icon("gear"), h("b", {}, "Setup needed"), S.info.api_key ? null : badge("tone:bad", "no API key")),
      h("div", { class: "hint" }, ".stores.json missing: create agent, environment and stores."),
      h("div", { class: "row", style: { marginTop: "8px" } }, icon("building"), tenants, icon("user"), users, btn)));
  }

  let transcript, input, sendBtn;

  function renderComposer() {
    const docRow = h("div", { class: "row" });
    const drawDocs = () => docRow.replaceChildren(icon("file"),
      ...Object.keys(S.info.doc_sets).map((name) => chip(name, {
        active: S.selDocs.has(name), title: S.info.doc_sets[name].join(", "),
        onClick: () => { S.selDocs.has(name) ? S.selDocs.delete(name) : S.selDocs.add(name); drawDocs(); },
      })),
      chip("preload", { icon: "brain", active: S.prefetch, title: "Preload relevant memory facts into the first message",
        onClick: (e) => { S.prefetch = !S.prefetch; e.currentTarget.classList.toggle("on", S.prefetch); } }));
    drawDocs();
    input = h("textarea", { placeholder: "Ask the agent..." });
    input.value = S.info.default_question;
    sendBtn = h("button", { class: "btn primary", type: "button", onClick: send }, icon("up"), "Send");
    transcript = h("div", { class: "tr card" });
    left.replaceChildren(
      h("div", { class: "card col" }, input, docRow,
        h("div", { class: "row", style: { justifyContent: "flex-end" } }, sendBtn)),
      transcript);
  }

  async function send() {
    if (S.running) return;
    const body = { question: input.value, ...ctx.scopeParams(), doc_sets: [...S.selDocs], memq: true, prefetch: S.prefetch };
    S.running = true;
    ctx.emit("chat:running", true);
    sendBtn.disabled = true;
    S.tools.clear();
    transcript.replaceChildren(h("div", { class: "msg q" }, body.question));
    let textEl = null;
    let pulse = null;
    const bubbles = new Map();
    const clearPulse = () => { pulse?.remove(); pulse = null; };
    const bubble = (id) => {
      let b = bubbles.get(id);
      if (!b) { b = { el: h("div", { class: "msg" }), parts: [] }; bubbles.set(id, b); clearPulse(); transcript.append(b.el); }
      return b;
    };
    const handle = (ev) => {
      if (disposed) return;
      if (ev.type !== "thinking" && ev.type !== "session") clearPulse();
      if (ev.type === "thinking") {
        clearPulse();
        if (ev.state === "start") { pulse = h("div", { class: "thinking" }, icon("sparkle"), "thinking"); transcript.append(pulse); }
      } else if (ev.type === "prefetch") {
        transcript.append(h("span", { class: "hint", title: `${ev.chars} chars` }, icon("brain"), ` ${ev.facts}/${ev.total} facts preloaded`));
      } else if (ev.type === "text_delta") {
        const b = bubble(ev.event_id);
        b.parts[ev.index] = (b.parts[ev.index] || "") + ev.text;
        b.el.textContent = b.parts.join("");
      } else if (ev.type === "text" && ev.event_id && bubbles.has(ev.event_id)) {
        const b = bubbles.get(ev.event_id);
        b.parts = [];
        b.el.textContent = (b.el.dataset.full = (b.el.dataset.full || "") + ev.text);
        textEl = null;
      } else if (ev.type === "session") {
        const docs = ev.docs.map((d) => h("span", { class: "hint", title: d.cached ? "cache hit" : "uploaded" }, icon(d.cached ? "refresh" : "up"), d.name));
        transcript.append(h("div", { class: "row" }, h("span", { class: "hint", title: ev.session_id }, `session ${ev.session_id.slice(-8)}`),
          ev.memq ? badge("tone:good", "memq") : null, ...docs));
        refreshHistory();
      } else if (ev.type === "text") {
        if (!textEl) { textEl = h("div", { class: "msg" }); transcript.append(textEl); }
        textEl.append(ev.text);
      } else if (ev.type === "tool_use") {
        textEl = null;
        const [ic, kind] = toolKind(ev);
        const tc = h("button", { class: `tool ${kind}`, type: "button", onClick: () => showTool(ev.id) },
          icon(ic), h("b", {}, ev.name), h("span", { class: "p" }, toolPreview(ev)));
        S.tools.set(ev.id, { ev, chip: tc });
        transcript.append(h("div", {}, tc));
      } else if (ev.type === "tool_result") {
        const t = S.tools.get(ev.id);
        if (t) { t.out = ev; if (ev.is_error) t.chip.classList.add("err"); }
      } else if (ev.type === "store_stats") {
        S.stats[ev.scope] = ev.stats;
        renderGauges();
        if (ev.live) ctx.emit("memory:changed", { scope: ev.scope });
      } else if (ev.type === "error" || ev.type === "ui.error") {
        transcript.append(h("div", { class: "msg" }, badge("tone:bad", "error"), " ", ev.message));
      } else if (ev.type === "final") {
        const u = ev.usage || {};
        const cost = u.list_cost ? fmtUsd(Number(u.list_cost.amount) / 100) : "-";
        transcript.append(h("div", { class: "strip" }, stopBadge(ev.stop_reason), h("span", {}, icon("coin"), ` ${cost}`),
          h("span", {}, `${u.input_tokens ?? "?"} in / ${u.output_tokens ?? "?"} out`),
          h("span", {}, icon("write"), ` ${ev.memory_writes}`), timingChip(ev.timings), ev.errors?.length ? badge("tone:bad", `${ev.errors.length} errors`) : null));
      }
      transcript.scrollTop = transcript.scrollHeight;
    };
    try {
      await ctx.stream("/api/chat2", body, handle);
    } catch (e) {
      handle({ type: "error", message: e.message });
    }
    S.running = false;
    ctx.emit("chat:running", false);
    ctx.emit("memory:changed", {});
    sendBtn.disabled = false;
    refreshHistory();
  }

  function showTool(id) {
    const t = S.tools.get(id);
    if (!t) return;
    const section = (label, text) => [h("div", { class: "hint" }, label), h("pre", { class: "chat-pre" }, text || "(empty)")];
    S.drawer?.close();
    S.drawer = drawer(t.ev.name, h("div", {}, section("input", JSON.stringify(t.ev.input, null, 2)), section("output", t.out ? t.out.output : "(pending)")));
  }

  async function load() {
    try {
      S.info = await getJSON("/api/chat/state");
    } catch (e) {
      left.replaceChildren(errorState(e, load));
      return;
    }
    renderGauges();
    refreshHistory();
    if (!S.info.ready) { renderSetup(); return; }
    renderComposer();
    refreshStats();
  }

  ctx.on("state:tenant", refreshStats);
  ctx.on("state:user", refreshStats);
  load();
  return { unmount() { disposed = true; S.drawer?.close(); el.replaceChildren(); } };
}
