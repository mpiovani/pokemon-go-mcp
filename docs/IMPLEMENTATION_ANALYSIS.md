# Implementation Analysis — New Pokémon GO MCP Server

## 1. Objective

Design and implement a new Pokémon GO MCP server that is modern, reliable, and easy to maintain.

The new server MUST NOT perform HTML scraping and MUST NOT reconstruct data semantics from text.

Instead, it must consume already-structured JSON datasets maintained by external repositories.

The MCP server should primarily act as:

```text
JSON data acquisition
→ validation
→ in-memory caching
→ minimal normalization
→ deterministic filtering
→ typed MCP tool exposure
→ structuredContent
```

The main goal is to eliminate the current architecture based on:

```text
structured data
→ Markdown/string formatting
→ LLM forced to reinterpret text
```

and replace it with:

```text
structured data
→ structured MCP contract
→ LLM selects only relevant fields
```

---

# 2. Data Sources

Use the following datasets.

## Eggs

```text
https://raw.githubusercontent.com/zhenga8533/leak-duck/data/egg_pool.json
```

## Events

```text
https://raw.githubusercontent.com/zhenga8533/leak-duck/data/events.json
```

## Raid Bosses

```text
https://raw.githubusercontent.com/zhenga8533/leak-duck/data/raid_bosses.json
```

## Research Tasks

```text
https://raw.githubusercontent.com/zhenga8533/leak-duck/data/research_tasks.json
```

## Team GO Rocket

```text
https://raw.githubusercontent.com/zhenga8533/leak-duck/data/rocket_lineups.json
```

## Promo Codes

Use the raw file directly:

```text
https://raw.githubusercontent.com/GhostTypes/pokemon-go-mcp/data/promo-codes.json
```

Do not use the HTML `github.com/.../blob/...` page.

---

# 3. Main Constraints

The implementation must follow these principles.

## Do Not Implement

Do not implement:

- HTML scraping;
- BeautifulSoup;
- Playwright;
- LeekDuck page parsing;
- authentication;
- user management;
- OAuth;
- API keys;
- Prometheus metrics;
- Grafana integration;
- application telemetry;
- persistent databases;
- Redis;
- message brokers.

The server should remain as much as possible:

```text
stateless
read-only
simple
deterministic
```

---

# 4. Technology Stack

Evaluate the following primary stack:

```text
Python 3.13+
FastMCP 4.x
Pydantic 2.x
httpx
pytest
ruff
Docker
```

Primary MCP transport:

```text
Streamable HTTP
```

Target compatibility:

```text
MCP specification 2026-07-28
```

Before implementation, verify against the current FastMCP 4 documentation:

- typed tool outputs;
- automatic `outputSchema` generation;
- `structuredContent` behavior;
- lifecycle/lifespan support;
- Streamable HTTP support;
- MCP error handling;
- skills/prompts support if used.

Do not assume FastMCP APIs based on older versions.

---

# 5. Architectural Philosophy

The new MCP should be a:

```text
data gateway MCP
```

and NOT a:

```text
Pokémon GO scraper
```

Desired architecture:

```text
GitHub raw JSON
       ↓
Source Client
       ↓
Upstream Pydantic Models
       ↓
Immutable Dataset Snapshot
       ↓
Query / Filtering Services
       ↓
Public MCP Schemas
       ↓
FastMCP Tools
       ↓
structuredContent
```

---

# 6. Separation Between Upstream and MCP API

Do not expose remote JSON files directly without validation.

Use two distinct layers.

## Upstream Models

These models should represent the external JSON structures as faithfully as possible.

Purpose:

- validate source datasets;
- tolerate compatible upstream evolution;
- prevent corrupted data from entering the cache.

Recommended configuration:

```python
model_config = ConfigDict(extra="ignore")
```

This allows upstream repositories to add fields without immediately breaking the server.

## Public MCP Schemas

These models represent the stable public contract exposed to LLM clients.

