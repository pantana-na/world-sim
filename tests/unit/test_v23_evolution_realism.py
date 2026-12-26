"""Deterministic unit tests for World-Sim v2.3 evolution realism upgrades & bug fixes."""

from __future__ import annotations

import pytest

from world_sim.engine import VillageSimulation
from world_sim.living_world import (
    create_initial_bulletin,
    create_initial_relationships,
    create_scheduled_festival_event,
    pick_freshness_hook,
    seed_villager_inventories,
    upsert_villager_belief,
)
from world_sim.market_and_conflicts import (
    DISCRETIONARY_CASH_RESERVE,
    MAX_SECONDARY_STOCK,
    compute_opposing_faction_friction,
    consume_villager_daily_items,
    create_initial_conflicts,
    create_initial_market,
    evaluate_villager_wants,
    maybe_evaluate_organic_stance_shift,
    maybe_npc_market_trade,
    maybe_spawn_emergent_world_conflict,
    seed_villager_economy_and_wants,
    settle_villager_meal,
)
from world_sim.models import (
    BulletinPost,
    WeatherState,
    WeatherType,
    ZoneId,
)
from world_sim.roster import create_initial_villagers


def _setup_world():
    villagers = {v.id: v for v in create_initial_villagers()}
    seed_villager_inventories(villagers)
    seed_villager_economy_and_wants(villagers, day=1)
    market = create_initial_market(villagers)
    conflicts = create_initial_conflicts()
    rels = create_initial_relationships()
    return villagers, market, conflicts, rels


def test_secondary_stock_cap_and_cash_reserve_prevent_hoarding_spiral() -> None:
    villagers, market, conflicts, rels = _setup_world()
    bram = villagers["bram-blacksmith"]
    nora = villagers["nora-innkeeper"]
    bram.inventory["iron_hinges"] = 6
    nora.inventory["hearth_stew"] = 1  # cannot sell stew (<2)

    # Case 1: Nora already holds MAX_SECONDARY_STOCK (3) iron hinges -> refuses 4th hinge
    nora.gold = 120
    nora.inventory["iron_hinges"] = MAX_SECONDARY_STOCK
    note, _ = maybe_npc_market_trade(
        v1=bram, v2=nora, market=market, conflicts=conflicts, relationships=rels, day=2, game_minute=600
    )
    assert note is None
    assert nora.inventory["iron_hinges"] == MAX_SECONDARY_STOCK

    # Case 2: Nora has 0 hinges but only 45g (45 - 22 = 23 < DISCRETIONARY_CASH_RESERVE=35) -> skips discretionary buy
    nora.inventory.pop("iron_hinges", None)
    nora.gold = DISCRETIONARY_CASH_RESERVE + 10
    note2, _ = maybe_npc_market_trade(
        v1=bram, v2=nora, market=market, conflicts=conflicts, relationships=rels, day=2, game_minute=600
    )
    assert note2 is None
    assert nora.gold == DISCRETIONARY_CASH_RESERVE + 10


def test_evening_inn_meal_buys_hearth_stew_before_nibbling_pocket_berries() -> None:
    villagers, market, _, _ = _setup_world()
    bram = villagers["bram-blacksmith"]
    nora = villagers["nora-innkeeper"]
    bram.current_zone = ZoneId.INN
    bram.inventory["wild_berries"] = 2
    bram.needs.hunger = 30
    bram_start = bram.gold
    nora_start = nora.gold
    tr_start = market.treasury_gold

    msg = settle_villager_meal(
        villager=bram, villagers=villagers, market=market, day=3, game_minute=1140
    )
    assert msg is not None and "Lantern Hearth Stew" in msg
    assert bram.gold < bram_start
    assert nora.gold > nora_start
    assert bram.gold + nora.gold + market.treasury_gold == bram_start + nora_start + tr_start
    assert bram.inventory["wild_berries"] == 2  # preserved pocket berries and bought hot stew!


def test_daily_consumable_and_craft_usage_circulates_stock() -> None:
    villagers, _, _, _ = _setup_world()
    clara = villagers["clara-baker"]
    clara.inventory["chamomile_tea"] = 2
    clara.needs.energy = 60
    msg1 = consume_villager_daily_items(clara)
    assert msg1 is not None and "Chamomile Tea" in msg1
    assert clara.inventory["chamomile_tea"] == 1
    assert clara.needs.energy == 70

    clara.inventory.pop("chamomile_tea", None)
    clara.inventory["wild_berries"] = 2
    clara.inventory["rosemary_sourdough"] = 4
    # v2.29: wild_berries now boosts production inside produce_villager_work_item (not consume_villager_daily_items)
    from world_sim.living_world import produce_villager_work_item
    from world_sim.models import ActivityType

    clara.activity = ActivityType.WORKING
    clara.current_zone = clara.work_zone
    produce_villager_work_item(clara, day=2)
    assert clara.inventory["wild_berries"] == 1
    assert clara.inventory["rosemary_sourdough"] == 6  # +1 base + 1 input bonus


