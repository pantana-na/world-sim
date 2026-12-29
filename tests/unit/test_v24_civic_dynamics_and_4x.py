"""Deterministic unit tests for World-Sim v2.4: Dynamic Reset Scenarios, Holistic Emotions,
Behavior Detours, Conflict<->Relationship Coupling, OPEN_CONFLICT, Boycotts, Town Votes & 4x-Speed Invariance."""

from __future__ import annotations

import pytest

from world_sim.civic_dynamics import (
    HOSTILE_AFFINITY_THRESHOLD,
    OPEN_CONFLICT_TENSION_THRESHOLD,
    apply_llm_generated_scenario,
    compute_emotion_objective_behavior_detour,
    compute_holistic_emotion,
    evaluate_trade_relationship_policy,
    execute_conflict_lobbying_or_town_vote,
    generate_dynamic_scenario_fallback,
    sync_conflict_crisis_and_consequences,
)
from world_sim.engine import VillageSimulation
from world_sim.living_world import adjust_relationship
from world_sim.market_and_conflicts import recompute_market_prices
from world_sim.models import ActivityType, WeatherState, WeatherType, ZoneId
from world_sim.repository import SqliteWorldRepository


@pytest.mark.asyncio
async def test_dynamic_scenario_generation_on_world_reset_never_repeats_previous() -> None:
    sim = VillageSimulation(repository=SqliteWorldRepository(":memory:"))
    initial_titles = {c.title for c in sim.conflicts}
    snap1 = await sim.reset_world_async()
    titles1 = {c.title for c in snap1.conflicts}
    assert len(snap1.conflicts) == 3
    assert titles1 != initial_titles

    snap2 = await sim.reset_world_async()
    titles2 = {c.title for c in snap2.conflicts}
    assert len(snap2.conflicts) == 3
    assert titles2 != titles1

    # LLM scenario validator accepts clean JSON & rejects malformed
    assert apply_llm_generated_scenario(sim.villagers, {"conflicts": []}) is None
    valid_llm = {
        "conflicts": [
            {
                "title": "Bridge Toll Debate",
                "description": "Tolls vs free crossing.",
                "category": "PRICING",
                "sideALabel": "Add Toll",
                "sideBLabel": "Free Crossing",
                "sideAIds": ["bram-blacksmith"],
                "sideBIds": ["tariq-farmer"],
                "tension": 50,
            },
            {
                "title": "Bakery Chimney Smoke",
                "description": "Smoke near library windows.",
                "category": "ZONING",
                "sideALabel": "Keep Baking",
                "sideBLabel": "Add Filter",
                "sideAIds": ["clara-baker"],
                "sideBIds": ["owen-librarian"],
                "tension": 45,
            },
            {
                "title": "Apothecary Tea Formula",
                "description": "Shared herbs vs exclusive recipe.",
                "category": "RESOURCE",
                "sideALabel": "Exclusive Craft",
                "sideBLabel": "Open Blend",
                "sideAIds": ["mei-herbalist"],
                "sideBIds": ["nora-innkeeper"],
                "tension": 48,
            },
        ],
        "villagerGoals": {
            "clara-baker": {
                "coreInterests": ["Bake dusk tarts", "Grow square trade"],
                "coreGoalTitle": "Save 160g for brass ovens",
                "coreGoalCategory": "WEALTH",
                "targetGold": 160,
            }
        },
    }
    parsed = apply_llm_generated_scenario(sim.villagers, valid_llm, day=1)
    assert parsed is not None and len(parsed) == 3
    assert any("brass ovens" in w.title for w in sim.villagers["clara-baker"].wants)


def test_holistic_emotion_engine_prevents_always_happy_villagers() -> None:
    sim = VillageSimulation(repository=SqliteWorldRepository(":memory:"))
    tariq = sim.villagers["tariq-farmer"]
    tariq.needs.hunger = 8  # Starving!
    mood, valence, drivers = compute_holistic_emotion(
        villager=tariq,
        conflicts=sim.conflicts,
        relationships=sim.relationships,
        llm_mood_hint="excited",  # Must NOT override starving villager to excited!
    )
    assert mood == "hungry"
    assert valence < 0
    assert any("Hungry" in d for d in drivers)

    # OPEN_CONFLICT + nearby Hostile enemy -> angry/defiant negative valence
    bram = sim.villagers["bram-blacksmith"]
    bram.needs.hunger = 80
    bram.needs.energy = 80
    forge = next(c for c in sim.conflicts if c.conflict_id == "conflict-major-forge")
    forge.tension = 95
    forge.status = "ESCALATING"
    forge.is_open_conflict = True
    adjust_relationship(sim.relationships, "bram-blacksmith", "tariq-farmer", delta_affinity=-60, delta_trust=-30)
    mood2, val2, drivers2 = compute_holistic_emotion(
        villager=bram,
        conflicts=sim.conflicts,
        relationships=sim.relationships,
        nearby_villager_ids=["tariq-farmer"],
        llm_mood_hint="happy",
    )
    assert mood2 in ("angry", "defiant", "bitter")
    assert val2 <= -28  # v2.31: near_hostile + OPEN_CONFLICT cap softened from -35 to -28
    assert any("OPEN CONFLICT" in d for d in drivers2)