They should be stricter.

Recommended configuration:

```python
model_config = ConfigDict(extra="forbid")
```

The flow should therefore be:

```text
tolerant upstream schema
→ minimal mapping
→ strict MCP schema
```

---

# 7. Source Client

Create a centralized component responsible for downloading datasets.

Possible structure:

```text
sources/
├── client.py
├── registry.py
└── cache.py
```

## Source Registry

Source URLs must not be scattered throughout MCP tools.

Conceptual example:

```python
SOURCES = {
    "eggs": SourceConfig(...),
    "events": SourceConfig(...),
    "raids": SourceConfig(...),
    "research": SourceConfig(...),
    "rocket": SourceConfig(...),
    "promo_codes": SourceConfig(...),
}
```

`SourceConfig` may include:

```text
name
url
timeout
```

---

# 8. HTTP Fetching

Use `httpx.AsyncClient`.

Configure at least:

```text
connect timeout
read timeout
follow_redirects
user-agent
```

Avoid aggressive retries.

Suggested strategy:

```text
1 normal attempt
+
1 short retry for transient failures
```

Do not retry on:

```text
404
invalid JSON
invalid schema
```

---

# 9. HTTP Conditional Requests

Support:

```text
ETag
If-None-Match
```

and, if useful:

```text
Last-Modified
If-Modified-Since
```

Workflow:

```text
refresh
↓
GET with If-None-Match
↓
304
→ keep current dataset

200
→ validate new dataset
→ replace snapshot
```

This reduces unnecessary traffic and dependence on remote repositories.

---

# 10. Cache

MCP tools MUST NOT query GitHub on every invocation.

The server must keep validated datasets in memory.

Example:

```python
class DatasetSnapshot:
    eggs: EggDataset
    events: EventDataset
    raids: RaidDataset
    research: ResearchDataset
    rocket: RocketDataset
    promo_codes: PromoCodeDataset
```

Add technical metadata such as:

```text
created_at
source_fetched_at
```

only where actually needed.

---

# 11. Immutable Snapshot

Do not mutate live data structures in place while tools may be reading them.

Use this pattern:

```text
download candidate datasets
↓
validate completely
↓
build new_snapshot
↓
atomic reference swap
```

Conceptual example:

```python
current_snapshot = new_snapshot
```

The previous snapshot must remain valid until the new one has been fully constructed.

---

# 12. Last Known Good

Implement a mandatory:

```text
Last Known Good snapshot
```

If refresh fails because of:

```text
GitHub unavailable
invalid JSON
incompatible schema
timeout
```

DO NOT clear the cache.

Continue serving the last valid snapshot.

This is one of the main reliability requirements.

---

# 13. Refresh

The upstream repositories are periodically updated.

The server may use:

```text
refresh every 15-30 minutes
```

with Conditional GET support.

Expose the interval through an environment variable, for example:

```text
DATA_REFRESH_SECONDS=900
```

Suggested default:

```text
900
```

which is 15 minutes.

Refresh should be managed through the server lifecycle.

---

# 14. Startup

On startup:

```text
server start
↓
download datasets
↓
validate
↓
build initial snapshot
↓
start MCP server
```

Evaluate behavior when one or more datasets are unavailable at startup.

Preferred behavior for simplicity:

```text
startup succeeds only when all required datasets are valid
```

Partial snapshots should only be considered if explicitly modeled later.

---

# 15. Health Endpoint

Implement:

```text
GET /health
```

Minimal output:

```json
{
  "status": "healthy",
  "datasets": {
    "eggs": true,
    "events": true,
    "raids": true,
    "research": true,
    "rocket": true,
    "promo_codes": true
  }
}
```

Optionally include:

```json
{
  "last_refresh": "..."
}
```

No sensitive information is required.

Do not implement authentication.

---

# 16. Shared Models

Create common reusable models.

## CP Range

```python
class CpRange(BaseModel):
    min: int
    max: int
```

