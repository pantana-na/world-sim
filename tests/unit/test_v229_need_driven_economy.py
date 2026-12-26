"""v2.29 Unit & Hypothesis PBT tests for the need-driven economy revamp (Q1–Q8)."""

from __future__ import annotations

import asyncio

from hypothesis import given, settings
from hypothesis import strategies as st

from world_sim.civic_dynamics import compute_holistic_emotion, evaluate_trade_relationship_policy
from world_sim.engine import VillageSimulation
from world_sim.living_world import (
    CRAFT_INPUT_RECIPES,
    adjust_directed_relationship,
    produce_villager_work_item,
    seed_villager_inventories,
)
from world_sim.market_and_conflicts import (
    BASE_ITEM_PRICES,
    GRANDMASTER_SEAT_LIMIT,
    MASTER_SEAT_LIMIT,
    apply_daily_craft_xp_decay,
    apply_daily_fiscal_policy_and_sinks,
    apply_daily_upkeep_and_shocks,
    award_craft_xp,
    caravan_export_unit_price,
    collect_sales_tax,
    compute_item_demand_urgency,
    consume_villager_daily_items,
    create_initial_market,
    execute_caravan_exports,
    execute_caravan_imports,
    execute_shopping_errand,
    maybe_issue_trade_credit,
    maybe_npc_market_trade,
    maybe_schedule_shopping_errand,
    prune_wholesale_history,
    recompute_market_prices,
    rotate_caravan_demand,
    run_eatery_wholesale_orders,
    seed_villager_economy_and_wants,
    settle_trade_credits,
    sync_craft_mastery_tiers,
    verify_gold_ledger_invariant,
    villager_item_stock_cap,
)
from world_sim.models import (
    ActivityType,
    AlliancePact,
    CooperativeProject,
    MarketState,
    RelationshipEdge,
    ScheduleBlock,
    TradeCredit,
    VillageConflict,
    VillagerState,
    WeatherState,
    WeatherType,
    WorldEvent,
    ZoneId,
)
from world_sim.repository import SqliteWorldRepository
from world_sim.roster import create_initial_villagers


def _fresh() -> tuple[dict[str, VillagerState], MarketState]:
    vs = {v.id: v for v in create_initial_villagers()}
    seed_villager_inventories(vs)
    seed_villager_economy_and_wants(vs, day=1)
    return vs, create_initial_market(vs)


def test_q1_soft_required_inputs_grandmaster_save_and_degraded_shop_cap() -> None:
    vs, _ = _fresh()
    bram = vs["bram-blacksmith"]
    bram.activity = ActivityType.WORKING
    bram.current_zone = bram.work_zone

    # 1. No input -> always crafts 1 base unit (zero deadlock)
    bram.inventory = {"iron_hinges": 1}
    meta: dict[str, object] = {}
    assert produce_villager_work_item(bram, day=2, meta_out=meta) == "iron_hinges"
    assert bram.inventory["iron_hinges"] == 2
    assert meta["usedInput"] is False
    assert bram.last_crafted_day == 2

    # 2. With input (`oak_planks`) -> crafts 2 units and consumes input
    bram.inventory = {"iron_hinges": 1, "oak_planks": 1}
    meta.clear()
    produce_villager_work_item(bram, day=3, meta_out=meta)
    assert bram.inventory["iron_hinges"] == 3
    assert "oak_planks" not in bram.inventory
    assert meta["consumedInput"] == "oak_planks"

    # 3. GRANDMASTER 25% input-save efficiency when save_roll % 4 == 0
    bram.craft_mastery_tier = "GRANDMASTER"
    bram.inventory = {"iron_hinges": 1, "oak_planks": 1}
    meta.clear()
    produce_villager_work_item(bram, day=4, save_roll=8, meta_out=meta)
    assert bram.inventory["iron_hinges"] == 3
    assert bram.inventory["oak_planks"] == 1
    assert meta["savedInput"] is True

    # 4. Degraded workshop (shop_condition < 50) caps output at base 1 even with input
    bram.shop_condition = 40
    bram.inventory = {"iron_hinges": 1, "oak_planks": 2}
    meta.clear()
    produce_villager_work_item(bram, day=5, save_roll=1, meta_out=meta)
    assert bram.inventory["iron_hinges"] == 2
    assert bram.inventory["oak_planks"] == 2
    assert meta["shopDegraded"] is True


