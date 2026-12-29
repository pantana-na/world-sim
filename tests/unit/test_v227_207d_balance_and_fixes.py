"""v2.27 unit + Hypothesis PBT tests covering 207-day audit fixes & balance (A1-A7)."""

from __future__ import annotations

from pathlib import Path

from hypothesis import given, settings
from hypothesis import strategies as st

from world_sim.audit_log import AuditLogConfig, DetailedAuditLogger, SqliteAuditStore
from world_sim.civic_dynamics import (
    apply_daily_reputation_equilibrium,
    execute_conflict_lobbying_or_town_vote,
    extract_mentioned_item_ids,
    infer_price_relief_side,
    run_village_steward_election,
)
from world_sim.engine import VillageSimulation
from world_sim.living_world import (
    canonical_pair,
    create_initial_relationships,
    get_directed_affinity,
    seed_villager_inventories,
    tick_villager_needs,
)
from world_sim.market_and_conflicts import (
    apply_conflict_tension_delta,
    apply_daily_fiscal_policy_and_sinks,
    compute_total_money_supply,
    create_initial_market,
    maybe_award_seasonal_craft_champion,
    maybe_evaluate_organic_stance_shift,
    maybe_issue_or_repay_community_loan,
    maybe_spawn_reconciliation_quest_and_thaw,
    run_eatery_wholesale_orders,
    run_seasonal_harvest_fair,
    seed_villager_economy_and_wants,
)
from world_sim.models import (
    ActivityType,
    CommunityLoan,
    RelationshipEdge,
    VillageConflict,
    WorldEvent,
    ZoneId,
)
from world_sim.repository import SqliteWorldRepository
from world_sim.roster import create_initial_villagers


def _set_edge(
    rels: list[RelationshipEdge],
    a: str,
    b: str,
    aff: int,
    trust: int = 50,
    *,
    fwd_aff: int | None = None,
    rev_aff: int | None = None,
) -> RelationshipEdge:
    s, t = canonical_pair(a, b)
    edge = next((e for e in rels if e.source_id == s and e.target_id == t), None)
    if edge is None:
        edge = RelationshipEdge(sourceId=s, targetId=t, affinity=aff, trust=trust)
        rels.append(edge)
    edge.affinity = aff
    edge.trust = trust
    edge.forward_affinity = aff if fwd_aff is None else fwd_aff
    edge.reverse_affinity = aff if rev_aff is None else rev_aff
    edge.forward_trust = trust
    edge.reverse_trust = trust
    return edge


def _world():
    vs = {v.id: v for v in create_initial_villagers()}
    seed_villager_inventories(vs)
    seed_villager_economy_and_wants(vs, day=1)
    rels = create_initial_relationships()
    mkt = create_initial_market(vs)
    return vs, rels, mkt


def test_bug_v226_01_infer_price_relief_side_and_stance_vote() -> None:
    c_spike = VillageConflict(
        conflictId="c-tea",
        scope="EMERGENT",
        title="Chamomile Tea Price-Spike Row",
        description="Bram challenges Mei's steep tea price.",
        category="PRICING",
        sideALabel="Fair Chamomile Tea Cap",
        sideBLabel="Market-Rate Craft",
        sideAIds=["bram-blacksmith"],
        sideBIds=["mei-herbalist"],
        tension=82,
        status="ESCALATING",
        createdDay=1,
    )
    assert infer_price_relief_side(c_spike) == "side_a"

    c_toll = VillageConflict(
        conflictId="c-toll",
        scope="MAJOR",
        title="Market Stall Toll",
        description="Toll debate",
        category="PRICING",
        sideALabel="Fund Bridge via Stall Tolls",
        sideBLabel="Keep Square Toll-Free",
        sideAIds=["clara-baker"],
        sideBIds=["tariq-farmer"],
        tension=75,
        status="ESCALATING",
        createdDay=1,
    )
    assert infer_price_relief_side(c_toll) == "side_b"

    c_barter = c_spike.model_copy(
        update={"side_a_label": "Produce-First Barter Parity", "side_b_label": "Craftsman Labor Premium"}
    )
    assert infer_price_relief_side(c_barter) == "side_a"

    # Pinched Owen (30g) MUST join side_a (Fair Chamomile Tea Cap), NOT side_b (Market-Rate Craft)!
    vs, rels, _ = _world()
    vs["owen-librarian"].gold = 30
    shifted = maybe_evaluate_organic_stance_shift(
        villager=vs["owen-librarian"], conflicts=[c_spike], relationships=rels
    )
    assert shifted is True
    assert "owen-librarian" in c_spike.side_a_ids
    assert "owen-librarian" not in c_spike.side_b_ids

    # Pinched Darius (25g) voting on c_barter MUST vote side_a (Produce-First Barter Parity)!
    vs["darius-carpenter"].gold = 25
    for v_id in ("bram-blacksmith", "mei-herbalist"):
        _set_edge(rels, "darius-carpenter", v_id, 10, 40)
    execute_conflict_lobbying_or_town_vote(
        conflict=c_barter,
        stance="compromise",
        note="vote",
        relationships=rels,
        villagers=vs,
        active_events=[],
        day=5,
        game_minute=720,
    )
    assert c_barter.votes_by_villager["darius-carpenter"].startswith("SIDE_A:")


