"""v2.22 Deterministic Unit Tests: Polish (A1-A6) & Realism/Balance (B1-B5)."""

from __future__ import annotations

import asyncio

from world_sim.audit_log import StateDiffTracker
from world_sim.civic_dynamics import evaluate_trade_relationship_policy
from world_sim.engine import PAIR_CONVERSATION_COOLDOWN_MINS, VillageSimulation
from world_sim.living_world import (
    adjust_directed_relationship,
    adjust_relationship,
    canonical_pair,
    reveal_directed_grudge,
)
from world_sim.market_and_conflicts import (
    _UPKEEP_SUPPLIER_MAP,
    INITIAL_TREASURY_GOLD,
    INITIAL_WORLD_GOLD,
    apply_daily_fiscal_policy_and_sinks,
    apply_daily_upkeep_and_shocks,
    create_initial_market,
    maybe_celebrate_villager_birthday,
    run_eatery_wholesale_orders,
    seed_villager_economy_and_wants,
    verify_gold_ledger_invariant,
)
from world_sim.models import (
    ActivityType,
    AlliancePact,
    BulletinPost,
    RelationshipEdge,
    TradeTransaction,
    VillageConflict,
    WeatherType,
    WorldEvent,
    ZoneId,
)
from world_sim.repository import SqliteWorldRepository
from world_sim.roster import create_initial_villagers


def test_a1_audit_diff_tracks_hidden_grudge_flags_in_previous() -> None:
    sim = VillageSimulation(repository=SqliteWorldRepository(":memory:"))
    tracker = StateDiffTracker()
    adjust_relationship(sim.relationships, "bram-blacksmith", "clara-baker", delta_affinity=0, delta_trust=0)
    tracker.prime(sim.get_snapshot(for_save=True))

    # Set secret grudge on Bram -> Clara (drops below 0)
    adjust_directed_relationship(
        sim.relationships, "bram-blacksmith", "clara-baker", delta_affinity=-30, delta_trust=-5, secret=True
    )
    ev1 = tracker.diff(sim.get_snapshot(for_save=True))
    rel_ev1 = [e for e in ev1 if e[1] == "relationship_changed" and set(e[2]) == {"bram-blacksmith", "clara-baker"}]
    assert rel_ev1
    assert rel_ev1[0][4]["previous"]["forwardGrudgeHidden"] is False
    assert rel_ev1[0][4]["current"]["forwardGrudgeHidden"] is True

    # Reveal with ZERO affinity/trust change -> must still emit diff with previous=True, current=False!
    reveal_directed_grudge(sim.relationships, "bram-blacksmith", "clara-baker")
    ev2 = tracker.diff(sim.get_snapshot(for_save=True))
    rel_ev2 = [e for e in ev2 if e[1] == "relationship_changed" and set(e[2]) == {"bram-blacksmith", "clara-baker"}]
    assert rel_ev2
    assert rel_ev2[0][4]["previous"]["forwardGrudgeHidden"] is True
    assert rel_ev2[0][4]["current"]["forwardGrudgeHidden"] is False


def test_a2_grudge_hidden_only_sets_when_affinity_is_negative() -> None:
    rels: list[RelationshipEdge] = [
        RelationshipEdge(sourceId="elena-tailor", targetId="owen-librarian", affinity=31, trust=50)
    ]
    # Small gossip jab on a warm friend stays positive -> NOT flagged as a hidden grudge
    adjust_directed_relationship(rels, "elena-tailor", "owen-librarian", delta_affinity=-2, delta_trust=-1, secret=True)
    assert rels[0].forward_grudge_hidden is False

    # Shift from mildly positive/neutral into negative -> IS flagged hidden
    adjust_directed_relationship(rels, "elena-tailor", "owen-librarian", delta_affinity=-32, delta_trust=-5, secret=True)
    assert rels[0].forward_affinity == -3
    assert rels[0].forward_grudge_hidden is True


