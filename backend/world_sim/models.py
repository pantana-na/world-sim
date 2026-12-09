"""Core Pydantic v2 domain models matching SPEC-20261207-VILLAGE-SIM §2.4."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

MAP_WIDTH = 32
MAP_HEIGHT = 24
MAX_PLAYER_MESSAGE_LEN = 400
MAX_DIALOGUE_TURNS = 6


class ZoneId(StrEnum):
    BAKERY = "bakery"
    FORGE = "forge"
    HERBAL_SHOP = "herbal_shop"
    LIBRARY = "library"
    FARM = "farm"
    INN = "inn"
    TOWN_SQUARE = "town_square"
    PARK = "park"


class ActivityType(StrEnum):
    SLEEPING = "SLEEPING"
    WALKING = "WALKING"
    WORKING = "WORKING"
    EATING = "EATING"
    SOCIALIZING = "SOCIALIZING"
    REFLECTING = "REFLECTING"
    IDLE = "IDLE"


class CognitiveStatus(StrEnum):
    ONLINE = "ONLINE"
    DEGRADED = "DEGRADED"


class CanonicalIntent(StrEnum):
    PLAN_DAILY_ROUTINE = "PLAN_DAILY_ROUTINE"
    NPC_TO_NPC_DIALOGUE = "NPC_TO_NPC_DIALOGUE"
    PLAYER_TO_NPC_DIALOGUE = "PLAYER_TO_NPC_DIALOGUE"
    REFLECT_AND_SUMMARIZE = "REFLECT_AND_SUMMARIZE"
    OTHERS = "OTHERS"


class TileCoord(BaseModel):
    model_config = ConfigDict(frozen=True)

    x: int = Field(ge=0, lt=MAP_WIDTH)
    y: int = Field(ge=0, lt=MAP_HEIGHT)


class ScheduleBlock(BaseModel):
    start_minute: int = Field(alias="startMinute", ge=0, le=1439)
    end_minute: int = Field(alias="endMinute", ge=1, le=1440)
    zone_id: ZoneId = Field(alias="zoneId")
    activity: ActivityType
    description: str = Field(min_length=1, max_length=200)
    is_adapted: bool = Field(alias="isAdapted", default=False)
    reason: str | None = Field(default=None, max_length=160)

    model_config = ConfigDict(populate_by_name=True)

    @model_validator(mode="after")
    def _validate_range(self) -> ScheduleBlock:
        if self.end_minute <= self.start_minute:
            raise ValueError("endMinute must be strictly greater than startMinute")
        return self


class ScheduleMutation(BaseModel):
    """Advisory same-day schedule adaptation proposed by Gemini 4 and validated deterministically."""

    start_minute: int = Field(alias="startMinute", ge=0, le=1439)
    end_minute: int = Field(alias="endMinute", ge=1, le=1440)
    zone_id: ZoneId = Field(alias="zoneId")
    activity: ActivityType
    description: str = Field(min_length=1, max_length=160)
    reason: str = Field(min_length=1, max_length=160)

    model_config = ConfigDict(populate_by_name=True)

    @model_validator(mode="after")
    def _validate_range(self) -> ScheduleMutation:
        if self.end_minute <= self.start_minute:
            raise ValueError("endMinute must be strictly greater than startMinute")
        return self


class ConversationReaction(BaseModel):
    """Structured single-call Gemini 4 Player-to-NPC reaction (reply + optional mood/schedule change)."""

    reply: str = Field(min_length=1, max_length=400)
    mood: str | None = Field(default=None, max_length=32)
    schedule_change: ScheduleMutation | None = Field(alias="scheduleChange", default=None)

    model_config = ConfigDict(populate_by_name=True)


class NpcConversationOutcome(BaseModel):
    """Structured single-call outcome for both participants at the end of an NPC-to-NPC chat."""

    v1_mood: str | None = Field(alias="v1Mood", default=None, max_length=32)
    v1_schedule_change: ScheduleMutation | None = Field(alias="v1ScheduleChange", default=None)
    v2_mood: str | None = Field(alias="v2Mood", default=None, max_length=32)
    v2_schedule_change: ScheduleMutation | None = Field(alias="v2ScheduleChange", default=None)

    model_config = ConfigDict(populate_by_name=True)


class NextDaySchedulePlan(BaseModel):
    """Structured Next-Day Re-Planning output (`PLAN_DAILY_ROUTINE`) normalized onto [0, 1440)."""

    blocks: list[ScheduleBlock] = Field(default_factory=list, max_length=16)
    reflection: str = Field(min_length=1, max_length=240)

    model_config = ConfigDict(populate_by_name=True)


class VillagerState(BaseModel):
    id: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=64)
    role: str = Field(min_length=1, max_length=64)
    personality: str = Field(min_length=1, max_length=400)
    accent_color: str = Field(alias="accentColor", default="#38bdf8", pattern=r"^#[0-9a-fA-F]{6}$")
    home_zone: ZoneId = Field(alias="homeZone")
    work_zone: ZoneId = Field(alias="workZone")
    position: TileCoord
    path: list[TileCoord] = Field(default_factory=list)
    current_zone: ZoneId = Field(alias="currentZone")
    activity: ActivityType = ActivityType.IDLE
    activity_label: str = Field(alias="activityLabel", default="Strolling around")
    mood: str = Field(default="content", max_length=64)
    active_conversation_id: str | None = Field(alias="activeConversationId", default=None)
    speech_bubble: str | None = Field(alias="speechBubble", default=None, max_length=240)
    schedule: list[ScheduleBlock] = Field(default_factory=list)
    last_conversation_minute: int = Field(alias="lastConversationMinute", default=-1000)
    last_active_day: int = Field(alias="lastActiveDay", default=0, ge=0)
    core_memories: list[str] = Field(alias="coreMemories", default_factory=list, max_length=12)

    model_config = ConfigDict(populate_by_name=True)


class DialogueTurn(BaseModel):
    turn_id: str = Field(alias="turnId", min_length=1)
    conversation_id: str = Field(alias="conversationId", min_length=1)
    speaker_id: str = Field(alias="speakerId", min_length=1)
    speaker_name: str = Field(alias="speakerName", min_length=1)
    listener_id: str = Field(alias="listenerId", min_length=1)
    text: str = Field(min_length=1, max_length=600)
    game_minute: int = Field(alias="gameMinute", ge=0, le=1439)
    created_at: str = Field(
        alias="createdAt",
        default_factory=lambda: datetime.now(tz=UTC).isoformat(),
    )
    degraded: bool = False

    model_config = ConfigDict(populate_by_name=True)


class MemoryEntry(BaseModel):
    memory_id: str = Field(alias="memoryId", min_length=1)
    villager_id: str = Field(alias="villagerId", min_length=1)
    kind: Literal["OBSERVATION", "CONVERSATION", "REFLECTION"] = "CONVERSATION"
    summary: str = Field(min_length=1, max_length=500)
    importance: int = Field(ge=1, le=10, default=5)
    game_day: int = Field(alias="gameDay", ge=1, default=1)
    game_minute: int = Field(alias="gameMinute", ge=0, le=1439, default=360)
    created_at: str = Field(
        alias="createdAt",
        default_factory=lambda: datetime.now(tz=UTC).isoformat(),
    )

    model_config = ConfigDict(populate_by_name=True)


class WorldSnapshot(BaseModel):
    world_id: str = Field(alias="worldId", default="willowbrook-v1")
    day: int = Field(ge=1, default=1)
    game_minute: int = Field(alias="gameMinute", ge=0, le=1439, default=360)
    speed: Literal[0, 1, 2, 4] = 1
    cognitive_status: CognitiveStatus = Field(
        alias="cognitiveStatus",
        default=CognitiveStatus.ONLINE,
    )
    cognitive_status_detail: str | None = Field(alias="cognitiveStatusDetail", default=None)
    villagers: list[VillagerState]
    recent_dialogue: list[DialogueTurn] = Field(alias="recentDialogue", default_factory=list)

    model_config = ConfigDict(populate_by_name=True)


class ZoneMetadata(BaseModel):
    id: ZoneId
    name: str
    description: str
    bounds: dict[str, int]  # x, y, width, height
    door: TileCoord
    focal_point: TileCoord = Field(alias="focalPoint")
    color: str

    model_config = ConfigDict(populate_by_name=True)


class VillageMapPayload(BaseModel):
    width: int = MAP_WIDTH
    height: int = MAP_HEIGHT
    tile_size: int = Field(alias="tileSize", default=32)
    layers: dict[str, list[list[int]]]
    walkable: list[list[bool]]
    zones: list[ZoneMetadata]

    model_config = ConfigDict(populate_by_name=True)


class ControlRequest(BaseModel):
    speed: Literal[0, 1, 2, 4]


class ResetRequest(BaseModel):
    confirm: bool = False


class PlayerChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=MAX_PLAYER_MESSAGE_LEN)

    @model_validator(mode="after")
    def _strip_and_check(self) -> PlayerChatRequest:
        cleaned = self.message.strip()
        if not cleaned:
            raise ValueError("message must not be blank")
        self.message = cleaned
        return self


class PlayerChatResponse(BaseModel):
    turn: DialogueTurn
    reply: DialogueTurn
    cognitive_status: CognitiveStatus = Field(alias="cognitiveStatus")
    mood: str | None = None
    schedule_adapted: bool = Field(alias="scheduleAdapted", default=False)
    adaptation_summary: str | None = Field(alias="adaptationSummary", default=None)

    model_config = ConfigDict(populate_by_name=True)