def test_emergent_low_cash_want_clears_after_recovery_and_can_retrigger() -> None:
    villagers, _, conflicts, _ = _setup_world()
    owen = villagers["owen-librarian"]
    owen.gold = 15
    evaluate_villager_wants(owen, conflicts, day=4)
    assert any(w.tier == "EMERGENT" and "Raise cash" in w.title for w in owen.wants)

    # Owen recovers to 114g -> emergent cash alert must be pruned cleanly!
    owen.gold = 114
    evaluate_villager_wants(owen, conflicts, day=7)
    assert not any(w.tier == "EMERGENT" and "Raise cash" in w.title for w in owen.wants)

    # If Owen dips again later, it can re-trigger cleanly
    owen.gold = 20
    evaluate_villager_wants(owen, conflicts, day=9)
    assert any(w.tier == "EMERGENT" and "Raise cash" in w.title for w in owen.wants)


def test_belief_entity_topic_superseding_prevents_duplicate_purse_beliefs() -> None:
    villagers, _, _, _ = _setup_world()
    clara = villagers["clara-baker"]
    upsert_villager_belief(
        clara,
        claim="Owen's purse is up to 127g now, so the bulletin is outdated",
        source="bram-blacksmith",
        confidence=0.8,
        verified=True,
        debunked=False,
        day=8,
    )
    upsert_villager_belief(
        clara,
        claim="Owen's purse is up to 175g now, so the bulletin is outdated",
        source="owen-librarian",
        confidence=0.95,
        verified=True,
        debunked=False,
        day=9,
    )
    assert len(clara.beliefs) == 1
    assert "175g" in clara.beliefs[0].claim
    assert clara.beliefs[0].day == 9


def test_rotating_scheduled_events_and_bulletin_freshness_window() -> None:
    titles = {
        evt.title
        for d in (2, 4, 6, 8, 10)
        if (evt := create_scheduled_festival_event(d)) is not None
    }
    assert len(titles) == 5, f"Expected 5 distinct even-day events, got {titles}"

    villagers, _, _, _ = _setup_world()
    stale_post = BulletinPost(
        postId="post-old",
        author="Visitor",
        title="Stale Day 4 Gossip",
        body="Owen has 13g!",
        zoneId=ZoneId.TOWN_SQUARE,
        day=4,
        gameMinute=300,
    )
    weather = WeatherState(condition=WeatherType.SUNNY, temperatureC=23, description="Sunny")
    # On Day 9 (age 5 > 2), stale bulletin must not be injected by pick_freshness_hook
    for seed in range(8):
        hook = pick_freshness_hook(
            villager=villagers["clara-baker"],
            weather=weather,
            active_events=[],
            bulletin_board=[stale_post],
            quests=[],
            turn_seed=seed,
            current_day=9,
        )
        assert "Stale Day 4 Gossip" not in hook
    # Fresh bulletin on Day 5 (age 1 <= 2) IS included
    fresh_hooks = [
        pick_freshness_hook(
            villager=villagers["clara-baker"],
            weather=weather,
            active_events=[],
            bulletin_board=[*create_initial_bulletin(), stale_post],
            quests=[],
            turn_seed=seed,
            current_day=5,
        )
        for seed in range(6)
    ]
    assert any("Stale Day 4 Gossip" in h for h in fresh_hooks)


def test_opposing_faction_friction_emergent_conflicts_and_organic_stance_shift() -> None:
    villagers, market, conflicts, rels = _setup_world()
    forge = next(c for c in conflicts if c.conflict_id == "conflict-major-forge")
    forge.tension = 85
    forge.status = "ESCALATING"

    # Opposing sides (Bram vs Mei) experience negative affinity drag when not de-escalating
    aff, trust, note = compute_opposing_faction_friction(
        v1_id="bram-blacksmith", v2_id="mei-herbalist", conflicts=conflicts, tension_delta=0
    )
    assert aff <= -6 and trust <= -4 and note is not None

    # De-escalating conversation gets 0 drag
    aff0, trust0, note0 = compute_opposing_faction_friction(
        v1_id="bram-blacksmith", v2_id="mei-herbalist", conflicts=conflicts, tension_delta=-5
    )
    assert (aff0, trust0, note0) == (0, 0, None)

    # Emergent conflict spawns deterministically on wealth gap (bounded <= 1/day)
    villagers["clara-baker"].gold = 190
    villagers["nora-innkeeper"].gold = 20
    em = maybe_spawn_emergent_world_conflict(
        villagers=villagers, market=market, conflicts=conflicts, day=4, emergent_created_today=0
    )
    assert em is not None and em.scope == "EMERGENT"
    # Second spawn same day blocked
    assert (
        maybe_spawn_emergent_world_conflict(
            villagers=villagers, market=market, conflicts=conflicts, day=4, emergent_created_today=1
        )
        is None
    )

    # Organic stance shift: cash-strapped neutral Nora joins side_b on escalating PRICING conflict
    nora = villagers["nora-innkeeper"]
    nora.gold = 20
    shifted = maybe_evaluate_organic_stance_shift(
        villager=nora, conflicts=conflicts, relationships=rels
    )
    assert shifted is True
    assert "nora-innkeeper" in forge.side_b_ids


@pytest.mark.asyncio
async def test_lock_safe_observation_and_history_async() -> None:
    engine = VillageSimulation()
    obs = await engine.get_agent_observation_async()
    hist = await engine.get_agent_history_async()
    assert obs.snapshot.day == 1
    assert hist.day == 1
    assert len(obs.snapshot.villagers) == 10
