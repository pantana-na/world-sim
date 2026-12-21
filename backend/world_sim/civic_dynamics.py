"""v2.4 Civic Dynamics Engine: Dynamic Reset Scenarios, Holistic Emotions, Behavior Detours,
Conflict<->Relationship Coupling, OPEN_CONFLICT Crises, Trade Boycotts/Discounts & Democratic Town Votes."""

from __future__ import annotations

import secrets
import uuid
from typing import Any, Literal

from world_sim.living_world import (
    ITEM_BY_ID,
    adjust_relationship,
    canonical_pair,
    clamp_need,
    friendly_entity_name,
)
from world_sim.models import (
    ActivityType,
    BulletinPost,
    MarketState,
    RelationshipEdge,
    ScheduleMutation,
    VillageConflict,
    VillagerState,
    VillagerWant,
    WorldEvent,
    ZoneId,
)
from world_sim.roster import active_schedule_block
from world_sim.schedule_planner import apply_same_day_schedule_mutation
from world_sim.village_map import ZONE_BY_ID

HOSTILE_AFFINITY_THRESHOLD = -35
RIVAL_AFFINITY_THRESHOLD = -10
CLOSE_FRIEND_DISCOUNT_THRESHOLD = 70
OPEN_CONFLICT_TENSION_THRESHOLD = 90

NEGATIVE_MOODS: frozenset[str] = frozenset(
    {"hungry", "exhausted", "stressed", "frustrated", "anxious", "bitter", "angry", "defiant", "tense", "guarded", "lonely", "resentful"}
)


def _uid(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8]}"


def _find_edge(relationships: list[RelationshipEdge], a: str, b: str) -> RelationshipEdge | None:
    if a == b:
        return None
    s, t = canonical_pair(a, b)
    for edge in relationships:
        if edge.source_id == s and edge.target_id == t:
            return edge
    return None


def _affinity_between(relationships: list[RelationshipEdge], a: str, b: str) -> int:
    edge = _find_edge(relationships, a, b)
    return edge.affinity if edge is not None else 15


# =============================================================================
# 1. Dynamic Per-Reset MAJOR Conflicts & Villager CORE Objectives
# =============================================================================