def test_a3_and_a5_conversation_freeze_guard_and_group_cooldown() -> None:
    sim = VillageSimulation(repository=SqliteWorldRepository(":memory:"))
    sim.speed = 4
    bram = sim.villagers["bram-blacksmith"]
    bram.active_conversation_id = "conv-slow-llm"
    bram.activity = ActivityType.SOCIALIZING
    bram.needs.energy = 14
    bram.needs.hunger = 20

    # Simulate 40 minutes of 4x ticks while frozen in an in-flight LLM call
    sim.step_deterministic(ticks=10, persist=False)
    assert bram.needs.energy >= 12
    assert bram.needs.hunger >= 18

    # Group gathering expansion skips exhausted (<=18) and pair-cooldown-active villagers
    bram.active_conversation_id = None
    bram.current_zone = ZoneId.TOWN_SQUARE
    bram.last_conversation_minute = -1000
    bram.needs.energy = 50
    clara = sim.villagers["clara-baker"]
    clara.current_zone = ZoneId.TOWN_SQUARE
    clara.last_conversation_minute = -1000
    clara.needs.energy = 50
    elena = sim.villagers["elena-tailor"]
    elena.current_zone = ZoneId.TOWN_SQUARE
    elena.last_conversation_minute = -1000
    elena.needs.energy = 50
    tariq = sim.villagers["tariq-farmer"]
    tariq.current_zone = ZoneId.TOWN_SQUARE
    tariq.last_conversation_minute = -1000
    tariq.needs.energy = 15  # Exhausted -> must be skipped
    mei = sim.villagers["mei-herbalist"]
    mei.current_zone = ZoneId.TOWN_SQUARE
    mei.last_conversation_minute = -1000
    mei.needs.energy = 50  # Eligible -> should join

    # Move everyone else out of Town Square
    for vid, v in sim.villagers.items():
        if vid not in {bram.id, clara.id, elena.id, tariq.id, mei.id}:
            v.current_zone = ZoneId.FARM

    sim.active_events.append(
        WorldEvent(
            eventId="evt-gather",
            title="Square Gathering",
            description="Test",
            kind="FESTIVAL",
            zoneId=ZoneId.TOWN_SQUARE,
            day=sim.day,
            startMinute=0,
            endMinute=1440,
            createdBy="test",
            active=True,
        )
    )
    now_total = sim._total_minutes()
    # Elena recently chatted with Clara -> must be skipped!
    sim._last_pair_conversation_minute[canonical_pair(clara.id, elena.id)] = now_total - (PAIR_CONVERSATION_COOLDOWN_MINS - 30)

    captured: list[str] = []

    async def _fake_multi(pids: list[str], turns: int = 2) -> list[object]:
        captured.extend(pids)
        return []

    sim._run_multi_npc_conversation = _fake_multi  # type: ignore[method-assign]
    asyncio.run(sim.run_npc_conversation(bram.id, clara.id))
    assert elena.id not in captured
    assert tariq.id not in captured
    assert mei.id in captured
    assert sim._last_pair_conversation_minute[canonical_pair(bram.id, mei.id)] == now_total
    assert sim._last_pair_conversation_minute[canonical_pair(clara.id, mei.id)] == now_total


def test_a4_and_a6_celebration_directed_affinity_and_bulletin_cap_20() -> None:
    vs = {v.id: v for v in create_initial_villagers()}
    # Day 1 celebrant is priya-potter
    owen = vs["owen-librarian"]
    mei = vs["mei-herbalist"]
    owen.inventory["starlight_almanac"] = 4
    mei.inventory["chamomile_tea"] = 4

    # Owen -> Priya is -10 (grudge), Priya -> Owen is +60 (avg = +25 > 15!) -> Owen must NOT gift Priya!
    # Mei -> Priya is +30 (warm) -> Mei should gift Priya instead.
    rels = [
        RelationshipEdge(
            sourceId="owen-librarian",
            targetId="priya-potter",
            affinity=25,
            trust=30,
            forwardAffinity=-10,
            reverseAffinity=60,
        ),
        RelationshipEdge(
            sourceId="mei-herbalist",
            targetId="priya-potter",
            affinity=30,
            trust=40,
            forwardAffinity=30,
            reverseAffinity=30,
        ),
    ]
    posts: list[BulletinPost] = [
        BulletinPost(
            postId=f"post-seed-{i}",
            author="Town",
            title=f"Notice {i}",
            body="Body",
            zoneId=ZoneId.TOWN_SQUARE,
            day=1,
            gameMinute=400,
        )
        for i in range(18)
    ]
    msg = maybe_celebrate_villager_birthday(
        villagers=vs, relationships=rels, bulletin_board=posts, day=1, game_minute=600
    )
    assert msg is not None and msg.startswith("Mei gifted")
    # Cap is now unified at 20 (18 + 1 = 19 retained, not trimmed to 14!)
    assert len(posts) == 19


