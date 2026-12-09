export const meta = { id: "chat", title: "Chat", icon: "💬", order: 10 };

import { h, icon, badge, gauge, chip, toast, confirm, drawer, errorState, fmtUsd } from "/ui.js";

const STOP_TONE = { end_turn: "good", running: "info", budget_reached: "warn", retries_exhausted: "bad", terminated: "bad", stream_closed: "warn", error: "bad" };
const STOP_LABEL = { end_turn: "done", budget_reached: "budget cap", retries_exhausted: "retries", stream_closed: "stream closed" };
const SCOPE_TONE = { org: "violet", tenant: "teal", user: "warn" };

const CSS = `
.chat{display:grid;grid-template-columns:minmax(0,1fr) 280px;gap:14px;height:100%;font:14px/1.45 var(--sans)}
.chat .col{display:flex;flex-direction:column;gap:10px;min-height:0;min-width:0}
.chat .card{border:1px solid var(--line);border-radius:var(--radius);padding:10px;background:var(--panel)}
.chat .row{display:flex;gap:6px;flex-wrap:wrap;align-items:center}
.chat .hint{color:var(--muted);font-size:12px}
.chat textarea{width:100%;min-height:64px;resize:vertical;border-radius:8px;border:1px solid var(--line);padding:8px;background:var(--bg);color:var(--ink);font:inherit}
.chat input{background:var(--bg);color:var(--ink);border:1px solid var(--line);border-radius:6px;padding:3px 6px;width:70px}
.chat .tr{flex:1;overflow:auto;display:flex;flex-direction:column;gap:8px;min-height:160px}
.chat .msg{white-space:pre-wrap;padding:8px 10px;border-radius:8px;background:var(--bg)}
.chat .msg.q{background:var(--accent-soft)}
.chat .tool{display:inline-flex;gap:6px;align-items:center;max-width:100%;border:0;border-left:3px solid var(--line);padding:2px 8px;border-radius:6px;background:var(--code);color:var(--ink2);cursor:pointer;font:12px var(--mono)}
.chat .tool .p{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;max-width:460px}
.chat .tool.w{border-left-color:var(--good);background:var(--good-soft)}
.chat .tool.r{border-left-color:var(--read)}
.chat .tool.q{border-left-color:var(--violet)}
.chat .tool.err{border-left-color:var(--bad)}
.chat .strip{display:flex;gap:12px;flex-wrap:wrap;align-items:center;font-size:12px;padding:6px 2px;border-top:1px solid var(--line);color:var(--ink2)}
.chat .hist{display:flex;justify-content:space-between;gap:6px;font-size:12px;padding:3px 0;border-bottom:1px solid var(--line)}
.chat .hist b{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font-weight:500}
.chat .over{color:var(--bad);font-weight:700;font-size:11px}
.chat-pre{white-space:pre-wrap;word-break:break-word;font:12px var(--mono);background:var(--code);padding:8px;border-radius:6px}
@media(max-width:900px){.chat{grid-template-columns:1fr}}
`;

const stopBadge = (r) => badge(`tone:${STOP_TONE[r] || "warn"}`, STOP_LABEL[r] || r || "?");

async function getJSON(url, opts) {
  const res = await fetch(url, opts);
  const data = await res.json().catch(() => ({}));
  if (!res.ok || data.error) throw new Error(data.error || res.statusText);
  return data;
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
  el.replaceChildren(h("style", {}, CSS), root);
  const S = { info: null, selDocs: new Set(), running: false, stats: {}, tools: new Map(), drawer: null };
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
    const st = ctx.state || {};
    const qs = new URLSearchParams({ tenant: st.tenant || "", user: st.user || "" });
    try {
      S.stats = (await getJSON(`/api/chat/stats?${qs}`)).stats || {};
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

  let transcript, input, sendBtn, capInput, ctxLine;

  function renderComposer() {
    const docRow = h("div", { class: "row" });
    const drawDocs = () => docRow.replaceChildren(icon("file"),
      ...Object.keys(S.info.doc_sets).map((name) => chip(name, {
        active: S.selDocs.has(name), title: S.info.doc_sets[name].join(", "),
        onClick: () => { S.selDocs.has(name) ? S.selDocs.delete(name) : S.selDocs.add(name); drawDocs(); },
      })));
    drawDocs();
    input = h("textarea", { placeholder: "Ask the agent..." });
    input.value = S.info.default_question;
    capInput = h("input", { type: "number", min: "0", value: String(ctx.state?.maxCostCents ?? S.info.default_max_cost_cents), title: "spend cap, US cents" });
    ctxLine = h("span", { class: "hint" });
    sendBtn = h("button", { class: "btn primary", type: "button", onClick: send }, icon("up"), "Send");
    transcript = h("div", { class: "tr card" });
    left.replaceChildren(
      h("div", { class: "card col" }, input, docRow,
        h("div", { class: "row" }, ctxLine, h("span", { class: "row", style: { marginLeft: "auto" } }, icon("coin"), capInput, "¢", sendBtn))),
      transcript);
    updateCtx();
  }

  function updateCtx() {
    const s = ctx.state || {};
    ctxLine?.replaceChildren(icon("building"), ` ${s.tenant || "-"}  `, icon("user"), ` ${s.user || "-"}  `, icon("calendar"), ` ${s.today || "today"}`);
  }
  const iv = setInterval(updateCtx, 1000);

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
    const handle = (ev) => {
      if (disposed) return;
      if (ev.type === "session") {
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
      } else if (ev.type === "error" || ev.type === "ui.error") {
        transcript.append(h("div", { class: "msg" }, badge("tone:bad", "error"), " ", ev.message));
      } else if (ev.type === "final") {
        const u = ev.usage || {};
        const cost = u.list_cost ? fmtUsd(Number(u.list_cost.amount) / 100) : "-";
        transcript.append(h("div", { class: "strip" }, stopBadge(ev.stop_reason), h("span", {}, icon("coin"), ` ${cost}`),
          h("span", {}, `${u.input_tokens ?? "?"} in / ${u.output_tokens ?? "?"} out`),
          h("span", {}, icon("write"), ` ${ev.memory_writes}`), ev.errors?.length ? badge("tone:bad", `${ev.errors.length} errors`) : null));
      }
      transcript.scrollTop = transcript.scrollHeight;
    };
    try {
      await ctx.stream("/api/chat2", body, handle);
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

  load();
  return { unmount() { disposed = true; clearInterval(iv); S.drawer?.close(); el.replaceChildren(); } };
}