_DYNAMIC_SCENARIO_ARCS: tuple[dict[str, Any], ...] = (
    {
        "arcId": "arc-watermill-and-tolls",
        "conflicts": [
            {
                "title": "Willow Creek Mill & Market Stall Toll",
                "description": (
                    "Clara and Bram propose a small stall toll to repair the creek bridge and attract traders, "
                    "while Tariq and Nora argue tolls will eat into farm and inn margins."
                ),
                "category": "PRICING",
                "sideALabel": "Fund Bridge via Stall Tolls",
                "sideBLabel": "Keep Square Toll-Free",
                "sideAIds": ["clara-baker", "bram-blacksmith"],
                "sideBIds": ["tariq-farmer", "nora-innkeeper"],
                "tension": 46,
            },
            {
                "title": "Whispering Park Timber & Charcoal Quota",
                "description": (
                    "Bram wants deadfall charcoal harvesting near the park edge for his forge, "
                    "clashing with Mei and Owen over protecting ancient willow groves and drying herbs."
                ),
                "category": "ZONING",
                "sideALabel": "Permit Managed Charcoal Cuts",
                "sideBLabel": "Full Grove Sanctuary",
                "sideAIds": ["bram-blacksmith"],
                "sideBIds": ["mei-herbalist", "owen-librarian"],
                "tension": 52,
            },
            {
                "title": "Evening Bread & Stew Supper Rivalry",
                "description": (
                    "Nora objects to Sunlit Bakery selling warm savory loaves after dusk, claiming Clara is "
                    "siphoning Lantern Inn dinner regulars."
                ),
                "category": "RESOURCE",
                "sideALabel": "Open Dusk Bakery Hours",
                "sideBLabel": "Protect Inn Supper Trade",
                "sideAIds": ["clara-baker"],
                "sideBIds": ["nora-innkeeper"],
                "tension": 44,
            },
        ],
        "coreInterests": {
            "clara-baker": ["Expand dusk sourdough & tart traffic across Town Square", "Fund the Willow Creek bridge repair for traveling buyers"],
            "bram-blacksmith": ["Secure steady charcoal fuel and fair hardware margins", "Modernize Ember Forge bellows without council interference"],
            "mei-herbalist": ["Defend Whispering Park willow groves from logging and smoke", "Grow Dewdrop Apothecary reserves for seasonal remedies"],
            "owen-librarian": ["Preserve quiet sanctuary heritage and verify village records", "Publish a new illustrated Willowbrook Almanac edition"],
            "tariq-farmer": ["Keep Town Square toll-free so harvest profits stay with growers", "Upgrade farm fences with sturdy ironwork at honest prices"],
            "nora-innkeeper": ["Protect Lantern Inn's evening hearth stew trade", "Keep Town Square free of merchant tolls that squeeze small kitchens"],
        },
        "coreWants": {
            "clara-baker": ("Save 140g to fund a brick dusk-oven", "WEALTH", 140, None),
            "bram-blacksmith": ("Save 160g for high-efficiency forge bellows", "WEALTH", 160, None),
            "mei-herbalist": ("Keep Whispering Park sanctuary free of charcoal cuts", "PEACE", None, None),
            "owen-librarian": ("Save 130g to print the illustrated Willowbrook Almanac", "WEALTH", 130, None),
            "tariq-farmer": ("Save 135g from toll-free berry harvests", "WEALTH", 135, None),
            "nora-innkeeper": ("Save 150g through bustling Lantern Inn supper nights", "WEALTH", 150, None),
        },
    },
    {
        "arcId": "arc-guild-charter-and-curfew",
        "conflicts": [
            {
                "title": "Willowbrook Artisan Guild Charter & Price Floors",
                "description": (
                    "Bram and Mei push for a village guild charter enforcing minimum craft quality & price floors, "
                    "while Tariq and Clara fear rigid rules will stifle nimble daily trading."
                ),
                "category": "PRICING",
                "sideALabel": "Enforce Craft Price Floors",
                "sideBLabel": "Free Market Bargaining",
                "sideAIds": ["bram-blacksmith", "mei-herbalist"],
                "sideBIds": ["tariq-farmer", "clara-baker"],
                "tension": 50,
            },
            {
                "title": "Lantern Inn Midnight Curfew vs. Quiet Study Hours",
                "description": (
                    "Owen demands a strict 21:00 acoustic curfew around the square and library, "
                    "while Nora and Bram defend late-night hearth fellowship after long shifts."
                ),
                "category": "ZONING",
                "sideALabel": "21:00 Quiet Curfew",
                "sideBLabel": "Late Hearth Hospitality",
                "sideAIds": ["owen-librarian"],
                "sideBIds": ["nora-innkeeper", "bram-blacksmith"],
                "tension": 48,
            },
            {
                "title": "Starlight Almanac Weather & Harvest Forecast Dispute",
                "description": (
                    "Tariq blames Owen's almanac weather charts for a misjudged early harvest, "
                    "splitting neighbors over trusting archival lore versus hands-on farm intuition."
                ),
                "category": "RUMOR",
                "sideALabel": "Trust Archival Lore",
                "sideBLabel": "Trust Field Experience",
                "sideAIds": ["owen-librarian", "mei-herbalist"],
                "sideBIds": ["tariq-farmer"],
                "tension": 45,
            },
        ],
        "coreInterests": {
            "clara-baker": ["Keep flexible bakery pricing to move fresh loaves fast", "Stock ripe Wild Meadow Berries every morning"],
            "bram-blacksmith": ["Establish a craft guild charter defending ironwork value", "Enjoy lively late-night stew & conversation at Lantern Inn"],
            "mei-herbalist": ["Uphold herbalist quality standards through the craft guild", "Back Owen's verified archives against careless gossip"],
            "owen-librarian": ["Enforce 21:00 quiet study hours near Starlight Library", "Defend the accuracy and reputation of Starlight Almanacs"],
            "tariq-farmer": ["Resist rigid guild price floors that slow farm sales", "Earn fair recognition for practical farming wisdom"],
            "nora-innkeeper": ["Keep Lantern Inn open late for weary artisans", "Stock steady pantry supplies of berries and bread"],
        },
        "coreWants": {
            "clara-baker": ("Save 135g to expand Sunlit Bakery display stalls", "WEALTH", 135, None),
            "bram-blacksmith": ("Save 155g to establish the Artisans Guild Hall", "WEALTH", 155, None),
            "mei-herbalist": ("Save 125g for glass apothecary distillation jars", "WEALTH", 125, None),
            "owen-librarian": ("Preserve 21:00 quiet heritage & library reputation", "PEACE", None, None),
            "tariq-farmer": ("Save 130g for new berry trellises & irrigation", "WEALTH", 130, None),
            "nora-innkeeper": ("Save 145g to refurbish Lantern Inn's evening hearth", "WEALTH", 145, None),
        },
    },
    {
        "arcId": "arc-autumn-stockpile-and-licensing",
        "conflicts": [
            {
                "title": "Winter Pantry Stockpile & Berry Rationing",
                "description": (
                    "Nora and Owen urge setting aside communal winter reserves of berries and bread, "
                    "while Clara and Tariq want unrestricted seasonal sales to maximize coin earnings."
                ),
                "category": "RESOURCE",
                "sideALabel": "Communal Reserve Quota",
                "sideBLabel": "Unrestricted Seasonal Sales",
                "sideAIds": ["nora-innkeeper", "owen-librarian"],
                "sideBIds": ["clara-baker", "tariq-farmer"],
                "tension": 49,
            },
            {
                "title": "Apothecary Tea Blends vs. Inn Spiced Brews",
                "description": (
                    "Mei accuses Lantern Inn of copying her calming chamomile blends with cheaper herbs, "
                    "while Nora insists hearth hospitality belongs to everyone."
                ),
                "category": "PRICING",
                "sideALabel": "Exclusive Herbal Craft",
                "sideBLabel": "Open Inn Recipes",
                "sideAIds": ["mei-herbalist"],
                "sideBIds": ["nora-innkeeper"],
                "tension": 47,
            },
            {
                "title": "Town Square Forge Carts & Cobblestone Wear",
                "description": (
                    "Owen and Clara complain Bram's heavy iron carts are cracking Town Square cobblestones "
                    "right outside the bakery and library steps."
                ),
                "category": "ZONING",
                "sideALabel": "Reroute Heavy Forge Carts",
                "sideBLabel": "Direct Square Delivery Access",
                "sideAIds": ["owen-librarian", "clara-baker"],
                "sideBIds": ["bram-blacksmith"],
                "tension": 46,
            },
        ],
        "coreInterests": {
            "clara-baker": ["Maximize seasonal pastry & sourdough sales without quotas", "Keep Town Square cobblestones clean and welcoming"],
            "bram-blacksmith": ["Maintain direct square cart access for heavy iron deliveries", "Grow Ember Forge savings for stronger steel tempering"],
            "mei-herbalist": ["Protect authentic apothecary tea craft from knockoffs", "Keep Whispering Park serene for botanical harvests"],
            "owen-librarian": ["Build a sensible communal winter food reserve", "Protect historic square flagstones near the library"],
            "tariq-farmer": ["Sell fresh berry harvests freely at peak market demand", "Upgrade farm gates without paying inflated forge rates"],
            "nora-innkeeper": ["Guarantee winter pantry security for Lantern Inn", "Serve comforting teas and stews freely to every guest"],
        },
        "coreWants": {
            "clara-baker": ("Save 140g during unrestricted seasonal sales", "WEALTH", 140, None),
            "bram-blacksmith": ("Save 150g for tempered steel anvil upgrades", "WEALTH", 150, None),
            "mei-herbalist": ("Save 125g to certify Dewdrop Apothecary blends", "WEALTH", 125, None),
            "owen-librarian": ("Preserve square heritage and winter village security", "PEACE", None, None),
            "tariq-farmer": ("Save 135g from peak-season berry harvests", "WEALTH", 135, None),
            "nora-innkeeper": ("Keep Lantern Inn stocked with hearty winter provisions", "SUPPLY", None, "wild_berries"),
        },
    },
)