def test_emotion_objective_relationship_behavior_detours() -> None:
    sim = VillageSimulation(repository=SqliteWorldRepository(":memory:"))
    bram = sim.villagers["bram-blacksmith"]
    tariq = sim.villagers["tariq-farmer"]
    bram.current_zone = ZoneId.TOWN_SQUARE
    tariq.current_zone = ZoneId.TOWN_SQUARE
    bram.activity = ActivityType.SOCIALIZING
    adjust_relationship(sim.relationships, "bram-blacksmith", "tariq-farmer", delta_affinity=-40, delta_trust=-20)

    # Rival/Hostile avoidance relocates Bram away from Tariq!
    applied, reason = compute_emotion_objective_behavior_detour(
        villager=bram,
        conflicts=sim.conflicts,
        relationships=sim.relationships,
        same_zone_villagers=[bram, tariq],
        cur_min=660,
    )
    assert applied is True and reason is not None and "Avoiding rival" in reason

    # Frustrated WEALTH want triggers extra work shift detour
    owen = sim.villagers["owen-librarian"]
    owen.current_zone = ZoneId.PARK
    owen.activity = ActivityType.IDLE
    for w in owen.wants:
        if w.category == "WEALTH":
            w.status = "FRUSTRATED"
    applied2, reason2 = compute_emotion_objective_behavior_detour(
        villager=owen,
        conflicts=sim.conflicts,
        relationships=sim.relationships,
        same_zone_villagers=[owen],
        cur_min=720,
    )
    assert applied2 is True and reason2 is not None and "Objective-driven hustle" in reason2


def test_trade_boycotts_hostile_embargo_surcharges_ally_discounts_and_open_conflict_crisis() -> None:
    sim = VillageSimulation(repository=SqliteWorldRepository(":memory:"))

    # 1. Close Friend -> -15% Ally Discount for player
    adjust_relationship(sim.relationships, "player", "clara-baker", delta_affinity=60, delta_trust=30)
    ok, price, reason = evaluate_trade_relationship_policy(
        buyer_id="player",
        seller_id="clara-baker",
        item_id="rosemary_sourdough",
        base_unit_price=20,
        conflicts=sim.conflicts,
        relationships=sim.relationships,
        is_player_trade=True,
    )
    assert ok is True and price == 17 and reason is not None and "-15%" in reason

    # 2. Rival -> +30% Player Grudge Surcharge, and NPC-to-NPC Boycott!
    adjust_relationship(sim.relationships, "player", "bram-blacksmith", delta_affinity=-35, delta_trust=-20)
    ok_r, price_r, reason_r = evaluate_trade_relationship_policy(
        buyer_id="player",
        seller_id="bram-blacksmith",
        item_id="iron_hinges",
        base_unit_price=20,
        conflicts=sim.conflicts,
        relationships=sim.relationships,
        is_player_trade=True,
    )
    assert ok_r is True and price_r == 26 and reason_r is not None and "+30%" in reason_r

    # 3. Hostile (<= -35) -> Full Shop Lockout/Embargo even for Player!
    adjust_relationship(sim.relationships, "player", "bram-blacksmith", delta_affinity=-30, delta_trust=-10)
    ok_h, _, reason_h = evaluate_trade_relationship_policy(
        buyer_id="player",
        seller_id="bram-blacksmith",
        item_id="iron_hinges",
        base_unit_price=20,
        conflicts=sim.conflicts,
        relationships=sim.relationships,
        is_player_trade=True,
    )
    assert ok_h is False and reason_h is not None and "Embargoed" in reason_h

    # 4. OPEN_CONFLICT (>= 90) -> Public Showdown event + +25% Crisis Shock + Faction Embargo!
    forge = next(c for c in sim.conflicts if c.conflict_id == "conflict-major-forge")
    forge.tension = OPEN_CONFLICT_TENSION_THRESHOLD
    forge.status = "ESCALATING"
    spawned = sync_conflict_crisis_and_consequences(
        conflicts=sim.conflicts,
        relationships=sim.relationships,
        market=sim.market,
        villagers=sim.villagers,
        active_events=sim.active_events,
        bulletin_board=sim.bulletin_board,
        day=3,
        game_minute=720,
    )
    assert forge.is_open_conflict is True and forge.crisis_level == "OPEN_CONFLICT"
    assert any("Public Showdown" in e.title for e in spawned)
    ok_oc, _, reason_oc = evaluate_trade_relationship_policy(
        buyer_id="mei-herbalist",
        seller_id="bram-blacksmith",
        item_id="iron_hinges",
        base_unit_price=20,
        conflicts=sim.conflicts,
        relationships=sim.relationships,
        is_player_trade=False,
    )
    assert ok_oc is False and reason_oc is not None and "OPEN CONFLICT" in reason_oc

    # Crisis supply shock lifts disputed iron hinges price
    recompute_market_prices(
        sim.market, sim.villagers, WeatherState(condition=WeatherType.SUNNY), sim.active_events, sim.conflicts
    )
    assert sim.market.prices["iron_hinges"].current_price > sim.market.prices["iron_hinges"].base_price


