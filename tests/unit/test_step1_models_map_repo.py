"""Step 1 Deterministic Unit Tests: Domain models, 32x24 map, A* pathfinding, roster & SQLite repository."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from world_sim.models import (
    MAP_HEIGHT,
    MAP_WIDTH,
    DialogueTurn,
    MemoryEntry,
    PlayerChatRequest,
    ScheduleBlock,
    TileCoord,
    WorldSnapshot,
    ZoneId,
)
from world_sim.repository import SqliteWorldRepository
from world_sim.roster import active_schedule_block, create_initial_villagers
from world_sim.village_map import ZONES, astar_path, build_village_map, find_zone_for_coord


def test_map_dimensions_and_all_8_zones_mutually_reachable() -> None:
    vmap = build_village_map()
    assert vmap.width == MAP_WIDTH == 40
    assert vmap.height == MAP_HEIGHT == 30
    assert len(vmap.zones) == 12

    for src in ZONES:
        assert vmap.walkable[src.door.y][src.door.x], f"Door not walkable for {src.id}"
        assert vmap.walkable[src.focal_point.y][src.focal_point.x], f"Focal point not walkable for {src.id}"
        for dst in ZONES:
            path = astar_path(src.focal_point, dst.focal_point, vmap.walkable)
            assert path, f"No path from {src.id} to {dst.id}"
            assert path[0] == src.focal_point
            assert path[-1] == dst.focal_point
            for step in path:
                assert vmap.walkable[step.y][step.x]


def test_astar_returns_empty_when_goal_blocked() -> None:
    vmap = build_village_map()
    blocked = TileCoord(x=0, y=0)  # border tree
    assert not vmap.walkable[blocked.y][blocked.x]
    assert astar_path(TileCoord(x=15, y=12), blocked, vmap.walkable) == []


def test_initial_6_villagers_valid_positions_and_24h_schedule_coverage() -> None:
    vmap = build_village_map()
    villagers = create_initial_villagers()
    assert len(villagers) == 10
    ids = {v.id for v in villagers}
    assert len(ids) == 10

    for v in villagers:
        assert vmap.walkable[v.position.y][v.position.x], f"{v.id} spawned on blocked tile"
        assert find_zone_for_coord(v.position) == v.current_zone
        # Verify full 0..1440 contiguous coverage without overlap
        cursor = 0
        for block in v.schedule:
            assert block.start_minute == cursor, f"{v.id} schedule gap at {cursor}"
            cursor = block.end_minute
        assert cursor == 1440, f"{v.id} schedule ended at {cursor}"
        assert active_schedule_block(v, 360) is not None


def test_model_validation_rejects_invalid_inputs() -> None:
    with pytest.raises(ValidationError):
        TileCoord(x=40, y=0)
    with pytest.raises(ValidationError):
        ScheduleBlock(
            startMinute=500,
            endMinute=500,
            zoneId=ZoneId.PARK,
            activity="IDLE",
            description="zero duration",
        )
    with pytest.raises(ValidationError):
        PlayerChatRequest(message="   ")
    with pytest.raises(ValidationError):
        PlayerChatRequest(message="x" * 401)


def test_sqlite_repository_snapshot_dialogue_and_memories_roundtrip() -> None:
    repo = SqliteWorldRepository(":memory:")
    ok, label = repo.health_check()
    assert ok and "sqlite" in label

    snap = WorldSnapshot(villagers=create_initial_villagers())
    repo.save_snapshot(snap)
    loaded = repo.load_snapshot(snap.world_id)
    assert loaded is not None
    assert loaded.day == snap.day
    assert len(loaded.villagers) == 10

    turn = DialogueTurn(
        turnId="t-1",
        conversationId="conv-1",
        speakerId="clara-baker",
        speakerName="Clara",
        listenerId="tariq-farmer",
        text="Good morning Tariq! Fresh wheat today?",
        gameMinute=400,
    )
    repo.append_dialogue(snap.world_id, turn)
    repo.append_dialogue(snap.world_id, turn)  # idempotent duplicate ignored
    recent = repo.list_recent_dialogue(snap.world_id, limit=10)
    assert len(recent) == 1
    assert recent[0].text == turn.text

    mem = MemoryEntry(
        memoryId="m-1",
        villagerId="clara-baker",
        kind="CONVERSATION",
        summary="Chatted with Tariq about fresh wheat delivery.",
        importance=6,
        gameDay=1,
        gameMinute=405,
    )
    repo.append_memory(snap.world_id, mem)
    memories = repo.list_memories(snap.world_id, "clara-baker", limit=5)
    assert len(memories) == 1
    assert memories[0].summary == mem.summary

    repo.clear_world(snap.world_id)
    assert repo.load_snapshot(snap.world_id) is None
    assert repo.list_recent_dialogue(snap.world_id) == []
    assert repo.list_memories(snap.world_id, "clara-baker") == []