def generate_dynamic_scenario_fallback(
    villagers: dict[str, VillagerState],
    *,
    previous_titles: set[str] | None = None,
    day: int = 1,
    seed: int | None = None,
) -> tuple[list[VillageConflict], str]:
    """Select a fresh randomized multi-conflict scenario arc + villager CORE objectives on reset."""
    prev = {t.lower() for t in (previous_titles or set())}
    candidates = [
        arc
        for arc in _DYNAMIC_SCENARIO_ARCS
        if not any(c["title"].lower() in prev for c in arc["conflicts"])
    ]
    pool = candidates or list(_DYNAMIC_SCENARIO_ARCS)
    chosen = pool[seed % len(pool)] if seed is not None else secrets.choice(pool)

    valid_ids = set(villagers.keys())
    conflicts: list[VillageConflict] = []
    for idx, cdef in enumerate(chosen["conflicts"]):
        conflicts.append(
            VillageConflict(
                conflictId=_uid(f"conflict-dyn-{idx + 1}"),
                scope="MAJOR",
                title=cdef["title"],
                description=cdef["description"],
                category=cdef["category"],
                sideALabel=cdef["sideALabel"],
                sideBLabel=cdef["sideBLabel"],
                sideAIds=[vid for vid in cdef["sideAIds"] if vid in valid_ids],
                sideBIds=[vid for vid in cdef["sideBIds"] if vid in valid_ids],
                tension=int(cdef["tension"]),
                status="ACTIVE",
                createdDay=day,
            )
        )

    for vid, v in villagers.items():
        interests = chosen["coreInterests"].get(vid)
        if interests:
            v.core_interests = list(interests)[:2]
        wdef = chosen["coreWants"].get(vid)
        secondary_item = {
            "clara-baker": ("Keep fresh Wild Meadow Berries stocked for tarts", "wild_berries"),
            "bram-blacksmith": ("Keep Ember Forge stocked with Forged Iron Hinges", "iron_hinges"),
            "mei-herbalist": ("Keep Dewdrop Apothecary stocked with Chamomile Tea", "chamomile_tea"),
            "owen-librarian": ("Keep Starlight Library shelves stocked with Almanacs", "starlight_almanac"),
            "tariq-farmer": ("Acquire sturdy Forged Iron Hinges for farm gates", "iron_hinges"),
            "nora-innkeeper": ("Keep Inn pantry stocked with Wild Meadow Berries", "wild_berries"),
        }.get(vid)
        new_wants: list[VillagerWant] = []
        if wdef:
            title, cat, t_gold, t_item = wdef
            new_wants.append(
                VillagerWant(
                    wantId=_uid(f"want-core-{vid[:4]}"),
                    tier="CORE",
                    title=title,
                    category=cat,
                    targetGold=t_gold,
                    targetItemId=t_item,
                    priority=4,
                    satisfaction=60,
                    createdDay=day,
                )
            )
        if secondary_item:
            sec_title, sec_item = secondary_item
            new_wants.append(
                VillagerWant(
                    wantId=_uid(f"want-sup-{vid[:4]}"),
                    tier="CORE",
                    title=sec_title,
                    category="SUPPLY",
                    targetItemId=sec_item,
                    priority=3,
                    satisfaction=55,
                    createdDay=day,
                )
            )
        if new_wants:
            v.wants = new_wants
    return conflicts, str(chosen["arcId"])


def apply_llm_generated_scenario(
    villagers: dict[str, VillagerState],
    raw_data: dict[str, Any],
    *,
    day: int = 1,
) -> list[VillageConflict] | None:
    """Validate & apply a Gemini 4 dynamically generated reset scenario; returns None if malformed."""
    raw_conflicts = raw_data.get("conflicts")
    if not isinstance(raw_conflicts, list) or len(raw_conflicts) < 3:
        return None
    valid_ids = set(villagers.keys())
    valid_cats = {"RESOURCE", "ZONING", "PRICING", "RUMOR"}
    parsed_conflicts: list[VillageConflict] = []
    for idx, item in enumerate(raw_conflicts[:3]):
        if not isinstance(item, dict):
            return None
        title = str(item.get("title", "")).strip()[:100]
        desc = str(item.get("description", "")).strip()[:240]
        cat = str(item.get("category", "RESOURCE")).strip().upper()
        if cat not in valid_cats:
            cat = "RESOURCE"
        sa_label = str(item.get("sideALabel", "Side A")).strip()[:64]
        sb_label = str(item.get("sideBLabel", "Side B")).strip()[:64]
        sa_ids = [str(x) for x in item.get("sideAIds", []) if str(x) in valid_ids][:3]
        sb_ids = [str(x) for x in item.get("sideBIds", []) if str(x) in valid_ids and str(x) not in sa_ids][:3]
        if not title or not desc or not sa_ids or not sb_ids:
            return None
        parsed_conflicts.append(
            VillageConflict(
                conflictId=_uid(f"conflict-gen-{idx + 1}"),
                scope="MAJOR",
                title=title,
                description=desc,
                category=cat,  # type: ignore[arg-type]
                sideALabel=sa_label,
                sideBLabel=sb_label,
                sideAIds=sa_ids,
                sideBIds=sb_ids,
                tension=max(35, min(60, int(item.get("tension", 48)))),
                status="ACTIVE",
                createdDay=day,
            )
        )

    raw_villagers = raw_data.get("villagerGoals")
    if isinstance(raw_villagers, dict):
        valid_want_cats = {"WEALTH", "CRAFT", "SOCIAL", "PEACE", "SUPPLY"}
        for vid, v in villagers.items():
            entry = raw_villagers.get(vid)
            if not isinstance(entry, dict):
                continue
            interests = [str(x).strip()[:140] for x in entry.get("coreInterests", []) if str(x).strip()][:2]
            if interests:
                v.core_interests = interests
            want_title = str(entry.get("coreGoalTitle", "")).strip()[:120]
            want_cat = str(entry.get("coreGoalCategory", "WEALTH")).strip().upper()
            if want_cat not in valid_want_cats:
                want_cat = "WEALTH"
            target_gold = entry.get("targetGold")
            t_gold_int = max(110, min(200, int(target_gold))) if isinstance(target_gold, (int, float)) else (135 if want_cat == "WEALTH" else None)
            target_item = str(entry.get("targetItemId", "")).strip()
            t_item_valid = target_item if target_item in ITEM_BY_ID else None
            if want_title:
                v.wants = [
                    VillagerWant(
                        wantId=_uid(f"want-gen-{vid[:4]}"),
                        tier="CORE",
                        title=want_title,
                        category=want_cat,  # type: ignore[arg-type]
                        targetGold=t_gold_int,
                        targetItemId=t_item_valid,
                        priority=4,
                        satisfaction=60,
                        createdDay=day,
                    ),
                    *[w for w in v.wants if w.tier == "CORE"][1:2],
                ]
    return parsed_conflicts


