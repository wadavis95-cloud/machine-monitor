# MCP Server: Design (Phase 1)

Date: 2026-12-01 · Status: proposed for implementation

## Intent

Let an external assistant ask the same maintenance questions as the built-in
assistant. Both entry points use the project's existing tools and maintenance
system adapters. A ranking rule or a comment formatting fix lives in one place.

Model Context Protocol (MCP) is a standard for making capabilities available to
AI apps. The **server** publishes capabilities, the **client** discovers and calls
them on behalf of an app, and a **tool** is a named operation with inputs and a
result. The **transport** carries messages between the client and server.

Interview story: "I kept one maintenance tool layer and exposed it through MCP,
so any compatible client can discover and call it without learning our adapter
or database layout."

## Alternatives

- **Plain REST API.** Familiar to web developers and a good fit for ordinary
  API consumers. An AI app would need its own bridge from API routes to tools.
- **LangChain-only tools.** Already fit the built-in assistant. Outside clients
  would need Python and our integration code, or another interface.
- **MCP.** Gives outside clients a common way to discover tool names, argument
  schemas, and results. Use the official SDK for the protocol plumbing.
  [SDK ADR](../../adr/0005-add-official-mcp-python-sdk.md)

## System shape

```text
Built-in assistant → existing graph ──┐
                                     ├→ shared read tools → configured EAM adapter
External app → MCP client → server ───┘          └→ sensor and prediction data
```

The built-in assistant calls Python directly in phase 1. Having it call our own
MCP server ("dogfooding") moves to phase 2.

Use `create_eam(config)` and the existing `EAM_ADAPTER=sqlite|hexagon` switch.
SQLite is the default. Hexagon uses `HEXAGON_URL` and `HEXAGON_API_KEY`.
Reuse the configuration defaults and project-relative data paths from the app
without starting Flask. Resolve paths from the checkout so the client can start
the process from another directory.
[Adapter factory](../../../assistant/eam_factory.py) · [App configuration](../../../app.py)

Reuse the fleet snapshot built by `load_context` for each call so current cycles
can reflect EAM changes and a temporary outage can recover on the next call.
The current loader also constructs a draft store. Give it a read-only loading
path that shares snapshot logic and skips draft-store setup. The assistant
keeps its existing draft setup.
[Context and tools](../../../assistant/tools.py) · [Assistant caller](../../../assistant/routes.py)

## The tool contract

Register these four read-only operations by name. The server supplies the
fleet context and translates the shared results into MCP responses.
All four functions live in [assistant/tools.py](../../../assistant/tools.py).

| MCP tool | Inputs | Success result | Existing function |
|---|---|---|---|
| `fleet_status` | `top_n`, optional integer, default 5, range 0–100 | List of engines with `unit`, `rul`, `flag`, `current_cycle`, and `split` | `fleet_status(ctx, top_n)` |
| `engine_detail` | `unit`, required integer | One engine with the fleet fields, up to ten `t24_recent` readings (`cycle`, `t24`), and `open_work_orders` IDs | `engine_detail(ctx, unit)` |
| `work_orders` | `unit`, required integer. `status`, optional `open` or `closed`. Omit for both | List with `wo_id`, `unit`, `type`, `symptom`, `action`, `parts_used`, `tech`, `comments`, `opened`, `closed`, and `status` | `work_orders(ctx, unit, status)` |
| `parts_for` | `unit`, required integer | List with `part_id`, `name`, `on_hand`, `lead_time_days`, and `needs_order` | `parts_for(ctx, unit)` |

- Keep numeric engine units at this boundary. The tools map them to
  `ENG-001`-style IDs for the enterprise asset management (EAM) adapter.
  [ID mapping](../../../assistant/asset_ids.py)
- Remaining useful life (RUL) is in cycles, with one cycle treated as one day.
  Fleet rank uses lowest RUL first and warning severity for ties. Missing
  estimates are `null` and rank last. Preserve `null` in the tool results.
  [Ranking and parts rules](../../../assistant/rules.py)
- Parts stock is summed across stores. The tool evaluates the shared parts
  catalog against the chosen engine's RUL. Lead time is already in each row,
  and a missing RUL gives a `null` order decision.
- Return structured JSON with `items` for lists and `engine` for engine detail.
  An empty list is a successful read. Use the SDK's normal tool error result
  (`isError: true`) for failures.
- Draft work orders and part requests move to phase 2. Even local draft
  creation can flood the review queue and eventually the outbox. Draft access
  needs authentication and permissions.

## Transport

