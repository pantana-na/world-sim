"""Deterministic Village Simulation Engine decoupled from async Gemini 4 Hydrogen cognition."""

from __future__ import annotations

import asyncio
import logging
import uuid
from collections import deque
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any

from agents.village_agent.agent import CognitiveDegradedError, VillageCognitiveClient
from agents.village_agent.guardrails import GuardrailBlockedError, inspect_for_memory_poisoning
from world_sim.models import (
    ActivityType,
    CognitiveStatus,
    DialogueTurn,
    MemoryEntry,
    PlayerChatResponse,
    ScheduleBlock,
    ScheduleMutation,
    TileCoord,
    VillagerState,
    WorldSnapshot,
    ZoneId,
)
from world_sim.repository import SqliteWorldRepository, WorldRepository
from world_sim.roster import active_schedule_block, create_initial_villagers
from world_sim.schedule_planner import (
    apply_same_day_schedule_mutation,
    consolidate_core_memories,
    normalize_daily_schedule,
    select_weighted_memories,
)
from world_sim.text_utils import format_conversation_memory
from world_sim.village_map import TILE_DOOR, ZONE_BY_ID, astar_path, build_village_map, find_zone_for_coord

logger = logging.getLogger("world_sim.engine")

NPC_CONVERSATION_COOLDOWN_MINS = 120
MAX_CONCURRENT_CONVERSATIONS = 2
NPC_CONVERSATION_TURNS = 2
MAX_CACHED_DIALOGUE = 40
MAX_CACHED_MEMORIES_PER_VILLAGER = 40
REPO_IO_TIMEOUT_SEC = 5.0
RESET_IO_TIMEOUT_SEC = 25.0


