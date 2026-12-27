"""v2.15 Deterministic Unit Tests: Asymmetric Directed Relationships & v2.14 Live Telemetry Fixes."""

from __future__ import annotations

import asyncio
import json
import sys
import time
import types
from typing import Any

from agents.village_agent.agent import (
    ModelRuntimeConfig,
    VillageCognitiveClient,
    parse_npc_conversation_outcome,
)
from world_sim.audit_log import AuditRunRecord, DetailedAuditLogger, FirestoreAuditStore, SqliteAuditStore
from world_sim.civic_dynamics import (
    compute_emotion_objective_behavior_detour,
    evaluate_trade_relationship_policy,
    maybe_run_autonomous_town_vote,
    sync_conflict_crisis_and_consequences,
)
from world_sim.config_loader import AuditLogConfig
from world_sim.engine import VillageSimulation
from world_sim.living_world import (
    adjust_directed_relationship,
    adjust_relationship,
    get_directed_affinity,
    get_directed_trust,
    lookup_directed_affinity,
    maybe_apply_need_detour,
    tick_villager_needs,
)
from world_sim.market_and_conflicts import (
    contribute_to_project,
    create_initial_market,
    maybe_celebrate_villager_birthday,
    maybe_issue_or_repay_community_loan,
    settle_villager_meal,
)
from world_sim.models import (
    ActivityType,
    BulletinPost,
    CommunityLoan,
    CooperativeProject,
    MarketState,
    MemoryEntry,
    RelationshipEdge,
    ScheduleBlock,
    VillagerWant,
    ZoneId,
)
from world_sim.repository import SqliteWorldRepository
from world_sim.roster import create_initial_villagers


def test_directed_relationship_helpers_and_symmetric_fallback() -> None:
    edges: list[RelationshipEdge] = [
        RelationshipEdge(sourceId="bram-blacksmith", targetId="clara-baker", affinity=20, trust=40)
    ]
    # Legacy symmetric edge without directed fields falls back cleanly
    assert get_directed_affinity(edges[0], "bram-blacksmith", "clara-baker") == 20
    assert get_directed_affinity(edges[0], "clara-baker", "bram-blacksmith") == 20

    # Directed update only moves clara -> bram; bram -> clara stays 20!
    edge = adjust_directed_relationship(
        edges, "clara-baker", "bram-blacksmith", delta_affinity=-60, delta_trust=-25, gossip="Bitter snub"
    )
    assert get_directed_affinity(edge, "clara-baker", "bram-blacksmith") == -40
    assert get_directed_affinity(edge, "bram-blacksmith", "clara-baker") == 20
    assert get_directed_trust(edge, "clara-baker", "bram-blacksmith") == 15
    assert get_directed_trust(edge, "bram-blacksmith", "clara-baker") == 40
    assert edge.affinity == -10  # round((20 + -40) / 2)
    assert edge.hostility_tier == "RIVAL"
    assert edge.interactions == 1

    # Symmetric adjust shifts BOTH directions preserving the divergence
    adjust_relationship(edges, "bram-blacksmith", "clara-baker", delta_affinity=10, delta_trust=5)
    assert get_directed_affinity(edge, "bram-blacksmith", "clara-baker") == 30
    assert get_directed_affinity(edge, "clara-baker", "bram-blacksmith") == -30
    assert edge.affinity == 0
    assert edge.interactions == 2

    # count_interaction=False does not double-count
    adjust_directed_relationship(
        edges, "bram-blacksmith", "clara-baker", delta_affinity=-5, delta_trust=0, count_interaction=False
    )
    assert edge.interactions == 2