Constraints:

```text
min >= 0
max >= min
```

---

# 17. Raid Models

Current upstream dataset example:

```json
{
  "name": "Shadow Machop",
  "shiny_available": true,
  "asset_url": "...",
  "tier": 1,
  "cp_range": {
    "min": 638,
    "max": 730
  },
  "boosted_cp_range": {
    "min": 798,
    "max": 913
  },
  "types": [
    "Fighting"
  ]
}
```

Note that `tier` may be numeric or a string such as:

```text
Mega Raids
```

Normalize only this known inconsistency.

Possible public enum:

```python
class RaidTier(StrEnum):
    ONE = "1"
    THREE = "3"
    FIVE = "5"
    MEGA = "mega"
```

Public output model:

```python
class RaidBoss(BaseModel):
    name: str
    tier: RaidTier
    types: list[str]
    cp_range: CpRange | None
    boosted_cp_range: CpRange | None
    shiny_available: bool
    asset_url: str | None
```

Do not derive Pokémon information that is absent upstream.

---

# 18. Egg Models

The dataset uses categories such as:

```text
1 km Eggs
5 km Eggs
5 km Eggs (Adventure Sync Rewards)
7 km Eggs (From Friend Gifts)
7 km Eggs (From Route Gift)
10 km Eggs
10 km Eggs (Adventure Sync Rewards)
12 km Eggs
```

Separate:

```text
hatch_distance_km
pool_type
```

Possible enum:

```python
class EggPoolType(StrEnum):
    STANDARD = "standard"
    ADVENTURE_SYNC = "adventure_sync"
    FRIEND_GIFT = "friend_gift"
    ROUTE_GIFT = "route_gift"
    STRANGE = "strange"
```

Model:

```python
class EggPokemon(BaseModel):
    name: str
    hatch_distance_km: int
    pool_type: EggPoolType
    rarity_tier: int | None
    shiny_available: bool
    asset_url: str | None
```

Category normalization must be deterministic.

---

# 19. Research Models

This dataset requires particular care.

Example item reward:

```json
{
  "type": "item",
  "name": "Rare Candy",
  "quantity": 3,
  "asset_url": "..."
}
```

Example encounter reward:

```json
{
  "type": "encounter",
  "name": "Phantump",
  "shiny_available": false,
  "cp_range": null,
  "asset_url": "..."
}
```

Use a discriminated union.

```python
class ItemReward(BaseModel):
    type: Literal["item"]
    name: str
    quantity: int
    asset_url: str | None


class EncounterReward(BaseModel):
    type: Literal["encounter"]
    name: str
    shiny_available: bool
    cp_range: CpRange | None
    asset_url: str | None
```

Then:

```python
ResearchReward = Annotated[
    ItemReward | EncounterReward,
    Field(discriminator="type")
]
```

Task:

```python
class ResearchTask(BaseModel):
    category: str
    task: str
    rewards: list[ResearchReward]
```

Never degrade:

```json
{
  "name": "Rare Candy",
  "quantity": 3
}
```

into:

```text
×3
```

---

# 20. Rocket Models

Current input:

```json
{
  "slot": 1,
  "pokemons": [
    {
      "name": "Axew",
      "shiny_available": true,
      "asset_url": "..."
    }
  ],
  "is_encounter": true
}
```

Recommended public output:

```python
class RocketPokemon(BaseModel):
    name: str
    shiny_available: bool
    asset_url: str | None


class RocketSlot(BaseModel):
    slot: int
    pokemon: list[RocketPokemon]
    encounter_possible: bool


class RocketTrainer(BaseModel):
    trainer: str
    slots: list[RocketSlot]
```

Normalize:

```text
pokemons → pokemon
is_encounter → encounter_possible
```

only to improve public API semantics.

Do not parse strings such as:

```text
Fire-type Female Grunt
```

into:

```text
type
gender
role
```

in the initial implementation.