def test_bug_v226_02_persisted_champion_history_rotates_past_bulletin_cap() -> None:
    vs, _, mkt = _world()
    for v in vs.values():
        v.reputation = 50
        v.season_craft_xp = 10
        v.gold = 100
    vs["priya-potter"].season_craft_xp = 20  # +30 pts ahead of Bram
    vs["bram-blacksmith"].season_craft_xp = 10

    # Empty bulletin_board simulates bulletin_board[-20:] having scrolled off prior winner!
    w_out: dict[str, str] = {}
    maybe_award_seasonal_craft_champion(
        villagers=vs,
        market=mkt,
        bulletin_board=[],
        day=10,
        game_minute=1080,
        winner_out=w_out,
        recent_winners=["priya-potter", "priya-potter"],  # -80 penalty
    )
    assert w_out["id"] != "priya-potter"

    # Harvest Fair repeat penalty from persisted history
    vs["nora-innkeeper"].season_craft_xp = 20
    vs["clara-baker"].season_craft_xp = 15
    vs["nora-innkeeper"].reputation = 50
    vs["clara-baker"].reputation = 50
    fair = run_seasonal_harvest_fair(
        villagers=vs,
        active_events=[],
        bulletin_board=[],
        day=17,
        game_minute=840,
        market=mkt,
        recent_culinary=["nora-innkeeper", "nora-innkeeper"],
        recent_artisan=["priya-potter", "priya-potter"],
    )
    assert fair.culinary_champion_id != "nora-innkeeper"
    assert fair.artisan_champion_id != "priya-potter"


def test_bug_v226_03_loan_repay_threshold_and_default_cooldown() -> None:
    vs, rels, _ = _world()
    vs["priya-potter"].gold = 200
    vs["bram-blacksmith"].gold = 55  # Previously stayed defaulted until 85g!
    loans = [
        CommunityLoan(
            loanId="ln-1",
            lenderId="priya-potter",
            borrowerId="bram-blacksmith",
            amountGold=20,
            interestGold=3,
            issuedDay=1,
            status="ACTIVE",
        )
    ]
    maybe_issue_or_repay_community_loan(villagers=vs, relationships=rels, loans=loans, day=5)
    assert loans[0].status == "REPAID"
    assert vs["bram-blacksmith"].gold == 32
    assert vs["priya-potter"].gold == 223

    # 15-day lender cooldown after default (no same-day re-lending!)
    vs["bram-blacksmith"].gold = 10
    for v in vs.values():
        if v.id not in ("priya-potter", "bram-blacksmith"):
            v.gold = 50
    _set_edge(rels, "priya-potter", "bram-blacksmith", 60, 70)
    defaulted = [
        CommunityLoan(
            loanId="ln-old",
            lenderId="priya-potter",
            borrowerId="bram-blacksmith",
            amountGold=20,
            interestGold=3,
            issuedDay=10,
            repaidDay=20,
            status="DEFAULTED",
        )
    ]
    maybe_issue_or_repay_community_loan(villagers=vs, relationships=rels, loans=defaulted, day=20)
    assert len(defaulted) == 1  # Blocked on same day
    maybe_issue_or_repay_community_loan(villagers=vs, relationships=rels, loans=defaulted, day=34)
    assert len(defaulted) == 1  # Still blocked (14 < 15 days)
    maybe_issue_or_repay_community_loan(villagers=vs, relationships=rels, loans=defaulted, day=35)
    assert len(defaulted) == 2  # Allowed once 15 days elapsed


def test_real_v226_01_wholesale_rotation_and_steeper_levy() -> None:
    vs, rels, mkt = _world()
    vs["nora-innkeeper"].gold = 500
    vs["clara-baker"].gold = 50  # only Nora orders
    for sid in ("priya-potter", "mateo-fisher", "mei-herbalist"):
        _set_edge(rels, "nora-innkeeper", sid, 40, 50)
    _set_edge(rels, "nora-innkeeper", "priya-potter", 95, 95)

    # Day 5: Nora places 2 orders -> Priya at most once (not twice in one day!)
    run_eatery_wholesale_orders(
        villagers=vs, market=mkt, conflicts=[], relationships=rels, day=5, game_minute=600
    )
    d5_sellers = [tx.seller_id for tx in mkt.trade_ledger if tx.kind == "WHOLESALE" and tx.day == 5]
    assert d5_sellers.count("priya-potter") <= 1

    # Day 6: Priya was ordered yesterday -> hard 2-day skip while other eligible suppliers remain!
    run_eatery_wholesale_orders(
        villagers=vs, market=mkt, conflicts=[], relationships=rels, day=6, game_minute=600
    )
    d6_sellers = [tx.seller_id for tx in mkt.trade_ledger if tx.kind == "WHOLESALE" and tx.day == 6]
    assert "priya-potter" not in d6_sellers


