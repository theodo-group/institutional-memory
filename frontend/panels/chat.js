export const meta = { id: "chat", title: "Chat", icon: "chat", order: 10 };

import { h, icon, badge, gauge, chip, toast, confirm, drawer, errorState, fmtUsd, empty } from "/ui.js";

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

const MEM_LABEL = { queued: "memory queued", writing: "remembering", done: "remembered", error: "memory failed", skipped: "nothing to remember" };

function memoryChip(onOpen) {
  const el = h("button", { class: "memchip queued", type: "button", title: "Background memory phase", onClick: () => onOpen(st) });
  const st = { status: "queued", writes: 0, steps: 0, changes: null, log: [], summary: null, error: null, elapsed: null, el };
  st.render = () => {
    el.className = `memchip ${st.status}`;
    const c = st.changes;
    const n = st.status === "done" && c ? ` +${c.facts_added} facts${c.facts_updated ? `, ${c.facts_updated} updated` : ""}`
      : st.status === "writing" && st.steps ? ` · step ${st.steps}` : "";
    const t = st.elapsed != null ? ` · ${st.elapsed.toFixed(0)}s` : "";
    el.replaceChildren(icon(st.status === "error" ? "alert" : st.status === "done" ? "check" : "brain"), ` ${MEM_LABEL[st.status]}${n}${t}`);
  };
  st.render();
  return st;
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
  const S = { prefetch: false, memoryMode: "deferred", following: new Set(), info: null, selDocs: new Set(), running: false, stats: {}, tools: new Map(), drawer: null };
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
      gaugeBox.append(h("div", { class: `srow ${st.over_budget ? "over-row" : ""}`, title: st.over_budget ? "over budget" : null },
        badge("scope", scope), gauge(st.files, b.max_files, "files"), gauge(st.chars, b.max_chars, "chars")));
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
      chip("answer first", { icon: "write", active: S.memoryMode === "deferred",
        title: "On: answer first, write memory in the background (same session). Off: write memory before answering.",
        onClick: (e) => { S.memoryMode = S.memoryMode === "deferred" ? "inline" : "deferred"; e.currentTarget.classList.toggle("on", S.memoryMode === "deferred"); } }),
      chip("preload", { icon: "brain", active: S.prefetch, title: "Preload relevant memory facts into the first message",
        onClick: (e) => { S.prefetch = !S.prefetch; e.currentTarget.classList.toggle("on", S.prefetch); } }));
    drawDocs();
    input = h("textarea", { placeholder: "Ask the agent..." });
    input.value = S.info.default_question;
    sendBtn = h("button", { class: "btn primary", type: "button", onClick: send }, icon("up"), "Send");
    transcript = h("div", { class: "tr card" }, empty("chat", "Ask anything. Memory carries over between sessions."));
    left.replaceChildren(
      h("div", { class: "card col" }, input, docRow,
        h("div", { class: "row", style: { justifyContent: "flex-end" } }, sendBtn)),
      transcript);
  }

  async function send() {
    if (S.running) return;
    const body = { question: input.value, ...ctx.scopeParams(), doc_sets: [...S.selDocs], memq: true, prefetch: S.prefetch, memory_mode: S.memoryMode };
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
      } else if (ev.type === "queued") {
        const q = h("div", { class: "thinking", title: (ev.waiting_for || []).join(", ") }, icon("history"), "queued: waiting for the previous answer's memory phase");
        transcript.append(q);
        pulse = q;
      } else if (ev.type === "answer_done") {
        const u = ev.usage || {};
        const cost = u.list_cost ? fmtUsd(Number(u.list_cost.amount) / 100) : "-";
        const mem = ev.memory_pending ? memoryChip(showMemory) : null;
        transcript.append(h("div", { class: "strip" }, stopBadge(ev.stop_reason), h("span", {}, icon("coin"), ` ${cost}`),
          h("span", { title: "time to answer" }, icon("history"), ` ${ev.answer_elapsed != null ? ev.answer_elapsed.toFixed(1) : "?"}s`),
          timingChip(ev.timings), mem?.el, ev.errors?.length ? badge("tone:bad", `${ev.errors.length} errors`) : null));
        if (mem) followMemory(ev.session_id, mem);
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

  async function followMemory(sessionId, mem) {
    if (!sessionId || S.following.has(sessionId)) return;
    S.following.add(sessionId);
    const onEv = (ev) => {
      if (ev.type === "memory_phase") {
        if (ev.status === "start" || ev.status === "progress") mem.status = "writing";
        if (ev.writes != null) mem.writes = ev.writes;
        if (ev.steps != null) mem.steps = ev.steps;
        if (ev.changes) mem.changes = ev.changes;
        if (["done", "error", "skipped"].includes(ev.status)) {
          mem.status = ev.status; mem.elapsed = ev.elapsed ?? null; mem.summary = ev.summary || null; mem.error = ev.error || null;
          for (const [scope, stats] of Object.entries(ev.store_stats || {})) S.stats[scope] = stats;
          renderGauges();
        }
        if (ev.status === "unknown") mem.status = "error", mem.error = "memory job not found (server restarted?)";
      } else if (ev.type === "tool_use") {
        mem.log.push({ name: ev.name, path: String(ev.memory_write || toolPreview(ev)), write: !!ev.memory_write });
      } else if (ev.type === "store_stats") {
        S.stats[ev.scope] = ev.stats;
        renderGauges();
        if (ev.live) ctx.emit("memory:changed", { scope: ev.scope });
      } else if (ev.type === "memory_job") {
        mem.status = ["done", "error", "skipped"].includes(ev.status) ? ev.status : mem.status;
        mem.writes = ev.writes ?? mem.writes;
        mem.summary = ev.summary ?? mem.summary;
        mem.error = ev.error ?? mem.error;
        if (ev.memory_elapsed != null) mem.elapsed = ev.memory_elapsed;
        if (ev.write_log?.length) mem.log = ev.write_log;
        if (ev.changes) mem.changes = ev.changes;
      }
      if (!disposed) mem.render();
      if (mem.drawerBody) mem.drawerBody.replaceChildren(...memoryDetail(mem));
    };
    try {
      await ctx.stream(`/api/chat/memory-events?session=${encodeURIComponent(sessionId)}`, null, onEv, { method: "GET" });
    } catch (e) {
      mem.status = "error"; mem.error = e.message; if (!disposed) mem.render();
    }
    S.following.delete(sessionId);
    if (disposed) return;
    ctx.emit("memory:changed", {});
    refreshStats();
    refreshHistory();
    if (mem.status === "error") toast(`Memory phase failed: ${mem.error || "unknown error"}. The answer is kept.`, "bad");
  }

  function memoryDetail(mem) {
    const rows = mem.log.length ? mem.log.map((w) => h("div", { class: `tool ${w.write === false ? "" : "w"}`, title: w.path }, icon(w.write === false ? "term" : "write"), h("b", {}, w.name), h("span", { class: "p" }, w.path)))
      : [h("div", { class: "hint" }, mem.status === "writing" || mem.status === "queued" ? "no steps yet" : "no memory steps")];
    const changes = Object.entries(mem.changes?.scopes || {}).filter(([, c]) => c.files.length).map(([scope, c]) =>
      h("div", { class: "col" }, h("div", { class: "row" }, badge("scope", scope), h("span", { class: "hint" }, `${c.files.length} file(s): ${c.files.join(", ")}`)),
        ...c.added.map((id) => h("div", { class: "hint" }, `+ ${id}`)), ...c.updated.map((id) => h("div", { class: "hint" }, `~ ${id}`))));
    return [
      h("div", { class: "row" }, h("b", {}, MEM_LABEL[mem.status]), h("span", { class: "hint" }, `${mem.steps || mem.log.length} step(s)`),
        mem.changes ? h("span", { class: "hint" }, `+${mem.changes.facts_added} facts, ${mem.changes.facts_updated} updated, ${mem.changes.files_changed} files`) : null,
        mem.elapsed != null ? h("span", { class: "hint" }, `${mem.elapsed.toFixed(1)}s`) : null),
      mem.summary ? h("div", { class: "msg" }, mem.summary) : null,
      mem.error ? h("div", { class: "msg" }, badge("tone:bad", "error"), " ", mem.error) : null,
      ...changes,
      h("div", { class: "hint" }, "steps"),
      h("div", { class: "col" }, ...rows),
    ].filter(Boolean);
  }

  function showMemory(mem) {
    S.drawer?.close();
    mem.drawerBody = h("div", { class: "col memdrawer" }, ...memoryDetail(mem));
    S.drawer = drawer("Memory phase", mem.drawerBody, { onClose: () => { mem.drawerBody = null; } });
  }

  async function resumeMemory() {
    try {
      const { active } = await getJSON("/api/chat/memory-status");
      for (const job of active || []) {
        if (!job.session_id || job.status !== "memory" || S.following.has(job.session_id) || !transcript) continue;
        const mem = memoryChip(showMemory);
        mem.status = "writing"; mem.writes = job.writes || 0; mem.steps = job.steps || 0; mem.render();
        transcript.append(h("div", { class: "strip" }, h("span", { class: "hint", title: job.session_id }, `${job.tenant || "-"}/${job.user || "-"} · ${job.question}`), mem.el));
        followMemory(job.session_id, mem);
      }
    } catch { /* older server */ }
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
    S.memoryMode = S.info.default_memory_mode || S.memoryMode;
    renderComposer();
    refreshStats();
    resumeMemory();
  }

  ctx.on("state:tenant", refreshStats);
  ctx.on("state:user", refreshStats);
  load();
  return { unmount() { disposed = true; S.drawer?.close(); el.replaceChildren(); } };
}