---

# 21. Event Models

Events are the most heterogeneous dataset.

Do not attempt to immediately create strongly typed models for every possible field inside:

```json
"details": {}
```

Use two levels.

## Event Summary

```python
class EventSummary(BaseModel):
    title: str
    category: str
    start_time: str
    end_time: str
    is_local_time: bool
    description: str | None
    article_url: str | None
    banner_url: str | None
```

## Event Detail

```python
class EventDetail(EventSummary):
    details: dict[str, Any]
```

This allows:

```text
list_events
```

to remain compact.

Only:

```text
get_event
```

should return the full `details`.

---

# 22. Event Status

Compute deterministically:

```python
class EventStatus(StrEnum):
    ACTIVE = "active"
    UPCOMING = "upcoming"
    ENDED = "ended"
```

Always respect:

```text
is_local_time
```

For local timezone-naive timestamps such as:

```text
2026-10-02T10:00:00
```

DO NOT assume UTC.

Do not fabricate timezone information.

---

# 23. Promo Codes

Model:

```python
class PromoReward(BaseModel):
    name: str
    type: str
    url: str | None


class PromoCode(BaseModel):
    code: str
    title: str
    description: str
    redemption_url: str
    rewards: list[PromoReward]
    expiration: str | None
```

`expiration` values may use different formats.

Examples:

```text
2026-09-30 23:59:00
```

or:

```text
2026-09-30 23:59:59 -0700
```

Do not force every value into UTC.

At minimum, preserve the original upstream value.

---

# 24. Tool Design

Significantly reduce the number of tools compared with the previous server.

Avoid separate tools for every possible filter.

Recommended initial tool set:

```text
list_raids
search_raids

list_egg_pools
search_eggs

list_events
search_events
get_event

list_research
search_research

list_rocket_lineups
search_rocket

list_promo_codes

find_pokemon
```

Total:

```text
13 tools
```

---

# 25. `list_raids`

Input:

```python
tier: RaidTier | None = None
shiny_only: bool = False
limit: int = 25
offset: int = 0
```

Output:

```python
class RaidListResult(BaseModel):
    items: list[RaidBoss]
    total: int
    offset: int
    limit: int
    has_more: bool
```

---

# 26. `search_raids`

Input:

```python
pokemon: str | None = None
tier: RaidTier | None = None
types: list[str] | None = None
shiny_only: bool = False
limit: int = 25
offset: int = 0
```

Use case-insensitive matching.

Do not use an LLM or AI fuzzy matching.

---

# 27. `list_egg_pools`

Return the available egg pool categories.

Possible output:

```python
class EggPoolSummary(BaseModel):
    hatch_distance_km: int
    pool_type: EggPoolType
    pokemon_count: int
```

---

# 28. `search_eggs`

Input:

```python
pokemon: str | None = None
hatch_distance_km: int | None = None
pool_type: EggPoolType | None = None
shiny_only: bool = False
max_rarity_tier: int | None = None
limit: int = 25
offset: int = 0
```

---

# 29. `list_events`

Return only `EventSummary`.

Input:

```python
status: EventStatus | None = None
category: str | None = None
limit: int = 25
offset: int = 0
```

Do not include `details`.

---

# 30. `search_events`

Input:

```python
query: str | None = None
status: EventStatus | None = None
category: str | None = None
limit: int = 25
offset: int = 0
```

Search at least:

```text
title
description
```

Searching selected fields inside `details` is optional if it remains simple and deterministic.

---

# 31. `get_event`

Input:

```python
title: str
```

or a stable identifier if one is introduced later.

Return:

```text
EventDetail
```

including `details`.

If multiple events share the same title, return an error or candidate list.

---

# 32. `list_research`

Input:

```python
category: str | None = None
limit: int = 25
offset: int = 0
```

Return fully structured reward objects.

---

# 33. `search_research`

Input:

