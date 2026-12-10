# AGENTS.md

## Project

This repository contains a modern Pokémon GO MCP server built with FastMCP and Pydantic.

The implementation design and architectural requirements are documented in:

```text
docs/IMPLEMENTATION_ANALYSIS.md
```

Before making architectural or significant implementation changes, read that document.

## Development principles

The server must remain:

- read-only;
- deterministic;
- strongly typed;
- simple;
- stateless except for the in-memory dataset snapshot;
- focused on structured MCP output.

Do not introduce:

- HTML scraping;
- OAuth or external identity-provider authentication (an optional static Bearer token is supported by explicit configuration);
- metrics;
- databases;
- Redis;
- embeddings;
- server-side AI;
- Markdown as the authoritative data representation.

The remote JSON datasets are the external data source.

Pydantic models and MCP schemas are the authoritative application contract.

## Source of truth

The intended data flow is:

```text
Remote JSON
→ upstream Pydantic validation
→ immutable in-memory snapshot
→ deterministic query/filter services
→ public MCP schemas
→ structuredContent
```

Do not introduce parallel text-based representations of the same data.

## MCP requirements

Prefer:

- FastMCP 4.x;
- current MCP specification supported by the installed FastMCP version;
- Streamable HTTP;
- typed tool return values;
- generated `outputSchema`;
- `structuredContent`;
- concise tool descriptions;
- few semantically distinct tools.

Do not return large formatted Markdown responses from MCP tools.

## Upstream schemas

Upstream Pydantic models should normally tolerate unknown additional fields:

```python
ConfigDict(extra="ignore")
```

They must still validate required fields and reject invalid core structures.

## Public MCP schemas

Public output models should be strict and stable.

Prefer:

```python
ConfigDict(extra="forbid")
```

where appropriate.

Do not expose upstream inconsistencies directly when a safe deterministic normalization exists.

## Cache and refresh

Normal MCP tool calls must not fetch remote GitHub data.

Use the in-memory validated snapshot.

Required behavior:

```text
fetch
→ validate complete candidate data
→ build candidate snapshot
→ atomically replace current snapshot
```

If a refresh fails, retain the Last Known Good snapshot.

Never replace valid cached data with incomplete or invalid data.

## Search

Search must be deterministic.

Prefer:

```text
exact case-insensitive
→ prefix
→ substring
```

Do not use AI or automatic fuzzy correction unless explicitly introduced by a future architectural decision.

## Event times

Respect upstream `is_local_time`.

Never assume UTC for timezone-naive local event timestamps.

Do not fabricate timezone information.

## Research rewards

Preserve reward semantics.

For example:

```json
{
  "type": "item",
  "name": "Rare Candy",
  "quantity": 3
}
```

must remain distinguishable from:

```json
{
  "type": "encounter",
  "name": "Phantump"
}
```

The current upstream also uses `type: "resource"` with `quantity` for rewards such as Mega Energy; preserve it as its own discriminated variant.

Never reduce structured rewards to ambiguous strings such as `×3`.

## Scope control

Avoid overengineering.

Do not add new architectural layers unless they solve a concrete problem.

Do not introduce a local Pokédex parser for Pokémon names, forms, gender, costumes, Shadow status, or Mega status.

Use upstream names as canonical strings unless a dedicated structured Pokédex source is introduced later.

## Testing

Tests must cover:

- upstream schema validation;
- public schema validation;
- cache refresh;
- Last Known Good behavior;
- pagination;
- search;
- raid tier normalization;
- egg pool normalization;
- research reward discriminated unions;
- event local-time behavior;
- MCP tool contracts.
- MCP prompt discovery and rendering contracts.

Normal unit tests must not depend on live GitHub access.

Use local fixtures.

Live upstream contract tests should be marked separately.

## Documentation maintenance

This file is a living project guide.

While developing, update `AGENTS.md` whenever any of the following changes:

- architecture;
- project structure;
- major dependencies;
- MCP version assumptions;
- FastMCP conventions;
- public tool inventory;
- source datasets;
- caching strategy;
- schema conventions;
- testing strategy;
- important implementation decisions;
- known limitations.

Do not allow `AGENTS.md` to become inconsistent with the implemented repository.

When a task changes project behavior or architecture, update the relevant section of `AGENTS.md` in the same change.

## Implementation analysis maintenance

`docs/IMPLEMENTATION_ANALYSIS.md` represents the original implementation plan.

Do not rewrite it continuously to mirror every code change.

Instead:

- preserve it as the architectural baseline;
- update it only when an architectural decision changes materially;
- document implementation-specific current state in `AGENTS.md`.

If implementation intentionally diverges from the analysis document, record the divergence and rationale in `AGENTS.md`.

## Current implementation status

Maintain this section during development.

### Completed