# =============================================================================
# 2. Holistic Emotion State Engine (No Always-Happy Villagers!)
# =============================================================================

def compute_holistic_emotion(
    *,
    villager: VillagerState,
    conflicts: list[VillageConflict],
    relationships: list[RelationshipEdge],
    nearby_villager_ids: list[str] | None = None,
    recent_event_valence: int = 0,
    llm_mood_hint: str | None = None,
) -> tuple[str, int, list[str]]:
    """Derive villager mood, valence (-100..+100), and drivers from needs, objectives, conflicts & memory momentum."""
    drivers: list[str] = []
    # Gentle decay of prior emotional momentum (preserves lingering anger/hurt/pride across ticks!)
    score = int(round(villager.emotion_valence * 0.65)) + int(recent_event_valence)

    # 1. Physiological needs
    n = villager.needs
    if n.hunger <= 20:
        score -= 28
        drivers.append(f"Hungry ({n.hunger}/100)")
    elif n.hunger >= 75:
        score += 6
    if n.energy <= 20:
        score -= 24
        drivers.append(f"Exhausted ({n.energy}/100)")
    elif n.energy >= 80:
        score += 5
    if n.social <= 25:
        score -= 16
        drivers.append("Feeling isolated")

    # 2. Objective progress & frustration
    frustrated_wants = [w for w in villager.wants if w.status == "FRUSTRATED"]
    if frustrated_wants:
        score -= 16 * min(2, len(frustrated_wants))
        drivers.append(f"Frustrated: {frustrated_wants[0].title[:38]}")
    elif villager.wants:
        avg_sat = sum(w.satisfaction for w in villager.wants) / len(villager.wants)
        if avg_sat >= 80:
            score += 18
            drivers.append("Objectives thriving")

    # 3. Conflict pressure & OPEN_CONFLICT crises
    worst_conflict: VillageConflict | None = None
    for c in conflicts:
        if c.status not in ("ACTIVE", "ESCALATING"):
            continue
        if villager.id in c.side_a_ids or villager.id in c.side_b_ids:
            if worst_conflict is None or c.tension > worst_conflict.tension:
                worst_conflict = c
    if worst_conflict is not None:
        if worst_conflict.tension >= OPEN_CONFLICT_TENSION_THRESHOLD:
            score -= 30
            drivers.append(f"OPEN CONFLICT: {worst_conflict.title[:30]}")
        elif worst_conflict.tension >= 75:
            score -= 18
            drivers.append(f"Escalating feud: {worst_conflict.title[:30]}")
        elif worst_conflict.tension >= 55:
            score -= 8

    # 4. Nearby Rival / Hostile or Close Friend presence
    nearby = nearby_villager_ids or []
    near_hostile = False
    near_rival = False
    near_close_friend = False
    for other_id in nearby:
        if other_id == villager.id:
            continue
        aff = _affinity_between(relationships, villager.id, other_id)
        if aff <= HOSTILE_AFFINITY_THRESHOLD:
            near_hostile = True
            score -= 25
            drivers.append(f"Hostile enemy nearby ({friendly_entity_name(other_id)})")
        elif aff <= RIVAL_AFFINITY_THRESHOLD:
            near_rival = True
            score -= 14
            drivers.append(f"Rival nearby ({friendly_entity_name(other_id)})")
        elif aff >= CLOSE_FRIEND_DISCOUNT_THRESHOLD:
            near_close_friend = True
            score += 10

    valence = max(-100, min(100, score))

    # Map valence + dominant driver into grounded, non-monotonous emotional state
    if n.hunger <= 18:
        mood = "hungry"
    elif n.energy <= 18 and villager.activity != ActivityType.SLEEPING:
        mood = "exhausted"
    elif near_hostile or (worst_conflict and worst_conflict.tension >= OPEN_CONFLICT_TENSION_THRESHOLD and valence <= -30):
        mood = "angry" if valence <= -50 else "defiant"
    elif valence <= -45:
        mood = "bitter"
    elif valence <= -25:
        mood = "frustrated" if (frustrated_wants or worst_conflict) else "stressed"
    elif valence <= -10:
        mood = "guarded" if (near_rival or worst_conflict) else "tense"
    elif valence >= 55:
        mood = "proud" if any("thriving" in d or "won" in d.lower() for d in drivers) else "delighted"
    elif valence >= 30:
        mood = "warm" if near_close_friend else "hopeful"
    elif valence >= 10:
        mood = "content"
    else:
        mood = "thoughtful"

    # Respect an LLM mood hint ONLY when physiologically stable & aligned with holistic valence
    if llm_mood_hint and n.hunger > 18 and n.energy > 18:
        clean_hint = llm_mood_hint.strip().lower()[:32]
        hint_is_negative = clean_hint in NEGATIVE_MOODS or clean_hint in {"annoyed", "skeptical", "concerned", "wary", "tired"}
        if (valence <= -10 and hint_is_negative) or (valence >= 10 and not hint_is_negative):
            mood = clean_hint

    villager.emotion_valence = valence
    villager.mood = mood
    villager.emotion_drivers = drivers[:4]
    return mood, valence, drivers[:4]


# =============================================================================
# 3. Emotion-, Objective-, and Relationship-Driven Behavior Detours
# =============================================================================

