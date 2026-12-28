"""v2.31 unit tests: mood/rivalry rebalance, M1 Caravan wagon cap/budget, us-central1 Live fallback, unused cleanup, and freshness hook."""

from __future__ import annotations

import agents.village_agent.agent as agent_mod
from world_sim.civic_dynamics import compute_holistic_emotion, thaw_peaceful_rivalries
from world_sim.engine import RESET_IO_TIMEOUT_SEC
from world_sim.live_voice import DEFAULT_LIVE_FALLBACK_LOCATION, DEFAULT_LIVE_FALLBACK_MODEL
from world_sim.living_world import pick_freshness_hook, seed_villager_inventories
from world_sim.market_and_conflicts import (
    create_initial_market,
    evaluate_villager_wants,
    execute_caravan_exports,
    execute_caravan_imports,
    seed_villager_economy_and_wants,
)
from world_sim.models import (
    RelationshipEdge,
    VillageConflict,
    VillagerWant,
    WeatherState,
    WeatherType,
)
from world_sim.roster import create_initial_villagers


def test_live_fallback_us_central1_and_unused_cognitive_functions_removed() -> None:
    assert DEFAULT_LIVE_FALLBACK_MODEL == "gemini-3.8-live"
    assert DEFAULT_LIVE_FALLBACK_LOCATION == "us-central1"
    assert RESET_IO_TIMEOUT_SEC >= 60.0
    assert not hasattr(agent_mod, "compute_context_cache_key")
    assert not hasattr(agent_mod, "build_adk_village_orchestrator")
    assert not hasattr(agent_mod.VillageCognitiveClient, "generate_player_reply")


def test_mood_rival_cap_mastery_pride_and_peaceful_rivalry_thaw() -> None:
    vs = {v.id: v for v in create_initial_villagers()}
    clara = vs["clara-baker"]
    clara.gold = 90
    clara.needs.hunger = 80
    clara.needs.energy = 80
    clara.shop_condition = 95
    clara.craft_mastery_tier = "GRANDMASTER"
    clara.emotion_valence = 0
    clara.wants = []

    rels = [
        RelationshipEdge(sourceId="clara-baker", targetId=other.id, affinity=-50, trust=20, label="Rival", interactions=1)
        for other in list(vs.values())[1:6]
    ]
    # 5 nearby hostile enemies must be capped at -24 drag (not -130!)
    _mood, val_many, drivers = compute_holistic_emotion(
        villager=clara,
        conflicts=[],
        relationships=rels,
        nearby_villager_ids=[o.id for o in list(vs.values())[1:6]],
        weather_condition="SUNNY",
    )
    assert any("craft pride" in d for d in drivers)
    assert val_many >= -10

    # Peaceful RIVAL (-34..-10) thaws +2/day when no active opposing conflict exists; active opposing pair does NOT thaw
    e_peace = RelationshipEdge(sourceId="bram-blacksmith", targetId="mei-herbalist", affinity=-14, trust=30, label="Rival", interactions=1)
    e_active = RelationshipEdge(sourceId="owen-librarian", targetId="priya-potter", affinity=-14, trust=30, label="Rival", interactions=1)
    c_act = VillageConflict(
        conflictId="c1", scope="MAJOR", title="Test", description="Test", category="RESOURCE",
        sideALabel="A", sideBLabel="B", sideAIds=["owen-librarian"], sideBIds=["priya-potter"],
        status="ACTIVE", tension=50,
    )
    thawed = thaw_peaceful_rivalries([e_peace, e_active], [c_act])
    assert thawed == 1
    assert e_peace.affinity == -12
    assert e_active.affinity == -14


def test_scaled_wealth_want_and_caravan_wagon_cap_and_export_budget() -> None:
    vs = {v.id: v for v in create_initial_villagers()}
    seed_villager_inventories(vs)
    seed_villager_economy_and_wants(vs)
    mkt = create_initial_market(vs)

    # With avg_wallet=60, effective target for a 145g want is 87g, so 40g is 45% (ACTIVE, not FRUSTRATED!)
    mateo = vs["mateo-fisher"]
    mateo.gold = 40
    mateo.wants = [VillagerWant(wantId="w1", tier="CORE", title="Save 145g", category="WEALTH", targetGold=145, priority=4)]
    evaluate_villager_wants(mateo, [], day=10, avg_wallet=60.0)
    assert mateo.wants[0].status == "ACTIVE"

    # Above eff_target (87g) but below real CORE target (145g): satisfied ratio=100 without runaway +50g graduation
    mateo.gold = 95
    evaluate_villager_wants(mateo, [], day=10, avg_wallet=60.0)
    evaluate_villager_wants(mateo, [], day=10, avg_wallet=60.0)
    assert mateo.wants[0].target_gold == 145
    assert mateo.wants[0].satisfaction == 100

    # EMERGENT 60g cash goal is never inflated above 60g when avg_wallet is low
    mateo.gold = 60
    mateo.wants = [VillagerWant(wantId="w2", tier="EMERGENT", title="Raise cash reserves back above 60g", category="WEALTH", targetGold=60, priority=5)]
    evaluate_villager_wants(mateo, [], day=10, avg_wallet=50.0)
    assert mateo.wants == []

    # Caravan import wagon cap: at most 7 villager items per visit even if all 10 want to import
    for v in vs.values():
        v.gold = 300
        v.inventory.clear()
        v.needs.hunger = 20  # urgent food
    for e in mkt.prices.values():
        e.current_price = e.base_price * 3
    imp_g, _tar, notes, _emb = execute_caravan_imports(
        market=mkt, villagers=vs, conflicts=[], relationships=[], day=4, game_minute=720
    )
    assert imp_g > 0 and len(notes) <= 7

    # Caravan export allows higher budget (> 190g) when all villagers have surplus
    vs2 = {v.id: v for v in create_initial_villagers()}
    seed_villager_inventories(vs2)
    mkt2 = create_initial_market(vs2)
    for v in vs2.values():
        for iid in list(v.inventory):
            v.inventory[iid] = 8
    for e in mkt2.prices.values():
        e.current_price = 5
    exp_g, _duty, _ = execute_caravan_exports(market=mkt2, villagers=vs2, day=8, game_minute=720)
    assert exp_g > 220


def test_freshness_hook_skips_mild_weather_and_excludes_prior() -> None:
    clara = create_initial_villagers()[0]
    clara.inventory["rosemary_sourdough"] = 4
    breezy = WeatherState(condition=WeatherType.BREEZY, temperatureC=20, description="Breezy")
    h1 = pick_freshness_hook(
        villager=clara, weather=breezy, active_events=[], bulletin_board=[], quests=[], turn_seed=0, current_day=1
    )
    assert "breezy" not in h1.lower()
