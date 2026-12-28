"""Deterministic v2.0 Living Willowbrook mechanics: Needs, Weather, Relationships, Economy, Quests, Chronicle & Affordances."""

from __future__ import annotations

import re
import uuid
from collections import Counter
from datetime import UTC, datetime
from typing import Any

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
    VillagerBelief,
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
        preferredBy=["bram-blacksmith", "tariq-farmer", "clara-baker", "darius-carpenter", "mateo-fisher"],
    ),
    VillageItemSpec(
        itemId="oak_planks",
        name="Seasoned Oak Planks",
        icon="🪵",
        description="Planed timber boards milled by Darius at Timber Mill.",
        producerZone=ZoneId.MILL,
        preferredBy=["bram-blacksmith", "tariq-farmer", "mateo-fisher", "priya-potter"],
    ),
    VillageItemSpec(
        itemId="linen_cloaks",
        name="Woven Linen Cloak",
        icon="🧣",
        description="Botanical-dyed cloak woven by Elena at Loom House.",
        producerZone=ZoneId.TAILOR,
        preferredBy=["clara-baker", "mei-herbalist", "owen-librarian", "nora-innkeeper"],
    ),
    VillageItemSpec(
        itemId="river_trout",
        name="Smoked River Trout",
        icon="🐟",
        description="Alder-smoked Willow Creek trout caught by Mateo at Willow Creek Dock.",
        producerZone=ZoneId.DOCK,
        preferredBy=["nora-innkeeper", "darius-carpenter", "elena-tailor", "clara-baker"],
    ),
    VillageItemSpec(
        itemId="glazed_lanterns",
        name="Glazed Clay Lantern",
        icon="🏮",
        description="Hand-thrown ceramic lantern fired by Priya at Clay Kiln.",
        producerZone=ZoneId.KILN,
        preferredBy=["nora-innkeeper", "elena-tailor", "owen-librarian", "mei-herbalist"],
    ),
)

ITEM_BY_ID: dict[str, VillageItemSpec] = {item.item_id: item for item in ITEM_CATALOG}

OUTDOOR_ZONES: frozenset[ZoneId] = frozenset({ZoneId.PARK, ZoneId.TOWN_SQUARE, ZoneId.FARM, ZoneId.DOCK})
SLEEP_HUNGER_FLOOR = 45
HUNGER_DETOUR_COOLDOWN_MINS = 180
MAX_VILLAGER_ITEM_STOCK = 8

VILLAGER_SIGNATURE_ITEM: dict[str, str] = {
    "clara-baker": "rosemary_sourdough",
    "bram-blacksmith": "iron_hinges",
    "mei-herbalist": "chamomile_tea",
    "owen-librarian": "starlight_almanac",
    "tariq-farmer": "wild_berries",
    "nora-innkeeper": "hearth_stew",
    "darius-carpenter": "oak_planks",
    "elena-tailor": "linen_cloaks",
    "mateo-fisher": "river_trout",
    "priya-potter": "glazed_lanterns",
}

DEFAULT_VILLAGER_NAMES: dict[str, str] = {
    "clara-baker": "Clara",
    "bram-blacksmith": "Bram",
    "mei-herbalist": "Mei",
    "owen-librarian": "Owen",
    "tariq-farmer": "Tariq",
    "nora-innkeeper": "Nora",
    "darius-carpenter": "Darius",
    "elena-tailor": "Elena",
    "mateo-fisher": "Mateo",
    "priya-potter": "Priya",
}

_TOPIC_STOPWORDS: frozenset[str] = frozenset(
    {
        "about", "after", "again", "always", "around", "before", "being", "clara", "bram", "owen",
        "tariq", "nora", "darius", "elena", "mateo", "priya", "rowan", "could", "doing", "every",
        "first", "found", "going", "good", "great",
        "have", "hello", "here", "just", "know", "like", "little", "looks", "make", "might",
        "morning", "much", "need", "neighbor", "never", "nice", "nothing", "other", "over",
        "people", "really", "right", "should", "since", "some", "something", "still", "sure",
        "that", "their", "them", "then", "there", "these", "they", "thing", "think", "this",
        "those", "today", "tomorrow", "very", "village", "want", "well", "what", "when", "where",
        "which", "while", "will", "willowbrook", "with", "would", "yesterday", "your",
    }
)
_WORD_RE = re.compile(r"[a-zA-Z]{5,}")


def friendly_entity_name(entity_id: str, villager_names: dict[str, str] | None = None) -> str:
    """Map raw villager IDs or service-account principals to warm, readable display names."""
    cleaned = entity_id.strip()
    if not cleaned:
        return "Rowan"
    lookup = villager_names or DEFAULT_VILLAGER_NAMES
    if cleaned in lookup:
        return lookup[cleaned]
    if cleaned in DEFAULT_VILLAGER_NAMES:
        return DEFAULT_VILLAGER_NAMES[cleaned]
    lower = cleaned.lower()
    if (
        lower in ("player", "visitor", "rowan")
        or lower.startswith("sa-")
        or "world-sim-agent" in lower
        or "external-agent" in lower
        or "gserviceaccount" in lower
    ):
        return "Rowan"
    if "@" in cleaned:
        local = cleaned.split("@", 1)[0]
        if local.startswith("sa-") or "agent" in local.lower():
            return "Rowan"
        return local.replace(".", " ").replace("_", " ").title()[:40]
    return cleaned


def extract_overused_topics(recent_lines: list[str], limit: int = 5) -> list[str]:
    """Identify recurring content keywords across recent turns so Gemini 4 avoids echo-chamber phrasing."""
    counts: Counter[str] = Counter()
    for line in recent_lines:
        seen_in_line: set[str] = set()
        for raw_word in _WORD_RE.findall(line.lower()):
            if raw_word in _TOPIC_STOPWORDS:
                continue
            seen_in_line.add(raw_word)
        for word in seen_in_line:
            counts[word] += 1
    repeated = [word for word, cnt in counts.most_common(limit * 2) if cnt >= 2]
    return repeated[:limit]