- Repository initialized.
- Technical design recorded in `docs/TECHNICAL_DESIGN.md`.
- FastMCP 4 Streamable HTTP server, health route, one catalog resource, and 14 structured tools.
- FastMCP 4 and MCP Python SDK 2.x are direct dependencies; the SDK supplies the subscriptions/listen handler used for catalog updates.
- Source registry/client, ETag and Last-Modified requests, full snapshot validation, atomic replacement, and Last Known Good refresh behavior.
- Upstream/public Pydantic schemas, deterministic normalization and search, and cross-source lookup.
- Local fixtures and unit/MCP schema contract tests.
- Docker image, CI workflow, README, and `skills/pokemon-go-data/SKILL.md`.
- Manual live validation against the original six raw JSON feeds.
- Tool names clarified across the server, tests, README, skill, and technical design.
- Rocket lineup search pagination and an MCP data status tool for snapshot availability and last successful refresh.
- Read-only/idempotent tool annotations and display titles, deterministic tool listing, source provenance and refresh state, a catalog resource, and deterministic event identifiers.
- MCP server metadata advertises package version `0.1.0`; successful complete refreshes publish catalog resource updates through MCP 2026-07-28 `subscriptions/listen`.
- User-selectable MCP prompt `Daily Report` guides clients to check freshness and report active events at tool execution time, preserving local-time uncertainty.
- Optional static Bearer authentication is enabled by `MCP_BEARER_TOKEN`; when unset, HTTP access remains unauthenticated. When set, it protects both `/mcp` and `/health`.

### In progress

- Initial live upstream compatibility remains subject to upstream schema changes; startup validation intentionally rejects an incompatible candidate.

### Pending

- None for the initial implementation.

## Implemented decisions and known upstream variants

- The package uses a `src/pokemon_go_mcp/` layout with focused `models.py`, `sources.py`, `config.py`, and `server.py` modules; public output models live beside upstream models for now to avoid excessive module fragmentation.
- The snapshot stores egg category labels alongside validated egg records because category is needed for deterministic pool normalization.
- The current LeekDuck events feed includes integer Unix epoch seconds as well as ISO timestamps. Integer epoch values normalize to UTC ISO strings; ISO strings, including timezone-naive local values, are preserved.
- Current research data includes `resource` rewards such as Mega Energy in addition to `item` and `encounter`. The public discriminated union preserves the resource type and quantity.
- Event status cannot be computed for `is_local_time=true` records because the server has no event-local timezone. Such events are excluded when a status filter is requested.
- Promo expiration values without explicit offsets remain unclassified and are included by the default promo-code listing.
- A successful 304 response reuses a previously accepted document. ETag/Last-Modified validators and documents are committed only after all enabled feeds validate, preventing invalid source data from poisoning the conditional cache.
- The promo-code feed planned in the implementation analysis is disabled because its upstream URL is unavailable. Startup and refresh validate the five enabled feeds, which are also the feeds reported by health, data status, and the catalog. `list_promo_codes` retains its MCP schema and returns an empty list while the feed is disabled.
- The server exposes the no-argument MCP prompt titled `Daily Report` (protocol name `daily_report`). It instructs the client to check `get_data_status`, fetch every page from `list_event_summaries(status="active")` at execution time, and avoid claims about events whose local-time status cannot be determined. Prompts provide user-selected instructions; they do not execute tools on the server. The optional `MCP_BEARER_TOKEN` setting enables fixed Bearer-token authentication on `/mcp` and `/health`; an unset variable disables authentication, while an explicitly empty value is rejected. This is an intentional addition to the original implementation analysis, which treated prompts as optional and prohibited authentication; the explicitly requested optional token is the sole authentication exception, with OAuth/identity-provider integration still out of scope. The public tool inventory is `get_data_status`, `list_raid_bosses`, `search_raid_bosses`, `list_egg_pool_summaries`, `search_egg_pokemon`, `list_event_summaries`, `search_event_summaries`, `get_event_details`, `list_research_tasks`, `search_research_tasks`, `list_rocket_trainer_lineups`, `search_rocket_lineups`, `list_promo_codes`, and `find_pokemon_availability`. Tools are annotated read-only and idempotent, and registration order is tested. Rocket lineup search supports standard `limit` and `offset` pagination. `get_data_status` reports per-source URLs and counts, snapshot age/staleness, and last refresh attempt/error without triggering network access. `pokemon-go://catalog` is an application-controlled JSON resource for compact source provenance and snapshot metadata; successful refreshes publish its URI to MCP 2026-07-28 subscribers using the SDK subscription bus. The server version advertised to MCP clients comes from `pokemon_go_mcp.__version__`. Event summaries expose deterministic IDs derived from source identity fields; detail lookup accepts this ID and retains title compatibility. MCP Tasks are intentionally not used for short local lookups. `docs/IMPLEMENTATION_ANALYSIS.md` retains the original planned names and scope as the architectural baseline; current implementation and extensions are documented in `docs/TECHNICAL_DESIGN.md`.

Update these lists as work progresses.

## Before completing a development task

Verify:

1. tests relevant to the change pass;
2. code formatting/linting passes;
3. MCP schemas remain structured and typed;
4. no unnecessary remote requests were introduced into tool execution;
5. `AGENTS.md` reflects architectural or implementation changes;
6. `docs/IMPLEMENTATION_ANALYSIS.md` is still accurate at the architectural level.
