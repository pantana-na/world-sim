"""v2.26 unit + Hypothesis PBT tests covering civic depth (1A-7A) & 36-day audit fixes (BUG-V225-01..07)."""

from __future__ import annotations

import asyncio
import json
from typing import Any
from unittest.mock import AsyncMock

from hypothesis import given, settings
from hypothesis import strategies as st

from agents.village_agent.agent import (
    CognitiveDegradedError,
    ModelRuntimeConfig,
    VillageCognitiveClient,
    parse_npc_conversation_outcome,
)
from world_sim.audit_log import build_compact_state_payload
from world_sim.civic_dynamics import (
    active_champion_ids,
    classify_conflict_binding_policy,
    evaluate_trade_relationship_policy,
    execute_conflict_lobbying_or_town_vote,
    has_active_policy,
    is_policy_active,
    maybe_form_village_alliances,
    resolve_policy_fields,
    run_village_steward_election,
    sync_conflict_crisis_and_consequences,
)
from world_sim.engine import VillageSimulation
from world_sim.live_voice import build_vocal_delivery_instruction
from world_sim.living_world import (
    ITEM_BY_ID,
    canonical_pair,
    create_initial_relationships,
    seed_villager_inventories,
    tick_villager_needs,
)
from world_sim.market_and_conflicts import (
    apply_conflict_tension_delta,
    apply_daily_fiscal_policy_and_sinks,
    create_initial_market,
    maybe_npc_market_trade,
    maybe_spawn_reconciliation_quest_and_thaw,
    maybe_spawn_traveling_caravan,
    seed_villager_economy_and_wants,
)
from world_sim.models import (
    ActivityType,
    AlliancePact,
    HarvestFairResult,
    RelationshipEdge,
    VillageConflict,
    VillageQuest,
    WorldEvent,
)
from world_sim.repository import SqliteWorldRepository
from world_sim.roster import create_initial_villagers


def _set_edge(rels: list[RelationshipEdge], a: str, b: str, aff: int, trust: int = 30) -> RelationshipEdge:
    s, t = canonical_pair(a, b)
    edge = next((e for e in rels if e.source_id == s and e.target_id == t), None)
    if edge is None:
        edge = RelationshipEdge(sourceId=s, targetId=t, affinity=aff, trust=trust)
        rels.append(edge)
    edge.affinity = aff
    edge.trust = trust
    edge.forward_affinity = aff
    edge.reverse_affinity = aff
    edge.forward_trust = trust
    edge.reverse_trust = trust
    return edge


def _setup_world() -> tuple[dict[str, Any], list[RelationshipEdge], Any]:
    vs = {v.id: v for v in create_initial_villagers()}
    seed_villager_inventories(vs)
    seed_villager_economy_and_wants(vs, day=1)
    rels = create_initial_relationships()
    mkt = create_initial_market(vs)
    return vs, rels, mkt


def _sample_conflict(
    *,
    cid: str = "c-test",
    category: str = "PRICING",
    title: str = "Rosemary Sourdough Price-Spike Row",
    side_a: str = "Raise Artisan Floor",
    side_b: str = "Cap Loaf Prices",
    status: str = "ACTIVE",
    tension: int = 70,
) -> VillageConflict:
    return VillageConflict(
        conflictId=cid,
        scope="MAJOR",
        title=title,
        description=f"Dispute over {title}.",
        category=category,  # type: ignore[arg-type]
        sideALabel=side_a,
        sideBLabel=side_b,
        sideAIds=["clara-baker", "bram-blacksmith"],
        sideBIds=["tariq-farmer", "nora-innkeeper"],
        tension=tension,
        status=status,  # type: ignore[arg-type]
        createdDay=1,
    )


