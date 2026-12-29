"""v2.7 Unit Tests: Bakery/Inn Wholesale Artisan Circulation, Barter Meal Swaps,
5-5 Tie Compromise Tension Floor (BUG-V26-02), Villager Reputation & Organic Town Board Notices."""

from __future__ import annotations

from world_sim.civic_dynamics import execute_conflict_lobbying_or_town_vote
from world_sim.engine import VillageSimulation
from world_sim.market_and_conflicts import (
    create_initial_market,
    maybe_post_villager_town_notice,
    run_eatery_wholesale_orders,
    settle_villager_meal,
)
from world_sim.models import ZoneId
from world_sim.repository import SqliteWorldRepository
from world_sim.roster import create_initial_villagers


def test_wholesale_artisan_orders_conserve_gold_and_revive_low_cash_artisans() -> None:
    villagers = {v.id: v for v in create_initial_villagers()}
    market = create_initial_market(villagers)
    villagers["clara-baker"].gold = 350
    villagers["nora-innkeeper"].gold = 260
    villagers["mateo-fisher"].gold = 5
    villagers["mateo-fisher"].inventory["river_trout"] = 8
    villagers["tariq-farmer"].gold = 8
    villagers["tariq-farmer"].inventory["wild_berries"] = 8
    villagers["darius-carpenter"].gold = 12
    villagers["darius-carpenter"].inventory["oak_planks"] = 8
    villagers["owen-librarian"].gold = 10
    villagers["owen-librarian"].inventory["starlight_almanac"] = 8

    total_before = sum(v.gold for v in villagers.values()) + market.treasury_gold
    notes = run_eatery_wholesale_orders(
        villagers=villagers,
        market=market,
        conflicts=[],
        relationships=[],
        day=3,
        game_minute=720,
    )
    total_after = sum(v.gold for v in villagers.values()) + market.treasury_gold
    assert len(notes) >= 2
    assert total_before == total_after  # strict coin conservation!
    assert villagers["clara-baker"].gold < 350
    assert villagers["nora-innkeeper"].gold < 260
    assert villagers["mateo-fisher"].gold > 5 or villagers["owen-librarian"].gold > 10
    assert any(tx.kind == "WHOLESALE" for tx in market.trade_ledger)


def test_barter_swap_lets_cash_strapped_artisan_trade_craft_for_hot_meal() -> None:
    villagers = {v.id: v for v in create_initial_villagers()}
    market = create_initial_market(villagers)
    owen = villagers["owen-librarian"]
    nora = villagers["nora-innkeeper"]
    owen.current_zone = ZoneId.INN
    owen.gold = 2
    owen.needs.hunger = 20
    owen.inventory = {"starlight_almanac": 6}
    nora.inventory = {"hearth_stew": 5}
    gold_sum_before = owen.gold + nora.gold

    note = settle_villager_meal(
        villager=owen,
        villagers=villagers,
        market=market,
        day=4,
        game_minute=1140,
    )
    assert note is not None and "bartered" in note.lower()
    assert owen.needs.hunger >= 60
    assert owen.inventory["starlight_almanac"] == 5
    assert nora.inventory["starlight_almanac"] == 1
    assert owen.gold + nora.gold == gold_sum_before
    assert any(tx.kind == "BARTER" and tx.total_gold == 0 for tx in market.trade_ledger)


def test_bug_v26_02_tie_compromise_at_tension_100_cools_cleanly_to_28() -> None:
    sim = VillageSimulation(repository=SqliteWorldRepository(":memory:"))
    c = sim.conflicts[0]
    # Exact 5-5 deadlock at tension=100 -> balanced compromise must cool tension cleanly to <= 28!
    all_ids = list(sim.villagers.keys())
    c.side_a_ids = all_ids[:5]
    c.side_b_ids = all_ids[5:]
    c.tension = 100
    c.status = "ESCALATING"
    c.is_open_conflict = True
    res = execute_conflict_lobbying_or_town_vote(
        conflict=c,
        stance="compromise",
        note="Seek fair middle ground!",
        relationships=sim.relationships,
        villagers=sim.villagers,
        active_events=sim.active_events,
        day=5,
        game_minute=720,
    )
    assert res["status"] == "COMPROMISED"
    assert c.tension == 28
    assert c.is_open_conflict is False


def test_villager_authored_town_board_trade_ads_and_vote_notices_capped_at_2_per_day() -> None:
    sim = VillageSimulation(repository=SqliteWorldRepository(":memory:"))
    sim.villagers["mateo-fisher"].gold = 10
    sim.villagers["mateo-fisher"].inventory["river_trout"] = 8
    sim.villagers["elena-tailor"].gold = 15
    sim.villagers["elena-tailor"].inventory["linen_cloaks"] = 8
    sim.villagers["priya-potter"].gold = 18
    sim.villagers["priya-potter"].inventory["glazed_lanterns"] = 8

    posted = []
    for _ in range(4):
        p = maybe_post_villager_town_notice(
            villagers=sim.villagers,
            market=sim.market,
            conflicts=sim.conflicts,
            bulletin_board=sim.bulletin_board,
            day=3,
            game_minute=660,
        )
        if p is not None:
            posted.append(p)
    assert len(posted) == 2
    assert all("Shop Special" in p.title or "Civic Update" in p.title for p in posted)
