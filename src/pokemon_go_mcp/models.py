from __future__ import annotations

import unicodedata
from datetime import UTC, datetime
from enum import StrEnum
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, field_validator


class Upstream(BaseModel):
    model_config = ConfigDict(extra="ignore")


class UpstreamCpRange(Upstream):
    min: int = Field(ge=0)
    max: int = Field(ge=0)

    @field_validator("max")
    @classmethod
    def max_is_valid(cls, value: int, info: Any) -> int:
        minimum = info.data.get("min")
        if minimum is not None and value < minimum:
            raise ValueError("max must be greater than or equal to min")
        return value


class Public(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CpRange(Public):
    min: int = Field(ge=0)
    max: int = Field(ge=0)

    @field_validator("max")
    @classmethod
    def max_is_valid(cls, value: int, info: Any) -> int:
        minimum = info.data.get("min")
        if minimum is not None and value < minimum:
            raise ValueError("max must be greater than or equal to min")
        return value


class RaidTier(StrEnum):
    ONE = "1"
    THREE = "3"
    FIVE = "5"
    MEGA = "mega"


def normalize_tier(value: int | str) -> RaidTier:
    normalized = str(value).strip().casefold()
    mapping = {
        "1": RaidTier.ONE,
        "1-star raids": RaidTier.ONE,
        "3": RaidTier.THREE,
        "3-star raids": RaidTier.THREE,
        "5": RaidTier.FIVE,
        "5-star raids": RaidTier.FIVE,
        "mega": RaidTier.MEGA,
        "mega raids": RaidTier.MEGA,
    }
    try:
        return mapping[normalized]
    except KeyError as exc:
        raise ValueError(f"Unsupported raid tier: {value}") from exc


class RaidUpstream(Upstream):
    name: str
    shiny_available: bool
    asset_url: str | None = None
    tier: int | str
    cp_range: UpstreamCpRange | None = None
    boosted_cp_range: UpstreamCpRange | None = None
    types: list[str] = Field(default_factory=list)


class RaidBoss(Public):
    name: str
    tier: RaidTier
    types: list[str]
    cp_range: CpRange | None
    boosted_cp_range: CpRange | None
    shiny_available: bool
    asset_url: str | None


class EggPoolType(StrEnum):
    STANDARD = "standard"
    ADVENTURE_SYNC = "adventure_sync"
    FRIEND_GIFT = "friend_gift"
    ROUTE_GIFT = "route_gift"
    STRANGE = "strange"


class EggUpstream(Upstream):
    name: str
    hatch_distance: int
    rarity_tier: int | None = None
    shiny_available: bool
    asset_url: str | None = None


class EggPokemon(Public):
    name: str
    hatch_distance_km: int
    pool_type: EggPoolType
    rarity_tier: int | None
    shiny_available: bool
    asset_url: str | None


def normalize_egg_category(category: str) -> tuple[int, EggPoolType]:
    value = unicodedata.normalize("NFKC", category).strip().casefold()
    import re

    match = re.match(r"(\d+)\s*km eggs?", value)
    if match is None:
        raise ValueError(f"Unsupported egg category: {category}")
    distance = int(match.group(1))
    if "adventure sync" in value:
        pool = EggPoolType.ADVENTURE_SYNC
    elif "friend gift" in value:
        pool = EggPoolType.FRIEND_GIFT
    elif "route gift" in value:
        pool = EggPoolType.ROUTE_GIFT
    elif distance == 12:
        pool = EggPoolType.STRANGE
    else:
        pool = EggPoolType.STANDARD
    return distance, pool


class EggPoolSummary(Public):
    hatch_distance_km: int
    pool_type: EggPoolType
    pokemon_count: int


class EventUpstream(Upstream):
    title: str
    category: str
    start_time: str | int
    end_time: str | int
    is_local_time: bool
    description: str | None = None
    article_url: str | None = None
    banner_url: str | None = None
    details: dict[str, Any] = Field(default_factory=dict)

    @field_validator("start_time", "end_time", mode="before")
    @classmethod
    def normalize_epoch_time(cls, value: Any) -> str:
        if isinstance(value, bool):
            raise ValueError("event timestamps cannot be boolean")
        if isinstance(value, int):
            return datetime.fromtimestamp(value, tz=UTC).isoformat().replace("+00:00", "Z")
        if isinstance(value, str):
            return value
        raise ValueError("event timestamps must be ISO strings or Unix epoch seconds")


class EventStatus(StrEnum):
    ACTIVE = "active"
    UPCOMING = "upcoming"
    ENDED = "ended"


class EventSummary(Public):
    event_id: str
    title: str
    category: str
    start_time: str
    end_time: str
    is_local_time: bool
    description: str | None
    article_url: str | None
    banner_url: str | None


class EventDetail(EventSummary):
    details: dict[str, Any]


class ItemReward(Upstream):
    type: Literal["item"]
    name: str
    quantity: int = Field(ge=0)
    asset_url: str | None = None


class EncounterReward(Upstream):
    type: Literal["encounter"]
    name: str
    shiny_available: bool
    cp_range: UpstreamCpRange | None = None
    asset_url: str | None = None


class ResourceReward(Upstream):
    type: Literal["resource"]
    name: str
    quantity: int = Field(ge=0)
    asset_url: str | None = None


RewardUpstream = Annotated[
    ItemReward | EncounterReward | ResourceReward, Field(discriminator="type")
]
RewardAdapter = TypeAdapter(RewardUpstream)


class ItemRewardOut(Public):
    type: Literal["item"]
    name: str
    quantity: int
    asset_url: str | None


class EncounterRewardOut(Public):
    type: Literal["encounter"]
    name: str
    shiny_available: bool
    cp_range: CpRange | None
    asset_url: str | None


class ResourceRewardOut(Public):
    type: Literal["resource"]
    name: str
    quantity: int
    asset_url: str | None


ResearchReward = Annotated[
    ItemRewardOut | EncounterRewardOut | ResourceRewardOut, Field(discriminator="type")
]


class ResearchUpstream(Upstream):
    task: str
    rewards: list[RewardUpstream]


class ResearchTask(Public):
    category: str
    task: str
    rewards: list[ResearchReward]


class RocketPokemonUpstream(Upstream):
    name: str
    shiny_available: bool
    asset_url: str | None = None


class RocketSlotUpstream(Upstream):
    slot: int = Field(ge=1)
    pokemons: list[RocketPokemonUpstream]
    is_encounter: bool


class RocketPokemon(Public):
    name: str
    shiny_available: bool
    asset_url: str | None


class RocketSlot(Public):
    slot: int
    pokemon: list[RocketPokemon]
    encounter_possible: bool


class RocketTrainer(Public):
    trainer: str
    slots: list[RocketSlot]


class PromoRewardUpstream(Upstream):
    name: str
    type: str
    url: str | None = None


class PromoCodeUpstream(Upstream):
    code: str
    title: str
    description: str
    redemption_url: str
    rewards: list[PromoRewardUpstream]
    expiration: str | None = None


class PromoReward(Public):
    name: str
    type: str
    url: str | None


class PromoCode(Public):
    code: str
    title: str
    description: str
    redemption_url: str
    rewards: list[PromoReward]
    expiration: str | None


class Page(Public):
    items: list[Any]
    total: int
    offset: int
    limit: int
    has_more: bool


class RaidListResult(Page):
    items: list[RaidBoss]


class EggSearchResult(Page):
    items: list[EggPokemon]


class EventListResult(Page):
    items: list[EventSummary]


class ResearchListResult(Page):
    items: list[ResearchTask]


class RocketListResult(Page):
    items: list[RocketTrainer]


class PromoCodeListResult(Public):
    items: list[PromoCode]
    total: int


class PokemonAvailability(Public):
    pokemon: str
    raids: list[RaidBoss]
    eggs: list[EggPokemon]
    research: list[ResearchTask]
    events: list[EventSummary]
    rocket: list[RocketTrainer]


class DatasetInfo(Public):
    name: Literal["eggs", "events", "raids", "research", "rocket", "promo_codes"]
    source_url: str
    available: bool
    record_count: int | None


class DataStatus(Public):
    status: Literal["healthy", "unavailable"]
    datasets: list[DatasetInfo]
    last_successful_refresh: datetime | None
    last_refresh_attempt: datetime | None
    last_refresh_error: str | None
    age_seconds: int | None
    stale: bool


class DataCatalog(Public):
    status: Literal["healthy", "unavailable"]
    datasets: list[DatasetInfo]
    last_successful_refresh: datetime | None


def page(items: list[Any], offset: int, limit: int) -> dict[str, Any]:
    return {
        "items": items[offset : offset + limit],
        "total": len(items),
        "offset": offset,
        "limit": limit,
        "has_more": offset + limit < len(items),
    }


def aware_datetime(value: str) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed.astimezone(UTC) if parsed.tzinfo else None


def event_status(event: EventUpstream, now: datetime) -> EventStatus | None:
    if event.is_local_time:
        return None
    start, end = aware_datetime(event.start_time), aware_datetime(event.end_time)
    if start is None or end is None:
        return None
    now_utc = now.astimezone(UTC)
    if now_utc < start:
        return EventStatus.UPCOMING
    if now_utc > end:
        return EventStatus.ENDED
    return EventStatus.ACTIVE
