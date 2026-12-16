from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

import httpx
from pydantic import ValidationError

from pokemon_go_mcp.models import (
    EggUpstream,
    EventUpstream,
    PromoCodeUpstream,
    RaidUpstream,
    ResearchUpstream,
    RocketSlotUpstream,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class SourceConfig:
    url: str


SOURCES = {
    "eggs": SourceConfig(
        "https://raw.githubusercontent.com/zhenga8533/leak-duck/data/egg_pool.json"
    ),
    "events": SourceConfig(
        "https://raw.githubusercontent.com/zhenga8533/leak-duck/data/events.json"
    ),
    "raids": SourceConfig(
        "https://raw.githubusercontent.com/zhenga8533/leak-duck/data/raid_bosses.json"
    ),
    "research": SourceConfig(
        "https://raw.githubusercontent.com/zhenga8533/leak-duck/data/research_tasks.json"
    ),
    "rocket": SourceConfig(
        "https://raw.githubusercontent.com/zhenga8533/leak-duck/data/rocket_lineups.json"
    ),
    # The upstream promo-code feed is no longer available.
    # "promo_codes": SourceConfig(
    #     "https://raw.githubusercontent.com/GhostTypes/pokemon-go-mcp/data/promo-codes.json"
    # ),
}


@dataclass(frozen=True)
class Snapshot:
    eggs: tuple[tuple[str, EggUpstream], ...]
    events: tuple[EventUpstream, ...]
    raids: tuple[RaidUpstream, ...]
    research: tuple[tuple[str, ResearchUpstream], ...]
    rocket: tuple[tuple[str, tuple[RocketSlotUpstream, ...]], ...]
    promo_codes: tuple[PromoCodeUpstream, ...]
    fetched_at: datetime


class SourceClient:
    def __init__(self) -> None:
        self._client = httpx.AsyncClient(
            timeout=httpx.Timeout(20, connect=5),
            follow_redirects=True,
            limits=httpx.Limits(max_keepalive_connections=0),
            headers={"User-Agent": "pokemon-go-mcp/0.1.0"},
        )
        self._validators: dict[str, dict[str, str]] = {name: {} for name in SOURCES}
        self._documents: dict[str, Any] = {}

    async def close(self) -> None:
        await self._client.aclose()

    async def _fetch(self, name: str) -> tuple[Any, dict[str, str] | None]:
        headers = self._validators[name]
        for attempt in range(2):
            try:
                response = await self._client.get(SOURCES[name].url, headers=headers)
                if response.status_code == 304:
                    if name not in self._documents:
                        raise ValueError(f"Received 304 without cached {name} data")
                    return self._documents[name], None
                if response.status_code >= 500 and attempt == 0:
                    logger.warning(
                        "transient upstream HTTP %s for %s; retrying", response.status_code, name
                    )
                    await asyncio.sleep(0.2)
                    continue
                response.raise_for_status()
                document = response.json()
                validators = {
                    key: response.headers[value]
                    for key, value in (
                        ("If-None-Match", "ETag"),
                        ("If-Modified-Since", "Last-Modified"),
                    )
                    if value in response.headers
                }
                return document, validators
            except (httpx.TimeoutException, httpx.NetworkError, httpx.RemoteProtocolError):
                if attempt:
                    raise
                logger.warning("transient dataset fetch failure: %s; retrying", name)
                await asyncio.sleep(0.2)
        raise RuntimeError(f"Unable to fetch {name}")

    async def load_snapshot(self) -> Snapshot:
        fetched = {name: await self._fetch(name) for name in SOURCES}
        documents = {name: result[0] for name, result in fetched.items()}
        try:
            eggs = tuple(
                (category, EggUpstream.model_validate(item))
                for category, group in documents["eggs"].items()
                for item in group
            )
            events = tuple(
                EventUpstream.model_validate(item)
                for group in documents["events"].values()
                for item in group
            )
            raids = tuple(
                item
                for group in documents["raids"].values()
                for item in (RaidUpstream.model_validate(value) for value in group)
            )
            research = tuple(
                (category, ResearchUpstream.model_validate(item))
                for category, group in documents["research"].items()
                for item in group
            )
            rocket = tuple(
                (trainer, tuple(RocketSlotUpstream.model_validate(item) for item in group))
                for trainer, group in documents["rocket"].items()
            )
            promos = tuple(
                PromoCodeUpstream.model_validate(item) for item in documents.get("promo_codes", ())
            )
        except (ValidationError, AttributeError, TypeError) as exc:
            raise ValueError(f"upstream dataset validation failed: {exc}") from exc
        for name, (document, validators) in fetched.items():
            if validators is not None:
                self._documents[name] = document
                self._validators[name] = validators
        return Snapshot(eggs, events, raids, research, rocket, promos, datetime.now(UTC))


@dataclass
class SnapshotStore:
    snapshot: Snapshot | None = None
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    last_refresh_attempt: datetime | None = None
    last_refresh_error: str | None = None
    stale_after_seconds: int = 1800

    async def refresh(self, client: SourceClient) -> bool:
        async with self.lock:
            self.last_refresh_attempt = datetime.now(UTC)
            try:
                candidate = await client.load_snapshot()
            except Exception as exc:
                self.last_refresh_error = type(exc).__name__
                logger.exception("dataset refresh failed; retaining Last Known Good snapshot")
                if self.snapshot is None:
                    raise
                return False
            self.snapshot = candidate
            self.last_refresh_error = None
            logger.info(
                "complete dataset snapshot refreshed at %s", candidate.fetched_at.isoformat()
            )
            return True

    def require(self) -> Snapshot:
        if self.snapshot is None:
            raise RuntimeError("dataset snapshot is unavailable")
        return self.snapshot