```python
task_query: str | None = None
reward_name: str | None = None
reward_type: Literal["item", "encounter"] | None = None
shiny_only: bool = False
category: str | None = None
limit: int = 25
offset: int = 0
```

---

# 34. `list_rocket_lineups`

Input:

```python
trainer: str | None = None
limit: int = 25
offset: int = 0
```

Return trainer and slot information.

---

# 35. `search_rocket`

Input:

```python
pokemon: str | None = None
trainer: str | None = None
encounter_only: bool = False
shiny_only: bool = False
```

---

# 36. `list_promo_codes`

Input:

```python
include_expired: bool = False
```

Do not calculate `expired` if the expiration timestamp cannot be interpreted safely.

If the timestamp is timezone-aware:

```text
it may be evaluated deterministically
```

If it is timezone-naive:

```text
do not invent a timezone
```

---

# 37. `find_pokemon`

This should be the primary cross-source tool.

Input:

```python
pokemon: str
```

Output:

```python
class PokemonAvailability(BaseModel):
    pokemon: str
    raids: list[RaidBoss]
    eggs: list[EggPokemon]
    research: list[ResearchTask]
    events: list[EventSummary]
    rocket: list[RocketTrainer]
```

The tool must query only the local in-memory snapshot.

No HTTP calls during tool execution.

---

# 38. Search and Matching

Implement minimal normalization:

```text
strip
casefold
Unicode normalization
```

Recommended order:

```text
exact case-insensitive
→ prefix
→ substring
```

Do not implement automatic fuzzy correction in the first version.

For example:

```text
Axwe
```

should not necessarily become:

```text
Axew
```

The server should prefer precision over assumptions.

---

# 39. Structured Output

All tools must return Pydantic models or typed structures.

Avoid:

```python
async def tool(...) -> str:
```

Prefer:

```python
async def tool(...) -> RaidListResult:
```

Target MCP behavior:

```text
outputSchema
+
structuredContent
```

Structured data must remain the source of truth.

---

# 40. Text Content

Do not generate large Markdown blocks inside `content`.

If FastMCP requires or produces a textual representation, keep it minimal.

Example:

```text
Found 4 matching raid bosses.
```

NOT:

```text
# Current Raids

**Xurkitree**
CP ...
...
```

The LLM should operate on structured data.

---

# 41. Tool Descriptions

Descriptions must guide tool selection.

Each tool description should explain:

```text
when to use it
what it returns
when not to use it
```

Example:

```text
Search the currently available Pokémon GO raid bosses.

Use this tool when the user asks whether a Pokémon is currently in raids,
or wants raid bosses filtered by tier, type or shiny availability.

Returns structured current raid data.

Do not use for historical raid rotations.
```

Do not put verbose presentation instructions inside tool descriptions.

---

# 42. Skill

Plan for a skill:

```text
skills/pokemon-go-data/SKILL.md
```

Purpose:

- explain how LLMs should use the available tools;
- establish that `structuredContent` is authoritative;
- avoid unnecessarily verbose output;
- handle local event times correctly;
- define behavior for missing data.

Conceptual example:

```markdown
Use Pokémon GO MCP structured output as authoritative.

Prefer `find_pokemon` when the user asks where a Pokémon can currently be obtained.

Only present fields relevant to the request.

Do not present asset URLs or internal metadata unless explicitly requested.

Never infer missing values.

Respect `is_local_time` for event timestamps.

When multiple acquisition methods exist, group the answer by source.
```

Keep the skill small.

Do not use the skill to compensate for ambiguous MCP schemas.

---

# 43. MCP Prompts

MCP prompts are not required in the first implementation.

They may later be evaluated for optional workflows such as:

```text
weekly_overview
shiny_hunting
current_events_summary
```

Normal tools must work correctly without MCP prompts.

---

# 44. Resources

Resources are not required in the first version.

Potential future read-only resources:

```text
pokemon-go://raids
pokemon-go://events
pokemon-go://research
```

