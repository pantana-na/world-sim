"""Deterministic v2.0 Living Willowbrook mechanics: Needs, Weather, Relationships, Economy, Quests, Chronicle & Affordances."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from world_sim.models import (
    ActivityType,
    AgentAffordance,
    BulletinPost,
    ChronicleEdition,
    DialogueTurn,
    PlayerAvatarState,
    RelationshipEdge,
    ScheduleMutation,
    TileCoord,
    VillageItemSpec,
    VillageQuest,
    VillagerState,
    WeatherState,
    WeatherType,
    WorldEvent,
    WorldSnapshot,
    ZoneId,
)
from world_sim.roster import active_schedule_block
from world_sim.schedule_planner import apply_same_day_schedule_mutation
from world_sim.village_map import ZONE_BY_ID

ITEM_CATALOG: tuple[VillageItemSpec, ...] = (
    VillageItemSpec(
        itemId="rosemary_sourdough",
        name="Rosemary Sourdough",
        icon="🥖",
        description="Warm crusty loaf baked fresh by Clara at Sunlit Bakery.",
        producerZone=ZoneId.BAKERY,
        preferredBy=["owen-librarian", "tariq-farmer", "nora-innkeeper"],
    ),
    VillageItemSpec(
        itemId="iron_hinges",
        name="Forged Iron Hinges",
        icon="🔩",
        description="Hand-tempered gate hinges crafted by Bram at Ember Forge.",
        producerZone=ZoneId.FORGE,
        preferredBy=["tariq-farmer", "nora-innkeeper"],
    ),
    VillageItemSpec(
        itemId="chamomile_tea",
        name="Chamomile Tea",
        icon="🍵",
        description="Calming herbal blend steeped by Mei at Dewdrop Apothecary.",
        producerZone=ZoneId.HERBAL_SHOP,
        preferredBy=["owen-librarian", "clara-baker", "bram-blacksmith"],
    ),
    VillageItemSpec(
        itemId="starlight_almanac",
        name="Starlight Almanac",
        icon="📘",
        description="Hand-annotated village weather and star guide from Owen's Library.",
        producerZone=ZoneId.LIBRARY,
        preferredBy=["mei-herbalist", "bram-blacksmith"],
    ),
    VillageItemSpec(
        itemId="wild_berries",
        name="Wild Meadow Berries",
        icon="🫐",
        description="Sun-ripened berries harvested by Tariq at Willowbrook Farm.",
        producerZone=ZoneId.FARM,
        preferredBy=["clara-baker", "mei-herbalist", "nora-innkeeper"],
    ),
    VillageItemSpec(
        itemId="hearth_stew",
        name="Lantern Hearth Stew",
        icon="🍲",
        description="Spiced evening stew simmered by Nora at Lantern Inn.",
        producerZone=ZoneId.INN,
        preferredBy=["bram-blacksmith", "tariq-farmer", "clara-baker"],
    ),
)

ITEM_BY_ID: dict[str, VillageItemSpec] = {item.item_id: item for item in ITEM_CATALOG}

OUTDOOR_ZONES: frozenset[ZoneId] = frozenset({ZoneId.PARK, ZoneId.TOWN_SQUARE, ZoneId.FARM})

WEATHER_DESCRIPTIONS: dict[WeatherType, tuple[int, str]] = {
    WeatherType.SUNNY: (23, "Warm golden sunlight drifts across Willowbrook."),
    WeatherType.BREEZY: (20, "A crisp willow breeze carries bakery aromas through the square."),
    WeatherType.RAIN: (17, "Steady silver rain patters across village rooftops; villagers seek shelter."),
    WeatherType.THUNDERSTORM: (16, "Rolling thunder and heavy rain sweep over the valley; stay indoors!"),
    WeatherType.FOG: (15, "Soft silver mist curls over Whispering Park and the farm fields."),
}


def clamp_need(value: int) -> int:
    return max(0, min(100, int(value)))


def relationship_label(affinity: int) -> str:
    if affinity <= -25:
        return "Rival"
    if affinity < 10:
        return "Stranger"
    if affinity < 35:
        return "Acquaintance"
    if affinity < 70:
        return "Friend"
    return "Close Friend"


def canonical_pair(a: str, b: str) -> tuple[str, str]:
    return (a, b) if a <= b else (b, a)


def create_initial_player_avatar() -> PlayerAvatarState:
    return PlayerAvatarState(
        position=TileCoord(x=15, y=12),
        path=[],
        currentZone=ZoneId.TOWN_SQUARE,
        facing="down",
        inventory={
            "rosemary_sourdough": 2,
            "chamomile_tea": 2,
            "wild_berries": 2,
            "hearth_stew": 1,
        },
        lastBellMinute=-1000,
    )


def seed_villager_inventories(villagers: dict[str, VillagerState]) -> None:
    starter: dict[str, dict[str, int]] = {
        "clara-baker": {"rosemary_sourdough": 4},
        "bram-blacksmith": {"iron_hinges": 3},
        "mei-herbalist": {"chamomile_tea": 4},
        "owen-librarian": {"starlight_almanac": 3},
        "tariq-farmer": {"wild_berries": 4},
        "nora-innkeeper": {"hearth_stew": 4},
    }
    for vid, items in starter.items():
        if vid in villagers and not villagers[vid].inventory:
            villagers[vid].inventory = dict(items)


def create_initial_relationships() -> list[RelationshipEdge]:
    pairs = [
        ("clara-baker", "tariq-farmer", 55, 65, "Tariq delivers fresh berries to Clara every morning."),
        ("clara-baker", "nora-innkeeper", 60, 70, "Clara and Nora trade recipes and village news."),
        ("bram-blacksmith", "owen-librarian", 48, 60, "Bram enjoys Owen's old tales at Lantern Inn."),
        ("mei-herbalist", "owen-librarian", 52, 62, "Mei and Owen study botanical journals together."),
        ("mei-herbalist", "tariq-farmer", 45, 58, "Mei trades herbal remedies for Tariq's seedlings."),
        ("bram-blacksmith", "nora-innkeeper", 42, 55, "Nora saves Bram a warm bowl of stew after forging."),
        ("player", "clara-baker", 25, 40, None),
        ("player", "nora-innkeeper", 25, 40, None),
    ]
    edges: list[RelationshipEdge] = []
    for a, b, aff, trust, gossip in pairs:
        s, t = canonical_pair(a, b)
        edges.append(
            RelationshipEdge(
                sourceId=s,
                targetId=t,
                affinity=aff,
                trust=trust,
                label=relationship_label(aff),
                interactions=1 if gossip else 0,
                lastGossip=gossip,
            )
        )
    return edges


def adjust_relationship(
    edges: list[RelationshipEdge],
    a: str,
    b: str,
    *,
    delta_affinity: int,
    delta_trust: int,
    gossip: str | None = None,
) -> RelationshipEdge:
    """Update or create the canonical undirected relationship edge between `a` and `b`."""
    if a == b:
        raise ValueError("Cannot create self-relationship edge")
    s, t = canonical_pair(a, b)
    for edge in edges:
        if edge.source_id == s and edge.target_id == t:
            edge.affinity = max(-100, min(100, edge.affinity + delta_affinity))
            edge.trust = max(0, min(100, edge.trust + delta_trust))
            edge.label = relationship_label(edge.affinity)
            edge.interactions += 1
            if gossip:
                edge.last_gossip = gossip[:200]
            return edge

    new_aff = max(-100, min(100, 15 + delta_affinity))
    new_trust = max(0, min(100, 30 + delta_trust))
    created = RelationshipEdge(
        sourceId=s,
        targetId=t,
        affinity=new_aff,
        trust=new_trust,
        label=relationship_label(new_aff),
        interactions=1,
        lastGossip=gossip[:200] if gossip else None,
    )
    edges.append(created)
    return created


def create_initial_quests(day: int = 1) -> list[VillageQuest]:
    return [
        VillageQuest(
            questId=f"quest-d{day}-berries",
            title="Fresh Berries for the Bakery",
            description="Bring Wild Meadow Berries to Clara at Sunlit Bakery for her afternoon honey tarts.",
            giverId="clara-baker",
            targetVillagerId="clara-baker",
            requiredItemId="wild_berries",
            rewardItemId="rosemary_sourdough",
            status="OPEN",
            createdDay=day,
        ),
        VillageQuest(
            questId=f"quest-d{day}-tea",
            title="Soothing Tea for the Forge",
            description="Deliver a cup of Chamomile Tea to Bram at Ember Forge to ease his long shift.",
            giverId="mei-herbalist",
            targetVillagerId="bram-blacksmith",
            requiredItemId="chamomile_tea",
            rewardItemId="iron_hinges",
            status="OPEN",
            createdDay=day,
        ),
        VillageQuest(
            questId=f"quest-d{day}-loaf",
            title="Chronicle Companion Loaf",
            description="Share Rosemary Sourdough with Owen at Starlight Library while he archives village lore.",
            giverId="owen-librarian",
            targetVillagerId="owen-librarian",
            requiredItemId="rosemary_sourdough",
            rewardItemId="starlight_almanac",
            status="OPEN",
            createdDay=day,
        ),
    ]


def create_initial_bulletin() -> list[BulletinPost]:
    return [
        BulletinPost(
            postId="post-welcome-1",
            author="Nora (Innkeeper)",
            title="Evening Stew & Lantern Gathering",
            body="Welcome to Willowbrook! Stop by Lantern Inn after dusk for hot stew and neighborhood stories.",
            zoneId=ZoneId.TOWN_SQUARE,
            day=1,
            gameMinute=360,
            readBy=["nora-innkeeper"],
        )
    ]


def tick_villager_needs(villager: VillagerState, minutes_delta: int) -> None:
    """Deterministically update villager needs based on activity while strictly clamping to [0, 100]."""
    if minutes_delta <= 0:
        return
    step = max(1, minutes_delta)
    n = villager.needs
    if villager.activity == ActivityType.SLEEPING:
        n.energy = clamp_need(n.energy + step * 2)
        n.hunger = clamp_need(n.hunger - max(1, step // 3))
    elif villager.activity == ActivityType.EATING:
        n.hunger = clamp_need(n.hunger + step * 3)
        n.energy = clamp_need(n.energy + max(1, step // 2))
    elif villager.activity == ActivityType.SOCIALIZING:
        n.social = clamp_need(n.social + step * 2)
        n.inspiration = clamp_need(n.inspiration + max(1, step // 2))
        n.energy = clamp_need(n.energy - max(1, step // 3))
    elif villager.activity == ActivityType.REFLECTING:
        n.inspiration = clamp_need(n.inspiration + step * 2)
        n.energy = clamp_need(n.energy + max(1, step // 4))
    elif villager.activity == ActivityType.WORKING:
        n.energy = clamp_need(n.energy - max(1, step // 2))
        n.hunger = clamp_need(n.hunger - max(1, step // 2))
        n.social = clamp_need(n.social - max(1, step // 3))
    else:
        n.energy = clamp_need(n.energy - max(1, step // 4))
        n.hunger = clamp_need(n.hunger - max(1, step // 3))


def maybe_apply_need_detour(villager: VillagerState, cur_min: int) -> tuple[bool, str | None]:
    """Trigger organic hunger/fatigue detours if a villager's needs dip critically low."""
    if villager.activity == ActivityType.SLEEPING or cur_min >= 1380:
        return False, None
    current_block = active_schedule_block(villager, cur_min)
    if current_block.is_adapted:
        return False, None

    if villager.needs.hunger <= 20 and current_block.activity != ActivityType.EATING:
        target_zone = ZoneId.BAKERY if cur_min < 960 else ZoneId.INN
        mutation = ScheduleMutation(
            startMinute=cur_min,
            endMinute=min(1440, cur_min + 45),
            zoneId=target_zone,
            activity=ActivityType.EATING,
            description=f"Stopping by {ZONE_BY_ID[target_zone].name} for a quick bite",
            reason="Low hunger — grabbing warm food",
        )
        updated, applied = apply_same_day_schedule_mutation(villager.schedule, mutation, cur_min)
        if applied:
            villager.schedule = updated
            villager.path = []
            return True, mutation.reason

    if villager.needs.energy <= 15:
        mutation = ScheduleMutation(
            startMinute=cur_min,
            endMinute=min(1440, cur_min + 60),
            zoneId=villager.home_zone,
            activity=ActivityType.SLEEPING,
            description=f"Taking a restorative nap at {ZONE_BY_ID[villager.home_zone].name}",
            reason="Low energy — resting briefly",
        )
        updated, applied = apply_same_day_schedule_mutation(villager.schedule, mutation, cur_min)
        if applied:
            villager.schedule = updated
            villager.path = []
            return True, mutation.reason

    return False, None