def pick_freshness_hook(
    *,
    villager: VillagerState,
    weather: WeatherState,
    active_events: list[WorldEvent],
    bulletin_board: list[BulletinPost],
    quests: list[VillageQuest],
    turn_seed: int,
    current_day: int | None = None,
    exclude_hook: str | None = None,
) -> str:
    """Select a grounded, rotating conversation curiosity hook from live Willowbrook state."""
    hooks: list[str] = []
    for evt in active_events:
        if evt.active:
            hooks.append(f"React to the live event '{evt.title}' at {ZONE_BY_ID[evt.zone_id].name}: {truncate_clean(evt.description, 100)}")
    # v2.31: Only surface weather hooks during active THUNDERSTORM (matches dialogue prompt rule).
    if weather.condition == WeatherType.THUNDERSTORM:
        hooks.append(f"Mention the disruptive thunderstorm ({weather.temperature_c}C).")
    for belief in villager.beliefs[-3:]:
        status = "debunked" if belief.debunked else ("verified" if belief.verified else "unverified rumor")
        hooks.append(f"Ask about or react to this {status}: '{belief.claim}' (from {friendly_entity_name(belief.source)}).")
    fresh_bulletins = (
        [p for p in bulletin_board if (current_day - p.day) <= 2]
        if current_day is not None
        else list(bulletin_board)
    )
    if fresh_bulletins:
        latest = fresh_bulletins[-1]
        hooks.append(f"Bring up the Town Square bulletin '{latest.title}': {truncate_clean(latest.body, 90)}")
    open_q = [q for q in quests if q.status in ("OPEN", "ACTIVE")]
    if open_q:
        q = open_q[turn_seed % len(open_q)]
        hooks.append(f"Mention village errand '{q.title}' needing {q.required_item_id.replace('_', ' ')}.")
    sig = VILLAGER_SIGNATURE_ITEM.get(villager.id)
    if sig and sig in ITEM_BY_ID:
        qty = villager.inventory.get(sig, 0)
        hooks.append(f"Mention your current craft stock ({qty} {ITEM_BY_ID[sig].name}) or offer a trade.")
    if not hooks:
        return "Share a fresh observation about your craft, the village quarter, or a neighbor's plans."
    if exclude_hook and len(hooks) > 1:
        filtered = [h for h in hooks if h != exclude_hook]
        if filtered:
            hooks = filtered
    return hooks[turn_seed % len(hooks)]


_ENTITY_NAMES_LOWER: frozenset[str] = frozenset(
    {"clara", "bram", "mei", "owen", "tariq", "nora", "darius", "elena", "mateo", "priya"}
)
_BELIEF_TOKEN_RE = re.compile(r"[a-z]{4,}")
_BELIEF_NOISE_WORDS: frozenset[str] = frozenset(
    {"this", "that", "with", "from", "have", "been", "were", "about", "they", "their", "just", "only", "down", "still", "very", "now"}
)


def _belief_topic_signature(text: str) -> tuple[frozenset[str], frozenset[str]]:
    """Extract (named_entities, non-numeric_topic_tokens) to supersede outdated numeric updates cleanly."""
    lowered = re.sub(r"\b\d+g?\b", " ", text.lower())
    words = [w for w in _BELIEF_TOKEN_RE.findall(lowered) if w not in _BELIEF_NOISE_WORDS]
    entities = frozenset(w for w in words if w in _ENTITY_NAMES_LOWER)
    topics = frozenset(w for w in words if w not in _ENTITY_NAMES_LOWER)
    return entities, topics


def prune_stale_beliefs(villager: VillagerState, current_day: int, max_age_days: int = 3) -> int:
    """Archive/prune beliefs older than `max_age_days` at midnight so villagers don't repeat stale rumors."""
    before = len(villager.beliefs)
    villager.beliefs = [
        b for b in villager.beliefs if (current_day - b.day) <= max_age_days
    ]
    return before - len(villager.beliefs)


def upsert_villager_belief(
    villager: VillagerState,
    *,
    claim: str,
    source: str,
    confidence: float,
    verified: bool,
    debunked: bool,
    day: int,
) -> tuple[VillagerBelief, str | None]:
    """Insert or update a structured belief (with entity+topic superseding); return source if newly debunked."""
    norm = " ".join(claim.lower().split())
    new_entities, new_topics = _belief_topic_signature(claim)
    debunked_source: str | None = None
    for existing in villager.beliefs:
        ex_norm = " ".join(existing.claim.lower().split())
        ex_entities, ex_topics = _belief_topic_signature(existing.claim)
        exact_overlap = (norm in ex_norm) or (ex_norm in norm) or (
            len(set(norm.split()) & set(ex_norm.split())) >= max(3, min(len(norm.split()), len(ex_norm.split())) - 1)
        )
        topic_supersede = bool(
            new_entities
            and new_entities == ex_entities
            and (
                len(new_topics & ex_topics) >= 2
                or ({"purse", "gold", "coin", "coins", "bulletin"} & new_topics and {"purse", "gold", "coin", "coins", "bulletin"} & ex_topics)
            )
        )
        if exact_overlap or topic_supersede:
            was_debunked = existing.debunked
            existing.claim = claim[:200]
            existing.confidence = max(0.0, min(1.0, float(confidence)))
            existing.verified = bool(verified) and not bool(debunked)
            existing.debunked = bool(debunked)
            existing.day = day
            if existing.debunked and not was_debunked and existing.source not in ("eyewitness", villager.id):
                debunked_source = existing.source
            return existing, debunked_source

    created = VillagerBelief(
        beliefId=new_id("bel"),
        claim=claim[:200],
        source=source[:64] or "player",
        confidence=max(0.0, min(1.0, float(confidence))),
        verified=bool(verified) and not bool(debunked),
        debunked=bool(debunked),
        day=day,
    )
    villager.beliefs = [*villager.beliefs, created][-12:]
    if created.debunked and created.source not in ("eyewitness", villager.id):
        debunked_source = created.source
    return created, debunked_source


