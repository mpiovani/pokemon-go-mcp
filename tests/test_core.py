import json
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from jsonschema import Draft202012Validator
from mcp.server.subscriptions import InMemorySubscriptionBus
from mcp.shared.subscriptions import ResourceUpdated
from pydantic import ValidationError

from pokemon_go_mcp import __version__
from pokemon_go_mcp.config import Settings
from pokemon_go_mcp.models import (
    CpRange,
    EventStatus,
    EventUpstream,
    event_status,
    normalize_egg_category,
    normalize_tier,
    page,
)
from pokemon_go_mcp.server import (
    CATALOG_RESOURCE_URI,
    _BearerTokenVerifier,
    _event_id,
    _ranked,
    _refresh_and_publish_catalog,
    build_server,
)
from pokemon_go_mcp.sources import SnapshotStore, SourceClient

FIXTURES = Path(__file__).parent / "fixtures"


def test_optional_bearer_token_configuration(monkeypatch):
    monkeypatch.delenv("MCP_BEARER_TOKEN", raising=False)
    assert Settings.from_env().bearer_token is None

    monkeypatch.setenv("MCP_BEARER_TOKEN", "secret")
    assert Settings.from_env().bearer_token == "secret"

    monkeypatch.setenv("MCP_BEARER_TOKEN", "   ")
    with pytest.raises(ValueError, match="must not be empty"):
        Settings.from_env()


@pytest.mark.asyncio
async def test_bearer_token_verifier_accepts_only_configured_token():
    verifier = _BearerTokenVerifier("correct-token")
    assert (await verifier.verify_token("correct-token")).client_id == "pokemon-go-mcp"
    assert await verifier.verify_token("incorrect-token") is None


@pytest.mark.asyncio
async def test_health_route_requires_configured_bearer_token():
    server = build_server(settings=Settings(bearer_token="secret"))
    app = server.http_app()
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        assert (await client.get("/health")).status_code == 401
        assert (
            await client.get("/health", headers={"Authorization": "Bearer wrong"})
        ).status_code == 401
        assert (
            await client.get("/health", headers={"Authorization": "Bearer secret"})
        ).status_code == 200

    public_server = build_server(settings=Settings())
    public_app = public_server.http_app()
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=public_app), base_url="http://test"
    ) as client:
        response = await client.get("/health")
        assert response.status_code == 200
        assert set(response.json()["datasets"]) == {"eggs", "events", "raids", "research", "rocket"}


def test_raid_tier_normalization():
    from pokemon_go_mcp.models import RaidTier

    assert normalize_tier("Mega Raids") is RaidTier.MEGA
    assert normalize_tier(5) is RaidTier.FIVE
    with pytest.raises(ValueError):
        normalize_tier("unknown")


def test_egg_category_normalization():
    from pokemon_go_mcp.models import EggPoolType

    assert normalize_egg_category("7 km Eggs (From Friend Gifts)") == (7, EggPoolType.FRIEND_GIFT)
    assert normalize_egg_category("10 km Eggs (Adventure Sync Rewards)") == (
        10,
        EggPoolType.ADVENTURE_SYNC,
    )
    assert normalize_egg_category("12 km Eggs") == (12, EggPoolType.STRANGE)


def test_research_rewards_keep_discriminated_semantics():
    from pokemon_go_mcp.models import EncounterReward, ItemReward, ResourceReward, RewardAdapter

    item = RewardAdapter.validate_python({"type": "item", "name": "Rare Candy", "quantity": 3})
    encounter = RewardAdapter.validate_python(
        {"type": "encounter", "name": "Phantump", "shiny_available": True, "cp_range": None}
    )
    assert isinstance(item, ItemReward) and item.quantity == 3
    assert isinstance(encounter, EncounterReward) and encounter.shiny_available
    resource = RewardAdapter.validate_python(
        {"type": "resource", "name": "Sceptile Mega Energy", "quantity": 10}
    )
    assert isinstance(resource, ResourceReward) and resource.quantity == 10
    with pytest.raises(ValidationError):
        RewardAdapter.validate_python({"type": "item", "name": "Rare Candy"})


