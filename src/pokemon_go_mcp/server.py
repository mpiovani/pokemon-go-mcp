from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import logging
import unicodedata
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Any, Literal

import uvicorn
from fastapi import FastAPI
from fastmcp import FastMCP
from fastmcp.server.auth import AccessToken, TokenVerifier
from pydantic import Field
from starlette.requests import Request
from starlette.responses import JSONResponse

from pokemon_go_mcp import __version__
from pokemon_go_mcp.config import Settings
from pokemon_go_mcp.models import (
    CpRange,
    DataCatalog,
    DatasetInfo,
    DataStatus,
    EggPokemon,
    EggPoolSummary,
    EggPoolType,
    EggSearchResult,
    EncounterRewardOut,
    EventDetail,
    EventListResult,
    EventStatus,
    EventSummary,
    ItemRewardOut,
    PokemonAvailability,
    PromoCode,
    PromoCodeListResult,
    RaidBoss,
    RaidListResult,
    RaidTier,
    ResearchListResult,
    ResearchTask,
    ResourceRewardOut,
    RocketListResult,
    RocketTrainer,
    aware_datetime,
    event_status,
    normalize_egg_category,
    normalize_tier,
    page,
)
from pokemon_go_mcp.sources import SOURCES, Snapshot, SnapshotStore, SourceClient

logger = logging.getLogger(__name__)
_TOOL_ANNOTATIONS = {
    "readOnlyHint": True,
    "destructiveHint": False,
    "idempotentHint": True,
    "openWorldHint": True,
}
CATALOG_RESOURCE_URI = "pokemon-go://catalog"


class _BearerTokenVerifier(TokenVerifier):
    """Validate a single configured bearer token without storing token metadata."""

    def __init__(self, token: str) -> None:
        super().__init__()
        self._token = token

    async def verify_token(self, token: str) -> AccessToken | None:
        if not hmac.compare_digest(token, self._token):
            return None
        return AccessToken(token=token, client_id="pokemon-go-mcp", scopes=[])


async def _refresh_and_publish_catalog(
    store: SnapshotStore, source_client: SourceClient, mcp: FastMCP
) -> bool:
    refreshed = await store.refresh(source_client)
    if refreshed:
        await mcp.notify_resource_updated(CATALOG_RESOURCE_URI)
    return refreshed


def _norm(value: str) -> str:
    return unicodedata.normalize("NFKC", value).strip().casefold()


def _valid_bearer_header(authorization: str, expected_token: str) -> bool:
    scheme, separator, token = authorization.partition(" ")
    return bool(
        separator and scheme.casefold() == "bearer" and hmac.compare_digest(token, expected_token)
    )


def _ranked(items: list[Any], query: str | None, fields: Any) -> list[Any]:
    if not query or not query.strip():
        return items
    needle = _norm(query)
    tiers: list[list[Any]] = [[], [], []]
    for item in items:
        values = fields(item)
        normalized = [_norm(value) for value in values if value]
        if needle in normalized:
            tiers[0].append(item)
        elif any(value.startswith(needle) for value in normalized):
            tiers[1].append(item)
        elif any(needle in value for value in normalized):
            tiers[2].append(item)
    return [item for group in tiers for item in group]


def _raid(row: Any) -> RaidBoss:
    cp_range = CpRange(**row.cp_range.model_dump()) if row.cp_range else None
    boosted = CpRange(**row.boosted_cp_range.model_dump()) if row.boosted_cp_range else None
    return RaidBoss(
        name=row.name,
        tier=normalize_tier(row.tier),
        types=row.types,
        cp_range=cp_range,
        boosted_cp_range=boosted,
        shiny_available=row.shiny_available,
        asset_url=row.asset_url,
    )


def _egg(row: Any, category: str) -> EggPokemon:
    distance, pool = normalize_egg_category(category)
    return EggPokemon(
        name=row.name,
        hatch_distance_km=distance,
        pool_type=pool,
        rarity_tier=row.rarity_tier,
        shiny_available=row.shiny_available,
        asset_url=row.asset_url,
    )


