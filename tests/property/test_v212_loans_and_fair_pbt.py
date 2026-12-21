"""v2.12 Property-Based Tests (Hypothesis): Community Loan Coin Conservation & Harvest Fair Distinct Winners."""

from __future__ import annotations

from hypothesis import given, settings
from hypothesis import strategies as st

from world_sim.engine import VillageSimulation
from world_sim.market_and_conflicts import (
    maybe_issue_or_repay_community_loan,
    run_seasonal_harvest_fair,
)
from world_sim.repository import SqliteWorldRepository


@settings(max_examples=25)
@given(
    borrower_gold=st.integers(min_value=0, max_value=120),
    lender_gold=st.integers(min_value=60, max_value=200),
)
def test_pbt_community_loan_always_conserves_total_gold(borrower_gold: int, lender_gold: int) -> None:
    sim = VillageSimulation(repository=SqliteWorldRepository(":memory:"))
    sim.villagers["owen-librarian"].gold = borrower_gold
    sim.villagers["mei-herbalist"].gold = lender_gold
    total_before = sim.player_avatar.gold + sum(v.gold for v in sim.villagers.values())

    maybe_issue_or_repay_community_loan(
        villagers=sim.villagers,
        relationships=sim.relationships,
        loans=sim.community_loans,
        day=4,
    )
    assert sim.player_avatar.gold + sum(v.gold for v in sim.villagers.values()) == total_before
    assert all(v.gold >= 0 for v in sim.villagers.values())


@settings(max_examples=20)
@given(xps=st.lists(st.integers(min_value=0, max_value=50), min_size=10, max_size=10))
def test_pbt_harvest_fair_always_crowns_distinct_culinary_and_artisan_champions(xps: list[int]) -> None:
    sim = VillageSimulation(repository=SqliteWorldRepository(":memory:"))
    for v, xp in zip(sim.villagers.values(), xps, strict=True):
        v.craft_xp = xp
    res = run_seasonal_harvest_fair(
        villagers=sim.villagers,
        active_events=sim.active_events,
        bulletin_board=sim.bulletin_board,
        day=7,
        game_minute=840,
    )
    assert res.culinary_champion_id != res.artisan_champion_id
    assert res.culinary_champion_id in sim.villagers
    assert res.artisan_champion_id in sim.villagers