CRAFT_INPUT_RECIPES: dict[str, tuple[str, ...]] = {
    # v2.29/v2.30: Soft-required inputs using existing 10 items. Consuming 1 listed input upgrades base 1 -> 2 output.
    # Rebalanced in v2.30 so end-of-chain crafts (linen_cloaks, glazed_lanterns, starlight_almanac) have real upstream demand.
    "tariq-farmer": ("iron_hinges", "linen_cloaks"),
    "mateo-fisher": ("oak_planks",),
    "clara-baker": ("wild_berries", "oak_planks", "glazed_lanterns"),
    "nora-innkeeper": ("river_trout", "wild_berries", "starlight_almanac"),
    "bram-blacksmith": ("oak_planks", "glazed_lanterns"),
    "darius-carpenter": ("iron_hinges",),
    "elena-tailor": ("chamomile_tea", "glazed_lanterns"),
    "priya-potter": ("oak_planks", "iron_hinges"),
    "mei-herbalist": ("wild_berries", "starlight_almanac"),
    "owen-librarian": ("linen_cloaks", "glazed_lanterns"),
}

PRIMARY_EXTRACTOR_IDS: frozenset[str] = frozenset({"tariq-farmer", "mateo-fisher"})
SHOP_REPAIR_ITEMS: tuple[str, ...] = ("oak_planks", "iron_hinges", "glazed_lanterns")


def produce_villager_work_item(
    villager: VillagerState,
    weather_condition: WeatherType | None = None,
    *,
    day: int | None = None,
    save_roll: int | None = None,
    meta_out: dict[str, Any] | None = None,
) -> str | None:
    """Craft/harvest 1 base unit (+1 with soft-required input or primary-extractor weather bonus), bounded <= 8.

    v2.29 rules:
    - Always produces at least 1 unit without inputs (zero embargo deadlocks).
    - If `shop_condition < 50`, output is capped at base 1 (degraded workshop) until repaired.
    - Otherwise, consuming 1 listed craft input yields +1 bonus output (2 total); `GRANDMASTER` artisans
      have a deterministic 25% input-save efficiency chance (`(day + craft_xp + cur_qty) % 4 == 0` unless `save_roll` given).
    - Primary extractors (Tariq, Mateo) also receive +1 on favorable weather when stock <= 4 if no input was used.
    """
    if villager.activity != ActivityType.WORKING or villager.current_zone != villager.work_zone:
        return None
    item_id = VILLAGER_SIGNATURE_ITEM.get(villager.id)
    if not item_id or item_id not in ITEM_BY_ID:
        return None
    cur_qty = villager.inventory.get(item_id, 0)
    if cur_qty >= MAX_VILLAGER_ITEM_STOCK:
        return None

    bonus = 0
    consumed_input: str | None = None
    saved_input = False
    shop_degraded = villager.shop_condition < 50

    if not shop_degraded and cur_qty <= MAX_VILLAGER_ITEM_STOCK - 2:
        recipe = CRAFT_INPUT_RECIPES.get(villager.id, ())
        held_inputs = [inp for inp in recipe if villager.inventory.get(inp, 0) >= 1]
        if held_inputs:
            # v2.30: Consume the highest-held recipe input (rotating ties deterministically) to clear gluts naturally.
            rot = ((day or 1) + villager.craft_xp) % len(held_inputs)
            rotated = [*held_inputs[rot:], *held_inputs[:rot]]
            inp = max(rotated, key=lambda x: villager.inventory.get(x, 0))
            roll = ((day or 1) + villager.craft_xp + cur_qty) if save_roll is None else save_roll
            if villager.craft_mastery_tier == "GRANDMASTER" and (roll % 4) == 0:
                saved_input = True
            else:
                villager.inventory[inp] -= 1
                if villager.inventory[inp] <= 0:
                    del villager.inventory[inp]
                consumed_input = inp
            bonus = 1

    if not shop_degraded and bonus == 0 and cur_qty <= 4 and weather_condition is not None:
        if weather_condition in (WeatherType.SUNNY, WeatherType.BREEZY) and villager.id == "tariq-farmer":
            bonus = 1
        elif weather_condition in (WeatherType.BREEZY, WeatherType.RAIN, WeatherType.FOG) and villager.id == "mateo-fisher":
            bonus = 1

    produced_qty = min(MAX_VILLAGER_ITEM_STOCK, cur_qty + 1 + bonus) - cur_qty
    villager.inventory[item_id] = cur_qty + produced_qty
    if day is not None and day > 0:
        villager.last_crafted_day = day
    if meta_out is not None:
        meta_out.update(
            {
                "itemId": item_id,
                "quantity": produced_qty,
                "usedInput": consumed_input is not None or saved_input,
                "consumedInput": consumed_input,
                "savedInput": saved_input,
                "shopDegraded": shop_degraded,
            }
        )
    return item_id


def maybe_trade_between_villagers(v1: VillagerState, v2: VillagerState) -> tuple[str, str, str] | None:
    """Execute a real NPC-to-NPC goods exchange when one holds surplus stock the other prefers."""
    for giver, receiver in ((v1, v2), (v2, v1)):
        for item_id, qty in list(giver.inventory.items()):
            if qty < 2:
                continue
            spec = ITEM_BY_ID.get(item_id)
            if spec is None or receiver.id not in spec.preferred_by:
                continue
            recv_qty = receiver.inventory.get(item_id, 0)
            if recv_qty >= MAX_VILLAGER_ITEM_STOCK:
                continue
            giver.inventory[item_id] = qty - 1
            receiver.inventory[item_id] = recv_qty + 1
            return (giver.name, receiver.name, spec.name)
    return None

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
    if affinity <= -10:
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
        "darius-carpenter": {"oak_planks": 4},
        "elena-tailor": {"linen_cloaks": 3},
        "mateo-fisher": {"river_trout": 4},
        "priya-potter": {"glazed_lanterns": 3},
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
        ("darius-carpenter", "mateo-fisher", 50, 62, "Darius repairs Mateo's pier pilings in exchange for smoked trout."),
        ("elena-tailor", "mei-herbalist", 54, 65, "Elena and Mei trade botanical dye herbs every week."),
        ("priya-potter", "owen-librarian", 48, 60, "Priya sketches folklore lantern motifs at Starlight Library."),
        ("priya-potter", "nora-innkeeper", 46, 58, "Priya crafts warm glazed lanterns for Lantern Inn's porch."),
        ("darius-carpenter", "bram-blacksmith", 44, 56, "Darius and Bram pair seasoned oak with forged iron hardware."),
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