def test_unilateral_embargo_trade_meal_and_bulletin_authorship() -> None:
    vs = {v.id: v for v in create_initial_villagers()}
    # Canonical pair: (clara-baker, nora-innkeeper). Only nora -> clara is HOSTILE (-42); clara -> nora stays +20!
    rels: list[RelationshipEdge] = [
        RelationshipEdge(sourceId="clara-baker", targetId="nora-innkeeper", affinity=20, trust=40)
    ]
    adjust_directed_relationship(rels, "nora-innkeeper", "clara-baker", delta_affinity=-62, delta_trust=-20)
    assert lookup_directed_affinity(rels, "nora-innkeeper", "clara-baker") == -42
    assert lookup_directed_affinity(rels, "clara-baker", "nora-innkeeper") == 20

    # Nora refuses to sell to Clara, while Clara still happily sells to Nora!
    allowed_nora_sells, _, reason = evaluate_trade_relationship_policy(
        buyer_id="clara-baker",
        seller_id="nora-innkeeper",
        item_id="hearth_stew",
        base_unit_price=14,
        conflicts=[],
        relationships=rels,
    )
    assert not allowed_nora_sells and reason is not None and "Embargoed" in reason

    allowed_clara_sells, _, _ = evaluate_trade_relationship_policy(
        buyer_id="nora-innkeeper",
        seller_id="clara-baker",
        item_id="rosemary_sourdough",
        base_unit_price=10,
        conflicts=[],
        relationships=rels,
    )
    assert allowed_clara_sells

    # Unilateral embargo bulletin is authored by Nora (the hostile party), NOT Clara (source_id)!
    posts: list[BulletinPost] = []
    mkt = MarketState()
    sync_conflict_crisis_and_consequences(
        conflicts=[], relationships=rels, market=mkt, villagers=vs, active_events=[], bulletin_board=posts, day=3, game_minute=600
    )
    assert any("Unilateral Embargo: Nora → Clara" in m for m in mkt.active_modifiers)
    assert len(posts) == 1
    assert posts[0].author.startswith("Nora")
    assert "Against Clara" in posts[0].title

    # Meal refusal also checks host -> guest only: Nora refuses Clara (when at Inn) while Clara still serves Nora
    mkt2 = create_initial_market(vs)
    clara = vs["clara-baker"]
    nora = vs["nora-innkeeper"]
    clara.current_zone = ZoneId.INN
    clara.gold = 60
    clara.inventory = {}
    clara.needs.hunger = 25
    nora.inventory["hearth_stew"] = 5
    meal_note = settle_villager_meal(villager=clara, villagers=vs, market=mkt2, day=3, game_minute=1100, relationships=rels)
    assert meal_note is None or "paid Nora" not in meal_note
    assert clara.gold == 60  # Nora did NOT serve Clara!


def test_asymmetric_overdue_loan_and_autonomous_vote_resentment_and_prompt() -> None:
    vs = {v.id: v for v in create_initial_villagers()}
    vs["owen-librarian"].gold = 40  # Below v2.27 auto-repay threshold max(50, repay + 25)
    rels: list[RelationshipEdge] = []
    adjust_relationship(rels, "mei-herbalist", "owen-librarian", delta_affinity=15, delta_trust=20)
    base_aff = lookup_directed_affinity(rels, "mei-herbalist", "owen-librarian")
    loans = [CommunityLoan(loanId="ln-a", lenderId="mei-herbalist", borrowerId="owen-librarian", amountGold=20, issuedDay=1, status="ACTIVE")]
    maybe_issue_or_repay_community_loan(villagers=vs, relationships=rels, loans=loans, day=4)
    assert lookup_directed_affinity(rels, "mei-herbalist", "owen-librarian") == base_aff - 5
    assert lookup_directed_affinity(rels, "owen-librarian", "mei-herbalist") == base_aff - 2

    # Autonomous vote resentment hits loser -> winner only
    sim = VillageSimulation(repository=SqliteWorldRepository(":memory:"))
    c = sim.conflicts[0]
    c.tension = 96
    c.status = "ESCALATING"
    c.open_conflict_since_day = 2
    # Stack neutral villagers toward side_a so side_a wins decisively
    for vid in sim.villagers:
        if vid not in c.side_a_ids and vid not in c.side_b_ids:
            for aid in c.side_a_ids:
                adjust_relationship(sim.relationships, vid, aid, delta_affinity=50, delta_trust=10)
    vc, _ = maybe_run_autonomous_town_vote(
        conflicts=sim.conflicts,
        relationships=sim.relationships,
        villagers=sim.villagers,
        active_events=sim.active_events,
        bulletin_board=sim.bulletin_board,
        alliances=sim.alliances,
        steward=None,
        day=5,
        game_minute=720,
        last_autonomous_vote_day=None,
    )
    assert vc is not None
    if vc.winning_side == "side_a":
        lid, wid = vc.side_b_ids[0], vc.side_a_ids[0]
        assert lookup_directed_affinity(sim.relationships, lid, wid) < lookup_directed_affinity(sim.relationships, wid, lid)

    # _build_world_context_locked exposes one-sided perspective when |diff| >= 12
    adjust_directed_relationship(sim.relationships, "priya-potter", "darius-carpenter", delta_affinity=-30, delta_trust=-10)
    brief = sim._build_world_context_locked(sim.villagers["priya-potter"], counterpart_id="darius-carpenter")
    assert brief.relationship_summary is not None
    assert "one-sided" in brief.relationship_summary
    assert "Your view of Darius" in brief.relationship_summary


