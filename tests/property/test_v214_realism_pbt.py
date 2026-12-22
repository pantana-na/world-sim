"""v2.14 Hypothesis Property-Based Tests: Gold conservation under upkeep/shocks & energy-valence clamp."""

from __future__ import annotations

from hypothesis import given, settings
from hypothesis import strategies as st

from world_sim.civic_dynamics import compute_holistic_emotion
from world_sim.market_and_conflicts import apply_daily_upkeep_and_shocks
from world_sim.models import ActivityType, WeatherType
from world_sim.roster import create_initial_villagers


@given(
    golds=st.lists(st.integers(min_value=0, max_value=300), min_size=10, max_size=10),
    weather=st.sampled_from(list(WeatherType)),
    day=st.integers(min_value=1, max_value=200),
)
@settings(max_examples=80)
def test_pbt_daily_upkeep_and_storm_shocks_strictly_conserve_gold(
    golds: list[int], weather: WeatherType, day: int
) -> None:
    vs = {v.id: v for v in create_initial_villagers()}
    for v, g in zip(vs.values(), golds, strict=True):
        v.gold = g
    before = sum(v.gold for v in vs.values())
    apply_daily_upkeep_and_shocks(villagers=vs, weather_condition=weather, day=day, bulletin_board=[])
    assert sum(v.gold for v in vs.values()) == before
    assert all(v.gold >= 0 for v in vs.values())


@given(
    energy=st.integers(min_value=0, max_value=20),
    hunger=st.integers(min_value=25, max_value=100),
    gold=st.integers(min_value=0, max_value=300),
    prev_val=st.integers(min_value=-100, max_value=100),
)
@settings(max_examples=80)
def test_pbt_exhausted_awake_villager_never_has_positive_valence(
    energy: int, hunger: int, gold: int, prev_val: int
) -> None:
    v = create_initial_villagers()[0]
    v.activity = ActivityType.WORKING
    v.needs.energy = energy
    v.needs.hunger = hunger
    v.gold = gold
    v.emotion_valence = prev_val
    mood, val, _ = compute_holistic_emotion(villager=v, conflicts=[], relationships=[])
    assert mood == "exhausted"
    assert val <= -12
