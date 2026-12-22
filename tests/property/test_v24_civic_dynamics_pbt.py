"""Generative Property-Based Tests (Hypothesis) for World-Sim v2.4 civic dynamics & emotion invariants."""

from __future__ import annotations

from hypothesis import given, settings
from hypothesis import strategies as st

from world_sim.civic_dynamics import (
    HOSTILE_AFFINITY_THRESHOLD,
    compute_holistic_emotion,
    evaluate_trade_relationship_policy,
    execute_conflict_lobbying_or_town_vote,
)
from world_sim.engine import VillageSimulation
from world_sim.living_world import adjust_relationship
from world_sim.repository import SqliteWorldRepository


@settings(max_examples=40, deadline=None)
@given(
    hunger=st.integers(min_value=0, max_value=18),
    energy=st.integers(min_value=0, max_value=100),
    valence_delta=st.integers(min_value=-40, max_value=40),
)
def test_pbt_starving_villager_never_gets_positive_mood(hunger: int, energy: int, valence_delta: int) -> None:
    sim = VillageSimulation(repository=SqliteWorldRepository(":memory:"))
    v = sim.villagers["tariq-farmer"]
    v.needs.hunger = hunger
    v.needs.energy = energy
    mood, valence, _ = compute_holistic_emotion(
        villager=v,
        conflicts=sim.conflicts,
        relationships=sim.relationships,
        recent_event_valence=valence_delta,
        llm_mood_hint="excited",
    )
    assert -100 <= valence <= 100
    assert mood == "hungry"


@settings(max_examples=35, deadline=None)
@given(
    affinity=st.integers(min_value=-100, max_value=100),
    base_price=st.integers(min_value=4, max_value=40),
    is_player=st.booleans(),
)
def test_pbt_hostile_embargo_and_positive_price_bounds(affinity: int, base_price: int, is_player: bool) -> None:
    sim = VillageSimulation(repository=SqliteWorldRepository(":memory:"))
    buyer = "player" if is_player else "tariq-farmer"
    seller = "bram-blacksmith"
    edge = sim._find_relationship_edge(buyer, seller)
    cur_aff = edge.affinity if edge else 15
    adjust_relationship(sim.relationships, buyer, seller, delta_affinity=affinity - cur_aff, delta_trust=0)

    allowed, adj_price, _ = evaluate_trade_relationship_policy(
        buyer_id=buyer,
        seller_id=seller,
        item_id="iron_hinges",
        base_unit_price=base_price,
        conflicts=sim.conflicts,
        relationships=sim.relationships,
        is_player_trade=is_player,
    )
    assert adj_price >= 2
    if affinity <= HOSTILE_AFFINITY_THRESHOLD:
        assert allowed is False


@settings(max_examples=25, deadline=None)
@given(
    tension=st.integers(min_value=20, max_value=100),
    aff_shift=st.integers(min_value=-40, max_value=40),
)
def test_pbt_town_meeting_vote_always_polls_all_six_villagers_and_resolves(tension: int, aff_shift: int) -> None:
    sim = VillageSimulation(repository=SqliteWorldRepository(":memory:"))
    c = sim.conflicts[0]
    c.tension = tension
    adjust_relationship(sim.relationships, "player", "clara-baker", delta_affinity=aff_shift, delta_trust=0)
    res = execute_conflict_lobbying_or_town_vote(
        conflict=c,
        stance="compromise",
        note="Town vote PBT",
        relationships=sim.relationships,
        villagers=sim.villagers,
        active_events=sim.active_events,
        day=3,
        game_minute=720,
    )
    assert sum(res["voteTallies"].values()) == len(sim.villagers)
    assert res["status"] in ("RESOLVED", "COMPROMISED")
    assert res["winningSide"] in ("side_a", "side_b", "compromise")
    assert c.is_open_conflict is False