class VillageSimulation:
    """Manages deterministic 2D village clock, movement, schedules, proximity & async dialogue."""

    def __init__(
        self,
        repository: WorldRepository | None = None,
        cognitive_client: VillageCognitiveClient | None = None,
        world_id: str = "willowbrook-v1",
    ) -> None:
        self.world_id = world_id
        self.repo: WorldRepository = repository or SqliteWorldRepository(":memory:")
        self.cognitive = cognitive_client or VillageCognitiveClient()
        self.vmap = build_village_map()

        self._lock = asyncio.Lock()
        self._world_epoch = 0
        self._active_tasks: set[asyncio.Task[Any]] = set()
        self._bubble_ttl: dict[str, int] = {}
        self._subtick_counter = 0
        self._recent_dialogue: deque[DialogueTurn] = deque(maxlen=MAX_CACHED_DIALOGUE)
        self._dirty_snapshot = False
        self._baseline_schedules: dict[str, list[ScheduleBlock]] = {
            v.id: [b.model_copy(deep=True) for b in v.schedule] for v in create_initial_villagers()
        }
        self._villager_active_day: dict[str, int] = {}
        self._memory_cache: dict[str, list[MemoryEntry]] = {}
        self._pending_replan_day: int | None = None
        self.on_snapshot_updated: Callable[[WorldSnapshot], Awaitable[None]] | None = None

        loaded = self.repo.load_snapshot(self.world_id)
        if loaded is not None:
            self.day = loaded.day
            self.game_minute = loaded.game_minute
            self.speed: int = loaded.speed
            self.villagers: dict[str, VillagerState] = {v.id: v for v in loaded.villagers}
            # Startup cleanup: clear transient conversation locks/bubbles interrupted by revision restart
            for v in self.villagers.values():
                was_chatting = v.active_conversation_id is not None
                v.active_conversation_id = None
                v.speech_bubble = None
                if was_chatting and v.activity == ActivityType.SOCIALIZING:
                    blk = active_schedule_block(v, self.game_minute)
                    v.activity = blk.activity
                    v.activity_label = blk.description
                if v.last_active_day > 0:
                    self._villager_active_day[v.id] = v.last_active_day
            for turn in self.repo.list_recent_dialogue(self.world_id, limit=MAX_CACHED_DIALOGUE):
                self._recent_dialogue.append(turn)
        else:
            self.day = 1
            self.game_minute = 360  # 06:00 AM
            self.speed = 1
            self.villagers = {v.id: v for v in create_initial_villagers()}
            self.repo.save_snapshot(self.get_snapshot())
        self._last_planned_day = self.day

    def _total_minutes(self) -> int:
        return (self.day - 1) * 1440 + self.game_minute

    def get_snapshot(self) -> WorldSnapshot:
        """Return in-memory WorldSnapshot without blocking on synchronous database I/O."""
        cog_status = self.cognitive.cognitive_status
        return WorldSnapshot(
            worldId=self.world_id,
            day=self.day,
            gameMinute=self.game_minute,
            speed=self.speed,  # type: ignore[arg-type]
            cognitiveStatus=cog_status,
            cognitiveStatusDetail=self.cognitive.last_error if cog_status == CognitiveStatus.DEGRADED else None,
            villagers=list(self.villagers.values()),
            recentDialogue=list(self._recent_dialogue),
        )

    async def _repo_call(self, fn: Any, *args: Any, timeout: float = REPO_IO_TIMEOUT_SEC, **kwargs: Any) -> Any:
        return await asyncio.wait_for(asyncio.to_thread(fn, *args, **kwargs), timeout=timeout)

    async def list_memories_cached(self, villager_id: str, limit: int = 10) -> list[MemoryEntry]:
        """Write-through per-villager memory cache: serves warm reads from RAM, populates on miss (WAF-04)."""
        safe_limit = max(1, min(limit, MAX_CACHED_MEMORIES_PER_VILLAGER))
        async with self._lock:
            cached = self._memory_cache.get(villager_id)
            if cached is not None:
                return list(cached[:safe_limit])
            epoch = self._world_epoch

        fetched = await self._repo_call(
            self.repo.list_memories,
            self.world_id,
            villager_id,
            max(safe_limit, 30),
        )
        async with self._lock:
            if self._world_epoch == epoch:
                self._memory_cache[villager_id] = list(fetched[:MAX_CACHED_MEMORIES_PER_VILLAGER])
        return list(fetched[:safe_limit])

    async def append_memory_cached(self, memory: MemoryEntry) -> None:
        """Write-through memory persist: writes to repository and updates warm in-memory cache."""
        await self._repo_call(self.repo.append_memory, self.world_id, memory)
        async with self._lock:
            bucket = self._memory_cache.get(memory.villager_id)
            if bucket is not None:
                deduped = [m for m in bucket if m.memory_id != memory.memory_id]
                self._memory_cache[memory.villager_id] = [memory, *deduped][:MAX_CACHED_MEMORIES_PER_VILLAGER]

    async def flush_on_shutdown(self) -> None:
        """Graceful SIGTERM flush: cancel transient tasks, clear mid-chat locks & persist latest snapshot."""
        async with self._lock:
            tasks = list(self._active_tasks)
            self._active_tasks.clear()
            for task in tasks:
                task.cancel()
            for v in self.villagers.values():
                v.active_conversation_id = None
                v.speech_bubble = None
            snap = self.get_snapshot()
        try:
            await self._repo_call(self.repo.save_snapshot, snap, timeout=REPO_IO_TIMEOUT_SEC)
        except Exception:
            logger.warning("Graceful shutdown snapshot flush failed; continuing container exit")

    async def _notify_snapshot(self, snap: WorldSnapshot) -> None:
        if self.on_snapshot_updated is not None:
            try:
                await self.on_snapshot_updated(snap)
            except Exception:
                logger.warning("Failed to broadcast async snapshot update")

    @staticmethod
    def _format_hhmm(minute: int) -> str:
        clamped = max(0, min(1440, minute))
        if clamped == 1440:
            return "24:00"
        return f"{clamped // 60:02d}:{clamped % 60:02d}"

    def _apply_villager_reaction_locked(
        self,
        villager: VillagerState,
        mood: str | None,
        mutation: ScheduleMutation | None,
        cur_min: int,
    ) -> tuple[bool, str | None]:
        """Apply validated mood shift & same-day schedule splice under self._lock; clear stale path."""
        if mood:
            villager.mood = mood
        if mutation is None:
            return False, None

        prev_zone = active_schedule_block(villager, cur_min).zone_id
        updated_sched, applied = apply_same_day_schedule_mutation(villager.schedule, mutation, cur_min)
        if not applied:
            return False, None

        villager.schedule = updated_sched
        new_active = active_schedule_block(villager, cur_min)
        if new_active.zone_id != prev_zone or villager.current_zone != new_active.zone_id:
            villager.path = []
            if villager.current_zone == new_active.zone_id:
                villager.activity = new_active.activity
                villager.activity_label = new_active.description

        start_eff = max(cur_min, mutation.start_minute)
        end_eff = min(1440, mutation.end_minute, start_eff + 240)
        zone_name = ZONE_BY_ID[mutation.zone_id].name
        summary = f"{zone_name} ({self._format_hhmm(start_eff)}–{self._format_hhmm(end_eff)}): {mutation.reason}"
        return True, summary

    def set_speed(self, speed: int) -> WorldSnapshot:
        if speed not in (0, 1, 2, 4):
            raise ValueError("speed must be one of 0, 1, 2, 4")
        self.speed = speed
        snap = self.get_snapshot()
        self.repo.save_snapshot(snap)
        return snap

    async def set_speed_async(self, speed: int) -> WorldSnapshot:
        if speed not in (0, 1, 2, 4):
            raise ValueError("speed must be one of 0, 1, 2, 4")
        async with self._lock:
            self.speed = speed
            snap = self.get_snapshot()
        await self._repo_call(self.repo.save_snapshot, snap)
        return snap

    def reset_world(self) -> WorldSnapshot:
        self._world_epoch += 1
        for task in list(self._active_tasks):
            task.cancel()
        self._active_tasks.clear()
        self._bubble_ttl.clear()
        self._recent_dialogue.clear()
        self._villager_active_day.clear()
        self._memory_cache.clear()
        self._pending_replan_day = None
        self.repo.clear_world(self.world_id)
        self.day = 1
        self.game_minute = 360
        self.speed = 1
        self._last_planned_day = 1
        self.villagers = {v.id: v for v in create_initial_villagers()}
        snap = self.get_snapshot()
        self.repo.save_snapshot(snap)
        return snap

    async def reset_world_async(self) -> WorldSnapshot:
        async with self._lock:
            self._world_epoch += 1
            tasks = list(self._active_tasks)
            self._active_tasks.clear()
            for task in tasks:
                task.cancel()
            self._bubble_ttl.clear()
            self._recent_dialogue.clear()
            self._villager_active_day.clear()
            self._memory_cache.clear()
            self._pending_replan_day = None
            self.day = 1
            self.game_minute = 360
            self.speed = 1
            self._last_planned_day = 1
            self.villagers = {v.id: v for v in create_initial_villagers()}
            snap = self.get_snapshot()
        await self._repo_call(self.repo.clear_world, self.world_id, timeout=RESET_IO_TIMEOUT_SEC)
        await self._repo_call(self.repo.save_snapshot, snap, timeout=RESET_IO_TIMEOUT_SEC)
        return snap

    def _pick_zone_target_tile(self, zone_id: ZoneId, villager_index: int) -> TileCoord:
        zone = ZONE_BY_ID[zone_id]
        base = zone.focal_point
        offsets = [(0, 0), (1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (-1, 1)]
        ground = self.vmap.layers["ground"]
        roofs = self.vmap.layers["roofs"]
        for step in range(len(offsets)):
            dx, dy = offsets[(villager_index + step) % len(offsets)]
            cx = max(1, min(self.vmap.width - 2, base.x + dx))
            cy = max(1, min(self.vmap.height - 2, base.y + dy))
            if (
                self.vmap.walkable[cy][cx]
                and roofs[cy][cx] == -1
                and ground[cy][cx] != TILE_DOOR
                and find_zone_for_coord(TileCoord(x=cx, y=cy)) == zone_id
            ):
                return TileCoord(x=cx, y=cy)
        return base

    def step_deterministic(self, ticks: int = 1, persist: bool = True) -> list[tuple[str, str]]:
        """Advance clock, schedules, and tile movement synchronously; return proximity pairs."""
        proximity_pairs: list[tuple[str, str]] = []
        if self.speed == 0 or ticks <= 0:
            return proximity_pairs

        for _ in range(ticks):
            self._subtick_counter += 1
            prev_day = self.day
            new_min = self.game_minute + self.speed
            if new_min >= 1440:
                self.day += new_min // 1440
                self.game_minute = new_min % 1440
                if self.day > prev_day:
                    self._pending_replan_day = self.day
            else:
                self.game_minute = new_min

            for vid in list(self._bubble_ttl):
                self._bubble_ttl[vid] -= 1
                if self._bubble_ttl[vid] <= 0:
                    del self._bubble_ttl[vid]
                    if vid in self.villagers:
                        self.villagers[vid].speech_bubble = None

            for idx, villager in enumerate(self.villagers.values()):
                if villager.active_conversation_id is not None:
                    continue

                block = active_schedule_block(villager, self.game_minute)
                # Recompute route cleanly if schedule target zone changed mid-walk
                if villager.path and find_zone_for_coord(villager.path[-1]) != block.zone_id:
                    villager.path = []

                if villager.path:
                    next_tile = villager.path.pop(0)
                    villager.position = next_tile
                    villager.current_zone = find_zone_for_coord(next_tile)
                    villager.activity = ActivityType.WALKING
                    villager.activity_label = f"Walking to {ZONE_BY_ID[block.zone_id].name}"
                elif villager.current_zone != block.zone_id:
                    target = self._pick_zone_target_tile(block.zone_id, idx)
                    route = astar_path(villager.position, target, self.vmap.walkable)
                    if len(route) > 1:
                        villager.path = route[1:]
                        villager.activity = ActivityType.WALKING
                        villager.activity_label = f"Heading to {ZONE_BY_ID[block.zone_id].name}"
                    else:
                        villager.current_zone = block.zone_id
                        villager.activity = block.activity
                        villager.activity_label = block.description
                else:
                    villager.activity = block.activity
                    villager.activity_label = block.description

            now_total = self._total_minutes()
            active_convs = {
                v.active_conversation_id for v in self.villagers.values() if v.active_conversation_id
            }
            if len(active_convs) < MAX_CONCURRENT_CONVERSATIONS and self.cognitive.cognitive_status == CognitiveStatus.ONLINE:
                vlist = list(self.villagers.values())
                for i in range(len(vlist)):
                    a = vlist[i]
                    if a.active_conversation_id or a.activity == ActivityType.SLEEPING:
                        continue
                    if (now_total - a.last_conversation_minute) < NPC_CONVERSATION_COOLDOWN_MINS:
                        continue
                    for j in range(i + 1, len(vlist)):
                        b = vlist[j]
                        if b.active_conversation_id or b.activity == ActivityType.SLEEPING:
                            continue
                        if (now_total - b.last_conversation_minute) < NPC_CONVERSATION_COOLDOWN_MINS:
                            continue
                        dist = abs(a.position.x - b.position.x) + abs(a.position.y - b.position.y)
                        if dist <= 3:
                            proximity_pairs.append((a.id, b.id))
                            a.last_conversation_minute = now_total
                            b.last_conversation_minute = now_total
                            break
                    if len(active_convs) + len(proximity_pairs) >= MAX_CONCURRENT_CONVERSATIONS:
                        break

        if self._subtick_counter % 30 == 0:
            if persist:
                self.repo.save_snapshot(self.get_snapshot())
            else:
                self._dirty_snapshot = True

        return proximity_pairs

    async def step_async(self, ticks: int = 1) -> tuple[list[tuple[str, str]], WorldSnapshot]:
        """Thread/task-safe async simulation tick that offloads snapshot writes & midnight re-planning."""
        replan_day: int | None = None
        async with self._lock:
            pairs = self.step_deterministic(ticks=ticks, persist=False)
            snap = self.get_snapshot()
            should_persist = self._dirty_snapshot
            self._dirty_snapshot = False
            if self._pending_replan_day is not None and self._pending_replan_day > self._last_planned_day:
                replan_day = self._pending_replan_day
                self._last_planned_day = replan_day
                self._pending_replan_day = None
        if replan_day is not None:
            self.schedule_next_day_replanning(replan_day)
        if should_persist:
            try:
                await self._repo_call(self.repo.save_snapshot, snap)
            except Exception:
                logger.warning("Snapshot persistence failed during tick; keeping in-memory state alive")
        return pairs, snap

    def schedule_next_day_replanning(self, new_day: int) -> None:
        """Spawn non-blocking Next-Day Re-Planning task (`PLAN_DAILY_ROUTINE`) on day rollover."""
        task = asyncio.create_task(self.run_next_day_replanning(new_day))
        self._active_tasks.add(task)
        task.add_done_callback(self._active_tasks.discard)

    async def run_next_day_replanning(self, new_day: int) -> list[str]:
        """Selectively re-plan Day N+1 schedules for villagers active on Day N (cold-start safe)."""
        prev_day = new_day - 1
        async with self._lock:
            epoch = self._world_epoch
            all_ids = list(self.villagers.keys())
            known_active = {
                vid
                for vid in all_ids
                if self._villager_active_day.get(vid) == prev_day
                or self.villagers[vid].last_active_day == prev_day
            }

        # Cold-start fallback: check persisted memories for any villager whose in-memory active day wasn't set
        for vid in all_ids:
            if vid in known_active:
                continue
            recent_mems = await self.list_memories_cached(vid, limit=10)
            if any(m.game_day == prev_day for m in recent_mems):
                known_active.add(vid)

        async with self._lock:
            if self._world_epoch != epoch:
                return []
            active_ids = [vid for vid in all_ids if vid in known_active and vid in self.villagers]
            idle_ids = [vid for vid in all_ids if vid not in active_ids and vid in self.villagers]
            # Idle villagers start the fresh day cleanly on their baseline routine
            for vid in idle_ids:
                base = self._baseline_schedules.get(vid)
                if base:
                    self.villagers[vid].schedule = [b.model_copy(deep=True) for b in base]
            active_copies = {vid: self.villagers[vid].model_copy(deep=True) for vid in active_ids}

        replanned: list[str] = []
        if active_copies and self.cognitive.cognitive_status == CognitiveStatus.ONLINE:
            async def _plan_one(vid: str, vcopy: VillagerState) -> tuple[str, list[ScheduleBlock], str | None]:
                base = self._baseline_schedules.get(vid, vcopy.schedule)
                raw_mems = await self.list_memories_cached(vid, limit=30)
                weighted = select_weighted_memories(raw_mems, current_day=new_day, current_minute=0, limit=8)
                try:
                    plan = await self.cognitive.plan_next_day_schedule(
                        villager=vcopy,
                        memories=weighted,
                        baseline_schedule=base,
                        next_day=new_day,
                    )
                except (CognitiveDegradedError, GuardrailBlockedError) as exc:
                    logger.warning("Next-day planning skipped safely for %s: %s", vid, exc)
                    plan = None
                if plan and plan.blocks:
                    normalized = normalize_daily_schedule(plan.blocks, base)
                    return vid, normalized, plan.reflection
                return vid, [b.model_copy(deep=True) for b in base], None

            results = await asyncio.gather(
                *(_plan_one(vid, vcopy) for vid, vcopy in active_copies.items()),
                return_exceptions=True,
            )

            reflections_to_save: list[tuple[str, str]] = []
            async with self._lock:
                if self._world_epoch != epoch:
                    return []
                for res in results:
                    if isinstance(res, BaseException):
                        logger.warning("Next-day planner task failed: %s", res)
                        continue
                    vid, new_sched, reflection = res
                    if vid in self.villagers:
                        self.villagers[vid].schedule = new_sched
                        self.villagers[vid].path = []
                        if reflection:
                            replanned.append(vid)
                            reflections_to_save.append((vid, reflection))
                            self.villagers[vid].core_memories = consolidate_core_memories(
                                self.villagers[vid].core_memories,
                                f"Day {prev_day}: {reflection}",
                            )
                snap_to_save = self.get_snapshot()

            for vid, reflection in reflections_to_save:
                try:
                    safe_ref = inspect_for_memory_poisoning(f"Day {new_day} plan: {reflection}")
                    await self.append_memory_cached(
                        MemoryEntry(
                            memoryId=f"mem-{uuid.uuid4().hex[:10]}",
                            villagerId=vid,
                            kind="REFLECTION",
                            summary=safe_ref[:480],
                            importance=8,
                            gameDay=new_day,
                            gameMinute=0,
                        )
                    )
                except (GuardrailBlockedError, Exception):
                    logger.warning("Failed to persist next-day reflection for %s", vid)
        else:
            async with self._lock:
                if self._world_epoch != epoch:
                    return []
                for vid in active_copies:
                    base = self._baseline_schedules.get(vid)
                    if base and vid in self.villagers:
                        self.villagers[vid].schedule = [b.model_copy(deep=True) for b in base]
                snap_to_save = self.get_snapshot()

        try:
            await self._repo_call(self.repo.save_snapshot, snap_to_save)
        except Exception:
            logger.warning("Failed to persist next-day re-planned snapshot")
        await self._notify_snapshot(snap_to_save)
        return replanned

    def schedule_npc_conversation(self, v1_id: str, v2_id: str) -> None:
        """Spawn non-blocking background NPC-to-NPC conversation task."""
        task = asyncio.create_task(self.run_npc_conversation(v1_id, v2_id))
        self._active_tasks.add(task)
        task.add_done_callback(self._active_tasks.discard)

    async def run_npc_conversation(
        self,
        v1_id: str,
        v2_id: str,
        turns: int = NPC_CONVERSATION_TURNS,
    ) -> list[DialogueTurn]:
        """Run a natural multi-turn NPC-to-NPC conversation via Gemini 4 Hydrogen."""
        async with self._lock:
            epoch = self._world_epoch
            v1 = self.villagers.get(v1_id)
            v2 = self.villagers.get(v2_id)
            if not v1 or not v2:
                return []
            conv_id = f"conv-{uuid.uuid4().hex[:10]}"
            v1.active_conversation_id = conv_id
            v2.active_conversation_id = conv_id
            v1.activity = ActivityType.SOCIALIZING
            v2.activity = ActivityType.SOCIALIZING
            v1.activity_label = f"Chatting with {v2.name}"
            v2.activity_label = f"Chatting with {v1.name}"

        produced: list[DialogueTurn] = []
        history: list[tuple[str, str]] = []
        try:
            for turn_idx in range(turns):
                async with self._lock:
                    if self._world_epoch != epoch:
                        return []
                    speaker_state = self.villagers[v1_id if turn_idx % 2 == 0 else v2_id].model_copy(deep=True)
                    listener_state = self.villagers[v2_id if turn_idx % 2 == 0 else v1_id].model_copy(deep=True)
                    cur_day, cur_min = self.day, self.game_minute

                raw_memories = await self.list_memories_cached(speaker_state.id, limit=30)
                memories = select_weighted_memories(raw_memories, current_day=cur_day, current_minute=cur_min, limit=5)
                line = await self.cognitive.generate_npc_dialogue_turn(
                    speaker=speaker_state,
                    listener=listener_state,
                    history=history,
                    speaker_memories=memories,
                    game_day=cur_day,
                    game_minute=cur_min,
                )
                history.append((speaker_state.name, line))
                turn = DialogueTurn(
                    turnId=f"turn-{uuid.uuid4().hex[:10]}",
                    conversationId=conv_id,
                    speakerId=speaker_state.id,
                    speakerName=speaker_state.name,
                    listenerId=listener_state.id,
                    text=line,
                    gameMinute=cur_min,
                    createdAt=datetime.now(tz=UTC).isoformat(),
                )

                async with self._lock:
                    if self._world_epoch != epoch:
                        return []
                    produced.append(turn)
                    self._recent_dialogue.append(turn)
                    live_speaker = self.villagers.get(speaker_state.id)
                    if live_speaker:
                        live_speaker.speech_bubble = line[:200]
                        self._bubble_ttl[live_speaker.id] = 14
                await self._repo_call(self.repo.append_dialogue, self.world_id, turn)

            if produced:
                async with self._lock:
                    if self._world_epoch != epoch:
                        return []
                    cur_day, cur_min = self.day, self.game_minute
                    v1_cur = self.villagers.get(v1_id)
                    v2_cur = self.villagers.get(v2_id)
                    v1_copy = v1_cur.model_copy(deep=True) if v1_cur else None
                    v2_copy = v2_cur.model_copy(deep=True) if v2_cur else None
                    zone_name = ZONE_BY_ID[v1_cur.current_zone].name if v1_cur else "Willowbrook"
                    self._villager_active_day[v1_id] = cur_day
                    self._villager_active_day[v2_id] = cur_day
                    if v1_cur:
                        v1_cur.last_active_day = max(v1_cur.last_active_day, cur_day)
                    if v2_cur:
                        v2_cur.last_active_day = max(v2_cur.last_active_day, cur_day)

                # Single dual-participant reaction call for mood + same-day schedule adaptation (ADR-07)
                outcome = None
                if v1_copy and v2_copy and self.cognitive.cognitive_status == CognitiveStatus.ONLINE:
                    try:
                        outcome = await self.cognitive.evaluate_npc_conversation_outcome(
                            v1=v1_copy,
                            v2=v2_copy,
                            history=history,
                            game_day=cur_day,
                            game_minute=cur_min,
                        )
                    except (CognitiveDegradedError, GuardrailBlockedError) as exc:
                        logger.warning("NPC outcome evaluation skipped safely (%s <-> %s): %s", v1_id, v2_id, exc)

                adaptation_notes: list[tuple[str, str]] = []
                if outcome is not None:
                    async with self._lock:
                        if self._world_epoch != epoch:
                            return []
                        cur_min = self.game_minute
                        if v1_id in self.villagers:
                            adapted1, note1 = self._apply_villager_reaction_locked(
                                self.villagers[v1_id], outcome.v1_mood, outcome.v1_schedule_change, cur_min
                            )
                            if adapted1 and note1:
                                adaptation_notes.append((v1_id, note1))
                        if v2_id in self.villagers:
                            adapted2, note2 = self._apply_villager_reaction_locked(
                                self.villagers[v2_id], outcome.v2_mood, outcome.v2_schedule_change, cur_min
                            )
                            if adapted2 and note2:
                                adaptation_notes.append((v2_id, note2))

                digest_text = format_conversation_memory(
                    zone_name=zone_name,
                    turns=[(t.speaker_name, t.text) for t in produced],
                    max_len=440,
                )
                safe_summary = inspect_for_memory_poisoning(digest_text)
                for participant_id in (v1_id, v2_id):
                    await self.append_memory_cached(
                        MemoryEntry(
                            memoryId=f"mem-{uuid.uuid4().hex[:10]}",
                            villagerId=participant_id,
                            kind="CONVERSATION",
                            summary=safe_summary[:480],
                            importance=6,
                            gameDay=cur_day,
                            gameMinute=cur_min,
                        )
                    )
                for vid, note in adaptation_notes:
                    safe_note = inspect_for_memory_poisoning(f"Updated today's plan after chatting: {note}")
                    await self.append_memory_cached(
                        MemoryEntry(
                            memoryId=f"mem-{uuid.uuid4().hex[:10]}",
                            villagerId=vid,
                            kind="REFLECTION",
                            summary=safe_note[:480],
                            importance=8,
                            gameDay=cur_day,
                            gameMinute=cur_min,
                        )
                    )
        except (CognitiveDegradedError, GuardrailBlockedError) as exc:
            logger.warning("NPC conversation stopped safely (%s <-> %s): %s", v1_id, v2_id, exc)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Unexpected error during NPC conversation (%s <-> %s)", v1_id, v2_id)
        finally:
            snap_to_save: WorldSnapshot | None = None
            async with self._lock:
                if self._world_epoch == epoch:
                    if v1_id in self.villagers:
                        self.villagers[v1_id].active_conversation_id = None
                    if v2_id in self.villagers:
                        self.villagers[v2_id].active_conversation_id = None
                    snap_to_save = self.get_snapshot()
            if snap_to_save is not None:
                try:
                    await self._repo_call(self.repo.save_snapshot, snap_to_save)
                except Exception:
                    logger.warning("Failed to persist post-conversation snapshot")
                await self._notify_snapshot(snap_to_save)
        return produced

    async def handle_player_chat(
        self,
        villager_id: str,
        message: str,
        caller_email: str,
    ) -> PlayerChatResponse:
        """Process Player-to-NPC conversation via Gemini 4 Hydrogen + immediate mood/schedule adaptation."""
        async with self._lock:
            epoch = self._world_epoch
            villager = self.villagers.get(villager_id)
            if villager is None:
                raise KeyError(f"Unknown villager_id: {villager_id}")
            villager_copy = villager.model_copy(deep=True)
            nearby_names = [
                other.name
                for other in self.villagers.values()
                if other.id != villager.id and other.current_zone == villager.current_zone
            ]
            cur_day, cur_min = self.day, self.game_minute

        raw_memories = await self.list_memories_cached(villager_id, limit=30)
        memories = select_weighted_memories(raw_memories, current_day=cur_day, current_minute=cur_min, limit=8)
        sanitized_message, reaction, memory_summary = await self.cognitive.generate_player_reaction(
            villager=villager_copy,
            player_message=message,
            memories=memories,
            nearby_names=nearby_names,
            game_day=cur_day,
            game_minute=cur_min,
            caller_email=caller_email,
        )
        reply_text = reaction.reply

        conv_id = f"pchat-{uuid.uuid4().hex[:10]}"
        now_iso = datetime.now(tz=UTC).isoformat()
        # Persist and broadcast strictly DLP-sanitized player text (SAIF-EDH)
        player_turn = DialogueTurn(
            turnId=f"turn-{uuid.uuid4().hex[:10]}",
            conversationId=conv_id,
            speakerId="player",
            speakerName="You",
            listenerId=villager_id,
            text=sanitized_message,
            gameMinute=cur_min,
            createdAt=now_iso,
        )
        npc_turn = DialogueTurn(
            turnId=f"turn-{uuid.uuid4().hex[:10]}",
            conversationId=conv_id,
            speakerId=villager_id,
            speakerName=villager_copy.name,
            listenerId="player",
            text=reply_text,
            gameMinute=cur_min,
            createdAt=now_iso,
        )

        snap_to_save: WorldSnapshot | None = None
        schedule_adapted = False
        adaptation_summary: str | None = None
        applied_mood: str | None = reaction.mood
        async with self._lock:
            if self._world_epoch == epoch:
                self._recent_dialogue.append(player_turn)
                self._recent_dialogue.append(npc_turn)
                self._villager_active_day[villager_id] = cur_day
                live_v = self.villagers.get(villager_id)
                if live_v:
                    live_v.last_active_day = max(live_v.last_active_day, cur_day)
                    live_v.speech_bubble = reply_text[:200]
                    self._bubble_ttl[villager_id] = 18
                    schedule_adapted, adaptation_summary = self._apply_villager_reaction_locked(
                        live_v, reaction.mood, reaction.schedule_change, self.game_minute
                    )
                    applied_mood = live_v.mood
                snap_to_save = self.get_snapshot()

        if snap_to_save is not None:
            await self._repo_call(self.repo.append_dialogue, self.world_id, player_turn)
            await self._repo_call(self.repo.append_dialogue, self.world_id, npc_turn)
            await self.append_memory_cached(
                MemoryEntry(
                    memoryId=f"mem-{uuid.uuid4().hex[:10]}",
                    villagerId=villager_id,
                    kind="CONVERSATION",
                    summary=memory_summary[:480],
                    importance=8 if schedule_adapted else 7,
                    gameDay=cur_day,
                    gameMinute=cur_min,
                )
            )
            await self._repo_call(self.repo.save_snapshot, snap_to_save)

        return PlayerChatResponse(
            turn=player_turn,
            reply=npc_turn,
            cognitiveStatus=self.cognitive.cognitive_status,
            mood=applied_mood,
            scheduleAdapted=schedule_adapted,
            adaptationSummary=adaptation_summary,
        )