def test_realistic_lobbying_flip_flop_penalty_and_democratic_town_vote_resolution() -> None:
    sim = VillageSimulation(repository=SqliteWorldRepository(":memory:"))
    forge = next(c for c in sim.conflicts if c.conflict_id == "conflict-major-forge")
    # Lobby Side A first, then flip to Side B -> triggers Flip-Flop trust penalty!
    res1 = execute_conflict_lobbying_or_town_vote(
        conflict=forge,
        stance="side_a",
        note="Backing Bram!",
        relationships=sim.relationships,
        villagers=sim.villagers,
        active_events=sim.active_events,
        day=2,
        game_minute=600,
    )
    assert res1["flipFlopPenaltyApplied"] is False
    bram_trust_before = sim._find_relationship_edge("player", "bram-blacksmith").trust  # type: ignore[union-attr]
    res2 = execute_conflict_lobbying_or_town_vote(
        conflict=forge,
        stance="side_b",
        note="Actually backing Mei and Tariq!",
        relationships=sim.relationships,
        villagers=sim.villagers,
        active_events=sim.active_events,
        day=2,
        game_minute=660,
    )
    assert res2["flipFlopPenaltyApplied"] is True
    bram_trust_after = sim._find_relationship_edge("player", "bram-blacksmith").trust  # type: ignore[union-attr]
    assert bram_trust_after < bram_trust_before

    # Stack Side B strict majority (6 of 10 villagers vs Bram = 1) -> Town Vote resolves with Side B winning!
    forge.side_b_ids.extend(["owen-librarian", "elena-tailor", "mateo-fisher", "priya-potter"])
    forge.tension = 85
    vote_res = execute_conflict_lobbying_or_town_vote(
        conflict=forge,
        stance="compromise",
        note="Let the village decide!",
        relationships=sim.relationships,
        villagers=sim.villagers,
        active_events=sim.active_events,
        day=3,
        game_minute=720,
    )
    assert vote_res["status"] == "RESOLVED"
    assert vote_res["winningSide"] == "side_b"
    assert sum(vote_res["voteTallies"].values()) == 10
    assert forge.policy_effect is not None
    # Winners (Mei/Tariq) boosted + proud; Loser (Bram) frustrated/bitter!
    assert sim.villagers["mei-herbalist"].emotion_valence > sim.villagers["bram-blacksmith"].emotion_valence
    assert sim.villagers["bram-blacksmith"].emotion_valence < 0


def test_4x_speed_invariant_meals_and_overnight_sleep_guard() -> None:
    sim = VillageSimulation(repository=SqliteWorldRepository(":memory:"))
    sim.speed = 4
    # Simulate a full 24-hour cycle at 4x speed (360 ticks * 4 min = 1440 min)
    for _ in range(360):
        pairs = sim.step_deterministic(ticks=1, persist=False)
        # Overnight sleep guard: zero NPC pairs spawned between 23:15 and 05:30!
        if sim.game_minute >= 1395 or sim.game_minute < 330:
            assert pairs == []

    # At 4x speed, villagers must NOT starve to 0 hunger across the day!
    assert all(v.needs.hunger >= 25 for v in sim.villagers.values())
    assert HOSTILE_AFFINITY_THRESHOLD == -35
    # Fallback generator produces valid 3-conflict scenarios
    c_list, arc_id = generate_dynamic_scenario_fallback(sim.villagers, seed=42)
    assert len(c_list) == 3 and arc_id.startswith("arc-")
