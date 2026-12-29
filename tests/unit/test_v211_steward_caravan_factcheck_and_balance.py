"""v2.11 Unit Tests: Day 5 Village Steward Election & Endorsement API, Traveling Merchant Caravan,
Public Rumor Fact-Check Board, Split Project Wages, Calibrated Mastery Curve & Balanced Moods."""

from __future__ import annotations

from fastapi.testclient import TestClient

from agents.village_agent.agent import ModelRuntimeConfig, VillageCognitiveClient
from world_sim.app import create_app
from world_sim.civic_dynamics import compute_holistic_emotion, run_village_steward_election
from world_sim.engine import VillageSimulation
from world_sim.market_and_conflicts import (
    award_craft_xp,
    contribute_to_project,
    maybe_spawn_traveling_caravan,
)
from world_sim.models import BeliefUpdate
from world_sim.repository import SqliteWorldRepository


def _make_client() -> tuple[TestClient, VillageSimulation]:
    cog = VillageCognitiveClient(
        config=ModelRuntimeConfig("gemini-4-hydrogen", "global", "LOW", "test-proj", max_retries=0),
        generate_fn=lambda _c, _s, _u: "May our Village Steward serve Willowbrook wisely, Rowan!",
    )
    sim = VillageSimulation(repository=SqliteWorldRepository(":memory:"), cognitive_client=cog)
    app = create_app(simulation=sim, enable_background_loop=False)
    return TestClient(app), sim


def test_steward_endorse_api_and_day5_election_with_prompt_grounding(monkeypatch) -> None:
    monkeypatch.setenv("ENV", "local")
    monkeypatch.delenv("K_SERVICE", raising=False)
    client, sim = _make_client()

    # 1. Rowan endorses Priya before Day 5
    r = client.post("/api/v1/world/steward/endorse", json={"candidateId": "priya-potter"})
    assert r.status_code == 200
    assert r.json()["endorsedCandidateId"] == "priya-potter"

    # 2. Run Day 5 Steward Election -> elects winner, posts proclamation & spawns inauguration event
    term = run_village_steward_election(
        villagers=sim.villagers,
        relationships=sim.relationships,
        alliances=sim.alliances,
        active_events=sim.active_events,
        bulletin_board=sim.bulletin_board,
        day=5,
        game_minute=720,
        endorsed_candidate_id=sim._endorsed_steward_id,
    )
    sim.steward = term
    assert sum(term.vote_tallies.values()) == len(sim.villagers)
    assert any("Steward Inauguration" in e.title for e in sim.active_events)
    assert any("Elected Village Steward" in b.title for b in sim.bulletin_board)

    # 3. Steward policy grounded in Gemini 4 WorldContextBrief & post-election endorse returns 400
    ctx = sim._build_world_context_locked(sim.villagers["clara-baker"], counterpart_id="player")
    assert ctx.steward_summary is not None and term.steward_name in ctx.steward_summary
    r_after = client.post("/api/v1/world/steward/endorse", json={"candidateId": "clara-baker"})
    assert r_after.status_code == 400


def test_split_project_wages_conserve_gold_and_prevent_lead_builder_sink() -> None:
    _client, sim = _make_client()
    sim.villagers["owen-librarian"].gold = 25  # Lowest-gold helper
    total_before = sim.player_avatar.gold + sum(v.gold for v in sim.villagers.values())
    darius_before = sim.villagers["darius-carpenter"].gold
    owen_before = sim.villagers["owen-librarian"].gold

    new_p_gold, info = contribute_to_project(
        project=sim.projects[0],
        contributor_id="player",
        contributor_gold=sim.player_avatar.gold,
        contributor_inv=sim.player_avatar.inventory,
        villagers=sim.villagers,
        relationships=sim.relationships,
        active_events=sim.active_events,
        bulletin_board=sim.bulletin_board,
        day=2,
        game_minute=600,
        gold_amount=15,
    )
    sim.player_avatar.gold = new_p_gold
    assert sim.player_avatar.gold + sum(v.gold for v in sim.villagers.values()) == total_before
    assert sim.villagers["darius-carpenter"].gold == darius_before + 8
    assert sim.villagers["owen-librarian"].gold == owen_before + 7
    assert "Owen" in str(info["summary"])


def test_traveling_caravan_factcheck_board_mastery_curve_and_centered_moods() -> None:
    _client, sim = _make_client()

    # 1. Day 4 Traveling Merchant Caravan spawns once & lifts demand on its rotating boom items (v2.29)
    before_demands = {iid: entry.recent_demand for iid, entry in sim.market.prices.items()}
    evt = maybe_spawn_traveling_caravan(
        market=sim.market,
        active_events=sim.active_events,
        bulletin_board=sim.bulletin_board,
        day=4,
        game_minute=720,
    )
    assert evt is not None and "Caravan" in evt.title
    assert len(sim.market.caravan_boom_items) == 2
    assert all(sim.market.prices[iid].recent_demand >= before_demands[iid] + 2 for iid in sim.market.caravan_boom_items)
    assert (
        maybe_spawn_traveling_caravan(
            market=sim.market,
            active_events=sim.active_events,
            bulletin_board=sim.bulletin_board,
            day=4,
            game_minute=780,
        )
        is None
    )

    # 2. Debunked rumor posts bounded public Fact-Check Notice (<= 1/day)
    clara = sim.villagers["clara-baker"]
    sim._apply_belief_update_locked(
        clara,
        BeliefUpdate(claim="Owen burned the library ledger", source="player", confidence=0.8, verified=False, debunked=True),
        default_source="player",
        cur_day=3,
    )
    assert sum(1 for b in sim.bulletin_board if b.post_id.startswith("post-factcheck-")) == 1

    # 3. Calibrated v2.12 mastery curve (JOURNEYMAN>=8, MASTER>=20, GRANDMASTER>=40)
    clara.craft_xp = 0
    assert award_craft_xp(clara, 7) == "APPRENTICE"
    assert award_craft_xp(clara, 1) == "JOURNEYMAN"
    assert award_craft_xp(clara, 12) == "MASTER"
    assert award_craft_xp(clara, 20) == "GRANDMASTER"

    # 4. Centered emotion baseline keeps peaceful steady villagers in content/hopeful (not proud!)
    clara.emotion_valence = 15
    mood, val, _ = compute_holistic_emotion(
        villager=clara,
        conflicts=[],
        relationships=[],
        weather_condition="SUNNY",
    )
    assert mood in ("content", "hopeful", "thoughtful")
    assert val < 58
