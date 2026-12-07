"""Step 1 Generative Property-Based Tests (Hypothesis): A* grid invariants & WorldSnapshot round-trip."""

from __future__ import annotations

from hypothesis import given, settings
from hypothesis import strategies as st

from world_sim.models import CognitiveStatus, WorldSnapshot
from world_sim.roster import create_initial_villagers
from world_sim.village_map import all_walkable_coords, astar_path, build_village_map

_VMAP = build_village_map()
_WALKABLE_TILES = all_walkable_coords(_VMAP.walkable)


@given(
    start=st.sampled_from(_WALKABLE_TILES),
    goal=st.sampled_from(_WALKABLE_TILES),
)
@settings(max_examples=80, deadline=None)
def test_pbt_astar_contiguous_walkable_path_between_any_walkable_tiles(start, goal) -> None:
    path = astar_path(start, goal, _VMAP.walkable)
    assert len(path) >= 1
    assert path[0] == start
    assert path[-1] == goal
    for tile in path:
        assert _VMAP.walkable[tile.y][tile.x]
    for prev, curr in zip(path, path[1:], strict=False):
        manhattan = abs(prev.x - curr.x) + abs(prev.y - curr.y)
        assert manhattan == 1, f"Non-adjacent A* step: {prev} -> {curr}"


@given(
    day=st.integers(min_value=1, max_value=3650),
    game_minute=st.integers(min_value=0, max_value=1439),
    speed=st.sampled_from([0, 1, 2, 4]),
    status=st.sampled_from([CognitiveStatus.ONLINE, CognitiveStatus.DEGRADED]),
)
@settings(max_examples=50)
def test_pbt_world_snapshot_json_roundtrip(day, game_minute, speed, status) -> None:
    snap = WorldSnapshot(
        day=day,
        gameMinute=game_minute,
        speed=speed,
        cognitiveStatus=status,
        villagers=create_initial_villagers(),
    )
    raw = snap.model_dump_json(by_alias=True)
    rehydrated = WorldSnapshot.model_validate_json(raw)
    assert rehydrated == snap
