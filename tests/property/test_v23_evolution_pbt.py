"""Generative Property-Based Tests (Hypothesis) for World-Sim v2.3 evolution invariants."""

from __future__ import annotations

from hypothesis import given, settings
from hypothesis import strategies as st

from world_sim.living_world import (
    create_initial_relationships,
    seed_villager_inventories,
    upsert_villager_belief,
)
from world_sim.market_and_conflicts import (
    MAX_SECONDARY_STOCK,
    consume_villager_daily_items,
    create_initial_conflicts,
    create_initial_market,
    evaluate_villager_wants,
    maybe_npc_market_trade,
    maybe_spawn_emergent_world_conflict,
    seed_villager_economy_and_wants,
)
from world_sim.roster import create_initial_villagers


@settings(max_examples=40, deadline=None)
@given(
    golds=st.lists(st.integers(min_value=0, max_value=240), min_size=10, max_size=10),
    days=st.lists(st.integers(min_value=1, max_value=10), min_size=3, max_size=8),
)
def test_pbt_v23_npc_trade_coin_conservation_and_stock_bounds(golds: list[int], days: list[int]) -> None:
    villagers = {v.id: v for v in create_initial_villagers()}
    seed_villager_inventories(villagers)
    seed_villager_economy_and_wants(villagers, day=1)
    for v, g in zip(villagers.values(), golds, strict=True):
        v.gold = g
    market = create_initial_market(villagers)
    conflicts = create_initial_conflicts()
    rels = create_initial_relationships()

    total_gold_start = sum(v.gold for v in villagers.values()) + market.treasury_gold
    vlist = list(villagers.values())
    for step, d in enumerate(days):
        v1 = vlist[step % len(vlist)]
        v2 = vlist[(step + 1) % len(vlist)]
        maybe_npc_market_trade(
            v1=v1, v2=v2, market=market, conflicts=conflicts, relationships=rels, day=d, game_minute=600 + step
        )
        consume_villager_daily_items(v1)
        evaluate_villager_wants(v1, conflicts, day=d)
        # Invariant 1: Exact coin conservation (including 5% sales tax transferred to Treasury in v2.29)
        assert sum(v.gold for v in villagers.values()) + market.treasury_gold == total_gold_start
        # Invariant 2: Non-negative gold and inventory
        for v in villagers.values():
            assert v.gold >= 0
            assert all(qty > 0 for qty in v.inventory.values())
            # Invariant 3: Recovered villagers (>=60g) never keep stale emergent cash wants
            if v.gold >= 60:
                assert not any(w.tier == "EMERGENT" and "Raise cash" in w.title for w in v.wants)


@settings(max_examples=30, deadline=None)
@given(
    amounts=st.lists(st.integers(min_value=1, max_value=300), min_size=2, max_size=6),
)
def test_pbt_v23_topic_belief_superseding_bounds_duplicates(amounts: list[int]) -> None:
    villagers = {v.id: v for v in create_initial_villagers()}
    clara = villagers["clara-baker"]
    for idx, amt in enumerate(amounts):
        upsert_villager_belief(
            clara,
            claim=f"Owen's purse is at {amt}g according to the town bulletin",
            source="bram-blacksmith",
            confidence=0.85,
            verified=True,
            debunked=False,
            day=idx + 1,
        )
    # Superseding must keep at most 1 belief for Owen's purse topic
    assert len(clara.beliefs) == 1
    assert f"{amounts[-1]}g" in clara.beliefs[0].claim


@settings(max_examples=30, deadline=None)
@given(
    rich_gold=st.integers(min_value=165, max_value=300),
    poor_gold=st.integers(min_value=0, max_value=30),
)
def test_pbt_v23_emergent_conflict_cap_never_exceeded(rich_gold: int, poor_gold: int) -> None:
    villagers = {v.id: v for v in create_initial_villagers()}
    seed_villager_inventories(villagers)
    seed_villager_economy_and_wants(villagers, day=1)
    market = create_initial_market(villagers)
    conflicts = create_initial_conflicts()
    villagers["clara-baker"].gold = rich_gold
    villagers["nora-innkeeper"].gold = poor_gold

    for day in range(1, 6):
        maybe_spawn_emergent_world_conflict(
            villagers=villagers, market=market, conflicts=conflicts, day=day, emergent_created_today=0
        )
    active_em = [c for c in conflicts if c.scope == "EMERGENT" and c.status in ("ACTIVE", "ESCALATING")]
    assert len(active_em) <= 2
    assert MAX_SECONDARY_STOCK == 3