def test_1a_fair_champion_window_and_signature_bonus() -> None:
    fair = HarvestFairResult(
        day=7,
        culinaryChampionId="nora-innkeeper",
        culinaryChampionName="Nora",
        artisanChampionId="elena-tailor",
        artisanChampionName="Elena",
        summary="Day 7 Harvest Fair",
    )
    assert active_champion_ids(fair, "bram-blacksmith", 10, day=12) == {
        "nora-innkeeper",
        "elena-tailor",
        "bram-blacksmith",
    }
    assert active_champion_ids(fair, "bram-blacksmith", 10, day=17) == {"bram-blacksmith"}
    assert active_champion_ids(fair, "bram-blacksmith", 10, day=20) == set()

    buyer_id = next(bid for bid in ITEM_BY_ID["linen_cloaks"].preferred_by if bid != "elena-tailor")
    vs1, rels1, mkt1 = _setup_world()
    vs2, rels2, mkt2 = _setup_world()
    for vs, rels in ((vs1, rels1), (vs2, rels2)):
        vs["elena-tailor"].inventory = {"linen_cloaks": 5}
        vs[buyer_id].gold = 150
        vs[buyer_id].inventory = {}
        _set_edge(rels, "elena-tailor", buyer_id, 30, 50)

    maybe_npc_market_trade(
        v1=vs1["elena-tailor"],
        v2=vs1[buyer_id],
        market=mkt1,
        conflicts=[],
        relationships=rels1,
        day=8,
        game_minute=600,
    )
    maybe_npc_market_trade(
        v1=vs2["elena-tailor"],
        v2=vs2[buyer_id],
        market=mkt2,
        conflicts=[],
        relationships=rels2,
        day=8,
        game_minute=600,
        champion_ids={"elena-tailor"},
    )
    assert vs2["elena-tailor"].gold == vs1["elena-tailor"].gold + 1


def test_2a_steward_festival_text_matches_plus_five() -> None:
    from world_sim.civic_dynamics import _STEWARD_POLICY_BY_VILLAGER

    for code, _title, effect in _STEWARD_POLICY_BY_VILLAGER.values():
        if code == "HARVEST_FESTIVAL_SPIRIT":
            assert "+5" in effect
            assert "+6" not in effect


def test_4a_rowan_reputation_affects_endorsement_compromise_and_pricing() -> None:
    vs, rels, _ = _setup_world()
    for v in vs.values():
        v.reputation = 50
        v.craft_xp = 0
        v.gold = 100
        _set_edge(rels, v.id, "player", 20, 60)
    # Force top-3 nominees to be clara, bram, owen (+ priya endorsed replacing 3rd)
    vs["clara-baker"].reputation = 70
    vs["bram-blacksmith"].reputation = 65
    vs["owen-librarian"].reputation = 60
    for v in vs.values():
        if v.id not in ("clara-baker", "priya-potter", "bram-blacksmith"):
            _set_edge(rels, v.id, "clara-baker", 18, 50)
            _set_edge(rels, v.id, "bram-blacksmith", -10, 50)
            _set_edge(rels, v.id, "priya-potter", 0, 50)

    low_term = run_village_steward_election(
        villagers=vs,
        relationships=rels,
        alliances=[],
        active_events=[],
        bulletin_board=[],
        day=5,
        game_minute=720,
        endorsed_candidate_id="priya-potter",
        player_reputation=20,
    )
    vs["clara-baker"].reputation = 70
    high_term = run_village_steward_election(
        villagers=vs,
        relationships=rels,
        alliances=[],
        active_events=[],
        bulletin_board=[],
        day=5,
        game_minute=720,
        endorsed_candidate_id="priya-potter",
        player_reputation=90,
    )
    assert high_term.vote_tallies["Priya"] > low_term.vote_tallies["Priya"]

    # Low-credibility Rowan stranger pays +15% caution surcharge when -10 < aff < 20
    edge_rowan = RelationshipEdge(sourceId="clara-baker", targetId="player", affinity=10, trust=30)
    ok_low, price_low, reason_low = evaluate_trade_relationship_policy(
        buyer_id="player",
        seller_id="clara-baker",
        item_id="rosemary_sourdough",
        base_unit_price=20,
        conflicts=[],
        relationships=[edge_rowan],
        is_player_trade=True,
        player_reputation=30,
    )
    ok_mid, price_mid, _ = evaluate_trade_relationship_policy(
        buyer_id="player",
        seller_id="clara-baker",
        item_id="rosemary_sourdough",
        base_unit_price=20,
        conflicts=[],
        relationships=[edge_rowan],
        is_player_trade=True,
        player_reputation=60,
    )
    assert ok_low and ok_mid
    assert price_low == 23 and price_mid == 20
    assert reason_low and "low-credibility" in reason_low.lower()

    # Trusted Pillar Rowan (>=75) gets +1 extra tension drop on player-convened compromise
    c_mid = _sample_conflict(cid="c-mid", tension=40)
    c_hi = _sample_conflict(cid="c-hi", tension=40)
    for vv in vs.values():
        vv.reputation = 50
    for e in rels:
        if e.source_id in vs and e.target_id in vs:
            e.affinity = 0
            e.forward_affinity = 0
            e.reverse_affinity = 0
    execute_conflict_lobbying_or_town_vote(
        conflict=c_mid, stance="compromise", note="mid", relationships=rels, villagers=vs,
        active_events=[], day=5, game_minute=720, convened_by_player=True, player_reputation=50,
    )
    execute_conflict_lobbying_or_town_vote(
        conflict=c_hi, stance="compromise", note="hi", relationships=rels, villagers=vs,
        active_events=[], day=5, game_minute=720, convened_by_player=True, player_reputation=90,
    )
    assert c_mid.winning_side == "compromise" and c_hi.winning_side == "compromise"
    assert c_hi.tension == c_mid.tension - 1