def test_parse_directed_npc_outcome_deltas() -> None:
    raw = json.dumps(
        {
            "v1Mood": "bitter",
            "v2Mood": "content",
            "affinityDelta": -2,
            "trustDelta": -1,
            "v1ToV2AffinityDelta": -10,
            "v2ToV1AffinityDelta": 2,
            "v1ToV2TrustDelta": -8,
            "v2ToV1TrustDelta": 1,
        }
    )
    out = parse_npc_conversation_outcome(raw)
    assert out.v1_to_v2_affinity_delta == -10
    assert out.v2_to_v1_affinity_delta == 2
    assert out.v1_to_v2_trust_delta == -8
    assert out.v2_to_v1_trust_delta == 1


def test_bug_v214_01b_and_02_exhaustion_override_hustle_guard_tiered_eating_and_mood_guard() -> None:
    vs = {v.id: v for v in create_initial_villagers()}
    bram = vs["bram-blacksmith"]
    # Adapted block at minute 600; emergency exhaustion (energy <= 12) overrides it!
    bram.activity = ActivityType.WORKING
    bram.needs.energy = 10
    bram.needs.hunger = 60
    bram.schedule = [
        ScheduleBlock(startMinute=0, endMinute=1440, zoneId=ZoneId.FORGE, activity=ActivityType.WORKING, description="Long shift", isAdapted=True)
    ]
    detoured, reason = maybe_apply_need_detour(bram, 600)
    assert detoured and reason is not None and "exhaustion" in reason.lower()

    # Wealth hustle skipped when tired, hungry, or already flush (>= 160g)
    bram.activity = ActivityType.IDLE
    bram.schedule = [
        ScheduleBlock(startMinute=0, endMinute=1440, zoneId=ZoneId.TOWN_SQUARE, activity=ActivityType.IDLE, description="Idle", isAdapted=False)
    ]
    bram.wants = [VillagerWant(wantId="w1", title="Earn 300g", category="WEALTH", status="FRUSTRATED")]
    bram.needs.energy = 30
    bram.needs.hunger = 80
    bram.gold = 50
    assert compute_emotion_objective_behavior_detour(villager=bram, conflicts=[], relationships=[], same_zone_villagers=[], cur_min=700)[0] is False
    bram.needs.energy = 80
    bram.gold = 200
    assert compute_emotion_objective_behavior_detour(villager=bram, conflicts=[], relationships=[], same_zone_villagers=[], cur_min=700)[0] is False

    # Tiered EATING passive hunger (+14 >= 25g, +8 12-24g, +4 < 12g)
    priya = vs["priya-potter"]
    priya.activity = ActivityType.EATING
    priya.current_zone = ZoneId.INN
    priya.inventory = {}
    for gold, expected_gain in ((5, 4), (15, 8), (30, 14)):
        priya.gold = gold
        priya.needs.hunger = 30
        tick_villager_needs(priya, 1)
        assert priya.needs.hunger == 30 + expected_gain

    # Direct mood="proud" / "delighted" blocked when emotion_valence < 10
    elena = vs["elena-tailor"]
    elena.emotion_valence = -40
    elena.mood = "frustrated"
    elena.needs.hunger = 80
    elena.needs.energy = 80
    elena.inventory["linen_cloaks"] = 3
    proj = CooperativeProject(
        projectId="proj-t",
        title="Test Bridge",
        description="Test",
        targetPoints=2,
        progressPoints=1,
        requiredItems=["linen_cloaks"],
        leadBuilderId="darius-carpenter",
        rewardBuff="Happy",
    )
    contribute_to_project(
        project=proj,
        contributor_id=elena.id,
        contributor_gold=elena.gold,
        contributor_inv=elena.inventory,
        villagers=vs,
        relationships=[],
        active_events=[],
        bulletin_board=[],
        day=3,
        game_minute=600,
        item_id="linen_cloaks",
    )
    assert elena.emotion_valence < 10
    assert elena.mood != "proud"

    elena.emotion_valence = -30
    elena.mood = "bitter"
    rels = [RelationshipEdge(sourceId="elena-tailor", targetId="mei-herbalist", affinity=80, trust=80)]
    vs["mei-herbalist"].inventory["chamomile_tea"] = 4
    maybe_celebrate_villager_birthday(
        villagers=vs, relationships=rels, bulletin_board=[], day=8, game_minute=600
    )
    if elena.emotion_valence < 10:
        assert elena.mood != "delighted"


