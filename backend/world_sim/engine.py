"""Deterministic Village Simulation Engine decoupled from async Gemini 4 Hydrogen cognition."""

from __future__ import annotations

import asyncio
import logging
import uuid
from collections import deque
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
    TileCoord,
    VillagerState,
    WorldSnapshot,
    ZoneId,
)
from world_sim.repository import SqliteWorldRepository, WorldRepository
from world_sim.roster import active_schedule_block, create_initial_villagers
from world_sim.text_utils import format_conversation_memory
from world_sim.village_map import TILE_DOOR, ZONE_BY_ID, astar_path, build_village_map, find_zone_for_coord

logger = logging.getLogger("world_sim.engine")

NPC_CONVERSATION_COOLDOWN_MINS = 120
MAX_CONCURRENT_CONVERSATIONS = 2
NPC_CONVERSATION_TURNS = 2
MAX_CACHED_DIALOGUE = 40
REPO_IO_TIMEOUT_SEC = 5.0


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

        loaded = self.repo.load_snapshot(self.world_id)
        if loaded is not None:
            self.day = loaded.day
            self.game_minute = loaded.game_minute
            self.speed: int = loaded.speed
            self.villagers: dict[str, VillagerState] = {v.id: v for v in loaded.villagers}
            for turn in self.repo.list_recent_dialogue(self.world_id, limit=MAX_CACHED_DIALOGUE):
                self._recent_dialogue.append(turn)
        else:
            self.day = 1
            self.game_minute = 360  # 06:00 AM
            self.speed = 1
            self.villagers = {v.id: v for v in create_initial_villagers()}
            self.repo.save_snapshot(self.get_snapshot())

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

    async def _repo_call(self, fn: Any, *args: Any, **kwargs: Any) -> Any:
        return await asyncio.wait_for(asyncio.to_thread(fn, *args, **kwargs), timeout=REPO_IO_TIMEOUT_SEC)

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
        self.repo.clear_world(self.world_id)
        self.day = 1
        self.game_minute = 360
        self.speed = 1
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
            self.day = 1
            self.game_minute = 360
            self.speed = 1
            self.villagers = {v.id: v for v in create_initial_villagers()}
            snap = self.get_snapshot()
        await self._repo_call(self.repo.clear_world, self.world_id)
        await self._repo_call(self.repo.save_snapshot, snap)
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
            new_min = self.game_minute + self.speed
            if new_min >= 1440:
                self.day += new_min // 1440
                self.game_minute = new_min % 1440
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
        """Thread/task-safe async simulation tick that offloads snapshot writes off the event loop."""
        async with self._lock:
            pairs = self.step_deterministic(ticks=ticks, persist=False)
            snap = self.get_snapshot()
            should_persist = self._dirty_snapshot
            self._dirty_snapshot = False
        if should_persist:
            try:
                await self._repo_call(self.repo.save_snapshot, snap)
            except Exception:
                logger.warning("Snapshot persistence failed during tick; keeping in-memory state alive")
        return pairs, snap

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

                memories = await self._repo_call(self.repo.list_memories, self.world_id, speaker_state.id, 5)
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
                    zone_name = ZONE_BY_ID[v1_cur.current_zone].name if v1_cur else "Willowbrook"
                digest_text = format_conversation_memory(
                    zone_name=zone_name,
                    turns=[(t.speaker_name, t.text) for t in produced],
                    max_len=440,
                )
                safe_summary = inspect_for_memory_poisoning(digest_text)
                for participant_id in (v1_id, v2_id):
                    await self._repo_call(
                        self.repo.append_memory,
                        self.world_id,
                        MemoryEntry(
                            memoryId=f"mem-{uuid.uuid4().hex[:10]}",
                            villagerId=participant_id,
                            kind="CONVERSATION",
                            summary=safe_summary[:480],
                            importance=6,
                            gameDay=cur_day,
                            gameMinute=cur_min,
                        ),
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
        return produced

    async def handle_player_chat(
        self,
        villager_id: str,
        message: str,
        caller_email: str,
    ) -> PlayerChatResponse:
        """Process Player-to-NPC conversation via Gemini 4 Hydrogen + 4-point SAIF guardrails."""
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

        memories = await self._repo_call(self.repo.list_memories, self.world_id, villager_id, 8)
        sanitized_message, reply_text, memory_summary = await self.cognitive.generate_player_reply(
            villager=villager_copy,
            player_message=message,
            memories=memories,
            nearby_names=nearby_names,
            game_day=cur_day,
            game_minute=cur_min,
            caller_email=caller_email,
        )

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
        async with self._lock:
            if self._world_epoch == epoch:
                self._recent_dialogue.append(player_turn)
                self._recent_dialogue.append(npc_turn)
                live_v = self.villagers.get(villager_id)
                if live_v:
                    live_v.speech_bubble = reply_text[:200]
                    self._bubble_ttl[villager_id] = 18
                snap_to_save = self.get_snapshot()

        if snap_to_save is not None:
            await self._repo_call(self.repo.append_dialogue, self.world_id, player_turn)
            await self._repo_call(self.repo.append_dialogue, self.world_id, npc_turn)
            await self._repo_call(
                self.repo.append_memory,
                self.world_id,
                MemoryEntry(
                    memoryId=f"mem-{uuid.uuid4().hex[:10]}",
                    villagerId=villager_id,
                    kind="CONVERSATION",
                    summary=memory_summary[:480],
                    importance=7,
                    gameDay=cur_day,
                    gameMinute=cur_min,
                ),
            )
            await self._repo_call(self.repo.save_snapshot, snap_to_save)

        return PlayerChatResponse(
            turn=player_turn,
            reply=npc_turn,
            cognitiveStatus=self.cognitive.cognitive_status,
        )