def test_5a_typed_binding_policies_expiry_and_stall_toll_conservation() -> None:
    c_cap = _sample_conflict(side_b="Cap Loaf Prices")
    code, items, exp = classify_conflict_binding_policy(c_cap, "side_b", day=5)
    assert code == "PRICE_CAP"
    assert "rosemary_sourdough" in items
    assert exp == 15

    c_toll = _sample_conflict(side_a="Fund Bridge via Stall Tolls")
    assert classify_conflict_binding_policy(c_toll, "side_a", day=5)[0] == "STALL_TOLL_SHARE"
    assert classify_conflict_binding_policy(_sample_conflict(category="RUMOR"), "side_a", day=5)[0] == "RUMOR_ACCOUNTABILITY"
    assert classify_conflict_binding_policy(_sample_conflict(category="ZONING"), "side_a", day=5)[0] == "PEACE_ACCORD_TRUCE"
    assert classify_conflict_binding_policy(_sample_conflict(category="RESOURCE"), "side_a", day=5)[0] == "SHARED_RESOURCE_QUOTA"
    assert classify_conflict_binding_policy(c_cap, "compromise", day=5)[0] == "COMPROMISE_MODERATE"

    # Legacy backfill & expiry
    legacy = _sample_conflict(status="RESOLVED")
    legacy.winning_side = "side_b"
    legacy.resolved_day = 5
    legacy.policy_effect = "Majority passed 'Shopkeepers & Inn' (6-4-0)"
    l_code, _, l_exp = resolve_policy_fields(legacy)
    assert l_code == "PRICE_CAP" and l_exp == 15
    assert is_policy_active(legacy, day=15) is True
    assert is_policy_active(legacy, day=16) is False
    assert has_active_policy([legacy], "PRICE_CAP", day=10) is True
    assert has_active_policy([legacy], "PRICE_CAP", day=20) is False

    # Stacking 5 PRICE_CAP policies caps at -20% (not -50%)
    caps = []
    for i in range(5):
        cc = _sample_conflict(cid=f"c-{i}", status="RESOLVED")
        cc.winning_side = "side_b"
        cc.policy_code = "PRICE_CAP"
        cc.policy_effect = "Cap"
        cc.policy_expires_day = 20
        caps.append(cc)
    _, adj, _ = evaluate_trade_relationship_policy(
        buyer_id="tariq-farmer",
        seller_id="clara-baker",
        item_id="rosemary_sourdough",
        base_unit_price=100,
        conflicts=caps,
        relationships=[RelationshipEdge(sourceId="clara-baker", targetId="tariq-farmer", affinity=20, trust=40)],
        day=10,
    )
    assert adj == 80

    # STALL_TOLL_SHARE transfers 1g to Treasury while preserving exact M1
    buyer_id = next(bid for bid in ITEM_BY_ID["linen_cloaks"].preferred_by if bid != "elena-tailor")
    vs, rels, mkt = _setup_world()
    vs["elena-tailor"].inventory = {"linen_cloaks": 5}
    vs[buyer_id].gold = 150
    vs[buyer_id].inventory = {}
    _set_edge(rels, "elena-tailor", buyer_id, 30, 50)
    toll_c = _sample_conflict(cid="c-toll", status="RESOLVED")
    toll_c.winning_side = "side_a"
    toll_c.policy_code = "STALL_TOLL_SHARE"
    toll_c.policy_effect = "Stall Tolls"
    toll_c.policy_expires_day = 20
    before_sum = vs["elena-tailor"].gold + vs[buyer_id].gold + mkt.treasury_gold
    before_tr = mkt.treasury_gold
    maybe_npc_market_trade(
        v1=vs["elena-tailor"],
        v2=vs[buyer_id],
        market=mkt,
        conflicts=[toll_c],
        relationships=rels,
        day=8,
        game_minute=600,
    )
    # v2.29: STALL_TOLL_SHARE raises local sales tax from 5% to 10% (20g * 10% = 2g)
    assert mkt.treasury_gold == before_tr + 2
    assert vs["elena-tailor"].gold + vs[buyer_id].gold + mkt.treasury_gold == before_sum

    # PEACE_ACCORD_TRUCE extends truce shield from 4 to 6 days
    truce = _sample_conflict(status="COMPROMISED", tension=25)
    truce.resolved_day = 10
    truce.policy_code = "PEACE_ACCORD_TRUCE"
    apply_conflict_tension_delta(truce, delta=8, day=15)
    assert truce.tension == 25
    apply_conflict_tension_delta(truce, delta=8, day=16)
    assert truce.tension == 33


