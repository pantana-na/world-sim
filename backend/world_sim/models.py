"""Core Pydantic v2 domain models for World-Sim (Unified v1.0–v2.0 Living Willowbrook & Agent API)."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

MAP_WIDTH = 40
MAP_HEIGHT = 30
MAX_PLAYER_MESSAGE_LEN = 400
MAX_DIALOGUE_TURNS = 12


class ZoneId(StrEnum):
    BAKERY = "bakery"
    FORGE = "forge"
    HERBAL_SHOP = "herbal_shop"
    LIBRARY = "library"
    FARM = "farm"
    INN = "inn"
    TOWN_SQUARE = "town_square"
    PARK = "park"
    MILL = "mill"
    TAILOR = "tailor"
    KILN = "kiln"
    DOCK = "dock"


class ActivityType(StrEnum):
    SLEEPING = "SLEEPING"
    WALKING = "WALKING"
    WORKING = "WORKING"
    EATING = "EATING"
    SHOPPING = "SHOPPING"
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


class WeatherType(StrEnum):
    SUNNY = "SUNNY"
    BREEZY = "BREEZY"
    RAIN = "RAIN"
    THUNDERSTORM = "THUNDERSTORM"
    FOG = "FOG"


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


class VillagerBelief(BaseModel):
    """Structured rumor/claim held by a villager with source provenance and fact-check status."""

    belief_id: str = Field(alias="beliefId", min_length=1, max_length=64)
    claim: str = Field(min_length=1, max_length=200)
    source: str = Field(default="player", min_length=1, max_length=64)
    confidence: float = Field(default=0.6, ge=0.0, le=1.0)
    verified: bool = False
    debunked: bool = False
    day: int = Field(default=1, ge=1)

    model_config = ConfigDict(populate_by_name=True)


class BeliefUpdate(BaseModel):
    """Advisory belief creation or verification/debunk update returned by Gemini 4."""

    claim: str = Field(min_length=1, max_length=200)
    source: str = Field(default="player", min_length=1, max_length=64)
    confidence: float = Field(default=0.6, ge=0.0, le=1.0)
    verified: bool = False
    debunked: bool = False

    model_config = ConfigDict(populate_by_name=True)


class EventProposal(BaseModel):
    """Advisory bounded villager-initiated world event proposed by Gemini 4 (SAIF-RAC validated)."""

    title: str = Field(min_length=1, max_length=100)
    description: str = Field(min_length=1, max_length=240)
    kind: Literal["FESTIVAL", "MERCHANT", "RUMOR", "DIRECTOR"] = "FESTIVAL"
    zone_id: ZoneId = Field(alias="zoneId", default=ZoneId.TOWN_SQUARE)
    duration_minutes: int = Field(alias="durationMinutes", default=90, ge=30, le=180)

    model_config = ConfigDict(populate_by_name=True)


class VillagerWant(BaseModel):
    """2-tier personal objective (`CORE` persistent craft/value anchor or `EMERGENT` dynamic goal)."""

    want_id: str = Field(alias="wantId", min_length=1, max_length=64)
    tier: Literal["CORE", "EMERGENT"] = "CORE"
    title: str = Field(min_length=1, max_length=120)
    category: Literal["WEALTH", "CRAFT", "SOCIAL", "PEACE", "SUPPLY"] = "WEALTH"
    target_gold: int | None = Field(alias="targetGold", default=None, ge=0)
    target_item_id: str | None = Field(alias="targetItemId", default=None, max_length=48)
    priority: int = Field(default=3, ge=1, le=5)
    satisfaction: int = Field(default=50, ge=0, le=100)
    status: Literal["ACTIVE", "SATISFIED", "FRUSTRATED"] = "ACTIVE"
    created_day: int = Field(alias="createdDay", default=1, ge=1)

    model_config = ConfigDict(populate_by_name=True)


class GoalUpdate(BaseModel):
    """Advisory `EMERGENT` objective update returned by Gemini 4 (SAIF-RAC bounded)."""

    title: str = Field(min_length=1, max_length=120)
    category: Literal["WEALTH", "CRAFT", "SOCIAL", "PEACE", "SUPPLY"] = "SOCIAL"
    status: Literal["ACTIVE", "SATISFIED", "FRUSTRATED"] = "ACTIVE"
    satisfaction: int = Field(default=50, ge=0, le=100)

    model_config = ConfigDict(populate_by_name=True)


class ConflictProposal(BaseModel):
    """Advisory `EMERGENT` interpersonal/trade conflict proposed by Gemini 4 (`<= 1/day`)."""

    title: str = Field(min_length=1, max_length=100)
    description: str = Field(min_length=1, max_length=240)
    category: Literal["RESOURCE", "ZONING", "PRICING", "RUMOR"] = "RESOURCE"
    side_a_label: str = Field(alias="sideALabel", min_length=1, max_length=64)
    side_b_label: str = Field(alias="sideBLabel", min_length=1, max_length=64)
    other_villager_id: str = Field(alias="otherVillagerId", min_length=1, max_length=64)

    model_config = ConfigDict(populate_by_name=True)


class StanceShift(BaseModel):
    """Advisory stance shift on an active conflict when alliances or incentives change."""

    conflict_id: str = Field(alias="conflictId", min_length=1, max_length=64)
    new_side: Literal["side_a", "side_b", "neutral"] = Field(alias="newSide")
    reason: str = Field(min_length=1, max_length=160)

    model_config = ConfigDict(populate_by_name=True)


class MarketPriceEntry(BaseModel):
    """Live supply-and-demand market quote for a Willowbrook good."""

    item_id: str = Field(alias="itemId", min_length=1, max_length=48)
    base_price: int = Field(alias="basePrice", ge=1)
    current_price: int = Field(alias="currentPrice", ge=1)
    min_price: int = Field(alias="minPrice", ge=1)
    max_price: int = Field(alias="maxPrice", ge=1)
    village_supply: int = Field(alias="villageSupply", ge=0, default=0)
    recent_demand: int = Field(alias="recentDemand", ge=0, default=0)
    unmet_demand: int = Field(alias="unmetDemand", ge=0, default=0)
    caravan_demand_tag: Literal["BOOM", "GLUT", "NORMAL"] = Field(alias="caravanDemandTag", default="NORMAL")
    trend: Literal["RISING", "FALLING", "STABLE"] = "STABLE"

    model_config = ConfigDict(populate_by_name=True)


class TradeTransaction(BaseModel):
    """Recorded coin-settled market transaction in the Willowbrook Trade Ledger."""

    tx_id: str = Field(alias="txId", min_length=1, max_length=64)
    day: int = Field(ge=1, default=1)
    game_minute: int = Field(alias="gameMinute", ge=0, le=1439, default=360)
    buyer_id: str = Field(alias="buyerId", min_length=1, max_length=64)
    seller_id: str = Field(alias="sellerId", min_length=1, max_length=64)
    item_id: str = Field(alias="itemId", min_length=1, max_length=48)
    quantity: int = Field(ge=1, default=1)
    unit_price: int = Field(alias="unitPrice", ge=0)
    total_gold: int = Field(alias="totalGold", ge=0)
    kind: Literal[
        "NPC_TRADE", "MEAL", "PLAYER_BUY", "PLAYER_SELL", "WHOLESALE", "BARTER", "EXPORT", "IMPORT", "CREDIT"
    ] = "NPC_TRADE"
    note: str | None = Field(default=None, max_length=180)

    model_config = ConfigDict(populate_by_name=True)


class MarketState(BaseModel):
    """Live village market quotes, rolling trade ledger, and bounded semi-open macro indicators (v2.16)."""

    prices: dict[str, MarketPriceEntry] = Field(default_factory=dict)
    trade_ledger: list[TradeTransaction] = Field(alias="tradeLedger", default_factory=list, max_length=40)
    total_volume_gold: int = Field(alias="totalVolumeGold", ge=0, default=0)
    inflation_index: float = Field(alias="inflationIndex", ge=0.25, le=4.0, default=1.0)
    treasury_gold: int = Field(alias="treasuryGold", ge=0, default=0)
    total_external_exports_gold: int = Field(alias="totalExternalExportsGold", ge=0, default=0)
    total_external_imports_gold: int = Field(alias="totalExternalImportsGold", ge=0, default=0)
    total_external_sinks_gold: int = Field(alias="totalExternalSinksGold", ge=0, default=0)
    total_tax_collected_gold: int = Field(alias="totalTaxCollectedGold", ge=0, default=0)
    total_money_supply_gold: int = Field(alias="totalMoneySupplyGold", ge=0, default=1045)
    caravan_boom_items: list[str] = Field(alias="caravanBoomItems", default_factory=list, max_length=4)
    caravan_glut_items: list[str] = Field(alias="caravanGlutItems", default_factory=list, max_length=4)
    caravan_season_day: int = Field(alias="caravanSeasonDay", default=0, ge=0)
    recent_resales: dict[str, int] = Field(alias="recentResales", default_factory=dict)
    active_modifiers: list[str] = Field(alias="activeModifiers", default_factory=list, max_length=12)

    model_config = ConfigDict(populate_by_name=True)


class VillageConflict(BaseModel):
    """2-tier competing interest or dispute (`MAJOR` persistent civic issue or `EMERGENT` dynamic dispute)."""

    conflict_id: str = Field(alias="conflictId", min_length=1, max_length=64)
    scope: Literal["MAJOR", "EMERGENT"] = "MAJOR"
    title: str = Field(min_length=1, max_length=100)
    description: str = Field(min_length=1, max_length=240)
    category: Literal["RESOURCE", "ZONING", "PRICING", "RUMOR"] = "ZONING"
    side_a_label: str = Field(alias="sideALabel", min_length=1, max_length=64)
    side_b_label: str = Field(alias="sideBLabel", min_length=1, max_length=64)
    side_a_ids: list[str] = Field(alias="sideAIds", default_factory=list)
    side_b_ids: list[str] = Field(alias="sideBIds", default_factory=list)
    tension: int = Field(default=45, ge=0, le=100)
    status: Literal["DORMANT", "ACTIVE", "ESCALATING", "COMPROMISED", "RESOLVED"] = "ACTIVE"
    crisis_level: Literal["NORMAL", "TENSE", "ESCALATING", "OPEN_CONFLICT"] = Field(
        alias="crisisLevel", default="NORMAL"
    )
    is_open_conflict: bool = Field(alias="isOpenConflict", default=False)
    player_side: Literal["side_a", "side_b", "mediator"] | None = Field(alias="playerSide", default=None)
    winning_side: Literal["side_a", "side_b", "compromise"] | None = Field(alias="winningSide", default=None)
    policy_effect: str | None = Field(alias="policyEffect", default=None, max_length=200)
    policy_code: Literal[
        "PRICE_CAP",
        "PRICE_FLOOR",
        "STALL_TOLL_SHARE",
        "SHARED_RESOURCE_QUOTA",
        "PEACE_ACCORD_TRUCE",
        "RUMOR_ACCOUNTABILITY",
        "COMPROMISE_MODERATE",
    ] | None = Field(alias="policyCode", default=None)
    policy_affected_items: list[str] = Field(alias="policyAffectedItems", default_factory=list, max_length=12)
    policy_expires_day: int | None = Field(alias="policyExpiresDay", default=None)
    active_consequences: list[str] = Field(alias="activeConsequences", default_factory=list, max_length=8)
    vote_tallies: dict[str, int] = Field(alias="voteTallies", default_factory=dict)
    votes_by_villager: dict[str, str] = Field(alias="votesByVillager", default_factory=dict)
    last_player_lobby_day: int | None = Field(alias="lastPlayerLobbyDay", default=None)
    open_conflict_since_day: int | None = Field(alias="openConflictSinceDay", default=None)
    created_day: int = Field(alias="createdDay", ge=1, default=1)
    resolved_day: int | None = Field(alias="resolvedDay", default=None)
    resolution_note: str | None = Field(alias="resolutionNote", default=None, max_length=200)

    model_config = ConfigDict(populate_by_name=True)


class WorldContextBrief(BaseModel):
    """Compact live world context injected into Gemini 4 cognitive prompts (v2.1–v2.2)."""

    weather_condition: str = Field(alias="weatherCondition", default="SUNNY")
    weather_description: str = Field(alias="weatherDescription", default="")
    active_events: list[str] = Field(alias="activeEvents", default_factory=list)
    known_gossip: list[str] = Field(alias="knownGossip", default_factory=list)
    bulletin_headlines: list[str] = Field(alias="bulletinHeadlines", default_factory=list)
    relationship_summary: str | None = Field(alias="relationshipSummary", default=None)
    needs_summary: str | None = Field(alias="needsSummary", default=None)
    beliefs: list[str] = Field(default_factory=list)
    avoid_topics: list[str] = Field(alias="avoidTopics", default_factory=list)
    freshness_hook: str | None = Field(alias="freshnessHook", default=None)
    inventory_summary: str | None = Field(alias="inventorySummary", default=None)
    gold_balance: int | None = Field(alias="goldBalance", default=None)
    core_interests: list[str] = Field(alias="coreInterests", default_factory=list)
    wants: list[str] = Field(default_factory=list)
    active_conflicts: list[str] = Field(alias="activeConflicts", default_factory=list)
    market_summary: str | None = Field(alias="marketSummary", default=None)
    emotion_summary: str | None = Field(alias="emotionSummary", default=None)
    active_consequences: list[str] = Field(alias="activeConsequences", default_factory=list)
    reputation_summary: str | None = Field(alias="reputationSummary", default=None)
    active_projects: list[str] = Field(alias="activeProjects", default_factory=list)
    alliance_summary: str | None = Field(alias="allianceSummary", default=None)
    craft_mastery_summary: str | None = Field(alias="craftMasterySummary", default=None)
    steward_summary: str | None = Field(alias="stewardSummary", default=None)
    fair_champion_summary: str | None = Field(alias="fairChampionSummary", default=None)
    wealth_standing_summary: str | None = Field(alias="wealthStandingSummary", default=None)
    recent_meal_summary: str | None = Field(alias="recentMealSummary", default=None)
    economy_status_summary: str | None = Field(alias="economyStatusSummary", default=None)

    model_config = ConfigDict(populate_by_name=True)


class ConversationReaction(BaseModel):
    """Structured single-call Gemini 4 Player-to-NPC reaction (reply + mood, attitude, beliefs, conflicts & plan)."""

    reply: str = Field(min_length=1, max_length=400)
    mood: str | None = Field(default=None, max_length=32)
    schedule_change: ScheduleMutation | None = Field(alias="scheduleChange", default=None)
    affinity_delta: int = Field(alias="affinityDelta", default=0, ge=-15, le=15)
    trust_delta: int = Field(alias="trustDelta", default=0, ge=-10, le=10)
    belief_update: BeliefUpdate | None = Field(alias="beliefUpdate", default=None)
    proposed_event: EventProposal | None = Field(alias="proposedEvent", default=None)
    conflict_id: str | None = Field(alias="conflictId", default=None, max_length=64)
    tension_delta: int = Field(alias="tensionDelta", default=0, ge=-20, le=20)
    goal_update: GoalUpdate | None = Field(alias="goalUpdate", default=None)
    proposed_conflict: ConflictProposal | None = Field(alias="proposedConflict", default=None)
    stance_shift: StanceShift | None = Field(alias="stanceShift", default=None)
    third_party_deltas: list[dict[str, Any]] = Field(alias="thirdPartyDeltas", default_factory=list, max_length=8)

    model_config = ConfigDict(populate_by_name=True)


class NpcConversationOutcome(BaseModel):
    """Structured single-call outcome for both participants at the end of an NPC-to-NPC chat."""

    v1_mood: str | None = Field(alias="v1Mood", default=None, max_length=32)
    v1_schedule_change: ScheduleMutation | None = Field(alias="v1ScheduleChange", default=None)
    v2_mood: str | None = Field(alias="v2Mood", default=None, max_length=32)
    v2_schedule_change: ScheduleMutation | None = Field(alias="v2ScheduleChange", default=None)
    affinity_delta: int = Field(alias="affinityDelta", default=0, ge=-15, le=15)
    trust_delta: int = Field(alias="trustDelta", default=0, ge=-10, le=10)
    v1_to_v2_affinity_delta: int | None = Field(alias="v1ToV2AffinityDelta", default=None, ge=-15, le=15)
    v2_to_v1_affinity_delta: int | None = Field(alias="v2ToV1AffinityDelta", default=None, ge=-15, le=15)
    v1_to_v2_trust_delta: int | None = Field(alias="v1ToV2TrustDelta", default=None, ge=-10, le=10)
    v2_to_v1_trust_delta: int | None = Field(alias="v2ToV1TrustDelta", default=None, ge=-10, le=10)
    v1_belief_update: BeliefUpdate | None = Field(alias="v1BeliefUpdate", default=None)
    v2_belief_update: BeliefUpdate | None = Field(alias="v2BeliefUpdate", default=None)
    proposed_event: EventProposal | None = Field(alias="proposedEvent", default=None)
    conflict_id: str | None = Field(alias="conflictId", default=None, max_length=64)
    tension_delta: int = Field(alias="tensionDelta", default=0, ge=-20, le=20)
    v1_goal_update: GoalUpdate | None = Field(alias="v1GoalUpdate", default=None)
    v2_goal_update: GoalUpdate | None = Field(alias="v2GoalUpdate", default=None)
    proposed_conflict: ConflictProposal | None = Field(alias="proposedConflict", default=None)
    v1_stance_shift: StanceShift | None = Field(alias="v1StanceShift", default=None)
    v2_stance_shift: StanceShift | None = Field(alias="v2StanceShift", default=None)
    v1_secret_grudge: bool = Field(alias="v1SecretGrudge", default=False)
    v2_secret_grudge: bool = Field(alias="v2SecretGrudge", default=False)

    model_config = ConfigDict(populate_by_name=True)


class NextDaySchedulePlan(BaseModel):
    """Structured Next-Day Re-Planning output (`PLAN_DAILY_ROUTINE`) normalized onto [0, 1440)."""

    blocks: list[ScheduleBlock] = Field(default_factory=list, max_length=16)
    reflection: str = Field(min_length=1, max_length=240)
    proposed_event: EventProposal | None = Field(alias="proposedEvent", default=None)

    model_config = ConfigDict(populate_by_name=True)


class VillagerNeeds(BaseModel):
    """Deterministic Sims-style villager well-being meters (0..100)."""

    energy: int = Field(default=85, ge=0, le=100)
    hunger: int = Field(default=80, ge=0, le=100)
    social: int = Field(default=75, ge=0, le=100)
    inspiration: int = Field(default=70, ge=0, le=100)

    model_config = ConfigDict(populate_by_name=True)


class WeatherState(BaseModel):
    """Current Willowbrook weather state driving visuals, multi-day weather fronts, and indoor-shelter rerouting."""

    condition: WeatherType = WeatherType.SUNNY
    temperature_c: int = Field(alias="temperatureC", default=22, ge=-5, le=45)
    description: str = Field(default="Warm sunshine drifts across Willowbrook.", max_length=160)
    changed_at_minute: int = Field(alias="changedAtMinute", default=360, ge=0, le=1439)
    next_change_minute: int = Field(alias="nextChangeMinute", default=720, ge=0, le=1440)
    front_name: str | None = Field(alias="frontName", default=None, max_length=64)
    front_days_remaining: int = Field(alias="frontDaysRemaining", default=0, ge=0, le=3)

    model_config = ConfigDict(populate_by_name=True)


class RelationshipEdge(BaseModel):
    """Pairwise affinity & trust between two entities with optional asymmetric directed views (v2.15).

    `affinity`/`trust`/`label`/`hostility_tier` hold the symmetric average for backward compatibility.
    When an interaction affects one side more than the other, `forward_*` (`source_id -> target_id`)
    and `reverse_*` (`target_id -> source_id`) capture each entity's independent feeling.
    """

    source_id: str = Field(alias="sourceId", min_length=1, max_length=64)
    target_id: str = Field(alias="targetId", min_length=1, max_length=64)
    affinity: int = Field(default=20, ge=-100, le=100)
    trust: int = Field(default=35, ge=0, le=100)
    label: str = Field(default="Acquaintance", max_length=32)
    hostility_tier: Literal["NORMAL", "RIVAL", "HOSTILE"] = Field(alias="hostilityTier", default="NORMAL")
    forward_affinity: int | None = Field(alias="forwardAffinity", default=None, ge=-100, le=100)
    reverse_affinity: int | None = Field(alias="reverseAffinity", default=None, ge=-100, le=100)
    forward_trust: int | None = Field(alias="forwardTrust", default=None, ge=0, le=100)
    reverse_trust: int | None = Field(alias="reverseTrust", default=None, ge=0, le=100)
    forward_label: str | None = Field(alias="forwardLabel", default=None, max_length=32)
    reverse_label: str | None = Field(alias="reverseLabel", default=None, max_length=32)
    forward_grudge_hidden: bool = Field(alias="forwardGrudgeHidden", default=False)
    reverse_grudge_hidden: bool = Field(alias="reverseGrudgeHidden", default=False)
    interactions: int = Field(default=0, ge=0)
    last_gossip: str | None = Field(alias="lastGossip", default=None, max_length=200)

    model_config = ConfigDict(populate_by_name=True)


class WorldEvent(BaseModel):
    """Dynamic or director-injected village event (festival, storm, traveling merchant, rumor)."""

    event_id: str = Field(alias="eventId", min_length=1, max_length=64)
    title: str = Field(min_length=1, max_length=100)
    description: str = Field(min_length=1, max_length=240)
    kind: Literal["FESTIVAL", "WEATHER", "MERCHANT", "RUMOR", "DIRECTOR"] = "DIRECTOR"
    zone_id: ZoneId = Field(alias="zoneId", default=ZoneId.TOWN_SQUARE)
    day: int = Field(ge=1, default=1)
    start_minute: int = Field(alias="startMinute", ge=0, le=1439, default=360)
    end_minute: int = Field(alias="endMinute", ge=1, le=1440, default=1320)
    created_by: str = Field(alias="createdBy", default="village", max_length=120)
    active: bool = True

    model_config = ConfigDict(populate_by_name=True)


class BulletinPost(BaseModel):
    """SAIF-sanitized notice pinned to the Town Square Village Bulletin Board."""

    post_id: str = Field(alias="postId", min_length=1, max_length=64)
    author: str = Field(min_length=1, max_length=120)
    title: str = Field(min_length=1, max_length=80)
    body: str = Field(min_length=1, max_length=280)
    zone_id: ZoneId = Field(alias="zoneId", default=ZoneId.TOWN_SQUARE)
    day: int = Field(ge=1, default=1)
    game_minute: int = Field(alias="gameMinute", ge=0, le=1439, default=360)
    read_by: list[str] = Field(alias="readBy", default_factory=list)
    created_at: str = Field(
        alias="createdAt",
        default_factory=lambda: datetime.now(tz=UTC).isoformat(),
    )

    model_config = ConfigDict(populate_by_name=True)


class ChronicleEdition(BaseModel):
    """Automated morning edition of The Willowbrook Chronicle summarizing the prior day."""

    day: int = Field(ge=1)
    headline: str = Field(min_length=1, max_length=160)
    subheadline: str | None = Field(default=None, max_length=220)
    summary: str = Field(min_length=1, max_length=650)
    highlights: list[str] = Field(default_factory=list, max_length=6)
    weather_summary: str = Field(alias="weatherSummary", default="Mild village weather", max_length=120)
    dialogue_count: int | None = Field(alias="dialogueCount", default=None, ge=0)
    style: Literal["STANDARD", "TABLOID"] = "STANDARD"
    created_at: str = Field(
        alias="createdAt",
        default_factory=lambda: datetime.now(tz=UTC).isoformat(),
    )

    model_config = ConfigDict(populate_by_name=True)


class VillageItemSpec(BaseModel):
    """Catalog metadata for tradeable Willowbrook goods."""

    item_id: str = Field(alias="itemId", min_length=1, max_length=48)
    name: str = Field(min_length=1, max_length=64)
    icon: str = Field(min_length=1, max_length=8)
    description: str = Field(min_length=1, max_length=160)
    producer_zone: ZoneId = Field(alias="producerZone")
    preferred_by: list[str] = Field(alias="preferredBy", default_factory=list)

    model_config = ConfigDict(populate_by_name=True)


class VillageQuest(BaseModel):
    """Emergent village errand / gift delivery mini-quest."""

    quest_id: str = Field(alias="questId", min_length=1, max_length=64)
    title: str = Field(min_length=1, max_length=100)
    description: str = Field(min_length=1, max_length=240)
    giver_id: str = Field(alias="giverId", min_length=1, max_length=64)
    target_villager_id: str = Field(alias="targetVillagerId", min_length=1, max_length=64)
    required_item_id: str = Field(alias="requiredItemId", min_length=1, max_length=48)
    reward_item_id: str = Field(alias="rewardItemId", min_length=1, max_length=48)
    status: Literal["OPEN", "ACTIVE", "COMPLETED"] = "OPEN"
    created_day: int = Field(alias="createdDay", ge=1, default=1)
    completed_day: int | None = Field(alias="completedDay", default=None)

    model_config = ConfigDict(populate_by_name=True)


class PlayerAvatarState(BaseModel):
    """Playable visitor avatar state on the 32x24 village grid."""

    position: TileCoord = Field(default_factory=lambda: TileCoord(x=15, y=12))
    path: list[TileCoord] = Field(default_factory=list)
    current_zone: ZoneId = Field(alias="currentZone", default=ZoneId.TOWN_SQUARE)
    facing: Literal["up", "down", "left", "right"] = "down"
    gold: int = Field(default=100, ge=0)
    reputation: int = Field(default=65, ge=0, le=100)
    inventory: dict[str, int] = Field(default_factory=dict)
    last_bell_minute: int = Field(alias="lastBellMinute", default=-1000)
    daily_action_day: int = Field(alias="dailyActionDay", default=1, ge=1)
    daily_action_counts: dict[str, int] = Field(alias="dailyActionCounts", default_factory=dict)
    live_rel_delta_day: int = Field(alias="liveRelDeltaDay", default=1, ge=1)
    live_aff_delta_by_villager: dict[str, int] = Field(alias="liveAffDeltaByVillager", default_factory=dict)
    live_trust_delta_by_villager: dict[str, int] = Field(alias="liveTrustDeltaByVillager", default_factory=dict)

    model_config = ConfigDict(populate_by_name=True)


class AgentFeedbackItem(BaseModel):
    """Structured bug report or feature suggestion filed by an external AI agent or human tester."""

    feedback_id: str = Field(alias="feedbackId", min_length=1, max_length=64)
    kind: Literal["BUG_REPORT", "FEATURE_SUGGESTION"]
    severity: Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"] = "MEDIUM"
    title: str = Field(min_length=1, max_length=120)
    description: str = Field(min_length=1, max_length=800)
    repro_steps: list[str] = Field(alias="reproSteps", default_factory=list, max_length=10)
    expected_behavior: str | None = Field(alias="expectedBehavior", default=None, max_length=300)
    actual_behavior: str | None = Field(alias="actualBehavior", default=None, max_length=300)
    author: str = Field(min_length=1, max_length=120)
    world_day: int = Field(alias="worldDay", ge=1, default=1)
    game_minute: int = Field(alias="gameMinute", ge=0, le=1439, default=360)
    status: Literal["OPEN", "ACKNOWLEDGED"] = "OPEN"
    created_at: str = Field(
        alias="createdAt",
        default_factory=lambda: datetime.now(tz=UTC).isoformat(),
    )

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
    emotion_valence: int = Field(alias="emotionValence", default=15, ge=-100, le=100)
    emotion_drivers: list[str] = Field(alias="emotionDrivers", default_factory=list, max_length=4)
    active_conversation_id: str | None = Field(alias="activeConversationId", default=None)
    speech_bubble: str | None = Field(alias="speechBubble", default=None, max_length=240)
    schedule: list[ScheduleBlock] = Field(default_factory=list)
    last_conversation_minute: int = Field(alias="lastConversationMinute", default=-1000)
    last_active_day: int = Field(alias="lastActiveDay", default=0, ge=0)
    core_memories: list[str] = Field(alias="coreMemories", default_factory=list, max_length=12)
    needs: VillagerNeeds = Field(default_factory=VillagerNeeds)
    gold: int = Field(default=80, ge=0)
    reputation: int = Field(default=65, ge=0, le=100)
    craft_xp: int = Field(alias="craftXp", default=0, ge=0)
    season_craft_xp: int = Field(alias="seasonCraftXp", default=0, ge=0)
    craft_mastery_tier: Literal["APPRENTICE", "JOURNEYMAN", "MASTER", "GRANDMASTER"] = Field(
        alias="craftMasteryTier", default="APPRENTICE"
    )
    shop_condition: int = Field(alias="shopCondition", default=100, ge=0, le=100)
    clothing_wear: int = Field(alias="clothingWear", default=100, ge=0, le=100)
    last_crafted_day: int = Field(alias="lastCraftedDay", default=0, ge=0)
    daily_xp_day: int = Field(alias="dailyXpDay", default=1, ge=1)
    daily_xp_earned: int = Field(alias="dailyXpEarned", default=0, ge=0)
    daily_meal_xp_earned: int = Field(alias="dailyMealXpEarned", default=0, ge=0)
    last_shopping_detour_minute: int = Field(alias="lastShoppingDetourMinute", default=-1000)
    shopping_target_seller_id: str | None = Field(alias="shoppingTargetSellerId", default=None, max_length=64)
    shopping_target_item_id: str | None = Field(alias="shoppingTargetItemId", default=None, max_length=48)
    inventory: dict[str, int] = Field(default_factory=dict)
    known_gossip: list[str] = Field(alias="knownGossip", default_factory=list, max_length=8)
    beliefs: list[VillagerBelief] = Field(default_factory=list, max_length=12)
    core_interests: list[str] = Field(alias="coreInterests", default_factory=list, max_length=4)
    wants: list[VillagerWant] = Field(default_factory=list, max_length=6)
    last_hunger_detour_minute: int = Field(alias="lastHungerDetourMinute", default=-1000)
    last_meal_note: str | None = Field(alias="lastMealNote", default=None, max_length=160)
    daily_action_day: int = Field(alias="dailyActionDay", default=1, ge=1)
    daily_action_counts: dict[str, int] = Field(alias="dailyActionCounts", default_factory=dict)

    model_config = ConfigDict(populate_by_name=True)


class DialogueTurn(BaseModel):
    turn_id: str = Field(alias="turnId", min_length=1)
    conversation_id: str = Field(alias="conversationId", min_length=1)
    speaker_id: str = Field(alias="speakerId", min_length=1)
    speaker_name: str = Field(alias="speakerName", min_length=1)
    listener_id: str = Field(alias="listenerId", min_length=1)
    group_participants: list[str] | None = Field(alias="groupParticipants", default=None)
    text: str = Field(min_length=1, max_length=600)
    game_day: int | None = Field(alias="gameDay", default=None)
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


class CooperativeProject(BaseModel):
    """v2.9 Cooperative Village Guild Project pooling craft goods & construction wages."""

    project_id: str = Field(alias="projectId", min_length=1, max_length=64)
    title: str = Field(min_length=1, max_length=100)
    description: str = Field(min_length=1, max_length=240)
    target_points: int = Field(alias="targetPoints", ge=1, default=14)
    progress_points: int = Field(alias="progressPoints", ge=0, default=0)
    required_items: list[str] = Field(alias="requiredItems", default_factory=list)
    lead_builder_id: str = Field(alias="leadBuilderId", min_length=1, max_length=64)
    contributors: list[str] = Field(default_factory=list)
    contributor_points: dict[str, int] = Field(alias="contributorPoints", default_factory=dict)
    status: Literal["ACTIVE", "COMPLETED"] = "ACTIVE"
    completed_day: int | None = Field(alias="completedDay", default=None)
    reward_buff: str = Field(alias="rewardBuff", default="+4 village civic pride & trade harmony")
    last_npc_contrib_minute: int = Field(alias="lastNpcContribMinute", default=-1000)

    model_config = ConfigDict(populate_by_name=True)


class AlliancePact(BaseModel):
    """v2.10 Village Coalition / Alliance formed by close friends sharing civic causes or guild builds."""

    alliance_id: str = Field(alias="allianceId", min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=80)
    member_ids: list[str] = Field(alias="memberIds", default_factory=list)
    formed_day: int = Field(alias="formedDay", ge=1, default=1)
    shared_cause: str = Field(alias="sharedCause", min_length=1, max_length=140)
    discount_pct: int = Field(alias="discountPct", default=10, ge=0, le=25)

    model_config = ConfigDict(populate_by_name=True)


class StewardTerm(BaseModel):
    """v2.11 Elected Village Steward term (Day 5 Democratic Election) enacting a 5-day civic policy."""

    steward_id: str = Field(alias="stewardId", min_length=1, max_length=64)
    steward_name: str = Field(alias="stewardName", min_length=1, max_length=64)
    elected_day: int = Field(alias="electedDay", ge=1, default=5)
    policy_code: Literal["FAIR_TRADE_REBATE", "HARVEST_FESTIVAL_SPIRIT", "ARTISAN_APPRENTICE_GRANT"] = Field(
        alias="policyCode"
    )
    policy_title: str = Field(alias="policyTitle", min_length=1, max_length=80)
    policy_effect: str = Field(alias="policyEffect", min_length=1, max_length=180)
    vote_tallies: dict[str, int] = Field(alias="voteTallies", default_factory=dict)
    endorsed_candidate_id: str | None = Field(alias="endorsedCandidateId", default=None)

    model_config = ConfigDict(populate_by_name=True)


class StewardEndorseRequest(BaseModel):
    candidate_id: str = Field(alias="candidateId", min_length=1, max_length=64)

    model_config = ConfigDict(populate_by_name=True)


class CommunityLoan(BaseModel):
    """v2.12 Zero-interest cooperative neighbor micro-loan preserving exact village coin conservation."""

    loan_id: str = Field(alias="loanId", min_length=1, max_length=64)
    lender_id: str = Field(alias="lenderId", min_length=1, max_length=64)
    borrower_id: str = Field(alias="borrowerId", min_length=1, max_length=64)
    amount_gold: int = Field(alias="amountGold", ge=1, le=50, default=20)
    interest_gold: int = Field(alias="interestGold", ge=0, le=20, default=0)
    issued_day: int = Field(alias="issuedDay", ge=1, default=1)
    overdue_warned_day: int | None = Field(alias="overdueWarnedDay", default=None)
    repaid_day: int | None = Field(alias="repaidDay", default=None)
    status: Literal["ACTIVE", "REPAID", "DEFAULTED"] = "ACTIVE"

    model_config = ConfigDict(populate_by_name=True)


class TradeCredit(BaseModel):
    """v2.29 Short-term (2-day) supplier trade credit ('on tab') between high-trust villagers."""

    credit_id: str = Field(alias="creditId", min_length=1, max_length=64)
    seller_id: str = Field(alias="sellerId", min_length=1, max_length=64)
    buyer_id: str = Field(alias="buyerId", min_length=1, max_length=64)
    item_id: str = Field(alias="itemId", min_length=1, max_length=48)
    quantity: int = Field(ge=1, default=1)
    amount_gold: int = Field(alias="amountGold", ge=1)
    issued_day: int = Field(alias="issuedDay", ge=1, default=1)
    due_day: int = Field(alias="dueDay", ge=1, default=3)
    repaid_day: int | None = Field(alias="repaidDay", default=None)
    status: Literal["ACTIVE", "REPAID", "DEFAULTED"] = "ACTIVE"

    model_config = ConfigDict(populate_by_name=True)


class HarvestFairResult(BaseModel):
    """v2.12 Day 7 Seasonal Harvest Fair & Artisan Contest winners."""

    day: int = Field(ge=1, default=7)
    culinary_champion_id: str = Field(alias="culinaryChampionId", min_length=1, max_length=64)
    culinary_champion_name: str = Field(alias="culinaryChampionName", min_length=1, max_length=64)
    artisan_champion_id: str = Field(alias="artisanChampionId", min_length=1, max_length=64)
    artisan_champion_name: str = Field(alias="artisanChampionName", min_length=1, max_length=64)
    summary: str = Field(min_length=1, max_length=220)

    model_config = ConfigDict(populate_by_name=True)


class ProjectContributeRequest(BaseModel):
    item_id: str | None = Field(alias="itemId", default=None, max_length=48)
    gold_amount: int = Field(alias="goldAmount", default=0, ge=0, le=100)

    model_config = ConfigDict(populate_by_name=True)


class WorldSnapshot(BaseModel):
    world_id: str = Field(alias="worldId", default="willowbrook-v1")
    run_id: str = Field(alias="runId", default="run-legacy")
    saved_seq: int = Field(alias="savedSeq", default=0, ge=0)
    writer_id: str | None = Field(alias="writerId", default=None)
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
    weather: WeatherState = Field(default_factory=WeatherState)
    player_avatar: PlayerAvatarState = Field(alias="playerAvatar", default_factory=PlayerAvatarState)
    relationships: list[RelationshipEdge] = Field(default_factory=list)
    active_events: list[WorldEvent] = Field(alias="activeEvents", default_factory=list)
    bulletin_board: list[BulletinPost] = Field(alias="bulletinBoard", default_factory=list)
    quests: list[VillageQuest] = Field(default_factory=list)
    chronicle: list[ChronicleEdition] = Field(default_factory=list)
    recent_feedback: list[AgentFeedbackItem] = Field(alias="recentFeedback", default_factory=list)
    market: MarketState = Field(default_factory=MarketState)
    conflicts: list[VillageConflict] = Field(default_factory=list)
    projects: list[CooperativeProject] = Field(default_factory=list)
    alliances: list[AlliancePact] = Field(default_factory=list)
    steward: StewardTerm | None = None
    community_loans: list[CommunityLoan] = Field(alias="communityLoans", default_factory=list)
    trade_credits: list[TradeCredit] = Field(alias="tradeCredits", default_factory=list)
    wholesale_history: dict[str, int] = Field(alias="wholesaleHistory", default_factory=dict)
    harvest_fair: HarvestFairResult | None = Field(alias="harvestFair", default=None)
    artisan_champion_id: str | None = Field(alias="artisanChampionId", default=None)
    artisan_champion_name: str | None = Field(alias="artisanChampionName", default=None)
    artisan_champion_day: int | None = Field(alias="artisanChampionDay", default=None)
    artisan_champion_history: list[str] = Field(alias="artisanChampionHistory", default_factory=list, max_length=6)
    fair_culinary_history: list[str] = Field(alias="fairCulinaryHistory", default_factory=list, max_length=6)
    fair_artisan_history: list[str] = Field(alias="fairArtisanHistory", default_factory=list, max_length=6)
    steward_history: list[str] = Field(alias="stewardHistory", default_factory=list, max_length=12)
    day_weather_counts: dict[str, int] = Field(alias="dayWeatherCounts", default_factory=dict)
    day_dialogue_count: int = Field(alias="dayDialogueCount", default=0, ge=0)
    last_autonomous_vote_day: int | None = Field(alias="lastAutonomousVoteDay", default=None)
    player_daily_action_limits: dict[str, int] = Field(alias="playerDailyActionLimits", default_factory=dict)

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


class PlayerMoveRequest(BaseModel):
    """Move playable visitor avatar by tile coordinates, target zone, or 1-tile directional step."""

    x: int | None = Field(default=None, ge=0, lt=MAP_WIDTH)
    y: int | None = Field(default=None, ge=0, lt=MAP_HEIGHT)
    zone_id: ZoneId | None = Field(alias="zoneId", default=None)
    direction: Literal["up", "down", "left", "right"] | None = None

    model_config = ConfigDict(populate_by_name=True)

    @model_validator(mode="after")
    def _validate_target(self) -> PlayerMoveRequest:
        has_xy = self.x is not None and self.y is not None
        if not (has_xy or self.zone_id is not None or self.direction is not None):
            raise ValueError("Provide (x, y), zoneId, or direction to move player avatar")
        return self


class GiftRequest(BaseModel):
    item_id: str = Field(alias="itemId", min_length=1, max_length=48)
    note: str | None = Field(default=None, max_length=160)

    model_config = ConfigDict(populate_by_name=True)


class GiftResponse(BaseModel):
    villager_id: str = Field(alias="villagerId")
    item_id: str = Field(alias="itemId")
    affinity: int
    trust: int
    relationship_label: str = Field(alias="relationshipLabel")
    reaction_text: str = Field(alias="reactionText")
    player_inventory: dict[str, int] = Field(alias="playerInventory")

    model_config = ConfigDict(populate_by_name=True)


class BulletinPostRequest(BaseModel):
    title: str = Field(min_length=1, max_length=80)
    body: str = Field(min_length=1, max_length=280)
    zone_id: ZoneId = Field(alias="zoneId", default=ZoneId.TOWN_SQUARE)

    model_config = ConfigDict(populate_by_name=True)


class WorldEventRequest(BaseModel):
    title: str = Field(min_length=1, max_length=100)
    description: str = Field(min_length=1, max_length=240)
    kind: Literal["FESTIVAL", "WEATHER", "MERCHANT", "RUMOR", "DIRECTOR"] = "DIRECTOR"
    zone_id: ZoneId = Field(alias="zoneId", default=ZoneId.TOWN_SQUARE)
    duration_minutes: int = Field(alias="durationMinutes", default=120, ge=30, le=360)
    weather_override: WeatherType | None = Field(alias="weatherOverride", default=None)
    start_minute: int | None = Field(alias="startMinute", default=None, ge=0, le=1439)
    scheduled_day: Literal["current", "next"] = Field(alias="scheduledDay", default="current")

    model_config = ConfigDict(populate_by_name=True)


class WeatherUpdateRequest(BaseModel):
    condition: WeatherType
    description: str | None = Field(default=None, max_length=160)


class MarketTradeRequest(BaseModel):
    villager_id: str = Field(alias="villagerId", min_length=1, max_length=64)
    item_id: str = Field(alias="itemId", min_length=1, max_length=48)
    quantity: int = Field(default=1, ge=1, le=5)
    note: str | None = Field(default=None, max_length=160)

    model_config = ConfigDict(populate_by_name=True)


class ConflictMediateRequest(BaseModel):
    stance: Literal["compromise", "side_a", "side_b"] = "compromise"
    note: str = Field(min_length=1, max_length=240)

    model_config = ConfigDict(populate_by_name=True)


class AgentFeedbackRequest(BaseModel):
    kind: Literal["BUG_REPORT", "FEATURE_SUGGESTION"]
    severity: Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"] = "MEDIUM"
    title: str = Field(min_length=1, max_length=120)
    description: str = Field(min_length=1, max_length=800)
    repro_steps: list[str] = Field(alias="reproSteps", default_factory=list, max_length=10)
    expected_behavior: str | None = Field(alias="expectedBehavior", default=None, max_length=300)
    actual_behavior: str | None = Field(alias="actualBehavior", default=None, max_length=300)

    model_config = ConfigDict(populate_by_name=True)


class AgentAffordance(BaseModel):
    """Describes a legal action an external AI agent can invoke right now."""

    action: str
    method: Literal["GET", "POST"]
    endpoint: str
    description: str
    example_payload: dict[str, Any] | None = Field(alias="examplePayload", default=None)

    model_config = ConfigDict(populate_by_name=True)


class AgentObservation(BaseModel):
    """Single-call complete observation bundle for external AI player / QA agents."""

    api_version: str = Field(alias="apiVersion", default="2.0")
    observed_at: str = Field(
        alias="observedAt",
        default_factory=lambda: datetime.now(tz=UTC).isoformat(),
    )
    snapshot: WorldSnapshot
    item_catalog: list[VillageItemSpec] = Field(alias="itemCatalog", default_factory=list)
    nearby_villager_ids: list[str] = Field(alias="nearbyVillagerIds", default_factory=list)
    villager_distances: dict[str, int] = Field(alias="villagerDistances", default_factory=dict)
    sleeping_villager_ids: list[str] = Field(alias="sleepingVillagerIds", default_factory=list)
    affordances: list[AgentAffordance] = Field(default_factory=list)

    model_config = ConfigDict(populate_by_name=True)


class AgentHistoryPayload(BaseModel):
    """Structured telemetry export bundle for 1-click live playtest analysis (`GET /api/v1/agent/history`)."""

    world_id: str = Field(alias="worldId")
    day: int = Field(ge=1)
    game_minute: int = Field(alias="gameMinute", ge=0, le=1439)
    dialogue: list[DialogueTurn] = Field(default_factory=list)
    active_events: list[WorldEvent] = Field(alias="activeEvents", default_factory=list)
    chronicle: list[ChronicleEdition] = Field(default_factory=list)
    relationships: list[RelationshipEdge] = Field(default_factory=list)
    adapted_schedules: dict[str, list[ScheduleBlock]] = Field(alias="adaptedSchedules", default_factory=dict)
    beliefs_by_villager: dict[str, list[VillagerBelief]] = Field(alias="beliefsByVillager", default_factory=dict)
    core_memories_by_villager: dict[str, list[str]] = Field(alias="coreMemoriesByVillager", default_factory=dict)
    market: MarketState = Field(default_factory=MarketState)
    conflicts: list[VillageConflict] = Field(default_factory=list)
    gold_by_villager: dict[str, int] = Field(alias="goldByVillager", default_factory=dict)
    wants_by_villager: dict[str, list[VillagerWant]] = Field(alias="wantsByVillager", default_factory=dict)
    exported_at: str = Field(
        alias="exportedAt",
        default_factory=lambda: datetime.now(tz=UTC).isoformat(),
    )

    model_config = ConfigDict(populate_by_name=True)


class AgentActionRequest(BaseModel):
    """Unified headless action envelope for external AI agents playing World-Sim."""

    action: Literal[
        "control",
        "move",
        "ring_bell",
        "chat",
        "gift",
        "buy",
        "sell",
        "mediate_conflict",
        "post_bulletin",
        "inject_event",
        "set_weather",
        "accept_quest",
        "complete_quest",
        "submit_feedback",
        "step_ticks",
        "reset",
    ]
    params: dict[str, Any] = Field(default_factory=dict)


class AgentActionResult(BaseModel):
    ok: bool = True
    action: str
    summary: str
    data: dict[str, Any] = Field(default_factory=dict)
    observation: AgentObservation | None = None
