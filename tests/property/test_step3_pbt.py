"""Step 3 Generative Property-Based Tests (Hypothesis): Sim clock/coords invariants & rate limits."""

from __future__ import annotations

from hypothesis import given, settings
from hypothesis import strategies as st

from agents.village_agent.agent import ModelRuntimeConfig, VillageCognitiveClient
from world_sim.engine import VillageSimulation
from world_sim.models import MAP_HEIGHT, MAP_WIDTH
from world_sim.repository import SqliteWorldRepository
from world_sim.security import SlidingWindowRateLimiter


@given(
    speeds=st.lists(st.sampled_from([0, 1, 2, 4]), min_size=1, max_size=25),
    ticks_per_step=st.integers(min_value=1, max_value=15),
)
@settings(max_examples=40, deadline=None)
def test_pbt_simulation_clock_monotonic_and_all_villagers_in_walkable_bounds(
    speeds: list[int],
    ticks_per_step: int,
) -> None:
    cog = VillageCognitiveClient(
        config=ModelRuntimeConfig("gemini-4-hydrogen", "global", "LOW", "test-proj", max_retries=0),
        generate_fn=lambda _c, _s, _u: "Hello neighbor!",
    )
    sim = VillageSimulation(repository=SqliteWorldRepository(":memory:"), cognitive_client=cog)

    prev_total = (sim.day - 1) * 1440 + sim.game_minute
    for spd in speeds:
        sim.set_speed(spd)
        sim.step_deterministic(ticks=ticks_per_step)
        cur_total = (sim.day - 1) * 1440 + sim.game_minute
        assert cur_total >= prev_total
        if spd == 0:
            assert cur_total == prev_total
        else:
            assert cur_total == prev_total + spd * ticks_per_step
        prev_total = cur_total

        for v in sim.villagers.values():
            assert 0 <= v.position.x < MAP_WIDTH
            assert 0 <= v.position.y < MAP_HEIGHT
            assert sim.vmap.walkable[v.position.y][v.position.x]


@given(
    limit=st.integers(min_value=1, max_value=15),
    attempts=st.integers(min_value=1, max_value=30),
)
@settings(max_examples=40)
def test_pbt_sliding_window_rate_limiter_never_exceeds_cap(limit: int, attempts: int) -> None:
    limiter = SlidingWindowRateLimiter(max_requests=limit, window_sec=60.0)
    allowed = sum(1 for _ in range(attempts) if limiter.check_and_record("user@example.com", now=100.0))
    assert allowed == min(limit, attempts)