def test_cp_range_and_event_local_time():
    with pytest.raises(ValidationError):
        CpRange(min=900, max=800)
    event = EventUpstream(
        title="Local",
        category="Event",
        start_time="2026-10-02T10:00:00",
        end_time="2026-10-02T20:00:00",
        is_local_time=True,
    )
    assert event.start_time == "2026-10-02T10:00:00"
    assert event_status_for(event) is None


def event_status_for(event):
    from pokemon_go_mcp.models import event_status

    return event_status(event, datetime(2026, 10, 2, 12, tzinfo=UTC))


def test_event_status_and_pagination():
    event = EventUpstream(
        title="UTC",
        category="Event",
        start_time="2026-10-02T10:00:00Z",
        end_time="2026-10-02T20:00:00Z",
        is_local_time=False,
    )
    assert event_status(event, datetime(2026, 10, 2, 12, tzinfo=UTC)) is EventStatus.ACTIVE
    assert event_status(event, datetime(2026, 10, 2, 9, tzinfo=UTC)) is EventStatus.UPCOMING
    assert event_status(event, datetime(2026, 10, 2, 21, tzinfo=UTC)) is EventStatus.ENDED
    assert page(["a", "b", "c"], 1, 1) == {
        "items": ["b"],
        "total": 3,
        "offset": 1,
        "limit": 1,
        "has_more": True,
    }


def test_search_matching_is_ranked_and_casefolded():
    values = ["Phantump Costume", "phantump", "Phanpy"]
    assert _ranked(values, "PHANTUMP", lambda value: [value]) == [
        "phantump",
        "Phantump Costume",
    ]


@pytest.mark.asyncio
async def test_mcp_tool_inventory_and_output_schemas():
    source = SourceClient()
    server = build_server(source_client=source)
    tools = await server.list_tools()
    assert server.version == __version__
    assert "subscriptions/listen" in server._mcp_server._request_handlers
    capabilities = server._mcp_server.get_capabilities(protocol_version="2026-07-28")
    assert capabilities.resources is not None and capabilities.resources.subscribe
    assert len(tools) == 14
    assert [tool.name for tool in tools] == [
        "get_data_status",
        "list_raid_bosses",
        "search_raid_bosses",
        "list_egg_pool_summaries",
        "search_egg_pokemon",
        "list_event_summaries",
        "search_event_summaries",
        "get_event_details",
        "list_research_tasks",
        "search_research_tasks",
        "list_rocket_trainer_lineups",
        "search_rocket_lineups",
        "list_promo_codes",
        "find_pokemon_availability",
    ]
    assert all(tool.description and tool.output_schema for tool in tools)
    assert all(tool.annotations.read_only_hint for tool in tools)
    assert all(tool.annotations.idempotent_hint for tool in tools)
    assert all(tool.title for tool in tools)
    prompts = await server.list_prompts()
    assert [prompt.name for prompt in prompts] == ["daily_report"]
    assert prompts[0].title == "Daily Report"
    rendered = await server.render_prompt("daily_report")
    prompt_text = rendered.messages[0].content.text
    assert "get_data_status" in prompt_text
    assert "list_event_summaries" in prompt_text
    assert "status=active" in prompt_text
    assert "is_local_time=true" in prompt_text
    await source.close()


