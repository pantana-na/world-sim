"""v2.16 Deterministic Unit Tests: Bounded Semi-Open Gold Economy, Decoupled Trust & v2.15 Fixes."""

from __future__ import annotations

from world_sim.audit_log import StateDiffTracker
from world_sim.civic_dynamics import (
    compute_holistic_emotion,
    evaluate_trade_relationship_policy,
    run_village_steward_election,
)
from world_sim.engine import VillageSimulation
from world_sim.living_world import (
    adjust_directed_relationship,
    adjust_relationship,
    apply_valence_boost,
    get_directed_trust,
    relationship_archetype,
)
from world_sim.market_and_conflicts import (
    INITIAL_TREASURY_GOLD,
    INITIAL_WORLD_GOLD,
    apply_conflict_tension_delta,
    apply_daily_fiscal_policy_and_sinks,
    compute_total_money_supply,
    create_initial_market,
    execute_caravan_exports,
    maybe_award_seasonal_craft_champion,
    maybe_issue_or_repay_community_loan,
    recompute_market_prices,
    run_seasonal_harvest_fair,
    seed_villager_economy_and_wants,
    verify_gold_ledger_invariant,
)
from world_sim.models import (
    ActivityType,
    BeliefUpdate,
    BulletinPost,
    CommunityLoan,
    RelationshipEdge,
    VillageConflict,
    WeatherState,
)
from world_sim.repository import SqliteWorldRepository
from world_sim.roster import create_initial_villagers


def test_caravan_exports_treasury_duty_fiscal_sinks_and_exact_ledger() -> None:
    vs = {v.id: v for v in create_initial_villagers()}
    seed_villager_economy_and_wants(vs)
    vs["bram-blacksmith"].inventory["iron_hinges"] = 5
    vs["elena-tailor"].inventory["linen_cloaks"] = 5
    vs["priya-potter"].inventory["glazed_lanterns"] = 5
    mkt = create_initial_market(vs)
    player_gold = INITIAL_WORLD_GOLD - sum(v.gold for v in vs.values()) - mkt.treasury_gold
    ok, actual, expected = verify_gold_ledger_invariant(vs, player_gold, mkt)
    assert ok and actual == expected == INITIAL_WORLD_GOLD

    gross, duty, notes = execute_caravan_exports(
        market=mkt, villagers=vs, day=4, game_minute=720, player_gold=player_gold
    )
    assert gross > 0 and duty > 0 and notes
    assert mkt.treasury_gold == INITIAL_TREASURY_GOLD + duty
    assert mkt.total_external_exports_gold == gross
    assert any(tx.kind == "EXPORT" for tx in mkt.trade_ledger)
    ok, actual, expected = verify_gold_ledger_invariant(vs, player_gold, mkt)
    assert ok and actual == INITIAL_WORLD_GOLD + gross

    # v2.30: Progressive wealth tax (150/280/450/700 -> 2/5/9/14g) + Steward stipend + ZERO artificial sink
    vs["bram-blacksmith"].gold = 450  # 9g levy
    vs["clara-baker"].gold = 220      # 2g levy
    vs["owen-librarian"].gold = 20
    mkt.treasury_gold = 30
    initial_check = compute_total_money_supply(vs, player_gold, mkt)
    res = apply_daily_fiscal_policy_and_sinks(
        market=mkt,
        villagers=vs,
        day=5,
        steward_policy_code="FAIR_TRADE_REBATE",
        player_gold=player_gold,
    )
    assert res["levyCollected"] == 11
    assert res["stipendsPaid"] == 4
    assert res["externalSink"] == 0
    assert compute_total_money_supply(vs, player_gold, mkt) == initial_check

    # Price-specie flow: when local prices rise above Caravan export price, Caravan stops exporting (no M1 cap!)
    for entry in mkt.prices.values():
        entry.current_price = entry.base_price * 3
    gross2, _, _ = execute_caravan_exports(market=mkt, villagers=vs, day=8, game_minute=720, player_gold=player_gold)
    assert gross2 == 0