def _event(row: Any) -> EventSummary:
    return EventSummary(
        event_id=_event_id(row),
        title=row.title,
        category=row.category,
        start_time=row.start_time,
        end_time=row.end_time,
        is_local_time=row.is_local_time,
        description=row.description,
        article_url=row.article_url,
        banner_url=row.banner_url,
    )


def _event_id(row: Any) -> str:
    identity = {
        "title": row.title,
        "category": row.category,
        "start_time": row.start_time,
        "end_time": row.end_time,
        "is_local_time": row.is_local_time,
        "article_url": row.article_url,
    }
    payload = json.dumps(identity, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return f"evt_{hashlib.sha256(payload.encode('utf-8')).hexdigest()[:20]}"


def _research(category: str, row: Any) -> ResearchTask:
    rewards = []
    for reward in row.rewards:
        if reward.type == "item":
            rewards.append(
                ItemRewardOut(
                    type="item",
                    name=reward.name,
                    quantity=reward.quantity,
                    asset_url=reward.asset_url,
                )
            )
        elif reward.type == "encounter":
            rewards.append(
                EncounterRewardOut(
                    type="encounter",
                    name=reward.name,
                    shiny_available=reward.shiny_available,
                    cp_range=CpRange(**reward.cp_range.model_dump()) if reward.cp_range else None,
                    asset_url=reward.asset_url,
                )
            )
        else:
            rewards.append(
                ResourceRewardOut(
                    type="resource",
                    name=reward.name,
                    quantity=reward.quantity,
                    asset_url=reward.asset_url,
                )
            )
    return ResearchTask(category=category, task=row.task, rewards=rewards)


def _rocket(trainer: str, slots: Any) -> RocketTrainer:
    return RocketTrainer(
        trainer=trainer,
        slots=[
            {
                "slot": slot.slot,
                "pokemon": [p.model_dump() for p in slot.pokemons],
                "encounter_possible": slot.is_encounter,
            }
            for slot in slots
        ],
    )


def _snapshot_events(
    snapshot: Snapshot, status: EventStatus | None, category: str | None
) -> list[Any]:
    now = datetime.now(UTC)
    result = []
    for event in snapshot.events:
        if category and _norm(category) not in _norm(event.category):
            continue
        if status and event_status(event, now) != status:
            continue
        result.append(event)
    return result


def _paginate_result(items: list[Any], offset: int, limit: int, model: Any) -> Any:
    return model.model_validate(page(items, offset, limit))


def build_app(
    settings: Settings | None = None,
    store: SnapshotStore | None = None,
    source_client: SourceClient | None = None,
) -> FastAPI:
    settings = settings or Settings.from_env()
    store = store or SnapshotStore()
    store.stale_after_seconds = settings.refresh_seconds * 2
    source_client = source_client or SourceClient()

    @asynccontextmanager
    async def lifespan(_server: FastMCP):
        task: asyncio.Task[None] | None = None
        try:
            await _refresh_and_publish_catalog(store, source_client, _server)

            async def refresh_loop() -> None:
                while True:
                    await asyncio.sleep(settings.refresh_seconds)
                    await _refresh_and_publish_catalog(store, source_client, _server)

            task = asyncio.create_task(refresh_loop(), name="dataset-refresh")
            yield {"snapshot_store": store}
        finally:
            if task is not None:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
            await source_client.close()

    auth = _BearerTokenVerifier(settings.bearer_token) if settings.bearer_token else None
    app = FastAPI(title="Pokemon GO Data", version=__version__, openapi_url=None)
    mcp = app.mcp("/mcp", auth=auth, lifespan=lifespan, mask_error_details=False)
    app.state.mcp = mcp

    @mcp.prompt(
        name="daily_report",
        title="Daily Report",
        description="Prepare a concise report of Pokémon GO events that are active when the report is run.",
    )
    def daily_report() -> str:
        return (
            "Prepara un report conciso degli eventi Pokémon GO in corso al momento "
            "dell'esecuzione. Usa i tool MCP, senza assumere che i dati del prompt siano "
            "aggiornati: prima chiama `get_data_status`; se lo snapshot non è disponibile, "
            "spiega che non puoi verificare gli eventi. Se è indicato come obsoleto, segnala "
            "l'ora dell'ultimo aggiornamento e tratta il report come potenzialmente non "
            "aggiornato. Poi chiama `list_event_summaries` con `status=active` e recupera "
            "tutte le pagine usando `limit=100` e `offset`. Riporta titolo, categoria, orari "
            "e descrizione breve quando presente; usa `get_event_details` solo se servono "
            "ulteriori dettagli. Gli eventi con `is_local_time=true` non sono classificabili "
            "dal filtro di stato: non considerarli conclusi o assenti, e specifica che il "
            "loro stato non è determinabile. Se non trovi eventi attivi classificabili, "
            "dillo senza affermare che non esistano eventi in corso. Rispondi nella lingua "
            "dell'utente e non convertire né aggiungere fusi orari ai timestamp locali."
        )

    def data_status() -> DataStatus:
        snapshot = store.snapshot
        now = datetime.now(UTC)
        record_counts = (
            {
                "eggs": len(snapshot.eggs),
                "events": len(snapshot.events),
                "raids": len(snapshot.raids),
                "research": len(snapshot.research),
                "rocket": len(snapshot.rocket),
                "promo_codes": len(snapshot.promo_codes),
            }
            if snapshot is not None
            else {}
        )
        age_seconds = (
            max(0, int((now - snapshot.fetched_at).total_seconds()))
            if snapshot is not None
            else None
        )
        return DataStatus(
            status="healthy" if snapshot is not None else "unavailable",
            datasets=[
                DatasetInfo(
                    name=name,
                    source_url=config.url,
                    available=snapshot is not None,
                    record_count=record_counts.get(name),
                )
                for name, config in SOURCES.items()
            ],
            last_successful_refresh=snapshot.fetched_at if snapshot is not None else None,
            last_refresh_attempt=store.last_refresh_attempt,
            last_refresh_error=store.last_refresh_error,
            age_seconds=age_seconds,
            stale=(age_seconds is not None and age_seconds >= store.stale_after_seconds),
        )

    @app.get("/health")
    async def health(_request: Request) -> JSONResponse:
        if settings.bearer_token and not _valid_bearer_header(
            _request.headers.get("authorization", ""), settings.bearer_token
        ):
            return JSONResponse(
                {"detail": "Unauthorized"},
                status_code=401,
                headers={"WWW-Authenticate": "Bearer"},
            )
        available = store.snapshot is not None
        return JSONResponse(
            {
                "status": "healthy" if available else "unavailable",
                "datasets": dict.fromkeys(SOURCES, available),
                "last_refresh": store.snapshot.fetched_at.isoformat() if available else None,
            }
        )

    @mcp.tool(
        description="Report whether the in-memory data snapshot is available, which datasets it contains, and when the last complete refresh succeeded. Uses local server state and does not fetch upstream data.",
        title="Data status",
        annotations=_TOOL_ANNOTATIONS,
    )
    async def get_data_status() -> DataStatus:
        return data_status()

    @mcp.resource(
        CATALOG_RESOURCE_URI,
        name="pokemon_go_catalog",
        title="Pokémon GO data catalog",
        description="Snapshot freshness, source URLs, availability, and record counts for each dataset.",
        mime_type="application/json",
    )
    async def pokemon_go_catalog() -> str:
        status = data_status()
        return DataCatalog(
            status=status.status,
            datasets=status.datasets,
            last_successful_refresh=status.last_successful_refresh,
        ).model_dump_json()

    @mcp.tool(
        description="List current raid bosses, optionally filtered by tier or shiny availability. Returns paginated structured raid data; use search_raid_bosses for Pokémon or type matching.",
        title="List raid bosses",
        annotations=_TOOL_ANNOTATIONS,
    )
    async def list_raid_bosses(
        tier: RaidTier | None = None,
        shiny_only: bool = False,
        limit: int = Field(default=25, ge=1, le=100),
        offset: int = Field(default=0, ge=0),
    ) -> RaidListResult:
        rows = [_raid(row) for row in store.require().raids]
        if tier:
            rows = [row for row in rows if row.tier == tier]
        if shiny_only:
            rows = [row for row in rows if row.shiny_available]
        return _paginate_result(rows, offset, limit, RaidListResult)

    @mcp.tool(
        description="Search current raid bosses by Pokémon name or type with deterministic exact, prefix, then substring matching. Returns paginated structured raid data; use list_raid_bosses when no name or type search is needed.",
        title="Search raid bosses",
        annotations=_TOOL_ANNOTATIONS,
    )
    async def search_raid_bosses(
        pokemon: str | None = None,
        tier: RaidTier | None = None,
        types: list[str] | None = None,
        shiny_only: bool = False,
        limit: int = Field(default=25, ge=1, le=100),
        offset: int = Field(default=0, ge=0),
    ) -> RaidListResult:
        rows = [_raid(row) for row in store.require().raids]
        if tier:
            rows = [row for row in rows if row.tier == tier]
        if types:
            wanted = {_norm(value) for value in types}
            rows = [row for row in rows if wanted.intersection(map(_norm, row.types))]
        if shiny_only:
            rows = [row for row in rows if row.shiny_available]
        rows = _ranked(rows, pokemon, lambda row: [row.name])
        return _paginate_result(rows, offset, limit, RaidListResult)

    @mcp.tool(
        description="List available egg pool categories and counts. Use search_egg_pokemon to filter individual Pokémon.",
        title="List egg pool summaries",
        annotations=_TOOL_ANNOTATIONS,
    )
    async def list_egg_pool_summaries() -> list[EggPoolSummary]:
        counts: dict[tuple[int, EggPoolType], int] = {}
        for category, group in _egg_groups(store.require()).items():
            key = normalize_egg_category(category)
            counts[key] = counts.get(key, 0) + len(group)
        return [
            EggPoolSummary(hatch_distance_km=distance, pool_type=pool, pokemon_count=count)
            for (distance, pool), count in sorted(
                counts.items(), key=lambda item: (item[0][0], item[0][1].value)
            )
        ]

    @mcp.tool(
        description="Search Pokémon in current egg pools by name, distance, pool type, shiny status, or maximum rarity tier. Returns paginated structured entries.",
        title="Search egg Pokémon",
        annotations=_TOOL_ANNOTATIONS,
    )
    async def search_egg_pokemon(
        pokemon: str | None = None,
        hatch_distance_km: int | None = Field(default=None, ge=1),
        pool_type: EggPoolType | None = None,
        shiny_only: bool = False,
        max_rarity_tier: int | None = Field(default=None, ge=1),
        limit: int = Field(default=25, ge=1, le=100),
        offset: int = Field(default=0, ge=0),
    ) -> EggSearchResult:
        rows = [
            _egg(row, category)
            for category, group in _egg_groups(store.require()).items()
            for row in group
        ]
        if hatch_distance_km is not None:
            rows = [row for row in rows if row.hatch_distance_km == hatch_distance_km]
        if pool_type:
            rows = [row for row in rows if row.pool_type == pool_type]
        if shiny_only:
            rows = [row for row in rows if row.shiny_available]
        if max_rarity_tier is not None:
            rows = [
                row
                for row in rows
                if row.rarity_tier is not None and row.rarity_tier <= max_rarity_tier
            ]
        rows = _ranked(rows, pokemon, lambda row: [row.name])
        return _paginate_result(rows, offset, limit, EggSearchResult)

    @mcp.tool(
        description="List concise summaries of current events, optionally filtered by safely determinable status or category. Local-time events have unknown status and are omitted when a status filter is supplied.",
        title="List event summaries",
        annotations=_TOOL_ANNOTATIONS,
    )
    async def list_event_summaries(
        status: EventStatus | None = None,
        category: str | None = None,
        limit: int = Field(default=25, ge=1, le=100),
        offset: int = Field(default=0, ge=0),
    ) -> EventListResult:
        rows = [_event(row) for row in _snapshot_events(store.require(), status, category)]
        return _paginate_result(rows, offset, limit, EventListResult)

    @mcp.tool(
        description="Search event titles and descriptions, with optional status and category filters. Returns concise paginated event summaries; use get_event_details for full details.",
        title="Search events",
        annotations=_TOOL_ANNOTATIONS,
    )
    async def search_event_summaries(
        query: str | None = None,
        status: EventStatus | None = None,
        category: str | None = None,
        limit: int = Field(default=25, ge=1, le=100),
        offset: int = Field(default=0, ge=0),
    ) -> EventListResult:
        rows = [_event(row) for row in _snapshot_events(store.require(), status, category)]
        rows = _ranked(rows, query, lambda row: [row.title, row.description or ""])
        return _paginate_result(rows, offset, limit, EventListResult)

    @mcp.tool(
        description="Get full structured event details by stable event_id. A title remains accepted for compatibility and returns an error if it matches multiple events.",
        title="Get event details",
        annotations=_TOOL_ANNOTATIONS,
    )
    async def get_event_details(
        event_id: str | None = None,
        title: str | None = None,
    ) -> EventDetail:
        if not event_id and not title:
            raise ValueError("Provide an event_id or title")
        rows = (
            [row for row in store.require().events if _event_id(row) == event_id]
            if event_id
            else [row for row in store.require().events if _norm(row.title) == _norm(title or "")]
        )
        if len(rows) != 1:
            raise ValueError("No event found" if not rows else "Multiple events share this title")
        row = rows[0]
        return EventDetail(**_event(row).model_dump(), details=row.details)

    @mcp.tool(
        description="List research tasks and their typed item or encounter rewards, optionally by category. Returns paginated structured tasks.",
        title="List research tasks",
        annotations=_TOOL_ANNOTATIONS,
    )
    async def list_research_tasks(
        category: str | None = None,
        limit: int = Field(default=25, ge=1, le=100),
        offset: int = Field(default=0, ge=0),
    ) -> ResearchListResult:
        rows = [
            _research(group, row)
            for group, row in store.require().research
            if category is None or _norm(category) in _norm(group)
        ]
        return _paginate_result(rows, offset, limit, ResearchListResult)

    @mcp.tool(
        description="Search research task text or reward names, optionally filtering reward type, shiny encounters, and category. Reward quantities and discriminated item/encounter semantics are preserved.",
        title="Search research tasks",
        annotations=_TOOL_ANNOTATIONS,
    )
    async def search_research_tasks(
        task_query: str | None = None,
        reward_name: str | None = None,
        reward_type: Literal["item", "encounter", "resource"] | None = None,
        shiny_only: bool = False,
        category: str | None = None,
        limit: int = Field(default=25, ge=1, le=100),
        offset: int = Field(default=0, ge=0),
    ) -> ResearchListResult:
        rows = [_research(group, row) for group, row in store.require().research]
        if category:
            rows = [row for row in rows if _norm(category) in _norm(row.category)]
        if reward_type:
            rows = [
                row for row in rows if any(reward.type == reward_type for reward in row.rewards)
            ]
        if shiny_only:
            rows = [
                row
                for row in rows
                if any(
                    reward.type == "encounter" and reward.shiny_available for reward in row.rewards
                )
            ]
        if reward_name:
            rows = _ranked(rows, reward_name, lambda row: [reward.name for reward in row.rewards])
        else:
            rows = _ranked(rows, task_query, lambda row: [row.task])
        if reward_name and task_query:
            rows = [row for row in rows if _norm(task_query) in _norm(row.task)]
        return _paginate_result(rows, offset, limit, ResearchListResult)

    @mcp.tool(
        description="List current Team GO Rocket trainers and their lineup slots. Use search_rocket_lineups to find a Pokémon or filter encounter and shiny availability.",
        title="List Rocket trainer lineups",
        annotations=_TOOL_ANNOTATIONS,
    )
    async def list_rocket_trainer_lineups(
        trainer: str | None = None,
        limit: int = Field(default=25, ge=1, le=100),
        offset: int = Field(default=0, ge=0),
    ) -> RocketListResult:
        rows = [_rocket(name, slots) for name, slots in store.require().rocket]
        rows = _ranked(rows, trainer, lambda row: [row.trainer])
        return _paginate_result(rows, offset, limit, RocketListResult)

    @mcp.tool(
        description="Search Rocket lineups by Pokémon or trainer and optionally require encounter or shiny availability. Returns only matching trainers with their complete lineup slots.",
        title="Search Rocket lineups",
        annotations=_TOOL_ANNOTATIONS,
    )
    async def search_rocket_lineups(
        pokemon: str | None = None,
        trainer: str | None = None,
        encounter_only: bool = False,
        shiny_only: bool = False,
        limit: int = Field(default=25, ge=1, le=100),
        offset: int = Field(default=0, ge=0),
    ) -> RocketListResult:
        rows = [_rocket(name, slots) for name, slots in store.require().rocket]
        if trainer:
            rows = _ranked(rows, trainer, lambda row: [row.trainer])
        if pokemon:
            rows = [
                row
                for row in rows
                if any(_ranked(slot.pokemon, pokemon, lambda p: [p.name]) for slot in row.slots)
            ]
        if encounter_only:
            rows = [row for row in rows if any(slot.encounter_possible for slot in row.slots)]
        if shiny_only:
            rows = [
                row
                for row in rows
                if any(p.shiny_available for slot in row.slots for p in slot.pokemon)
            ]
        return _paginate_result(rows, offset, limit, RocketListResult)

    @mcp.tool(
        description="List promo codes when a feed is configured. Returns an empty list while the feed is disabled. Expiration filtering excludes only codes with timezone-aware expiration timestamps that have passed.",
        title="List promo codes",
        annotations=_TOOL_ANNOTATIONS,
    )
    async def list_promo_codes(include_expired: bool = False) -> PromoCodeListResult:
        rows = [PromoCode.model_validate(row.model_dump()) for row in store.require().promo_codes]
        if not include_expired:
            now = datetime.now(UTC)
            rows = [
                row
                for row in rows
                if (aware_datetime(row.expiration) is None or aware_datetime(row.expiration) >= now)
            ]
        return PromoCodeListResult(items=rows, total=len(rows))

    @mcp.tool(
        description="Find a Pokémon across current raids, eggs, research rewards, event details, and Rocket lineups. Uses only the in-memory snapshot and exact/prefix/substring matching.",
        title="Find Pokémon availability",
        annotations=_TOOL_ANNOTATIONS,
    )
    async def find_pokemon_availability(pokemon: str) -> PokemonAvailability:
        snap = store.require()
        raids = _ranked([_raid(row) for row in snap.raids], pokemon, lambda row: [row.name])
        eggs = _ranked(
            [_egg(row, category) for category, group in _egg_groups(snap).items() for row in group],
            pokemon,
            lambda row: [row.name],
        )
        research = _ranked(
            [_research(category, row) for category, row in snap.research],
            pokemon,
            lambda row: [reward.name for reward in row.rewards],
        )
        events = _ranked(
            snap.events,
            pokemon,
            lambda row: [row.title, row.description or "", str(row.details)],
        )
        events = [_event(row) for row in events]
        rocket = _ranked(
            [_rocket(name, slots) for name, slots in snap.rocket],
            pokemon,
            lambda trainer: [
                pokemon_row.name for slot in trainer.slots for pokemon_row in slot.pokemon
            ],
        )
        return PokemonAvailability(
            pokemon=pokemon, raids=raids, eggs=eggs, research=research, events=events, rocket=rocket
        )

    return app


def build_server(
    settings: Settings | None = None,
    store: SnapshotStore | None = None,
    source_client: SourceClient | None = None,
) -> FastMCP:
    """Return the MCP component for in-process callers."""
    return build_app(settings, store, source_client).state.mcp


def _egg_groups(snapshot: Snapshot) -> dict[str, list[Any]]:
    groups: dict[str, list[Any]] = {}
    for category, egg in snapshot.eggs:
        groups.setdefault(category, []).append(egg)
    return groups


def main() -> None:
    settings = Settings.from_env()
    logging.basicConfig(level=settings.log_level)
    uvicorn.run(
        build_app(settings),
        host=settings.host,
        port=settings.port,
        log_level=settings.log_level.lower(),
    )


if __name__ == "__main__":
    main()