Do not implement them unless there is a concrete benefit.

---

# 45. Pagination

All potentially large tools should use:

```python
limit: int = Field(default=25, ge=1, le=100)
offset: int = Field(default=0, ge=0)
```

Standard output:

```python
class PageInfo(BaseModel):
    total: int
    offset: int
    limit: int
    has_more: bool
```

Prefer a consistent pagination pattern across all tools.

---

# 46. Metadata

Evaluate a small root-level metadata block:

```python
class DataMeta(BaseModel):
    fetched_at: datetime
```

Possible output:

```json
{
  "meta": {
    "fetched_at": "2026-09-27T19:00:00Z"
  },
  "items": []
}
```

Do not add unnecessary metadata.

Do not attach repeated metadata to every individual item.

---

# 47. Error Handling

Clearly distinguish the following cases.

## Valid Empty Result

```json
{
  "items": [],
  "total": 0
}
```

This is NOT an error.

## Invalid Input

Use Pydantic/MCP schema validation.

## Dataset Unavailable

Return an MCP error.

## Remote Refresh Failed

If a Last Known Good snapshot exists:

```text
continue serving normally
```

## Invalid Upstream Schema

Reject the new dataset and keep the previous valid version.

---

# 48. Schema Drift

Perform full validation on every refresh.

Pattern:

```text
download
↓
JSON parse
↓
Pydantic validate
↓
success
    → candidate snapshot

failure
    → reject
    → keep Last Known Good
```

Upstream models:

```text
extra = ignore
```

Important required fields:

```text
required
```

---

# 49. Test Strategy

## Unit Tests

Test at least:

```text
raid tier normalization
egg pool normalization
research discriminated unions
Rocket mapping
event status
pagination
search
```

---

# 50. Fixtures

Normal tests must not depend on GitHub availability.

Store minimal local fixtures:

```text
tests/fixtures/
├── eggs.json
├── events.json
├── raids.json
├── research.json
├── rocket.json
└── promo_codes.json
```

---

# 51. Live Contract Tests

Separately create optional tests that download the real upstream datasets and verify compatibility with the upstream models.

They should be manually runnable or CI-driven.

Example:

```text
pytest -m live
```

---

# 52. MCP Contract Tests

Verify that `tools/list` exposes for every tool:

```text
name
description
inputSchema
outputSchema
```

Also verify that actual runtime output conforms to the declared schema.

---

# 53. Semantic Regression Tests

Add specific regression cases.

## Research Item

Input:

```json
{
  "type": "item",
  "name": "Rare Candy",
  "quantity": 3
}
```

Output must preserve:

```text
Rare Candy
3
item
```

## Encounter

Input:

```json
{
  "type": "encounter",
  "name": "Phantump",
  "shiny_available": true
}
```

It must not become an item reward.

## Raid

```text
Mega Raids
```

must deterministically normalize to:

```text
mega
```

## Event Timezone

With:

```json
"is_local_time": true
```

the implementation must not append `Z`.

---

# 54. Code Quality

Configure at least:

```text
ruff
pytest
mypy or pyright optionally
```

Prefer complete type hints.

Avoid:

```python
dict[str, Any]
```

when a stable schema exists.

Allow it mainly for:

```text
EventDetail.details
```

where upstream data is genuinely heterogeneous.

---

# 55. Logging

Implement normal application logging only.

Examples:

```text
INFO dataset refresh succeeded: raids
WARNING dataset refresh failed: events; using previous snapshot
ERROR initial dataset load failed
```

Do not implement metrics.

Do not log entire datasets.

---

# 56. Docker

Create a minimal image.

Suggested base:

```text
python:3.13-slim
```

Run the process as a non-root user.

Expose only the MCP port.

Primary environment variables:

```text
MCP_HOST
MCP_PORT
DATA_REFRESH_SECONDS
LOG_LEVEL
```

No authentication-related configuration is required.

---