def test_b1_b2_b3_balanced_upkeep_wholesale_rotation_and_starting_treasury() -> None:
    # B1: Bijection (10 payers, 10 receivers, 0 self-loops) -> exact 0g net per villager!
    payers = set(_UPKEEP_SUPPLIER_MAP.keys())
    receivers = {sup for sup, _ in _UPKEEP_SUPPLIER_MAP.values()}
    assert len(payers) == 10 and payers == receivers
    assert all(p != sup for p, (sup, _) in _UPKEEP_SUPPLIER_MAP.items())

    vs = {v.id: v for v in create_initial_villagers()}
    seed_villager_economy_and_wants(vs)
    before = {vid: v.gold for vid, v in vs.items()}
    apply_daily_upkeep_and_shocks(villagers=vs, weather_condition=WeatherType.SUNNY, day=2, bulletin_board=[])
    assert {vid: v.gold for vid, v in vs.items()} == before

    # B3: Starting treasury = 20g, INITIAL_WORLD_GOLD = 1045g, 130g levy tier
    mkt = create_initial_market(vs)
    assert INITIAL_TREASURY_GOLD == 20
    assert INITIAL_WORLD_GOLD == 1045
    assert mkt.treasury_gold == 20
    assert mkt.total_money_supply_gold == 1045
    ok, actual, expected = verify_gold_ledger_invariant(vs, 100, mkt)
    assert ok and actual == expected == 1045

    vs["darius-carpenter"].gold = 205  # v2.29: 200..399 -> 1g wealth tax
    mkt.total_external_exports_gold += 205 - before["darius-carpenter"]
    res = apply_daily_fiscal_policy_and_sinks(market=mkt, villagers=vs, day=3, player_gold=100)
    assert res["levyCollected"] == 1
    assert vs["darius-carpenter"].gold == 204

    # B2 (v2.29): Any-producer wholesale orders Nora's craft inputs (river_trout, wild_berries) and skips recently ordered supplier first
    nora = vs["nora-innkeeper"]
    nora.gold = 260
    nora.inventory = {}
    for vid, v in vs.items():
        if vid != "nora-innkeeper":
            v.gold = 20
            v.inventory = {}
    vs["priya-potter"].inventory["glazed_lanterns"] = 5
    vs["mateo-fisher"].inventory["river_trout"] = 5
    vs["tariq-farmer"].inventory["wild_berries"] = 5
    rels = [
        RelationshipEdge(sourceId="nora-innkeeper", targetId="priya-potter", affinity=50, trust=60),  # 110
        RelationshipEdge(sourceId="mei-herbalist", targetId="nora-innkeeper", affinity=45, trust=55),  # 100
        RelationshipEdge(sourceId="elena-tailor", targetId="nora-innkeeper", affinity=45, trust=55),  # 100
    ]
    # Give Priya 3 recent wholesale orders from Nora (-60 rotation penalty -> 50 < 100)
    for i in range(3):
        mkt.trade_ledger.append(
            TradeTransaction(
                txId=f"tx-wh-{i}",
                day=3,
                gameMinute=600 + i * 10,
                buyerId="nora-innkeeper",
                sellerId="priya-potter",
                itemId="glazed_lanterns",
                quantity=1,
                unitPrice=18,
                totalGold=18,
                kind="WHOLESALE",
            )
        )
    notes = run_eatery_wholesale_orders(
        villagers=vs,
        market=mkt,
        conflicts=[],
        relationships=rels,
        day=4,
        game_minute=720,
        weather_condition=WeatherType.SUNNY,
    )
    assert len(notes) == 2
    assert all("Priya" not in n for n in notes)


