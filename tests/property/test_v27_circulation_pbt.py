"""v2.7 Property-Based Tests (Hypothesis): Strict Gold Conservation Under Wholesale Orders & Barter."""

from __future__ import annotations

from hypothesis import given, settings
from hypothesis import strategies as st

from world_sim.market_and_conflicts import create_initial_market, run_eatery_wholesale_orders
from world_sim.roster import create_initial_villagers


@given(
    clara_gold=st.integers(min_value=130, max_value=500),
    nora_gold=st.integers(min_value=130, max_value=500),
    artisan_gold=st.integers(min_value=0, max_value=80),
)
@settings(max_examples=40, deadline=None)
def test_pbt_wholesale_orders_strictly_conserve_gold_and_keep_balances_nonnegative(
    clara_gold: int,
    nora_gold: int,
    artisan_gold: int,
) -> None:
    villagers = {v.id: v for v in create_initial_villagers()}
    for vid, v in villagers.items():
        if vid == "clara-baker":
            v.gold = clara_gold
        elif vid == "nora-innkeeper":
            v.gold = nora_gold
        else:
            v.gold = artisan_gold
    market = create_initial_market(villagers)
    before = sum(v.gold for v in villagers.values())

    run_eatery_wholesale_orders(
        villagers=villagers,
        market=market,
        conflicts=[],
        relationships=[],
        day=2,
        game_minute=720,
    )

    after = sum(v.gold for v in villagers.values())
    assert before == after
    assert all(v.gold >= 0 for v in villagers.values())
    assert all(0 <= v.reputation <= 100 for v in villagers.values())