def compute_emotion_objective_behavior_detour(
    *,
    villager: VillagerState,
    conflicts: list[VillageConflict],
    relationships: list[RelationshipEdge],
    same_zone_villagers: list[VillagerState],
    cur_min: int,
) -> tuple[bool, str | None]:
    """Shape real schedule/zone choices from emotions, frustrated objectives, and nearby Rivals/Hostiles."""
    if villager.activity == ActivityType.SLEEPING or cur_min >= 1365 or cur_min < 360:
        return False, None
    current_block = active_schedule_block(villager, cur_min)
    if current_block.is_adapted:
        return False, None

    # 1. Hostile / Rival avoidance: if sharing a non-crisis zone with a Hostile/Rival enemy, relocate!
    open_crisis_here = any(
        c.is_open_conflict and c.status == "ESCALATING" and villager.current_zone == ZoneId.TOWN_SQUARE
        for c in conflicts
    )
    if not open_crisis_here:
        enemies_here = [
            other
            for other in same_zone_villagers
            if other.id != villager.id
            and _affinity_between(relationships, villager.id, other.id) <= RIVAL_AFFINITY_THRESHOLD
        ]
        if enemies_here:
            enemy = enemies_here[0]
            aff = _affinity_between(relationships, villager.id, enemy.id)
            retreat_zone = villager.work_zone if villager.current_zone != villager.work_zone else villager.home_zone
            if retreat_zone != villager.current_zone:
                mut = ScheduleMutation(
                    startMinute=cur_min,
                    endMinute=min(1440, cur_min + 45),
                    zoneId=retreat_zone,
                    activity=ActivityType.WORKING if retreat_zone == villager.work_zone else ActivityType.REFLECTING,
                    description=f"Leaving {ZONE_BY_ID[villager.current_zone].name} to avoid {'hostile' if aff <= HOSTILE_AFFINITY_THRESHOLD else 'rival'} {enemy.name}",
                    reason=f"Avoiding rival {enemy.name} (affinity {aff})",
                )
                updated, applied = apply_same_day_schedule_mutation(
                    villager.schedule, mut, cur_min, absorb_leading_sliver=True
                )
                if applied:
                    villager.schedule = updated
                    villager.path = []
                    return True, mut.reason

    # 2. Frustrated WEALTH / SUPPLY objective -> go work or visit producer zone!
    frustrated_wealth = next(
        (w for w in villager.wants if w.category == "WEALTH" and w.status == "FRUSTRATED"),
        None,
    )
    if frustrated_wealth is not None and villager.activity in (ActivityType.IDLE, ActivityType.SOCIALIZING):
        target_zone = villager.work_zone if villager.current_zone != villager.work_zone else ZoneId.TOWN_SQUARE
        mut = ScheduleMutation(
            startMinute=cur_min,
            endMinute=min(1440, cur_min + 60),
            zoneId=target_zone,
            activity=ActivityType.WORKING,
            description=f"Working an extra shift at {ZONE_BY_ID[target_zone].name} to earn coin",
            reason=f"Objective-driven hustle: {frustrated_wealth.title[:60]}",
        )
        updated, applied = apply_same_day_schedule_mutation(
            villager.schedule, mut, cur_min, absorb_leading_sliver=True
        )
        if applied:
            villager.schedule = updated
            villager.path = []
            return True, mut.reason

    frustrated_supply = next(
        (w for w in villager.wants if w.category == "SUPPLY" and w.status == "FRUSTRATED" and w.target_item_id in ITEM_BY_ID),
        None,
    )
    if frustrated_supply is not None and frustrated_supply.target_item_id and villager.activity == ActivityType.IDLE:
        prod_zone = ITEM_BY_ID[frustrated_supply.target_item_id].producer_zone
        if prod_zone != villager.current_zone:
            mut = ScheduleMutation(
                startMinute=cur_min,
                endMinute=min(1440, cur_min + 45),
                zoneId=prod_zone,
                activity=ActivityType.SOCIALIZING,
                description=f"Heading to {ZONE_BY_ID[prod_zone].name} to source {ITEM_BY_ID[frustrated_supply.target_item_id].name}",
                reason=f"Sourcing scarce stock for {frustrated_supply.title[:60]}",
            )
            updated, applied = apply_same_day_schedule_mutation(
                villager.schedule, mut, cur_min, absorb_leading_sliver=True
            )
            if applied:
                villager.schedule = updated
                villager.path = []
                return True, mut.reason

    # 3. Deep negative emotion -> seek solitude/reflection instead of cheerful socializing
    if villager.emotion_valence <= -30 and villager.activity == ActivityType.SOCIALIZING:
        solitude_zone = ZoneId.PARK if villager.current_zone != ZoneId.PARK else villager.home_zone
        mut = ScheduleMutation(
            startMinute=cur_min,
            endMinute=min(1440, cur_min + 45),
            zoneId=solitude_zone,
            activity=ActivityType.REFLECTING,
            description=f"Stepping away to {ZONE_BY_ID[solitude_zone].name} to cool off ({villager.mood})",
            reason=f"Emotion-driven solitude ({villager.mood}, valence {villager.emotion_valence})",
        )
        updated, applied = apply_same_day_schedule_mutation(
            villager.schedule, mut, cur_min, absorb_leading_sliver=True
        )
        if applied:
            villager.schedule = updated
            villager.path = []
            return True, mut.reason

    return False, None


# =============================================================================
# 4. Trade Consequences (Boycotts, Hostile Embargoes, Rival Surcharges, Ally Discounts)
# =============================================================================

def evaluate_trade_relationship_policy(
    *,
    buyer_id: str,
    seller_id: str,
    item_id: str,
    base_unit_price: int,
    conflicts: list[VillageConflict],
    relationships: list[RelationshipEdge],
    is_player_trade: bool = False,
) -> tuple[bool, int, str | None]:
    """Return (allowed, adjusted_unit_price, policy_reason) linking conflicts & relationships to market trades."""
    aff = _affinity_between(relationships, buyer_id, seller_id)

    # 1. Hostile breakdown (<= -35): Full shop lockout/embargo for BOTH NPCs and Player!
    if aff <= HOSTILE_AFFINITY_THRESHOLD:
        return (
            False,
            base_unit_price,
            f"Embargoed! {friendly_entity_name(seller_id)} refuses all trade with hostile {friendly_entity_name(buyer_id)} (affinity {aff}).",
        )

    # 2. Faction-wide OPEN_CONFLICT embargo between opposing sides
    for c in conflicts:
        if c.status == "ESCALATING" and c.tension >= OPEN_CONFLICT_TENSION_THRESHOLD:
            opposing = (buyer_id in c.side_a_ids and seller_id in c.side_b_ids) or (
                buyer_id in c.side_b_ids and seller_id in c.side_a_ids
            )
            if opposing:
                return (
                    False,
                    base_unit_price,
                    f"OPEN CONFLICT embargo ({c.title}): {friendly_entity_name(seller_id)} refuses to trade with opposing faction member {friendly_entity_name(buyer_id)}.",
                )

    # 3. NPC-to-NPC Rival Boycott (-10..-34)
    if not is_player_trade and aff <= RIVAL_AFFINITY_THRESHOLD:
        return (
            False,
            base_unit_price,
            f"Trade Boycott: {friendly_entity_name(seller_id)} refused to sell to Rival {friendly_entity_name(buyer_id)} (affinity {aff}).",
        )

    # 4. Price adjustments: +30% Player Rival Grudge Surcharge / -15% Close-Friend Ally Discount + Policy Modifiers
    multiplier = 1.0
    reason: str | None = None
    if is_player_trade:
        if aff <= RIVAL_AFFINITY_THRESHOLD:
            multiplier += 0.30
            reason = f"+30% Rival grudge surcharge (affinity {aff})"
        elif aff >= CLOSE_FRIEND_DISCOUNT_THRESHOLD:
            multiplier -= 0.15
            reason = f"-15% Close-Friend ally discount (affinity {aff})"

    # Apply resolved conflict policy price effects
    for c in conflicts:
        if c.status in ("RESOLVED", "COMPROMISED") and c.winning_side and c.policy_effect:
            eff_low = c.policy_effect.lower()
            if "cap" in eff_low or "discount" in eff_low or "toll-free" in eff_low:
                if (c.category == "PRICING") or (item_id in eff_low.replace(" ", "_")):
                    multiplier -= 0.10
                    reason = reason or f"Council policy: {c.policy_effect[:70]}"
            elif "floor" in eff_low or "premium" in eff_low:
                if c.category == "PRICING":
                    multiplier += 0.10
                    reason = reason or f"Council policy: {c.policy_effect[:70]}"

    adjusted_price = max(2, int(round(base_unit_price * multiplier)))
    return True, adjusted_price, reason