def test_b4_season_rollover_tops_up_when_one_major_lingers() -> None:
    sim = VillageSimulation(repository=SqliteWorldRepository(":memory:"))
    majors = [c for c in sim.conflicts if c.scope == "MAJOR"]
    assert majors
    lingering = majors[0]
    lingering.status = "ESCALATING"
    for other in majors[1:]:
        other.status = "RESOLVED"

    sim.day = 11
    sim.game_minute = 0
    sim._on_day_rollover_locked(prev_day=10)
    new_active_majors = [
        c for c in sim.conflicts if c.scope == "MAJOR" and c.status not in ("RESOLVED", "COMPROMISED")
    ]
    assert len(new_active_majors) == 2
    assert any(c.conflict_id == lingering.conflict_id for c in new_active_majors)


def test_b5_grudging_respect_or_coalition_softens_open_conflict_embargo() -> None:
    oc = VillageConflict(
        conflictId="conf-oc",
        scope="EMERGENT",
        title="Stew Row",
        description="Pricing clash",
        category="PRICING",
        sideALabel="A",
        sideBLabel="B",
        sideAIds=["tariq-farmer"],
        sideBIds=["clara-baker"],
        tension=100,
        status="ESCALATING",
        isOpenConflict=True,
        createdDay=5,
    )
    # 1. Low trust, no coalition -> STILL blocked
    rels_low = [RelationshipEdge(sourceId="clara-baker", targetId="tariq-farmer", affinity=-20, trust=30)]
    ok, _, reason = evaluate_trade_relationship_policy(
        buyer_id="tariq-farmer", seller_id="clara-baker", item_id="rosemary_sourdough",
        base_unit_price=20, conflicts=[oc], relationships=rels_low,
    )
    assert ok is False and reason is not None and "OPEN CONFLICT" in reason

    # 2. High trust (Grudging Respect >= 55), non-hostile -> allowed with +15% surcharge (20 -> 23)
    rels_gr = [RelationshipEdge(sourceId="clara-baker", targetId="tariq-farmer", affinity=-20, trust=70)]
    ok_gr, price_gr, reason_gr = evaluate_trade_relationship_policy(
        buyer_id="tariq-farmer", seller_id="clara-baker", item_id="rosemary_sourdough",
        base_unit_price=20, conflicts=[oc], relationships=rels_gr,
    )
    assert ok_gr is True and price_gr == 23 and reason_gr is not None and "+15%" in reason_gr

    # 3. Same coalition, low trust, non-hostile -> allowed with +15% surcharge
    pact = AlliancePact(
        allianceId="ally-1", name="Guild Pact", memberIds=["clara-baker", "tariq-farmer"],
        sharedCause="Trade", formedDay=1,
    )
    ok_al, price_al, _ = evaluate_trade_relationship_policy(
        buyer_id="tariq-farmer", seller_id="clara-baker", item_id="rosemary_sourdough",
        base_unit_price=20, conflicts=[oc], relationships=rels_low, alliances=[pact],
    )
    assert ok_al is True and price_al == 23

    # 4. Hostile (<= -35) -> STILL fully blocked even with high trust & coalition!
    rels_hostile = [RelationshipEdge(sourceId="clara-baker", targetId="tariq-farmer", affinity=-40, trust=80)]
    ok_h, _, _ = evaluate_trade_relationship_policy(
        buyer_id="tariq-farmer", seller_id="clara-baker", item_id="rosemary_sourdough",
        base_unit_price=20, conflicts=[oc], relationships=rels_hostile, alliances=[pact],
    )
    assert ok_h is False
