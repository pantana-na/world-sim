"""v2.23 Deterministic Unit Tests: Chronicle midnight count, Artisan scoring, Treasury reserve & wholesale balance."""

from __future__ import annotations

from world_sim.engine import VillageSimulation
from world_sim.market_and_conflicts import (
    apply_daily_fiscal_policy_and_sinks,
    contribute_to_project,
    create_initial_market,
    maybe_award_seasonal_craft_champion,
    run_eatery_wholesale_orders,
    seed_villager_economy_and_wants,
)
from world_sim.models import (
    BulletinPost,
    ChronicleEdition,
    CooperativeProject,
    RelationshipEdge,
    TradeTransaction,
    WeatherType,
)
from world_sim.repository import SqliteWorldRepository
from world_sim.roster import create_initial_villagers


def test_bug_v222_01_late_midnight_turn_patches_prior_chronicle_not_next_day() -> None:
    sim = VillageSimulation(repository=SqliteWorldRepository(":memory:"))
    sim.day = 16
    sim._day_dialogue_count = 3
    sim.chronicle = [
        ChronicleEdition(
            day=15,
            headline="Day 15 Edition",
            summary="Yesterday brought clear skies (20C), 1 recorded exchange, 2 new posted, and 5 active town notices.",
            highlights=[],
            weatherSummary="CLEAR",
        )
    ]

    # Turn started on Day 15 completes after midnight rollover to Day 16 -> updates Day 15 Chronicle, NOT Day 16 count!
    sim._record_dialogue_count_locked(15, 1)
    assert sim._day_dialogue_count == 3
    assert "2 recorded exchanges" in sim.chronicle[0].summary

    # Same-day turn increments Day 16 normally
    sim._record_dialogue_count_locked(16, 2)
    assert sim._day_dialogue_count == 5
    assert "2 recorded exchanges" in sim.chronicle[0].summary


def test_bug_v222_02_artisan_excludes_meals_and_penalizes_repeat_winner() -> None:
    vs = {v.id: v for v in create_initial_villagers()}
    for v in vs.values():
        v.reputation = 50
        v.craft_xp = 5
        v.gold = 100
    nora = vs["nora-innkeeper"]
    priya = vs["priya-potter"]
    bram = vs["bram-blacksmith"]
    mkt = create_initial_market(vs)
    mkt.treasury_gold = 35  # >= 18g floor + 10g Artisan prize (v2.28)

    # Give Nora 15 MEAL sales (should be ignored!) and Priya 3 WHOLESALE craft sales + higher craft_xp
    for i in range(15):
        mkt.trade_ledger.append(
            TradeTransaction(
                txId=f"tx-m-{i}", day=4, gameMinute=600 + i, buyerId="bram-blacksmith",
                sellerId=nora.id, itemId="hearth_stew", quantity=1, unitPrice=14, totalGold=14, kind="MEAL",
            )
        )
    for i in range(3):
        mkt.trade_ledger.append(
            TradeTransaction(
                txId=f"tx-w-{i}", day=4, gameMinute=700 + i, buyerId=nora.id,
                sellerId=priya.id, itemId="glazed_lanterns", quantity=1, unitPrice=18, totalGold=18, kind="WHOLESALE",
            )
        )
    priya.craft_xp = 20
    posts: list[BulletinPost] = []
    res1 = maybe_award_seasonal_craft_champion(
        villagers=vs, market=mkt, bulletin_board=posts, day=10, game_minute=1080
    )
    assert res1 is not None and "Priya" in res1
    assert mkt.treasury_gold == 25  # 35 - 10g prize paid (keeps >= 18g floor)!

    # Day 20: Bram has nearly equal score to Priya -> repeat-winner penalty rotates award to Bram!
    priya.reputation = 65
    bram.reputation = 65
    bram.craft_xp = 20
    for i in range(3):
        mkt.trade_ledger.append(
            TradeTransaction(
                txId=f"tx-b-{i}", day=19, gameMinute=700 + i, buyerId=nora.id,
                sellerId=bram.id, itemId="iron_hinges", quantity=1, unitPrice=22, totalGold=22, kind="WHOLESALE",
            )
        )
    res2 = maybe_award_seasonal_craft_champion(
        villagers=vs, market=mkt, bulletin_board=posts, day=20, game_minute=1080
    )
    assert res2 is not None and "Bram" in res2