def sync_conflict_crisis_and_consequences(
    *,
    conflicts: list[VillageConflict],
    relationships: list[RelationshipEdge],
    market: MarketState,
    villagers: dict[str, VillagerState],
    active_events: list[WorldEvent],
    bulletin_board: list[BulletinPost],
    day: int,
    game_minute: int,
) -> list[WorldEvent]:
    """Update crisis_level (OPEN_CONFLICT >= 90), active consequences, crisis showdowns & hostile warning bulletins."""
    spawned_events: list[WorldEvent] = []
    market_mods: list[str] = []

    for c in conflicts:
        was_open = c.is_open_conflict
        if c.status in ("RESOLVED", "COMPROMISED"):
            c.crisis_level = "NORMAL"
            c.is_open_conflict = False
        elif c.tension >= OPEN_CONFLICT_TENSION_THRESHOLD:
            c.crisis_level = "OPEN_CONFLICT"
            c.is_open_conflict = True
            c.status = "ESCALATING"
        elif c.tension >= 75:
            c.crisis_level = "ESCALATING"
            c.is_open_conflict = False
        elif c.tension >= 55:
            c.crisis_level = "TENSE"
            c.is_open_conflict = False
        else:
            c.crisis_level = "NORMAL"
            c.is_open_conflict = False

        conseqs: list[str] = []
        if c.is_open_conflict:
            conseqs.append("🚨 OPEN CONFLICT: Faction-wide trade embargo active between Side A and Side B")
            conseqs.append("📈 +25% Crisis Supply Shock on disputed village goods")
            market_mods.append(f"🚨 Crisis Shock (+25%): {c.title[:40]}")
            # Auto-spawn Public Showdown event once upon crossing into OPEN_CONFLICT!
            showdown_id = f"evt-crisis-{c.conflict_id}-d{day}"
            if not was_open and not any(e.event_id == showdown_id for e in active_events):
                evt = WorldEvent(
                    eventId=showdown_id,
                    title=f"Public Showdown: {c.title[:60]}",
                    description=(
                        f"Tensions boiled over into OPEN CONFLICT ({c.tension}/100)! "
                        f"Opposing factions clash in Town Square — a Town Council Vote is urgently needed."
                    ),
                    kind="RUMOR",
                    zoneId=ZoneId.TOWN_SQUARE,
                    day=day,
                    startMinute=game_minute,
                    endMinute=min(1440, game_minute + 120),
                    createdBy="village-crisis",
                    active=True,
                )
                active_events.append(evt)
                spawned_events.append(evt)
        elif c.crisis_level == "ESCALATING":
            conseqs.append("⚠️ Escalating tensions: opposing-faction chats erode affinity & trust")
        if c.policy_effect and c.status in ("RESOLVED", "COMPROMISED"):
            conseqs.append(f"🏛️ Binding Policy: {c.policy_effect}")
            market_mods.append(f"🏛️ Policy: {c.policy_effect[:52]}")
        if c.player_side:
            conseqs.append(f"🧭 Visitor stance: {c.player_side.replace('_', ' ').title()}")
        c.active_consequences = conseqs[:8]

    # Check for Hostile (<= -35) relationships -> surface embargoes & villager-authored public warning bulletin!
    for edge in relationships:
        if edge.affinity <= HOSTILE_AFFINITY_THRESHOLD:
            s_name = friendly_entity_name(edge.source_id)
            t_name = friendly_entity_name(edge.target_id)
            market_mods.append(f"🚫 Hostile Embargo: {s_name} ↔ {t_name} ({edge.affinity})")
            if edge.source_id in villagers and edge.target_id != "player":
                post_id = f"post-hostile-{edge.source_id[:6]}-{edge.target_id[:6]}-d{day}"
                if not any(p.post_id == post_id for p in bulletin_board):
                    bulletin_board.append(
                        BulletinPost(
                            postId=post_id,
                            author=f"{s_name} ({villagers[edge.source_id].role})",
                            title=f"Public Warning: Embargo Against {t_name}",
                            body=(
                                f"Due to bitter disputes (affinity {edge.affinity}), I am halting all trade with {t_name} "
                                "until the Village Council restores fair terms."
                            ),
                            zoneId=ZoneId.TOWN_SQUARE,
                            day=day,
                            gameMinute=game_minute,
                            readBy=[edge.source_id],
                        )
                    )
                    if len(bulletin_board) > 14:
                        del bulletin_board[:-14]
        elif edge.affinity <= RIVAL_AFFINITY_THRESHOLD and ("player" in (edge.source_id, edge.target_id)):
            other = edge.target_id if edge.source_id == "player" else edge.source_id
            market_mods.append(f"💸 +30% Rival Surcharge: {friendly_entity_name(other)} ({edge.affinity})")
        elif edge.affinity >= CLOSE_FRIEND_DISCOUNT_THRESHOLD and ("player" in (edge.source_id, edge.target_id)):
            other = edge.target_id if edge.source_id == "player" else edge.source_id
            market_mods.append(f"🤝 -15% Ally Discount: {friendly_entity_name(other)} (+{edge.affinity})")

    market.active_modifiers = market_mods[:12]
    return spawned_events


