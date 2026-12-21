"""v2.2 Generative Property-Based Tests (Hypothesis): Gold/Item Conservation, Market Bounds, Conflicts & Slivers."""

from __future__ import annotations

import json

from hypothesis import given, settings
from hypothesis import strategies as st

from agents.village_agent.agent import parse_conversation_reaction
from world_sim.living_world import ITEM_CATALOG, seed_villager_inventories, tick_villager_needs
from world_sim.market_and_conflicts import (
    apply_conflict_tension_delta,
    create_initial_conflicts,
    create_initial_market,
    execute_coin_trade,
    recompute_market_prices,
    seed_villager_economy_and_wants,
)
from world_sim.models import ActivityType, ScheduleMutation, WeatherState, WeatherType, ZoneId
from world_sim.roster import create_initial_villagers
from world_sim.schedule_planner import apply_same_day_schedule_mutation


@settings(max_examples=40)
@given(
    trade_steps=st.lists(
        st.tuples(
            st.integers(min_value=0, max_value=5),
            st.integers(min_value=0, max_value=5),
            st.sampled_from([item.item_id for item in ITEM_CATALOG]),
            st.integers(min_value=1, max_value=3),
        ),
        min_size=1,
        max_size=20,
    ),
    weather_cond=st.sampled_from(list(WeatherType)),
)
def test_pbt_coin_trades_strictly_conserve_gold_items_and_price_bounds(
    trade_steps: list[tuple[int, int, str, int]],
    weather_cond: WeatherType,
) -> None:
    villagers = {v.id: v for v in create_initial_villagers()}
    seed_villager_inventories(villagers)
    seed_villager_economy_and_wants(villagers)
    market = create_initial_market(villagers)
    vids = list(villagers.keys())

    initial_total_gold = sum(v.gold for v in villagers.values())
    initial_total_items = sum(sum(v.inventory.values()) for v in villagers.values())

    for b_idx, s_idx, item_id, qty in trade_steps:
        if b_idx == s_idx:
            continue
        buyer = villagers[vids[b_idx]]
        seller = villagers[vids[s_idx]]
        try:
            nb, ns, _tx = execute_coin_trade(
                market=market,
                buyer_id=buyer.id,
                buyer_gold=buyer.gold,
                buyer_inv=buyer.inventory,
                seller_id=seller.id,
                seller_gold=seller.gold,
                seller_inv=seller.inventory,
                item_id=item_id,
                quantity=qty,
                day=1,
                game_minute=600,
                kind="NPC_TRADE",
            )
            buyer.gold = nb
            seller.gold = ns
        except ValueError:
            pass
        recompute_market_prices(market, villagers, WeatherState(condition=weather_cond), [])

    assert sum(v.gold for v in villagers.values()) == initial_total_gold
    assert sum(sum(v.inventory.values()) for v in villagers.values()) == initial_total_items
    for v in villagers.values():
        assert v.gold >= 0
        for count in v.inventory.values():
            assert count >= 0
    for quote in market.prices.values():
        assert quote.min_price <= quote.current_price <= quote.max_price


@settings(max_examples=40)
@given(
    deltas=st.lists(st.integers(min_value=-100, max_value=100), min_size=1, max_size=25),
)
def test_pbt_conflict_tension_always_clamped_and_valid_status(deltas: list[int]) -> None:
    conflict = create_initial_conflicts()[0]
    for d in deltas:
        apply_conflict_tension_delta(conflict, delta=d, day=2)
        assert 0 <= conflict.tension <= 100
        assert conflict.status in {"DORMANT", "ACTIVE", "ESCALATING", "COMPROMISED", "RESOLVED"}


@settings(max_examples=40)
@given(
    start_min=st.integers(min_value=360, max_value=1350),
    dur=st.integers(min_value=15, max_value=180),
    zone=st.sampled_from(list(ZoneId)),
)
def test_pbt_universal_sliver_absorption_preserves_15m_min_block_invariant(
    start_min: int,
    dur: int,
    zone: ZoneId,
) -> None:
    clara = create_initial_villagers()[0]
    mut = ScheduleMutation(
        startMinute=start_min,
        endMinute=min(1440, start_min + dur),
        zoneId=zone,
        activity=ActivityType.SOCIALIZING,
        description="Dynamic village gathering",
        reason="Test event",
    )
    updated, _ = apply_same_day_schedule_mutation(
        clara.schedule, mut, start_min, absorb_leading_sliver=True
    )
    assert updated[0].start_minute == 0
    assert updated[-1].end_minute == 1440
    for blk in updated:
        assert (blk.end_minute - blk.start_minute) >= 15


@settings(max_examples=40)
@given(
    td=st.integers(min_value=-500, max_value=500),
    sat=st.integers(min_value=-200, max_value=300),
    activity=st.sampled_from(list(ActivityType)),
    step=st.integers(min_value=1, max_value=30),
)
def test_pbt_v22_parser_clamping_and_circadian_needs_bounds(
    td: int,
    sat: int,
    activity: ActivityType,
    step: int,
) -> None:
    parsed = parse_conversation_reaction(
        json.dumps(
            {
                "reply": "We should settle this price fairly.",
                "tensionDelta": td,
                "goalUpdate": {"title": "Earn fair coin", "category": "WEALTH", "status": "ACTIVE", "satisfaction": sat},
            }
        )
    )
    assert -20 <= parsed.tension_delta <= 20
    assert parsed.goal_update is not None
    assert 0 <= parsed.goal_update.satisfaction <= 100

    v = create_initial_villagers()[0]
    v.activity = activity
    tick_villager_needs(v, step)
    assert 0 <= v.needs.energy <= 100
    assert 0 <= v.needs.hunger <= 100
    assert 0 <= v.needs.social <= 100
    assert 0 <= v.needs.inspiration <= 100