def test_q2_physical_wear_river_trout_snacking_and_emotion_impact() -> None:
    vs, _ = _fresh()
    gold_before = sum(v.gold for v in vs.values())
    for v in vs.values():
        v.shop_condition = 60
        v.clothing_wear = 50
    apply_daily_upkeep_and_shocks(villagers=vs, weather_condition=WeatherType.THUNDERSTORM, day=3, bulletin_board=[])
    assert sum(v.gold for v in vs.values()) == gold_before  # zero gold moved!
    mei = vs["mei-herbalist"]
    assert mei.shop_condition == 40
    assert mei.clothing_wear == 34

    mei_fresh = mei.model_copy(deep=True)
    mei_fresh.shop_condition = 100
    mei_fresh.clothing_wear = 100
    _, val_fresh, _ = compute_holistic_emotion(villager=mei_fresh, conflicts=[], relationships=[])
    _, val_worn, drivers = compute_holistic_emotion(villager=mei, conflicts=[], relationships=[])
    assert any("Shop needs repair" in d for d in drivers)
    assert any("Worn cloak" in d for d in drivers)
    assert val_worn < val_fresh

    # river_trout snacking works (previously missing!)
    mei.shop_condition = 100
    mei.clothing_wear = 100
    mei.needs.hunger = 50
    mei.inventory = {"river_trout": 1}
    msg = consume_villager_daily_items(mei)
    assert msg is not None and "River Trout" in msg
    assert mei.needs.hunger > 50 and "river_trout" not in mei.inventory


def test_q3_unified_caps_urgency_retail_any_producer_wholesale_and_shopping_errand() -> None:
    vs, mkt = _fresh()
    # Unified 6-unit input cap for BOTH Clara and Nora (plus Darius for iron_hinges)
    assert villager_item_stock_cap(vs["clara-baker"], "wild_berries") == 6
    assert villager_item_stock_cap(vs["nora-innkeeper"], "wild_berries") == 6
    assert villager_item_stock_cap(vs["darius-carpenter"], "iron_hinges") == 6
    assert villager_item_stock_cap(vs["owen-librarian"], "iron_hinges") == 3

    # Any NPC can buy urgent food even if NOT in preferredBy (Priya is not in river_trout.preferredBy)
    priya = vs["priya-potter"]
    mateo = vs["mateo-fisher"]
    priya.gold = 100
    priya.needs.hunger = 25
    priya.inventory = {}
    mateo.inventory = {"river_trout": 4}
    assert compute_item_demand_urgency(priya, "river_trout") == 100
    msg, fric = maybe_npc_market_trade(
        v1=priya, v2=mateo, market=mkt, conflicts=[], relationships=[], day=2, game_minute=600
    )
    assert msg is not None and not fric and priya.inventory.get("river_trout") == 1

    # Any-producer bulk wholesale uses durable wholesale_history & does NOT delete stock > 3
    vs2, mkt2 = _fresh()
    for v in vs2.values():
        v.gold = 10
        v.inventory.clear()
    elena = vs2["elena-tailor"]
    mei = vs2["mei-herbalist"]
    elena.gold = 150
    elena.inventory = {"chamomile_tea": 1}
    mei.inventory = {"chamomile_tea": 5}
    wh_hist: dict[str, int] = {}
    notes = run_eatery_wholesale_orders(
        villagers=vs2, market=mkt2, conflicts=[], relationships=[], day=5, game_minute=720, wholesale_history=wh_hist
    )
    assert any("Elena" in n and "Mei" in n for n in notes)
    assert elena.inventory["chamomile_tea"] == 4  # 1 + 3 bulk, NOT silently deleted to 3!
    assert wh_hist.get("elena-tailor|mei-herbalist") == 5
    # Same day repeat blocked even if trade_ledger is wiped!
    mkt2.trade_ledger.clear()
    notes2 = run_eatery_wholesale_orders(
        villagers=vs2, market=mkt2, conflicts=[], relationships=[], day=5, game_minute=840, wholesale_history=wh_hist
    )
    assert notes2 == []
    prune_wholesale_history(wh_hist, current_day=10)
    assert wh_hist == {}

    # Physical SHOPPING errand splice & arrival settlement
    vs3, mkt3 = _fresh()
    owen = vs3["owen-librarian"]
    elena3 = vs3["elena-tailor"]
    owen.current_zone = ZoneId.LIBRARY
    owen.activity = ActivityType.WORKING
    owen.gold = 120
    owen.clothing_wear = 20
    owen.inventory = {"glazed_lanterns": 2}  # already has cheaper craft input, so Linen Cloak wins
    owen.schedule = [ScheduleBlock(startMinute=0, endMinute=1440, zoneId=ZoneId.LIBRARY, activity=ActivityType.WORKING, description="Work")]
    elena3.inventory = {"linen_cloaks": 4}
    ok_sched, _ = maybe_schedule_shopping_errand(
        buyer=owen, villagers=vs3, market=mkt3, conflicts=[], relationships=[], alliances=[], projects=[], quests=[], trade_credits=[], day=3, cur_min=600, total_minute=2 * 1440 + 600
    )
    assert ok_sched is True and owen.shopping_target_seller_id == "elena-tailor"
    owen.current_zone = ZoneId.TAILOR
    owen.activity = ActivityType.SHOPPING
    bought = execute_shopping_errand(
        buyer=owen, villagers=vs3, market=mkt3, conflicts=[], relationships=[], alliances=[], trade_credits=[], day=3, game_minute=620
    )
    assert bought is not None and owen.inventory.get("linen_cloaks") == 1
    assert owen.shopping_target_seller_id is None