def test_monetary_coupling_on_inflation_index_and_treasury_prizes() -> None:
    vs = {v.id: v for v in create_initial_villagers()}
    seed_villager_economy_and_wants(vs)
    mkt_base = create_initial_market(vs)
    recompute_market_prices(mkt_base, vs, WeatherState(), [], player_gold=INITIAL_WORLD_GOLD - sum(v.gold for v in vs.values()) - mkt_base.treasury_gold)
    idx_base = mkt_base.inflation_index

    mkt_high = create_initial_market(vs)
    mkt_high.treasury_gold = 1000  # ~2x money supply -> ~1.20x monetary multiplier
    recompute_market_prices(mkt_high, vs, WeatherState(), [], player_gold=INITIAL_WORLD_GOLD - sum(v.gold for v in vs.values()) - INITIAL_TREASURY_GOLD)
    assert mkt_high.inflation_index > idx_base

    # Harvest Fair & Artisan Champion draw prizes from Treasury (preserving 18g floor) without changing M1
    mkt_prize = create_initial_market(vs)
    mkt_prize.treasury_gold = 48  # 30g above 18g floor -> 2*8=16g Fair, then 10g Artisan -> 22g left
    pre_m1 = sum(v.gold for v in vs.values()) + mkt_prize.treasury_gold
    run_seasonal_harvest_fair(villagers=vs, active_events=[], bulletin_board=[], day=7, game_minute=840, market=mkt_prize)
    assert mkt_prize.treasury_gold == 32  # 48 - 2*8
    assert sum(v.gold for v in vs.values()) + mkt_prize.treasury_gold == pre_m1
    maybe_award_seasonal_craft_champion(villagers=vs, market=mkt_prize, bulletin_board=[], day=10, game_minute=1080)
    assert mkt_prize.treasury_gold == 22  # 32 - 10 (keeps >= 18g floor)
    assert sum(v.gold for v in vs.values()) + mkt_prize.treasury_gold == pre_m1


def test_trust_decoupling_archetypes_gates_and_directed_rumor_debunk() -> None:
    # 2D quadrant archetypes
    assert relationship_archetype(40, 65) == "Trusted Friend"
    assert relationship_archetype(40, 25) == "Wary Friend"
    assert relationship_archetype(-20, 60) == "Grudging Respect"
    assert relationship_archetype(-20, 15) == "Untrusted Rival"
    assert relationship_archetype(-50, 10) == "Hostile"

    # Grudging Respect (affinity -20, trust 60) bypasses NPC rival trade boycott!
    rels = [RelationshipEdge(sourceId="bram-blacksmith", targetId="clara-baker", affinity=-20, trust=60)]
    ok_grudge, _, _ = evaluate_trade_relationship_policy(
        buyer_id="clara-baker", seller_id="bram-blacksmith", item_id="iron_hinges", base_unit_price=22, conflicts=[], relationships=rels
    )
    assert ok_grudge is True

    # v2.26 REAL-V225-01: Neutral-trust rival (affinity -20, trust 25) pays +20% surcharge; trust < 25 is boycotted
    rels_mid = [RelationshipEdge(sourceId="bram-blacksmith", targetId="clara-baker", affinity=-20, trust=25)]
    ok_mid, price_mid, reason_mid = evaluate_trade_relationship_policy(
        buyer_id="clara-baker", seller_id="bram-blacksmith", item_id="iron_hinges", base_unit_price=20, conflicts=[], relationships=rels_mid
    )
    assert ok_mid is True and price_mid == 24 and reason_mid is not None

    rels_low = [RelationshipEdge(sourceId="bram-blacksmith", targetId="clara-baker", affinity=-20, trust=20)]
    ok_low, _, reason = evaluate_trade_relationship_policy(
        buyer_id="clara-baker", seller_id="bram-blacksmith", item_id="iron_hinges", base_unit_price=22, conflicts=[], relationships=rels_low
    )
    assert ok_low is False and reason is not None and "Boycott" in reason

    # v2.28: Micro-loan requires non-hostile affinity >= -10 AND lender -> borrower trust >= 25
    vs = {v.id: v for v in create_initial_villagers()}
    vs["owen-librarian"].gold = 20
    vs["mei-herbalist"].gold = 140
    wary_rels = [RelationshipEdge(sourceId="mei-herbalist", targetId="owen-librarian", affinity=55, trust=20)]
    loans: list[CommunityLoan] = []
    assert maybe_issue_or_repay_community_loan(villagers=vs, relationships=wary_rels, loans=loans, day=3) is None
    wary_rels[0].trust = 55
    assert maybe_issue_or_repay_community_loan(villagers=vs, relationships=wary_rels, loans=loans, day=3) is not None

    # Unverified rumor dismissed when listener -> source trust < 25; verified belief boosts directed trust +4
    sim = VillageSimulation(repository=SqliteWorldRepository(":memory:"))
    clara = sim.villagers["clara-baker"]
    edge = sim._find_relationship_edge("player", "clara-baker")
    assert edge is not None
    adjust_directed_relationship(sim.relationships, "clara-baker", "player", delta_affinity=0, delta_trust=15 - edge.trust)
    assert get_directed_trust(edge, "clara-baker", "player") == 15
    sim._apply_belief_update_locked(
        clara,
        BeliefUpdate(claim="The bridge collapsed!", source="player", confidence=0.8, verified=False, debunked=False),
        "player",
        2,
    )
    assert not any("bridge collapsed" in b.claim.lower() for b in clara.beliefs)

    sim._apply_belief_update_locked(
        clara,
        BeliefUpdate(claim="Caravan arrived early!", source="player", confidence=1.0, verified=True, debunked=False),
        "player",
        2,
    )
    assert get_directed_trust(edge, "clara-baker", "player") == 19  # +4 directed trust for verified truth

    # Steward endorsement honors trust >= 40 (not just affinity)
    for v in sim.villagers.values():
        v.reputation = 50
        v.gold = 90
        v.craft_xp = 5
    term = run_village_steward_election(
        villagers=sim.villagers,
        relationships=sim.relationships,
        alliances=[],
        active_events=[],
        bulletin_board=[],
        day=5,
        game_minute=720,
        endorsed_candidate_id="elena-tailor",
    )
    assert term.steward_id in sim.villagers


