# Technical Design — Pokémon GO MCP

## Decisions

### Repository and module structure

**Problem:** the repository is empty and needs a maintainable implementation without needless layers. **Decision:** use a `src/pokemon_go_mcp/` package with `config.py`, `models.py` (upstream and public schemas), `sources.py` (source registry/client/cache), and `server.py` (query helpers and tool registration); keep local fixtures/tests, Docker, a concise README, and the Pokémon GO skill. **Rationale:** preserves the important boundaries without splitting related schemas and simple query functions across excessive modules. **Alternatives considered:** one monolithic server module and a larger per-dataset service hierarchy.

### Upstream and public models

**Problem:** raw feeds drift and contain inconsistent representations. **Decision:** tolerant Pydantic upstream models (`extra="ignore"`) validate required core structures; strict public output models (`extra="forbid"`) normalize only raid tier, egg category, and Rocket field names. Event `details` remains `dict[str, Any]`; research rewards are a discriminated union of `item`, `encounter`, and the observed upstream `resource` variant. **Rationale:** reject malformed core data without binding the stable MCP API to every source detail, while preserving Mega Energy quantities. **Alternatives considered:** direct raw JSON exposure, treating resources as items, and a universal schema for event details.

### Tool inventory and inputs

**Problem:** clients need a compact, discoverable surface and consistent control over result size. **Decision:** expose 14 tools: `get_data_status()`, `list_raid_bosses(tier?, shiny_only=false, limit=25, offset=0)`, `search_raid_bosses(pokemon?, tier?, types?, shiny_only=false, limit=25, offset=0)`, `list_egg_pool_summaries()`, `search_egg_pokemon(pokemon?, hatch_distance_km?, pool_type?, shiny_only=false, max_rarity_tier?, limit=25, offset=0)`, `list_event_summaries(status?, category?, limit=25, offset=0)`, `search_event_summaries(query?, status?, category?, limit=25, offset=0)`, `get_event_details(event_id?, title?)`, `list_research_tasks(category?, limit=25, offset=0)`, `search_research_tasks(task_query?, reward_name?, reward_type?, shiny_only=false, category?, limit=25, offset=0)`, `list_rocket_trainer_lineups(trainer?, limit=25, offset=0)`, `search_rocket_lineups(pokemon?, trainer?, encounter_only=false, shiny_only=false, limit=25, offset=0)`, `list_promo_codes(include_expired=false)`, and `find_pokemon_availability(pokemon)`. Search and list tools declare read-only/idempotent MCP annotations and have human-readable titles; `tools/list` order is covered by contract tests. **Rationale:** explicit names, structured status and pagination support predictable tool selection and bounded results. `get_data_status` reports source URLs, counts, snapshot age, staleness, and the last refresh attempt/error without fetching upstream data. `get_event_details` prefers the deterministic `event_id`, while retaining title lookup for compatibility. The `pokemon-go://catalog` Resource gives clients an application-controlled compact view of source provenance and snapshot metadata. **Alternatives considered:** a separate status endpoint only, unbounded Rocket search results, and asynchronous Tasks for these short local queries.

### Daily Report prompt

**Problem:** users need a repeatable, client-side workflow for a current event briefing. **Decision:** expose a no-argument MCP prompt with protocol name `daily_report` and title `Daily Report`. The prompt instructs the client to check `get_data_status`, then retrieve every page from `list_event_summaries(status="active")` when it executes. It explains stale snapshots and the inability to classify local-time events. **Rationale:** MCP prompts are user-selected templates; they guide the model but do not invoke tools on the server. **Alternatives considered:** a server-side report tool (which would duplicate query logic) and a prompt with a timestamp argument (which would make the timestamp stale before tool execution).

### Acquisition, cache, drift, and Last Known Good

**Problem:** normal tool calls must be local and bad refreshes must not erase good data. **Decision:** a centralized async `httpx` client downloads the five enabled feeds at startup and periodically. Requests use timeouts, user agent, redirects, conditional ETag/Last-Modified headers, and one transient retry. Validate a complete candidate before swapping an immutable snapshot reference. A 304 retains that dataset. Startup fails unless all enabled feeds load. Later failures are logged and retain the prior complete snapshot. The promo-code feed is disabled because its upstream URL is unavailable, so its tool returns an empty result. **Rationale:** atomic whole-snapshot refresh is simple and prevents mixed generations. **Alternatives considered:** partial snapshots and per-tool HTTP fetching.

### Time and events

**Problem:** event and promo timestamps may be local and heterogeneous, and current event feeds use both ISO strings and Unix epoch seconds. **Decision:** preserve ISO timestamps; normalize numeric Unix epoch seconds to UTC ISO strings because the representation is intrinsically UTC. Compare timezone-aware event times in UTC; compare timezone-naive event timestamps only when `is_local_time` is false, treating them as UTC per the source contract; local-time events have unknown status and are not filtered by status. Interpret promo expiration only when it includes an explicit offset; preserve all values. **Rationale:** never invent a timezone for local/naive values. **Alternatives considered:** attaching server timezone or assuming all values are UTC.

### Pagination and matching

**Problem:** callers need bounded results and repeatable search. **Decision:** constrain `limit` to 1–100 and `offset` to nonnegative values; return total, requested offset/limit, and `has_more`. Normalize search strings with strip, Unicode NFKC, and casefold; order matching exact, prefix, then substring without fuzzy correction. **Rationale:** predictable bounded output and stable matching. **Alternatives considered:** unbounded results and fuzzy/AI matching.

### Dependencies and runtime

**Problem:** use current supported MCP behavior with minimal infrastructure. **Decision:** Python 3.13+, FastMCP constrained to 4.x, MCP Python SDK constrained to 2.x, Pydantic 2.x, httpx, pytest, and Ruff; Streamable HTTP with generated typed schemas/output. The advertised MCP server version comes from the package's `__version__`. The FastMCP 4.0.10 low-level server registers the MCP 2026-07-28 `subscriptions/listen` handler backed by the SDK's in-memory subscription bus; a catalog update event is published only after the complete snapshot refresh succeeds. Older protocol revisions continue serving tools/resources without the modern listen stream. **Rationale:** expose release identity and notify opted-in clients without adding a broker or remote state. **Alternatives considered:** an unaudited notification workaround, a persistent message broker, and legacy HTTP+SSE subscriptions.

### Optional HTTP authentication

**Problem:** deployments may need to restrict access without making local/default use require credentials. **Decision:** if `MCP_BEARER_TOKEN` is set, FastMCP validates a single static Bearer token using constant-time comparison on `/mcp`, and `/health` applies the same check; if unset, authentication is disabled. Empty configured values are rejected. **Rationale:** this provides an optional deployment gate without an identity provider or another dependency. **Alternatives considered:** always-on authentication and OAuth integration.

### Files and risks

**Problem:** implementation needs reviewable coverage and deployment. **Decision:** create package modules, fixtures/tests, Dockerfile, pyproject, CI workflow, README, skill, and keep the implementation analysis as baseline. **Rationale:** these are the minimum artifacts for install, run, and offline verification. **Risks:** upstream schemas can change; local-time event status cannot be safely determined without a timezone; FastMCP v4 APIs are recent and are pinned within the major version. **Open decisions:** none blocking; actual upstream changes are handled through validation and Last Known Good.