def test_q4_q5_price_specie_caravan_quota_gate_imports_and_hybrid_tax() -> None:
    vs, mkt = _fresh()
    booms, gluts = rotate_caravan_demand(mkt, day=4)
    assert len(booms) == 2 and len(gluts) == 2
    assert set(booms).isdisjoint(gluts)
    assert caravan_export_unit_price(booms[0], "APPRENTICE", mkt) > caravan_export_unit_price(gluts[0], "APPRENTICE", mkt)
    assert caravan_export_unit_price(booms[0], "GRANDMASTER", mkt) > caravan_export_unit_price(booms[0], "APPRENTICE", mkt)

    # SHARED_RESOURCE_QUOTA blocks export when stock == 3 (requires >= 4)
    quota_c = VillageConflict(
        conflictId="c-q",
        scope="MAJOR",
        title="Iron Quota",
        description="Reserve iron hinges",
        category="RESOURCE",
        sideALabel="A",
        sideBLabel="B",
        status="RESOLVED",
        winningSide="side_a",
        policyCode="SHARED_RESOURCE_QUOTA",
        policyEffect="Reserve Iron Hinges",
        policyAffectedItems=["iron_hinges"],
        policyExpiresDay=20,
    )
    for v in vs.values():
        v.inventory.clear()
    vs["bram-blacksmith"].inventory["iron_hinges"] = 3
    mkt.prices["iron_hinges"].current_price = 5
    g0, _, _ = execute_caravan_exports(market=mkt, villagers=vs, day=4, game_minute=720, conflicts=[quota_c])
    assert g0 == 0
    vs["bram-blacksmith"].inventory["iron_hinges"] = 4
    g1, duty1, _ = execute_caravan_exports(market=mkt, villagers=vs, day=4, game_minute=720, conflicts=[quota_c])
    assert g1 > 0 and duty1 > 0 and vs["bram-blacksmith"].inventory["iron_hinges"] == 3

    # Caravan import: embargo bypass + Treasury landmark import + exact balance-of-payments invariant
    vs2, mkt2 = _fresh()
    mkt2.treasury_gold = 60
    darius = vs2["darius-carpenter"]
    darius.gold = 200
    darius.inventory = {}
    vs2["bram-blacksmith"].inventory["iron_hinges"] = 4
    rels: list[RelationshipEdge] = []
    adjust_directed_relationship(rels, "bram-blacksmith", "darius-carpenter", delta_affinity=-60, delta_trust=0)
    proj = CooperativeProject(
        projectId="p-1", title="Bridge", description="Build", requiredItems=["oak_planks"], targetPoints=14, leadBuilderId="darius-carpenter", createdDay=1
    )
    emb_evts: list[tuple[str, str, int]] = []
    initial_m1 = sum(v.gold for v in vs2.values()) + 100 + mkt2.treasury_gold
    imp, tariff, _notes, emb = execute_caravan_imports(
        market=mkt2, villagers=vs2, conflicts=[], relationships=rels, projects=[proj], day=4, game_minute=720
    )
    emb_evts.extend(emb)
    assert imp >= 18 and proj.progress_points == 2
    assert any(bid == "darius-carpenter" and iid == "iron_hinges" for bid, iid, _ in emb_evts)
    ok, act, exp = verify_gold_ledger_invariant(vs2, 100, mkt2, initial_gold=initial_m1)
    assert ok and act == exp and mkt2.total_external_sinks_gold == 0 and tariff >= 0

    # Sales tax: 5% baseline (0 below 15g), 10% under STALL_TOLL_SHARE
    seller = vs2["clara-baker"]
    seller.gold = 100
    assert collect_sales_tax(mkt2, seller, 14, [], 5) == 0
    assert collect_sales_tax(mkt2, seller, 20, [], 5) == 1
    toll_c = VillageConflict(
        conflictId="c-t", scope="MAJOR", title="Tolls", description="Tolls", category="PRICING",
        sideALabel="A", sideBLabel="B", status="RESOLVED", winningSide="side_a",
        policyCode="STALL_TOLL_SHARE", policyEffect="Stall Tolls", policyExpiresDay=20,
    )
    assert collect_sales_tax(mkt2, seller, 20, [toll_c], 5) == 2