def test_6a_sell_direction_and_crisis_shock_category_gating() -> None:
    # Clara -> player is HOSTILE (-50), player -> Clara is warm (+40)
    edge = RelationshipEdge(
        sourceId="clara-baker",
        targetId="player",
        affinity=-5,
        trust=30,
        forwardAffinity=-50,
        reverseAffinity=40,
        forwardTrust=10,
        reverseTrust=60,
    )
    # Rowan selling to Clara MUST inspect Clara -> player (-50) and refuse!
    ok_sell, _, reason = evaluate_trade_relationship_policy(
        buyer_id="clara-baker",
        seller_id="player",
        item_id="wild_berries",
        base_unit_price=10,
        conflicts=[],
        relationships=[edge],
        is_player_trade=True,
    )
    assert ok_sell is False
    assert reason and "Clara" in reason

    # RUMOR OPEN_CONFLICT must NOT emit Crisis Shock (+25%); PRICING must!
    vs, rels, mkt = _setup_world()
    c_rumor = _sample_conflict(cid="c-rumor", category="RUMOR", tension=95, status="ESCALATING")
    c_price = _sample_conflict(cid="c-price", category="PRICING", tension=95, status="ESCALATING")
    sync_conflict_crisis_and_consequences(
        conflicts=[c_rumor, c_price],
        relationships=rels,
        market=mkt,
        villagers=vs,
        active_events=[],
        bulletin_board=[],
        day=5,
        game_minute=600,
    )
    assert not any("Crisis Supply Shock" in s for s in c_rumor.active_consequences)
    assert any("Crisis Supply Shock" in s for s in c_price.active_consequences)


def test_7a_live_voice_parity_and_1v1_third_party_gossip() -> None:
    vs, rels, _ = _setup_world()
    v = vs["clara-baker"]
    # Directed affinity -36 (HOSTILE) even though symmetric tier is NORMAL
    edge = RelationshipEdge(
        sourceId="clara-baker",
        targetId="player",
        affinity=5,
        trust=20,
        hostilityTier="NORMAL",
        forwardAffinity=-36,
        reverseAffinity=46,
    )
    instr = build_vocal_delivery_instruction(
        villager=v,
        relationship_edge=edge,
        group_names=["Clara", "Bram"],
        peer_relationship_lines=["Bram: Rival [RIVAL] (affinity=-20, trust=30)"],
        remaining_schedule=["12:00-13:00 (bakery, EATING): Lunch break"],
    )
    assert "ACTIVE EMBARGO" in instr
    assert "Bram: Rival" in instr
    assert "Lunch break" in instr
    assert "Shop button" in instr  # BUG-V225-06 trade guard

    # 1:1 Live thirdPartyDeltas parsed & clamped
    cog = VillageCognitiveClient(ModelRuntimeConfig(model_id="m", location="us-central1", thinking_level="LOW", project_id="p"))
    cog._call_model_with_resilience = AsyncMock(  # type: ignore[method-assign]
        return_value=json.dumps(
            {
                "summary": "Discussed buying bread and heard about Bram's high prices.",
                "mood": "guarded",
                "affinityDelta": 2,
                "trustDelta": 1,
                "secretGrudge": False,
                "thirdPartyDeltas": [
                    {"toId": "bram-blacksmith", "affinityDelta": -15, "trustDelta": -10, "reason": "Price complaint"}
                ],
            }
        )
    )
    rx, summ, secret = asyncio.run(
        cog.evaluate_player_live_conversation_outcome(
            villager=v,
            transcript=[("Rowan", "Bram overcharges!"), ("Clara", "Hmm.")],
            game_day=2,
            game_minute=600,
            caller_email="u@example.com",
            remaining_schedule=["12:00-13:00 (bakery, EATING): Lunch"],
            all_villager_ids=list(vs.keys()),
        )
    )
    assert secret is False
    assert "Discussed" in summ
    assert len(rx.third_party_deltas) == 1
    assert rx.third_party_deltas[0]["affinityDelta"] == -8
    assert rx.third_party_deltas[0]["trustDelta"] == -6
    assert rx.third_party_deltas[0]["secret"] is True


