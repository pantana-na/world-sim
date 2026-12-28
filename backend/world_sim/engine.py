"""Deterministic Village Simulation Engine decoupled from async Gemini 4 Hydrogen cognition."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import uuid
from collections import deque
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from statistics import median
from typing import Any

from agents.village_agent.agent import CognitiveDegradedError, VillageCognitiveClient
from agents.village_agent.guardrails import (
    GuardrailBlockedError,
    before_agent_callback,
    inspect_for_memory_poisoning,
)
from world_sim.audit_log import DetailedAuditLogger, build_noop_audit_logger, new_run_id
from world_sim.civic_dynamics import (
    active_champion_ids,
    align_relationships_with_conflicts,
    apply_daily_reputation_equilibrium,
    apply_llm_generated_scenario,
    compute_emotion_objective_behavior_detour,
    compute_holistic_emotion,
    evaluate_trade_relationship_policy,
    execute_conflict_lobbying_or_town_vote,
    generate_dynamic_scenario_fallback,
    has_active_policy,
    maybe_dissolve_broken_alliances,
    maybe_form_village_alliances,
    maybe_run_autonomous_town_vote,
    run_village_steward_election,
    sync_conflict_crisis_and_consequences,
    thaw_peaceful_rivalries,
)
from world_sim.config_loader import load_reset_default_speed
from world_sim.living_world import (
    CRAFT_INPUT_RECIPES,
    ITEM_BY_ID,
    ITEM_CATALOG,
    WEATHER_DESCRIPTIONS,
    adjust_directed_relationship,
    adjust_relationship,
    apply_valence_boost,
    apply_weather_shelter,
    build_agent_affordances,
    build_chronicle_edition,
    canonical_pair,
    compute_weather_transition,
    create_initial_bulletin,
    create_initial_player_avatar,
    create_initial_quests,
    create_initial_relationships,
    create_scheduled_festival_event,
    extract_overused_topics,
    friendly_entity_name,
    get_directed_affinity,
    get_directed_trust,
    hostility_tier_for_affinity,
    lookup_directed_affinity,
    lookup_directed_trust,
    maybe_apply_need_detour,
    new_id,
    pick_freshness_hook,
    produce_villager_work_item,
    prune_stale_beliefs,
    relationship_archetype,
    relationship_label,
    seed_villager_inventories,
    tick_villager_needs,
    truncate_clean,
    upsert_villager_belief,
)
from world_sim.market_and_conflicts import (
    BASE_ITEM_PRICES,
    apply_conflict_tension_delta,
    apply_daily_craft_xp_decay,
    apply_daily_fiscal_policy_and_sinks,
    apply_daily_upkeep_and_shocks,
    apply_goal_update,
    apply_stance_shift,
    archive_stale_emergent_conflicts,
    award_craft_xp,
    collect_sales_tax,
    compute_item_demand_urgency,
    compute_opposing_faction_friction,
    consume_villager_daily_items,
    contribute_to_project,
    create_emergent_conflict,
    create_initial_conflicts,
    create_initial_market,
    create_initial_projects,
    current_sales_tax_rate,
    decay_market_demand,
    evaluate_villager_wants,
    execute_coin_trade,
    execute_shopping_errand,
    maybe_award_seasonal_craft_champion,
    maybe_celebrate_villager_birthday,
    maybe_evaluate_organic_stance_shift,
    maybe_issue_or_repay_community_loan,
    maybe_npc_market_trade,
    maybe_post_villager_town_notice,
    maybe_schedule_shopping_errand,
    maybe_spawn_emergent_world_conflict,
    maybe_spawn_followup_guild_project,
    maybe_spawn_reconciliation_quest_and_thaw,
    maybe_spawn_traveling_caravan,
    maybe_villager_contribute_to_project,
    prune_wholesale_history,
    recompute_market_prices,
    run_eatery_wholesale_orders,
    run_seasonal_harvest_fair,
    seed_villager_economy_and_wants,
    settle_trade_credits,
    settle_villager_meal,
    summarize_conflicts_for_villager,
    summarize_market_for_prompt,
)
from world_sim.memory_bank import (
    MemoryBankClient,
    build_default_memory_bank_client,
    build_npc_chat_ltm_fact,
    normalize_memory_dedupe_key,
)
from world_sim.models import (
    MAX_DIALOGUE_TURNS,
    ActivityType,
    AgentFeedbackItem,
    AgentFeedbackRequest,
    AgentHistoryPayload,
    AgentObservation,
    AlliancePact,
    BeliefUpdate,
    BulletinPost,
    ChronicleEdition,
    CognitiveStatus,
    CommunityLoan,
    ConflictProposal,
    CooperativeProject,
    DialogueTurn,
    EventProposal,
    GiftResponse,
    HarvestFairResult,
    MarketState,
    MemoryEntry,
    PlayerAvatarState,
    PlayerChatResponse,
    RelationshipEdge,
    ScheduleBlock,
    ScheduleMutation,
    StewardTerm,
    TileCoord,
    TradeCredit,
    VillageConflict,
    VillageQuest,
    VillagerState,
    WeatherState,
    WeatherType,
    WorldContextBrief,
    WorldEvent,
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
PAIR_CONVERSATION_COOLDOWN_MINS = 300
MAX_CONCURRENT_CONVERSATIONS = 3
NPC_CONVERSATION_MIN_TURNS = 3
NPC_CONVERSATION_MAX_TURNS = 5
NPC_CONVERSATION_TURNS = 4
MAX_CACHED_DIALOGUE = 40
MAX_CACHED_MEMORIES_PER_VILLAGER = 40
REPO_IO_TIMEOUT_SEC = 5.0
RESET_IO_TIMEOUT_SEC = 60.0

PLAYER_DAILY_ACTION_LIMITS: dict[str, int] = {
    "conflict_side": 1,
    "conflict_mediate": 1,
    "chat": 8,  # Applies to legacy REST /chat; Vertex AI Gemini Live (/ws/live/*) has NO conversation count cap.
    "gift": 2,
    "market_trade": 4,
    "bulletin_post": 1,
    "project_contribute": 2,
    "ring_bell": 1,
    "quest_accept": 2,
    "quest_complete": 2,
    "inject_event": 2,
    "set_weather": 2,
}

LIVE_DAILY_AFFINITY_DELTA_CAP = 25
LIVE_DAILY_TRUST_DELTA_CAP = 25

VILLAGER_DAILY_ACTION_LIMITS: dict[str, int] = {
    "npc_chat": 4,
    "npc_trade": 3,
    "meal": 3,
    "project_contribute": 2,
    "bulletin_post": 1,
    "emergent_conflict": 1,
    "stance_shift": 1,
    "gossip_spillover": 1,
    "loan_issue": 1,
}


class ActionLimitExceededError(Exception):
    """Raised when Rowan exceeds a per-game-day action quota (Req 9)."""

    def __init__(self, *, action: str, used: int, limit: int, resets_on_day: int, detail: str | None = None) -> None:
        self.action = action
        self.used = used
        self.limit = limit
        self.resets_on_day = resets_on_day
        self.detail = detail or (
            f"Daily limit reached for {action} ({used}/{limit} used today). Resets on Day {resets_on_day}."
        )
        super().__init__(self.detail)


class VillageSimulation:
    """Manages deterministic 2D village clock, movement, schedules, proximity & async dialogue."""

    def __init__(
        self,
        repository: WorldRepository | None = None,
        cognitive_client: VillageCognitiveClient | None = None,
        world_id: str = "willowbrook-v1",
        audit_logger: DetailedAuditLogger | None = None,
        reset_default_speed: int | None = None,
        memory_bank: MemoryBankClient | None = None,
    ) -> None:
        self.world_id = world_id
        self.repo: WorldRepository = repository or SqliteWorldRepository(":memory:")
        self.cognitive = cognitive_client or VillageCognitiveClient()
        self.audit: DetailedAuditLogger = audit_logger or build_noop_audit_logger()
        self.memory_bank: MemoryBankClient = (
            memory_bank if memory_bank is not None else build_default_memory_bank_client()
        )
        if self.audit.enabled and self.cognitive.on_llm_call is None:
            self.cognitive.on_llm_call = self.audit.record_llm_call
        self._reset_default_speed: int = (
            reset_default_speed if reset_default_speed in (0, 1, 2, 4) else load_reset_default_speed(os.environ)
        )
        self.writer_id: str = f"{os.getenv('K_REVISION', 'local')}-{uuid.uuid4().hex[:8]}"
        self.run_id: str = new_run_id()
        self._saved_seq: int = 0
        self._shutting_down: bool = False
        self._resetting: bool = False
        self._pending_econ_memories: list[tuple[str, str, int, str]] = []
        self._last_freshness_hook_by_villager: dict[str, str] = {}
        self._season_refresh_keep_active: bool = False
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
        self._last_pair_conversation_minute: dict[tuple[str, str], int] = {}
        self._pending_replan_day: int | None = None
        self._day_weather_counts: dict[WeatherType, int] = {}
        self._villager_events_by_day: dict[int, int] = {}
        self._emergent_conflicts_by_day: dict[int, int] = {}
        self._day_dialogue_count: int = 0
        self._last_autonomous_vote_day: int | None = None
        self._pending_tabloid_job: tuple[int, dict[str, Any]] | None = None
        self._pending_season_refresh_day: int | None = None
        self._live_session_prev_state: dict[str, dict[str, tuple[ActivityType, str]]] = {}
        self.on_snapshot_updated: Callable[[WorldSnapshot], Awaitable[None]] | None = None

        loaded = self.repo.load_snapshot(self.world_id)
        if loaded is not None:
            self.run_id = loaded.run_id if loaded.run_id and loaded.run_id != "run-legacy" else new_run_id()
            self._saved_seq = max(0, int(loaded.saved_seq or 0))
            self.day = loaded.day
            self.game_minute = loaded.game_minute
            self.speed: int = loaded.speed
            self.villagers: dict[str, VillagerState] = {v.id: v for v in loaded.villagers}
            self.weather: WeatherState = loaded.weather
            self.player_avatar: PlayerAvatarState = loaded.player_avatar
            self.relationships: list[RelationshipEdge] = (
                list(loaded.relationships) if loaded.relationships else create_initial_relationships()
            )
            self.active_events: list[WorldEvent] = list(loaded.active_events)
            self.bulletin_board: list[BulletinPost] = (
                list(loaded.bulletin_board) if loaded.bulletin_board else create_initial_bulletin()
            )
            self.quests: list[VillageQuest] = list(loaded.quests) if loaded.quests else create_initial_quests(self.day)
            self.chronicle: list[ChronicleEdition] = list(loaded.chronicle)
            self.recent_feedback: list[AgentFeedbackItem] = list(loaded.recent_feedback)
            seed_villager_inventories(self.villagers)
            seed_villager_economy_and_wants(self.villagers, day=self.day)
            self.market: MarketState = (
                loaded.market if loaded.market and loaded.market.prices else create_initial_market(self.villagers)
            )
            self.conflicts: list[VillageConflict] = (
                list(loaded.conflicts) if loaded.conflicts else create_initial_conflicts()
            )
            self.projects: list[CooperativeProject] = (
                list(loaded.projects) if loaded.projects else create_initial_projects()
            )
            self.alliances: list[AlliancePact] = list(loaded.alliances) if loaded.alliances else []
            self.steward: StewardTerm | None = loaded.steward
            self._endorsed_steward_id: str | None = (
                loaded.steward.endorsed_candidate_id if loaded.steward else None
            )
            self.community_loans: list[CommunityLoan] = list(loaded.community_loans) if loaded.community_loans else []
            self.trade_credits: list[TradeCredit] = list(loaded.trade_credits) if loaded.trade_credits else []
            self.wholesale_history: dict[str, int] = dict(loaded.wholesale_history) if loaded.wholesale_history else {}
            self.harvest_fair: HarvestFairResult | None = loaded.harvest_fair
            self.artisan_champion_id: str | None = loaded.artisan_champion_id
            self.artisan_champion_name: str | None = loaded.artisan_champion_name
            self.artisan_champion_day: int | None = loaded.artisan_champion_day
            self.artisan_champion_history: list[str] = list(loaded.artisan_champion_history[-6:])
            self.fair_culinary_history: list[str] = list(loaded.fair_culinary_history[-6:])
            self.fair_artisan_history: list[str] = list(loaded.fair_artisan_history[-6:])
            self.steward_history: list[str] = list(loaded.steward_history[-12:])
            self._day_dialogue_count = max(0, int(getattr(loaded, "day_dialogue_count", 0) or 0))
            self._last_autonomous_vote_day = getattr(loaded, "last_autonomous_vote_day", None)
            for k, v_cnt in (loaded.day_weather_counts or {}).items():
                try:
                    self._day_weather_counts[WeatherType(k)] = int(v_cnt)
                except ValueError:
                    continue
            if not self.player_avatar.inventory:
                self.player_avatar.inventory = dict(create_initial_player_avatar().inventory)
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
            try:
                for turn in self.repo.list_recent_dialogue(self.world_id, limit=MAX_CACHED_DIALOGUE):
                    self._recent_dialogue.append(turn)
            except Exception as exc:
                # v2.20: Never block container startup on a transient dialogue-history read timeout.
                logger.warning("Startup list_recent_dialogue failed safely: %s", exc)
            # v2.25 BUG-V224-03: Persist an incremented savedSeq snapshot immediately on resume so an outgoing
            # Cloud Run revision's delayed shutdown flush cannot clobber the incoming instance's state.
            try:
                self._save_snapshot_sync(self.get_snapshot(for_save=True), observe=False)
            except Exception as exc:
                logger.warning("Startup resume fence snapshot save failed safely: %s", exc)
        else:
            self.day = 1
            self.game_minute = 360  # 06:00 AM
            self.speed = 1
            self.villagers = {v.id: v for v in create_initial_villagers()}
            seed_villager_inventories(self.villagers)
            seed_villager_economy_and_wants(self.villagers, day=1)
            self.weather = WeatherState()
            self.player_avatar = create_initial_player_avatar()
            self.relationships = create_initial_relationships()
            self.active_events = []
            self.bulletin_board = create_initial_bulletin()
            self.quests = create_initial_quests(1)
            self.chronicle = []
            self.recent_feedback = []
            self.market = create_initial_market(self.villagers)
            self.conflicts = create_initial_conflicts()
            self.projects = create_initial_projects()
            self.alliances = []
            self.steward = None
            self._endorsed_steward_id = None
            self.community_loans = []
            self.trade_credits = []
            self.wholesale_history = {}
            self.harvest_fair = None
            self.artisan_champion_id = None
            self.artisan_champion_name = None
            self.artisan_champion_day = None
            self.artisan_champion_history = []
            self.fair_culinary_history = []
            self.fair_artisan_history = []
            self.steward_history = []
            align_relationships_with_conflicts(self.relationships, self.conflicts)
            self._save_snapshot_sync(self.get_snapshot(for_save=True), observe=False)
        try:
            persisted_fb = self.repo.list_feedback(self.world_id, limit=50)
            if persisted_fb:
                self.recent_feedback = persisted_fb
        except Exception:
            logger.debug("Feedback repository load skipped")
        self._last_planned_day = self.day
        self._day_weather_counts[self.weather.condition] = 1
        init_total = self._total_minutes()
        self._last_needs_minute: int = init_total
        self._last_prod_minute: int = init_total
        self._last_civic_minute: int = init_total
        self._last_meal_minute: dict[str, int] = {}
        self._last_reset_conflict_titles: set[str] = {c.title for c in self.conflicts}
        self.audit.start_run(self.get_snapshot(), writer_id=self.writer_id, resumed=(loaded is not None))

    def _total_minutes(self) -> int:
        return (self.day - 1) * 1440 + self.game_minute

    def _find_relationship_edge(self, a: str, b: str) -> RelationshipEdge | None:
        if a == b:
            return None
        s, t = canonical_pair(a, b)
        for edge in self.relationships:
            if edge.source_id == s and edge.target_id == t:
                return edge
        return None

    def _build_world_context_locked(
        self,
        villager: VillagerState,
        counterpart_id: str | None = None,
        *,
        compact: bool = False,
    ) -> WorldContextBrief:
        """Assemble live weather, events, gossip, beliefs, relationship & anti-repetition cues."""
        villager_names = {v.id: v.name for v in self.villagers.values()}
        active_evts = [
            f"{e.title} ({ZONE_BY_ID[e.zone_id].name}): {truncate_clean(e.description, 100) if compact else e.description}"
            for e in self.active_events
            if e.active or (e.day == self.day and e.end_minute > self.game_minute)
        ][-3:]
        fresh_bulletins = [p for p in self.bulletin_board if (self.day - p.day) <= 2]
        bulletins = [f"'{p.title}' — {truncate_clean(p.body, 80)}" for p in fresh_bulletins[-3:]]
        med_gold = self._median_villager_gold_locked()
        ratio_med = villager.gold / max(1.0, med_gold)
        if villager.gold <= 20 or ratio_med < 0.35:
            tier_desc = "bottom tier — severely struggling"
        elif villager.gold < 40 or ratio_med < 0.60:
            tier_desc = "lower tier — tight on coins"
        elif villager.gold >= 150 or ratio_med >= 1.70:
            tier_desc = "top tier — wealthy"
        elif ratio_med >= 1.25:
            tier_desc = "upper-middle tier — comfortable"
        else:
            tier_desc = "middle tier — steady"
        richest = max(self.villagers.values(), key=lambda v: (v.gold, v.id), default=None)
        leader_note = ""
        if richest is not None:
            if richest.id == villager.id:
                leader_note = "; You are currently the wealthiest villager in Willowbrook"
            else:
                leader_note = f"; Wealthiest in village: {richest.name} ({richest.gold}g)"
        wealth_standing = (
            f"Your {villager.gold}g is {ratio_med:.2f}x the village median ({med_gold:.0f}g) — {tier_desc}{leader_note}"
        )
        rel_summary: str | None = None
        if counterpart_id and counterpart_id != villager.id:
            edge = self._find_relationship_edge(villager.id, counterpart_id)
            other_name = friendly_entity_name(counterpart_id, villager_names)
            if edge is not None:
                my_aff = get_directed_affinity(edge, villager.id, counterpart_id)
                their_aff = get_directed_affinity(edge, counterpart_id, villager.id)
                my_trust = get_directed_trust(edge, villager.id, counterpart_id)
                my_tier = hostility_tier_for_affinity(my_aff)
                my_label = relationship_label(my_aff)
                my_archetype = relationship_archetype(my_aff, my_trust)
                arch_note = f" / {my_archetype}" if my_archetype != my_label else ""
                tier_tag = (
                    " [HOSTILE — ACTIVE EMBARGO]"
                    if my_tier == "HOSTILE"
                    else (" [RIVAL]" if my_tier == "RIVAL" else "")
                )
                is_open_conflict_opp = any(
                    c.status == "ESCALATING"
                    and c.is_open_conflict
                    and (
                        (villager.id in c.side_a_ids and counterpart_id in c.side_b_ids)
                        or (villager.id in c.side_b_ids and counterpart_id in c.side_a_ids)
                    )
                    for c in self.conflicts
                )
                has_public_embargo_from_other = any(
                    p.post_id.startswith("post-hostile-")
                    and p.author.startswith(f"{other_name} ")
                    and f"Against {villager.name}" in p.title
                    for p in self.bulletin_board
                )
                their_hidden = (
                    edge.reverse_grudge_hidden if edge.source_id == villager.id else edge.forward_grudge_hidden
                )
                can_see_their_view = (not their_hidden) or is_open_conflict_opp or has_public_embargo_from_other
                if abs(my_aff - their_aff) >= 12 and can_see_their_view:
                    rel_parts = [
                        f"{other_name}: {my_label}{arch_note}{tier_tag} "
                        f"(Your view of {other_name}: {my_aff:+d} | {other_name}'s view of you: {their_aff:+d} (one-sided), trust={my_trust})"
                    ]
                else:
                    rel_parts = [f"{other_name}: {my_label}{arch_note}{tier_tag} (affinity={my_aff}, trust={my_trust})"]
            else:
                rel_parts = [f"{other_name}: Acquaintance (affinity=15, trust=30)"]
            for c in self.conflicts:
                if c.status not in ("ACTIVE", "ESCALATING"):
                    continue
                if (villager.id in c.side_a_ids and counterpart_id in c.side_b_ids) or (
                    villager.id in c.side_b_ids and counterpart_id in c.side_a_ids
                ):
                    rel_parts.append(f"OPPOSING you on '{c.title}' (tension {c.tension}/100)")
                    break
            other_v = self.villagers.get(counterpart_id)
            if other_v is not None and max(other_v.gold, villager.gold) >= 25 and abs(other_v.gold - villager.gold) >= 15:
                w_ratio = other_v.gold / max(1, villager.gold)
                if w_ratio >= 2.0:
                    rel_parts.append(f"{other_name} has {other_v.gold}g vs your {villager.gold}g ({w_ratio:.1f}x wealthier)")
                elif w_ratio <= 0.5:
                    inv_r = villager.gold / max(1, other_v.gold)
                    rel_parts.append(f"you have {villager.gold}g vs {other_name}'s {other_v.gold}g ({inv_r:.1f}x wealthier)")
            rel_summary = "; ".join(rel_parts)
        n = villager.needs
        needs_summary = f"energy={n.energy}/100, hunger={n.hunger}/100, social={n.social}/100, inspiration={n.inspiration}/100"
        inv_parts = [
            f"{qty} {ITEM_BY_ID[iid].name}" if iid in ITEM_BY_ID else f"{qty} {iid}"
            for iid, qty in villager.inventory.items()
            if qty > 0
        ]
        inv_summary = ", ".join(inv_parts[:8]) if inv_parts else None
        # Only inject fresh beliefs (<= 2 days old, or debunked rumors within 3 days) to eliminate stale temporal drift
        fresh_beliefs = [
            b
            for b in villager.beliefs
            if (self.day - b.day) <= 2 or (b.debunked and (self.day - b.day) <= 3)
        ]
        belief_lines = [
            f"[{('debunked' if b.debunked else ('verified' if b.verified else 'unverified'))}, "
            f"conf={b.confidence:.1f}, from {friendly_entity_name(b.source, villager_names)}] {b.claim}"
            for b in fresh_beliefs[-4:]
        ]
        want_lines = [
            f"[{w.tier} | {w.status} {w.satisfaction}%] {w.title}"
            for w in villager.wants[:4]
        ]
        conflict_lines = summarize_conflicts_for_villager(
            villager.id, self.conflicts, villager_names, current_day=self.day
        )
        recent_own_lines = [
            t.text for t in self._recent_dialogue if t.speaker_id == villager.id
        ][-8:]
        avoid_topics = extract_overused_topics(recent_own_lines, limit=5)
        seed_salt = sum(ord(ch) for ch in f"{villager.id}:{counterpart_id or ''}")
        freshness_hook = pick_freshness_hook(
            villager=villager,
            weather=self.weather,
            active_events=self.active_events,
            bulletin_board=self.bulletin_board,
            quests=self.quests,
            turn_seed=len(self._recent_dialogue) + self.day * 7 + self.game_minute + seed_salt,
            current_day=self.day,
            exclude_hook=self._last_freshness_hook_by_villager.get(villager.id),
        )
        if compact and counterpart_id is not None:
            self._last_freshness_hook_by_villager[villager.id] = freshness_hook
        emotion_summary = (
            f"mood={villager.mood}, valence={villager.emotion_valence:+d}/100"
            + (f" ({', '.join(villager.emotion_drivers[:3])})" if villager.emotion_drivers else "")
        )
        consequences_raw: list[str] = []
        for c in self.conflicts:
            if c.active_consequences and (villager.id in c.side_a_ids or villager.id in c.side_b_ids or c.is_open_conflict):
                consequences_raw.extend(c.active_consequences[:2])
        consequences_raw.extend(self.market.active_modifiers[:2])
        # v2.30 (B5): Deduplicate overlapping `[POLICY_CODE]` or identical consequence entries.
        consequences: list[str] = []
        seen_conseq: set[str] = set()
        for cq in consequences_raw:
            code_part = cq[cq.find("[") : cq.find("]") + 1] if ("[" in cq and "]" in cq and cq.find("]") > cq.find("[")) else ""
            key = code_part or " ".join(cq.lower().split())[:48]
            if key in seen_conseq:
                continue
            seen_conseq.add(key)
            consequences.append(cq)

        def _cred_tier(score: int) -> str:
            if score >= 75:
                return "Trusted Pillar"
            if score >= 45:
                return "Steady Neighbor"
            return "Low-Credibility / Skeptical"

        rep_parts = [f"Your reputation={villager.reputation}/100 ({_cred_tier(villager.reputation)})"]
        if counterpart_id == "player":
            pr = self.player_avatar.reputation
            rep_parts.append(f"Rowan credibility={pr}/100 ({_cred_tier(pr)})")
        elif counterpart_id and counterpart_id in self.villagers:
            cr = self.villagers[counterpart_id].reputation
            rep_parts.append(f"{self.villagers[counterpart_id].name} credibility={cr}/100 ({_cred_tier(cr)})")
        raw_projects = (
            ([p for p in self.projects if p.status == "ACTIVE"] or self.projects[-1:])
            if compact
            else self.projects
        )
        project_lines = [
            f"{p.title} ({p.progress_points}/{p.target_points} pts, {p.status})"
            for p in raw_projects
        ]
        my_pacts = [p for p in self.alliances if villager.id in p.member_ids]
        alliance_summary = None
        if my_pacts:
            pact = my_pacts[0]
            allies_str = ", ".join(
                self.villagers[m].name for m in pact.member_ids if m != villager.id and m in self.villagers
            )
            alliance_summary = f"{pact.name} with {allies_str} ({pact.shared_cause}; -10% ally craft trade, +25% solidarity tariff on OPEN_CONFLICT foes)"
        tier_perk = {
            "GRANDMASTER": "top-2 Guild seat, 1.20x price, +25% potency, 25% input-save",
            "MASTER": "top-3 Master seat, 1.12x price, +10% potency",
            "JOURNEYMAN": "1.05x price",
            "APPRENTICE": "1.00x base price",
        }.get(villager.craft_mastery_tier, "")
        xp_today = villager.daily_xp_earned if villager.daily_xp_day == self.day else 0
        craft_mastery_summary = (
            f"{villager.craft_mastery_tier.title()} Artisan (XP {villager.craft_xp}, {xp_today}/3 XP today; {tier_perk})"
        )
        steward_summary: str | None = None
        if self.steward:
            if compact:
                steward_summary = (
                    f"{self.steward.steward_name} (D{self.steward.elected_day}) — "
                    f"{self.steward.policy_title}: {self.steward.policy_effect}"
                )
            else:
                cur_tag = f"Day {self.steward.elected_day}: {self.steward.steward_name}"
                prior_terms = [h for h in self.steward_history if h != cur_tag][-6:]
                prior_note = (
                    f" | Prior Stewards (most recent last): {', '.join(prior_terms)}"
                    if prior_terms
                    else " | No prior Steward term recorded yet in this run"
                )
                steward_summary = (
                    f"{self.steward.steward_name} (elected Day {self.steward.elected_day}; "
                    f"Steward elections occur every 10 days on Days 5, 15, 25, ...) — "
                    f"{self.steward.policy_title}: {self.steward.policy_effect}{prior_note}"
                )
        champ_notes: list[str] = []
        if self.harvest_fair is not None and 0 <= (self.day - self.harvest_fair.day) < 10:
            if villager.id == self.harvest_fair.culinary_champion_id:
                champ_notes.append(f"You are the current Harvest Fair Culinary Champion (Day {self.harvest_fair.day}; +1g signature retail prestige)")
            if villager.id == self.harvest_fair.artisan_champion_id:
                champ_notes.append(f"You are the current Harvest Fair Artisan Champion (Day {self.harvest_fair.day}; +1g signature retail prestige)")
            if not champ_notes:
                champ_notes.append(
                    f"Harvest Fair Champions (Day {self.harvest_fair.day}): "
                    f"{self.harvest_fair.culinary_champion_name} (Culinary) & {self.harvest_fair.artisan_champion_name} (Artisan)"
                )
        if self.artisan_champion_id and self.artisan_champion_day is not None and 0 <= (self.day - self.artisan_champion_day) < 10:
            if villager.id == self.artisan_champion_id:
                champ_notes.append(f"You are the current Artisan of the Season (Day {self.artisan_champion_day}; +1g signature retail prestige)")
            else:
                champ_notes.append(
                    f"Artisan of the Season (Day {self.artisan_champion_day}): {self.artisan_champion_name or self.artisan_champion_id}"
                )
        fair_champion_summary = "; ".join(champ_notes) if champ_notes else None
        # v2.12.2 BUG-V2121-01 / v2.30 B5: Pin active CommunityLoans & dedupe overlapping gossip/bulletin echoes.
        pinned_gossip: list[str] = []
        seen_gossip: set[str] = set()
        bulletin_titles = {p.title.lower() for p in fresh_bulletins[-3:]}
        for g in villager.known_gossip[-4:]:
            gl = g.strip().lower()
            if gl.startswith("read notice '") and any(f"'{bt}'" in gl for bt in bulletin_titles):
                continue
            gk = " ".join(gl.split())[:48]
            if gk not in seen_gossip:
                seen_gossip.add(gk)
                pinned_gossip.append(g)
        for ln in self.community_loans:
            if ln.status != "ACTIVE":
                continue
            if villager.id == ln.borrower_id:
                l_name = self.villagers[ln.lender_id].name if ln.lender_id in self.villagers else ln.lender_id
                note = f"Active {ln.amount_gold}g zero-interest community loan from {l_name} (issued Day {ln.issued_day})"
                pinned_gossip = [g for g in pinned_gossip if f"community loan to {villager.name.lower()}" not in g.lower() and note.lower() != g.lower()]
                pinned_gossip = [*pinned_gossip[-3:], note]
            elif villager.id == ln.lender_id:
                b_name = self.villagers[ln.borrower_id].name if ln.borrower_id in self.villagers else ln.borrower_id
                note = f"Extended {ln.amount_gold}g zero-interest community loan to {b_name} (issued Day {ln.issued_day})"
                pinned_gossip = [g for g in pinned_gossip if f"community loan to {b_name.lower()}" not in g.lower() and note.lower() != g.lower()]
                pinned_gossip = [*pinned_gossip[-3:], note]
        # v2.29/v2.30: Track active 2-day TradeCredit tabs in `economy_status_summary` (and pin in `known_gossip` only in full mode to avoid duplication).
        tab_notes: list[str] = []
        for tc in self.trade_credits:
            if tc.status != "ACTIVE":
                continue
            if villager.id == tc.buyer_id:
                s_name = self.villagers[tc.seller_id].name if tc.seller_id in self.villagers else tc.seller_id
                note = f"Owe {s_name} {tc.amount_gold}g on trade tab (due Day {tc.due_day})"
                tab_notes.append(note)
                if not compact and note not in pinned_gossip:
                    pinned_gossip = [*pinned_gossip[-3:], note]
            elif villager.id == tc.seller_id:
                b_name = self.villagers[tc.buyer_id].name if tc.buyer_id in self.villagers else tc.buyer_id
                note = f"{b_name} owes you {tc.amount_gold}g on trade tab (due Day {tc.due_day})"
                tab_notes.append(note)
                if not compact and note not in pinned_gossip:
                    pinned_gossip = [*pinned_gossip[-3:], note]
        econ_parts: list[str] = [f"shop={villager.shop_condition}%"]
        if villager.shop_condition < 50:
            econ_parts.append("DEGRADED (output capped at 1 until repaired with planks/hinges/lantern)")
        if villager.clothing_wear < 60:
            econ_parts.append(f"gear={villager.clothing_wear}%" + (" (needs Linen Cloak)" if villager.clothing_wear < 45 else ""))
        missing_inps = [
            ITEM_BY_ID[i].name for i in CRAFT_INPUT_RECIPES.get(villager.id, ()) if i in ITEM_BY_ID and villager.inventory.get(i, 0) < 1
        ]
        if missing_inps:
            econ_parts.append(f"missing 2x-batch input: {', '.join(missing_inps[:2])}")
        top_urg = max(
            ((compute_item_demand_urgency(villager, s.item_id, projects=self.projects, quests=self.quests), s.name) for s in ITEM_CATALOG),
            default=(0, ""),
        )
        if top_urg[0] >= 60:
            econ_parts.append(f"top need={top_urg[1]} (urg {top_urg[0]})")
        if self.market.caravan_boom_items:
            bnames = ", ".join(ITEM_BY_ID[i].name for i in self.market.caravan_boom_items if i in ITEM_BY_ID)
            econ_parts.append(f"Caravan boom={bnames}")
        if tab_notes:
            econ_parts.append("; ".join(tab_notes[:2]))
        tax_pct = int(round(current_sales_tax_rate(self.conflicts, self.day) * 100))
        econ_parts.append(f"sales tax {tax_pct}%")
        economy_status_summary = "; ".join(econ_parts)
        return WorldContextBrief(
            weatherCondition=self.weather.condition.value,
            weatherDescription=self.weather.description,
            activeEvents=active_evts,
            knownGossip=pinned_gossip,
            bulletinHeadlines=bulletins,
            relationshipSummary=rel_summary,
            needsSummary=needs_summary,
            beliefs=belief_lines,
            avoidTopics=avoid_topics,
            freshnessHook=freshness_hook,
            inventorySummary=inv_summary,
            goldBalance=villager.gold,
            coreInterests=list(villager.core_interests[:2]),
            wants=want_lines,
            activeConflicts=conflict_lines,
            marketSummary=summarize_market_for_prompt(
                self.market, conflicts=self.conflicts, day=self.day, compact=compact
            ),
            emotionSummary=emotion_summary,
            activeConsequences=consequences[:4],
            reputationSummary="; ".join(rep_parts),
            activeProjects=project_lines,
            allianceSummary=alliance_summary,
            craftMasterySummary=craft_mastery_summary,
            stewardSummary=steward_summary,
            fairChampionSummary=fair_champion_summary,
            wealthStandingSummary=wealth_standing,
            recentMealSummary=villager.last_meal_note,
            economyStatusSummary=economy_status_summary,
        )

    def _resolve_entity_id_locked(self, raw: str | None) -> str:
        """v2.18 BUG-V217-01: Normalize LLM short/display names (e.g. 'mateo', 'Tariq (Farmer)', 'Rowan') to canonical IDs."""
        if not raw:
            return ""
        cleaned = raw.strip()
        low = cleaned.lower()
        if low in ("player", "visitor", "rowan"):
            return "player"
        for vid in self.villagers:
            if vid.lower() == low:
                return vid
        first_token = low.split("(", 1)[0].strip().split()[0].strip(",.:;!?") if low else ""
        if first_token in ("player", "visitor", "rowan"):
            return "player"
        for vid, v in self.villagers.items():
            vname_low = v.name.lower()
            vfirst = vname_low.split()[0]
            if low == vname_low or first_token == vfirst or vid.lower().split("-", 1)[0] == first_token:
                return vid
        return cleaned

    def _apply_conflict_updates_locked(
        self,
        *,
        proposer_id: str,
        conflict_id: str | None,
        tension_delta: int,
        proposed_conflict: ConflictProposal | None,
        cur_day: int,
    ) -> None:
        if conflict_id and tension_delta != 0:
            target = next((c for c in self.conflicts if c.conflict_id == conflict_id), None)
            if target is not None:
                peace_active = has_active_policy(self.conflicts, "PEACE_ACCORD_TRUCE", cur_day)
                apply_conflict_tension_delta(target, delta=tension_delta, day=cur_day, peace_truce_active=peace_active)
        if proposed_conflict is not None:
            resolved_other = self._resolve_entity_id_locked(proposed_conflict.other_villager_id)
            if resolved_other in self.villagers and resolved_other != proposed_conflict.other_villager_id:
                proposed_conflict = proposed_conflict.model_copy(update={"other_villager_id": resolved_other})
            created = create_emergent_conflict(
                conflicts=self.conflicts,
                proposer_id=proposer_id,
                proposal=proposed_conflict,
                day=cur_day,
                valid_villager_ids=set(self.villagers.keys()),
                emergent_created_today=self._emergent_conflicts_by_day.get(cur_day, 0),
            )
            if created is not None:
                self._emergent_conflicts_by_day[cur_day] = self._emergent_conflicts_by_day.get(cur_day, 0) + 1

    def _apply_belief_update_locked(
        self,
        villager: VillagerState,
        update: BeliefUpdate | None,
        default_source: str,
        cur_day: int,
    ) -> None:
        if update is None:
            return
        src = update.source or default_source
        src_norm = self._resolve_entity_id_locked(src) or default_source
        effective_confidence = update.confidence
        # v2.16/v2.18: Gate unverified rumors by listener -> speaker directed trust (with canonical ID resolution)!
        if (
            not update.verified
            and not update.debunked
            and src_norm != villager.id
            and (src_norm == "player" or src_norm in self.villagers)
        ):
            src_trust = lookup_directed_trust(self.relationships, villager.id, src_norm)
            rumor_accountable = has_active_policy(self.conflicts, "RUMOR_ACCOUNTABILITY", cur_day)
            dismiss_threshold = 30 if rumor_accountable else 25
            if src_trust < dismiss_threshold:
                self.audit.record_event(
                    category="civic",
                    event_type="rumor_dismissed_low_trust",
                    actor_ids=[villager.id, src_norm],
                    summary=f"{villager.name} dismissed unverified rumor from {friendly_entity_name(src_norm)} (trust={src_trust} < {dismiss_threshold}).",
                    payload={"claim": update.claim[:120], "source": src_norm, "trust": src_trust},
                    day=cur_day,
                    game_minute=self.game_minute,
                )
                return
            if src_trust < 40:
                effective_confidence = min(effective_confidence, 0.35)
        was_verified = any(
            b.claim.lower() == update.claim.strip().lower() and b.verified for b in villager.beliefs
        )
        belief, debunked_source = upsert_villager_belief(
            villager,
            claim=update.claim,
            source=src_norm,
            confidence=effective_confidence,
            verified=update.verified,
            debunked=update.debunked,
            day=cur_day,
        )
        if belief.verified and not was_verified and src_norm != villager.id and (src_norm == "player" or src_norm in self.villagers):
            # Verified truth rewards source's credibility (directed)!
            adjust_directed_relationship(
                self.relationships,
                villager.id,
                src_norm,
                delta_affinity=2,
                delta_trust=4,
                gossip=f"Verified truthful report: {belief.claim[:80]}",
                count_interaction=False,
            )
        status_tag = "Debunked" if belief.debunked else ("Verified" if belief.verified else "Rumor")
        gossip_entry = f"{status_tag}: {belief.claim[:90]}"
        if gossip_entry not in villager.known_gossip:
            villager.known_gossip = [*villager.known_gossip, gossip_entry][-8:]
        if debunked_source and debunked_source != villager.id:
            # Caught spreading a false rumor — penalize trust, affinity & credibility/reputation!
            target_id = self._resolve_entity_id_locked(debunked_source)
            if target_id == villager.id:
                target_id = ""
            debunk_pen = 11 if has_active_policy(self.conflicts, "RUMOR_ACCOUNTABILITY", cur_day) else 8
            if target_id == "player":
                self.player_avatar.reputation = max(0, self.player_avatar.reputation - debunk_pen)
            elif target_id in self.villagers:
                self.villagers[target_id].reputation = max(0, self.villagers[target_id].reputation - debunk_pen)
            fc_today = sum(
                1 for p in self.bulletin_board if p.day == cur_day and p.post_id.startswith("post-factcheck-")
            )
            will_post_factcheck = bool(target_id and fc_today < 1)
            if target_id == "player" or target_id in self.villagers:
                # v2.16/v2.21: Only discoverer loses trust/affinity; stays hidden if no public Fact-Check bulletin posts!
                adjust_directed_relationship(
                    self.relationships,
                    villager.id,
                    target_id,
                    delta_affinity=-8,
                    delta_trust=-10,
                    gossip=f"Debunked false rumor: {belief.claim[:80]}",
                    secret=not will_post_factcheck,
                )
            # v2.11 FEAT-V211-3: Public Rumor Fact-Check Notice (bounded <= 1/day) on Town Board!
            if will_post_factcheck:
                src_label = friendly_entity_name(target_id, {vid: v.name for vid, v in self.villagers.items()})
                self.bulletin_board.append(
                    BulletinPost(
                        postId=f"post-factcheck-d{cur_day}-{new_id('fc')[-4:]}",
                        author=f"{villager.name} ({villager.role})",
                        title=truncate_clean(f"🔍 Fact-Check: Rumor from {src_label} Debunked", 80),
                        body=truncate_clean(
                            f"{villager.name} publicly debunked the claim '{belief.claim[:100]}' attributed to {src_label} (-8 credibility).",
                            280,
                        ),
                        zoneId=ZoneId.TOWN_SQUARE,
                        day=cur_day,
                        gameMinute=self.game_minute,
                        readBy=[villager.id],
                    )
                )
                if len(self.bulletin_board) > 20:
                    del self.bulletin_board[:-20]
            if target_id in self.villagers and target_id != villager.id:
                rumor_prop = ConflictProposal(
                    title="Village Rumor & Reputation Row",
                    description=(
                        f"{villager.name} confronted {self.villagers[target_id].name} after debunking a false rumor: "
                        f"'{belief.claim[:90]}'."
                    ),
                    category="RUMOR",
                    sideALabel="Demand Verified Facts",
                    sideBLabel="Defend Village Talk",
                    otherVillagerId=target_id,
                )
                created_rc = create_emergent_conflict(
                    conflicts=self.conflicts,
                    proposer_id=villager.id,
                    proposal=rumor_prop,
                    day=cur_day,
                    valid_villager_ids=set(self.villagers.keys()),
                    emergent_created_today=self._emergent_conflicts_by_day.get(cur_day, 0),
                )
                if created_rc is not None:
                    self._emergent_conflicts_by_day[cur_day] = (
                        self._emergent_conflicts_by_day.get(cur_day, 0) + 1
                    )

    def _try_create_villager_event_locked(
        self,
        proposer: VillagerState,
        proposal: EventProposal | None,
        cur_day: int,
        cur_min: int,
    ) -> WorldEvent | None:
        """Accept a bounded villager-initiated world event (`<= 1` per day, SAIF-RAC validated)."""
        if proposal is None:
            return None
        if self._villager_events_by_day.get(cur_day, 0) >= 1:
            return None
        start_min = max(cur_min, 480) if cur_min < 1260 else 540
        target_day = cur_day if cur_min < 1260 else cur_day + 1
        end_min = min(1440, start_min + proposal.duration_minutes)
        evt = WorldEvent(
            eventId=new_id("evt-npc"),
            title=proposal.title[:100],
            description=proposal.description[:240],
            kind=proposal.kind,
            zoneId=proposal.zone_id,
            day=target_day,
            startMinute=start_min,
            endMinute=end_min,
            createdBy=proposer.name,
            active=(target_day == cur_day and start_min <= cur_min < end_min),
        )
        self._villager_events_by_day[cur_day] = self._villager_events_by_day.get(cur_day, 0) + 1
        self.active_events = [*self.active_events[-7:], evt]
        if evt.active:
            for v in self.villagers.values():
                if v.activity == ActivityType.SLEEPING or cur_min >= 1380:
                    continue
                v.known_gossip = [*v.known_gossip, f"{proposer.name} organized: {evt.title}"][-8:]
        return evt

    def get_snapshot(self, *, for_save: bool = False) -> WorldSnapshot:
        """Return in-memory WorldSnapshot without blocking on synchronous database I/O."""
        if for_save:
            self._saved_seq += 1
        cog_status = self.cognitive.cognitive_status
        return WorldSnapshot(
            worldId=self.world_id,
            runId=self.run_id,
            savedSeq=self._saved_seq,
            writerId=self.writer_id,
            day=self.day,
            gameMinute=self.game_minute,
            speed=self.speed,  # type: ignore[arg-type]
            cognitiveStatus=cog_status,
            cognitiveStatusDetail=self.cognitive.last_error if cog_status == CognitiveStatus.DEGRADED else None,
            villagers=list(self.villagers.values()),
            recentDialogue=list(self._recent_dialogue),
            weather=self.weather,
            playerAvatar=self.player_avatar,
            relationships=list(self.relationships),
            activeEvents=list(self.active_events[-12:]),
            bulletinBoard=list(self.bulletin_board[-20:]),
            quests=list(self.quests[-12:]),
            chronicle=list(self.chronicle[-10:]),
            recentFeedback=list(self.recent_feedback[:30]),
            market=self.market.model_copy(deep=True),
            conflicts=list(self.conflicts),
            projects=list(self.projects[-8:]),
            alliances=list(self.alliances),
            steward=self.steward,
            communityLoans=list(self.community_loans),
            tradeCredits=list(self.trade_credits[-20:]),
            wholesaleHistory=dict(self.wholesale_history),
            harvestFair=self.harvest_fair,
            artisanChampionId=self.artisan_champion_id,
            artisanChampionName=self.artisan_champion_name,
            artisanChampionDay=self.artisan_champion_day,
            artisanChampionHistory=list(self.artisan_champion_history[-6:]),
            fairCulinaryHistory=list(self.fair_culinary_history[-6:]),
            fairArtisanHistory=list(self.fair_artisan_history[-6:]),
            stewardHistory=list(self.steward_history[-12:]),
            dayWeatherCounts={k.value: v for k, v in self._day_weather_counts.items()},
            dayDialogueCount=self._day_dialogue_count,
            lastAutonomousVoteDay=self._last_autonomous_vote_day,
            playerDailyActionLimits=dict(PLAYER_DAILY_ACTION_LIMITS),
        )

    def _save_snapshot_sync(self, snap: WorldSnapshot, *, observe: bool = True) -> None:
        self.repo.save_snapshot(snap)
        if observe:
            self.audit.observe_snapshot(snap)

    async def _save_snapshot_async(
        self,
        snap: WorldSnapshot,
        *,
        timeout: float = REPO_IO_TIMEOUT_SEC,
        observe: bool = True,
    ) -> None:
        if snap.run_id != self.run_id:
            return
        await self._repo_call(self.repo.save_snapshot, snap, timeout=timeout)
        if observe:
            self.audit.observe_snapshot(snap)

    async def _repo_call(self, fn: Any, *args: Any, timeout: float = REPO_IO_TIMEOUT_SEC, **kwargs: Any) -> Any:
        return await asyncio.wait_for(asyncio.to_thread(fn, *args, **kwargs), timeout=timeout)

    async def list_memories_cached(self, villager_id: str, limit: int = 10) -> list[MemoryEntry]:
        """Write-through per-villager memory cache: serves warm reads from RAM, populates on miss (WAF-04)."""
        safe_limit = max(1, min(limit, MAX_CACHED_MEMORIES_PER_VILLAGER))
        async with self._lock:
            if self._resetting:
                return []
            cached = self._memory_cache.get(villager_id)
            if cached is not None:
                return list(cached[:safe_limit])
            epoch = self._world_epoch

        try:
            fetched = await self._repo_call(
                self.repo.list_memories,
                self.world_id,
                villager_id,
                max(safe_limit, 30),
            )
        except Exception as exc:
            # v2.19: Degrade safely on transient Firestore list_memories timeout instead of aborting chat/replan.
            logger.warning("list_memories failed safely for %s: %s", villager_id, exc)
            return []
        async with self._lock:
            if self._world_epoch == epoch and not self._resetting:
                self._memory_cache[villager_id] = list(fetched[:MAX_CACHED_MEMORIES_PER_VILLAGER])
        return list(fetched[:safe_limit])

    async def append_memory_cached(self, memory: MemoryEntry) -> None:
        """Write-through memory persist: writes to repository (degrading safely on transient error) and updates RAM cache."""
        try:
            await self._repo_call(self.repo.append_memory, self.world_id, memory)
        except Exception as exc:
            # v2.15 BUG-V214-03: Never crash background loops on a transient 5s Firestore memory timeout; retain RAM cache.
            logger.warning("append_memory failed safely for %s (retained in RAM cache): %s", memory.villager_id, exc)
        async with self._lock:
            bucket = self._memory_cache.get(memory.villager_id)
            if bucket is not None and not self._resetting:
                deduped = [m for m in bucket if m.memory_id != memory.memory_id]
                self._memory_cache[memory.villager_id] = [memory, *deduped][:MAX_CACHED_MEMORIES_PER_VILLAGER]

    async def recall_long_term_memories(
        self,
        villager_id: str,
        query: str,
        *,
        top_k: int = 4,
    ) -> list[str]:
        """v2.28 B7: Query standalone Vertex AI Agent Engine Memory Bank scoped by `(run_id, villager_id)`."""
        if not self.memory_bank.enabled or self._resetting or self._shutting_down:
            return []
        run_id = self.run_id
        return await self.memory_bank.retrieve_memories(
            run_id=run_id,
            villager_id=villager_id,
            query=query,
            top_k=top_k,
        )

    def _schedule_memory_bank_ingest(
        self,
        *,
        villager_id: str,
        text: str,
        day: int,
        game_minute: int = 0,
        source: str = "simulation",
    ) -> None:
        """v2.28 B7: Fire-and-forget selective Memory Bank ingestion (never blocks tick lock or HTTP latency)."""
        if not self.memory_bank.enabled or self._resetting or self._shutting_down or not text.strip():
            return
        run_id = self.run_id
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return

        async def _run() -> None:
            await self.memory_bank.generate_memories(
                run_id=run_id,
                villager_id=villager_id,
                text=text,
                day=day,
                game_minute=game_minute,
                source=source,
            )

        task = loop.create_task(_run())
        self._active_tasks.add(task)
        task.add_done_callback(self._active_tasks.discard)

    async def flush_on_shutdown(self) -> None:
        """Graceful SIGTERM flush: stop ticks, cancel transient tasks, clear mid-chat locks & persist snapshot."""
        async with self._lock:
            self._shutting_down = True
            tasks = list(self._active_tasks)
            self._active_tasks.clear()
            for task in tasks:
                task.cancel()
            for v in self.villagers.values():
                v.active_conversation_id = None
                v.speech_bubble = None
            snap = self.get_snapshot(for_save=True)
        self.audit.record_event(
            category="lifecycle",
            event_type="shutdown_flush",
            summary=f"Graceful shutdown flush at Day {snap.day} {self._format_hhmm(snap.game_minute)} (speed={snap.speed}x)",
            payload={"writerId": self.writer_id, "savedSeq": snap.saved_seq, "speed": snap.speed},
            run_id=snap.run_id,
            world_id=snap.world_id,
            day=snap.day,
            game_minute=snap.game_minute,
            speed=snap.speed,
        )
        self.audit.record_state_snapshot(snap, reason="shutdown")
        try:
            await self._repo_call(self.repo.save_snapshot, snap, timeout=REPO_IO_TIMEOUT_SEC)
        except Exception:
            logger.warning("Graceful shutdown snapshot flush failed; continuing container exit")
        try:
            await asyncio.to_thread(self.audit.close, 4.0)
        except Exception:
            logger.warning("Audit logger close failed during shutdown; continuing exit")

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

    def _median_villager_gold_locked(self) -> float:
        if not self.villagers:
            return 85.0
        return float(median(v.gold for v in self.villagers.values()))

    def _sync_player_daily_actions_locked(self) -> None:
        if self.player_avatar.daily_action_day != self.day:
            self.player_avatar.daily_action_day = self.day
            self.player_avatar.daily_action_counts = {}

    def _check_and_consume_player_action_locked(
        self,
        action: str,
        *,
        target_key: str | None = None,
        target_limit: int | None = None,
    ) -> None:
        self._sync_player_daily_actions_locked()
        counts = self.player_avatar.daily_action_counts
        limit = PLAYER_DAILY_ACTION_LIMITS.get(action)
        if limit is not None:
            used = counts.get(action, 0)
            if used >= limit:
                raise ActionLimitExceededError(
                    action=action, used=used, limit=limit, resets_on_day=self.day + 1
                )
        if target_key and target_limit is not None:
            t_used = counts.get(target_key, 0)
            if t_used >= target_limit:
                raise ActionLimitExceededError(
                    action=target_key,
                    used=t_used,
                    limit=target_limit,
                    resets_on_day=self.day + 1,
                    detail=f"Daily per-target limit reached for {target_key} ({t_used}/{target_limit}). Resets on Day {self.day + 1}.",
                )
        if limit is not None:
            counts[action] = counts.get(action, 0) + 1
        if target_key and target_limit is not None:
            counts[target_key] = counts.get(target_key, 0) + 1

    def _can_villager_act_locked(self, villager: VillagerState, action: str) -> bool:
        if villager.daily_action_day != self.day:
            villager.daily_action_day = self.day
            villager.daily_action_counts = {}
        limit = VILLAGER_DAILY_ACTION_LIMITS.get(action)
        if limit is None:
            return True
        return villager.daily_action_counts.get(action, 0) < limit

    def _record_villager_action_locked(self, villager: VillagerState, action: str) -> None:
        if villager.daily_action_day != self.day:
            villager.daily_action_day = self.day
            villager.daily_action_counts = {}
        villager.daily_action_counts[action] = villager.daily_action_counts.get(action, 0) + 1

    def _apply_villager_reaction_locked(
        self,
        villager: VillagerState,
        mood: str | None,
        mutation: ScheduleMutation | None,
        cur_min: int,
        *,
        event_valence: int = 0,
    ) -> tuple[bool, str | None]:
        """Apply validated mood shift (coupled via holistic emotion) & same-day schedule splice under self._lock."""
        if mood or event_valence != 0:
            compute_holistic_emotion(
                villager=villager,
                conflicts=self.conflicts,
                relationships=self.relationships,
                recent_event_valence=event_valence,
                llm_mood_hint=mood,
                weather_condition=self.weather.condition.value,
                villager_median_gold=self._median_villager_gold_locked(),
            )
        if mutation is None:
            return False, None

        prev_zone = active_schedule_block(villager, cur_min).zone_id
        updated_sched, applied = apply_same_day_schedule_mutation(
            villager.schedule, mutation, cur_min, absorb_leading_sliver=True
        )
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
        prev_speed = self.speed
        self.speed = speed
        snap = self.get_snapshot(for_save=True)
        self._save_snapshot_sync(snap)
        if prev_speed != speed:
            self.audit.record_event(
                category="lifecycle",
                event_type="speed_changed",
                summary=f"Simulation speed changed {prev_speed}x -> {speed}x",
                payload={"previousSpeed": prev_speed, "speed": speed},
            )
        return snap

    async def set_speed_async(self, speed: int) -> WorldSnapshot:
        if speed not in (0, 1, 2, 4):
            raise ValueError("speed must be one of 0, 1, 2, 4")
        async with self._lock:
            prev_speed = self.speed
            self.speed = speed
            snap = self.get_snapshot(for_save=True)
        await self._save_snapshot_async(snap)
        if prev_speed != speed:
            self.audit.record_event(
                category="lifecycle",
                event_type="speed_changed",
                summary=f"Simulation speed changed {prev_speed}x -> {speed}x",
                payload={"previousSpeed": prev_speed, "speed": speed},
            )
        return snap

    def _reset_v2_world_state(self) -> None:
        seed_villager_inventories(self.villagers)
        seed_villager_economy_and_wants(self.villagers, day=1)
        self.weather = WeatherState()
        self.player_avatar = create_initial_player_avatar()
        self.relationships = create_initial_relationships()
        self.active_events = []
        self.bulletin_board = create_initial_bulletin()
        self.quests = create_initial_quests(1)
        self.chronicle = []
        self.market = create_initial_market(self.villagers)
        self.conflicts = create_initial_conflicts()
        self.community_loans = []
        self.trade_credits = []
        self.wholesale_history = {}
        self._pending_econ_memories = []
        self.harvest_fair = None
        self.artisan_champion_id = None
        self.artisan_champion_name = None
        self.artisan_champion_day = None
        self.artisan_champion_history = []
        self.fair_culinary_history = []
        self.fair_artisan_history = []
        self.steward_history = []
        self._day_weather_counts = {self.weather.condition: 1}
        self._villager_events_by_day = {}
        self._emergent_conflicts_by_day = {}
        self._day_dialogue_count = 0
        self._last_autonomous_vote_day = None
        self._last_freshness_hook_by_villager.clear()

    def reset_world(self) -> WorldSnapshot:
        prev_snap = self.get_snapshot()
        prev_run_id = self.run_id
        self.audit.finish_run(prev_snap, reason="reset")
        self.audit.flush(timeout=4.0)
        self._world_epoch += 1
        for task in list(self._active_tasks):
            task.cancel()
        self._active_tasks.clear()
        self._bubble_ttl.clear()
        self._recent_dialogue.clear()
        self._villager_active_day.clear()
        self._memory_cache.clear()
        self._last_pair_conversation_minute.clear()
        self._pending_replan_day = None
        self._pending_tabloid_job = None
        self._pending_season_refresh_day = None
        self._live_session_prev_state.clear()
        self.repo.clear_world(self.world_id)
        self.run_id = new_run_id()
        self._saved_seq = 0
        self.day = 1
        self.game_minute = 360
        self.speed = self._reset_default_speed
        self._last_planned_day = 1
        self.villagers = {v.id: v for v in create_initial_villagers()}
        self._reset_v2_world_state()
        snap = self.get_snapshot(for_save=True)
        self._save_snapshot_sync(snap, observe=False)
        self.audit.start_run(snap, writer_id=self.writer_id, resumed=False, previous_run_id=prev_run_id)
        return snap

    async def reset_world_async(self) -> WorldSnapshot:
        async with self._lock:
            self._resetting = True
            prev_snap = self.get_snapshot()
            prev_run_id = self.run_id
            prev_titles = {c.title for c in self.conflicts} | set(self._last_reset_conflict_titles)
            self._world_epoch += 1
            epoch = self._world_epoch
            tasks = list(self._active_tasks)
            self._active_tasks.clear()
            for task in tasks:
                task.cancel()
            self._bubble_ttl.clear()
            self._recent_dialogue.clear()
            self._villager_active_day.clear()
            self._memory_cache.clear()
            self._last_pair_conversation_minute.clear()
            self._pending_replan_day = None
            self._pending_tabloid_job = None
            self._pending_econ_memories.clear()
            self._pending_season_refresh_day = None
            self._season_refresh_keep_active = False
            self._live_session_prev_state.clear()
            self.run_id = new_run_id()
            self._saved_seq = 0
            self.day = 1
            self.game_minute = 360
            self.speed = self._reset_default_speed
            self._last_planned_day = 1
            self.villagers = {v.id: v for v in create_initial_villagers()}
            self._reset_v2_world_state()
            init_total = self._total_minutes()
            self._last_needs_minute = init_total
            self._last_prod_minute = init_total
            self._last_civic_minute = init_total
            self._last_meal_minute.clear()
            villagers_copy = {vid: v.model_copy(deep=True) for vid, v in self.villagers.items()}
            can_use_llm = self.cognitive.can_attempt_background_cognition()
            new_run_id_val = self.run_id
        try:
            self.audit.finish_run(prev_snap, reason="reset")
            await asyncio.to_thread(self.audit.flush, 4.0)
            self.audit.update_clock(
                run_id=new_run_id_val,
                world_id=self.world_id,
                day=1,
                game_minute=360,
                speed=self._reset_default_speed,
            )

            # v2.4: Dynamically generate fresh MAJOR conflicts & CORE villager objectives on every reset!
            raw_llm_scenario = None
            if can_use_llm:
                try:
                    raw_llm_scenario = await asyncio.wait_for(
                        self.cognitive.generate_dynamic_world_scenario(villagers_copy, previous_titles=prev_titles),
                        timeout=26.0,
                    )
                except Exception as exc:
                    logger.warning("Dynamic reset scenario LLM skipped: %s", exc)

            # v2.28 BUG-V227-01: Clear persisted repo FIRST while `_resetting=True` (gating ticks & cache fills),
            # then finalize the fresh snapshot, re-clear `_memory_cache`, persist, and call `audit.start_run`
            # BEFORE releasing `_resetting` so zero phantom cross-run diffs or leaked memories can occur.
            await self._repo_call(self.repo.clear_world, self.world_id, timeout=RESET_IO_TIMEOUT_SEC)

            async with self._lock:
                self._memory_cache.clear()
                if self._world_epoch == epoch:
                    generated_conflicts = (
                        apply_llm_generated_scenario(self.villagers, raw_llm_scenario, day=1)
                        if isinstance(raw_llm_scenario, dict)
                        else None
                    )
                    if generated_conflicts:
                        self.conflicts = generated_conflicts
                    else:
                        fallback_conflicts, _arc_id = generate_dynamic_scenario_fallback(
                            self.villagers, previous_titles=prev_titles, day=1
                        )
                        self.conflicts = fallback_conflicts
                    self._last_reset_conflict_titles = {c.title for c in self.conflicts}
                    self.projects = create_initial_projects()
                    self.alliances = []
                    self.steward = None
                    self._endorsed_steward_id = None
                    self.community_loans = []
                    self.trade_credits = []
                    self.wholesale_history = {}
                    self.harvest_fair = None
                    self.artisan_champion_id = None
                    self.artisan_champion_name = None
                    self.artisan_champion_day = None
                    self.artisan_champion_history = []
                    self.fair_culinary_history = []
                    self.fair_artisan_history = []
                    self.steward_history = []
                    align_relationships_with_conflicts(self.relationships, self.conflicts)
                    sync_conflict_crisis_and_consequences(
                        conflicts=self.conflicts,
                        relationships=self.relationships,
                        market=self.market,
                        villagers=self.villagers,
                        active_events=self.active_events,
                        bulletin_board=self.bulletin_board,
                        day=self.day,
                        game_minute=self.game_minute,
                        alliances=self.alliances,
                    )
                snap = self.get_snapshot(for_save=True)
            await self._repo_call(self.repo.save_snapshot, snap, timeout=RESET_IO_TIMEOUT_SEC)
            self.audit.start_run(snap, writer_id=self.writer_id, resumed=False, previous_run_id=prev_run_id)
            return snap
        finally:
            async with self._lock:
                if self._world_epoch == epoch:
                    self._resetting = False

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

    def _advance_player_avatar_step(self) -> None:
        if not self.player_avatar.path:
            return
        prev = self.player_avatar.position
        nxt = self.player_avatar.path.pop(0)
        if nxt.x > prev.x:
            self.player_avatar.facing = "right"
        elif nxt.x < prev.x:
            self.player_avatar.facing = "left"
        elif nxt.y > prev.y:
            self.player_avatar.facing = "down"
        elif nxt.y < prev.y:
            self.player_avatar.facing = "up"
        self.player_avatar.position = nxt
        self.player_avatar.current_zone = find_zone_for_coord(nxt)

    def _record_dialogue_count_locked(self, turn_day: int, count: int = 1) -> None:
        """v2.23 BUG-V222-01 / v2.25: Keep Chronicle dialogue counts exact (including tabloid editions without regex)."""
        if turn_day == self.day:
            self._day_dialogue_count += count
            return
        for idx in range(len(self.chronicle) - 1, -1, -1):
            ed = self.chronicle[idx]
            if ed.day == turn_day:
                updates: dict[str, Any] = {}
                if ed.dialogue_count is not None:
                    updates["dialogue_count"] = ed.dialogue_count + count
                marker = " recorded exchange"
                pos = ed.summary.find(marker)
                if pos > 0:
                    num_start = pos
                    while num_start > 0 and ed.summary[num_start - 1].isdigit():
                        num_start -= 1
                    if num_start < pos:
                        new_n = int(ed.summary[num_start:pos]) + count
                        word = "exchange" if new_n == 1 else "exchanges"
                        after = pos + len(marker) + (
                            1 if ed.summary[pos + len(marker) : pos + len(marker) + 1] == "s" else 0
                        )
                        updates["summary"] = f"{ed.summary[:num_start]}{new_n} recorded {word}{ed.summary[after:]}"
                if updates:
                    self.chronicle[idx] = ed.model_copy(update=updates)
                break

    def _on_day_rollover_locked(self, prev_day: int) -> None:
        villager_names = {v.id: v.name for v in self.villagers.values()}
        extra_highlights: list[str] = []
        hot_conflicts = sorted(
            [c for c in self.conflicts if c.status in ("ACTIVE", "ESCALATING")],
            key=lambda c: c.tension,
            reverse=True,
        )
        if hot_conflicts:
            top_c = hot_conflicts[0]
            extra_highlights.append(
                f"Village Debate: {top_c.title} ({top_c.status.title()}, tension {top_c.tension}/100)."
            )
        if self.market.total_volume_gold > 0:
            extra_highlights.append(
                f"Market Pulse: {self.market.total_volume_gold}g traded so far (price index {self.market.inflation_index:.2f}x)."
            )
        edition = build_chronicle_edition(
            day=prev_day,
            weather=self.weather,
            recent_dialogue=list(self._recent_dialogue),
            active_events=list(self.active_events),
            relationships=self.relationships,
            bulletin_board=self.bulletin_board,
            day_weather_counts=dict(self._day_weather_counts),
            villager_names=villager_names,
            extra_highlights=extra_highlights,
            day_dialogue_count=self._day_dialogue_count,
        )
        self._day_dialogue_count = 0
        self.player_avatar.daily_action_day = self.day
        self.player_avatar.daily_action_counts = {}
        self.player_avatar.live_rel_delta_day = self.day
        self.player_avatar.live_aff_delta_by_villager = {}
        self.player_avatar.live_trust_delta_by_villager = {}
        self.chronicle = [*self.chronicle, edition][-10:]
        # v2.25 BUG-V224-04: Dissolve any coalition pact whose members have turned hostile or lost trust.
        dissolved_pacts = maybe_dissolve_broken_alliances(
            villagers=self.villagers,
            relationships=self.relationships,
            alliances=self.alliances,
            bulletin_board=self.bulletin_board,
            day=self.day,
            game_minute=0,
        )
        # v2.25: Capture compact grounded daily facts for async playful cozy-tabloid Chronicle rewrite.
        sorted_wallets = sorted(self.villagers.values(), key=lambda v: v.gold)
        overdue_loans = [
            f"{villager_names.get(ln.borrower_id, ln.borrower_id)} owes {villager_names.get(ln.lender_id, ln.lender_id)} {ln.amount_gold + ln.interest_gold}g (since D{ln.issued_day})"
            for ln in self.community_loans
            if ln.status == "ACTIVE" and (self.day - ln.issued_day) >= 3
        ][:3]
        recent_quotes = [
            f"{t.speaker_name}: \"{t.text[:110]}\""
            for t in list(self._recent_dialogue)[-8:]
            if t.game_day == prev_day
        ][-3:]
        hostile_edges = [
            f"{villager_names.get(e.source_id, e.source_id)} & {villager_names.get(e.target_id, e.target_id)} ({e.label}, aff {e.affinity:+d}, trust {e.trust})"
            for e in sorted(self.relationships, key=lambda x: x.affinity)[:2]
            if e.affinity <= -15
        ]
        self._pending_tabloid_job = (
            prev_day,
            {
                "dialogueCount": edition.dialogue_count or 0,
                "richest": f"{sorted_wallets[-1].name} ({sorted_wallets[-1].gold}g)" if sorted_wallets else None,
                "poorest": f"{sorted_wallets[0].name} ({sorted_wallets[0].gold}g)" if sorted_wallets else None,
                "treasuryGold": self.market.treasury_gold,
                "inflationIndex": round(self.market.inflation_index, 2),
                "hotConflicts": [f"{c.title} (tension {c.tension}/100, {c.status})" for c in hot_conflicts[:2]],
                "dissolvedAlliances": [p.name for p in dissolved_pacts],
                "overdueLoans": overdue_loans,
                "overdueCredits": [
                    f"{villager_names.get(cr.buyer_id, cr.buyer_id)} owes {villager_names.get(cr.seller_id, cr.seller_id)} {cr.amount_gold}g tab (due D{cr.due_day})"
                    for cr in self.trade_credits
                    if cr.status == "ACTIVE" and cr.due_day <= self.day
                ][:3],
                "caravanBoom": [ITEM_BY_ID[i].name for i in self.market.caravan_boom_items if i in ITEM_BY_ID],
                "totalTaxGold": self.market.total_tax_collected_gold,
                "topRivalries": hostile_edges,
                "recentBulletins": [p.title for p in self.bulletin_board if p.day >= prev_day][-4:],
                "overheardQuotes": recent_quotes,
            },
        )
        avg_w_mid = (
            sum(v.gold for v in self.villagers.values()) / max(1, len(self.villagers))
            if self.villagers
            else 85.0
        )
        for v in self.villagers.values():
            v.daily_action_day = self.day
            v.daily_action_counts = {}
            prune_stale_beliefs(v, self.day, max_age_days=3)
            evaluate_villager_wants(v, self.conflicts, self.day, avg_wallet=avg_w_mid)
        apply_daily_upkeep_and_shocks(
            villagers=self.villagers,
            weather_condition=self.weather.condition,
            day=self.day,
            bulletin_board=self.bulletin_board,
        )
        had_festival_prev = any(e.kind == "FESTIVAL" and e.day == prev_day for e in self.active_events)
        fiscal = apply_daily_fiscal_policy_and_sinks(
            market=self.market,
            villagers=self.villagers,
            day=self.day,
            steward_policy_code=self.steward.policy_code if self.steward else None,
            had_festival=had_festival_prev,
            player_gold=self.player_avatar.gold,
        )
        if fiscal["levyCollected"] or fiscal["stipendsPaid"] or fiscal["externalSink"]:
            recips = ", ".join(fiscal.get("stipendRecipients") or [])
            recip_suffix = f" [{recips}]" if recips else ""
            self.audit.record_event(
                category="trade",
                event_type="daily_fiscal_settlement",
                summary=(
                    f"Day {self.day} fiscal: levy +{fiscal['levyCollected']}g, "
                    f"stipends -{fiscal['stipendsPaid']}g{recip_suffix}, sink -{fiscal['externalSink']}g "
                    f"(treasury={self.market.treasury_gold}g, M1={fiscal['moneySupply']}g)"
                ),
                payload={**fiscal, "treasuryGold": self.market.treasury_gold},
                day=self.day,
                game_minute=0,
            )
        self.conflicts = archive_stale_emergent_conflicts(self.conflicts, self.day)
        apply_daily_reputation_equilibrium(self.villagers, self.relationships)
        decay_market_demand(self.market)
        festival = create_scheduled_festival_event(self.day)
        if festival is not None:
            self.active_events = [*self.active_events[-5:], festival]
        open_quests = [q for q in self.quests if q.status in ("OPEN", "ACTIVE")]
        if len(open_quests) < 2:
            self.quests = [*self.quests, *create_initial_quests(self.day)[:2]][-12:]
        self.weather = compute_weather_transition(self.day, self.game_minute)
        recompute_market_prices(
            self.market,
            self.villagers,
            self.weather,
            self.active_events,
            conflicts=self.conflicts,
            steward_policy_code=self.steward.policy_code if self.steward else None,
            player_gold=self.player_avatar.gold,
        )
        self._day_weather_counts = {self.weather.condition: 1}
        # v2.13: Prune day-keyed dicts & rolling lists so infinite runs stay bounded under Firestore 1 MiB.
        self.bulletin_board = self.bulletin_board[-20:]
        self.active_events = self.active_events[-12:]
        self.projects = self.projects[-8:]
        self._villager_events_by_day = {
            d: cnt for d, cnt in self._villager_events_by_day.items() if d >= self.day - 2
        }
        self._emergent_conflicts_by_day = {
            d: cnt for d, cnt in self._emergent_conflicts_by_day.items() if d >= self.day - 2
        }
        season_day = ((self.day - 1) % 10) + 1
        _cr_notes, cr_defaults = settle_trade_credits(
            villagers=self.villagers,
            relationships=self.relationships,
            trade_credits=self.trade_credits,
            market=self.market,
            conflicts=self.conflicts,
            day=self.day,
        )
        for bid, sid, amt in cr_defaults:
            bn = villager_names.get(bid, bid)
            sn = villager_names.get(sid, sid)
            self._pending_econ_memories.append((bid, f"Day {self.day}: Defaulted on a {amt}g trade tab with {sn}.", self.day, "credit_default"))
            self._pending_econ_memories.append((sid, f"Day {self.day}: {bn} defaulted on a {amt}g trade tab owed to me.", self.day, "credit_default"))
        tier_changes = apply_daily_craft_xp_decay(
            self.villagers,
            prev_day=prev_day,
            is_season_start=(self.day > 1 and season_day == 1),
        )
        for vid, old_t, new_t in tier_changes:
            if "GRANDMASTER" in (old_t, new_t) or "MASTER" in (old_t, new_t):
                vname = villager_names.get(vid, vid)
                self._pending_econ_memories.append(
                    (vid, f"Day {self.day}: Guild Craft Mastery rank changed from {old_t} to {new_t} for {vname}.", self.day, "mastery_rank")
                )
        prune_wholesale_history(self.wholesale_history, self.day)
        # v2.13/v2.22: Repeating 10-day seasons — clear endorsement for next term & rotate/top-up MAJOR conflicts.
        if self.day > 1 and season_day == 1:
            self._endorsed_steward_id = None
            for v in self.villagers.values():
                v.season_craft_xp = 0
            majors = [c for c in self.conflicts if c.scope == "MAJOR"]
            active_majors = [c for c in majors if c.status not in ("RESOLVED", "COMPROMISED")]
            resolved_majors = [c for c in majors if c.status in ("RESOLVED", "COMPROMISED")]
            if not active_majors:
                self._pending_season_refresh_day = self.day
                prior = set(self._last_reset_conflict_titles) | {c.title for c in self.conflicts}
                fresh_majors, _arc = generate_dynamic_scenario_fallback(
                    self.villagers, previous_titles=prior, day=self.day
                )
                emergents = [c for c in self.conflicts if c.scope == "EMERGENT"][-3:]
                self.conflicts = [*fresh_majors, *emergents]
                self._last_reset_conflict_titles = set(list(prior)[-15:]) | {c.title for c in fresh_majors}
                # v2.26 BUG-V225-04: Do NOT call align_relationships_with_conflicts on Season 2+ rollovers
                # (keeps earned friendships & alliances intact instead of hard-dropping to 0/-14 twice).
            elif len(active_majors) < 2:
                # v2.28 BUG-V227-03: Also request async LLM scenario generation to fill missing MAJOR slot(s)
                # (keeping existing active MAJORs) and prevent repeating the exact same static fallback title.
                self._pending_season_refresh_day = self.day
                self._season_refresh_keep_active = True
                prior = set(self._last_reset_conflict_titles) | {c.title for c in self.conflicts}
                prior_low = {t.lower() for t in prior}
                fresh_majors, _arc = generate_dynamic_scenario_fallback(
                    self.villagers, previous_titles=prior, day=self.day
                )
                if fresh_majors:
                    fresh_one = next((c for c in fresh_majors if c.title.lower() not in prior_low), fresh_majors[0])
                    if fresh_one.title.lower() in prior_low:
                        season_idx = ((self.day - 1) // 10) + 1
                        fresh_one.title = f"{fresh_one.title[:70]} (Season {season_idx})"
                    emergents = [c for c in self.conflicts if c.scope == "EMERGENT"][-3:]
                    self.conflicts = [*resolved_majors[-2:], *active_majors, fresh_one, *emergents]
                    self._last_reset_conflict_titles = set(list(prior)[-25:]) | {fresh_one.title}

        # v2.31: Thaw peaceful rivalries (+2/day) & refresh holistic emotions at midnight so stale Season N-1 drivers clear immediately.
        thaw_peaceful_rivalries(self.relationships, self.conflicts)
        med_after = self._median_villager_gold_locked()
        for v in self.villagers.values():
            evaluate_villager_wants(v, self.conflicts, self.day, avg_wallet=avg_w_mid)
            compute_holistic_emotion(
                villager=v,
                conflicts=self.conflicts,
                relationships=self.relationships,
                weather_condition=self.weather.condition.value,
                villager_median_gold=med_after,
            )

    def step_deterministic(self, ticks: int = 1, persist: bool = True) -> list[tuple[str, str]]:
        """Advance clock, schedules, living-world systems, and tile movement synchronously."""
        proximity_pairs: list[tuple[str, str]] = []
        if ticks <= 0 or self._shutting_down or self._resetting:
            return proximity_pairs
        if self.speed == 0:
            for _ in range(ticks):
                self._advance_player_avatar_step()
            return proximity_pairs

        for _ in range(ticks):
            self._subtick_counter += 1
            self._advance_player_avatar_step()
            prev_day = self.day
            new_min = self.game_minute + self.speed
            if new_min >= 1440:
                self.day += new_min // 1440
                self.game_minute = new_min % 1440
                if self.day > prev_day:
                    self._pending_replan_day = self.day
                    self._on_day_rollover_locked(prev_day)
            else:
                self.game_minute = new_min

            if self.game_minute >= self.weather.next_change_minute:
                self.weather = compute_weather_transition(self.day, self.game_minute)
            if self._subtick_counter % 16 == 0 and 360 <= self.game_minute <= 1320:
                self._day_weather_counts[self.weather.condition] = (
                    self._day_weather_counts.get(self.weather.condition, 0) + 1
                )

            for evt in self.active_events:
                was_active = evt.active
                evt.active = evt.day == self.day and evt.start_minute <= self.game_minute < evt.end_minute
                if evt.active and not was_active:
                    # Scheduled event just started — emotion/need-aware invites (no forced 'excited' on starving/bitter villagers!)
                    is_crisis_or_council = evt.created_by in ("village-crisis", "town-council")
                    for v in self.villagers.values():
                        if v.activity == ActivityType.SLEEPING or self.game_minute >= 1380:
                            continue
                        # Skip cozy leisure festivals if hungry, exhausted, or deeply upset!
                        if not is_crisis_or_council and (
                            v.needs.hunger <= 20 or v.needs.energy <= 20 or v.emotion_valence <= -25
                        ):
                            continue
                        mut = ScheduleMutation(
                            startMinute=self.game_minute,
                            endMinute=min(1440, evt.end_minute),
                            zoneId=evt.zone_id,
                            activity=ActivityType.SOCIALIZING,
                            description=f"Attending {evt.title} at {ZONE_BY_ID[evt.zone_id].name}",
                            reason=f"World event: {evt.title}",
                        )
                        v_hint = "tense" if evt.created_by == "village-crisis" else None
                        self._apply_villager_reaction_locked(v, v_hint, mut, self.game_minute)
                        compute_holistic_emotion(
                            villager=v,
                            conflicts=self.conflicts,
                            relationships=self.relationships,
                            recent_event_valence=-12 if evt.created_by == "village-crisis" else 10,
                            llm_mood_hint=v_hint,
                        )
                        v.known_gossip = [*v.known_gossip, f"Event: {evt.title} — {evt.description[:80]}"][-8:]

            for vid in list(self._bubble_ttl):
                self._bubble_ttl[vid] -= 1
                if self._bubble_ttl[vid] <= 0:
                    del self._bubble_ttl[vid]
                    if vid in self.villagers:
                        self.villagers[vid].speech_bubble = None

            # v2.4: Strictly game-minute-driven (100% speed-invariant across 1x, 2x, 4x!)
            now_total_step = self._total_minutes()
            needs_due = (now_total_step - self._last_needs_minute) >= 8
            if needs_due:
                self._last_needs_minute = now_total_step
            prod_due = (now_total_step - self._last_prod_minute) >= 60
            if prod_due:
                self._last_prod_minute = now_total_step
            civic_due = (now_total_step - self._last_civic_minute) >= 120
            if civic_due:
                self._last_civic_minute = now_total_step

            by_zone: dict[ZoneId, list[VillagerState]] = {}
            for v in self.villagers.values():
                by_zone.setdefault(v.current_zone, []).append(v)

            for idx, villager in enumerate(self.villagers.values()):
                if needs_due:
                    # Speed-invariant 1-unit circadian tick per 8 game-minutes (identical at 1x and 4x!)
                    # v2.22: Never let an in-flight LLM call/retry freeze drain a conversing villager to 0.
                    prev_energy = villager.needs.energy
                    prev_hunger = villager.needs.hunger
                    tick_villager_needs(villager, 1, tick_index=(now_total_step // 8))
                    if villager.active_conversation_id is not None:
                        villager.needs.energy = max(villager.needs.energy, min(prev_energy, 12))
                        villager.needs.hunger = max(villager.needs.hunger, min(prev_hunger, 18))
                    maybe_apply_need_detour(villager, self.game_minute, total_minute=now_total_step)
                # Speed-invariant meal settlement: NEVER skips a 30-45m EATING block at 4x speed!
                # v2.12.2 BUG-V2121-02: Also settle if scheduled EATING while walking in critically hungry,
                # and grant a home kitchen snack if entering SLEEPING critically hungry so nobody sleeps at hunger==0!
                sched_blk = active_schedule_block(villager, self.game_minute)
                if villager.activity == ActivityType.SLEEPING and villager.needs.hunger < 25:
                    has_snack_means = villager.gold >= 15 or any(
                        villager.inventory.get(fid, 0) > 0
                        for fid in ("hearth_stew", "river_trout", "rosemary_sourdough", "wild_berries")
                    )
                    floor_h = 30 if has_snack_means else 18
                    if villager.needs.hunger < floor_h:
                        villager.needs.hunger = floor_h
                if (
                    (
                        villager.activity == ActivityType.EATING
                        or (sched_blk.activity == ActivityType.EATING and villager.needs.hunger <= 25)
                    )
                    and villager.needs.hunger < 72
                    and (now_total_step - self._last_meal_minute.get(villager.id, -1000)) >= 60
                    and self._can_villager_act_locked(villager, "meal")
                ):
                    meal_note = settle_villager_meal(
                        villager=villager,
                        villagers=self.villagers,
                        market=self.market,
                        day=self.day,
                        game_minute=self.game_minute,
                        steward_policy_code=self.steward.policy_code if self.steward else None,
                        relationships=self.relationships,
                        conflicts=self.conflicts,
                    )
                    if meal_note:
                        villager.last_meal_note = (
                            f"Day {self.day} {self.game_minute // 60:02d}:{self.game_minute % 60:02d}: {meal_note}"
                        )[:160]
                    self._record_villager_action_locked(villager, "meal")
                    self._last_meal_minute[villager.id] = now_total_step
                if prod_due:
                    prod_meta: dict[str, Any] = {}
                    produce_villager_work_item(
                        villager,
                        weather_condition=self.weather.condition,
                        day=self.day,
                        meta_out=prod_meta,
                    )
                    if prod_meta.get("usedInput"):
                        award_craft_xp(
                            villager,
                            1,
                            day=self.day,
                            is_apprentice_grant=(
                                self.steward is not None and self.steward.policy_code == "ARTISAN_APPRENTICE_GRANT"
                            ),
                            all_villagers=self.villagers,
                        )
                    evaluate_villager_wants(
                        villager,
                        self.conflicts,
                        self.day,
                        avg_wallet=sum(vv.gold for vv in self.villagers.values()) / max(1, len(self.villagers)),
                    )
                    same_zone_others = [o for o in by_zone.get(villager.current_zone, []) if o.id != villager.id]
                    compute_holistic_emotion(
                        villager=villager,
                        conflicts=self.conflicts,
                        relationships=self.relationships,
                        nearby_villager_ids=[o.id for o in same_zone_others],
                        weather_condition=self.weather.condition.value,
                        villager_median_gold=self._median_villager_gold_locked(),
                        nearby_villager_golds={o.id: o.gold for o in same_zone_others},
                    )
                if civic_due:
                    if villager.activity in (ActivityType.WORKING, ActivityType.REFLECTING):
                        consume_villager_daily_items(villager, villagers=self.villagers)
                        if self._can_villager_act_locked(villager, "stance_shift") and maybe_evaluate_organic_stance_shift(
                            villager=villager,
                            conflicts=self.conflicts,
                            relationships=self.relationships,
                        ):
                            self._record_villager_action_locked(villager, "stance_shift")
                    maybe_schedule_shopping_errand(
                        buyer=villager,
                        villagers=self.villagers,
                        market=self.market,
                        conflicts=self.conflicts,
                        relationships=self.relationships,
                        alliances=self.alliances,
                        projects=self.projects,
                        quests=self.quests,
                        trade_credits=self.trade_credits,
                        day=self.day,
                        cur_min=self.game_minute,
                        total_minute=now_total_step,
                        champion_ids=active_champion_ids(
                            self.harvest_fair, self.artisan_champion_id, self.artisan_champion_day, self.day
                        ),
                    )
                    compute_emotion_objective_behavior_detour(
                        villager=villager,
                        conflicts=self.conflicts,
                        relationships=self.relationships,
                        same_zone_villagers=by_zone.get(villager.current_zone, []),
                        cur_min=self.game_minute,
                    )
                if self.weather.condition in (WeatherType.RAIN, WeatherType.THUNDERSTORM):
                    apply_weather_shelter(villager, self.weather, self.game_minute)
                if villager.current_zone == ZoneId.TOWN_SQUARE and villager.activity != ActivityType.SLEEPING:
                    for post in self.bulletin_board[-5:]:
                        if villager.id not in post.read_by:
                            post.read_by.append(villager.id)
                            snippet = f"Read notice '{post.title}': {truncate_clean(post.body, 80)}"
                            if snippet not in villager.known_gossip:
                                villager.known_gossip = [*villager.known_gossip, snippet][-8:]

                if villager.active_conversation_id is not None:
                    continue

                block = active_schedule_block(villager, self.game_minute)
                # Recompute route cleanly if schedule target zone changed mid-walk
                if villager.path and find_zone_for_coord(villager.path[-1]) != block.zone_id:
                    villager.path = []

                if villager.path:
                    # v2.6 BUG-V25-01: Speed-invariant walking (1 tile per game-minute across 1x, 2x, and 4x!)
                    tile_steps = max(1, min(self.speed, 4))
                    next_tile = villager.position
                    for _ in range(tile_steps):
                        if not villager.path:
                            break
                        next_tile = villager.path.pop(0)
                    villager.position = next_tile
                    villager.current_zone = find_zone_for_coord(next_tile)
                    if not villager.path and villager.current_zone == block.zone_id:
                        villager.activity = block.activity
                        villager.activity_label = block.description
                    else:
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
                # v2.29: Settle pending SHOPPING errand as soon as the villager reaches the seller's shop
                if villager.activity == ActivityType.SHOPPING and villager.shopping_target_seller_id:
                    shop_msg = execute_shopping_errand(
                        buyer=villager,
                        villagers=self.villagers,
                        market=self.market,
                        conflicts=self.conflicts,
                        relationships=self.relationships,
                        alliances=self.alliances,
                        trade_credits=self.trade_credits,
                        day=self.day,
                        game_minute=self.game_minute,
                        steward_policy_code=self.steward.policy_code if self.steward else None,
                        champion_ids=active_champion_ids(
                            self.harvest_fair, self.artisan_champion_id, self.artisan_champion_day, self.day
                        ),
                    )
                    if shop_msg:
                        villager.speech_bubble = shop_msg[:180]
                        self._bubble_ttl[villager.id] = 8

            if prod_due:
                recompute_market_prices(
                    self.market,
                    self.villagers,
                    self.weather,
                    self.active_events,
                    conflicts=self.conflicts,
                    steward_policy_code=self.steward.policy_code if self.steward else None,
                    player_gold=self.player_avatar.gold,
                )
            if civic_due:
                sync_conflict_crisis_and_consequences(
                    conflicts=self.conflicts,
                    relationships=self.relationships,
                    market=self.market,
                    villagers=self.villagers,
                    active_events=self.active_events,
                    bulletin_board=self.bulletin_board,
                    day=self.day,
                    game_minute=self.game_minute,
                    alliances=self.alliances,
                )
                voted_conflict, _vote_res = maybe_run_autonomous_town_vote(
                    conflicts=self.conflicts,
                    relationships=self.relationships,
                    villagers=self.villagers,
                    active_events=self.active_events,
                    bulletin_board=self.bulletin_board,
                    alliances=self.alliances,
                    steward=self.steward,
                    day=self.day,
                    game_minute=self.game_minute,
                    last_autonomous_vote_day=self._last_autonomous_vote_day,
                )
                if voted_conflict is not None:
                    self._last_autonomous_vote_day = self.day
                    recompute_market_prices(
                        self.market,
                        self.villagers,
                        self.weather,
                        self.active_events,
                        conflicts=self.conflicts,
                        steward_policy_code=self.steward.policy_code if self.steward else None,
                        player_gold=self.player_avatar.gold,
                    )
                spawned_em = maybe_spawn_emergent_world_conflict(
                    villagers=self.villagers,
                    market=self.market,
                    conflicts=self.conflicts,
                    day=self.day,
                    emergent_created_today=self._emergent_conflicts_by_day.get(self.day, 0),
                    loans=self.community_loans,
                )
                if spawned_em is not None:
                    self._emergent_conflicts_by_day[self.day] = (
                        self._emergent_conflicts_by_day.get(self.day, 0) + 1
                    )
                # v2.29: Any-producer need-driven bulk wholesale (backed by durable wholesale_history & credit tabs)
                run_eatery_wholesale_orders(
                    villagers=self.villagers,
                    market=self.market,
                    conflicts=self.conflicts,
                    relationships=self.relationships,
                    day=self.day,
                    game_minute=self.game_minute,
                    weather_condition=self.weather.condition,
                    steward_policy_code=self.steward.policy_code if self.steward else None,
                    alliances=self.alliances,
                    champion_ids=active_champion_ids(
                        self.harvest_fair, self.artisan_champion_id, self.artisan_champion_day, self.day
                    ),
                    wholesale_history=self.wholesale_history,
                    trade_credits=self.trade_credits,
                )
                maybe_post_villager_town_notice(
                    villagers=self.villagers,
                    market=self.market,
                    conflicts=self.conflicts,
                    bulletin_board=self.bulletin_board,
                    day=self.day,
                    game_minute=self.game_minute,
                )
                maybe_spawn_reconciliation_quest_and_thaw(
                    villagers=self.villagers,
                    relationships=self.relationships,
                    conflicts=self.conflicts,
                    quests=self.quests,
                    active_events=self.active_events,
                    day=self.day,
                )
                maybe_villager_contribute_to_project(
                    projects=self.projects,
                    villagers=self.villagers,
                    relationships=self.relationships,
                    active_events=self.active_events,
                    bulletin_board=self.bulletin_board,
                    day=self.day,
                    game_minute=self.game_minute,
                    market=self.market,
                )
                maybe_spawn_followup_guild_project(
                    projects=self.projects,
                    bulletin_board=self.bulletin_board,
                    day=self.day,
                    game_minute=self.game_minute,
                )
                maybe_form_village_alliances(
                    villagers=self.villagers,
                    relationships=self.relationships,
                    conflicts=self.conflicts,
                    projects=self.projects,
                    alliances=self.alliances,
                    bulletin_board=self.bulletin_board,
                    day=self.day,
                    game_minute=self.game_minute,
                )
                embargo_imports: list[tuple[str, str, int]] = []
                maybe_spawn_traveling_caravan(
                    market=self.market,
                    active_events=self.active_events,
                    bulletin_board=self.bulletin_board,
                    day=self.day,
                    game_minute=self.game_minute,
                    villagers=self.villagers,
                    player_gold=self.player_avatar.gold,
                    conflicts=self.conflicts,
                    relationships=self.relationships,
                    alliances=self.alliances,
                    projects=self.projects,
                    steward_policy_code=self.steward.policy_code if self.steward else None,
                    trade_credits=self.trade_credits,
                    community_loans=self.community_loans,
                    embargo_imports_out=embargo_imports,
                )
                for imp_bid, imp_iid, imp_price in embargo_imports:
                    iname = ITEM_BY_ID[imp_iid].name if imp_iid in ITEM_BY_ID else imp_iid
                    self._pending_econ_memories.append(
                        (
                            imp_bid,
                            f"Day {self.day}: Had to import 1x {iname} from the Traveling Caravan for {imp_price}g after a local embargo.",
                            self.day,
                            "embargo_import",
                        )
                    )
                season_day = ((self.day - 1) % 10) + 1
                season_num = ((self.day - 1) // 10) + 1
                steward_due = self.steward is None or (((self.steward.elected_day - 1) // 10) + 1 < season_num)
                if season_day >= 5 and self.game_minute >= 720 and steward_due:
                    self.steward = run_village_steward_election(
                        villagers=self.villagers,
                        relationships=self.relationships,
                        alliances=self.alliances,
                        active_events=self.active_events,
                        bulletin_board=self.bulletin_board,
                        day=self.day,
                        game_minute=self.game_minute,
                        endorsed_candidate_id=self._endorsed_steward_id,
                        player_reputation=self.player_avatar.reputation,
                    )
                    self.steward_history = [
                        *self.steward_history,
                        f"Day {self.steward.elected_day}: {self.steward.steward_name}",
                    ][-12:]
                    self._schedule_memory_bank_ingest(
                        villager_id=self.steward.steward_id,
                        text=(
                            f"Day {self.steward.elected_day}: Elected Village Steward of Willowbrook, "
                            f"enacting '{self.steward.policy_title}'."
                        ),
                        day=self.day,
                        game_minute=self.game_minute,
                        source="steward_election",
                    )
                if self.steward and self.steward.policy_code == "HARVEST_FESTIVAL_SPIRIT" and any(
                    e.active and e.kind == "FESTIVAL" for e in self.active_events
                ):
                    for v in self.villagers.values():
                        v.needs.social = min(100, v.needs.social + 5)
                        v.needs.inspiration = min(100, v.needs.inspiration + 5)
                maybe_celebrate_villager_birthday(
                    villagers=self.villagers,
                    relationships=self.relationships,
                    bulletin_board=self.bulletin_board,
                    day=self.day,
                    game_minute=self.game_minute,
                )
                maybe_issue_or_repay_community_loan(
                    villagers=self.villagers,
                    relationships=self.relationships,
                    loans=self.community_loans,
                    day=self.day,
                )
                _, civic_cr_defaults = settle_trade_credits(
                    villagers=self.villagers,
                    relationships=self.relationships,
                    trade_credits=self.trade_credits,
                    market=self.market,
                    conflicts=self.conflicts,
                    day=self.day,
                )
                for bid, sid, amt in civic_cr_defaults:
                    bn = self.villagers[bid].name if bid in self.villagers else bid
                    sn = self.villagers[sid].name if sid in self.villagers else sid
                    self._pending_econ_memories.append((bid, f"Day {self.day}: Defaulted on a {amt}g trade tab with {sn}.", self.day, "credit_default"))
                    self._pending_econ_memories.append((sid, f"Day {self.day}: {bn} defaulted on a {amt}g trade tab owed to me.", self.day, "credit_default"))
                if season_day == 7 and self.game_minute >= 840 and (
                    self.harvest_fair is None or self.harvest_fair.day < self.day
                ):
                    self.harvest_fair = run_seasonal_harvest_fair(
                        villagers=self.villagers,
                        active_events=self.active_events,
                        bulletin_board=self.bulletin_board,
                        day=self.day,
                        game_minute=self.game_minute,
                        market=self.market,
                        recent_culinary=self.fair_culinary_history,
                        recent_artisan=self.fair_artisan_history,
                    )
                    self.fair_culinary_history = [*self.fair_culinary_history, self.harvest_fair.culinary_champion_id][-6:]
                    self.fair_artisan_history = [*self.fair_artisan_history, self.harvest_fair.artisan_champion_id][-6:]
                # v2.28 REAL-V227-02: 10-day cadence (D10, D20, D30...) matching one full season.
                if season_day == 10 and self.game_minute >= 1080:
                    artisan_winner: dict[str, str] = {}
                    awarded_msg = maybe_award_seasonal_craft_champion(
                        villagers=self.villagers,
                        market=self.market,
                        bulletin_board=self.bulletin_board,
                        day=self.day,
                        game_minute=self.game_minute,
                        winner_out=artisan_winner,
                        recent_winners=self.artisan_champion_history,
                    )
                    if awarded_msg and artisan_winner.get("id"):
                        self.artisan_champion_id = artisan_winner["id"]
                        self.artisan_champion_name = artisan_winner.get("name")
                        self.artisan_champion_day = self.day
                        self.artisan_champion_history = [*self.artisan_champion_history, artisan_winner["id"]][-6:]

            # v2.4: Overnight sleep guard — block initiating NPC small talk during quiet night hours (23:15-05:30)!
            is_quiet_night = self.game_minute >= 1395 or self.game_minute < 330
            now_total = self._total_minutes()
            active_convs = {
                v.active_conversation_id for v in self.villagers.values() if v.active_conversation_id
            }
            can_cog = self.cognitive.can_attempt_background_cognition()
            max_pairs = (
                MAX_CONCURRENT_CONVERSATIONS
                if self.cognitive.cognitive_status == CognitiveStatus.ONLINE
                else 1
            )
            if not is_quiet_night and len(active_convs) < max_pairs and can_cog:
                vlist = list(self.villagers.values())
                for i in range(len(vlist)):
                    a = vlist[i]
                    if a.active_conversation_id or a.activity == ActivityType.SLEEPING or a.needs.energy <= 18:
                        continue
                    if not self._can_villager_act_locked(a, "npc_chat"):
                        continue
                    if (now_total - a.last_conversation_minute) < NPC_CONVERSATION_COOLDOWN_MINS:
                        continue
                    for j in range(i + 1, len(vlist)):
                        b = vlist[j]
                        if b.active_conversation_id or b.activity == ActivityType.SLEEPING or b.needs.energy <= 18:
                            continue
                        if not self._can_villager_act_locked(b, "npc_chat"):
                            continue
                        if (now_total - b.last_conversation_minute) < NPC_CONVERSATION_COOLDOWN_MINS:
                            continue
                        pair_key = canonical_pair(a.id, b.id)
                        last_pair_min = self._last_pair_conversation_minute.get(pair_key, -10000)
                        if (now_total - last_pair_min) < PAIR_CONVERSATION_COOLDOWN_MINS:
                            continue
                        dist = abs(a.position.x - b.position.x) + abs(a.position.y - b.position.y)
                        if dist <= 3:
                            proximity_pairs.append((a.id, b.id))
                            a.last_conversation_minute = now_total
                            b.last_conversation_minute = now_total
                            self._last_pair_conversation_minute[pair_key] = now_total
                            self._record_villager_action_locked(a, "npc_chat")
                            self._record_villager_action_locked(b, "npc_chat")
                            break
                    if len(active_convs) + len(proximity_pairs) >= max_pairs:
                        break

        if self._subtick_counter % 30 == 0:
            if persist:
                self._save_snapshot_sync(self.get_snapshot(for_save=True))
            else:
                self._dirty_snapshot = True

        return proximity_pairs

    async def step_async(self, ticks: int = 1) -> tuple[list[tuple[str, str]], WorldSnapshot]:
        """Thread/task-safe async simulation tick that offloads snapshot writes & midnight re-planning."""
        replan_day: int | None = None
        tabloid_job: tuple[int, dict[str, Any]] | None = None
        season_refresh_day: int | None = None
        async with self._lock:
            pairs = self.step_deterministic(ticks=ticks, persist=False)
            should_persist = self._dirty_snapshot and not self._shutting_down and not self._resetting
            self._dirty_snapshot = False
            snap = self.get_snapshot(for_save=should_persist)
            if self._pending_replan_day is not None and self._pending_replan_day > self._last_planned_day:
                replan_day = self._pending_replan_day
                self._last_planned_day = replan_day
                self._pending_replan_day = None
            if self._pending_tabloid_job is not None:
                tabloid_job = self._pending_tabloid_job
                self._pending_tabloid_job = None
            if self._pending_season_refresh_day is not None:
                season_refresh_day = self._pending_season_refresh_day
                self._pending_season_refresh_day = None
            econ_mems = list(self._pending_econ_memories)
            self._pending_econ_memories.clear()
        if econ_mems:
            for vid, text, m_day, src in econ_mems:
                try:
                    await self.append_memory_cached(
                        MemoryEntry(
                            memoryId=new_id("mem"),
                            villagerId=vid,
                            summary=text[:280],
                            importance=8,
                            gameDay=m_day,
                            gameMinute=snap.game_minute,
                        )
                    )
                    self._schedule_memory_bank_ingest(
                        villager_id=vid,
                        text=text[:400],
                        day=m_day,
                        game_minute=snap.game_minute,
                        source=src,
                    )
                except Exception:
                    logger.warning("Failed to record economic memory for %s", vid)
        if replan_day is not None:
            self.schedule_next_day_replanning(replan_day)
        if tabloid_job is not None:
            t_task = asyncio.create_task(self.rewrite_chronicle_tabloid_async(tabloid_job[0], tabloid_job[1]))
            self._active_tasks.add(t_task)
            t_task.add_done_callback(self._active_tasks.discard)
        if season_refresh_day is not None:
            s_task = asyncio.create_task(self.refresh_season_conflicts_async(season_refresh_day))
            self._active_tasks.add(s_task)
            s_task.add_done_callback(self._active_tasks.discard)
        if should_persist:
            try:
                await self._save_snapshot_async(snap)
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
        if active_copies and self.cognitive.can_attempt_background_cognition():
            async def _plan_one(
                vid: str,
                vcopy: VillagerState,
            ) -> tuple[str, list[ScheduleBlock], str | None, EventProposal | None]:
                base = self._baseline_schedules.get(vid, vcopy.schedule)
                raw_mems = await self.list_memories_cached(vid, limit=30)
                weighted = select_weighted_memories(raw_mems, current_day=new_day, current_minute=0, limit=8)
                async with self._lock:
                    wctx = self._build_world_context_locked(vcopy, compact=True)
                try:
                    plan = await self.cognitive.plan_next_day_schedule(
                        villager=vcopy,
                        memories=weighted,
                        baseline_schedule=base,
                        next_day=new_day,
                        world_context=wctx,
                    )
                except (CognitiveDegradedError, GuardrailBlockedError) as exc:
                    logger.warning("Next-day planning skipped safely for %s: %s", vid, exc)
                    plan = None
                if plan is not None:
                    normalized = (
                        normalize_daily_schedule(plan.blocks, base)
                        if plan.blocks
                        else [b.model_copy(deep=True) for b in base]
                    )
                    return vid, normalized, plan.reflection, plan.proposed_event
                # Grounded non-recursive fallback consolidation: exclude prior REFLECTION entries
                prev_day_mems = [m for m in weighted if m.game_day == prev_day] or weighted
                non_reflections = [
                    m
                    for m in prev_day_mems
                    if m.kind != "REFLECTION" and not m.summary.startswith("Day ")
                ]
                chosen = non_reflections[0] if non_reflections else (prev_day_mems[0] if prev_day_mems else None)
                fallback_ref = (
                    f"Remembered from yesterday: {chosen.summary[:160]}"
                    if chosen is not None
                    else None
                )
                return vid, [b.model_copy(deep=True) for b in base], fallback_ref, None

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
                    vid, new_sched, reflection, proposed_evt = res
                    if vid in self.villagers:
                        self.villagers[vid].schedule = new_sched
                        self.villagers[vid].path = []
                        if proposed_evt is not None:
                            self._try_create_villager_event_locked(
                                self.villagers[vid], proposed_evt, new_day, self.game_minute
                            )
                        if reflection:
                            replanned.append(vid)
                            reflections_to_save.append((vid, reflection))
                            self.villagers[vid].core_memories = consolidate_core_memories(
                                self.villagers[vid].core_memories,
                                f"Day {prev_day}: {reflection}",
                            )
                snap_to_save = self.get_snapshot(for_save=True)

            for vid, reflection in reflections_to_save:
                self.audit.record_event(
                    category="schedule",
                    event_type="next_day_replan",
                    actor_ids=[vid],
                    summary=f"Day {new_day} replan for {vid}: {reflection[:180]}",
                    payload={"villagerId": vid, "day": new_day, "reflection": reflection},
                    day=new_day,
                    game_minute=0,
                )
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
                    self._schedule_memory_bank_ingest(
                        villager_id=vid,
                        text=safe_ref,
                        day=new_day,
                        game_minute=0,
                        source="replan",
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
                snap_to_save = self.get_snapshot(for_save=True)

        try:
            await self._save_snapshot_async(snap_to_save)
        except Exception:
            logger.warning("Failed to persist next-day re-planned snapshot")
        await self._notify_snapshot(snap_to_save)
        return replanned

    def schedule_npc_conversation(self, v1_id: str, v2_id: str) -> None:
        """Spawn non-blocking background NPC-to-NPC conversation task."""
        task = asyncio.create_task(self.run_npc_conversation(v1_id, v2_id))
        self._active_tasks.add(task)
        task.add_done_callback(self._active_tasks.discard)

    async def run_group_conversation(
        self,
        participant_ids: list[str],
        turns: int = 8,
    ) -> list[DialogueTurn]:
        """Run a multi-party (3-4 villager) roundtable conversation during festivals, events, or bell gatherings."""
        unique_ids = list(dict.fromkeys(participant_ids))[:4]
        if len(unique_ids) < 2:
            return []
        capped_turns = max(len(unique_ids), min(MAX_DIALOGUE_TURNS, turns))
        async with self._lock:
            now_total = self._total_minutes()
            for i in range(len(unique_ids)):
                for j in range(i + 1, len(unique_ids)):
                    self._last_pair_conversation_minute[canonical_pair(unique_ids[i], unique_ids[j])] = now_total
        return await self._run_multi_npc_conversation(unique_ids, turns=capped_turns)

    async def run_npc_conversation(
        self,
        v1_id: str,
        v2_id: str,
        turns: int = NPC_CONVERSATION_TURNS,
    ) -> list[DialogueTurn]:
        """Run a natural multi-turn NPC conversation (auto-expanding to 3-4 roundtable during gatherings)."""
        participants = [v1_id, v2_id]
        effective_turns = turns
        async with self._lock:
            v1 = self.villagers.get(v1_id)
            v2 = self.villagers.get(v2_id)
            if v1 and v2:
                now_total = self._total_minutes()
                is_gathering = any(e.active and e.zone_id == v1.current_zone for e in self.active_events) or (
                    (now_total - self.player_avatar.last_bell_minute) <= 60
                    and v1.current_zone == ZoneId.TOWN_SQUARE
                )
                if is_gathering:
                    for other in self.villagers.values():
                        if len(participants) >= 4:
                            break
                        if (
                            other.id not in participants
                            and other.current_zone == v1.current_zone
                            and other.active_conversation_id is None
                            and other.activity != ActivityType.SLEEPING
                            and other.needs.energy > 18
                            and self._can_villager_act_locked(other, "npc_chat")
                            and (now_total - other.last_conversation_minute) >= NPC_CONVERSATION_COOLDOWN_MINS
                            and all(
                                (now_total - self._last_pair_conversation_minute.get(canonical_pair(pid, other.id), -10000))
                                >= PAIR_CONVERSATION_COOLDOWN_MINS
                                for pid in participants
                            )
                        ):
                            for pid in participants:
                                self._last_pair_conversation_minute[canonical_pair(pid, other.id)] = now_total
                            participants.append(other.id)
                            other.last_conversation_minute = now_total
                            self._record_villager_action_locked(other, "npc_chat")
                    if len(participants) >= 3:
                        effective_turns = min(MAX_DIALOGUE_TURNS, max(turns, len(participants) * 2))
        return await self._run_multi_npc_conversation(participants, turns=effective_turns)

    async def _run_multi_npc_conversation(
        self,
        participant_ids: list[str],
        turns: int = NPC_CONVERSATION_TURNS,
    ) -> list[DialogueTurn]:
        """Execute a 2-to-4 villager conversation with live world context, dynamic attitude, beliefs & trading."""
        async with self._lock:
            epoch = self._world_epoch
            present = [self.villagers[pid] for pid in participant_ids if pid in self.villagers]
            if len(present) < 2:
                return []
            # v2.30 (B8): Never steal a villager already locked in another conversation (e.g., Rowan Live chat).
            if any(v.active_conversation_id is not None for v in present):
                return []
            active_ids = [v.id for v in present]
            conv_id = f"conv-{uuid.uuid4().hex[:10]}"
            all_names = [v.name for v in present]
            for v in present:
                others = [name for name in all_names if name != v.name]
                v.active_conversation_id = conv_id
                v.activity = ActivityType.SOCIALIZING
                v.activity_label = f"Chatting with {', '.join(others)}"

        v1_id, v2_id = active_ids[0], active_ids[1]
        produced: list[DialogueTurn] = []
        history: list[tuple[str, str]] = []
        try:
            async def _fetch_mems(v_state: VillagerState, other_name: str, conflict_hint: str) -> list[MemoryEntry]:
                raw_memories = await self.list_memories_cached(v_state.id, limit=30)
                memories = select_weighted_memories(raw_memories, current_day=cur_day, current_minute=cur_min, limit=5)
                if self.memory_bank.enabled:
                    ltm_facts = await self.recall_long_term_memories(
                        v_state.id,
                        f"{other_name} {conflict_hint}".strip(),
                        top_k=3,
                    )
                    seen_m = {normalize_memory_dedupe_key(m.summary) for m in memories}
                    for idx_mb, fact in enumerate(ltm_facts):
                        fk = normalize_memory_dedupe_key(fact)
                        if fk and fk not in seen_m:
                            memories.append(
                                MemoryEntry(
                                    memoryId=f"mb-npc-{idx_mb}",
                                    villagerId=v_state.id,
                                    kind="REFLECTION",
                                    summary=fact[:480],
                                    importance=8,
                                    gameDay=cur_day,
                                    gameMinute=cur_min,
                                )
                            )
                            seen_m.add(fk)
                return memories

            async def _record_turn(
                sp_state: VillagerState,
                li_state: VillagerState,
                text: str,
                t_day: int,
                t_min: int,
                *,
                script_mode: bool = False,
                script_len: int | None = None,
            ) -> bool:
                turn = DialogueTurn(
                    turnId=f"turn-{uuid.uuid4().hex[:10]}",
                    conversationId=conv_id,
                    speakerId=sp_state.id,
                    speakerName=sp_state.name,
                    listenerId=li_state.id,
                    groupParticipants=list(active_ids) if len(active_ids) > 2 else None,
                    text=text,
                    gameDay=t_day,
                    gameMinute=t_min,
                    createdAt=datetime.now(tz=UTC).isoformat(),
                )
                async with self._lock:
                    if self._world_epoch != epoch:
                        return False
                    live_speaker = self.villagers.get(sp_state.id)
                    # v2.30 (B8): If a Live chat took over this villager, stop writing NPC bubbles for them.
                    if live_speaker and live_speaker.active_conversation_id == conv_id:
                        live_speaker.speech_bubble = text[:200]
                        self._bubble_ttl[live_speaker.id] = 14
                    produced.append(turn)
                    self._recent_dialogue.append(turn)
                    self._record_dialogue_count_locked(t_day, 1)
                try:
                    await self._repo_call(self.repo.append_dialogue, self.world_id, turn)
                except Exception:
                    logger.warning("Transient append_dialogue failure for %s; continuing NPC conversation", turn.turn_id)
                payload: dict[str, Any] = {
                    "turn": turn.model_dump(mode="json", by_alias=True),
                    "zone": sp_state.current_zone.value,
                    "speakerMood": sp_state.mood,
                    "speakerValence": sp_state.emotion_valence,
                    "listenerMood": li_state.mood,
                    "groupParticipants": active_ids if len(active_ids) > 2 else None,
                }
                if script_mode:
                    payload["scriptMode"] = True
                    payload["scriptTurnCount"] = script_len
                self.audit.record_event(
                    category="dialogue",
                    event_type="npc_turn",
                    actor_ids=[sp_state.id, li_state.id],
                    summary=f"{sp_state.name} -> {li_state.name}: {text[:180]}",
                    payload=payload,
                    day=t_day,
                    game_minute=t_min,
                )
                return True

            # v2.30 (T1): Single-call multi-turn NPC script (natural 3-5 turns for 1-on-1; scales for 3-4 gatherings).
            script_turns: list[tuple[str, str]] | None = None
            script_fn = getattr(self.cognitive, "generate_npc_conversation_script", None)
            if callable(script_fn) and turns >= NPC_CONVERSATION_MIN_TURNS:
                async with self._lock:
                    if self._world_epoch != epoch:
                        return []
                    cur_day, cur_min = self.day, self.game_minute
                    p_copies = [self.villagers[pid].model_copy(deep=True) for pid in active_ids if pid in self.villagers]
                    if len(p_copies) < 2:
                        return []
                    zone_label = ZONE_BY_ID[p_copies[0].current_zone].name
                    p_ctxs = {
                        p.id: self._build_world_context_locked(
                            p,
                            counterpart_id=active_ids[(idx + 1) % len(active_ids)],
                            compact=True,
                        )
                        for idx, p in enumerate(p_copies)
                    }
                mems_list = await asyncio.gather(
                    *(
                        _fetch_mems(
                            p,
                            ", ".join(o.name for o in p_copies if o.id != p.id),
                            p_ctxs[p.id].active_conflicts[0][:80] if p_ctxs[p.id].active_conflicts else "",
                        )
                        for p in p_copies
                    )
                )
                mems_by_id = {p.id: ml for p, ml in zip(p_copies, mems_list, strict=True)}
                target_t: int | None = None
                if len(p_copies) == 2:
                    lo_t = NPC_CONVERSATION_MIN_TURNS
                    hi_t = NPC_CONVERSATION_MAX_TURNS if turns <= NPC_CONVERSATION_MAX_TURNS else min(MAX_DIALOGUE_TURNS, turns)
                    if turns > NPC_CONVERSATION_MAX_TURNS:
                        lo_t = max(NPC_CONVERSATION_MIN_TURNS, hi_t - 2)
                    # v2.31: Deterministic context-driven target length hint (3/4/5) for genuine natural variety.
                    edge_pair = self._find_relationship_edge(p_copies[0].id, p_copies[1].id)
                    pair_aff = edge_pair.affinity if edge_pair else 15
                    opposing_active = any(
                        c.status in ("ACTIVE", "ESCALATING")
                        and (
                            (p_copies[0].id in c.side_a_ids and p_copies[1].id in c.side_b_ids)
                            or (p_copies[0].id in c.side_b_ids and p_copies[1].id in c.side_a_ids)
                        )
                        for c in self.conflicts
                    )
                    jitter = (cur_day * 13 + cur_min + sum(ord(ch) for ch in conv_id)) % 5
                    if pair_aff <= -35 or min(p_copies[0].needs.energy, p_copies[1].needs.energy) < 35:
                        target_t = 3
                    elif opposing_active or pair_aff >= 70 or jitter == 4:
                        target_t = 5 if jitter != 0 else 4
                    elif jitter == 0:
                        target_t = 3
                    else:
                        target_t = 4
                elif len(p_copies) == 3:
                    lo_t, hi_t = 5, min(MAX_DIALOGUE_TURNS, max(7, turns))
                    target_t = 6
                else:
                    lo_t, hi_t = 6, min(MAX_DIALOGUE_TURNS, max(8, turns))
                    target_t = 7
                script_turns = await script_fn(
                    participants=p_copies,
                    contexts=p_ctxs,
                    memories_by_id=mems_by_id,
                    game_day=cur_day,
                    game_minute=cur_min,
                    min_turns=lo_t,
                    max_turns=hi_t,
                    target_turns=target_t,
                    zone_name=zone_label,
                )
                if script_turns:
                    by_id = {p.id: p for p in p_copies}
                    for t_idx, (sp_id, text) in enumerate(script_turns):
                        sp_state = by_id.get(sp_id)
                        if sp_state is None:
                            continue
                        next_sp = script_turns[t_idx + 1][0] if t_idx + 1 < len(script_turns) else next(
                            (o for o in active_ids if o != sp_id), v2_id
                        )
                        li_state = by_id.get(next_sp) or p_copies[0]
                        history.append((sp_state.name, text))
                        ok = await _record_turn(
                            sp_state, li_state, text, cur_day, cur_min, script_mode=True, script_len=len(script_turns)
                        )
                        if not ok:
                            return []

            if not script_turns:
                for turn_idx in range(min(MAX_DIALOGUE_TURNS, max(1, turns))):
                    speaker_id = active_ids[turn_idx % len(active_ids)]
                    listener_id = active_ids[(turn_idx + 1) % len(active_ids)]
                    async with self._lock:
                        if self._world_epoch != epoch:
                            return []
                        # v2.4: Break cleanly at 4x speed if clock rolled into either speaker's SLEEPING window!
                        if turn_idx > 0 and (
                            active_schedule_block(self.villagers[speaker_id], self.game_minute).activity == ActivityType.SLEEPING
                            or active_schedule_block(self.villagers[listener_id], self.game_minute).activity == ActivityType.SLEEPING
                        ):
                            break
                        speaker_state = self.villagers[speaker_id].model_copy(deep=True)
                        listener_state = self.villagers[listener_id].model_copy(deep=True)
                        cur_day, cur_min = self.day, self.game_minute
                        wctx = self._build_world_context_locked(speaker_state, counterpart_id=listener_id, compact=True)

                    memories = await _fetch_mems(
                        speaker_state,
                        listener_state.name,
                        wctx.active_conflicts[0][:80] if wctx.active_conflicts else "",
                    )
                    line = await self.cognitive.generate_npc_dialogue_turn(
                        speaker=speaker_state,
                        listener=listener_state,
                        history=history,
                        speaker_memories=memories,
                        game_day=cur_day,
                        game_minute=cur_min,
                        world_context=wctx,
                        group_names=all_names if len(active_ids) > 2 else None,
                    )
                    history.append((speaker_state.name, line))
                    ok = await _record_turn(speaker_state, listener_state, line, cur_day, cur_min)
                    if not ok:
                        return []

            if produced:
                trade_note: str | None = None
                async with self._lock:
                    if self._world_epoch != epoch:
                        return []
                    cur_day, cur_min = self.day, self.game_minute
                    v1_cur = self.villagers.get(v1_id)
                    v2_cur = self.villagers.get(v2_id)
                    v1_copy = v1_cur.model_copy(deep=True) if v1_cur else None
                    v2_copy = v2_cur.model_copy(deep=True) if v2_cur else None
                    zone_name = ZONE_BY_ID[v1_cur.current_zone].name if v1_cur else "Willowbrook"
                    outcome_ctx = (
                        self._build_world_context_locked(v1_cur, counterpart_id=v2_id, compact=True) if v1_cur else None
                    )
                    npc_group_ctxs = (
                        self._build_group_participant_contexts_locked(active_ids) if len(active_ids) > 2 else {}
                    )
                    for pid in active_ids:
                        self._villager_active_day[pid] = cur_day
                        pcur = self.villagers.get(pid)
                        if pcur:
                            pcur.last_active_day = max(pcur.last_active_day, cur_day)

                    # v2.29: All-pair gathering trades + strict `and` on `npc_trade` quota (ranked by highest urgency)
                    champs_now = active_champion_ids(
                        self.harvest_fair, self.artisan_champion_id, self.artisan_champion_day, cur_day
                    )
                    candidate_pairs: list[tuple[int, str, str]] = []
                    for i_p in range(len(active_ids)):
                        for j_p in range(i_p + 1, len(active_ids)):
                            pa, pb = active_ids[i_p], active_ids[j_p]
                            va, vb = self.villagers.get(pa), self.villagers.get(pb)
                            if va is None or vb is None:
                                continue
                            best_u = max(
                                (
                                    compute_item_demand_urgency(xb, iid, projects=self.projects, quests=self.quests)
                                    for xs, xb in ((va, vb), (vb, va))
                                    for iid, q in xs.inventory.items()
                                    if q >= 2
                                ),
                                default=0,
                            )
                            candidate_pairs.append((-best_u, pa, pb))
                    candidate_pairs.sort()
                    trade_notes_all: list[str] = []
                    any_trade_event = False
                    for _neg_u, pa, pb in candidate_pairs:
                        va, vb = self.villagers.get(pa), self.villagers.get(pb)
                        if va is None or vb is None:
                            continue
                        if not (
                            self._can_villager_act_locked(va, "npc_trade")
                            and self._can_villager_act_locked(vb, "npc_trade")
                        ):
                            continue
                        trade_msg, had_friction = maybe_npc_market_trade(
                            v1=va,
                            v2=vb,
                            market=self.market,
                            conflicts=self.conflicts,
                            relationships=self.relationships,
                            day=cur_day,
                            game_minute=cur_min,
                            alliances=self.alliances,
                            steward_policy_code=self.steward.policy_code if self.steward else None,
                            champion_ids=champs_now,
                            projects=self.projects,
                            quests=self.quests,
                            trade_credits=self.trade_credits,
                            all_villagers=self.villagers,
                        )
                        if had_friction:
                            med_g = self._median_villager_gold_locked()
                            for pv in (va, vb):
                                compute_holistic_emotion(
                                    villager=pv,
                                    conflicts=self.conflicts,
                                    relationships=self.relationships,
                                    recent_event_valence=-8,
                                    weather_condition=self.weather.condition.value,
                                    villager_median_gold=med_g,
                                )
                            peace_active = has_active_policy(self.conflicts, "PEACE_ACCORD_TRUCE", cur_day)
                            for c in self.conflicts:
                                if c.status in ("ACTIVE", "ESCALATING") and c.category in ("PRICING", "RESOURCE"):
                                    if va.id in c.side_a_ids or va.id in c.side_b_ids or vb.id in c.side_a_ids or vb.id in c.side_b_ids:
                                        apply_conflict_tension_delta(c, delta=3, day=cur_day, peace_truce_active=peace_active)
                                        break
                        if trade_msg is not None:
                            trade_notes_all.append(trade_msg)
                            any_trade_event = True
                            if not had_friction:
                                self._record_villager_action_locked(va, "npc_trade")
                                self._record_villager_action_locked(vb, "npc_trade")
                            evaluate_villager_wants(va, self.conflicts, cur_day)
                            evaluate_villager_wants(vb, self.conflicts, cur_day)
                    if trade_notes_all:
                        trade_note = " ".join(trade_notes_all[:2])
                    if any_trade_event:
                        recompute_market_prices(
                            self.market,
                            self.villagers,
                            self.weather,
                            self.active_events,
                            conflicts=self.conflicts,
                            steward_policy_code=self.steward.policy_code if self.steward else None,
                            player_gold=self.player_avatar.gold,
                        )
                        for pid_a in active_ids:
                            for pid_b in active_ids:
                                if pid_a == pid_b:
                                    continue
                                src_v = self.villagers.get(pid_a)
                                dst_v = self.villagers.get(pid_b)
                                if src_v and dst_v and src_v.known_gossip:
                                    shared = src_v.known_gossip[-1]
                                    if shared not in dst_v.known_gossip:
                                        dst_v.known_gossip = [*dst_v.known_gossip, shared][-8:]

                # Single dual-participant reaction call for mood, attitude, beliefs, events & schedule adaptation
                outcome = None
                extra_group_outcomes: dict[str, tuple[Any, str, bool]] = {}
                npc_group_pair_deltas: list[Any] = []
                if v1_copy and v2_copy and self.cognitive.can_attempt_background_cognition():
                    try:
                        outcome = await self.cognitive.evaluate_npc_conversation_outcome(
                            v1=v1_copy,
                            v2=v2_copy,
                            history=history,
                            game_day=cur_day,
                            game_minute=cur_min,
                            world_context=outcome_ctx,
                        )
                    except (CognitiveDegradedError, GuardrailBlockedError) as exc:
                        logger.warning("NPC outcome evaluation skipped safely (%s <-> %s): %s", v1_id, v2_id, exc)
                    # v2.25 BUG-V224-06: Evaluate the full roundtable roster so 3rd/4th participants get
                    # individual mood/belief/goal/plan updates AND realistic directed NPC-to-NPC pair deltas.
                    if len(active_ids) > 2:
                        all_group_copies = [
                            self.villagers[pid].model_copy(deep=True)
                            for pid in active_ids
                            if pid in self.villagers
                        ]
                        if len(all_group_copies) > 2:
                            try:
                                grp_eval = await self.cognitive.evaluate_group_conversation_outcomes(
                                    participants=all_group_copies,
                                    transcript=history,
                                    game_day=cur_day,
                                    game_minute=cur_min,
                                    includes_player=False,
                                    world_context=outcome_ctx,
                                    all_villager_ids=list(self.villagers.keys()),
                                    participant_contexts=npc_group_ctxs,
                                )
                                extra_group_outcomes = {
                                    pid: val
                                    for pid, val in grp_eval.participants.items()
                                    if pid not in (v1_id, v2_id)
                                }
                                npc_group_pair_deltas = list(grp_eval.pair_deltas)
                            except Exception as exc:
                                logger.warning("Extra group participant outcome eval skipped safely: %s", exc)

                adaptation_notes: list[tuple[str, str]] = []
                async with self._lock:
                    if self._world_epoch != epoch:
                        return []
                    cur_min = self.game_minute
                    has_directed_deltas = outcome is not None and (
                        outcome.v1_secret_grudge
                        or outcome.v2_secret_grudge
                        or any(
                            x is not None
                            for x in (
                                outcome.v1_to_v2_affinity_delta,
                                outcome.v2_to_v1_affinity_delta,
                                outcome.v1_to_v2_trust_delta,
                                outcome.v2_to_v1_trust_delta,
                            )
                        )
                    )
                    has_llm_deltas = (
                        has_directed_deltas
                        or (outcome is not None and (outcome.affinity_delta != 0 or outcome.trust_delta != 0))
                    )
                    aff_delta = outcome.affinity_delta if has_llm_deltas and outcome is not None else 0
                    trust_delta = outcome.trust_delta if has_llm_deltas and outcome is not None else 0
                    dialogue_gossip_line = f"{produced[-1].speaker_name}: {produced[-1].text[:110]}"
                    outcome_t_delta = outcome.tension_delta if outcome is not None else 0
                    trading_pair = {v1_id, v2_id}
                    npc_pd_map: dict[tuple[str, str], Any] = {
                        (pd.from_id, pd.to_id): pd for pd in npc_group_pair_deltas
                    }
                    active_id_set = set(active_ids)
                    for i_idx in range(len(active_ids)):
                        for j_idx in range(i_idx + 1, len(active_ids)):
                            pid_i, pid_j = active_ids[i_idx], active_ids[j_idx]
                            is_primary_pair = {pid_i, pid_j} == trading_pair
                            is_trade_pair = trade_note is not None and is_primary_pair
                            pair_gossip = trade_note if is_trade_pair else dialogue_gossip_line
                            f_aff, f_trust, f_note = compute_opposing_faction_friction(
                                v1_id=pid_i,
                                v2_id=pid_j,
                                conflicts=self.conflicts,
                                tension_delta=outcome_t_delta,
                            )
                            if f_aff < 0 and f_note and not is_trade_pair:
                                pair_gossip = f_note
                            if is_primary_pair and has_directed_deltas and outcome is not None:
                                d12_a = outcome.v1_to_v2_affinity_delta if outcome.v1_to_v2_affinity_delta is not None else outcome.affinity_delta
                                d21_a = outcome.v2_to_v1_affinity_delta if outcome.v2_to_v1_affinity_delta is not None else outcome.affinity_delta
                                d12_t = outcome.v1_to_v2_trust_delta if outcome.v1_to_v2_trust_delta is not None else outcome.trust_delta
                                d21_t = outcome.v2_to_v1_trust_delta if outcome.v2_to_v1_trust_delta is not None else outcome.trust_delta
                                if f_aff < 0:
                                    d12_a = (min(d12_a, 0) + f_aff) if d12_a > 0 else (d12_a + f_aff)
                                    d21_a = (min(d21_a, 0) + f_aff) if d21_a > 0 else (d21_a + f_aff)
                                    d12_t = (min(d12_t, 0) + f_trust) if d12_t > 0 else (d12_t + f_trust)
                                    d21_t = (min(d21_t, 0) + f_trust) if d21_t > 0 else (d21_t + f_trust)
                                adjust_directed_relationship(
                                    self.relationships,
                                    v1_id,
                                    v2_id,
                                    delta_affinity=d12_a,
                                    delta_trust=d12_t,
                                    gossip=pair_gossip,
                                    secret=bool(outcome.v1_secret_grudge and d12_a < 0),
                                    count_interaction=True,
                                )
                                adjust_directed_relationship(
                                    self.relationships,
                                    v2_id,
                                    v1_id,
                                    delta_affinity=d21_a,
                                    delta_trust=d21_t,
                                    secret=bool(outcome.v2_secret_grudge and d21_a < 0),
                                    count_interaction=False,
                                )
                                continue
                            # v2.25: For non-primary group roundtable pairs, apply explicit directed pair deltas
                            # rather than blindly cloning (v1, v2)'s outcome!
                            if not is_primary_pair:
                                pd_ij = npc_pd_map.get((pid_i, pid_j))
                                pd_ji = npc_pd_map.get((pid_j, pid_i))
                                if pd_ij is not None or pd_ji is not None:
                                    first_counted = False
                                    for src_p, dst_p, pd_obj in ((pid_i, pid_j, pd_ij), (pid_j, pid_i, pd_ji)):
                                        if pd_obj is None:
                                            continue
                                        da = pd_obj.affinity_delta
                                        dt = pd_obj.trust_delta
                                        if f_aff < 0:
                                            da = (min(da, 0) + f_aff) if da > 0 else (da + f_aff)
                                            dt = (min(dt, 0) + f_trust) if dt > 0 else (dt + f_trust)
                                        adjust_directed_relationship(
                                            self.relationships,
                                            src_p,
                                            dst_p,
                                            delta_affinity=da,
                                            delta_trust=dt,
                                            gossip=pd_obj.reason or pair_gossip,
                                            secret=bool(pd_obj.secret and da < 0),
                                            count_interaction=not first_counted,
                                        )
                                        first_counted = True
                                    continue
                            if is_primary_pair and has_llm_deltas:
                                pair_aff = aff_delta
                                pair_trust = trust_delta
                            else:
                                # v2.14: Relationship-aware neutral fallback (no flat +4/+2 for rivals/enemies!)
                                cur_edge = self._find_relationship_edge(pid_i, pid_j)
                                is_opp = any(
                                    c.status in ("ACTIVE", "ESCALATING")
                                    and (
                                        (pid_i in c.side_a_ids and pid_j in c.side_b_ids)
                                        or (pid_i in c.side_b_ids and pid_j in c.side_a_ids)
                                    )
                                    for c in self.conflicts
                                )
                                if is_opp or (cur_edge is not None and cur_edge.affinity <= -10):
                                    pair_aff, pair_trust = -2, -1
                                elif cur_edge is not None and cur_edge.affinity >= 35:
                                    # v2.16: Hard-to-build trust — casual small talk builds warmth, not trust.
                                    pair_aff, pair_trust = 3, 0
                                else:
                                    pair_aff, pair_trust = 1, 0
                            if f_aff < 0:
                                # Real opposing-faction friction overrides default small-talk warmth
                                pair_aff = min(pair_aff, 0) + f_aff if pair_aff > 0 else pair_aff + f_aff
                                pair_trust = min(pair_trust, 0) + f_trust if pair_trust > 0 else pair_trust + f_trust
                            adjust_relationship(
                                self.relationships,
                                pid_i,
                                pid_j,
                                delta_affinity=pair_aff,
                                delta_trust=pair_trust,
                                gossip=pair_gossip,
                            )
                    if outcome is not None:
                        v1_aff_for_ev = outcome.v1_to_v2_affinity_delta if outcome.v1_to_v2_affinity_delta is not None else outcome.affinity_delta
                        v2_aff_for_ev = outcome.v2_to_v1_affinity_delta if outcome.v2_to_v1_affinity_delta is not None else outcome.affinity_delta
                        ev_val_1 = max(-14, min(14, (v1_aff_for_ev * 2) - (outcome.tension_delta // 2)))
                        ev_val_2 = max(-14, min(14, (v2_aff_for_ev * 2) - (outcome.tension_delta // 2)))
                        if v1_id in self.villagers:
                            adapted1, note1 = self._apply_villager_reaction_locked(
                                self.villagers[v1_id], outcome.v1_mood, outcome.v1_schedule_change, cur_min, event_valence=ev_val_1
                            )
                            if adapted1 and note1:
                                adaptation_notes.append((v1_id, note1))
                            self._apply_belief_update_locked(
                                self.villagers[v1_id], outcome.v1_belief_update, v2_id, cur_day
                            )
                            apply_goal_update(self.villagers[v1_id], outcome.v1_goal_update, cur_day)
                            apply_stance_shift(self.conflicts, v1_id, outcome.v1_stance_shift)
                            self._apply_conflict_updates_locked(
                                proposer_id=v1_id,
                                conflict_id=outcome.conflict_id,
                                tension_delta=outcome.tension_delta,
                                proposed_conflict=outcome.proposed_conflict,
                                cur_day=cur_day,
                            )
                            if outcome.proposed_event is not None:
                                self._try_create_villager_event_locked(
                                    self.villagers[v1_id], outcome.proposed_event, cur_day, cur_min
                                )
                        if v2_id in self.villagers:
                            adapted2, note2 = self._apply_villager_reaction_locked(
                                self.villagers[v2_id], outcome.v2_mood, outcome.v2_schedule_change, cur_min, event_valence=ev_val_2
                            )
                            if adapted2 and note2:
                                adaptation_notes.append((v2_id, note2))
                            self._apply_belief_update_locked(
                                self.villagers[v2_id], outcome.v2_belief_update, v1_id, cur_day
                            )
                            apply_goal_update(self.villagers[v2_id], outcome.v2_goal_update, cur_day)
                            apply_stance_shift(self.conflicts, v2_id, outcome.v2_stance_shift)

                    for extra_id, (extra_rx, _extra_summ, _extra_secret) in extra_group_outcomes.items():
                        extra_v = self.villagers.get(extra_id)
                        if extra_v is None:
                            continue
                        ev_val_x = max(-14, min(14, (extra_rx.affinity_delta * 2) - (extra_rx.tension_delta // 2)))
                        ad_x, note_x = self._apply_villager_reaction_locked(
                            extra_v, extra_rx.mood, extra_rx.schedule_change, cur_min, event_valence=ev_val_x
                        )
                        if ad_x and note_x:
                            adaptation_notes.append((extra_id, note_x))
                        self._apply_belief_update_locked(extra_v, extra_rx.belief_update, v1_id, cur_day)
                        apply_goal_update(extra_v, extra_rx.goal_update, cur_day)
                        apply_stance_shift(self.conflicts, extra_id, extra_rx.stance_shift)

                    # Apply directed shifts about absent villagers mentioned during a group roundtable (secret if negative)
                    for pd_obj in npc_group_pair_deltas:
                        if pd_obj.from_id in active_id_set and pd_obj.to_id in self.villagers and pd_obj.to_id not in active_id_set:
                            adjust_directed_relationship(
                                self.relationships,
                                pd_obj.from_id,
                                pd_obj.to_id,
                                delta_affinity=max(-8, min(8, pd_obj.affinity_delta)),
                                delta_trust=max(-6, min(6, pd_obj.trust_delta)),
                                gossip=pd_obj.reason or "Mentioned during group gathering",
                                secret=bool(pd_obj.affinity_delta < 0),
                                count_interaction=False,
                            )

                    # v2.14/v2.16: Bounded gossip spillover (<= 1/day) — listener only absorbs venting if they TRUST venter (>= 40)!
                    if v1_id in self.villagers and v2_id in self.villagers:
                        for venter_id, listener_id in ((v1_id, v2_id), (v2_id, v1_id)):
                            if (
                                lookup_directed_affinity(self.relationships, listener_id, venter_id) < 35
                                or lookup_directed_trust(self.relationships, listener_id, venter_id) < 40
                            ):
                                continue
                            venter = self.villagers[venter_id]
                            listener = self.villagers[listener_id]
                            if not self._can_villager_act_locked(venter, "gossip_spillover"):
                                continue
                            hostile_target: str | None = None
                            for e in self.relationships:
                                if venter_id in (e.source_id, e.target_id):
                                    cand = e.target_id if e.source_id == venter_id else e.source_id
                                    if (
                                        cand not in active_ids
                                        and cand in self.villagers
                                        and get_directed_affinity(e, venter_id, cand) <= -35
                                        and lookup_directed_affinity(self.relationships, listener_id, cand) < 45
                                    ):
                                        hostile_target = cand
                                        break
                            if hostile_target:
                                h_name = self.villagers[hostile_target].name
                                # v2.15/v2.21: Asymmetric gossip spillover — listener sours secretly on target while target stays oblivious!
                                adjust_directed_relationship(
                                    self.relationships,
                                    listener_id,
                                    hostile_target,
                                    delta_affinity=-4,
                                    delta_trust=-2,
                                    gossip=f"Heard {venter.name} vent about ongoing feud with {h_name}",
                                    secret=True,
                                )
                                self._record_villager_action_locked(venter, "gossip_spillover")
                                note = f"{venter.name} vented to {listener.name} about {h_name}."
                                listener.known_gossip = [*listener.known_gossip, note][-8:]
                                break

                digest_text = format_conversation_memory(
                    zone_name=zone_name,
                    turns=[(t.speaker_name, t.text) for t in produced],
                    max_len=400,
                )
                if trade_note:
                    digest_text = f"{digest_text} {trade_note}"
                safe_summary = inspect_for_memory_poisoning(digest_text)
                for participant_id in active_ids:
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
                    is_high_impact = bool(adaptation_notes) or (
                        outcome is not None
                        and (
                            abs(outcome.affinity_delta) >= 5
                            or abs(outcome.trust_delta) >= 5
                            or abs(outcome.v1_to_v2_affinity_delta or 0) >= 5
                            or abs(outcome.v2_to_v1_affinity_delta or 0) >= 5
                            or abs(outcome.v1_to_v2_trust_delta or 0) >= 5
                            or abs(outcome.v2_to_v1_trust_delta or 0) >= 5
                            or outcome.tension_delta != 0
                            or outcome.proposed_conflict is not None
                            or outcome.proposed_event is not None
                            or outcome.v1_stance_shift is not None
                            or outcome.v2_stance_shift is not None
                        )
                    )
                    if is_high_impact:
                        name_by_id = {vid: v.name for vid, v in self.villagers.items()}
                        conflict_titles = {c.conflict_id: c.title for c in self.conflicts}
                        ltm_fact = build_npc_chat_ltm_fact(
                            participant_id=participant_id,
                            other_names=[name_by_id.get(oid, oid) for oid in active_ids if oid != participant_id],
                            zone_name=zone_name,
                            v1_id=v1_id,
                            v2_id=v2_id,
                            v1_name=name_by_id.get(v1_id, v1_id),
                            v2_name=name_by_id.get(v2_id, v2_id),
                            outcome=outcome,
                            trade_note=trade_note,
                            adaptation_notes=(
                                [note for a_vid, note in adaptation_notes if a_vid == participant_id]
                                or [note for _, note in adaptation_notes]
                            ),
                            conflict_titles=conflict_titles,
                            name_by_id=name_by_id,
                            fallback_digest=safe_summary,
                        )
                        self._schedule_memory_bank_ingest(
                            villager_id=participant_id,
                            text=ltm_fact,
                            day=cur_day,
                            game_minute=cur_min,
                            source="high_impact_npc_chat",
                        )
                if outcome is not None:
                    self.audit.record_event(
                        category="dialogue",
                        event_type="npc_conversation_outcome",
                        actor_ids=list(active_ids),
                        summary=(
                            f"Conv {conv_id} outcome ({v1_id} <-> {v2_id}): "
                            f"aff={outcome.affinity_delta:+d}, trust={outcome.trust_delta:+d}, "
                            f"tension={outcome.tension_delta:+d}"
                        ),
                        payload={
                            "conversationId": conv_id,
                            "participants": list(active_ids),
                            "tradeNote": trade_note,
                            "adaptationNotes": adaptation_notes,
                            "outcome": outcome.model_dump(mode="json", by_alias=True),
                        },
                        day=cur_day,
                        game_minute=cur_min,
                    )
                for vid, note in adaptation_notes:
                    self.audit.record_event(
                        category="schedule",
                        event_type="schedule_mutation",
                        actor_ids=[vid],
                        summary=f"{vid} adapted schedule: {note[:180]}",
                        payload={"villagerId": vid, "conversationId": conv_id, "summary": note},
                        day=cur_day,
                        game_minute=cur_min,
                    )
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
            logger.warning("NPC conversation stopped safely (%s): %s", ", ".join(active_ids), exc)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Unexpected error during NPC conversation (%s)", ", ".join(active_ids))
        finally:
            snap_to_save: WorldSnapshot | None = None
            async with self._lock:
                if self._world_epoch == epoch:
                    for pid in active_ids:
                        live_v = self.villagers.get(pid)
                        # v2.30 (B8): Only clear lock if still owned by this NPC conversation (never unfreeze a newer Live chat).
                        if live_v is not None and live_v.active_conversation_id == conv_id:
                            live_v.active_conversation_id = None
                    snap_to_save = self.get_snapshot(for_save=True)
            if snap_to_save is not None:
                try:
                    await self._save_snapshot_async(snap_to_save)
                except Exception:
                    logger.warning("Failed to persist post-conversation snapshot")
                await self._notify_snapshot(snap_to_save)
        return produced

    def _apply_live_relationship_delta_locked(
        self,
        villager_id: str,
        *,
        delta_affinity: int,
        delta_trust: int,
        gossip: str,
        secret: bool = False,
    ) -> tuple[int, int, bool]:
        """v2.25: Apply a Live conversation relationship delta clamped to ±25/villager/day (returns eff_aff, eff_trust, capped)."""
        pa = self.player_avatar
        if pa.live_rel_delta_day != self.day:
            pa.live_rel_delta_day = self.day
            pa.live_aff_delta_by_villager = {}
            pa.live_trust_delta_by_villager = {}
        used_aff = int(pa.live_aff_delta_by_villager.get(villager_id, 0))
        used_trust = int(pa.live_trust_delta_by_villager.get(villager_id, 0))
        clamped_in_aff = max(-15, min(15, int(delta_affinity)))
        clamped_in_trust = max(-10, min(10, int(delta_trust)))
        new_aff = max(-LIVE_DAILY_AFFINITY_DELTA_CAP, min(LIVE_DAILY_AFFINITY_DELTA_CAP, used_aff + clamped_in_aff))
        new_trust = max(-LIVE_DAILY_TRUST_DELTA_CAP, min(LIVE_DAILY_TRUST_DELTA_CAP, used_trust + clamped_in_trust))
        eff_aff = new_aff - used_aff
        eff_trust = new_trust - used_trust
        capped = (eff_aff != clamped_in_aff) or (eff_trust != clamped_in_trust)
        pa.live_aff_delta_by_villager[villager_id] = new_aff
        pa.live_trust_delta_by_villager[villager_id] = new_trust
        if secret and eff_aff < 0:
            adjust_directed_relationship(
                self.relationships,
                villager_id,
                "player",
                delta_affinity=eff_aff,
                delta_trust=eff_trust,
                gossip=gossip,
                secret=True,
                count_interaction=True,
            )
        else:
            adjust_relationship(
                self.relationships,
                "player",
                villager_id,
                delta_affinity=eff_aff,
                delta_trust=eff_trust,
                gossip=gossip,
            )
        return eff_aff, eff_trust, capped

    def _format_remaining_schedule(self, villager: VillagerState, cur_min: int) -> list[str]:
        return [
            f"{b.start_minute // 60:02d}:{b.start_minute % 60:02d}-{b.end_minute // 60:02d}:{b.end_minute % 60:02d} "
            f"({b.zone_id.value}, {b.activity.value}): {b.description}"
            for b in villager.schedule
            if b.end_minute > cur_min
        ]

    def _build_peer_relationship_lines_locked(self, villager_id: str, peer_ids: list[str]) -> list[str]:
        lines: list[str] = []
        for pid in peer_ids:
            if pid == villager_id or pid not in self.villagers:
                continue
            pname = self.villagers[pid].name
            edge = self._find_relationship_edge(villager_id, pid)
            if edge is None:
                lines.append(f"{pname}: Acquaintance (affinity=+15, trust=30)")
                continue
            my_aff = get_directed_affinity(edge, villager_id, pid)
            my_trust = get_directed_trust(edge, villager_id, pid)
            my_hidden = (
                edge.forward_grudge_hidden if edge.source_id == villager_id else edge.reverse_grudge_hidden
            )
            their_aff = get_directed_affinity(edge, pid, villager_id)
            their_hidden = (
                edge.reverse_grudge_hidden if edge.source_id == villager_id else edge.forward_grudge_hidden
            )
            tier = hostility_tier_for_affinity(my_aff)
            tag = " [HOSTILE/EMBARGO]" if tier == "HOSTILE" else (" [RIVAL]" if tier == "RIVAL" else "")
            if my_hidden and my_aff < 0:
                tag += " (secret grudge — keep manners restrained)"
            other_part = f" | their view of you: {their_aff:+d}" if (abs(my_aff - their_aff) >= 12 and not their_hidden) else ""
            lines.append(f"{pname}: {relationship_label(my_aff)}{tag} (affinity={my_aff:+d}, trust={my_trust}{other_part})")
        return lines

    def _build_group_participant_contexts_locked(self, participant_ids: list[str]) -> dict[str, str]:
        out: dict[str, str] = {}
        for pid in participant_ids:
            v = self.villagers.get(pid)
            if v is None:
                continue
            wants_str = ", ".join(f"{w.title} ({w.status}, {w.satisfaction}%)" for w in v.wants[:3]) or "none"
            conf_str = ", ".join(
                f"{c.title} ({'side_a' if pid in c.side_a_ids else 'side_b'}, t={c.tension})"
                for c in self.conflicts
                if c.status in ("ACTIVE", "ESCALATING") and (pid in c.side_a_ids or pid in c.side_b_ids)
            ) or "none"
            peers_str = "; ".join(self._build_peer_relationship_lines_locked(pid, participant_ids))
            out[pid] = (
                f"rep={v.reputation}/100, tier={v.craft_mastery_tier}"
                + (f", shop={v.shop_condition}%" if v.shop_condition < 60 else "")
                + f", wants=[{wants_str}], conflicts=[{conf_str}]"
                + (f", peers=[{peers_str}]" if peers_str else "")
            )
        return out

    async def begin_live_conversation_async(
        self,
        villager_ids: list[str],
    ) -> tuple[str, list[dict[str, Any]]]:
        """v2.25: Start an unlimited Vertex AI Gemini Live 1:1 or group (<=3 NPCs) session, freezing participating NPCs."""
        from world_sim.live_voice import LIVE_MAX_GROUP_NPCS, build_vocal_delivery_instruction
        from world_sim.tts import resolve_voice_profile

        unique_ids = list(dict.fromkeys(vid.strip() for vid in villager_ids if vid and vid.strip()))
        if not unique_ids:
            raise ValueError("At least one villager_id is required")
        if len(unique_ids) > LIVE_MAX_GROUP_NPCS:
            unique_ids = unique_ids[:LIVE_MAX_GROUP_NPCS]

        conv_id = f"plive-{uuid.uuid4().hex[:10]}"
        copies: list[VillagerState] = []
        contexts: dict[str, Any] = {}
        edges: dict[str, RelationshipEdge | None] = {}
        nearby_by_id: dict[str, list[str]] = {}
        peers_by_id: dict[str, list[str]] = {}
        sched_by_id: dict[str, list[str]] = {}
        prev_states: dict[str, tuple[ActivityType, str]] = {}

        async with self._lock:
            for vid in unique_ids:
                if vid not in self.villagers:
                    raise KeyError(f"Unknown villager_id: {vid}")
            cur_day, cur_min = self.day, self.game_minute
            group_names = [self.villagers[vid].name for vid in unique_ids] if len(unique_ids) > 1 else None
            for vid in unique_ids:
                v = self.villagers[vid]
                prev_states[vid] = (v.activity, v.activity_label)
                v.active_conversation_id = conv_id
                v.activity = ActivityType.SOCIALIZING
                others_str = ", ".join(n for n in (group_names or []) if n != v.name)
                v.activity_label = (
                    f"In live group chat with Rowan & {others_str}"
                    if others_str
                    else "Speaking live with Rowan"
                )
                copies.append(v.model_copy(deep=True))
                contexts[vid] = self._build_world_context_locked(v, counterpart_id="player")
                edges[vid] = self._find_relationship_edge(vid, "player")
                nearby_by_id[vid] = [
                    o.name for o in self.villagers.values() if o.id != vid and o.current_zone == v.current_zone
                ]
                peers_by_id[vid] = (
                    self._build_peer_relationship_lines_locked(vid, unique_ids) if len(unique_ids) > 1 else []
                )
                sched_by_id[vid] = self._format_remaining_schedule(v, cur_min)
            self._live_session_prev_state[conv_id] = prev_states
            snap = self.get_snapshot()

        await self._notify_snapshot(snap)

        participants: list[dict[str, Any]] = []
        group_names_list = [v.name for v in copies] if len(copies) > 1 else None
        for v in copies:
            raw_mems = await self.list_memories_cached(v.id, limit=25)
            mems = select_weighted_memories(raw_mems, current_day=cur_day, current_minute=cur_min, limit=6)
            ltm_facts = await self.recall_long_term_memories(
                v.id,
                f"Rowan {v.name} {contexts[v.id].active_conflicts[0][:80] if contexts[v.id].active_conflicts else ''}".strip(),
                top_k=4,
            )
            vp = resolve_voice_profile(v.id)
            instruction = build_vocal_delivery_instruction(
                villager=v,
                voice_profile=vp,
                world_context=contexts[v.id],
                relationship_edge=edges[v.id],
                memories=mems,
                game_day=cur_day,
                game_minute=cur_min,
                nearby_names=nearby_by_id[v.id],
                group_names=group_names_list,
                peer_relationship_lines=peers_by_id[v.id],
                remaining_schedule=sched_by_id[v.id],
                long_term_memories=ltm_facts,
                recall_tool_enabled=self.memory_bank.enabled,
            )
            if self.audit.enabled and self.audit.config.include_prompts:
                cap = self.audit.config.max_prompt_chars
                self.audit.record_event(
                    category="dialogue",
                    event_type="player_live_chat_started",
                    actor_ids=["player", v.id],
                    summary=f"Live chat started with {v.name} (ltm={len(ltm_facts)}, recallTool={self.memory_bank.enabled})",
                    payload={
                        "conversationId": conv_id,
                        "villagerId": v.id,
                        "voiceName": vp.voice_name,
                        "longTermMemories": ltm_facts,
                        "recallToolEnabled": self.memory_bank.enabled,
                        "systemInstruction": instruction[:cap],
                        "systemInstructionTruncated": len(instruction) > cap,
                    },
                    day=cur_day,
                    game_minute=cur_min,
                )
            participants.append(
                {
                    "id": v.id,
                    "name": v.name,
                    "voiceName": vp.voice_name,
                    "mood": v.mood,
                    "emotionValence": v.emotion_valence,
                    "systemInstruction": instruction,
                }
            )
        return conv_id, participants

    async def finish_live_conversation_async(
        self,
        *,
        conversation_id: str,
        villager_ids: list[str],
        transcript: list[tuple[str, str, str]],
        caller_email: str,
    ) -> dict[str, Any]:
        """v2.25: Release frozen NPCs and settle a finished Gemini Live transcript into relationships & consequences."""
        unique_ids = list(dict.fromkeys(vid for vid in villager_ids if vid in self.villagers))
        cleaned_turns = [(sid, sname, txt.strip()[:580]) for sid, sname, txt in transcript if txt and txt.strip()]
        has_exchange = any(sid == "player" for sid, _, _ in cleaned_turns) and any(
            sid != "player" for sid, _, _ in cleaned_turns
        )
        outcomes_out: list[dict[str, Any]] = []
        pair_updates_out: list[dict[str, Any]] = []
        turns_to_persist: list[DialogueTurn] = []
        memories_to_persist: list[MemoryEntry] = []

        async with self._lock:
            epoch = self._world_epoch
            cur_day, cur_min = self.day, self.game_minute
            copies = [self.villagers[vid].model_copy(deep=True) for vid in unique_ids]
            primary_ctx = (
                self._build_world_context_locked(self.villagers[unique_ids[0]], counterpart_id="player")
                if unique_ids
                else None
            )
            primary_sched = self._format_remaining_schedule(self.villagers[unique_ids[0]], cur_min) if unique_ids else []
            participant_ctxs = (
                self._build_group_participant_contexts_locked(unique_ids) if len(unique_ids) > 1 else {}
            )
            all_vids = list(self.villagers.keys())

        evaluated: dict[str, tuple[Any, str, bool]] = {}
        live_pair_deltas: list[Any] = []
        if has_exchange and copies:
            from agents.village_agent.agent import DirectedPairDelta

            plain_history = [(sname, txt) for _, sname, txt in cleaned_turns]
            try:
                if len(copies) == 1:
                    rx, summ, secret = await self.cognitive.evaluate_player_live_conversation_outcome(
                        villager=copies[0],
                        transcript=plain_history,
                        game_day=cur_day,
                        game_minute=cur_min,
                        caller_email=caller_email,
                        world_context=primary_ctx,
                        remaining_schedule=primary_sched,
                        all_villager_ids=all_vids,
                    )
                    evaluated[copies[0].id] = (rx, summ, secret)
                    for tp in getattr(rx, "third_party_deltas", None) or []:
                        tid = str(tp.get("toId") or "").strip()
                        if tid and tid != copies[0].id:
                            live_pair_deltas.append(
                                DirectedPairDelta(
                                    from_id=copies[0].id,
                                    to_id=tid,
                                    affinity_delta=int(tp.get("affinityDelta", 0)),
                                    trust_delta=int(tp.get("trustDelta", 0)),
                                    secret=bool(tp.get("secret", False)),
                                    reason=str(tp.get("reason", ""))[:140],
                                )
                            )
                else:
                    grp_eval = await self.cognitive.evaluate_group_conversation_outcomes(
                        participants=copies,
                        transcript=plain_history,
                        game_day=cur_day,
                        game_minute=cur_min,
                        includes_player=True,
                        world_context=primary_ctx,
                        all_villager_ids=all_vids,
                        participant_contexts=participant_ctxs,
                    )
                    evaluated = dict(grp_eval.participants)
                    live_pair_deltas = list(grp_eval.pair_deltas)
            except Exception as exc:
                logger.warning("Live conversation outcome eval skipped safely (%s): %s", conversation_id, exc)

        snap_to_save: WorldSnapshot | None = None
        async with self._lock:
            prev_states = self._live_session_prev_state.pop(conversation_id, {})
            if self._world_epoch == epoch:
                now_iso = datetime.now(tz=UTC).isoformat()
                group_parts = ["player", *unique_ids] if len(unique_ids) > 1 else None
                for sid, sname, txt in cleaned_turns:
                    listener = unique_ids[0] if sid == "player" and unique_ids else "player"
                    dt = DialogueTurn(
                        turnId=f"turn-{uuid.uuid4().hex[:10]}",
                        conversationId=conversation_id,
                        speakerId=sid,
                        speakerName="You" if sid == "player" else sname,
                        listenerId=listener,
                        groupParticipants=group_parts,
                        text=txt,
                        gameDay=cur_day,
                        gameMinute=cur_min,
                        createdAt=now_iso,
                    )
                    self._recent_dialogue.append(dt)
                    turns_to_persist.append(dt)
                if turns_to_persist:
                    self._record_dialogue_count_locked(cur_day, len(turns_to_persist))

                for vid in unique_ids:
                    live_v = self.villagers.get(vid)
                    if live_v is None:
                        continue
                    # Release freeze unconditionally and restore schedule/previous activity
                    if live_v.active_conversation_id == conversation_id:
                        live_v.active_conversation_id = None
                        blk = active_schedule_block(live_v, self.game_minute)
                        if blk.activity == ActivityType.SLEEPING:
                            live_v.activity = ActivityType.SLEEPING
                            live_v.activity_label = blk.description
                        elif vid in prev_states:
                            live_v.activity, live_v.activity_label = prev_states[vid]
                        else:
                            live_v.activity = blk.activity
                            live_v.activity_label = blk.description

                    if not has_exchange:
                        continue
                    self._villager_active_day[vid] = cur_day
                    live_v.last_active_day = max(live_v.last_active_day, cur_day)
                    last_line = next((t for s, _, t in reversed(cleaned_turns) if s == vid), None)
                    if last_line:
                        live_v.speech_bubble = last_line[:200]
                        self._bubble_ttl[vid] = 18

                    ev_entry = evaluated.get(vid)
                    schedule_adapted = False
                    adaptation_summary: str | None = None
                    eff_aff = 0
                    eff_trust = 0
                    capped = False
                    mem_summary = f"Had a live voice conversation with Rowan ({len(cleaned_turns)} turns)."
                    if ev_entry is not None:
                        rx, mem_summary, secret = ev_entry
                        p_ev_val = max(-22, min(20, (rx.affinity_delta * 2) if rx.affinity_delta else 4))
                        schedule_adapted, adaptation_summary = self._apply_villager_reaction_locked(
                            live_v, rx.mood, rx.schedule_change, self.game_minute, event_valence=p_ev_val
                        )
                        # v2.28 B6: Honor explicit 0/0 evaluator deltas instead of overriding with +2/+1!
                        # (+2/+1 fallback stays strictly in the `else:` branch when the evaluator itself failed.)
                        d_aff = rx.affinity_delta
                        d_trust = rx.trust_delta
                        eff_aff, eff_trust, capped = self._apply_live_relationship_delta_locked(
                            vid,
                            delta_affinity=d_aff,
                            delta_trust=d_trust,
                            gossip=f"Live chat with Rowan: {mem_summary[:100]}",
                            secret=secret,
                        )
                        self._apply_belief_update_locked(live_v, rx.belief_update, "player", cur_day)
                        apply_goal_update(live_v, rx.goal_update, cur_day)
                        apply_stance_shift(self.conflicts, vid, rx.stance_shift)
                        self._apply_conflict_updates_locked(
                            proposer_id=vid,
                            conflict_id=rx.conflict_id,
                            tension_delta=rx.tension_delta,
                            proposed_conflict=rx.proposed_conflict,
                            cur_day=cur_day,
                        )
                        if rx.proposed_event is not None:
                            self._try_create_villager_event_locked(live_v, rx.proposed_event, cur_day, self.game_minute)
                    else:
                        eff_aff, eff_trust, capped = self._apply_live_relationship_delta_locked(
                            vid,
                            delta_affinity=2,
                            delta_trust=1,
                            gossip="Had a live voice chat with Rowan",
                        )

                    evaluate_villager_wants(live_v, self.conflicts, cur_day)
                    live_v.needs.social = min(100, live_v.needs.social + 12)
                    edge = self._find_relationship_edge(vid, "player")
                    memories_to_persist.append(
                        MemoryEntry(
                            memoryId=f"mem-{uuid.uuid4().hex[:10]}",
                            villagerId=vid,
                            kind="CONVERSATION",
                            summary=mem_summary[:480],
                            importance=8 if (schedule_adapted or abs(eff_aff) >= 8) else 7,
                            gameDay=cur_day,
                            gameMinute=cur_min,
                        )
                    )
                    outcomes_out.append(
                        {
                            "villagerId": vid,
                            "villagerName": live_v.name,
                            "affinityDelta": eff_aff,
                            "trustDelta": eff_trust,
                            "cappedByDailyLimit": capped,
                            "affinity": edge.affinity if edge else 0,
                            "trust": edge.trust if edge else 0,
                            "mood": live_v.mood,
                            "scheduleAdapted": schedule_adapted,
                            "adaptationSummary": adaptation_summary,
                            "summary": mem_summary,
                        }
                    )

                # v2.25/v2.26 (7A): Apply directed NPC-to-NPC pair deltas from Rowan's 1:1 (third-party gossip)
                # and group Live conversations (e.g. talking to A about B updates A -> B, secret if negative & absent!).
                if has_exchange and live_pair_deltas and len(unique_ids) >= 1:
                    present_set = set(unique_ids)
                    pa = self.player_avatar
                    if pa.live_rel_delta_day != self.day:
                        pa.live_rel_delta_day = self.day
                        pa.live_aff_delta_by_villager = {}
                        pa.live_trust_delta_by_villager = {}
                    for pd_obj in live_pair_deltas:
                        fid = pd_obj.from_id
                        tid = pd_obj.to_id
                        if fid not in present_set or tid not in self.villagers or fid == tid:
                            continue
                        is_absent = tid not in present_set
                        max_a = 8 if is_absent else 15
                        max_t = 6 if is_absent else 10
                        raw_a = max(-max_a, min(max_a, int(pd_obj.affinity_delta)))
                        raw_t = max(-max_t, min(max_t, int(pd_obj.trust_delta)))
                        pkey = f"pair:{fid}->{tid}"
                        used_a = int(pa.live_aff_delta_by_villager.get(pkey, 0))
                        used_t = int(pa.live_trust_delta_by_villager.get(pkey, 0))
                        new_a = max(-LIVE_DAILY_AFFINITY_DELTA_CAP, min(LIVE_DAILY_AFFINITY_DELTA_CAP, used_a + raw_a))
                        new_t = max(-LIVE_DAILY_TRUST_DELTA_CAP, min(LIVE_DAILY_TRUST_DELTA_CAP, used_t + raw_t))
                        eff_a = new_a - used_a
                        eff_t = new_t - used_t
                        if eff_a == 0 and eff_t == 0:
                            continue
                        pa.live_aff_delta_by_villager[pkey] = new_a
                        pa.live_trust_delta_by_villager[pkey] = new_t
                        is_secret = (bool(pd_obj.secret) or is_absent) and eff_a < 0
                        adjust_directed_relationship(
                            self.relationships,
                            fid,
                            tid,
                            delta_affinity=eff_a,
                            delta_trust=eff_t,
                            gossip=pd_obj.reason or "Shifted during live group conversation with Rowan",
                            secret=is_secret,
                            count_interaction=not is_absent,
                        )
                        pair_updates_out.append(
                            {
                                "fromId": fid,
                                "fromName": self.villagers[fid].name,
                                "toId": tid,
                                "toName": self.villagers[tid].name,
                                "affinityDelta": eff_a,
                                "trustDelta": eff_t,
                                "secret": is_secret,
                                "absent": is_absent,
                                "cappedByDailyLimit": (eff_a != raw_a) or (eff_t != raw_t),
                                "reason": pd_obj.reason,
                            }
                        )

                snap_to_save = self.get_snapshot(for_save=True)
            else:
                snap_to_save = self.get_snapshot()

        for dt in turns_to_persist:
            try:
                await self._repo_call(self.repo.append_dialogue, self.world_id, dt)
            except Exception as exc:
                logger.warning("append_dialogue failed safely in live chat: %s", exc)
        for mem in memories_to_persist:
            await self.append_memory_cached(mem)
            self._schedule_memory_bank_ingest(
                villager_id=mem.villager_id,
                text=mem.summary,
                day=mem.game_day,
                game_minute=mem.game_minute,
                source="player_live_chat",
            )
        if snap_to_save is not None:
            if has_exchange or turns_to_persist:
                with contextlib.suppress(Exception):
                    await self._save_snapshot_async(snap_to_save)
                self.audit.record_event(
                    category="dialogue",
                    event_type="player_live_chat",
                    actor_ids=["player", *unique_ids],
                    summary=(
                        f"Live chat ({len(unique_ids)} NPC, {len(cleaned_turns)} turns) "
                        f"with {', '.join(unique_ids)}"
                    ),
                    payload={
                        "conversationId": conversation_id,
                        "callerEmail": caller_email,
                        "participantIds": unique_ids,
                        "transcript": [
                            {"speakerId": s, "speakerName": sn, "text": t} for s, sn, t in cleaned_turns
                        ],
                        "outcomes": outcomes_out,
                        "pairUpdates": pair_updates_out,
                    },
                    day=cur_day,
                    game_minute=cur_min,
                )
            await self._notify_snapshot(snap_to_save)

        return {
            "turnCount": len(cleaned_turns),
            "outcomes": outcomes_out,
            "pairUpdates": pair_updates_out,
            "snapshot": snap_to_save.model_dump(mode="json", by_alias=True) if snap_to_save else None,
        }

    async def rewrite_chronicle_tabloid_async(self, edition_day: int, facts: dict[str, Any]) -> bool:
        """v2.25: Asynchronously upgrade Day `edition_day`'s Chronicle into playful cozy-tabloid copy."""
        async with self._lock:
            epoch = self._world_epoch
            target_ed = next((e for e in self.chronicle if e.day == edition_day), None)
            if target_ed is None or not self.cognitive.can_attempt_background_cognition():
                return False
            base_h = target_ed.headline
            base_s = target_ed.summary
            base_hl = list(target_ed.highlights)
            w_sum = target_ed.weather_summary

        rewritten = await self.cognitive.rewrite_chronicle_tabloid(
            day=edition_day,
            base_headline=base_h,
            base_summary=base_s,
            base_highlights=base_hl,
            weather_summary=w_sum,
            facts=facts,
        )
        if not rewritten:
            return False

        snap_to_save: WorldSnapshot | None = None
        async with self._lock:
            if self._world_epoch != epoch:
                return False
            for idx, ed in enumerate(self.chronicle):
                if ed.day == edition_day:
                    self.chronicle[idx] = ed.model_copy(
                        update={
                            "headline": rewritten["headline"],
                            "subheadline": rewritten.get("subheadline"),
                            "summary": rewritten["summary"],
                            "highlights": rewritten["highlights"],
                            "style": "TABLOID",
                        }
                    )
                    snap_to_save = self.get_snapshot(for_save=True)
                    break
        if snap_to_save is None:
            return False
        with contextlib.suppress(Exception):
            await self._save_snapshot_async(snap_to_save)
        self.audit.record_event(
            category="civic",
            event_type="chronicle_tabloid_published",
            summary=f"Tabloid Chronicle Day {edition_day}: {rewritten['headline']}",
            payload={"day": edition_day, **rewritten},
            day=edition_day + 1,
            game_minute=0,
        )
        await self._notify_snapshot(snap_to_save)
        return True

    async def refresh_season_conflicts_async(self, new_day: int) -> bool:
        """v2.25: Ask Gemini 4 for fresh Season 2+ MAJOR conflicts on empty-slate rollovers (deterministic fallback stays if LLM fails)."""
        async with self._lock:
            epoch = self._world_epoch
            if not self.cognitive.can_attempt_background_cognition():
                return False
            copies = {k: v.model_copy(deep=True) for k, v in self.villagers.items()}
            prior = set(self._last_reset_conflict_titles) | {c.title for c in self.conflicts}
            refresh_min = self.game_minute
        generated = await self.cognitive.generate_dynamic_world_scenario(
            copies, previous_titles=prior, game_day=new_day, game_minute=refresh_min
        )
        if not generated or not isinstance(generated.get("conflicts"), list):
            return False
        snap_to_save: WorldSnapshot | None = None
        async with self._lock:
            if self._world_epoch != epoch or self.day != new_day:
                return False
            fresh_majors = apply_llm_generated_scenario(self.villagers, generated, day=new_day)
            if not fresh_majors:
                return False
            keep_active = self._season_refresh_keep_active
            self._season_refresh_keep_active = False
            emergents = [c for c in self.conflicts if c.scope == "EMERGENT"][-3:]
            if keep_active:
                existing_active = [
                    c for c in self.conflicts
                    if c.scope == "MAJOR" and c.status not in ("RESOLVED", "COMPROMISED") and c.created_day < new_day
                ]
                resolved_prev = [
                    c for c in self.conflicts
                    if c.scope == "MAJOR" and c.status in ("RESOLVED", "COMPROMISED")
                ][-2:]
                needed = max(1, 2 - len(existing_active))
                prior_low = {t.lower() for t in prior}
                chosen = [c for c in fresh_majors if c.title.lower() not in prior_low][:needed]
                if not chosen:
                    chosen = fresh_majors[:needed]
                self.conflicts = [*resolved_prev, *existing_active, *chosen, *emergents]
                self._last_reset_conflict_titles = set(list(prior)[-25:]) | {c.title for c in chosen}
            else:
                self.conflicts = [*fresh_majors, *emergents]
                self._last_reset_conflict_titles = set(list(prior)[-25:]) | {c.title for c in fresh_majors}
            # v2.26 BUG-V225-04: Never re-align relationships on Season 2+ async LLM refresh!
            if new_day <= 1:
                align_relationships_with_conflicts(self.relationships, self.conflicts)
            snap_to_save = self.get_snapshot(for_save=True)
        if snap_to_save is not None:
            with contextlib.suppress(Exception):
                await self._save_snapshot_async(snap_to_save)
            await self._notify_snapshot(snap_to_save)
        return True

    async def handle_player_chat(
        self,
        villager_id: str,
        message: str,
        caller_email: str,
    ) -> PlayerChatResponse:
        """Process Player-to-NPC conversation via Gemini 4 Hydrogen + immediate mood/schedule adaptation."""
        # Run Point 1 guardrail before consuming daily quota so blocked PIJ requests return 403 cleanly
        before_agent_callback(message, caller_email=caller_email)
        async with self._lock:
            epoch = self._world_epoch
            villager = self.villagers.get(villager_id)
            if villager is None:
                raise KeyError(f"Unknown villager_id: {villager_id}")
            self._check_and_consume_player_action_locked(
                "chat", target_key=f"chat:{villager_id}", target_limit=2
            )
            villager_copy = villager.model_copy(deep=True)
            nearby_names = [
                other.name
                for other in self.villagers.values()
                if other.id != villager.id and other.current_zone == villager.current_zone
            ]
            cur_day, cur_min = self.day, self.game_minute
            wctx = self._build_world_context_locked(villager, counterpart_id="player")

        raw_memories = await self.list_memories_cached(villager_id, limit=30)
        memories = select_weighted_memories(raw_memories, current_day=cur_day, current_minute=cur_min, limit=8)
        if self.memory_bank.enabled:
            ltm_facts = await self.recall_long_term_memories(villager_id, f"Rowan {message[:160]}", top_k=3)
            seen_m = {normalize_memory_dedupe_key(m.summary) for m in memories}
            for idx_mb, fact in enumerate(ltm_facts):
                fk = normalize_memory_dedupe_key(fact)
                if fk and fk not in seen_m:
                    memories.append(
                        MemoryEntry(
                            memoryId=f"mb-pchat-{idx_mb}",
                            villagerId=villager_id,
                            kind="REFLECTION",
                            summary=fact[:480],
                            importance=8,
                            gameDay=cur_day,
                            gameMinute=cur_min,
                        )
                    )
                    seen_m.add(fk)
        sanitized_message, reaction, memory_summary = await self.cognitive.generate_player_reaction(
            villager=villager_copy,
            player_message=message,
            memories=memories,
            nearby_names=nearby_names,
            game_day=cur_day,
            game_minute=cur_min,
            caller_email=caller_email,
            world_context=wctx,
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
            gameDay=cur_day,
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
            gameDay=cur_day,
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
                self._record_dialogue_count_locked(cur_day, 2)
                self._villager_active_day[villager_id] = cur_day
                live_v = self.villagers.get(villager_id)
                if live_v:
                    live_v.last_active_day = max(live_v.last_active_day, cur_day)
                    live_v.speech_bubble = reply_text[:200]
                    self._bubble_ttl[villager_id] = 18
                    p_ev_val = max(-22, min(20, (reaction.affinity_delta * 2) if reaction.affinity_delta else 4))
                    schedule_adapted, adaptation_summary = self._apply_villager_reaction_locked(
                        live_v, reaction.mood, reaction.schedule_change, self.game_minute, event_valence=p_ev_val
                    )
                    applied_mood = live_v.mood
                    if reaction.affinity_delta != 0 or reaction.trust_delta != 0:
                        d_aff = reaction.affinity_delta
                        d_trust = reaction.trust_delta
                    else:
                        d_aff = 6 if schedule_adapted else 4
                        d_trust = 4
                    adjust_relationship(
                        self.relationships,
                        "player",
                        villager_id,
                        delta_affinity=d_aff,
                        delta_trust=d_trust,
                        gossip=f"Chatted with visitor: {reply_text[:100]}",
                    )
                    self._apply_belief_update_locked(live_v, reaction.belief_update, "player", cur_day)
                    apply_goal_update(live_v, reaction.goal_update, cur_day)
                    apply_stance_shift(self.conflicts, villager_id, reaction.stance_shift)
                    self._apply_conflict_updates_locked(
                        proposer_id=villager_id,
                        conflict_id=reaction.conflict_id,
                        tension_delta=reaction.tension_delta,
                        proposed_conflict=reaction.proposed_conflict,
                        cur_day=cur_day,
                    )
                    if reaction.proposed_event is not None:
                        self._try_create_villager_event_locked(
                            live_v, reaction.proposed_event, cur_day, self.game_minute
                        )
                    evaluate_villager_wants(live_v, self.conflicts, cur_day)
                    live_v.needs.social = min(100, live_v.needs.social + 10)
                snap_to_save = self.get_snapshot(for_save=True)

        if snap_to_save is not None:
            for turn_to_save in (player_turn, npc_turn):
                try:
                    await self._repo_call(self.repo.append_dialogue, self.world_id, turn_to_save)
                except Exception as exc:
                    # v2.19: Retain player chat turn in RAM ring buffer & snapshot on transient Firestore timeout.
                    logger.warning("append_dialogue failed safely in player chat: %s", exc)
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
            self._schedule_memory_bank_ingest(
                villager_id=villager_id,
                text=memory_summary,
                day=cur_day,
                game_minute=cur_min,
                source="player_chat",
            )
            await self._save_snapshot_async(snap_to_save)
            self.audit.record_event(
                category="dialogue",
                event_type="player_chat",
                actor_ids=["player", villager_id],
                summary=f"Rowan -> {villager_copy.name}: {sanitized_message[:80]} | Reply: {reply_text[:80]}",
                payload={
                    "conversationId": conv_id,
                    "callerEmail": caller_email,
                    "playerTurn": player_turn.model_dump(mode="json", by_alias=True),
                    "npcTurn": npc_turn.model_dump(mode="json", by_alias=True),
                    "reaction": reaction.model_dump(mode="json", by_alias=True),
                    "appliedMood": applied_mood,
                    "scheduleAdapted": schedule_adapted,
                    "adaptationSummary": adaptation_summary,
                },
                day=cur_day,
                game_minute=cur_min,
            )

        return PlayerChatResponse(
            turn=player_turn,
            reply=npc_turn,
            cognitiveStatus=self.cognitive.cognitive_status,
            mood=applied_mood,
            scheduleAdapted=schedule_adapted,
            adaptationSummary=adaptation_summary,
        )

    async def move_player_avatar_async(
        self,
        *,
        x: int | None = None,
        y: int | None = None,
        zone_id: ZoneId | None = None,
        direction: str | None = None,
    ) -> PlayerAvatarState:
        """Move playable visitor avatar via tile coordinates, zone target, or 1-tile directional step."""
        async with self._lock:
            cur = self.player_avatar.position
            if direction is not None:
                dx, dy = {"up": (0, -1), "down": (0, 1), "left": (-1, 0), "right": (1, 0)}[direction]
                nx = max(0, min(self.vmap.width - 1, cur.x + dx))
                ny = max(0, min(self.vmap.height - 1, cur.y + dy))
                self.player_avatar.facing = direction  # type: ignore[assignment]
                if not self.vmap.walkable[ny][nx]:
                    raise ValueError(f"Tile ({nx}, {ny}) is blocked")
                self.player_avatar.position = TileCoord(x=nx, y=ny)
                self.player_avatar.path = []
                self.player_avatar.current_zone = find_zone_for_coord(self.player_avatar.position)
            else:
                if zone_id is not None:
                    target = self._pick_zone_target_tile(zone_id, 0)
                else:
                    if x is None or y is None:
                        raise ValueError("Both x and y coordinates are required")
                    if not self.vmap.walkable[y][x]:
                        raise ValueError(f"Tile ({x}, {y}) is not walkable")
                    target = TileCoord(x=x, y=y)
                route = astar_path(cur, target, self.vmap.walkable)
                if not route:
                    raise ValueError(f"No walkable path to ({target.x}, {target.y})")
                self.player_avatar.path = route[1:]
                # Take the first step immediately for crisp interactive feel
                self._advance_player_avatar_step()
            avatar_copy = self.player_avatar.model_copy(deep=True)
            snap = self.get_snapshot(for_save=True)
        await self._save_snapshot_async(snap)
        await self._notify_snapshot(snap)
        return avatar_copy

    async def ring_town_bell_async(self, caller_email: str) -> dict[str, Any]:
        """Ring the Town Square bell to summon awake villagers for a 45-minute town gathering."""
        gathered: list[str] = []
        async with self._lock:
            self._check_and_consume_player_action_locked("ring_bell")
            now_total = self._total_minutes()
            self.player_avatar.last_bell_minute = now_total
            cur_min = self.game_minute
            for v in self.villagers.values():
                if v.activity == ActivityType.SLEEPING or cur_min >= 1380:
                    continue
                mutation = ScheduleMutation(
                    startMinute=cur_min,
                    endMinute=min(1440, cur_min + 45),
                    zoneId=ZoneId.TOWN_SQUARE,
                    activity=ActivityType.SOCIALIZING,
                    description="Gathering in Town Square after hearing the village bell",
                    reason="Town Square bell rang — gathering to hear news",
                )
                adapted, _ = self._apply_villager_reaction_locked(v, "curious", mutation, cur_min)
                if adapted:
                    v.speech_bubble = "The town bell! Let's see what's happening in the square."
                    self._bubble_ttl[v.id] = 10
                    gathered.append(v.id)
            snap = self.get_snapshot(for_save=True)
        await self._save_snapshot_async(snap)
        await self._notify_snapshot(snap)
        return {
            "rangBy": caller_email,
            "gatheredVillagerIds": gathered,
            "gatheredCount": len(gathered),
            "gameMinute": snap.game_minute,
        }

    async def give_gift_async(
        self,
        *,
        villager_id: str,
        item_id: str,
        note: str | None,
        caller_email: str,
    ) -> GiftResponse:
        """Give an inventory item to a villager, boosting affinity/trust and recording an episodic memory."""
        if item_id not in ITEM_BY_ID:
            raise ValueError(f"Unknown itemId: {item_id}")
        item_spec = ITEM_BY_ID[item_id]
        clean_note = ""
        if note and note.strip():
            checked = before_agent_callback(note, caller_email=caller_email)
            clean_note = inspect_for_memory_poisoning(checked.sanitized_text)

        async with self._lock:
            if villager_id not in self.villagers:
                raise KeyError(f"Unknown villager_id: {villager_id}")
            qty = self.player_avatar.inventory.get(item_id, 0)
            if qty <= 0:
                raise ValueError(f"Player inventory has no {item_spec.name} ({item_id})")
            self._check_and_consume_player_action_locked("gift", target_key=f"gift:{villager_id}", target_limit=1)
            self.player_avatar.inventory[item_id] = qty - 1
            if self.player_avatar.inventory[item_id] <= 0:
                del self.player_avatar.inventory[item_id]

            v = self.villagers[villager_id]
            v.inventory[item_id] = v.inventory.get(item_id, 0) + 1
            is_fav = villager_id in item_spec.preferred_by
            edge = adjust_relationship(
                self.relationships,
                "player",
                villager_id,
                delta_affinity=18 if is_fav else 10,
                delta_trust=8,
                gossip=f"Received {item_spec.name} from Rowan!",
            )
            self.player_avatar.reputation = min(100, self.player_avatar.reputation + 2)
            apply_valence_boost(v, 14 if is_fav else 10)
            if v.needs.hunger > 18 and v.needs.energy > 18 and v.emotion_valence >= 10:
                v.mood = "delighted" if is_fav else "grateful"
            v.needs.social = min(100, v.needs.social + 15)
            v.needs.inspiration = min(100, v.needs.inspiration + 10)
            reaction_text = (
                f"Oh, {item_spec.name}! You remembered my favorite — thank you so much!"
                if is_fav
                else f"How thoughtful of you to bring {item_spec.name}! I'll put this to good use."
            )
            v.speech_bubble = reaction_text[:200]
            self._bubble_ttl[villager_id] = 16
            cur_day, cur_min = self.day, self.game_minute
            v.last_active_day = max(v.last_active_day, cur_day)
            self._villager_active_day[villager_id] = cur_day
            inv_copy = dict(self.player_avatar.inventory)
            snap = self.get_snapshot(for_save=True)

        mem_text = f"The visitor gifted me {item_spec.name}" + (f" with note: {clean_note}" if clean_note else ".")
        await self.append_memory_cached(
            MemoryEntry(
                memoryId=new_id("mem"),
                villagerId=villager_id,
                kind="OBSERVATION",
                summary=inspect_for_memory_poisoning(mem_text)[:480],
                importance=8 if is_fav else 6,
                gameDay=cur_day,
                gameMinute=cur_min,
            )
        )
        await self._save_snapshot_async(snap)
        await self._notify_snapshot(snap)
        return GiftResponse(
            villagerId=villager_id,
            itemId=item_id,
            affinity=edge.affinity,
            trust=edge.trust,
            relationshipLabel=edge.label,
            reactionText=reaction_text,
            playerInventory=inv_copy,
        )

    async def accept_quest_async(self, quest_id: str) -> VillageQuest:
        async with self._lock:
            quest = next((q for q in self.quests if q.quest_id == quest_id), None)
            if quest is None:
                raise KeyError(f"Unknown quest_id: {quest_id}")
            if quest.status != "OPEN":
                raise ValueError(f"Quest {quest_id} is already {quest.status}")
            self._check_and_consume_player_action_locked("quest_accept")
            quest.status = "ACTIVE"
            q_copy = quest.model_copy(deep=True)
            snap = self.get_snapshot(for_save=True)
        await self._save_snapshot_async(snap)
        await self._notify_snapshot(snap)
        return q_copy

    async def complete_quest_async(self, quest_id: str) -> dict[str, Any]:
        async with self._lock:
            quest = next((q for q in self.quests if q.quest_id == quest_id), None)
            if quest is None:
                raise KeyError(f"Unknown quest_id: {quest_id}")
            if quest.status == "COMPLETED":
                raise ValueError(f"Quest {quest_id} is already completed")
            req_qty = self.player_avatar.inventory.get(quest.required_item_id, 0)
            if req_qty <= 0:
                raise ValueError(f"Missing required item {quest.required_item_id} to complete quest")
            self._check_and_consume_player_action_locked("quest_complete")
            self.player_avatar.inventory[quest.required_item_id] = req_qty - 1
            if self.player_avatar.inventory[quest.required_item_id] <= 0:
                del self.player_avatar.inventory[quest.required_item_id]
            self.player_avatar.inventory[quest.reward_item_id] = (
                self.player_avatar.inventory.get(quest.reward_item_id, 0) + 1
            )
            quest.status = "COMPLETED"
            quest.completed_day = self.day
            target_v = self.villagers.get(quest.target_villager_id)
            if target_v is not None:
                target_v.inventory[quest.required_item_id] = (
                    target_v.inventory.get(quest.required_item_id, 0) + 1
                )
                apply_valence_boost(target_v, 16)
                if target_v.needs.hunger > 18 and target_v.needs.energy > 18 and target_v.emotion_valence >= 10:
                    target_v.mood = "delighted"
                target_v.speech_bubble = f"Thank you for completing '{quest.title}'!"[:200]
                self._bubble_ttl[target_v.id] = 16
            edge = adjust_relationship(
                self.relationships,
                "player",
                quest.target_villager_id,
                delta_affinity=20,
                delta_trust=12,
                gossip=f"Rowan completed errand: {quest.title}",
            )
            mended_pair: dict[str, Any] | None = None
            if (
                quest.quest_id.startswith("quest-peace-")
                and quest.giver_id != quest.target_villager_id
                and quest.giver_id in self.villagers
                and quest.target_villager_id in self.villagers
            ):
                # v2.33: Broker Peace quests directly mend the estranged pair's bond (+18 affinity / +10 trust).
                giver_v = self.villagers[quest.giver_id]
                target_name = target_v.name if target_v is not None else quest.target_villager_id
                item_label = ITEM_BY_ID[quest.required_item_id].name if quest.required_item_id in ITEM_BY_ID else quest.required_item_id
                pair_edge = adjust_relationship(
                    self.relationships,
                    quest.giver_id,
                    quest.target_villager_id,
                    delta_affinity=18,
                    delta_trust=10,
                    gossip=f"Rowan brokered peace between {giver_v.name} and {target_name} with {item_label}",
                )
                apply_valence_boost(giver_v, 10)
                if target_v is not None:
                    target_v.known_gossip = [
                        *target_v.known_gossip,
                        f"Rowan helped mend my rift with {giver_v.name} using {item_label}.",
                    ][-8:]
                giver_v.known_gossip = [
                    *giver_v.known_gossip,
                    f"Rowan helped mend my rift with {target_name} using {item_label}.",
                ][-8:]
                mended_pair = {
                    "giverId": quest.giver_id,
                    "targetId": quest.target_villager_id,
                    "affinity": pair_edge.affinity,
                    "trust": pair_edge.trust,
                    "label": pair_edge.label,
                }
            self.player_avatar.reputation = min(100, self.player_avatar.reputation + 6)
            q_copy = quest.model_copy(deep=True)
            inv_copy = dict(self.player_avatar.inventory)
            snap = self.get_snapshot(for_save=True)
        await self._save_snapshot_async(snap)
        await self._notify_snapshot(snap)
        resp_payload: dict[str, Any] = {
            "quest": q_copy.model_dump(mode="json", by_alias=True),
            "playerInventory": inv_copy,
            "affinity": edge.affinity,
            "relationshipLabel": edge.label,
        }
        if mended_pair is not None:
            resp_payload["mendedPair"] = mended_pair
        return resp_payload

    async def post_bulletin_async(
        self,
        *,
        title: str,
        body: str,
        zone_id: ZoneId,
        caller_email: str,
    ) -> BulletinPost:
        """Pin a SAIF-guarded notice to the Village Bulletin Board."""
        safe_title = inspect_for_memory_poisoning(before_agent_callback(title, caller_email=caller_email).sanitized_text)
        safe_body = inspect_for_memory_poisoning(before_agent_callback(body, caller_email=caller_email).sanitized_text)
        async with self._lock:
            self._check_and_consume_player_action_locked("bulletin_post")
            post = BulletinPost(
                postId=new_id("post"),
                author=friendly_entity_name(caller_email)[:60],
                title=safe_title[:80],
                body=safe_body[:280],
                zoneId=zone_id,
                day=self.day,
                gameMinute=self.game_minute,
                readBy=[],
            )
            self.bulletin_board = [*self.bulletin_board, post][-20:]
            for v in self.villagers.values():
                if v.current_zone == zone_id and v.activity != ActivityType.SLEEPING:
                    post.read_by.append(v.id)
                    v.known_gossip = [*v.known_gossip, f"Notice '{post.title}': {post.body[:80]}"][-8:]
            snap = self.get_snapshot(for_save=True)
        await self._save_snapshot_async(snap)
        await self._notify_snapshot(snap)
        return post

    async def inject_world_event_async(
        self,
        *,
        title: str,
        description: str,
        kind: str,
        zone_id: ZoneId,
        duration_minutes: int,
        weather_override: WeatherType | None,
        caller_email: str,
        start_minute: int | None = None,
        scheduled_day: str = "current",
    ) -> WorldEvent:
        """Director control: inject an immediate or scheduled SAIF-guarded world event."""
        safe_title = inspect_for_memory_poisoning(before_agent_callback(title, caller_email=caller_email).sanitized_text)
        safe_desc = inspect_for_memory_poisoning(
            before_agent_callback(description, caller_email=caller_email).sanitized_text
        )
        async with self._lock:
            self._check_and_consume_player_action_locked("inject_event")
            cur_min = self.game_minute
            target_day = self.day + 1 if scheduled_day == "next" else self.day
            eff_start = cur_min if start_minute is None else max(0, min(1439, start_minute))
            if target_day == self.day and start_minute is not None and eff_start < cur_min:
                target_day = self.day + 1
            eff_end = min(1440, eff_start + duration_minutes)
            is_active_now = target_day == self.day and eff_start <= cur_min < eff_end

            evt = WorldEvent(
                eventId=new_id("evt"),
                title=safe_title[:100],
                description=safe_desc[:240],
                kind=kind,  # type: ignore[arg-type]
                zoneId=zone_id,
                day=target_day,
                startMinute=eff_start,
                endMinute=eff_end,
                createdBy=friendly_entity_name(caller_email)[:60],
                active=is_active_now,
            )
            self.active_events = [*self.active_events[-7:], evt]
            if weather_override is not None and is_active_now:
                temp, w_desc = WEATHER_DESCRIPTIONS[weather_override]
                self.weather = WeatherState(
                    condition=weather_override,
                    temperatureC=temp,
                    description=w_desc,
                    changedAtMinute=cur_min,
                    nextChangeMinute=min(1440, cur_min + duration_minutes),
                )
            if is_active_now:
                for v in self.villagers.values():
                    if v.activity == ActivityType.SLEEPING or cur_min >= 1380:
                        continue
                    if weather_override in (WeatherType.RAIN, WeatherType.THUNDERSTORM):
                        apply_weather_shelter(v, self.weather, cur_min)
                    else:
                        mutation = ScheduleMutation(
                            startMinute=cur_min,
                            endMinute=min(1440, cur_min + min(duration_minutes, 120)),
                            zoneId=zone_id,
                            activity=ActivityType.SOCIALIZING,
                            description=f"Attending {evt.title} at {ZONE_BY_ID[zone_id].name}",
                            reason=f"World event: {evt.title}",
                        )
                        self._apply_villager_reaction_locked(v, "excited", mutation, cur_min)
                        v.speech_bubble = f"{evt.title}! Heading to {ZONE_BY_ID[zone_id].name}!"[:200]
                        self._bubble_ttl[v.id] = 12
                    v.known_gossip = [*v.known_gossip, f"Event: {evt.title} — {evt.description[:80]}"][-8:]
            elif target_day == self.day and eff_start > cur_min:
                # Pre-schedule awake/future attendance for later today without disturbing sleep now
                for v in self.villagers.values():
                    if eff_start < 360 or eff_start >= 1350:
                        continue
                    mutation = ScheduleMutation(
                        startMinute=eff_start,
                        endMinute=min(1440, eff_start + min(duration_minutes, 120)),
                        zoneId=zone_id,
                        activity=ActivityType.SOCIALIZING,
                        description=f"Planned: {evt.title} at {ZONE_BY_ID[zone_id].name}",
                        reason=f"Scheduled event: {evt.title}",
                    )
                    self._apply_villager_reaction_locked(v, None, mutation, cur_min)
                    v.known_gossip = [
                        *v.known_gossip,
                        f"Upcoming Event ({self._format_hhmm(eff_start)}): {evt.title}",
                    ][-8:]
            snap = self.get_snapshot(for_save=True)
        await self._save_snapshot_async(snap)
        await self._notify_snapshot(snap)
        return evt

    async def set_weather_async(self, condition: WeatherType, description: str | None = None) -> WeatherState:
        async with self._lock:
            self._check_and_consume_player_action_locked("set_weather")
            temp, default_desc = WEATHER_DESCRIPTIONS[condition]
            cur_min = self.game_minute
            self.weather = WeatherState(
                condition=condition,
                temperatureC=temp,
                description=(description.strip()[:160] if description and description.strip() else default_desc),
                changedAtMinute=cur_min,
                nextChangeMinute=min(1440, cur_min + 240),
            )
            if condition in (WeatherType.RAIN, WeatherType.THUNDERSTORM):
                for v in self.villagers.values():
                    apply_weather_shelter(v, self.weather, cur_min)
            w_copy = self.weather.model_copy(deep=True)
            snap = self.get_snapshot(for_save=True)
        await self._save_snapshot_async(snap)
        await self._notify_snapshot(snap)
        return w_copy

    async def submit_feedback_async(
        self,
        req: AgentFeedbackRequest,
        caller_email: str,
    ) -> AgentFeedbackItem:
        """Validate, SAIF-sanitize, and persist a structured bug report or feature suggestion."""
        safe_title = inspect_for_memory_poisoning(
            before_agent_callback(req.title, caller_email=caller_email).sanitized_text
        )
        safe_desc = inspect_for_memory_poisoning(
            before_agent_callback(req.description, caller_email=caller_email).sanitized_text
        )
        safe_steps = [
            inspect_for_memory_poisoning(before_agent_callback(s, caller_email=caller_email).sanitized_text)[:200]
            for s in req.repro_steps
            if s.strip()
        ]
        safe_expected = (
            inspect_for_memory_poisoning(
                before_agent_callback(req.expected_behavior, caller_email=caller_email).sanitized_text
            )[:300]
            if req.expected_behavior and req.expected_behavior.strip()
            else None
        )
        safe_actual = (
            inspect_for_memory_poisoning(
                before_agent_callback(req.actual_behavior, caller_email=caller_email).sanitized_text
            )[:300]
            if req.actual_behavior and req.actual_behavior.strip()
            else None
        )
        async with self._lock:
            item = AgentFeedbackItem(
                feedbackId=new_id("fb"),
                kind=req.kind,
                severity=req.severity,
                title=safe_title[:120],
                description=safe_desc[:800],
                reproSteps=safe_steps,
                expectedBehavior=safe_expected,
                actualBehavior=safe_actual,
                author=caller_email.split("@")[0][:60] or "external-agent",
                worldDay=self.day,
                gameMinute=self.game_minute,
            )
            self.recent_feedback = [item, *self.recent_feedback][:50]
            snap = self.get_snapshot(for_save=True)
        await self._repo_call(self.repo.append_feedback, self.world_id, item)
        await self._save_snapshot_async(snap)
        await self._notify_snapshot(snap)
        return item

    def get_agent_observation(self) -> AgentObservation:
        """Build complete headless observation bundle with Manhattan distances & legal affordances."""
        snap = self.get_snapshot()
        return self._build_agent_observation_from_snapshot(snap)

    async def get_agent_observation_async(self) -> AgentObservation:
        """Lock-safe observation read preventing concurrent rollover mutation races."""
        async with self._lock:
            snap = self.get_snapshot()
        return self._build_agent_observation_from_snapshot(snap)

    def _build_agent_observation_from_snapshot(self, snap: WorldSnapshot) -> AgentObservation:
        px, py = snap.player_avatar.position.x, snap.player_avatar.position.y
        distances = {
            v.id: abs(v.position.x - px) + abs(v.position.y - py)
            for v in snap.villagers
        }
        nearby = [vid for vid, dist in distances.items() if dist <= 5]
        sleeping = [v.id for v in snap.villagers if v.activity == ActivityType.SLEEPING]
        return AgentObservation(
            apiVersion="2.0",
            snapshot=snap,
            itemCatalog=list(ITEM_CATALOG),
            nearbyVillagerIds=nearby,
            villagerDistances=distances,
            sleepingVillagerIds=sleeping,
            affordances=build_agent_affordances(snap, nearby),
        )

    async def buy_from_villager_async(
        self,
        *,
        villager_id: str,
        item_id: str,
        quantity: int,
        note: str | None,
        caller_email: str,
    ) -> dict[str, Any]:
        """Player/agent buys goods from a villager using gold coins at live market price."""
        clean_note = None
        if note and note.strip():
            clean_note = inspect_for_memory_poisoning(
                before_agent_callback(note, caller_email=caller_email).sanitized_text
            )
        async with self._lock:
            seller = self.villagers.get(villager_id)
            if seller is None:
                raise KeyError(f"Unknown villager_id: {villager_id}")
            price_entry = self.market.prices.get(item_id)
            raw_unit_price = price_entry.current_price if price_entry else 10
            allowed, adj_price, policy_reason = evaluate_trade_relationship_policy(
                buyer_id="player",
                seller_id=seller.id,
                item_id=item_id,
                base_unit_price=raw_unit_price,
                conflicts=self.conflicts,
                relationships=self.relationships,
                is_player_trade=True,
                alliances=self.alliances,
                player_reputation=self.player_avatar.reputation,
                day=self.day,
                base_item_price=BASE_ITEM_PRICES.get(item_id, raw_unit_price),
            )
            if not allowed:
                raise ValueError(policy_reason or f"{seller.name} refuses to trade with you right now.")
            self._check_and_consume_player_action_locked(
                "market_trade", target_key=f"market_trade:{seller.id}", target_limit=2
            )
            new_p_gold, new_v_gold, tx = execute_coin_trade(
                market=self.market,
                buyer_id="player",
                buyer_gold=self.player_avatar.gold,
                buyer_inv=self.player_avatar.inventory,
                seller_id=seller.id,
                seller_gold=seller.gold,
                seller_inv=seller.inventory,
                item_id=item_id,
                quantity=quantity,
                day=self.day,
                game_minute=self.game_minute,
                kind="PLAYER_BUY",
                note=clean_note or f"Rowan bought {quantity}x {ITEM_BY_ID[item_id].name}",
                unit_price_override=adj_price,
            )
            self.player_avatar.gold = new_p_gold
            seller.gold = new_v_gold
            collect_sales_tax(self.market, seller, tx.total_gold, self.conflicts, self.day)
            award_craft_xp(seller, quantity, day=self.day, all_villagers=self.villagers)
            seller.speech_bubble = (
                f"Deal ({tx.total_gold}g — {policy_reason})" if policy_reason else f"Thank you for your business! ({tx.total_gold}g)"
            )[:200]
            self._bubble_ttl[seller.id] = 12
            recompute_market_prices(
                self.market,
                self.villagers,
                self.weather,
                self.active_events,
                conflicts=self.conflicts,
                steward_policy_code=self.steward.policy_code if self.steward else None,
                player_gold=self.player_avatar.gold,
            )
            evaluate_villager_wants(seller, self.conflicts, self.day)
            adjust_relationship(
                self.relationships, "player", seller.id, delta_affinity=4, delta_trust=1, gossip=tx.note
            )
            compute_holistic_emotion(
                villager=seller, conflicts=self.conflicts, relationships=self.relationships, recent_event_valence=8
            )
            snap = self.get_snapshot(for_save=True)
        await self._save_snapshot_async(snap)
        await self._notify_snapshot(snap)
        return {
            "transaction": tx.model_dump(mode="json", by_alias=True),
            "playerGold": snap.player_avatar.gold,
            "playerInventory": dict(snap.player_avatar.inventory),
            "villagerGold": seller.gold,
            "pricePolicyNote": policy_reason,
            "market": snap.market.model_dump(mode="json", by_alias=True),
        }

    async def sell_to_villager_async(
        self,
        *,
        villager_id: str,
        item_id: str,
        quantity: int,
        note: str | None,
        caller_email: str,
    ) -> dict[str, Any]:
        """Player/agent sells goods from inventory to a villager for gold coins."""
        clean_note = None
        if note and note.strip():
            clean_note = inspect_for_memory_poisoning(
                before_agent_callback(note, caller_email=caller_email).sanitized_text
            )
        async with self._lock:
            buyer = self.villagers.get(villager_id)
            if buyer is None:
                raise KeyError(f"Unknown villager_id: {villager_id}")
            price_entry = self.market.prices.get(item_id)
            raw_unit_price = price_entry.current_price if price_entry else 10
            allowed, adj_price, policy_reason = evaluate_trade_relationship_policy(
                buyer_id=buyer.id,
                seller_id="player",
                item_id=item_id,
                base_unit_price=raw_unit_price,
                conflicts=self.conflicts,
                relationships=self.relationships,
                is_player_trade=True,
                alliances=self.alliances,
                player_reputation=self.player_avatar.reputation,
                day=self.day,
            )
            if not allowed:
                raise ValueError(policy_reason or f"{buyer.name} refuses to buy from you right now.")
            self._check_and_consume_player_action_locked(
                "market_trade", target_key=f"market_trade:{buyer.id}", target_limit=2
            )
            new_v_gold, new_p_gold, tx = execute_coin_trade(
                market=self.market,
                buyer_id=buyer.id,
                buyer_gold=buyer.gold,
                buyer_inv=buyer.inventory,
                seller_id="player",
                seller_gold=self.player_avatar.gold,
                seller_inv=self.player_avatar.inventory,
                item_id=item_id,
                quantity=quantity,
                day=self.day,
                game_minute=self.game_minute,
                kind="PLAYER_SELL",
                note=clean_note or f"Rowan sold {quantity}x {ITEM_BY_ID[item_id].name}",
                unit_price_override=adj_price,
                enforce_buyer_stock_cap=True,
            )
            buyer.gold = new_v_gold
            self.player_avatar.gold = new_p_gold
            buyer.speech_bubble = f"Fair deal! Here is {tx.total_gold}g."[:200]
            self._bubble_ttl[buyer.id] = 12
            recompute_market_prices(
                self.market,
                self.villagers,
                self.weather,
                self.active_events,
                conflicts=self.conflicts,
                steward_policy_code=self.steward.policy_code if self.steward else None,
                player_gold=self.player_avatar.gold,
            )
            evaluate_villager_wants(buyer, self.conflicts, self.day)
            adjust_relationship(
                self.relationships, "player", buyer.id, delta_affinity=4, delta_trust=1, gossip=tx.note
            )
            compute_holistic_emotion(
                villager=buyer, conflicts=self.conflicts, relationships=self.relationships, recent_event_valence=8
            )
            snap = self.get_snapshot(for_save=True)
        await self._save_snapshot_async(snap)
        await self._notify_snapshot(snap)
        return {
            "transaction": tx.model_dump(mode="json", by_alias=True),
            "playerGold": snap.player_avatar.gold,
            "playerInventory": dict(snap.player_avatar.inventory),
            "villagerGold": buyer.gold,
            "pricePolicyNote": policy_reason,
            "market": snap.market.model_dump(mode="json", by_alias=True),
        }

    async def mediate_conflict_async(
        self,
        *,
        conflict_id: str,
        stance: str,
        note: str,
        caller_email: str,
    ) -> dict[str, Any]:
        """Lobby a side or convene a Democratic Town Meeting Vote on an active village conflict (4-pt SAIF guarded)."""
        safe_note = inspect_for_memory_poisoning(
            before_agent_callback(note, caller_email=caller_email).sanitized_text
        )
        async with self._lock:
            target = next((c for c in self.conflicts if c.conflict_id == conflict_id), None)
            if target is None:
                raise KeyError(f"Unknown conflict_id: {conflict_id}")
            quota_action = "conflict_mediate" if stance == "compromise" else "conflict_side"
            self._check_and_consume_player_action_locked(
                quota_action, target_key=f"conflict:{conflict_id}", target_limit=1
            )
            result = execute_conflict_lobbying_or_town_vote(
                conflict=target,
                stance=stance,  # type: ignore[arg-type]
                note=safe_note,
                relationships=self.relationships,
                villagers=self.villagers,
                active_events=self.active_events,
                day=self.day,
                game_minute=self.game_minute,
                alliances=self.alliances,
                player_reputation=self.player_avatar.reputation,
            )
            if result.get("flipFlopPenaltyApplied"):
                self.player_avatar.reputation = max(0, self.player_avatar.reputation - 10)
            elif stance == "compromise":
                self.player_avatar.reputation = min(100, self.player_avatar.reputation + 5)
            maybe_post_villager_town_notice(
                villagers=self.villagers,
                market=self.market,
                conflicts=self.conflicts,
                bulletin_board=self.bulletin_board,
                day=self.day,
                game_minute=self.game_minute,
            )
            sync_conflict_crisis_and_consequences(
                conflicts=self.conflicts,
                relationships=self.relationships,
                market=self.market,
                villagers=self.villagers,
                active_events=self.active_events,
                bulletin_board=self.bulletin_board,
                day=self.day,
                game_minute=self.game_minute,
                alliances=self.alliances,
            )
            recompute_market_prices(
                self.market,
                self.villagers,
                self.weather,
                self.active_events,
                conflicts=self.conflicts,
                steward_policy_code=self.steward.policy_code if self.steward else None,
                player_gold=self.player_avatar.gold,
            )
            for v in self.villagers.values():
                evaluate_villager_wants(v, self.conflicts, self.day)
            snap = self.get_snapshot(for_save=True)
        await self._save_snapshot_async(snap)
        await self._notify_snapshot(snap)
        return result

    async def contribute_project_async(
        self,
        *,
        project_id: str,
        item_id: str | None = None,
        gold_amount: int = 0,
        caller_email: str = "",
    ) -> dict[str, Any]:
        """Allow Rowan to contribute craft goods or construction wages to a Cooperative Guild Project."""
        _ = caller_email
        async with self._lock:
            proj = next((p for p in self.projects if p.project_id == project_id), None)
            if proj is None:
                raise KeyError(f"Unknown project_id: {project_id}")
            self._check_and_consume_player_action_locked("project_contribute")
            new_gold, res = contribute_to_project(
                project=proj,
                contributor_id="player",
                contributor_gold=self.player_avatar.gold,
                contributor_inv=self.player_avatar.inventory,
                villagers=self.villagers,
                relationships=self.relationships,
                active_events=self.active_events,
                bulletin_board=self.bulletin_board,
                day=self.day,
                game_minute=self.game_minute,
                item_id=item_id,
                gold_amount=gold_amount,
                market=self.market,
            )
            self.player_avatar.gold = new_gold
            self.player_avatar.reputation = min(100, self.player_avatar.reputation + 5)
            snap = self.get_snapshot(for_save=True)
        await self._save_snapshot_async(snap)
        await self._notify_snapshot(snap)
        return {
            **res,
            "playerGold": snap.player_avatar.gold,
            "playerReputation": snap.player_avatar.reputation,
            "playerInventory": dict(snap.player_avatar.inventory),
        }

    async def endorse_steward_async(self, *, candidate_id: str, caller_email: str = "") -> dict[str, Any]:
        """Allow Rowan to endorse a candidate for the Day 5 Village Steward Election."""
        _ = caller_email
        async with self._lock:
            if candidate_id not in self.villagers:
                raise KeyError(f"Unknown candidate_id: {candidate_id}")
            current_season = ((self.day - 1) // 10) + 1
            if self.steward is not None and (((self.steward.elected_day - 1) // 10) + 1 >= current_season):
                raise ValueError(f"{self.steward.steward_name} has already been elected Village Steward")
            self._endorsed_steward_id = candidate_id
            cand = self.villagers[candidate_id]
            adjust_relationship(
                self.relationships,
                "player",
                candidate_id,
                delta_affinity=8,
                delta_trust=6,
                gossip=f"Rowan endorsed {cand.name} for Village Steward!",
            )
            snap = self.get_snapshot(for_save=True)
        await self._save_snapshot_async(snap)
        await self._notify_snapshot(snap)
        return {
            "endorsedCandidateId": candidate_id,
            "candidateName": cand.name,
            "note": f"Rowan endorsed {cand.name} for the Day 5 Village Steward Election!",
        }

    def get_agent_history(self) -> AgentHistoryPayload:
        """Export structured dialogue, adapted schedules, market, conflicts, beliefs & Chronicle."""
        snap = self.get_snapshot()
        return self._build_agent_history_from_snapshot(snap)

    async def get_agent_history_async(self) -> AgentHistoryPayload:
        """Lock-safe history export preventing concurrent rollover mutation races."""
        async with self._lock:
            snap = self.get_snapshot()
        return self._build_agent_history_from_snapshot(snap)

    def _build_agent_history_from_snapshot(self, snap: WorldSnapshot) -> AgentHistoryPayload:
        return AgentHistoryPayload(
            worldId=snap.world_id,
            day=snap.day,
            gameMinute=snap.game_minute,
            dialogue=list(snap.recent_dialogue),
            activeEvents=list(snap.active_events),
            chronicle=list(snap.chronicle),
            relationships=list(snap.relationships),
            adaptedSchedules={
                v.id: [b for b in v.schedule if b.is_adapted] for v in snap.villagers
            },
            beliefsByVillager={v.id: list(v.beliefs) for v in snap.villagers},
            coreMemoriesByVillager={v.id: list(v.core_memories) for v in snap.villagers},
            market=snap.market,
            conflicts=list(snap.conflicts),
            goldByVillager={v.id: v.gold for v in snap.villagers},
            wantsByVillager={v.id: list(v.wants) for v in snap.villagers},
        )