# 57. Proposed Repository Structure

```text
pokemon-go-mcp/
│
├── src/
│   └── pokemon_go_mcp/
│       │
│       ├── server.py
│       ├── config.py
│       │
│       ├── sources/
│       │   ├── client.py
│       │   ├── registry.py
│       │   ├── cache.py
│       │   └── refresh.py
│       │
│       ├── upstream/
│       │   ├── common.py
│       │   ├── eggs.py
│       │   ├── events.py
│       │   ├── raids.py
│       │   ├── research.py
│       │   ├── rocket.py
│       │   └── promo_codes.py
│       │
│       ├── schemas/
│       │   ├── common.py
│       │   ├── eggs.py
│       │   ├── events.py
│       │   ├── raids.py
│       │   ├── research.py
│       │   ├── rocket.py
│       │   └── promo_codes.py
│       │
│       ├── services/
│       │   ├── pagination.py
│       │   ├── search.py
│       │   ├── events.py
│       │   └── availability.py
│       │
│       └── tools/
│           ├── raids.py
│           ├── eggs.py
│           ├── events.py
│           ├── research.py
│           ├── rocket.py
│           ├── promo_codes.py
│           └── pokemon.py
│
├── skills/
│   └── pokemon-go-data/
│       └── SKILL.md
│
├── tests/
│   ├── fixtures/
│   ├── test_sources.py
│   ├── test_cache.py
│   ├── test_raids.py
│   ├── test_eggs.py
│   ├── test_events.py
│   ├── test_research.py
│   ├── test_rocket.py
│   ├── test_promo_codes.py
│   └── test_find_pokemon.py
│
├── Dockerfile
├── pyproject.toml
├── README.md
└── .github/
    └── workflows/
```

This structure may be simplified if some modules prove unnecessary.

Avoid overengineering.

---

# 58. Do Not Introduce a Local Pokédex Parser

Do not attempt to transform:

```text
Galarian Weezing
Shadow Thundurus (Incarnate)
Indeedee (Male)
Batik Shirt Pikachu
Mega Malamar
```

into derived fields such as:

```text
species
form
gender
costume
shadow
mega
```

by parsing names.

Use the upstream name as the canonical string.

A structured Pokédex may be introduced later only as a separate authoritative source.

---

# 59. Avoid Duplicate Data Representations

Do not maintain all of the following at once:

```text
raw dataset
normalized dataset
display dataset
Markdown dataset
```

Prefer:

```text
validated upstream model
→ public MCP model on demand
```

The snapshot may directly store validated upstream models.

Conversion to public schemas should remain simple.

---

# 60. Avoid Complex Presenters

Do not initially implement:

```text
presenters/
formatters/
Markdown rendering
```

The server should provide data.

Final presentation belongs to the client/LLM.

If a textual representation is added in the future, it must always be derived from the structured model.

---

# 61. Phase 1 — Skeleton

Implement:

```text
FastMCP server
config
SourceRegistry
SourceClient
health endpoint
Docker
```

No complex MCP tools yet.

---

# 62. Phase 2 — Cache

Implement:

```text
initial load
refresh loop
ETag
validation
immutable snapshot
Last Known Good
```

Test failure scenarios.

---

# 63. Phase 3 — Raids Pilot

Implement first:

```text
list_raids
search_raids
```

Goal:

validate the full end-to-end flow:

```text
GitHub JSON
→ Pydantic
→ cache
→ FastMCP
→ outputSchema
→ structuredContent
→ ChatGPT
```

Do not proceed to all remaining datasets until this flow is correct.

---

# 64. Phase 4 — Research

Implement:

```text
list_research
search_research
```

Primary goal:

validate discriminated unions correctly.

---

# 65. Phase 5 — Eggs and Rocket

Implement:

```text
list_egg_pools
search_eggs

list_rocket_lineups
search_rocket
```

---

# 66. Phase 6 — Events

Implement:

```text
list_events
search_events
get_event
```