async def test_bug_v214_01_03_04_timeout_queue_wait_memory_resilience_and_resume_upsert(monkeypatch: Any) -> None:
    # BUG-V214-01 / v2.30 B7: default timeout_sec is 18.0 and queueWaitMs is separated from apiLatencyMs
    cfg = ModelRuntimeConfig(model_id="gemini-4-hydrogen", location="global", thinking_level="LOW", project_id="p")
    assert cfg.timeout_sec == 18.0

    recorded: list[dict[str, Any]] = []
    cfg1 = ModelRuntimeConfig(
        model_id="gemini-4-hydrogen",
        location="global",
        thinking_level="LOW",
        project_id="p",
        max_concurrent_requests=1,
    )

    def _slow_gen(_c: ModelRuntimeConfig, _s: str, _u: str) -> str:
        time.sleep(0.08)
        return "Hello neighbor."

    client = VillageCognitiveClient(config=cfg1, generate_fn=_slow_gen, on_llm_call=recorded.append)
    await asyncio.gather(
        client._call_model_with_resilience("sys", "u1", operation="op1"),
        client._call_model_with_resilience("sys", "u2", operation="op2"),
    )
    assert len(recorded) == 2
    assert max(r["queueWaitMs"] for r in recorded) >= 40
    assert all("queueWaitMs" in r for r in recorded)

    # DetailedAuditLogger.record_llm_call preserves queueWaitMs
    audit = DetailedAuditLogger(AuditLogConfig(enabled=True, include_prompts=False), store=SqliteAuditStore(":memory:"))
    # Verify payload wiring directly with a stub record_event
    captured: list[dict[str, Any]] = []
    monkeypatch.setattr(audit, "record_event", lambda **kw: captured.append(kw))
    audit.record_llm_call({"operation": "op2", "status": "ok", "latencyMs": 90, "queueWaitMs": 55})
    assert captured and captured[0]["payload"]["queueWaitMs"] == 55
    audit.close()

    # BUG-V214-03: append_memory_cached survives repo failure and preserves RAM cache
    sim = VillageSimulation(repository=SqliteWorldRepository(":memory:"))
    sim._memory_cache["clara-baker"] = []

    def _boom(*_a: Any, **_kw: Any) -> None:
        raise TimeoutError("simulated firestore timeout")

    monkeypatch.setattr(sim.repo, "append_memory", _boom)
    mem = MemoryEntry(memoryId="m-1", villagerId="clara-baker", kind="OBSERVATION", summary="Kept in RAM", importance=5, gameDay=1, gameMinute=400)
    await sim.append_memory_cached(mem)
    assert any(m.memory_id == "m-1" for m in sim._memory_cache["clara-baker"])

    # BUG-V214-04: FirestoreAuditStore.upsert_run omits startedAt/initialConflicts when resumed=True
    writes: list[tuple[dict[str, Any], bool]] = []

    class _FakeDoc:
        def set(self, doc: dict[str, Any], merge: bool = False, timeout: float | None = None) -> None:
            writes.append((doc, merge))

    class _FakeCol:
        def document(self, _rid: str) -> _FakeDoc:
            return _FakeDoc()

    class _FakeClient:
        def __init__(self, **_kw: Any) -> None:
            pass

        def collection(self, _name: str) -> _FakeCol:
            return _FakeCol()

    fake_fs = types.SimpleNamespace(Client=_FakeClient)
    fake_gc = types.SimpleNamespace(firestore=fake_fs)
    monkeypatch.setitem(sys.modules, "google.cloud.firestore", fake_fs)
    monkeypatch.setitem(sys.modules, "google.cloud", fake_gc)

    store = FirestoreAuditStore(project_id="p")
    run_new = AuditRunRecord(
        run_id="r-1", world_id="w", revision="rev1", writer_id="wr1", env="nonprod",
        started_at="2026-12-22T01:00:00Z", previous_run_id="r-0", initial_conflicts=["C1"], metadata={"resumed": False},
    )
    run_resumed = AuditRunRecord(
        run_id="r-1", world_id="w", revision="rev2", writer_id="wr2", env="nonprod",
        started_at="2026-12-22T02:00:00Z", previous_run_id=None, initial_conflicts=[], metadata={"resumed": True},
    )
    store.upsert_run(run_new)
    store.upsert_run(run_resumed)
    assert "startedAt" in writes[0][0] and "initialConflicts" in writes[0][0]
    assert "startedAt" not in writes[1][0] and "initialConflicts" not in writes[1][0] and "previousRunId" not in writes[1][0]
    assert writes[1][0]["resumedAt"] == "2026-12-22T02:00:00Z"
