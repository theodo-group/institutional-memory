# Frontend

Local test UI: a stdlib HTTP server plus a vanilla-JS shell that loads one ES module per panel. No build step, no external network.

```bash
.venv/bin/python frontend/server.py               # http://127.0.0.1:8765, hot reload on
.venv/bin/python frontend/server.py --port 8771   # test port
.venv/bin/python frontend/server.py --no-reload
```

## Hot reload

- **Server**: `server.py` runs as a supervisor that starts the real server as a child. The child polls the mtimes of the repo `*.py` modules it has imported, plus `frontend/**/*.py`, so a new API module is picked up. Edits to tests or scripts it never imports do not restart it. On a change, the child exits with code 3 and the supervisor starts it again. The restart **waits until open NDJSON streams and background holds finish**, for up to 15 minutes, so a running chat or eval stream is not cut. Background work can hold the reload with `WATCHER.stream_opened()` and `stream_closed()`; see `_hold_reload` in `api/chat.py`. If the child crashes, for example on a syntax error, the supervisor waits for any repo `*.py` change and tries again. Changes to the supervisor code itself, the top of `server.py`, need a manual restart.
- **Browser**: `/api/dev/events` is an SSE stream. A change to `*.css` swaps the stylesheet in place. A change to `panels/<id>.js` unmounts that panel and mounts it again from the new module. Any other change under `frontend/` reloads the page. After a server restart, the page reconnects, reloads status and the panel list, and emits `server:restarted`.

## Layout

```
┌─────────────────┬──────────────────────────────────────────────────────────┐
│ ◉ Inst. Memory ▯│ Knowledge / Memory / Facts   SCOPE (org)(acme)+  AS OF 📅  CAP $2 │
│ 🔍 Go to…    ⌘K ├────────────────────────────────┬─────────────────────────┤
│ WORKSPACE       │                                │                         │
│  💬 Chat        │      main panel                │  side panel (optional)  │
│ KNOWLEDGE       │      (active section only)     │                         │
│  🧠 Memory      │                                │                         │
│   │ Facts       │                                │                         │
│   │ Graph & hist│                                │                         │
│   │ Stores      │                                │                         │
│ MAINTENANCE     │                                │                         │
│  🛡 Curator     │                                │                         │
│ ● Status   ▥ ◐  │                                │                         │
└─────────────────┴────────────────────────────────┴─────────────────────────┘
```

Feature map:

| group | panel | sections |
| --- | --- | --- |
| Workspace | Chat | Ask (composer + transcript), Sessions (history) |
| Knowledge | Memory | Facts (by subject, as-of scrubber), Graph & history (relations, supersessions), Stores (budgets, focus a store) |
| Maintenance | Curator | Run & proposals (pipeline + board), Guard & snapshots, Usage & themes |

- **Sidebar**: panels grouped by `meta.group`; the open panel (main or side) lists its sections underneath. `⌥1`…`⌥9` jumps to a panel, `⌥[` / `⌥]` steps through sections, arrow keys move focus in the list. ⌥-click, shift-click or right-click pins a panel to the side. `⌥\` or ▥ toggles the split, `⌥B` or ▯ collapses the sidebar to icons, ◐ switches light/dark. The status dot in the footer opens ids, routes, failed API modules and the *Create agent & memory* button.
- **Routing**: the URL hash is `#/<panel>/<section>`. Back/forward and deep links work; the main panel and each panel's last section are also persisted in `localStorage`.
- **Command palette** (`⌘K` / `Ctrl+K`, or *Go to…*): every panel and section, split-view and layout actions, theme, context resets.
- **Top bar**: breadcrumb (group / panel / section), then the context shared by every panel:
  - Scope chips: org is always on. Tenant and user chips act as radio buttons and come from `.stores.json`, falling back to `.memory_store_id`. `+` creates a tenant or user store through `POST /api/stores`.
  - As-of date: shown in amber when it is not today.
  - Spend cap per session.
- **Phone width** (640px or narrower): the sidebar becomes a bottom tab bar, sections become a chip strip under the top bar, and the side panel is hidden. Each panel's root is an `inline-size` container, so panels use `@container (max-width: …)` to restack when shown in the narrow side pane.
- A panel stays mounted once it has been shown. Switching tabs hides it, so streams keep running.

## Adding an API module

`frontend/api/<name>.py`, picked up on server start (so on every reload):

```python
from frontend.apikit import ApiError, client, resolve_store, stores

def get_thing(req):            # req.query, req.body, req.params, req.handler, req.method, req.path
    return {"ok": True}         # dict -> JSON

def run(req):                   # generator -> NDJSON stream, one dict per line
    yield {"type": "progress", "pct": 10}
    yield {"type": "done"}

ROUTES = {"GET /api/thing/{id}": get_thing, "POST /api/thing/run": run}
```

- Errors: raising `ApiError(msg, status)` returns that status. `ValueError` returns 400, `KeyError`/`FileNotFoundError` 404, `PermissionError` 403 and anything else 500. Each error body is `{"error": msg}`. An exception before the first `yield` becomes a normal HTTP error. One raised mid-stream becomes a `{"type": "ui.error"}` line.
- Modules whose name starts with `_` and modules without `ROUTES` are not routed. Static routes take priority over `{param}` routes. On a duplicate key, the first module in alphabetical order wins and the server logs a warning.
- `GET /api/dev/routes` lists every route. `GET /api/dev/panels` lists panels and any modules that failed to import.

## Adding a panel