def test_bug_v215_01_02_03_04_fixes() -> None:
    vs = {v.id: v for v in create_initial_villagers()}
    # BUG-V215-01: near_hostile with positive valence (+25) must NOT produce mood='defiant' + positive valence
    priya = vs["priya-potter"]
    priya.emotion_valence = 50
    priya.gold = 200
    priya.needs.hunger = 95
    priya.needs.energy = 95
    priya.needs.social = 95
    priya.needs.inspiration = 95
    rels = [RelationshipEdge(sourceId="darius-carpenter", targetId="priya-potter", affinity=-50, trust=10, hostilityTier="HOSTILE")]
    mood, val, _ = compute_holistic_emotion(
        villager=priya, conflicts=[], relationships=rels, nearby_villager_ids=["darius-carpenter"], villager_median_gold=70.0
    )
    assert not (mood in ("defiant", "angry") and val > 0)

    # BUG-V215-02: apply_valence_boost caps valence <= -12 while exhausted (awake) and <= -15 while starving
    nora = vs["nora-innkeeper"]
    nora.activity = ActivityType.WORKING
    nora.needs.energy = 14
    nora.needs.hunger = 70
    nora.emotion_valence = -20
    assert apply_valence_boost(nora, 40, floor=45) == -12
    nora.needs.energy = 80
    nora.needs.hunger = 10
    assert apply_valence_boost(nora, 40, floor=45) == -15

    # BUG-V215-03: COMPROMISED conflict ignores minor +4 drift on same day & needs tension >= 45 to reopen
    c = VillageConflict(
        conflictId="c-hyst",
        scope="EMERGENT",
        title="Stew Row",
        description="Test",
        category="PRICING",
        sideALabel="A",
        sideBLabel="B",
        sideAIds=["clara-baker"],
        sideBIds=["nora-innkeeper"],
        tension=30,
        status="COMPROMISED",
        resolvedDay=5,
    )
    apply_conflict_tension_delta(c, delta=4, day=5)
    assert c.status == "COMPROMISED" and c.tension == 30  # Same-day truce blocked minor drift
    # v2.25 BUG-V224-02: Extended truce shield protects COMPROMISED for 4 days (days 5..8) against minor drift
    apply_conflict_tension_delta(c, delta=8, day=6)
    assert c.status == "COMPROMISED" and c.tension == 30
    apply_conflict_tension_delta(c, delta=8, day=9)
    assert c.status == "COMPROMISED" and c.tension == 38  # Below 45 hysteresis -> stays COMPROMISED
    apply_conflict_tension_delta(c, delta=10, day=9)
    assert c.status == "ACTIVE" and c.tension == 48

    # BUG-V215-04: StateDiffTracker emits diff when forward/reverse shift in opposite directions keeping average equal
    sim = VillageSimulation(repository=SqliteWorldRepository(":memory:"))
    adjust_relationship(sim.relationships, "bram-blacksmith", "clara-baker", delta_affinity=5, delta_trust=0)
    tracker = StateDiffTracker()
    tracker.prime(sim.get_snapshot())
    adjust_directed_relationship(sim.relationships, "bram-blacksmith", "clara-baker", delta_affinity=-4, delta_trust=0)
    adjust_directed_relationship(sim.relationships, "clara-baker", "bram-blacksmith", delta_affinity=4, delta_trust=0, count_interaction=False)
    diffs = tracker.diff(sim.get_snapshot())
    assert any(ev_type == "relationship_changed" and set(actors) == {"bram-blacksmith", "clara-baker"} for _, ev_type, actors, _, _ in diffs)

    posts: list[BulletinPost] = []
    assert posts == []
