"""v2.9 Unit Tests: Cooperative Village Guild Projects (Exact Coin Conservation + Completion Festival),
Reputation/Credibility Grounding in WorldContextBrief & Rumor-Monger Credibility Penalty."""

from __future__ import annotations

from fastapi.testclient import TestClient

from agents.village_agent.agent import ModelRuntimeConfig, VillageCognitiveClient
from world_sim.app import create_app
from world_sim.engine import VillageSimulation
from world_sim.market_and_conflicts import maybe_villager_contribute_to_project
from world_sim.models import BeliefUpdate
from world_sim.repository import SqliteWorldRepository


def _make_client() -> tuple[TestClient, VillageSimulation]:
    cog = VillageCognitiveClient(
        config=ModelRuntimeConfig("gemini-4-hydrogen", "global", "LOW", "test-proj", max_retries=0),
        generate_fn=lambda _c, _s, _u: "Together we can finish the footbridge, Rowan!",
    )
    sim = VillageSimulation(repository=SqliteWorldRepository(":memory:"), cognitive_client=cog)
    app = create_app(simulation=sim, enable_background_loop=False)
    return TestClient(app), sim


def test_cooperative_project_api_conservation_and_completion_festival(monkeypatch) -> None:
    monkeypatch.setenv("ENV", "local")
    monkeypatch.delenv("K_SERVICE", raising=False)
    client, sim = _make_client()

    total_gold_before = sim.player_avatar.gold + sum(v.gold for v in sim.villagers.values())
    sim.player_avatar.inventory["oak_planks"] = 2

    # 1. Rowan contributes 1x oak_planks (+2 pts) + 30g construction wages (+2 pts paid directly to Darius!)
    r1 = client.post(
        "/api/v1/world/projects/proj-creek-bridge/contribute",
        json={"itemId": "oak_planks", "goldAmount": 30},
    )
    assert r1.status_code == 200
    body1 = r1.json()
    assert body1["pointsAdded"] == 4
    assert body1["project"]["progressPoints"] == 4
    assert "Rowan" in body1["project"]["contributors"]
    assert sim.player_avatar.gold + sum(v.gold for v in sim.villagers.values()) == total_gold_before

    # 2. Villagers organically contribute materials across paced 180m windows to finish the build -> Dedication Festival!
    sim.villagers["darius-carpenter"].inventory["oak_planks"] = 8
    sim.villagers["darius-carpenter"].emotion_valence = 30
    sim.villagers["bram-blacksmith"].inventory["iron_hinges"] = 8
    sim.villagers["bram-blacksmith"].emotion_valence = 30
    for step_idx in range(6):
        maybe_villager_contribute_to_project(
            projects=sim.projects,
            villagers=sim.villagers,
            relationships=sim.relationships,
            active_events=sim.active_events,
            bulletin_board=sim.bulletin_board,
            day=3 + (step_idx // 3),
            game_minute=540 + (step_idx % 3) * 200,
        )
    bridge = next(p for p in sim.projects if p.project_id == "proj-creek-bridge")
    assert bridge.status == "COMPLETED"
    assert bridge.progress_points == bridge.target_points
    assert any("Grand Opening" in e.title for e in sim.active_events)
    assert any("Landmark Completed" in b.title for b in sim.bulletin_board)
    assert sim.player_avatar.gold + sum(v.gold for v in sim.villagers.values()) == total_gold_before


def test_reputation_and_projects_injected_in_world_context_and_debunked_rumor_penalizes_credibility() -> None:
    _client, sim = _make_client()
    clara = sim.villagers["clara-baker"]
    sim.player_avatar.reputation = 82
    ctx = sim._build_world_context_locked(clara, counterpart_id="player")
    assert ctx.reputation_summary is not None
    assert "Trusted Pillar" in ctx.reputation_summary
    assert len(ctx.active_projects) == 2

    # Debunked rumor sourced from Rowan drops Rowan's credibility by -8!
    sim._apply_belief_update_locked(
        clara,
        BeliefUpdate(claim="Mei hid all the berries", source="player", confidence=0.8, verified=False, debunked=True),
        default_source="player",
        cur_day=2,
    )
    assert sim.player_avatar.reputation == 74