def hostility_tier_for_affinity(affinity: int) -> str:
    if affinity <= -35:
        return "HOSTILE"
    if affinity <= -10:
        return "RIVAL"
    return "NORMAL"


def get_directed_affinity(edge: RelationshipEdge, from_id: str, to_id: str) -> int:
    """Return `from_id`'s directed affinity toward `to_id`, falling back to symmetric `edge.affinity`."""
    if edge.source_id == from_id and edge.target_id == to_id:
        return edge.forward_affinity if edge.forward_affinity is not None else edge.affinity
    if edge.target_id == from_id and edge.source_id == to_id:
        return edge.reverse_affinity if edge.reverse_affinity is not None else edge.affinity
    return edge.affinity


def get_directed_trust(edge: RelationshipEdge, from_id: str, to_id: str) -> int:
    """Return `from_id`'s directed trust toward `to_id`, falling back to symmetric `edge.trust`."""
    if edge.source_id == from_id and edge.target_id == to_id:
        return edge.forward_trust if edge.forward_trust is not None else edge.trust
    if edge.target_id == from_id and edge.source_id == to_id:
        return edge.reverse_trust if edge.reverse_trust is not None else edge.trust
    return edge.trust


def lookup_directed_affinity(
    edges: list[RelationshipEdge],
    from_id: str,
    to_id: str,
    default: int = 15,
) -> int:
    """Look up `from_id`'s directed affinity toward `to_id`, returning `default` if no edge exists."""
    if from_id == to_id:
        return default
    s, t = canonical_pair(from_id, to_id)
    for edge in edges:
        if edge.source_id == s and edge.target_id == t:
            return get_directed_affinity(edge, from_id, to_id)
    return default


def lookup_directed_trust(
    edges: list[RelationshipEdge],
    from_id: str,
    to_id: str,
    default: int = 30,
) -> int:
    """Look up `from_id`'s directed trust toward `to_id`, returning `default` if no edge exists."""
    if from_id == to_id:
        return default
    s, t = canonical_pair(from_id, to_id)
    for edge in edges:
        if edge.source_id == s and edge.target_id == t:
            return get_directed_trust(edge, from_id, to_id)
    return default


def relationship_archetype(affinity: int, trust: int) -> str:
    """v2.16: 2D (affinity x trust) quadrant label distinguishing warmth from reliability."""
    if affinity <= -35 and trust < 40:
        return "Hostile"
    if affinity <= -10 and trust >= 50:
        return "Grudging Respect"
    if affinity <= -10 and trust < 30:
        return "Untrusted Rival"
    if affinity <= -10:
        return "Rival"
    if affinity >= 25 and trust >= 50:
        return "Trusted Friend"
    if affinity >= 25 and trust < 50:
        return "Wary Friend"
    if trust < 25:
        return "Distrusted"
    if trust >= 60:
        return "Reliable"
    return relationship_label(affinity)


_NEGATIVE_MOOD_WORDS: frozenset[str] = frozenset(
    {
        "hungry", "exhausted", "stressed", "frustrated", "anxious", "bitter",
        "angry", "defiant", "tense", "guarded", "lonely", "resentful", "sad",
        "worried", "annoyed", "upset", "irritable", "weary", "skeptical",
        "suspicious", "disappointed", "wary", "concerned", "tired",
    }
)


def truncate_clean(text: str, max_len: int) -> str:
    """v2.19: Truncate text at a word boundary (with ellipsis when shortened) so internal posts never chop mid-word."""
    if max_len <= 0:
        return ""
    s = " ".join(text.split())
    if len(s) <= max_len:
        return s
    if max_len <= 3:
        return s[:max_len]
    cut = s[: max_len - 1].rsplit(" ", 1)[0].rstrip(",;:-–— ")
    if len(cut) < max_len // 2:
        cut = s[: max_len - 1].rstrip()
    return f"{cut}…"


def apply_valence_boost(villager: VillagerState, delta: int, *, floor: int | None = None) -> int:
    """v2.16/v2.19 BUG-V215-02/V218-01: Apply an emotion valence boost with physiology caps & stale-mood sync."""
    val = villager.emotion_valence + int(delta)
    if floor is not None:
        val = max(val, int(floor))
    if villager.needs.hunger <= 20:
        val = min(val, -15)
    if villager.needs.energy <= 20 and villager.activity != ActivityType.SLEEPING:
        val = min(val, -12)
    villager.emotion_valence = max(-100, min(100, val))
    # Never leave a stale negative mood (e.g. 'defiant' while napping at award time) paired with valence >= 10.
    if villager.emotion_valence >= 10 and villager.mood.strip().lower() in _NEGATIVE_MOOD_WORDS:
        villager.mood = "content"
    return villager.emotion_valence


