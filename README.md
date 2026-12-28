# Pokémon GO Data MCP

A read-only MCP server that validates structured Pokémon GO JSON feeds and exposes them through typed, paginated tools. It uses an in-memory Last Known Good snapshot; normal tool calls make no network requests.

## Run

Requires Python 3.13 or newer.

```sh
uv sync
uv run pokemon-go-mcp
```

The server advertises its package release version to MCP clients. It uses FastAPI with native FastMCP integration and stateless Streamable HTTP on `http://localhost:8000/mcp`; `GET /health` and the `get_data_status` MCP tool report snapshot availability and refresh state. `get_data_status` includes each source URL, record count, snapshot age, stale status, and the last refresh failure type. The `pokemon-go://catalog` MCP resource exposes a compact source catalog; clients using MCP 2026-07-28 can subscribe to updates, which are sent after a successful refresh. These reads use the in-memory snapshot and do not trigger a fetch. Set `MCP_HOST`, `MCP_PORT`, `DATA_REFRESH_SECONDS` (minimum 30), `LOG_LEVEL`, and optionally `MCP_BEARER_TOKEN`. When `MCP_BEARER_TOKEN` is set, requests to the HTTP server must include `Authorization: Bearer <token>`; when absent, authentication is disabled. For reverse proxies, configure `FASTAPI_PUBLIC_URL` with the public HTTPS URL and, if needed, `FASTMCP_HTTP_ALLOWED_HOSTS` with the allowed hostnames as a JSON list. OpenAPI and Swagger are disabled by default to avoid exposing additional public routes. Startup requires the five enabled upstream datasets to validate.

The promo-code feed is disabled because its upstream URL is unavailable. The `list_promo_codes` tool returns an empty result while the feed is disabled.

Tools expose strict Pydantic output models and generated MCP output schemas. Use `find_pokemon_availability` for cross-source lookups. Timestamps marked local stay local and have no safely inferable event status.

The user-selectable `Daily Report` MCP prompt guides clients to check snapshot freshness and report events with an active status at tool execution time. It handles local-time events as unclassifiable.

## Development

```sh
uv sync --extra dev
uv run pytest
uv run ruff check src tests
uv run ruff format --check src tests
```

See [the technical design](docs/TECHNICAL_DESIGN.md) and [the architecture baseline](docs/IMPLEMENTATION_ANALYSIS.md).
