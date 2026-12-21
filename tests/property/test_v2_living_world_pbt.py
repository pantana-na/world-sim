"""v2.0 Generative Property-Based Tests (Hypothesis): Living Willowbrook & Agent API invariants."""

from __future__ import annotations

from hypothesis import given, settings
from hypothesis import strategies as st

from world_sim.living_world import (
    adjust_relationship,
    apply_weather_shelter,
    maybe_apply_need_detour,
    tick_villager_needs,
)
from world_sim.models import ActivityType, RelationshipEdge, WeatherState, WeatherType
from world_sim.roster import create_initial_villagers


@settings(max_examples=40)
@given(
    energy=st.integers(min_value=0, max_value=100),
    hunger=st.integers(min_value=0, max_value=100),
    social=st.integers(min_value=0, max_value=100),
    inspiration=st.integers(min_value=0, max_value=100),
    activity=st.sampled_from(list(ActivityType)),
    delta=st.integers(min_value=1, max_value=60),
)
def test_pbt_villager_needs_always_clamped_0_100(
    energy: int,
    hunger: int,
    social: int,
    inspiration: int,
    activity: ActivityType,
    delta: int,
) -> None:
    v = create_initial_villagers()[0]
    v.needs.energy = energy
    v.needs.hunger = hunger
    v.needs.social = social
    v.needs.inspiration = inspiration
    v.activity = activity

    tick_villager_needs(v, delta)
    assert 0 <= v.needs.energy <= 100
    assert 0 <= v.needs.hunger <= 100
    assert 0 <= v.needs.social <= 100
    assert 0 <= v.needs.inspiration <= 100


@settings(max_examples=40)
@given(
    deltas=st.lists(
        st.tuples(st.integers(min_value=-50, max_value=50), st.integers(min_value=-30, max_value=30)),
        min_size=1,
        max_size=15,
    )
)
def test_pbt_relationship_affinity_trust_and_symmetry_invariant(
    deltas: list[tuple[int, int]],
) -> None:
    edges: list[RelationshipEdge] = []
    for i, (da, dt) in enumerate(deltas):
        a, b = ("clara-baker", "bram-blacksmith") if i % 2 == 0 else ("bram-blacksmith", "clara-baker")
        edge = adjust_relationship(edges, a, b, delta_affinity=da, delta_trust=dt)
        assert -100 <= edge.affinity <= 100
        assert 0 <= edge.trust <= 100
        assert edge.label in {"Rival", "Stranger", "Acquaintance", "Friend", "Close Friend"}
    assert len(edges) == 1
    assert edges[0].interactions == len(deltas)


@settings(max_examples=40)
@given(
    cur_min=st.integers(min_value=360, max_value=1350),
    weather_cond=st.sampled_from(list(WeatherType)),
    hunger=st.integers(min_value=0, max_value=100),
    energy=st.integers(min_value=0, max_value=100),
)
def test_pbt_combined_weather_and_needs_preserve_contiguous_1440_schedule(
    cur_min: int,
    weather_cond: WeatherType,
    hunger: int,
    energy: int,
) -> None:
    v = create_initial_villagers()[0]
    v.needs.hunger = hunger
    v.needs.energy = energy
    weather = WeatherState(condition=weather_cond)

    apply_weather_shelter(v, weather, cur_min)
    maybe_apply_need_detour(v, cur_min)

    sched = v.schedule
    assert sched[0].start_minute == 0
    assert sched[-1].end_minute == 1440
    for i in range(len(sched)):
        assert sched[i].end_minute > sched[i].start_minute
        if i > 0:
            assert sched[i].start_minute == sched[i - 1].end_minute