def test_q6_skill_decay_daily_cap_and_limited_guild_seats() -> None:
    vs, _ = _fresh()
    for v in vs.values():
        v.craft_xp = 0
        v.season_craft_xp = 0
        v.craft_mastery_tier = "APPRENTICE"
    # Give all 10 villagers >= 50 XP -> only top 2 become GRANDMASTER, next 3 MASTER, rest JOURNEYMAN!
    for i, v in enumerate(vs.values()):
        v.craft_xp = 50 + i * 5
        v.last_crafted_day = 5
    sync_craft_mastery_tiers(vs)
    tiers = [v.craft_mastery_tier for v in vs.values()]
    assert tiers.count("GRANDMASTER") == GRANDMASTER_SEAT_LIMIT
    assert tiers.count("MASTER") == MASTER_SEAT_LIMIT
    assert tiers.count("JOURNEYMAN") == len(vs) - GRANDMASTER_SEAT_LIMIT - MASTER_SEAT_LIMIT

    # Daily XP cap: max 3/day, max 1 from meals
    clara = vs["clara-baker"]
    clara.craft_xp = 10
    award_craft_xp(clara, 2, day=6, is_meal=True)
    award_craft_xp(clara, 2, day=6, is_meal=True)
    assert clara.craft_xp == 11  # capped at 1 meal XP
    award_craft_xp(clara, 5, day=6, is_meal=False)
    assert clara.craft_xp == 13  # capped at 3 total XP today

    # Idle rust (-1/day) + seasonal -15% decay
    clara.craft_xp = 40
    clara.last_crafted_day = 8
    apply_daily_craft_xp_decay(vs, prev_day=10, is_season_start=True)
    # 40 - 1 (idle) = 39 -> round(39 * 0.85) = 33
    assert clara.craft_xp == 33


def test_q7_coalition_sanctions_and_trade_credit_lifecycle() -> None:
    vs, mkt = _fresh()
    pact = AlliancePact(
        allianceId="al-1", name="Hearth Guild", memberIds=["clara-baker", "nora-innkeeper"],
        sharedCause="Bread & stew", formedDay=1,
    )
    conflict = VillageConflict(
        conflictId="c-1", scope="MAJOR", title="Fee Row", description="Fees", category="PRICING",
        sideALabel="A", sideBLabel="B", sideAIds=["clara-baker"], sideBIds=["bram-blacksmith"],
        status="ESCALATING", tension=95, isOpenConflict=True,
    )
    rels: list[RelationshipEdge] = []
    # Nora is neutral to Bram, but her ally Clara is in OPEN_CONFLICT with Bram -> +25% solidarity tariff!
    ok, price, reason = evaluate_trade_relationship_policy(
        buyer_id="bram-blacksmith", seller_id="nora-innkeeper", item_id="hearth_stew",
        base_unit_price=16, conflicts=[conflict], relationships=rels, alliances=[pact], day=5,
        base_item_price=BASE_ITEM_PRICES["hearth_stew"],
    )
    assert ok is True and price == 20 and reason is not None and "solidarity tariff" in reason

    # Bloc embargo: both Clara and Nora rival/hostile toward Bram, Clara <= -35 -> Nora blocks Bram too!
    adjust_directed_relationship(rels, "clara-baker", "bram-blacksmith", delta_affinity=-60, delta_trust=0)
    adjust_directed_relationship(rels, "nora-innkeeper", "bram-blacksmith", delta_affinity=-30, delta_trust=0)
    ok_b, _, reason_b = evaluate_trade_relationship_policy(
        buyer_id="bram-blacksmith", seller_id="nora-innkeeper", item_id="hearth_stew",
        base_unit_price=16, conflicts=[], relationships=rels, alliances=[pact], day=5,
    )
    assert ok_b is False and reason_b is not None and "Coalition Embargo" in reason_b

    # Trade credit issue (requires trust >= 55), repay, and default
    credits: list[TradeCredit] = []
    rels2: list[RelationshipEdge] = []
    darius = vs["darius-carpenter"]
    priya = vs["priya-potter"]
    darius.inventory["oak_planks"] = 5
    priya.gold = 5
    assert maybe_issue_trade_credit(
        seller=darius, buyer=priya, item_id="oak_planks", quantity=1, unit_price=16,
        market=mkt, relationships=rels2, trade_credits=credits, day=2, game_minute=600,
    ) is None  # default trust 30 < 55
    adjust_directed_relationship(rels2, "darius-carpenter", "priya-potter", delta_affinity=15, delta_trust=30)
    cr = maybe_issue_trade_credit(
        seller=darius, buyer=priya, item_id="oak_planks", quantity=1, unit_price=16,
        market=mkt, relationships=rels2, trade_credits=credits, day=2, game_minute=600,
    )
    assert cr is not None and cr.due_day == 4 and priya.inventory["oak_planks"] == 1
    # Past due with no cash -> defaults & slashes trust -12
    _, defaults = settle_trade_credits(
        villagers=vs, relationships=rels2, trade_credits=credits, market=mkt, conflicts=[], day=5
    )
    assert cr.status == "DEFAULTED" and defaults == [("priya-potter", "darius-carpenter", 16)]