# =============================================================================
# 5. Realistic Back A/B Lobbying + Democratic Town Meeting Majority Vote
# =============================================================================

def execute_conflict_lobbying_or_town_vote(
    *,
    conflict: VillageConflict,
    stance: Literal["compromise", "side_a", "side_b"],
    note: str,
    relationships: list[RelationshipEdge],
    villagers: dict[str, VillagerState],
    active_events: list[WorldEvent],
    day: int,
    game_minute: int,
) -> dict[str, Any]:
    """Execute realistic political lobbying (`side_a`/`side_b`) or a Democratic Town Meeting Vote (`compromise`)."""
    from world_sim.market_and_conflicts import apply_conflict_tension_delta

    if stance in ("side_a", "side_b"):
        prev_side = conflict.player_side
        flipped = prev_side in ("side_a", "side_b") and prev_side != stance
        conflict.player_side = stance
        conflict.last_player_lobby_day = day

        backed_ids = conflict.side_a_ids if stance == "side_a" else conflict.side_b_ids
        opposed_ids = conflict.side_b_ids if stance == "side_a" else conflict.side_a_ids
        backed_label = conflict.side_a_label if stance == "side_a" else conflict.side_b_label

        apply_conflict_tension_delta(
            conflict,
            delta=14 if not flipped else 16,
            day=day,
            note=f"Visitor lobbied for {backed_label}: {note}",
        )

        # Flip-flopper trust penalty from the previously backed faction!
        if flipped:
            for betrayed_id in opposed_ids:
                if betrayed_id in villagers:
                    adjust_relationship(
                        relationships,
                        "player",
                        betrayed_id,
                        delta_affinity=-6,
                        delta_trust=-12,
                        gossip=f"Betrayed our side by flip-flopping on {conflict.title}",
                    )
                    compute_holistic_emotion(
                        villager=villagers[betrayed_id],
                        conflicts=[conflict],
                        relationships=relationships,
                        recent_event_valence=-25,
                    )

        # Rally backed side & alienate opposed side + pull faction allies together and drive enemies apart!
        for vid in backed_ids:
            if vid in villagers:
                adjust_relationship(
                    relationships, "player", vid, delta_affinity=10, delta_trust=6, gossip=f"Lobbied for {backed_label}"
                )
                compute_holistic_emotion(
                    villager=villagers[vid],
                    conflicts=[conflict],
                    relationships=relationships,
                    recent_event_valence=18,
                    llm_mood_hint="vindicated",
                )
        for vid in opposed_ids:
            if vid in villagers:
                adjust_relationship(
                    relationships, "player", vid, delta_affinity=-12, delta_trust=-8, gossip=f"Backed rivals on {conflict.title}"
                )
                compute_holistic_emotion(
                    villager=villagers[vid],
                    conflicts=[conflict],
                    relationships=relationships,
                    recent_event_valence=-20,
                    llm_mood_hint="frustrated",
                )
        # Tight Conflict <-> Relationship Coupling: opposing pairs drop, same-side allies bond!
        for i, a in enumerate(backed_ids):
            for b in backed_ids[i + 1 :]:
                adjust_relationship(relationships, a, b, delta_affinity=5, delta_trust=4, gossip=f"Allied on {conflict.title}")
        for a in backed_ids:
            for b in opposed_ids:
                adjust_relationship(relationships, a, b, delta_affinity=-8, delta_trust=-5, gossip=f"Polarized over {conflict.title}")

        # Persuade 1 allied neutral villager (affinity with player >= 35) to join the backed side!
        persuaded_name: str | None = None
        for vid, v in villagers.items():
            if vid in conflict.side_a_ids or vid in conflict.side_b_ids:
                continue
            if _affinity_between(relationships, "player", vid) >= 35 and len(backed_ids) < 3:
                backed_ids.append(vid)
                persuaded_name = v.name
                break

        return {
            "conflict": conflict.model_dump(mode="json", by_alias=True),
            "stance": stance,
            "tension": conflict.tension,
            "status": conflict.status,
            "flipFlopPenaltyApplied": flipped,
            "persuadedVillager": persuaded_name,
        }

    # =========================================================================
    # stance == "compromise" -> Call a Democratic Town Square Council Meeting & Majority Vote!
    # =========================================================================
    conflict.player_side = "mediator"
    tallies: dict[str, int] = {"side_a": 0, "side_b": 0, "compromise": 0}
    votes_by_villager: dict[str, str] = {}
    raw_vote_choice: dict[str, str] = {}

    for vid, v in villagers.items():
        in_a = vid in conflict.side_a_ids
        in_b = vid in conflict.side_b_ids
        p_aff = _affinity_between(relationships, "player", vid)
        if in_a:
            opp_avg = sum(_affinity_between(relationships, vid, x) for x in conflict.side_b_ids) / max(1, len(conflict.side_b_ids))
            if conflict.tension <= 55 and opp_avg >= 55 and p_aff >= 30:
                choice, reason = "compromise", "open to fair middle ground with neighbors"
            else:
                choice, reason = "side_a", f"defending {conflict.side_a_label}"
        elif in_b:
            opp_avg = sum(_affinity_between(relationships, vid, x) for x in conflict.side_a_ids) / max(1, len(conflict.side_a_ids))
            if conflict.tension <= 55 and opp_avg >= 55 and p_aff >= 30:
                choice, reason = "compromise", "willing to settle amicably"
            else:
                choice, reason = "side_b", f"defending {conflict.side_b_label}"
        else:
            # Neutral villager votes based on affinity spread + wallet pressure + mediator trust!
            avg_a = sum(_affinity_between(relationships, vid, x) for x in conflict.side_a_ids) / max(1, len(conflict.side_a_ids))
            avg_b = sum(_affinity_between(relationships, vid, x) for x in conflict.side_b_ids) / max(1, len(conflict.side_b_ids))
            if avg_a - avg_b >= 15 and conflict.tension >= 60:
                choice, reason = "side_a", f"aligned with friends on {conflict.side_a_label}"
            elif avg_b - avg_a >= 15 and conflict.tension >= 60:
                choice, reason = "side_b", f"aligned with friends on {conflict.side_b_label}"
            elif conflict.category == "PRICING" and v.gold < 45 and conflict.tension >= 60:
                choice, reason = "side_b", f"strained purse ({v.gold}g) favors price relief"
            else:
                choice, reason = "compromise", "wants village harmony and balanced trade"
        tallies[choice] += 1
        raw_vote_choice[vid] = choice
        votes_by_villager[vid] = f"{choice.upper()}: {reason}"

    conflict.vote_tallies = tallies
    conflict.votes_by_villager = votes_by_villager

    # Decide democratic majority winner: strict majority (>= 4 of 6) OR polarized plurality (tension >= 60 & strictly leads)!
    strict_majority = (len(villagers) // 2) + 1  # 4 of 6
    polarized_a_wins = (
        tallies["side_a"] >= strict_majority
        or (conflict.tension >= 60 and tallies["side_a"] > tallies["side_b"] and tallies["side_a"] > tallies["compromise"])
    )
    polarized_b_wins = (
        tallies["side_b"] >= strict_majority
        or (conflict.tension >= 60 and tallies["side_b"] > tallies["side_a"] and tallies["side_b"] > tallies["compromise"])
    )

    if polarized_a_wins:
        winner: Literal["side_a", "side_b", "compromise"] = "side_a"
        conflict.winning_side = "side_a"
        conflict.tension = 12
        conflict.status = "RESOLVED"
        conflict.resolved_day = day
        conflict.policy_effect = f"Majority passed '{conflict.side_a_label}' ({tallies['side_a']}-{tallies['side_b']}-{tallies['compromise']})"
        conflict.resolution_note = f"Town Council voted for {conflict.side_a_label}: {note}"[:200]
    elif polarized_b_wins:
        winner = "side_b"
        conflict.winning_side = "side_b"
        conflict.tension = 12
        conflict.status = "RESOLVED"
        conflict.resolved_day = day
        conflict.policy_effect = f"Majority passed '{conflict.side_b_label}' ({tallies['side_b']}-{tallies['side_a']}-{tallies['compromise']})"
        conflict.resolution_note = f"Town Council voted for {conflict.side_b_label}: {note}"[:200]
    else:
        winner = "compromise"
        conflict.winning_side = "compromise"
        apply_conflict_tension_delta(conflict, delta=-20, day=day, note=f"Town Council Compromise: {note}")
        conflict.status = "COMPROMISED"
        conflict.resolved_day = day
        conflict.policy_effect = f"Balanced compromise adopted ({tallies['compromise']} compromise, {tallies['side_a']}A/{tallies['side_b']}B)"

    conflict.is_open_conflict = False
    conflict.crisis_level = "NORMAL"

    # Spawn live Town Square Council Vote event
    council_evt = WorldEvent(
        eventId=_uid(f"evt-vote-d{day}"),
        title=f"Town Council Vote: {conflict.title[:58]}",
        description=f"Village majority decided: {conflict.policy_effect}.",
        kind="FESTIVAL",
        zoneId=ZoneId.TOWN_SQUARE,
        day=day,
        startMinute=game_minute,
        endMinute=min(1440, game_minute + 60),
        createdBy="town-council",
        active=True,
    )
    active_events.append(council_evt)

    # Update EVERY pair's relationships based on who voted with vs against whom!
    vids = list(villagers.keys())
    for i, a in enumerate(vids):
        for b in vids[i + 1 :]:
            va, vb = raw_vote_choice.get(a, "compromise"), raw_vote_choice.get(b, "compromise")
            if va == vb:
                adjust_relationship(
                    relationships, a, b, delta_affinity=6, delta_trust=5, gossip=f"Voted together on {conflict.title}"
                )
            elif {va, vb} == {"side_a", "side_b"}:
                adjust_relationship(
                    relationships, a, b, delta_affinity=-10, delta_trust=-6, gossip=f"Clashed in Council vote on {conflict.title}"
                )
            else:
                # One compromise vs one partisan -> mild cooling or warming depending on winner
                delta = 4 if winner == "compromise" else -2
                adjust_relationship(
                    relationships, a, b, delta_affinity=delta, delta_trust=2 if winner == "compromise" else -1
                )

    # Update objectives & Holistic Emotion States for every villager (GOOD consequences for winners, BAD for losers!)
    for vid, v in villagers.items():
        v_choice = raw_vote_choice.get(vid, "compromise")
        if winner == "compromise":
            adjust_relationship(relationships, "player", vid, delta_affinity=8, delta_trust=6, gossip=f"Convened fair vote on {conflict.title}")
            for w in v.wants:
                w.satisfaction = clamp_need(w.satisfaction + 12)
                if w.status == "FRUSTRATED" and w.satisfaction >= 50:
                    w.status = "ACTIVE"
            compute_holistic_emotion(
                villager=v, conflicts=[conflict], relationships=relationships, recent_event_valence=22, llm_mood_hint="relieved"
            )
        elif v_choice == winner:
            # Winner: objective boost + proud/vindicated emotion + warm bond with player!
            adjust_relationship(relationships, "player", vid, delta_affinity=10, delta_trust=7, gossip=f"Won Town Council vote on {conflict.title}")
            for w in v.wants:
                w.satisfaction = clamp_need(w.satisfaction + 25)
                if w.satisfaction >= 85 and w.tier == "EMERGENT":
                    w.status = "SATISFIED"
                elif w.status == "FRUSTRATED":
                    w.status = "ACTIVE"
            v.needs.inspiration = clamp_need(v.needs.inspiration + 15)
            compute_holistic_emotion(
                villager=v, conflicts=[conflict], relationships=relationships, recent_event_valence=38, llm_mood_hint="proud"
            )
        else:
            # Loser: objective frustration setback + bitter/resentful emotion + resentment toward player!
            adjust_relationship(relationships, "player", vid, delta_affinity=-8, delta_trust=-6, gossip=f"Lost Town Council vote on {conflict.title}")
            for w in v.wants:
                w.satisfaction = clamp_need(w.satisfaction - 22)
                if w.satisfaction < 40:
                    w.status = "FRUSTRATED"
            v.needs.inspiration = clamp_need(v.needs.inspiration - 12)
            compute_holistic_emotion(
                villager=v, conflicts=[conflict], relationships=relationships, recent_event_valence=-36, llm_mood_hint="bitter"
            )

    return {
        "conflict": conflict.model_dump(mode="json", by_alias=True),
        "stance": stance,
        "tension": conflict.tension,
        "status": conflict.status,
        "winningSide": winner,
        "voteTallies": tallies,
        "votesByVillager": votes_by_villager,
        "policyEffect": conflict.policy_effect,
        "councilEventId": council_evt.event_id,
    }