Pay particular attention to:

```text
local time
heterogeneous details
payload size
```

---

# 67. Phase 7 — Promo Codes

Implement:

```text
list_promo_codes
```

Do not assume timezones for expiration values without offsets.

---

# 68. Phase 8 — Cross-Source Search

Implement:

```text
find_pokemon
```

This tool must deterministically combine:

```text
raids
eggs
research
events
rocket
```

without remote HTTP requests.

---

# 69. Phase 9 — Skill

Create:

```text
skills/pokemon-go-data/SKILL.md
```

Validate behavior with ChatGPT.

---

# 70. Phase 10 — Cleanup

Remove unnecessary:

```text
duplication
redundant tools
formatters
unused helpers
avoidable Any usage
```

---

# 71. Required Codex Design Deliverable

Before implementing code, produce a short technical design report containing:

1. proposed repository structure;
2. upstream models;
3. public MCP models;
4. final tool inventory;
5. tool parameter schemas;
6. cache strategy;
7. Last Known Good strategy;
8. schema drift handling;
9. date/time strategy;
10. pagination strategy;
11. search strategy;
12. dependencies;
13. files to create;
14. risks;
15. open decisions.

For every significant design decision, use:

```text
Problem
Decision
Rationale
Alternatives considered
```

---

# 72. Decisions That Must Not Be Changed Without Rationale

Assume the following as requirements:

```text
no scraping
no authentication
no metrics
no database
no Redis
no embeddings
no server-side AI
no fuzzy AI matching
no Markdown as source of truth
structured output required
modern FastMCP
Pydantic
Streamable HTTP
in-memory cache
Last Known Good
GitHub JSON as data source
```

---

# 73. Final Quality Criteria

The project is considered successful when the following are true.

## Precision

The LLM does not need to reconstruct fields from strings.

## Reliability

Temporary GitHub unavailability does not interrupt the service when a valid snapshot already exists.

## Robustness

An incompatible upstream change cannot replace the previous valid dataset.

## Efficiency

Normal MCP tool calls do not perform remote HTTP requests.

## Token Efficiency

Tools return only relevant data and support pagination/filtering.

## Simplicity

No unnecessary infrastructure is introduced.

## Maintainability

Upstream source models and the public MCP contract are clearly separated.

## LLM Friendliness

Few tools, clear names, discriminating descriptions, and strongly typed outputs.

---

# 74. Final Target Architecture

The final architecture should resemble:

```text
                ┌──────────────────────┐
                │ GitHub JSON datasets │
                └──────────┬───────────┘
                           │
                           ▼
                ┌──────────────────────┐
                │ Async Source Client  │
                │ ETag / timeout       │
                └──────────┬───────────┘
                           │
                           ▼
                ┌──────────────────────┐
                │ Upstream Pydantic    │
                │ Validation           │
                └──────────┬───────────┘
                           │
                           ▼
                ┌──────────────────────┐
                │ Immutable Snapshot   │
                │ Last Known Good      │
                └──────────┬───────────┘
                           │
              ┌────────────┼─────────────┐
              │            │             │
              ▼            ▼             ▼
            Raids        Events      Research...
              │            │             │
              └────────────┼─────────────┘
                           │
                           ▼
                ┌──────────────────────┐
                │ MCP Public Schemas   │
                │ outputSchema         │
                └──────────┬───────────┘
                           │
                           ▼
                ┌──────────────────────┐
                │ structuredContent    │
                └──────────┬───────────┘
                           │
                           ▼
                     ChatGPT / LLM
                           │
                           ▼
                ┌──────────────────────┐
                │ Pokémon GO Skill     │
                └──────────────────────┘
```

The server must not try to be intelligent.

It should be:

```text
precise
typed
predictable
fast
easy to update
resilient to upstream failures
```

Intelligence belongs in the LLM client.

The MCP server must provide a reliable, deterministic, and unambiguous data contract.