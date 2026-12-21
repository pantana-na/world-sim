"""v2.5 Property-Based Tests (Hypothesis): Balanced Emotion Equilibrium & Conflict-Relationship Coherence."""

from __future__ import annotations

from hypothesis import given, settings
from hypothesis import strategies as st

from world_sim.civic_dynamics import (
    NEGATIVE_MOODS,
    align_relationships_with_conflicts,
    compute_holistic_emotion,
    generate_dynamic_scenario_fallback,
)
from world_sim.living_world import canonical_pair, create_initial_relationships
from world_sim.roster import create_initial_villagers


@given(
    start_valence=st.integers(min_value=-100, max_value=100),
    hunger=st.integers(min_value=75, max_value=100),
    energy=st.integers(min_value=75, max_value=100),
    social=st.integers(min_value=70, max_value=100),
    inspiration=st.integers(min_value=70, max_value=100),
    weather=st.sampled_from(["SUNNY", "BREEZY"]),
)
@settings(max_examples=40, deadline=None)
def test_pbt_thriving_villager_never_stays_trapped_in_negative_spiral(
    start_valence: int,
    hunger: int,
    energy: int,
    social: int,
    inspiration: int,
    weather: str,
) -> None:
    """Property: A well-fed, rested, socially fulfilled villager in pleasant weather always converges
    toward non-negative emotional equilibrium within 10 updates regardless of starting valence."""
    villagers = {v.id: v for v in create_initial_villagers()}
    relationships = create_initial_relationships()
    v = villagers["elena-tailor"]
    v.needs.hunger = hunger
    v.needs.energy = energy
    v.needs.social = social
    v.needs.inspiration = inspiration
    v.gold = 140
    v.emotion_valence = start_valence

    for _ in range(10):
        mood, val, _drivers = compute_holistic_emotion(
            villager=v,
            conflicts=[],
            relationships=relationships,
            weather_condition=weather,
        )
        v.mood = mood
        v.emotion_valence = val

    assert -100 <= v.emotion_valence <= 100
    assert v.emotion_valence >= 10
    assert v.mood not in NEGATIVE_MOODS


@given(seed=st.integers(min_value=0, max_value=50))
@settings(max_examples=30, deadline=None)
def test_pbt_align_relationships_never_leaves_opposing_sides_as_friends(seed: int) -> None:
    """Property: After conflict-relationship alignment, no opposing pair in an active MAJOR conflict
    starts with Friend affinity (>= 35)."""
    villagers = {v.id: v for v in create_initial_villagers()}
    relationships = create_initial_relationships()
    conflicts, _ = generate_dynamic_scenario_fallback(villagers, seed=seed)
    align_relationships_with_conflicts(relationships, conflicts)

    edge_map = {(e.source_id, e.target_id): e for e in relationships}
    for c in conflicts:
        for a in c.side_a_ids:
            for b in c.side_b_ids:
                edge = edge_map[canonical_pair(a, b)]
                assert edge.affinity <= 20
                assert edge.label in {"Rival", "Stranger", "Acquaintance"}