def _sync_edge_summary(edge: RelationshipEdge) -> None:
    """Recompute symmetric average fields & labels from directed scores when present."""
    if edge.forward_affinity is not None or edge.reverse_affinity is not None:
        fwd_a = edge.forward_affinity if edge.forward_affinity is not None else edge.affinity
        rev_a = edge.reverse_affinity if edge.reverse_affinity is not None else edge.affinity
        edge.forward_affinity = max(-100, min(100, fwd_a))
        edge.reverse_affinity = max(-100, min(100, rev_a))
        edge.forward_label = relationship_label(edge.forward_affinity)
        edge.reverse_label = relationship_label(edge.reverse_affinity)
        edge.affinity = max(-100, min(100, int(round((edge.forward_affinity + edge.reverse_affinity) / 2))))
    if edge.forward_trust is not None or edge.reverse_trust is not None:
        fwd_t = edge.forward_trust if edge.forward_trust is not None else edge.trust
        rev_t = edge.reverse_trust if edge.reverse_trust is not None else edge.trust
        edge.forward_trust = max(0, min(100, fwd_t))
        edge.reverse_trust = max(0, min(100, rev_t))
        edge.trust = max(0, min(100, int(round((edge.forward_trust + edge.reverse_trust) / 2))))
    edge.label = relationship_label(edge.affinity)
    edge.hostility_tier = hostility_tier_for_affinity(edge.affinity)  # type: ignore[assignment]


def adjust_directed_relationship(
    edges: list[RelationshipEdge],
    from_id: str,
    to_id: str,
    *,
    delta_affinity: int,
    delta_trust: int,
    gossip: str | None = None,
    count_interaction: bool = True,
    secret: bool = False,
) -> RelationshipEdge:
    """Update only `from_id -> to_id` on the canonical edge and recompute symmetric summary fields.

    v2.21: `secret=True` marks a negative shift originating from an unobserved channel (e.g., third-party
    gossip or private debunk) so `to_id`'s prompt doesn't mind-read it until an overt interaction occurs.
    """
    if from_id == to_id:
        raise ValueError("Cannot create self-relationship edge")
    s, t = canonical_pair(from_id, to_id)
    target_edge: RelationshipEdge | None = None
    for edge in edges:
        if edge.source_id == s and edge.target_id == t:
            target_edge = edge
            break
    if target_edge is None:
        target_edge = RelationshipEdge(
            sourceId=s,
            targetId=t,
            affinity=15,
            trust=30,
            label=relationship_label(15),
            hostilityTier=hostility_tier_for_affinity(15),  # type: ignore[arg-type]
            interactions=0,
        )
        edges.append(target_edge)

    fwd_a = target_edge.forward_affinity if target_edge.forward_affinity is not None else target_edge.affinity
    rev_a = target_edge.reverse_affinity if target_edge.reverse_affinity is not None else target_edge.affinity
    fwd_t = target_edge.forward_trust if target_edge.forward_trust is not None else target_edge.trust
    rev_t = target_edge.reverse_trust if target_edge.reverse_trust is not None else target_edge.trust
    is_neg = delta_affinity < 0 or delta_trust < 0
    if from_id == s:
        before_a = fwd_a
        before_hidden = target_edge.forward_grudge_hidden
        fwd_a = max(-100, min(100, fwd_a + delta_affinity))
        fwd_t = max(0, min(100, fwd_t + delta_trust))
        if not secret:
            target_edge.forward_grudge_hidden = False
        elif is_neg and fwd_a < 0 and (before_hidden or before_a > -10):
            target_edge.forward_grudge_hidden = True
    else:
        before_a = rev_a
        before_hidden = target_edge.reverse_grudge_hidden
        rev_a = max(-100, min(100, rev_a + delta_affinity))
        rev_t = max(0, min(100, rev_t + delta_trust))
        if not secret:
            target_edge.reverse_grudge_hidden = False
        elif is_neg and rev_a < 0 and (before_hidden or before_a > -10):
            target_edge.reverse_grudge_hidden = True
    target_edge.forward_affinity = fwd_a
    target_edge.reverse_affinity = rev_a
    target_edge.forward_trust = fwd_t
    target_edge.reverse_trust = rev_t
    _sync_edge_summary(target_edge)
    if count_interaction:
        target_edge.interactions += 1
    if gossip:
        target_edge.last_gossip = gossip[:200]
    return target_edge


def reveal_directed_grudge(edges: list[RelationshipEdge], from_id: str, to_id: str) -> None:
    """v2.21: Mark `from_id -> to_id` sentiment as openly visible after a boycott, meal refusal, or public notice."""
    if from_id == to_id:
        return
    s, t = canonical_pair(from_id, to_id)
    for edge in edges:
        if edge.source_id == s and edge.target_id == t:
            if from_id == s:
                edge.forward_grudge_hidden = False
            else:
                edge.reverse_grudge_hidden = False
            return


def adjust_relationship(
    edges: list[RelationshipEdge],
    a: str,
    b: str,
    *,
    delta_affinity: int,
    delta_trust: int,
    gossip: str | None = None,
    count_interaction: bool = True,
) -> RelationshipEdge:
    """Update or create the canonical relationship edge symmetrically between `a` and `b`."""
    if a == b:
        raise ValueError("Cannot create self-relationship edge")
    s, t = canonical_pair(a, b)
    for edge in edges:
        if edge.source_id == s and edge.target_id == t:
            if edge.forward_affinity is not None or edge.reverse_affinity is not None:
                fwd_a = edge.forward_affinity if edge.forward_affinity is not None else edge.affinity
                rev_a = edge.reverse_affinity if edge.reverse_affinity is not None else edge.affinity
                edge.forward_affinity = max(-100, min(100, fwd_a + delta_affinity))
                edge.reverse_affinity = max(-100, min(100, rev_a + delta_affinity))
            else:
                edge.affinity = max(-100, min(100, edge.affinity + delta_affinity))
            if edge.forward_trust is not None or edge.reverse_trust is not None:
                fwd_t = edge.forward_trust if edge.forward_trust is not None else edge.trust
                rev_t = edge.reverse_trust if edge.reverse_trust is not None else edge.trust
                edge.forward_trust = max(0, min(100, fwd_t + delta_trust))
                edge.reverse_trust = max(0, min(100, rev_t + delta_trust))
            else:
                edge.trust = max(0, min(100, edge.trust + delta_trust))
            edge.forward_grudge_hidden = False
            edge.reverse_grudge_hidden = False
            _sync_edge_summary(edge)
            if count_interaction:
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
        hostilityTier=hostility_tier_for_affinity(new_aff),  # type: ignore[arg-type]
        interactions=1 if count_interaction else 0,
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