def test_bug_v225_01_02_03_04_05_and_real_fixes() -> None:
    vs, rels, mkt = _setup_world()

    # BUG-V225-01: step=1 SOCIALIZING restores inspiration (no 1//2==0 collapse); SLEEPING recovers toward 30 & drifts social
    v = vs["tariq-farmer"]
    v.needs.inspiration = 10
    v.needs.social = 80
    v.activity = ActivityType.SOCIALIZING
    for i in range(6):
        tick_villager_needs(v, 1, tick_index=i)
    assert v.needs.inspiration == 12  # +1 on ticks 0, 3 (v2.27 softened pacing)

    v.needs.inspiration = 20
    v.needs.social = 90
    v.activity = ActivityType.SLEEPING
    for i in range(12):
        tick_villager_needs(v, 1, tick_index=i)
    assert v.needs.inspiration == 23
    assert v.needs.social == 88

    # BUG-V225-02: unused coalition name picked after dissolution
    alliances = [
        AlliancePact(
            allianceId="a1",
            name="Lantern & Hearth Compact",
            memberIds=["elena-tailor", "tariq-farmer"],
            formedDay=2,
            sharedCause="Trade",
        )
    ]
    _set_edge(rels, "nora-innkeeper", "owen-librarian", 80, 80)
    new_pact = maybe_form_village_alliances(
        villagers=vs,
        relationships=rels,
        conflicts=[],
        projects=[],
        alliances=alliances,
        bulletin_board=[],
        day=5,
        game_minute=600,
    )
    assert new_pact is not None
    assert new_pact.name != "Lantern & Hearth Compact"

    # BUG-V225-03: tabloid retry on truncated JSON + explicit TimeoutError formatting
    cog = VillageCognitiveClient(ModelRuntimeConfig(model_id="m", location="us-central1", thinking_level="LOW", project_id="p"))
    cog._call_model_with_resilience = AsyncMock(  # type: ignore[method-assign]
        side_effect=[
            '{"headline": "Truncated...',
            json.dumps(
                {
                    "headline": "Full Edition!",
                    "subheadline": "Extra!",
                    "summary": "All facts included.",
                    "highlights": ["Scoop 1"],
                }
            ),
        ]
    )
    tab = asyncio.run(
        cog.rewrite_chronicle_tabloid(
            day=5,
            base_headline="Day 5",
            base_summary="Summary",
            base_highlights=["H1"],
            weather_summary="Sunny",
            facts={},
        )
    )
    assert tab is not None and tab["headline"] == "Full Edition!"
    assert cog._call_model_with_resilience.await_count == 2

    # REAL-V225-01: NPC RIVAL with trust 30 trades at +20% surcharge; trust 20 still locked out
    edge_riv = RelationshipEdge(sourceId="bram-blacksmith", targetId="clara-baker", affinity=-20, trust=30)
    ok30, p30, _ = evaluate_trade_relationship_policy(
        buyer_id="clara-baker",
        seller_id="bram-blacksmith",
        item_id="iron_hinges",
        base_unit_price=20,
        conflicts=[],
        relationships=[edge_riv],
    )
    assert ok30 is True and p30 == 24
    edge_riv.trust = 20
    ok20, _, _ = evaluate_trade_relationship_policy(
        buyer_id="clara-baker",
        seller_id="bram-blacksmith",
        item_id="iron_hinges",
        base_unit_price=20,
        conflicts=[],
        relationships=[edge_riv],
    )
    assert ok20 is False

    # REAL-V225-01 & 04: Caravan prioritizes 0-sale seller & renames Caravan Master Zahra
    board: list[Any] = []
    evts: list[WorldEvent] = []
    for vv in vs.values():
        vv.season_craft_xp = 20
    vs["bram-blacksmith"].season_craft_xp = 0
    vs["bram-blacksmith"].inventory["iron_hinges"] = 5
    maybe_spawn_traveling_caravan(
        market=mkt, active_events=evts, bulletin_board=board, day=4, game_minute=720, villagers=vs, player_gold=100
    )
    assert any(p.author == "Caravan Master Zahra's Guild" for p in board)
    assert any(tx.seller_id == "bram-blacksmith" and tx.kind == "EXPORT" for tx in mkt.trade_ledger)

    # REAL-V225-02: parse v1SecretGrudge / v2SecretGrudge
    out = parse_npc_conversation_outcome(json.dumps({"affinityDelta": -5, "v1SecretGrudge": True}))
    assert out.v1_secret_grudge is True and out.v2_secret_grudge is False

    # v2.29: Zero artificial M1 road-levy sink (Treasury stays at 20g when no wealth tax / stipend triggers)
    vs_f, _, mkt_f = _setup_world()
    for vv in vs_f.values():
        vv.gold = 100
    mkt_f.treasury_gold = 20
    apply_daily_fiscal_policy_and_sinks(villagers=vs_f, player_gold=100, market=mkt_f, day=5, steward_policy_code=None)
    assert mkt_f.treasury_gold == 20

    # REAL-V225-04: rotate stale OPEN Broker Peace quest >= 8 days old
    quests = [
        VillageQuest(
            questId="quest-peace-bram-clara",
            title="Broker Peace: Bram & Clara",
            description="Old peace quest",
            giverId="bram-blacksmith",
            targetVillagerId="clara-baker",
            requiredItemId="chamomile_tea",
            rewardItemId="iron_hinges",
            status="OPEN",
            createdDay=2,
        )
    ]
    maybe_spawn_reconciliation_quest_and_thaw(
        villagers=vs, relationships=rels, conflicts=[], quests=quests, active_events=[], day=10
    )
    assert all(q.quest_id != "quest-peace-bram-clara" for q in quests)

    # BUG-V225-04: Season 2+ rollover preserves earned friendships
    sim = VillageSimulation(repository=SqliteWorldRepository(":memory:"))
    sim.day = 11
    for c in sim.conflicts:
        c.status = "RESOLVED"
    e_cd = _set_edge(sim.relationships, "clara-baker", "darius-carpenter", 85, 70)
    sim._on_day_rollover_locked(10)
    assert e_cd.affinity == 85

    # Compact audit snapshot includes fa/ra/fh/rh
    compact = build_compact_state_payload(sim.get_snapshot())
    r0 = compact["relationships"][0]
    assert {"fa", "ra", "fh", "rh"}.issubset(r0.keys())


