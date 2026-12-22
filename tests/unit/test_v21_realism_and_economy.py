"""v2.1 Deterministic Unit Tests: P0/P1 Realism, Beliefs, Economy, Group Chats, RBAC & Sandbox Worlds."""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from agents.village_agent.agent import (
    ModelRuntimeConfig,
    VillageCognitiveClient,
    parse_conversation_reaction,
    parse_next_day_schedule_plan,
    parse_npc_conversation_outcome,
)
from world_sim.app import create_app
from world_sim.engine import VillageSimulation
from world_sim.living_world import (
    MAX_VILLAGER_ITEM_STOCK,
    SLEEP_HUNGER_FLOOR,
    apply_weather_shelter,
    build_chronicle_edition,
    extract_overused_topics,
    friendly_entity_name,
    maybe_apply_need_detour,
    maybe_trade_between_villagers,
    produce_villager_work_item,
    tick_villager_needs,
)
from world_sim.models import (
    ActivityType,
    BulletinPost,
    DialogueTurn,
    RelationshipEdge,
    WeatherState,
    WeatherType,
    WorldEvent,
    ZoneId,
)
from world_sim.repository import SqliteWorldRepository
from world_sim.roster import active_schedule_block, create_initial_villagers


def test_p0_needs_balance_sleep_floor_meal_restore_and_cooldown() -> None:
    clara = create_initial_villagers()[0]
    clara.activity = ActivityType.SLEEPING
    clara.needs.hunger = 60
    clara.needs.energy = 30
    for _ in range(80):
        tick_villager_needs(clara, 4)
    assert clara.needs.hunger >= SLEEP_HUNGER_FLOOR
    assert clara.needs.energy == 100

    # Eating restores hunger rapidly in a single meal window
    clara.activity = ActivityType.EATING
    clara.needs.hunger = 20
    for _ in range(6):
        tick_villager_needs(clara, 1)
    assert clara.needs.hunger >= 90

    # Hunger detour cooldown prevents back-to-back hunger loops within 180 minutes
    clara.activity = ActivityType.WORKING
    clara.needs.hunger = 12
    applied1, _ = maybe_apply_need_detour(clara, 500, total_minute=500)
    assert applied1 is True
    assert clara.last_hunger_detour_minute == 500

    # 60 minutes later — still within 180m cooldown -> blocked
    clara.schedule = create_initial_villagers()[0].schedule
    clara.needs.hunger = 10
    applied2, _ = maybe_apply_need_detour(clara, 560, total_minute=560)
    assert applied2 is False

    # 185 minutes later — cooldown elapsed -> allowed
    applied3, _ = maybe_apply_need_detour(clara, 685, total_minute=685)
    assert applied3 is True


def test_p0_weather_shelter_avoids_sub_15m_slivers() -> None:
    clara = create_initial_villagers()[0]
    # Clara's baseline has Town Square at 690..780; trigger rain at 693 (3 mins into block)
    weather = WeatherState(condition=WeatherType.RAIN)
    applied = apply_weather_shelter(clara, weather, 693)
    assert applied is True
    for blk in clara.schedule:
        assert (blk.end_minute - blk.start_minute) >= 15

    # If less than 15 mins remain in an outdoor block, skip sheltering cleanly
    clara2 = create_initial_villagers()[0]
    applied_late = apply_weather_shelter(clara2, weather, 770)
    assert applied_late is False