Use **stdio**. Claude Desktop or Claude Code launches the server locally and
communicates through its standard input and output. This needs no listening port
or separate MCP service. Reserve stdout for protocol messages and send logs to
stderr. The selected Hexagon adapter can still make its existing HTTP reads.
[SDK transport guide](https://github.com/modelcontextprotocol/python-sdk/blob/main/docs/run/index.md)

Streamable HTTP moves to phase 2 for clients connecting over a network. Plan
for authentication and access control before exposing it beyond the local demo.

## Errors and timeouts

- **Adapter unavailable.** Convert `EAMUnavailable` during context loading and
  the shared tools' existing unavailable error into a failed tool result with
  the shared safe message. Keep the session available for another call.
- **Unknown engine.** Surface the shared unknown-engine message as a failed
  call. Bad argument types and unsupported status filters fail validation.
- **Unexpected failure.** Return a generic message and log the failure on stderr.
  Keep connection details, keys, and raw comments out of client error results.
- Keep the Hexagon adapter's 3-second HTTP timeout and SQLite's 3-second lock
  wait. They apply to upstream operations. Each tool call can involve several
  reads, including context setup. Give the whole call a 15-second response
  deadline and return a tool error on expiry. Run synchronous reads off the MCP
  event loop and bound work in flight. A timed-out reply may leave a read
  finishing in the background, so keep its capacity slot until it exits.
  Leave retries to the next client call.
  [Hexagon adapter](../../../assistant/hexagon_eam.py) · [SQLite adapter](../../../assistant/sqlite_eam.py)

## Trust boundary

The Hexagon adapter expands site shorthand using the existing glossary.
The shared work-order tool escapes the comment and wraps it in
`<untrusted_eam_comment>` tags. Both behaviors carry through MCP, and clients
receive the same comment payload as the assistant.
[Hexagon adapter](../../../assistant/hexagon_eam.py) · [Glossary](../../../data/site_glossary.json) · [Comment formatting](../../../assistant/tools.py)

The tags mark comments as data. The outside client owns output checking because
the server never sees the answer its model generates. The exact and semantic
answer guards live in the assistant graph and apply to its own generated text.
[Assistant graph](../../../assistant/graph.py)

## Testing and proof

Use the official SDK's in-process client to discover tools and call them.
Follow the adapter contract tests by running the same assertions with SQLite
and with Hexagon backed by the in-process Flask mock. CI needs no Claude
account, model, or manually started server.
[Adapter contract tests](../../../test_eam_contract.py)

Verify discovery exposes exactly four read tools. On both adapters, compare
successful results with the shared functions, including open and closed filters,
empty results, nullable RUL, and lead times. Check glossary expansion and escaped
comment tags with a fixture. Cover bad inputs, unknown engines, outage during
context loading and a tool read, the response deadline, and a successful call
after recovery. Confirm calls leave the draft queue untouched and can run with
the draft DB absent.

Manual check after implementation, from the repository root with seeded demo data:

```sh
claude mcp add --env EAM_ADAPTER=sqlite --transport stdio machine-monitor \
  -- "$PWD/.venv/bin/python" "$PWD/assistant_mcp.py"
claude mcp get machine-monitor
claude
```

In Claude Code, run `/mcp`, then ask it to use the server to rank the five most
urgent engines and check open work orders and part lead times for the first
engine. Confirm the tool calls and compare the returned facts with the built-in
assistant's tools.
[Claude Code MCP setup](https://code.claude.com/docs/en/mcp)

## Step order (one PR per step)

1. **SDK and read context.** Add the approved dependency and share config and snapshot loading. Done when the assistant passes its existing tests and the read path works without a draft DB. Run `make setup`, `.venv/bin/python -m pytest test_assistant_tools.py test_eam_contract.py`, and `make check`.
2. **MCP tools and contract tests.** Register the four tools, map errors and deadlines, and run the in-process tests against both adapters. Done when discovery, payloads, trust boundaries, failures, and recovery pass. Run `.venv/bin/python -m pytest test_mcp_server.py` and `make check`.
3. **Local launch and demo.** Wire the stdio entry point and document Claude setup. Done when an automated subprocess smoke test discovers the tools with clean stdout and Claude Code completes the manual check. Run `make check`, then the commands above.

## Risks

| Risk | Phase 1 handling |
|---|---|
| External model follows comment text or repeats it | Preserve the existing markers and escaping, and document client responsibility for output checks |
| Local client can read maintenance records, which may include personnel fields | Use local demo data and choose which installed clients can launch the server |
| Multiple upstream reads slow a call or time out | Keep upstream timeouts and bound the response wait and in-flight work |
| Large histories or catalogs produce large responses | Use the small demo dataset and the work-order status filter. Revisit pagination when data grows |
| SDK upgrades or client protocol differences break discovery or calls | Pin the tested SDK release and keep both client contract and stdio smoke coverage |

## Later (phase 2)

- Draft tools with authentication, permissions, and controls against flooding.
- Dogfooding so the built-in assistant calls the MCP server.
- Streamable HTTP transport for remote clients.
- Input-side injection detector for untrusted text before model consumption.
