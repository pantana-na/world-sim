"""v2.19 Deterministic Unit Tests: Sleeping-award mood sync, pair cooldown, producer names, truncation & repo resilience."""

from __future__ import annotations

import json
from typing import Any

from agents.village_agent.agent import ModelRuntimeConfig, VillageCognitiveClient
from world_sim.engine import PAIR_CONVERSATION_COOLDOWN_MINS, VillageSimulation
from world_sim.living_world import apply_valence_boost, truncate_clean
from world_sim.market_and_conflicts import create_initial_market, summarize_market_for_prompt
from world_sim.models import ActivityType, ScheduleBlock, TileCoord, ZoneId
from world_sim.repository import SqliteWorldRepository
from world_sim.roster import create_initial_villagers


def test_bug_v218_01_sleeping_award_boost_clears_stale_negative_mood() -> None:
    vs = {v.id: v for v in create_initial_villagers()}
    nora = vs["nora-innkeeper"]
    nora.activity = ActivityType.SLEEPING
    nora.needs.energy = 18
    nora.needs.hunger = 65
    nora.mood = "defiant"
    nora.emotion_valence = -27
    val = apply_valence_boost(nora, 25, floor=45)
    assert val == 45
    assert nora.mood == "content"


def test_truncate_clean_and_market_summary_includes_producer_names() -> None:
    long_txt = "Bought 47g exports (7g duty): Darius 2x Seasoned Oak Planks, Mateo 1x Smoked River Trout"
    out = truncate_clean(long_txt, 55)
    assert len(out) <= 55
    assert out.endswith("…")
    assert not out.endswith("Seaso…")  # broke at word boundary

    vs = {v.id: v for v in create_initial_villagers()}
    mkt = create_initial_market(vs)
    summary = summarize_market_for_prompt(mkt)
    assert "Rosemary Sourdough(Clara)=" in summary
    assert "Lantern Hearth Stew(Nora)=" in summary
    assert "Forged Iron Hinges(Bram)=" in summary


def test_pair_conversation_cooldown_blocks_immediate_same_pair_rehash() -> None:
    sim = VillageSimulation(
        repository=SqliteWorldRepository(":memory:"),
        cognitive_client=VillageCognitiveClient(
            config=ModelRuntimeConfig("gemini-4-hydrogen", "global", "LOW", "p"),
            generate_fn=lambda _c, _s, _u: "Hi!",
        ),
    )
    sim.speed = 1
    sim.day = 2
    sim.game_minute = 480
    clara = sim.villagers["clara-baker"]
    nora = sim.villagers["nora-innkeeper"]
    for v in sim.villagers.values():
        v.path = []
        v.needs.energy = 90
        v.needs.hunger = 90
        if v.id in ("clara-baker", "nora-innkeeper"):
            v.current_zone = ZoneId.TOWN_SQUARE
            v.activity = ActivityType.SOCIALIZING
            v.schedule = [
                ScheduleBlock(startMinute=0, endMinute=1440, zoneId=ZoneId.TOWN_SQUARE, activity=ActivityType.SOCIALIZING, description="Chat")
            ]
        else:
            v.activity = ActivityType.SLEEPING
            v.schedule = [
                ScheduleBlock(startMinute=0, endMinute=1440, zoneId=v.home_zone, activity=ActivityType.SLEEPING, description="Sleep")
            ]
    clara.position = TileCoord(x=10, y=10)
    nora.position = TileCoord(x=10, y=10)
    # Record a recent pair chat 150m ago (> 120m individual cooldown, < 300m pair cooldown)
    now_total = sim._total_minutes()
    clara.last_conversation_minute = now_total - 150
    nora.last_conversation_minute = now_total - 150
    sim._last_pair_conversation_minute[("clara-baker", "nora-innkeeper")] = now_total - 150
    pairs_blocked = sim.step_deterministic(ticks=1, persist=False)
    assert not any({"clara-baker", "nora-innkeeper"} == set(p) for p in pairs_blocked)

    # Once pair cooldown elapses (>= 300m), they can chat again!
    sim._last_pair_conversation_minute[("clara-baker", "nora-innkeeper")] = now_total - PAIR_CONVERSATION_COOLDOWN_MINS
    clara.position = TileCoord(x=10, y=10)
    nora.position = TileCoord(x=10, y=10)
    clara.path = []
    nora.path = []
    pairs_ok = sim.step_deterministic(ticks=1, persist=False)
    assert any({"clara-baker", "nora-innkeeper"} == set(p) for p in pairs_ok)


async def test_repo_resilience_on_list_memories_and_player_chat_append_dialogue(monkeypatch: Any) -> None:
    def _fake(_cfg: ModelRuntimeConfig, _s: str, _u: str) -> str:
        return json.dumps({"reply": "Still here despite the hiccup!", "mood": "content", "affinityDelta": 1, "trustDelta": 0})

    sim = VillageSimulation(
        repository=SqliteWorldRepository(":memory:"),
        cognitive_client=VillageCognitiveClient(generate_fn=_fake),
    )

    def _boom(*_a: Any, **_kw: Any) -> Any:
        raise TimeoutError("simulated firestore 5s timeout")

    monkeypatch.setattr(sim.repo, "list_memories", _boom)
    monkeypatch.setattr(sim.repo, "append_dialogue", _boom)

    mems = await sim.list_memories_cached("clara-baker", limit=10)
    assert mems == []

    resp = await sim.handle_player_chat("clara-baker", "How are loaves selling?", "tester@example.com")
    assert "hiccup" in resp.reply.text