def compute_weather_transition(day: int, game_minute: int) -> WeatherState:
    """Deterministic cycling weather state across days and time-of-day windows."""
    cycle: tuple[WeatherType, ...] = (
        WeatherType.SUNNY,
        WeatherType.BREEZY,
        WeatherType.RAIN,
        WeatherType.SUNNY,
        WeatherType.FOG,
        WeatherType.THUNDERSTORM,
    )
    slot = ((day - 1) * 3 + (game_minute // 360)) % len(cycle)
    condition = cycle[slot]
    temp, desc = WEATHER_DESCRIPTIONS[condition]
    return WeatherState(
        condition=condition,
        temperatureC=temp,
        description=desc,
        changedAtMinute=game_minute,
        nextChangeMinute=min(1440, ((game_minute // 360) + 1) * 360),
    )


def apply_weather_shelter(villager: VillagerState, weather: WeatherState, cur_min: int) -> bool:
    """Reroute awake villagers sheltering indoors during RAIN or THUNDERSTORM."""
    if weather.condition not in (WeatherType.RAIN, WeatherType.THUNDERSTORM):
        return False
    block = active_schedule_block(villager, cur_min)
    if block.activity == ActivityType.SLEEPING or block.zone_id not in OUTDOOR_ZONES:
        return False
    if cur_min >= 1410:
        return False
    shelter_zone = ZoneId.INN if villager.home_zone in OUTDOOR_ZONES else villager.home_zone
    if block.zone_id == ZoneId.PARK and villager.id in ("mei-herbalist", "owen-librarian"):
        shelter_zone = ZoneId.LIBRARY
    mutation = ScheduleMutation(
        startMinute=cur_min,
        endMinute=min(1440, max(cur_min + 30, block.end_minute)),
        zoneId=shelter_zone,
        activity=ActivityType.SOCIALIZING if shelter_zone == ZoneId.INN else ActivityType.REFLECTING,
        description=f"Taking shelter from the {weather.condition.lower()} inside {ZONE_BY_ID[shelter_zone].name}",
        reason=f"Sheltering indoors from {weather.condition.lower()}",
    )
    updated, applied = apply_same_day_schedule_mutation(villager.schedule, mutation, cur_min)
    if applied:
        villager.schedule = updated
        villager.path = []
    return applied


def create_scheduled_festival_event(day: int) -> WorldEvent | None:
    """Return a scheduled recurring village festival for Day 2+ evenings."""
    if day % 2 == 0:
        return WorldEvent(
            eventId=f"evt-lantern-day-{day}",
            title="Willowbrook Lantern Festival",
            description="Villagers gather in Town Square at dusk with warm lanterns, pastries, and stories.",
            kind="FESTIVAL",
            zoneId=ZoneId.TOWN_SQUARE,
            day=day,
            startMinute=1080,
            endMinute=1260,
            createdBy="village-calendar",
            active=True,
        )
    if day >= 3 and day % 3 == 0:
        return WorldEvent(
            eventId=f"evt-market-day-{day}",
            title="Morning Harvest Market",
            description="Fresh produce, sourdough loaves, ironwork, and herbal teas fill Town Square.",
            kind="MERCHANT",
            zoneId=ZoneId.TOWN_SQUARE,
            day=day,
            startMinute=540,
            endMinute=720,
            createdBy="village-calendar",
            active=True,
        )
    return None


def build_chronicle_edition(
    *,
    day: int,
    weather: WeatherState,
    recent_dialogue: list[DialogueTurn],
    active_events: list[WorldEvent],
    relationships: list[RelationshipEdge],
    bulletin_board: list[BulletinPost],
) -> ChronicleEdition:
    """Synthesize the deterministic morning edition of The Willowbrook Chronicle."""
    highlights: list[str] = []
    if active_events:
        top_evt = active_events[-1]
        highlights.append(f"Village Event: {top_evt.title} at {ZONE_BY_ID[top_evt.zone_id].name}.")
    if recent_dialogue:
        sample = recent_dialogue[-1]
        highlights.append(f"Overheard: {sample.speaker_name} said \"{sample.text[:90]}\"")
    if bulletin_board:
        latest_post = bulletin_board[-1]
        highlights.append(f"Bulletin Notice: \"{latest_post.title}\" posted by {latest_post.author}.")
    strongest = sorted(relationships, key=lambda e: e.affinity, reverse=True)
    if strongest:
        top_rel = strongest[0]
        highlights.append(
            f"Warmest Bond: {top_rel.source_id} & {top_rel.target_id} ({top_rel.label}, affinity {top_rel.affinity})."
        )
    if not highlights:
        highlights.append("A peaceful day unfolded across Willowbrook's eight quarters.")

    headline = (
        f"Day {day} Edition: {active_events[-1].title} Lights Up Willowbrook"
        if active_events
        else f"Day {day} Edition: Fresh Bread, Quiet Paths & Village Chatter"
    )
    summary = (
        f"Yesterday brought {weather.condition.lower()} skies ({weather.temperature_c}C), "
        f"{len(recent_dialogue)} recorded exchanges, and {len(bulletin_board)} active town notices."
    )
    return ChronicleEdition(
        day=day,
        headline=headline[:120],
        summary=summary[:500],
        highlights=highlights[:6],
        weatherSummary=f"{weather.condition.title()} ({weather.temperature_c}C)",
        createdAt=datetime.now(tz=UTC).isoformat(),
    )


def build_agent_affordances(snapshot: WorldSnapshot, nearby_villager_ids: list[str]) -> list[AgentAffordance]:
    """Generate the complete list of legal actions an external AI agent can invoke right now."""
    first_villager = nearby_villager_ids[0] if nearby_villager_ids else (
        snapshot.villagers[0].id if snapshot.villagers else "clara-baker"
    )
    available_item = next(
        (item_id for item_id, qty in snapshot.player_avatar.inventory.items() if qty > 0),
        "rosemary_sourdough",
    )
    open_quest = next((q for q in snapshot.quests if q.status == "OPEN"), None)
    active_quest = next((q for q in snapshot.quests if q.status == "ACTIVE"), None)

    affordances: list[AgentAffordance] = [
        AgentAffordance(
            action="observe",
            method="GET",
            endpoint="/api/v1/agent/observation",
            description="Fetch complete world state, avatar, weather, relationships, quests, bulletin, chronicle, and legal actions.",
        ),
        AgentAffordance(
            action="stream",
            method="GET",
            endpoint="/api/v1/agent/stream",
            description="Subscribe to real-time Server-Sent Events (SSE) mirroring all WebSocket ticks and dialogue.",
        ),
        AgentAffordance(
            action="move",
            method="POST",
            endpoint="/api/v1/player/move",
            description="Walk the playable visitor avatar to a zone, (x, y) tile, or 1-tile direction.",
            examplePayload={"zoneId": "bakery"},
        ),
        AgentAffordance(
            action="chat",
            method="POST",
            endpoint=f"/api/v1/villagers/{first_villager}/chat",
            description="Speak naturally with any villager; may shift mood and adapt their same-day schedule.",
            examplePayload={"message": "Hello! Want to meet at Lantern Inn around 18:00?"},
        ),
        AgentAffordance(
            action="gift",
            method="POST",
            endpoint=f"/api/v1/villagers/{first_villager}/gift",
            description="Give an item from your inventory to a villager to boost affinity and trust.",
            examplePayload={"itemId": available_item, "note": "Thought you would enjoy this!"},
        ),
        AgentAffordance(
            action="ring_bell",
            method="POST",
            endpoint="/api/v1/player/ring-bell",
            description="Ring the Town Square bell to gather nearby awake villagers.",
            examplePayload={},
        ),
        AgentAffordance(
            action="post_bulletin",
            method="POST",
            endpoint="/api/v1/world/bulletin",
            description="Pin a SAIF-guarded notice to the Village Bulletin Board for villagers to read and discuss.",
            examplePayload={"title": "Pie Contest", "body": "Bring your best pie to Town Square at 16:00!"},
        ),
        AgentAffordance(
            action="inject_event",
            method="POST",
            endpoint="/api/v1/world/events",
            description="Director control: inject a live world event (festival, merchant, rumor, storm) and watch villagers react.",
            examplePayload={
                "title": "Traveling Spice Merchant",
                "description": "A cheerful spice trader sets up a stall in Town Square!",
                "kind": "MERCHANT",
                "zoneId": "town_square",
                "durationMinutes": 90,
            },
        ),
        AgentAffordance(
            action="set_weather",
            method="POST",
            endpoint="/api/v1/world/weather",
            description="Change Willowbrook weather (SUNNY, BREEZY, RAIN, THUNDERSTORM, FOG) and trigger shelter rerouting.",
            examplePayload={"condition": "RAIN"},
        ),
        AgentAffordance(
            action="control",
            method="POST",
            endpoint="/api/v1/world/control",
            description="Change simulation clock speed (0=pause, 1, 2, 4).",
            examplePayload={"speed": 2},
        ),
        AgentAffordance(
            action="submit_feedback",
            method="POST",
            endpoint="/api/v1/agent/feedback",
            description="File a structured BUG_REPORT or FEATURE_SUGGESTION discovered while playing live.",
            examplePayload={
                "kind": "FEATURE_SUGGESTION",
                "severity": "MEDIUM",
                "title": "Add seasonal crops on Tariq's farm",
                "description": "Allow farm tiles to visually cycle through planted, growing, and harvestable stages.",
            },
        ),
        AgentAffordance(
            action="unified_act",
            method="POST",
            endpoint="/api/v1/agent/act",
            description="Single unified action dispatcher accepting any action name + params JSON.",
            examplePayload={"action": "move", "params": {"zoneId": "town_square"}},
        ),
    ]
    if open_quest is not None:
        affordances.append(
            AgentAffordance(
                action="accept_quest",
                method="POST",
                endpoint=f"/api/v1/world/quests/{open_quest.quest_id}/accept",
                description=f"Accept open village quest: {open_quest.title}",
                examplePayload={},
            )
        )
    if active_quest is not None:
        affordances.append(
            AgentAffordance(
                action="complete_quest",
                method="POST",
                endpoint=f"/api/v1/world/quests/{active_quest.quest_id}/complete",
                description=f"Complete active quest: {active_quest.title} (requires {active_quest.required_item_id})",
                examplePayload={},
            )
        )
    return affordances


def new_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:10]}"
