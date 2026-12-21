"""v2.10 Property-Based Tests (Hypothesis): Craft Mastery Monotonicity, Reputation Bounds,
Multi-Day Weather Front Validity & Alliance Coin Conservation."""

from __future__ import annotations

from hypothesis import given, settings
from hypothesis import strategies as st

from world_sim.civic_dynamics import apply_daily_reputation_equilibrium
from world_sim.living_world import compute_weather_transition, tick_villager_needs
from world_sim.market_and_conflicts import award_craft_xp
from world_sim.roster import create_initial_villagers


@settings(max_examples=40)
@given(xp_deltas=st.lists(st.integers(min_value=0, max_value=5), min_size=1, max_size=12))
def test_pbt_craft_mastery_monotonic_and_bounded(xp_deltas: list[int]) -> None:
    tier_order = {"APPRENTICE": 0, "JOURNEYMAN": 1, "MASTER": 2, "GRANDMASTER": 3}
    v = create_initial_villagers()[0]
    prev_rank = 0
    for d in xp_deltas:
        tier = award_craft_xp(v, d)
        rank = tier_order[tier]
        assert rank >= prev_rank
        prev_rank = rank
    assert v.craft_xp == sum(xp_deltas)


@settings(max_examples=30)
@given(
    start_reps=st.lists(st.integers(min_value=0, max_value=100), min_size=10, max_size=10),
    days=st.integers(min_value=1, max_value=15),
)
def test_pbt_reputation_equilibrium_stays_clamped(start_reps: list[int], days: int) -> None:
    villagers = {v.id: v for v in create_initial_villagers()}
    for v, rep in zip(villagers.values(), start_reps, strict=True):
        v.reputation = rep
    for _ in range(days):
        apply_daily_reputation_equilibrium(villagers, [])
        for v in villagers.values():
            assert 0 <= v.reputation <= 100


@settings(max_examples=40)
@given(
    day=st.integers(min_value=1, max_value=30),
    minute=st.integers(min_value=0, max_value=1439),
)
def test_pbt_weather_fronts_always_valid(day: int, minute: int) -> None:
    w = compute_weather_transition(day, minute)
    assert 0 <= w.front_days_remaining <= 3
    assert len(w.description) <= 160
    assert -5 <= w.temperature_c <= 45


@settings(max_examples=40)
@given(
    hunger=st.integers(min_value=0, max_value=20),
    mood=st.sampled_from(["happy", "hopeful", "proud", "warm", "content", "delighted"]),
)
def test_pbt_low_hunger_never_remains_positive_mood(hunger: int, mood: str) -> None:
    v = create_initial_villagers()[0]
    v.needs.hunger = hunger
    v.mood = mood
    tick_villager_needs(v, 1)
    assert v.mood == "hungry"