@pytest.mark.asyncio
async def test_local_source_fixtures_validate_and_preserve_categories():
    documents = {
        name: json.loads((FIXTURES / f"{filename}.json").read_text())
        for name, filename in {
            "eggs": "eggs",
            "events": "events",
            "raids": "raids",
            "research": "research",
            "rocket": "rocket",
        }.items()
    }

    class FixtureClient(SourceClient):
        async def _fetch(self, name):
            return documents[name], {}

    client = FixtureClient()
    snapshot = await client.load_snapshot()
    await client.close()
    assert snapshot.eggs[0][0] == "1 km Eggs"
    assert snapshot.raids[0].tier == "Mega Raids"
    assert snapshot.research[0][1].rewards[0].quantity == 3
    assert snapshot.rocket[0][1][0].is_encounter
    source = FixtureClient()
    snapshot = replace(snapshot, rocket=(*snapshot.rocket, ("Leader", snapshot.rocket[0][1])))
    store = SnapshotStore(snapshot=snapshot)
    server = build_server(store=store, source_client=source)
    calls = {
        "list_raid_bosses": {},
        "search_raid_bosses": {"pokemon": "Phantump"},
        "list_egg_pool_summaries": {},
        "search_egg_pokemon": {"pokemon": "Bulbasaur"},
        "list_event_summaries": {},
        "search_event_summaries": {"query": "Phantump"},
        "get_event_details": {"title": "Local Phantump"},
        "list_research_tasks": {},
        "search_research_tasks": {"reward_type": "resource"},
        "list_rocket_trainer_lineups": {},
        "search_rocket_lineups": {"pokemon": "Phantump"},
        "list_promo_codes": {},
        "find_pokemon_availability": {"pokemon": "Phantump"},
        "get_data_status": {},
    }
    for tool_name, arguments in calls.items():
        tool = await server.get_tool(tool_name)
        assert tool is not None and tool.output_schema is not None
        output = await server.call_tool(tool_name, arguments)
        assert output.structured_content is not None
        Draft202012Validator(tool.output_schema).validate(output.structured_content)
        if tool_name == "get_data_status":
            assert output.structured_content["status"] == "healthy"
            rocket_status = next(
                row for row in output.structured_content["datasets"] if row["name"] == "rocket"
            )
            assert rocket_status["available"] is True
            assert rocket_status["source_url"].endswith("rocket_lineups.json")
            assert rocket_status["record_count"] == 2
            assert output.structured_content["last_successful_refresh"]
            assert output.structured_content["age_seconds"] is not None
            assert output.structured_content["stale"] is False
        if tool_name == "search_rocket_lineups":
            assert output.structured_content["total"] == 2
        if tool_name == "list_promo_codes":
            assert output.structured_content == {"items": [], "total": 0}

    rocket_page = await server.call_tool(
        "search_rocket_lineups", {"pokemon": "Phantump", "limit": 1, "offset": 1}
    )
    assert rocket_page.structured_content["offset"] == 1
    assert rocket_page.structured_content["has_more"] is False
    event_id = _event_id(snapshot.events[0])
    by_id = await server.call_tool("get_event_details", {"event_id": event_id})
    assert by_id.structured_content["event_id"] == event_id
    assert _event_id(snapshot.events[0]) == event_id
    catalog = await server.read_resource("pokemon-go://catalog")
    catalog_value = json.loads(catalog.contents[0].content)
    assert catalog.contents[0].mime_type == "application/json"
    assert catalog_value["status"] == "healthy"
    assert {row["name"] for row in catalog_value["datasets"]} == set(documents)
    await source.close()


@pytest.mark.asyncio
async def test_refresh_failure_keeps_last_known_good():
    store = SnapshotStore()
    events = []
    event_bus = InMemorySubscriptionBus()
    event_bus.subscribe(events.append)

    class Healthy:
        async def load_snapshot(self):
            return SimpleNamespace(fetched_at=datetime.now(UTC))

    class Broken:
        async def load_snapshot(self):
            raise ValueError("invalid upstream data")

    healthy = Healthy()
    assert await _refresh_and_publish_catalog(store, healthy, event_bus)
    assert events == [ResourceUpdated(uri=CATALOG_RESOURCE_URI)]
    original = store.snapshot
    assert not await _refresh_and_publish_catalog(store, Broken(), event_bus)
    assert store.snapshot is original
    assert events == [ResourceUpdated(uri=CATALOG_RESOURCE_URI)]
    assert store.last_refresh_error == "ValueError"
    assert store.last_refresh_attempt is not None