@given(n_caps=st.integers(min_value=0, max_value=6), n_floors=st.integers(min_value=0, max_value=6))
@settings(max_examples=40)
def test_pbt_stacked_binding_policies_bounded_20_pct(n_caps: int, n_floors: int) -> None:
    conflicts: list[VillageConflict] = []
    for i in range(n_caps):
        c = _sample_conflict(cid=f"cap-{i}", status="RESOLVED")
        c.policy_code = "PRICE_CAP"
        c.policy_effect = "Cap"
        c.policy_expires_day = 30
        conflicts.append(c)
    for i in range(n_floors):
        c = _sample_conflict(cid=f"flr-{i}", status="RESOLVED")
        c.policy_code = "PRICE_FLOOR"
        c.policy_effect = "Floor"
        c.policy_expires_day = 30
        conflicts.append(c)
    ok, price, _ = evaluate_trade_relationship_policy(
        buyer_id="tariq-farmer",
        seller_id="clara-baker",
        item_id="rosemary_sourdough",
        base_unit_price=100,
        conflicts=conflicts,
        relationships=[RelationshipEdge(sourceId="clara-baker", targetId="tariq-farmer", affinity=20, trust=40)],
        day=10,
    )
    assert ok is True
    assert 80 <= price <= 120


def test_bug_v225_03_timeout_error_class_name_preserved() -> None:
    exc = TimeoutError()
    err_label = f"{type(exc).__name__}: {exc}".strip().rstrip(":")
    assert err_label == "TimeoutError"
    assert "TimeoutError" in str(CognitiveDegradedError(f"Upstream Gemini 4 Hydrogen unavailable: {err_label}"))
