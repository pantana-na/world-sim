"""Deterministic Village Simulation Engine decoupled from async Gemini 4 Hydrogen cognition."""

from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import UTC, datetime
from typing import Any

from agents.village_agent.agent import CognitiveDegradedError, VillageCognitiveClient
from agents.village_agent.guardrails import inspect_for_memory_poisoning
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
from world_sim.village_map import ZONE_BY_ID, astar_path, build_village_map, find_zone_for_coord

logger = logging.getLogger("world_sim.engine")

NPC_CONVERSATION_COOLDOWN_MINS = 120
MAX_CONCURRENT_CONVERSATIONS = 2
NPC_CONVERSATION_TURNS = 2


class VillageSimulation:
    """Manages the deterministic 2D village clock, movement, schedules, proximity & async dialogue."""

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
        self._active_tasks: set[asyncio.Task[Any]] = set()
        self._bubble_ttl: dict[str, int] = {}
        self._subtick_counter = 0

        loaded = self.repo.load_snapshot(self.world_id)
        if loaded is not None:
            self.day = loaded.day
            self.game_minute = loaded.game_minute
            self.speed: int = loaded.speed
            self.villagers: dict[str, VillagerState] = {v.id: v for v in loaded.villagers}
        else:
            self.day = 1
            self.game_minute = 360  # 06:00 AM
            self.speed = 1
            self.villagers = {v.id: v for v in create_initial_villagers()}
            self.repo.save_snapshot(self.get_snapshot())

    def _total_minutes(self) -> int:
        return (self.day - 1) * 1440 + self.game_minute

    def get_snapshot(self) -> WorldSnapshot:
        cog_status = self.cognitive.cognitive_status
        return WorldSnapshot(
            worldId=self.world_id,
            day=self.day,
            gameMinute=self.game_minute,
            speed=self.speed,  # type: ignore[arg-type]
            cognitiveStatus=cog_status,
            cognitiveStatusDetail=self.cognitive.last_error if cog_status == CognitiveStatus.DEGRADED else None,
            villagers=list(self.villagers.values()),
            recentDialogue=self.repo.list_recent_dialogue(self.world_id, limit=40),
        )

    def set_speed(self, speed: int) -> WorldSnapshot:
        if speed not in (0, 1, 2, 4):
            raise ValueError("speed must be one of 0, 1, 2, 4")
        self.speed = speed
        snap = self.get_snapshot()
        self.repo.save_snapshot(snap)
        return snap

    def reset_world(self) -> WorldSnapshot:
        for task in list(self._active_tasks):
            task.cancel()
        self._active_tasks.clear()
        self._bubble_ttl.clear()
        self.repo.clear_world(self.world_id)
        self.day = 1
        self.game_minute = 360
        self.speed = 1
        self.villagers = {v.id: v for v in create_initial_villagers()}
        snap = self.get_snapshot()
        self.repo.save_snapshot(snap)
        return snap

    def _pick_zone_target_tile(self, zone_id: ZoneId, villager_index: int) -> TileCoord:
        zone = ZONE_BY_ID[zone_id]
        base = zone.focal_point
        offsets = [(0, 0), (1, 0), (-1, 0), (0, 1), (0, -1), (1, 1)]
        dx, dy = offsets[villager_index % len(offsets)]
        cx = max(1, min(self.vmap.width - 2, base.x + dx))
        cy = max(1, min(self.vmap.height - 2, base.y + dy))
        if self.vmap.walkable[cy][cx]:
            return TileCoord(x=cx, y=cy)
        return base

    def step_deterministic(self, ticks: int = 1) -> list[tuple[str, str]]:
        """Advance clock, schedules, and tile movement synchronously; return proximity pairs."""
        proximity_pairs: list[tuple[str, str]] = []
        if self.speed == 0 or ticks <= 0:
            return proximity_pairs

        for _ in range(ticks):
            self._subtick_counter += 1
            # Advance in-game minutes scaled by speed
            new_min = self.game_minute + self.speed
            if new_min >= 1440:
                self.day += new_min // 1440
                self.game_minute = new_min % 1440
            else:
                self.game_minute = new_min

            # Decay speech bubbles cleanly
            for vid in list(self._bubble_ttl):
                self._bubble_ttl[vid] -= 1
                if self._bubble_ttl[vid] <= 0:
                    del self._bubble_ttl[vid]
                    if vid in self.villagers:
                        self.villagers[vid].speech_bubble = None

            # Update schedules and advance movement paths
            for idx, villager in enumerate(self.villagers.values()):
                if villager.active_conversation_id is not None:
                    continue

                block = active_schedule_block(villager, self.game_minute)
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

            # Detect eligible proximity pairs for autonomous NPC-to-NPC conversation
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

        if self._subtick_counter % 15 == 0:
            self.repo.save_snapshot(self.get_snapshot())

        return proximity_pairs

    def schedule_npc_conversation(self, v1_id: str, v2_id: str) -> None:
        """Spawn non-blocking background NPC-to-NPC conversation task."""
        task = asyncio.create_task(self.run_npc_conversation(v1_id, v2_id))
        self._active_tasks.add(task)
        task.add_done_callback(self._active_tasks.discard)

    async def run_npc_conversation(self, v1_id: str, v2_id: str, turns: int = NPC_CONVERSATION_TURNS) -> list[DialogueTurn]:
        """Run a natural multi-turn NPC-to-NPC conversation via Gemini 4 Hydrogen."""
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
                speaker, listener = (v1, v2) if turn_idx % 2 == 0 else (v2, v1)
                memories = self.repo.list_memories(self.world_id, speaker.id, limit=5)
                line = await self.cognitive.generate_npc_dialogue_turn(
                    speaker=speaker,
                    listener=listener,
                    history=history,
                    speaker_memories=memories,
                    game_day=self.day,
                    game_minute=self.game_minute,
                )
                history.append((speaker.name, line))
                turn = DialogueTurn(
                    turnId=f"turn-{uuid.uuid4().hex[:10]}",
                    conversationId=conv_id,
                    speakerId=speaker.id,
                    speakerName=speaker.name,
                    listenerId=listener.id,
                    text=line,
                    gameMinute=self.game_minute,
                    createdAt=datetime.now(tz=UTC).isoformat(),
                )
                produced.append(turn)
                self.repo.append_dialogue(self.world_id, turn)
                speaker.speech_bubble = line[:200]
                self._bubble_ttl[speaker.id] = 14

            # Record sanitized episodic memory for both participants
            if produced:
                digest_text = " | ".join(f"{t.speaker_name}: {t.text[:90]}" for t in produced)
                safe_summary = inspect_for_memory_poisoning(f"Chatted with neighbor: {digest_text}")
                for participant in (v1, v2):
                    self.repo.append_memory(
                        self.world_id,
                        MemoryEntry(
                            memoryId=f"mem-{uuid.uuid4().hex[:10]}",
                            villagerId=participant.id,
                            kind="CONVERSATION",
                            summary=safe_summary[:480],
                            importance=6,
                            gameDay=self.day,
                            gameMinute=self.game_minute,
                        ),
                    )
        except CognitiveDegradedError as exc:
            logger.warning("NPC conversation degraded gracefully (%s <-> %s): %s", v1_id, v2_id, exc)
        finally:
            v1.active_conversation_id = None
            v2.active_conversation_id = None
            self.repo.save_snapshot(self.get_snapshot())
        return produced

    async def handle_player_chat(
        self,
        villager_id: str,
        message: str,
        caller_email: str,
    ) -> PlayerChatResponse:
        """Process Player-to-NPC conversation via Gemini 4 Hydrogen + 4-point SAIF guardrails."""
        villager = self.villagers.get(villager_id)
        if villager is None:
            raise KeyError(f"Unknown villager_id: {villager_id}")

        nearby_names = [
            other.name
            for other in self.villagers.values()
            if other.id != villager.id and other.current_zone == villager.current_zone
        ]
        memories = self.repo.list_memories(self.world_id, villager.id, limit=8)

        reply_text, memory_summary = await self.cognitive.generate_player_reply(
            villager=villager,
            player_message=message,
            memories=memories,
            nearby_names=nearby_names,
            game_day=self.day,
            game_minute=self.game_minute,
            caller_email=caller_email,
        )

        conv_id = f"pchat-{uuid.uuid4().hex[:10]}"
        now_iso = datetime.now(tz=UTC).isoformat()
        player_turn = DialogueTurn(
            turnId=f"turn-{uuid.uuid4().hex[:10]}",
            conversationId=conv_id,
            speakerId="player",
            speakerName="You",
            listenerId=villager.id,
            text=message,
            gameMinute=self.game_minute,
            createdAt=now_iso,
        )
        npc_turn = DialogueTurn(
            turnId=f"turn-{uuid.uuid4().hex[:10]}",
            conversationId=conv_id,
            speakerId=villager.id,
            speakerName=villager.name,
            listenerId="player",
            text=reply_text,
            gameMinute=self.game_minute,
            createdAt=now_iso,
        )

        self.repo.append_dialogue(self.world_id, player_turn)
        self.repo.append_dialogue(self.world_id, npc_turn)
        self.repo.append_memory(
            self.world_id,
            MemoryEntry(
                memoryId=f"mem-{uuid.uuid4().hex[:10]}",
                villagerId=villager.id,
                kind="CONVERSATION",
                summary=memory_summary[:480],
                importance=7,
                gameDay=self.day,
                gameMinute=self.game_minute,
            ),
        )
        villager.speech_bubble = reply_text[:200]
        self._bubble_ttl[villager.id] = 18
        self.repo.save_snapshot(self.get_snapshot())

        return PlayerChatResponse(
            turn=player_turn,
            reply=npc_turn,
            cognitiveStatus=self.cognitive.cognitive_status,
        )