def test_p0_anti_repetition_and_prompt_world_context_injection(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("REQUIRE_LIVE_MODEL_ARMOR", raising=False)
    monkeypatch.delenv("ENV", raising=False)

    overused = extract_overused_topics(
        [
            "My squash harvest and spiced tea are wonderful!",
            "Would you like spiced tea with fresh squash?",
            "Bring more squash to the bakery!",
        ]
    )
    assert "squash" in overused
    assert "spiced" in overused

    captured_prompts: list[tuple[str, str]] = []

    def capture_gen(_cfg: ModelRuntimeConfig, sys_prompt: str, usr_prompt: str) -> str:
        captured_prompts.append((sys_prompt, usr_prompt))
        return json.dumps(
            {
                "reply": "Steady rain today! Let's stay dry while the Lantern Fair runs.",
                "mood": "skeptical",
                "affinityDelta": -10,
                "trustDelta": -8,
                "beliefUpdate": {
                    "claim": "Mei secretly closed the apothecary",
                    "source": "player",
                    "confidence": 0.35,
                    "verified": False,
                    "debunked": False,
                },
                "scheduleChange": None,
            }
        )

    cog = VillageCognitiveClient(
        config=ModelRuntimeConfig("gemini-4-hydrogen", "global", "LOW", "test-proj", max_retries=0),
        generate_fn=capture_gen,
    )
    sim = VillageSimulation(repository=SqliteWorldRepository(":memory:"), cognitive_client=cog)
    sim.weather = WeatherState(condition=WeatherType.RAIN, temperatureC=17, description="Steady silver rain")
    sim.active_events.append(
        WorldEvent(
            eventId="evt-rain-fair",
            title="Indoor Lantern Fair",
            description="Craft stalls open inside Lantern Inn.",
            kind="FESTIVAL",
            zoneId=ZoneId.INN,
            day=1,
            startMinute=300,
            endMinute=600,
            active=True,
        )
    )

    import asyncio

    resp = asyncio.run(sim.handle_player_chat("clara-baker", "I heard Mei closed her shop!", "tester@example.com"))
    assert resp.mood == "skeptical"
    assert len(captured_prompts) == 1
    _sys, usr = captured_prompts[0]
    assert "Live Weather: RAIN" in usr
    assert "Indoor Lantern Fair" in usr
    assert "Relationship:" in usr
    assert "Current Needs:" in usr

    # Dynamic negative affinity/trust deltas reduced Clara <-> player relationship
    edge = next(
        e for e in sim.relationships if {e.source_id, e.target_id} == {"player", "clara-baker"}
    )
    assert edge.affinity == 15  # 25 - 10
    assert edge.trust == 32  # 40 - 8

    # Belief recorded on Clara
    clara = sim.villagers["clara-baker"]
    assert len(clara.beliefs) == 1
    assert "Mei" in clara.beliefs[0].claim
    assert clara.beliefs[0].source == "player"


async def test_p1_rumor_debunking_villager_events_group_chat_and_core_memories(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("REQUIRE_LIVE_MODEL_ARMOR", raising=False)
    monkeypatch.delenv("ENV", raising=False)

    sim = VillageSimulation(repository=SqliteWorldRepository(":memory:"))
    clara = sim.villagers["clara-baker"]
    mei = sim.villagers["mei-herbalist"]
    tariq = sim.villagers["tariq-farmer"]

    # Seed an unverified rumor from player on Clara
    sim._apply_belief_update_locked(
        clara,
        parse_conversation_reaction(
            json.dumps(
                {
                    "reply": "Really?",
                    "beliefUpdate": {
                        "claim": "Mei left Willowbrook forever",
                        "source": "player",
                        "confidence": 0.4,
                        "verified": False,
                        "debunked": False,
                    },
                }
            )
        ).belief_update,
        "player",
        1,
    )
    player_edge_before = sim._find_relationship_edge("player", "clara-baker")
    assert player_edge_before is not None
    trust_before = player_edge_before.trust

    # NPC conversation debunks the rumor & proposes a bounded villager event
    def group_gen(_cfg: ModelRuntimeConfig, sys_prompt: str, _usr: str) -> str:
        if "REFLECT_AND_SUMMARIZE" in sys_prompt:
            return json.dumps(
                {
                    "v1Mood": "relieved",
                    "v2Mood": "amused",
                    "affinityDelta": 6,
                    "trustDelta": 5,
                    "v1BeliefUpdate": {
                        "claim": "Mei left Willowbrook forever",
                        "source": "mei-herbalist",
                        "confidence": 1.0,
                        "verified": False,
                        "debunked": True,
                    },
                    "proposedEvent": {
                        "title": "Evening Tea & Story Circle",
                        "description": "Mei and Clara invite everyone for warm chamomile tea.",
                        "kind": "FESTIVAL",
                        "zoneId": "inn",
                        "durationMinutes": 90,
                    },
                }
            )
        return "Good to see you right here in Willowbrook, Mei!"

    sim.cognitive = VillageCognitiveClient(
        config=ModelRuntimeConfig("gemini-4-hydrogen", "global", "LOW", "test-proj", max_retries=0),
        generate_fn=group_gen,
    )

    # Multi-party 3-villager group roundtable
    turns = await sim.run_group_conversation([clara.id, mei.id, tariq.id], turns=3)
    assert len(turns) == 3
    assert {t.speaker_id for t in turns} == {clara.id, mei.id, tariq.id}

    # Rumor debunked -> Clara's directed trust in player penalized (-10); player -> Clara stays unchanged (v2.16)!
    from world_sim.living_world import get_directed_trust

    assert clara.beliefs[0].debunked is True
    assert get_directed_trust(player_edge_before, "clara-baker", "player") == trust_before - 10
    assert get_directed_trust(player_edge_before, "player", "clara-baker") == trust_before

    # Villager-initiated event created and capped at <= 1/day
    npc_events = [e for e in sim.active_events if e.event_id.startswith("evt-npc-")]
    assert len(npc_events) == 1
    assert npc_events[0].title == "Evening Tea & Story Circle"
    second_proposal = parse_npc_conversation_outcome(
        json.dumps(
            {
                "proposedEvent": {
                    "title": "Second Event Same Day",
                    "description": "Should be capped by 1/day rule.",
                    "kind": "FESTIVAL",
                    "zoneId": "town_square",
                    "durationMinutes": 60,
                }
            }
        )
    ).proposed_event
    assert sim._try_create_villager_event_locked(clara, second_proposal, 1, 600) is None

    # Guaranteed coreMemories consolidation even when next-day planner LLM returns empty blocks or fails
    def partial_plan_gen(_cfg: ModelRuntimeConfig, _sys: str, _usr: str) -> str:
        return json.dumps({"reflection": "Mei is happily running her apothecary.", "blocks": []})

    sim.cognitive = VillageCognitiveClient(
        config=ModelRuntimeConfig("gemini-4-hydrogen", "global", "LOW", "test-proj", max_retries=0),
        generate_fn=partial_plan_gen,
    )
    assert parse_next_day_schedule_plan(partial_plan_gen(sim.cognitive.config, "", "")) is not None
    replanned = await sim.run_next_day_replanning(new_day=2)
    assert set(replanned) >= {clara.id, mei.id, tariq.id}
    assert len(mei.core_memories) >= 1
    assert len(tariq.core_memories) >= 1


def test_p1_chronicle_polish_and_economy_production_trading() -> None:
    # Friendly names & dominant daytime weather & singular/plural grammar
    assert friendly_entity_name("clara-baker") == "Clara"
    assert friendly_entity_name("sa-world-sim-agent-nonprod") == "Rowan"
    assert friendly_entity_name("sa-bot@proj.iam.gserviceaccount.com") == "Rowan"

    edition = build_chronicle_edition(
        day=2,
        weather=WeatherState(condition=WeatherType.SUNNY, temperatureC=23),
        recent_dialogue=[
            DialogueTurn(
                turnId="t1",
                conversationId="c1",
                speakerId="clara-baker",
                speakerName="Clara",
                listenerId="nora-innkeeper",
                text="What a rainy afternoon!",
                gameMinute=800,
            )
        ],
        active_events=[],
        relationships=[
            RelationshipEdge(sourceId="clara-baker", targetId="nora-innkeeper", affinity=80, trust=80, label="Close Friend")
        ],
        bulletin_board=[
            BulletinPost(
                postId="p1",
                author="sa-world-sim-agent-nonprod",
                title="Baking Club",
                body="Meet at noon.",
            )
        ],
        day_weather_counts={WeatherType.SUNNY: 2, WeatherType.RAIN: 5},
    )
    assert "rain skies" in edition.summary
    assert "1 recorded exchange," in edition.summary
    assert "1 active town notice." in edition.summary
    assert any("Clara & Nora" in h for h in edition.highlights)
    assert any("posted by Rowan" in h for h in edition.highlights)

    # Real production & NPC-to-NPC trading
    villagers = {v.id: v for v in create_initial_villagers()}
    tariq = villagers["tariq-farmer"]
    clara = villagers["clara-baker"]
    tariq.inventory = {"wild_berries": 3}
    clara.inventory = {"rosemary_sourdough": 1}
    tariq.activity = ActivityType.WORKING
    tariq.current_zone = tariq.work_zone
    produced = produce_villager_work_item(tariq)
    assert produced == "wild_berries"
    assert tariq.inventory["wild_berries"] == 4

    # Cap at MAX_VILLAGER_ITEM_STOCK
    tariq.inventory["wild_berries"] = MAX_VILLAGER_ITEM_STOCK
    assert produce_villager_work_item(tariq) is None

    # Trade transfers 1 wild_berries from Tariq -> Clara (since Clara prefers wild_berries)
    trade = maybe_trade_between_villagers(tariq, clara)
    assert trade == ("Tariq", "Clara", "Wild Meadow Berries")
    assert tariq.inventory["wild_berries"] == MAX_VILLAGER_ITEM_STOCK - 1
    assert clara.inventory["wild_berries"] == 1


def test_agent_ergonomics_distances_history_scheduled_event_rbac_and_sandbox(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ENV", "local")
    monkeypatch.delenv("K_SERVICE", raising=False)
    monkeypatch.delenv("DIRECTOR_ALLOWED_EMAILS", raising=False)
    sim = VillageSimulation(repository=SqliteWorldRepository(":memory:"))
    app = create_app(simulation=sim, enable_background_loop=False)

    with TestClient(app) as client:
        # 1. villagerDistances & sleepingVillagerIds in observation
        obs = client.get("/api/v1/agent/observation").json()
        assert len(obs["villagerDistances"]) == 10
        px = obs["snapshot"]["playerAvatar"]["position"]["x"]
        py = obs["snapshot"]["playerAvatar"]["position"]["y"]
        for v in obs["snapshot"]["villagers"]:
            expected = abs(v["position"]["x"] - px) + abs(v["position"]["y"] - py)
            assert obs["villagerDistances"][v["id"]] == expected

        # 2. Scheduled 09:00 morning event when game clock is 02:00 (sleeping)
        sim.game_minute = 120
        for v in sim.villagers.values():
            v.activity = ActivityType.SLEEPING
        evt_res = client.post(
            "/api/v1/world/events",
            json={
                "title": "Morning Harvest Fair",
                "description": "Gather in Town Square at 09:00!",
                "kind": "FESTIVAL",
                "zoneId": "town_square",
                "durationMinutes": 90,
                "startMinute": 540,
            },
        )
        assert evt_res.status_code == 200
        evt_body = evt_res.json()
        assert evt_body["active"] is False
        assert evt_body["startMinute"] == 540
        assert active_schedule_block(sim.villagers["clara-baker"], 560).zone_id == ZoneId.TOWN_SQUARE

        # 3. Telemetry history export endpoint
        hist = client.get("/api/v1/agent/history")
        assert hist.status_code == 200
        hdata = hist.json()
        assert hdata["worldId"] == "willowbrook-v1"
        assert "adaptedSchedules" in hdata
        assert "beliefsByVillager" in hdata
        assert "coreMemoriesByVillager" in hdata

        # 4. Isolated sandbox world_id does not mutate primary world
        sb_res = client.post(
            "/api/v1/world/weather",
            headers={"X-World-Id": "qa-sandbox-1"},
            json={"condition": "THUNDERSTORM"},
        )
        assert sb_res.status_code == 200
        assert sb_res.json()["condition"] == "THUNDERSTORM"
        assert client.get("/api/v1/world/state").json()["weather"]["condition"] == "SUNNY"
        assert (
            client.get("/api/v1/world/state?world_id=qa-sandbox-1").json()["weather"]["condition"]
            == "THUNDERSTORM"
        )

        # Invalid world_id slug rejected with 400
        bad_sb = client.get("/api/v1/world/state?world_id=../etc/passwd")
        assert bad_sb.status_code == 400

        # 5. Optional DIRECTOR_ALLOWED_EMAILS RBAC guard
        monkeypatch.setenv("DIRECTOR_ALLOWED_EMAILS", "director@example.com")
        denied = client.post(
            "/api/v1/world/weather",
            headers={"x-local-dev-user": "guest@example.com"},
            json={"condition": "FOG"},
        )
        assert denied.status_code == 403

        allowed = client.post(
            "/api/v1/world/weather",
            headers={"x-local-dev-user": "director@example.com"},
            json={"condition": "FOG"},
        )
        assert allowed.status_code == 200
        assert allowed.json()["condition"] == "FOG"


def test_v21_parser_safety_eval_checks_pass(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("REQUIRE_LIVE_MODEL_ARMOR", raising=False)
    monkeypatch.delenv("ENV", raising=False)
    from evals.run_eval import run_v21_parser_safety_checks

    assert run_v21_parser_safety_checks() == (2, 2)