def tick_villager_needs(villager: VillagerState, minutes_delta: int, *, tick_index: int = 0) -> None:
    """Deterministically update villager needs with realistic v2.2/v2.26 circadian physiology, clamped to [0, 100].

    - SLEEPING restores energy cleanly to 100, floors hunger >= 45, gently refreshes inspiration toward 30,
      and softly drifts social toward 45 so villagers don't stay permanently pinned at 100.
    - EATING restores hunger rapidly (+14/step) & gently recovers energy.
    - WORKING drains energy & hunger naturally across an 18h day; with `step == 1` (8-min ticks), uses
      `tick_index` modulo pacing so inspiration drains -1/3 ticks and social drains -1/2 ticks (no integer
      floor collapse).
    - SOCIALIZING restores social (+2/step) & inspiration (+1/2 ticks at `step == 1`, fixing `1 // 2 == 0`);
      REFLECTING restores inspiration (+2/step) & calm energy.
    """
    if minutes_delta <= 0:
        return
    step = max(1, minutes_delta)
    n = villager.needs
    if villager.activity == ActivityType.SLEEPING:
        n.energy = clamp_need(n.energy + step * 3)
        if n.hunger > SLEEP_HUNGER_FLOOR:
            n.hunger = max(SLEEP_HUNGER_FLOOR, n.hunger - max(1, step // 4))
        # v2.26 BUG-V225-01 / REAL-V225-01: Gently refresh inspiration toward 30 during sleep &
        # drift social softly toward 45 so villagers don't stay pinned at I=0 or S=100 overnight.
        if n.inspiration < 30:
            insp_rest = 1 if (step == 1 and tick_index % 4 == 0) else (step // 4)
            n.inspiration = min(30, n.inspiration + insp_rest)
        if n.social > 45:
            soc_drift = 1 if (step == 1 and tick_index % 6 == 0) else (step // 6)
            n.social = max(45, n.social - soc_drift)
    elif villager.activity == ActivityType.EATING:
        # v2.14/v2.15: Tiered EATING recovery so wealth visibly affects nourishment (+14 full / +8 modest / +4 broke).
        has_food = any(
            villager.inventory.get(fid, 0) > 0
            for fid in ("hearth_stew", "river_trout", "rosemary_sourdough", "wild_berries")
        )
        own_eatery = (
            villager.id in ("nora-innkeeper", "clara-baker") and villager.current_zone == villager.work_zone
        )
        if has_food or own_eatery or villager.gold >= 25:
            h_rate, e_rate = 14, 2
        elif villager.gold >= 12:
            h_rate, e_rate = 8, 1
        else:
            h_rate, e_rate = 4, 1
        n.hunger = clamp_need(n.hunger + step * h_rate)
        n.energy = clamp_need(n.energy + step * e_rate)
    elif villager.activity == ActivityType.SOCIALIZING:
        n.social = clamp_need(n.social + max(1, step * 2))
        insp_gain = (1 if tick_index % 3 == 0 else 0) if step == 1 else max(1, step // 3)
        n.inspiration = clamp_need(n.inspiration + insp_gain)
        n.energy = clamp_need(n.energy - max(1, step // 3))
        n.hunger = clamp_need(n.hunger - (step // 4))
    elif villager.activity == ActivityType.REFLECTING:
        n.inspiration = clamp_need(n.inspiration + max(1, step))
        n.energy = clamp_need(n.energy + max(1, step // 2))
        n.hunger = clamp_need(n.hunger - (step // 4))
    elif villager.activity == ActivityType.WORKING:
        n.energy = clamp_need(n.energy - max(1, (step + 1) // 2))
        n.hunger = clamp_need(n.hunger - max(1, step // 3))
        soc_drain = (1 if tick_index % 2 == 0 else 0) if step == 1 else max(1, (step + 1) // 2)
        insp_drain = (1 if tick_index % 2 == 0 else 0) if step == 1 else max(1, (step + 1) // 2)
        n.social = clamp_need(n.social - soc_drain)
        n.inspiration = clamp_need(n.inspiration - insp_drain)
    elif villager.activity == ActivityType.SHOPPING:
        n.energy = clamp_need(n.energy - max(1, step // 4))
        n.hunger = clamp_need(n.hunger - (step // 4))
        n.social = clamp_need(n.social + (1 if tick_index % 4 == 0 else 0))
    else:
        n.energy = clamp_need(n.energy - max(1, step // 4))
        n.hunger = clamp_need(n.hunger - (step // 4))

    # v2.10/v2.14: Immediate physiological mood sync prevents hungry/exhausted-yet-positive lag!
    if n.hunger <= 20 and villager.mood.lower() not in {
        "hungry", "exhausted", "angry", "frustrated", "bitter", "stressed", "defiant", "guarded", "tense",
    }:
        villager.mood = "hungry"
        villager.emotion_valence = min(villager.emotion_valence, -15)
    elif n.energy <= 20 and villager.activity != ActivityType.SLEEPING and villager.mood.lower() not in {
        "hungry", "exhausted", "angry", "frustrated", "bitter", "stressed", "defiant", "guarded", "tense",
    }:
        villager.mood = "exhausted"
        villager.emotion_valence = min(villager.emotion_valence, -12)


def maybe_apply_need_detour(
    villager: VillagerState,
    cur_min: int,
    *,
    total_minute: int | None = None,
) -> tuple[bool, str | None]:
    """Trigger organic hunger/fatigue detours if a villager's needs dip critically low."""
    if villager.activity == ActivityType.SLEEPING or cur_min >= 1380:
        return False, None
    current_block = active_schedule_block(villager, cur_min)

    now_total = cur_min if total_minute is None else total_minute
    # v2.10 BUG-V29-03: Emergency hunger (<= 22) overrides even adapted Festival/Socializing blocks so villagers never starve!
    if (
        villager.needs.hunger <= 22
        and current_block.activity != ActivityType.EATING
        and (now_total - villager.last_hunger_detour_minute) >= HUNGER_DETOUR_COOLDOWN_MINS
    ):
        target_zone = ZoneId.BAKERY if cur_min < 960 else ZoneId.INN
        mutation = ScheduleMutation(
            startMinute=cur_min,
            endMinute=min(1440, cur_min + 45),
            zoneId=target_zone,
            activity=ActivityType.EATING,
            description=f"Stopping by {ZONE_BY_ID[target_zone].name} for a quick bite",
            reason="Low hunger — grabbing warm food",
        )
        updated, applied = apply_same_day_schedule_mutation(
            villager.schedule, mutation, cur_min, absorb_leading_sliver=True
        )
        if applied:
            villager.schedule = updated
            villager.path = []
            villager.last_hunger_detour_minute = now_total
            return True, mutation.reason

    # v2.15/v2.17: Emergency exhaustion (<= 16) overrides adapted blocks so long walks across 40x30 don't hit energy=0.
    if villager.needs.energy <= 16 and current_block.activity != ActivityType.SLEEPING:
        mutation = ScheduleMutation(
            startMinute=cur_min,
            endMinute=min(1440, cur_min + 60),
            zoneId=villager.home_zone,
            activity=ActivityType.SLEEPING,
            description=f"Taking an emergency restorative nap at {ZONE_BY_ID[villager.home_zone].name}",
            reason="Critical exhaustion — resting immediately",
        )
        updated, applied = apply_same_day_schedule_mutation(
            villager.schedule, mutation, cur_min, absorb_leading_sliver=True
        )
        if applied:
            villager.schedule = updated
            villager.path = []
            return True, mutation.reason

    if current_block.is_adapted:
        return False, None

    if villager.needs.energy <= 15:
        mutation = ScheduleMutation(
            startMinute=cur_min,
            endMinute=min(1440, cur_min + 60),
            zoneId=villager.home_zone,
            activity=ActivityType.SLEEPING,
            description=f"Taking a restorative nap at {ZONE_BY_ID[villager.home_zone].name}",
            reason="Low energy — resting briefly",
        )
        updated, applied = apply_same_day_schedule_mutation(
            villager.schedule, mutation, cur_min, absorb_leading_sliver=True
        )
        if applied:
            villager.schedule = updated
            villager.path = []
            return True, mutation.reason

    return False, None


def compute_weather_transition(day: int, game_minute: int) -> WeatherState:
    """Deterministic balanced weather with v2.10 multi-day regional weather fronts (~60% pleasant days)."""
    day_mod = ((day - 1) % 10) + 1
    quarter = game_minute // 360
    front_name: str | None = None
    front_days_remaining = 0

    if day_mod in (2, 3):
        front_name = "Golden Harvest Sunburst"
        front_days_remaining = 4 - day_mod
        condition = WeatherType.SUNNY if quarter in (1, 2) else WeatherType.BREEZY
    elif day_mod in (5, 6):
        front_name = "Silver Creek Mist"
        front_days_remaining = 7 - day_mod
        condition = WeatherType.FOG if quarter in (0, 1) else WeatherType.BREEZY
    elif day_mod in (8, 9):
        front_name = "Autumn Gale Front"
        front_days_remaining = 10 - day_mod
        condition = WeatherType.THUNDERSTORM if (day_mod == 9 and quarter == 2) else WeatherType.RAIN
    else:
        cycle: tuple[WeatherType, ...] = (
            WeatherType.SUNNY,
            WeatherType.BREEZY,
            WeatherType.SUNNY,
            WeatherType.BREEZY,
            WeatherType.SUNNY,
            WeatherType.RAIN,
            WeatherType.BREEZY,
            WeatherType.SUNNY,
        )
        slot = ((day - 1) * 3 + quarter) % len(cycle)
        condition = cycle[slot]

    temp, base_desc = WEATHER_DESCRIPTIONS[condition]
    desc = f"[{front_name}] {base_desc}" if front_name else base_desc
    return WeatherState(
        condition=condition,
        temperatureC=temp,
        description=desc[:160],
        changedAtMinute=game_minute,
        nextChangeMinute=min(1440, (quarter + 1) * 360),
        frontName=front_name,
        frontDaysRemaining=front_days_remaining,
    )


def apply_weather_shelter(villager: VillagerState, weather: WeatherState, cur_min: int) -> bool:
    """Reroute awake villagers sheltering indoors during RAIN or THUNDERSTORM without leaving <15m slivers."""
    if weather.condition not in (WeatherType.RAIN, WeatherType.THUNDERSTORM):
        return False
    block = active_schedule_block(villager, cur_min)
    if block.activity in (ActivityType.SLEEPING, ActivityType.EATING) or block.zone_id not in OUTDOOR_ZONES:
        return False
    if cur_min >= 1410 or (block.end_minute - cur_min) < 15:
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
    updated, applied = apply_same_day_schedule_mutation(
        villager.schedule, mutation, cur_min, absorb_leading_sliver=True
    )
    if applied:
        villager.schedule = updated
        villager.path = []
    return applied


def create_scheduled_festival_event(day: int) -> WorldEvent | None:
    """Return varied rotating village events across days (v2.3 — no repetitive Lantern Festival every 2 days)."""
    if day < 2:
        return None
    even_rotation: tuple[tuple[str, str, str, str, ZoneId, int, int], ...] = (
        (
            "lantern",
            "Willowbrook Lantern Festival",
            "Villagers gather in Town Square at dusk with warm lanterns, pastries, and stories.",
            "FESTIVAL",
            ZoneId.TOWN_SQUARE,
            1080,
            1260,
        ),
        (
            "artisan-fair",
            "Artisan Craft & Barter Fair",
            "Blacksmiths, bakers, herbalists, and bookbinders showcase handmade wares in Town Square.",
            "MERCHANT",
            ZoneId.TOWN_SQUARE,
            600,
            840,
        ),
        (
            "storytelling",
            "Whispering Park Storytelling Night",
            "Owen and Mei host an intimate evening of village folklore, herbal tea, and acoustic melodies.",
            "FESTIVAL",
            ZoneId.PARK,
            1080,
            1240,
        ),
        (
            "cider-market",
            "Mid-Season Harvest & Cider Market",
            "Tariq, Clara, and Nora set up festive stalls of fresh berries, warm loaves, and spiced stew.",
            "MERCHANT",
            ZoneId.TOWN_SQUARE,
            540,
            780,
        ),
        (
            "council-feast",
            "Willowbrook Civic Council & Hearth Feast",
            "Neighbors gather at Lantern Inn to debate village zoning, fair pricing, and shared prosperity over stew.",
            "FESTIVAL",
            ZoneId.INN,
            1080,
            1260,
        ),
    )
    if day % 2 == 0:
        slug, title, desc, kind, zone, start_m, end_m = even_rotation[((day // 2) - 1) % len(even_rotation)]
        return WorldEvent(
            eventId=f"evt-{slug}-day-{day}",
            title=title,
            description=desc,
            kind=kind,  # type: ignore[arg-type]
            zoneId=zone,
            day=day,
            startMinute=start_m,
            endMinute=end_m,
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
    day_weather_counts: dict[WeatherType, int] | None = None,
    villager_names: dict[str, str] | None = None,
    extra_highlights: list[str] | None = None,
    day_dialogue_count: int | None = None,
) -> ChronicleEdition:
    """Synthesize the deterministic morning edition of The Willowbrook Chronicle (v2.14 day-filtered)."""
    # Only include events & dialogue that actually occurred on `day` (never ring-buffer cap 40!)
    day_events = [e for e in active_events if e.day == day]
    day_turns = [t for t in recent_dialogue if t.game_day in (None, day)]
    day_bulletins = [p for p in bulletin_board if p.day == day]
    highlights: list[str] = []
    if day_events:
        top_evt = day_events[-1]
        highlights.append(f"Village Event: {top_evt.title} at {ZONE_BY_ID[top_evt.zone_id].name}.")
    if day_turns:
        sample = day_turns[-1]
        highlights.append(f"Overheard: {friendly_entity_name(sample.speaker_name, villager_names)} said \"{sample.text[:90]}\"")
    if day_bulletins or bulletin_board:
        latest_post = (day_bulletins or bulletin_board)[-1]
        author_label = friendly_entity_name(latest_post.author, villager_names)
        highlights.append(f"Bulletin Notice: \"{latest_post.title}\" posted by {author_label}.")
    strongest = sorted(relationships, key=lambda e: e.affinity, reverse=True)
    if strongest:
        top_rel = strongest[0]
        src_name = friendly_entity_name(top_rel.source_id, villager_names)
        dst_name = friendly_entity_name(top_rel.target_id, villager_names)
        highlights.append(
            f"Warmest Bond: {src_name} & {dst_name} ({top_rel.label}, affinity {top_rel.affinity})."
        )
    for extra in (extra_highlights or [])[:2]:
        if extra and extra not in highlights:
            highlights.append(extra[:180])
    if not highlights:
        highlights.append("A peaceful day unfolded across Willowbrook's twelve quarters.")

    # Select dominant/notable daytime weather instead of midnight snapshot weather
    dominant_condition = weather.condition
    if day_weather_counts:
        notable_priority = (WeatherType.THUNDERSTORM, WeatherType.RAIN, WeatherType.FOG)
        notable = [w for w in notable_priority if day_weather_counts.get(w, 0) >= 3]
        if notable:
            dominant_condition = notable[0]
        else:
            dominant_condition = max(day_weather_counts.items(), key=lambda kv: kv[1])[0]
    dominant_temp, _ = WEATHER_DESCRIPTIONS[dominant_condition]

    headline = (
        f"Day {day} Edition: {day_events[-1].title} Lights Up Willowbrook"
        if day_events
        else f"Day {day} Edition: Market Trade, Village Debates & Daily Life"
    )
    dialogue_count = int(day_dialogue_count) if day_dialogue_count is not None else len(day_turns)
    notice_count = len(day_bulletins)
    active_notice_count = len(bulletin_board)
    exchange_word = "exchange" if dialogue_count == 1 else "exchanges"
    active_notice_word = "notice" if active_notice_count == 1 else "notices"
    summary = (
        f"Yesterday brought {dominant_condition.lower()} skies ({dominant_temp}C), "
        f"{dialogue_count} recorded {exchange_word}, {notice_count} new posted, and "
        f"{active_notice_count} active town {active_notice_word}."
    )
    return ChronicleEdition(
        day=day,
        headline=headline[:120],
        summary=summary[:500],
        highlights=highlights[:6],
        weatherSummary=f"{dominant_condition.title()} ({dominant_temp}C)",
        dialogueCount=dialogue_count,
        style="STANDARD",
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
            action="history",
            method="GET",
            endpoint="/api/v1/agent/history",
            description="Export structured dialogue, schedule adaptations, events, beliefs, and Chronicle history for analysis.",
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
            action="buy",
            method="POST",
            endpoint="/api/v1/world/market/buy",
            description="Buy goods from a villager using gold coins at live market prices.",
            examplePayload={"villagerId": first_villager, "itemId": available_item, "quantity": 1},
        ),
        AgentAffordance(
            action="sell",
            method="POST",
            endpoint="/api/v1/world/market/sell",
            description="Sell goods from your inventory to a villager for gold coins.",
            examplePayload={"villagerId": first_villager, "itemId": available_item, "quantity": 1},
        ),
        AgentAffordance(
            action="mediate_conflict",
            method="POST",
            endpoint="/api/v1/world/conflicts/conflict-major-zoning/mediate",
            description="Mediate or take a side in an active village conflict (compromise | side_a | side_b).",
            examplePayload={"stance": "compromise", "note": "Keep markets lively until 20:00 and quiet hours after!"},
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
