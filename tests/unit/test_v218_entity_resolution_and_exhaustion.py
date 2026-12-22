"""v2.18 Deterministic Unit Tests: Canonical entity resolution for beliefs/conflicts, outcome timeout & exhaustion guard."""

from __future__ import annotations

from typing import Any

from agents.village_agent.agent import ModelRuntimeConfig, VillageCognitiveClient
from world_sim.engine import VillageSimulation
from world_sim.living_world import adjust_directed_relationship, get_directed_trust
from world_sim.market_and_conflicts import (
    apply_daily_fiscal_policy_and_sinks,
    create_initial_market,
    seed_villager_economy_and_wants,
)
from world_sim.models import BeliefUpdate, ConflictProposal
from world_sim.repository import SqliteWorldRepository
from world_sim.roster import create_initial_villagers


def test_bug_v217_01_short_name_belief_source_resolves_for_trust_gate_verify_and_debunk() -> None:
    sim = VillageSimulation(repository=SqliteWorldRepository(":memory:"))
    clara = sim.villagers["clara-baker"]
    mateo = sim.villagers["mateo-fisher"]
    tariq = sim.villagers["tariq-farmer"]

    assert sim._resolve_entity_id_locked("mateo") == "mateo-fisher"
    assert sim._resolve_entity_id_locked("Tariq (Farmer)") == "tariq-farmer"
    assert sim._resolve_entity_id_locked("Rowan") == "player"
    assert sim._resolve_entity_id_locked("clara-baker") == "clara-baker"

    # 1. Low-trust (< 25) short-name source "mateo" is dismissed by trust gate and logs audit event
    adjust_directed_relationship(sim.relationships, clara.id, mateo.id, delta_affinity=-20, delta_trust=-20)
    assert get_directed_trust(sim._find_relationship_edge(clara.id, mateo.id), clara.id, mateo.id) < 25  # type: ignore[arg-type]
    sim._apply_belief_update_locked(
        clara,
        BeliefUpdate(claim="The flour mill ran dry", source="mateo", confidence=0.8, verified=False, debunked=False),
        mateo.id,
        2,
    )
    assert not any("flour mill" in b.claim.lower() for b in clara.beliefs)

    # 2. Trusted short-name source "tariq" stores canonical ID and receives +4 directed trust on verification
    adjust_directed_relationship(sim.relationships, clara.id, tariq.id, delta_affinity=0, delta_trust=20)
    t_before = get_directed_trust(sim._find_relationship_edge(clara.id, tariq.id), clara.id, tariq.id)  # type: ignore[arg-type]
    sim._apply_belief_update_locked(
        clara,
        BeliefUpdate(claim="Berries are ripe early", source="Tariq", confidence=0.9, verified=True, debunked=False),
        tariq.id,
        2,
    )
    stored = next(b for b in clara.beliefs if "berries are ripe" in b.claim.lower())
    assert stored.source == "tariq-farmer"
    assert get_directed_trust(sim._find_relationship_edge(clara.id, tariq.id), clara.id, tariq.id) == t_before + 4  # type: ignore[arg-type]

    # 3. Debunking short-name rumor penalizes canonical target (-8 rep, -10 directed trust) & prints display name!
    rep_before = tariq.reputation
    trust_before_debunk = get_directed_trust(sim._find_relationship_edge(clara.id, tariq.id), clara.id, tariq.id)  # type: ignore[arg-type]
    sim._apply_belief_update_locked(
        clara,
        BeliefUpdate(claim="Inn stew doubled in price", source="tariq", confidence=0.7, verified=False, debunked=False),
        tariq.id,
        3,
    )
    sim._apply_belief_update_locked(
        clara,
        BeliefUpdate(claim="Inn stew doubled in price", source="nora", confidence=1.0, verified=False, debunked=True),
        "nora-innkeeper",
        3,
    )
    assert tariq.reputation == rep_before - 8
    assert get_directed_trust(sim._find_relationship_edge(clara.id, tariq.id), clara.id, tariq.id) == trust_before_debunk - 10  # type: ignore[arg-type]
    fc = next(p for p in sim.bulletin_board if p.post_id.startswith("post-factcheck-"))
    assert "Rumor from Tariq Debunked" in fc.title

    # 4. Proposed conflict otherVillagerId resolves short name too
    before_c = len(sim.conflicts)
    sim._apply_conflict_updates_locked(
        proposer_id=clara.id,
        conflict_id=None,
        tension_delta=0,
        proposed_conflict=ConflictProposal(
            title="Lantern Oil Dispute",
            description="Test",
            category="PRICING",
            sideALabel="Lower",
            sideBLabel="Keep",
            otherVillagerId="bram",
        ),
        cur_day=4,
    )
    assert len(sim.conflicts) == before_c + 1
    assert "bram-blacksmith" in sim.conflicts[-1].side_b_ids


def test_v218_exhaustion_blocks_chat_and_stipend_recipients_recorded() -> None:
    sim = VillageSimulation(repository=SqliteWorldRepository(":memory:"))
    clara = sim.villagers["clara-baker"]
    nora = sim.villagers["nora-innkeeper"]
    clara.position = nora.position.model_copy()
    clara.needs.energy = 15
    nora.needs.energy = 80
    sim.game_minute = 720
    pairs = sim.step_deterministic(ticks=1, persist=False)
    assert not any(clara.id in p for p in pairs)

    vs = {v.id: v for v in create_initial_villagers()}
    seed_villager_economy_and_wants(vs)
    mkt = create_initial_market(vs)
    mkt.treasury_gold = 15
    vs["owen-librarian"].gold = 20
    res = apply_daily_fiscal_policy_and_sinks(
        market=mkt, villagers=vs, day=6, steward_policy_code="FAIR_TRADE_REBATE", player_gold=100
    )
    assert res["stipendRecipients"] == ["Owen (+4g)"]
    assert any("hardship stipend" in g for g in vs["owen-librarian"].known_gossip)


async def test_bug_v217_02_outcome_eval_uses_16s_timeout_and_1536_tokens() -> None:
    seen_cfg: list[ModelRuntimeConfig] = []

    def _fake(cfg: ModelRuntimeConfig, _s: str, _u: str) -> str:
        seen_cfg.append(cfg)
        return '{"affinityDelta": 0, "trustDelta": 0}'

    client = VillageCognitiveClient(
        config=ModelRuntimeConfig("gemini-4-hydrogen", "global", "LOW", "p"),
        generate_fn=_fake,
    )
    vs: dict[str, Any] = {v.id: v for v in create_initial_villagers()}
    await client.evaluate_npc_conversation_outcome(
        vs["clara-baker"], vs["nora-innkeeper"], [("Clara", "Hi")], 1, 600
    )
    assert seen_cfg and seen_cfg[0].timeout_sec == 16.0 and seen_cfg[0].max_output_tokens == 1536