`frontend/panels/<id>.js`. An optional `frontend/panels/<id>.css` is linked automatically and hot-swapped.

```js
export const meta = {
  id: "memory", title: "Memory", icon: "brain", order: 20,   // icon: a name from ui.ICONS
  group: "Knowledge",                                         // Workspace | Knowledge | Maintenance (others sort last)
  sections: [{ id: "facts", title: "Facts" }, { id: "graph", title: "Graph & history" }],   // optional
};
export function mount(el, ctx) {
  el.append(ctx.ui.loading());
  const off = ctx.on("state:tenant", () => refresh());   // auto-removed on unmount
  return { unmount() { /* clear timers */ } };
}
```

`ctx`:

| member | what |
| --- | --- |
| `api(path, {body, query, method, signal})` | fetches JSON and throws `Error(msg)` with `.status` when the request fails. Passing a body makes it a POST |
| `stream(path, body, onEvent, {signal})` | sends a POST and calls `onEvent(obj)` for each NDJSON line. Resolves to the last event |
| `state` | `{tenant, user, today, max_cost_cents, main, side, sections, navCollapsed, status, ready}`. `today` is `null` for the real date. `status` is `/api/status` |
| `setState(patch)` | updates the shared state and emits `state:<key>` plus `state` with `{changed, state}` |
| `scopeParams()` | `{tenant, user, today, max_cost_cents}`, ready to spread into a request body or query |
| `on(evt, fn)` / `emit(evt, data)` | cross-panel bus. Shell events: `status`, `state`, `state:<key>`, `panel:show`, `server:restarted` |
| `ui` | `/ui.js`. A panel can also `import { badge, gauge } from "/ui.js"` |
| `visible()`, `show(id, section)` | checks whether this panel is on screen, or switches the main panel (and section) |
| `section()`, `onSection(fn)` | active section id of this panel, and a listener for section changes |

Sections: tag any element with `data-sec="facts graph"` and the shell hides it unless one of those sections is active; untagged elements always show, so a shared toolbar needs no tag. This works with `innerHTML` re-renders because the filtering is pure CSS. `ctx.section()` returns the active section and `ctx.onSection(fn)` fires on change, for panels that want to lazy-load per section.

Cross-panel conventions: `memory:changed` (after any write), `memory:focus` `{path}` (open a note), `chat:running` (bool).

## Chat: answer first, remember later

`POST /api/chat2` takes `memory_mode` (`deferred` by default in the UI, `inline` for the old one-turn flow). In deferred mode the session runs two turns: turn 1 reads memory and documents and answers without writing memory; the answer stream ends with `answer_done` and closes. Turn 2 (same session, so the docs and context are cached) records memory in a server-side thread that survives a closed tab and holds hot reload until it finishes.

- `GET /api/chat/memory-events?session=<id>` replays then follows the memory turn as NDJSON: `memory_phase` `{status: start|progress|done|error|skipped, writes, steps, changes}`, turn-2 tool events with `phase: "memory"`, `store_stats`, and a closing `memory_job` summary.
- `GET /api/chat/memory-status` lists active and recent jobs; the chat panel uses it to re-attach after a reload.
- A new question whose stores overlap a running memory turn waits: the stream starts with `{type: "queued", waiting_for}`. Memory turns started by a previous server process are tracked in `.memory_jobs.json` and polled until the session is idle.
- The chat chip next to the answer shows queued, remembering (step count), remembered (+N facts, M updated) or failed. A failed memory turn never removes the answer. Click it for the fact diff and steps.

## Ergonomics guardrails

1. **At most one line of helper text per panel.** No paragraphs, no "this panel lets you…".
2. **Details on demand.** Use a `title` tooltip for short facts and `ui.drawer()` for long ones (full notes, diffs, logs, JSON).
3. **Show, don't say.** Use `badge(kind, value)` for status, authority, origin, trust and scope, always with the same colour mapping. Use an icon from `ui.ICONS` in place of a label wherever the icon is clear.
4. **Numbers are visual.** Budgets and ratios use `gauge`, 0–1 scores use `ring` (`ringHtml` for template strings), trends use `sparkline`, supersession chains use `timeline`. Show raw numbers only inside the widget or its tooltip.
5. **Consistent states.** Use `ui.loading()`, `ui.empty(icon, "short text")` and `ui.errorState(err, retry)` and nothing hand-rolled. Report outcomes with `ui.toast()`.
6. **Destructive actions** always go through `await ui.confirm(msg, {danger: true})`. Wiping a store must snapshot first: `/api/memories/reset` calls `curator.safety.snapshot`.
7. **Use the shared top bar.** Never re-implement scope, date or spend-cap pickers inside a panel. Read `ctx.state` and listen to `state:*`.
8. **No external network.** Write vanilla JS and inline SVG, with no CDNs, fonts or frameworks. Use only design tokens (`var(--accent)`, `--good`, `--warn`, `--bad`, `--info`, `--violet`, `--teal`, `--muted`, `--line`, `--code`) so light and dark both work.
9. Scope panel CSS under a root class (`.memory …`) so panels don't restyle each other.

## Security

- The API answers only when the `Host` is `127.0.0.1`, `localhost` or `::1`, which guards against DNS rebinding.
- POST, PUT, PATCH and DELETE requests are refused with 403 when an `Origin` header is present and does not match the server's own origin, which prevents localhost CSRF. A request without `Origin`, such as curl, is allowed.
- Static serving is limited to `frontend/`. It never serves `*.py`, dotfiles or `__pycache__`.