def test_v223_treasury_8g_reserve_guild_cap_2_and_soft_storm_wholesale() -> None:
    vs = {v.id: v for v in create_initial_villagers()}
    seed_villager_economy_and_wants(vs)
    mkt = create_initial_market(vs)

    # v2.29: Zero artificial external sink — Treasury is never burned by M1 road levy
    mkt.treasury_gold = 19
    res_low = apply_daily_fiscal_policy_and_sinks(market=mkt, villagers=vs, day=2, player_gold=100)
    assert res_low["externalSink"] == 0
    assert mkt.treasury_gold == 19

    # At 18g, Treasury stays 18g
    mkt.treasury_gold = 18
    res_floor = apply_daily_fiscal_policy_and_sinks(market=mkt, villagers=vs, day=3, player_gold=100)
    assert res_floor["externalSink"] == 0
    assert mkt.treasury_gold == 18

    # High wealth villager (>= 280g) pays 5g wealth tax into Treasury (0 external sink!)
    vs["darius-carpenter"].gold = 120  # no levy (< 150g)
    vs["priya-potter"].gold = 400      # 5g wealth tax (v2.30)
    mkt.treasury_gold = 10
    res_high = apply_daily_fiscal_policy_and_sinks(market=mkt, villagers=vs, day=4, player_gold=600)
    assert res_high["externalSink"] == 0
    assert res_high["levyCollected"] == 5
    assert mkt.treasury_gold == 15
    assert vs["priya-potter"].gold == 395

    # Guild completion bonus caps at 2 lowest-gold contributors (8g max, preserving 18g floor in v2.28)
    mkt.treasury_gold = 38
    vs["elena-tailor"].gold = 30
    vs["mei-herbalist"].gold = 40
    vs["owen-librarian"].gold = 50
    vs["elena-tailor"].inventory["linen_cloaks"] = 3
    proj = CooperativeProject(
        projectId="proj-cap",
        title="Test Canopy",
        description="Test",
        targetPoints=4,
        progressPoints=2,
        requiredItems=["linen_cloaks"],
        leadBuilderId="priya-potter",
        contributors=["Mei", "Owen"],
        status="ACTIVE",
        rewardBuff="Fest",
    )
    new_g, _ = contribute_to_project(
        project=proj, contributor_id="elena-tailor", contributor_gold=30,
        contributor_inv=vs["elena-tailor"].inventory, villagers=vs, relationships=[],
        active_events=[], bulletin_board=[], day=4, game_minute=720, item_id="linen_cloaks", market=mkt,
    )
    assert proj.status == "COMPLETED"
    assert mkt.treasury_gold == 30  # 38 - 8g proportional pool (Elena 2pts -> 4g, Mei 1pt -> 2g, Owen 1pt -> 2g)
    assert new_g == 34 and vs["mei-herbalist"].gold == 42 and vs["owen-librarian"].gold == 52

    # Soft storm-rush bonus (+15): 4 recent orders (-100) makes even a storm-rush supplier yield to a fresh non-storm vendor
    nora = vs["nora-innkeeper"]
    nora.gold = 260
    for vid in ("priya-potter", "mateo-fisher", "tariq-farmer", "bram-blacksmith", "mei-herbalist", "owen-librarian", "elena-tailor"):
        vs[vid].inventory = {}
    vs["priya-potter"].inventory["glazed_lanterns"] = 5  # storm-rush item
    vs["mateo-fisher"].inventory["river_trout"] = 5      # non-storm-rush item
    vs["tariq-farmer"].inventory["wild_berries"] = 5     # non-storm-rush item
    rels = [
        RelationshipEdge(sourceId="nora-innkeeper", targetId="priya-potter", affinity=40, trust=50),
        RelationshipEdge(sourceId="mateo-fisher", targetId="nora-innkeeper", affinity=30, trust=40),
        RelationshipEdge(sourceId="nora-innkeeper", targetId="tariq-farmer", affinity=30, trust=40),
    ]
    mkt.trade_ledger = [
        TradeTransaction(
            txId=f"tx-p-{i}", day=5, gameMinute=600 + i * 5, buyerId=nora.id,
            sellerId="priya-potter", itemId="glazed_lanterns", quantity=1, unitPrice=18, totalGold=18, kind="WHOLESALE",
        )
        for i in range(4)
    ]
    notes = run_eatery_wholesale_orders(
        villagers=vs, market=mkt, conflicts=[], relationships=rels,
        day=5, game_minute=720, weather_condition=WeatherType.THUNDERSTORM,
    )
    nora_notes = [n for n in notes if n.startswith("Nora ")]
    assert len(nora_notes) == 2
    assert all("Priya" not in n for n in nora_notes)