def test_bug_v226_04_05_and_rep_band() -> None:
    # Place-name stripping prevents Starlight Library / Lantern Inn false matches
    text = "Elena and Priya want kiln-cart lanes, while Nora and Owen protect Lantern Inn and Starlight Library."
    assert extract_mentioned_item_ids(text) == []
    assert "starlight_almanac" in extract_mentioned_item_ids("Debate over Starlight Almanac pricing")

    # PEACE_ACCORD_TRUCE dampens village-wide tension growth (-1 when delta > 2)
    c = VillageConflict(
        conflictId="c-x",
        scope="EMERGENT",
        title="Test",
        description="Test",
        category="PRICING",
        sideALabel="A",
        sideBLabel="B",
        sideAIds=["bram-blacksmith"],
        sideBIds=["mei-herbalist"],
        tension=50,
        status="ACTIVE",
        createdDay=1,
    )
    apply_conflict_tension_delta(c, delta=6, day=5, peace_truce_active=True)
    assert c.tension == 55  # +6 - 1
    apply_conflict_tension_delta(c, delta=2, day=5, peace_truce_active=True)
    assert c.tension == 57  # unchanged when delta <= 2

    # Rep floor recovery (+1/day when < 35 & 0 hostile edges) + award bonus cap at 85
    vs, rels, _ = _world()
    for e in rels:
        e.affinity = 10
        e.forward_affinity = 10
        e.reverse_affinity = 10
    vs["darius-carpenter"].reputation = 20
    apply_daily_reputation_equilibrium(vs, rels)
    assert vs["darius-carpenter"].reputation == 21

    vs["priya-potter"].reputation = 82
    vs["priya-potter"].craft_xp = 500
    for v in vs.values():
        if v.id != "priya-potter":
            v.reputation = 20
    run_village_steward_election(
        villagers=vs, relationships=rels, alliances=[], active_events=[], bulletin_board=[], day=5, game_minute=720
    )
    assert vs["priya-potter"].reputation == 85


def test_real_v226_03_directed_festival_thaw_and_audit_resume_seq(tmp_path: Path) -> None:
    vs, rels, _ = _world()
    # Symmetric avg is -30 (NOT <= -35), yet reverse direction tariq -> bram is -70!
    edge = _set_edge(rels, "bram-blacksmith", "tariq-farmer", -30, 30, fwd_aff=10, rev_aff=-70)
    fest = WorldEvent(
        eventId="evt-f",
        title="Lantern Festival",
        description="Party",
        kind="FESTIVAL",
        zoneId=ZoneId.TOWN_SQUARE,
        day=5,
        startMinute=600,
        endMinute=720,
        active=True,
    )
    before_rev = get_directed_affinity(edge, "tariq-farmer", "bram-blacksmith")
    before_fwd = get_directed_affinity(edge, "bram-blacksmith", "tariq-farmer")
    _, thawed = maybe_spawn_reconciliation_quest_and_thaw(
        villagers=vs, relationships=rels, conflicts=[], quests=[], active_events=[fest], day=5
    )
    assert thawed >= 1
    assert get_directed_affinity(edge, "tariq-farmer", "bram-blacksmith") == before_rev + 8
    assert get_directed_affinity(edge, "bram-blacksmith", "tariq-farmer") == before_fwd

    # Audit reserve_resume_seq jumps ahead by buffer on resume
    store = SqliteAuditStore(tmp_path / "audit.sqlite3")
    cfg = AuditLogConfig(enabled=True, retention_days=7, include_prompts=False, snapshot_interval_minutes=0)
    sim = VillageSimulation(repository=SqliteWorldRepository(tmp_path / "w.sqlite3"), audit_logger=DetailedAuditLogger(cfg, store))
    run_id = sim.run_id
    sim.audit.close(3.0)
    last_before = store.get_last_seq(run_id)
    assert store.reserve_resume_seq(run_id) == last_before + 64
    store.close()

    # Softened inspiration pacing (WORKING -1/2, REFLECTING +1)
    v = vs["elena-tailor"]
    v.needs.inspiration = 50
    v.activity = ActivityType.WORKING
    for i in range(6):
        tick_villager_needs(v, 1, tick_index=i)
    assert v.needs.inspiration == 47
    v.activity = ActivityType.REFLECTING
    tick_villager_needs(v, 1, tick_index=0)
    assert v.needs.inspiration == 48


@given(priya_gold=st.integers(min_value=100, max_value=1200), treasury=st.integers(min_value=0, max_value=50))
@settings(max_examples=40)
def test_pbt_fiscal_always_preserves_18g_reserve_and_exact_m1(priya_gold: int, treasury: int) -> None:
    vs, _, mkt = _world()
    for v in vs.values():
        v.gold = 100
    vs["priya-potter"].gold = priya_gold
    mkt.treasury_gold = treasury
    before_m1 = compute_total_money_supply(vs, 100, mkt)
    res = apply_daily_fiscal_policy_and_sinks(market=mkt, villagers=vs, day=10, player_gold=100)
    after_m1 = compute_total_money_supply(vs, 100, mkt)
    assert after_m1 == before_m1 - res["externalSink"]
    if treasury >= 18:
        assert mkt.treasury_gold >= 18