def test_q8_gathering_npc_chat_quota_and_prompt_economy_summary() -> None:
    sim = VillageSimulation(repository=SqliteWorldRepository(":memory:"))
    for v in sim.villagers.values():
        v.current_zone = ZoneId.TOWN_SQUARE
        v.needs.energy = 80
        v.last_conversation_minute = -1000
    sim.active_events.append(
        WorldEvent(eventId="e-1", title="Fair", description="Fair", zoneId=ZoneId.TOWN_SQUARE, day=1, startMinute=0, endMinute=1440, createdBy="t", active=True)
    )
    # Exhaust mei's daily npc_chat quota (4/4) -> must NOT be pulled into gathering!
    mei = sim.villagers["mei-herbalist"]
    mei.daily_action_day = sim.day
    mei.daily_action_counts["npc_chat"] = 4
    seen: list[str] = []

    async def _fake(pids: list[str], turns: int = 4) -> list[object]:
        _ = turns
        seen.extend(pids)
        return []

    sim._run_multi_npc_conversation = _fake  # type: ignore[method-assign]
    asyncio.run(sim.run_npc_conversation("clara-baker", "bram-blacksmith"))
    assert "mei-herbalist" not in seen
    # Joined 3rd/4th NPCs MUST have their npc_chat counter incremented!
    for joiner in seen[2:]:
        assert sim.villagers[joiner].daily_action_counts.get("npc_chat", 0) == 1

    # Prompt WorldContextBrief includes economy_status_summary
    sim.villagers["bram-blacksmith"].shop_condition = 35
    brief = sim._build_world_context_locked(sim.villagers["bram-blacksmith"], "clara-baker")
    assert brief.economy_status_summary is not None and "DEGRADED" in brief.economy_status_summary
    assert set(CRAFT_INPUT_RECIPES.keys()) == set(sim.villagers.keys())


@settings(max_examples=25)
@given(
    golds=st.lists(st.integers(min_value=0, max_value=1200), min_size=10, max_size=10),
    treasury=st.integers(min_value=0, max_value=180),
)
def test_pbt_v229_zero_artificial_sink_and_exact_bop_conservation(golds: list[int], treasury: int) -> None:
    vs, mkt = _fresh()
    for v, g in zip(vs.values(), golds, strict=True):
        v.gold = g
    mkt.treasury_gold = treasury
    initial = sum(v.gold for v in vs.values()) + 100 + mkt.treasury_gold
    for day in (4, 5, 8, 9):
        recompute_market_prices(mkt, vs, WeatherState(), [], player_gold=100)
        if day in (4, 8):
            execute_caravan_exports(market=mkt, villagers=vs, day=day, game_minute=720, player_gold=100)
            execute_caravan_imports(market=mkt, villagers=vs, conflicts=[], relationships=[], day=day, game_minute=720, player_gold=100)
        run_eatery_wholesale_orders(villagers=vs, market=mkt, conflicts=[], relationships=[], day=day, game_minute=720)
        apply_daily_upkeep_and_shocks(villagers=vs, weather_condition=WeatherType.SUNNY, day=day, bulletin_board=[])
        res = apply_daily_fiscal_policy_and_sinks(market=mkt, villagers=vs, day=day, player_gold=100)
        assert res["externalSink"] == 0
        assert mkt.total_external_sinks_gold == 0
        ok, act, exp = verify_gold_ledger_invariant(vs, 100, mkt, initial_gold=initial)
        assert ok, f"M1 drift: {act} != {exp}"
        assert all(v.gold >= 0 for v in vs.values())
        assert mkt.treasury_gold >= 0
