"""v2.4 Civic Dynamics Engine: Dynamic Reset Scenarios, Holistic Emotions, Behavior Detours,
Conflict<->Relationship Coupling, OPEN_CONFLICT Crises, Trade Boycotts/Discounts & Democratic Town Votes."""

from __future__ import annotations

import re
import secrets
import uuid
from typing import Any, Literal

from world_sim.living_world import (
    ITEM_BY_ID,
    ITEM_CATALOG,
    adjust_directed_relationship,
    adjust_relationship,
    apply_valence_boost,
    canonical_pair,
    clamp_need,
    friendly_entity_name,
    get_directed_affinity,
    lookup_directed_affinity,
    lookup_directed_trust,
    reveal_directed_grudge,
    truncate_clean,
)
from world_sim.models import (
    ActivityType,
    AlliancePact,
    BulletinPost,
    CooperativeProject,
    HarvestFairResult,
    MarketState,
    RelationshipEdge,
    ScheduleMutation,
    StewardTerm,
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
POLICY_DURATION_DAYS = 10
MAX_STACKED_POLICY_DELTA = 0.20

BindingPolicyCode = Literal[
    "PRICE_CAP",
    "PRICE_FLOOR",
    "STALL_TOLL_SHARE",
    "SHARED_RESOURCE_QUOTA",
    "PEACE_ACCORD_TRUCE",
    "RUMOR_ACCOUNTABILITY",
    "COMPROMISE_MODERATE",
]

_ITEM_SHORT_KEYWORDS: dict[str, tuple[str, ...]] = {
    "rosemary_sourdough": ("sourdough", "loaf", "bread", "bakery"),
    "hearth_stew": ("stew", "hearth", "supper"),
    "river_trout": ("trout", "fish"),
    "wild_berries": ("berries", "berry"),
    "chamomile_tea": ("chamomile", "tea", "herb", "botanical"),
    "iron_hinges": ("hinges", "hinge", "ironwork", "iron", "forge"),
    "oak_planks": ("planks", "plank", "timber", "oak", "lumber"),
    "linen_cloaks": ("cloaks", "cloak", "linen", "textile", "loom"),
    "glazed_lanterns": ("lanterns", "lantern", "kiln", "pottery", "ceramic"),
    "starlight_almanac": ("almanac", "book", "archive", "starlight"),
}


_PLACE_NAMES_TO_STRIP: tuple[str, ...] = (
    "starlight library",
    "starlight square",
    "lantern inn",
    "lantern canopy",
    "lantern hearth",
    "ember forge",
    "loom house",
    "whispering park",
    "willow creek",
    "town square",
    "harvest granary",
    "kiln-cart",
)

_PRICE_RELIEF_KEYWORDS: tuple[str, ...] = (
    "cap",
    "discount",
    "toll-free",
    "relief",
    "lower",
    "fair",
    "shopkeeper",
    "consumer",
    "parity",
    "grace",
    "barter",
    "affordable",
)
_PRICE_FLOOR_KEYWORDS: tuple[str, ...] = (
    "floor",
    "premium",
    "markup",
    "margin",
    "raise",
    "protect",
    "fee",
    "market-rate",
    "open market",
    "enforce",
    "prompt",
    "toll",
)


def extract_mentioned_item_ids(text: str) -> list[str]:
    """Return canonical item IDs referenced in a conflict title/description/label (order-preserving).

    v2.27 BUG-V226-05: Strips Willowbrook landmark/place names (e.g. 'Starlight Library', 'Lantern Inn')
    and matches short keywords on word boundaries so place names never trigger false item tags.
    """
    low_orig = text.lower()
    stripped = low_orig
    for place in _PLACE_NAMES_TO_STRIP:
        stripped = stripped.replace(place, " ")
    matched: list[str] = []
    for spec in ITEM_CATALOG:
        iid = spec.item_id
        if spec.name.lower() in low_orig or iid.replace("_", " ") in low_orig:
            matched.append(iid)
            continue
        if any(re.search(rf"\b{re.escape(kw)}\b", stripped) for kw in _ITEM_SHORT_KEYWORDS.get(iid, ())):
            matched.append(iid)
    return matched


def _label_relief_score(label: str) -> int:
    low = label.lower()
    score = 0
    if "toll-free" in low:
        score += 3
    elif "toll" in low:
        score -= 3
    for kw in _PRICE_RELIEF_KEYWORDS:
        if kw != "toll-free" and kw in low:
            score += 2
    for kw in _PRICE_FLOOR_KEYWORDS:
        if kw != "toll" and kw in low:
            score -= 2
    return score


def infer_price_relief_side(conflict: VillageConflict) -> Literal["side_a", "side_b"]:
    """v2.27 BUG-V226-01: Infer which side favors lower prices / consumer relief from side labels."""
    sa = _label_relief_score(conflict.side_a_label)
    sb = _label_relief_score(conflict.side_b_label)
    if sa > sb:
        return "side_a"
    if sb > sa:
        return "side_b"
    return "side_b"


def classify_conflict_binding_policy(
    conflict: VillageConflict,
    winner: Literal["side_a", "side_b", "compromise"],
    day: int,
) -> tuple[BindingPolicyCode, list[str], int]:
    """v2.26: Deterministically map a settled Town Council vote to a typed, expiring binding policy."""
    winning_label = (
        conflict.side_a_label
        if winner == "side_a"
        else (conflict.side_b_label if winner == "side_b" else "compromise")
    )
    affected = extract_mentioned_item_ids(f"{conflict.title} {conflict.description} {winning_label}")
    expires_day = day + POLICY_DURATION_DAYS
    if winner == "compromise":
        return "COMPROMISE_MODERATE", affected, expires_day

    low = winning_label.lower()
    if conflict.category == "RUMOR":
        return "RUMOR_ACCOUNTABILITY", affected, expires_day
    if conflict.category == "ZONING":
        return "PEACE_ACCORD_TRUCE", affected, expires_day
    if conflict.category == "RESOURCE":
        return "SHARED_RESOURCE_QUOTA", affected, expires_day

    # PRICING category — never impose a village-wide PRICE_CAP/PRICE_FLOOR on private debt/loan rows with no items
    title_low = conflict.title.lower()
    if "loan" in title_low or "debt" in title_low or "grace" in low or not affected:
        return ("STALL_TOLL_SHARE" if ("toll" in low and "toll-free" not in low) else "COMPROMISE_MODERATE"), affected, expires_day
    if "toll" in low and "toll-free" not in low:
        return "STALL_TOLL_SHARE", affected, expires_day
    if any(k in low for k in ("cap", "discount", "toll-free", "relief", "lower", "fair", "shopkeeper", "consumer", "inn")):
        return "PRICE_CAP", affected, expires_day
    if any(k in low for k in ("floor", "premium", "markup", "artisan", "guild", "margin", "raise", "protect", "fee")):
        return "PRICE_FLOOR", affected, expires_day
    return ("PRICE_CAP" if winner == "side_b" else "PRICE_FLOOR"), affected, expires_day


def resolve_policy_fields(
    conflict: VillageConflict,
) -> tuple[BindingPolicyCode | None, list[str], int | None]:
    """Return `(policy_code, affected_items, expires_day)`, backfilling legacy resolved conflicts cleanly."""
    if conflict.status not in ("RESOLVED", "COMPROMISED") or not conflict.policy_effect:
        return None, [], None
    if conflict.policy_code is not None:
        return conflict.policy_code, list(conflict.policy_affected_items), conflict.policy_expires_day
    base_day = conflict.resolved_day or conflict.created_day
    expires = conflict.policy_expires_day if conflict.policy_expires_day is not None else (base_day + POLICY_DURATION_DAYS)
    eff_low = conflict.policy_effect.lower()
    affected = extract_mentioned_item_ids(f"{conflict.title} {conflict.description} {conflict.policy_effect}")
    if "cap" in eff_low or "discount" in eff_low or "toll-free" in eff_low:
        return "PRICE_CAP", affected, expires
    if "floor" in eff_low or "premium" in eff_low:
        return "PRICE_FLOOR", affected, expires
    if conflict.winning_side in ("side_a", "side_b", "compromise"):
        code, items, _ = classify_conflict_binding_policy(conflict, conflict.winning_side, base_day)
        return code, items or affected, expires
    return "COMPROMISE_MODERATE", affected, expires


def is_policy_active(conflict: VillageConflict, day: int | None) -> bool:
    """Return True if a conflict carries a currently active (unexpired) binding policy."""
    code, _items, expires = resolve_policy_fields(conflict)
    if code is None:
        return False
    if day is not None and expires is not None and day > expires:
        return False
    return True


def has_active_policy(
    conflicts: list[VillageConflict],
    policy_code: BindingPolicyCode,
    day: int | None,
) -> bool:
    """Return True if any conflict has an active binding policy matching `policy_code`."""
    for c in conflicts:
        code, _items, expires = resolve_policy_fields(c)
        if code == policy_code and (day is None or expires is None or day <= expires):
            return True
    return False


def active_champion_ids(
    harvest_fair: HarvestFairResult | None,
    artisan_champion_id: str | None,
    artisan_champion_day: int | None,
    day: int,
) -> set[str]:
    """v2.26 (1A): Return villager IDs holding an active seasonal champion ribbon (10-day window)."""
    champs: set[str] = set()
    if harvest_fair is not None and 0 <= (day - harvest_fair.day) < 10:
        champs.add(harvest_fair.culinary_champion_id)
        champs.add(harvest_fair.artisan_champion_id)
    if artisan_champion_id and artisan_champion_day is not None and 0 <= (day - artisan_champion_day) < 10:
        champs.add(artisan_champion_id)
    return champs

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
                "sideAIds": ["clara-baker", "bram-blacksmith", "darius-carpenter"],
                "sideBIds": ["tariq-farmer", "nora-innkeeper", "mateo-fisher"],
                "tension": 46,
            },
            {
                "title": "Whispering Park Timber & Charcoal Quota",
                "description": (
                    "Bram and Darius want managed timber & charcoal harvesting near the park edge, "
                    "clashing with Mei, Owen, and Elena over protecting ancient willow groves and dye flora."
                ),
                "category": "ZONING",
                "sideALabel": "Permit Managed Timber Cuts",
                "sideBLabel": "Full Grove Sanctuary",
                "sideAIds": ["bram-blacksmith", "darius-carpenter"],
                "sideBIds": ["mei-herbalist", "owen-librarian", "elena-tailor"],
                "tension": 52,
            },
            {
                "title": "Evening Bread, Lanterns & Supper Rivalry",
                "description": (
                    "Clara and Priya want bustling lantern-lit dusk bakery stalls in Town Square, "
                    "while Nora and Mateo argue late square food stalls undercut Lantern Inn's trout & stew supper trade."
                ),
                "category": "RESOURCE",
                "sideALabel": "Open Dusk Lantern Stalls",
                "sideBLabel": "Protect Inn Supper Trade",
                "sideAIds": ["clara-baker", "priya-potter"],
                "sideBIds": ["nora-innkeeper", "mateo-fisher"],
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
            "darius-carpenter": ["Win the Willow Creek bridge rebuild contract via stall tolls", "Secure steady oak timber from managed park thinning"],
            "elena-tailor": ["Protect Whispering Park's botanical dye plants from logging", "Showcase woven linen cloaks at lively village fairs"],
            "mateo-fisher": ["Keep Town Square toll-free for dockside smoked trout sales", "Partner with Lantern Inn on evening river-trout suppers"],
            "priya-potter": ["Light up dusk Town Square stalls with glazed clay lanterns", "Grow Clay Kiln earnings for a double-chamber glaze kiln"],
        },
        "coreWants": {
            "clara-baker": ("Save 140g to fund a brick dusk-oven", "WEALTH", 140, None),
            "bram-blacksmith": ("Save 160g for high-efficiency forge bellows", "WEALTH", 160, None),
            "mei-herbalist": ("Keep Whispering Park sanctuary free of timber cuts", "PEACE", None, None),
            "owen-librarian": ("Save 130g to print the illustrated Willowbrook Almanac", "WEALTH", 130, None),
            "tariq-farmer": ("Save 135g from toll-free berry harvests", "WEALTH", 135, None),
            "nora-innkeeper": ("Save 150g through bustling Lantern Inn supper nights", "WEALTH", 150, None),
            "darius-carpenter": ("Save 155g to expand Timber Mill planing benches", "WEALTH", 155, None),
            "elena-tailor": ("Save 140g for fine botanical-dye looms", "WEALTH", 140, None),
            "mateo-fisher": ("Save 135g to build a cedar river skiff", "WEALTH", 135, None),
            "priya-potter": ("Save 145g for a double-chamber glaze kiln", "WEALTH", 145, None),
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
                "sideAIds": ["bram-blacksmith", "mei-herbalist", "elena-tailor"],
                "sideBIds": ["tariq-farmer", "clara-baker", "mateo-fisher"],
                "tension": 50,
            },
            {
                "title": "Lantern Inn Midnight Curfew vs. Quiet Study Hours",
                "description": (
                    "Owen and Elena demand a strict 21:00 acoustic curfew around the square and library, "
                    "while Nora, Bram, and Priya defend late-night hearth fellowship and lantern gatherings."
                ),
                "category": "ZONING",
                "sideALabel": "21:00 Quiet Curfew",
                "sideBLabel": "Late Hearth Hospitality",
                "sideAIds": ["owen-librarian", "elena-tailor"],
                "sideBIds": ["nora-innkeeper", "bram-blacksmith", "priya-potter"],
                "tension": 48,
            },
            {
                "title": "Willow Creek Runoff & Mill Sawdust Dispute",
                "description": (
                    "Mateo and Tariq accuse Darius's Timber Mill and Priya's Clay Kiln of muddying Willow Creek, "
                    "while Darius insists strict river filters would stall village construction."
                ),
                "category": "RESOURCE",
                "sideALabel": "Strict Creek Protections",
                "sideBLabel": "Unrestricted Mill & Kiln",
                "sideAIds": ["mateo-fisher", "tariq-farmer"],
                "sideBIds": ["darius-carpenter", "priya-potter"],
                "tension": 47,
            },
        ],
        "coreInterests": {
            "clara-baker": ["Keep flexible bakery pricing to move fresh loaves fast", "Stock ripe Wild Meadow Berries every morning"],
            "bram-blacksmith": ["Establish a craft guild charter defending ironwork value", "Enjoy lively late-night stew & conversation at Lantern Inn"],
            "mei-herbalist": ["Uphold herbalist quality standards through the craft guild", "Back Owen's verified archives against careless gossip"],
            "owen-librarian": ["Enforce 21:00 quiet study hours near Starlight Library", "Defend the accuracy and reputation of Starlight Almanacs"],
            "tariq-farmer": ["Resist rigid guild price floors that slow farm sales", "Earn fair recognition for practical farming wisdom"],
            "nora-innkeeper": ["Keep Lantern Inn open late for weary artisans", "Stock steady pantry supplies of berries and bread"],
            "darius-carpenter": ["Keep Timber Mill running without costly creek filter mandates", "Supply oak beams for village guild repairs"],
            "elena-tailor": ["Back the Artisan Guild Charter to protect fine woven cloaks", "Preserve quiet 21:00 evening hours near Loom House"],
            "mateo-fisher": ["Protect Willow Creek waters from mill sawdust and kiln runoff", "Sell freshly smoked river trout without guild price floors"],
            "priya-potter": ["Keep Clay Kiln firing freely without runoff restrictions", "Celebrate late-night lantern hospitality at Lantern Inn"],
        },
        "coreWants": {
            "clara-baker": ("Save 135g to expand Sunlit Bakery display stalls", "WEALTH", 135, None),
            "bram-blacksmith": ("Save 155g to establish the Artisans Guild Hall", "WEALTH", 155, None),
            "mei-herbalist": ("Save 125g for glass apothecary distillation jars", "WEALTH", 125, None),
            "owen-librarian": ("Preserve 21:00 quiet heritage & library reputation", "PEACE", None, None),
            "tariq-farmer": ("Save 130g for new berry trellises & irrigation", "WEALTH", 130, None),
            "nora-innkeeper": ("Save 145g to refurbish Lantern Inn's evening hearth", "WEALTH", 145, None),
            "darius-carpenter": ("Save 150g for hardwood joinery saws at Timber Mill", "WEALTH", 150, None),
            "elena-tailor": ("Save 140g for Guild-certified woven linen bolts", "WEALTH", 140, None),
            "mateo-fisher": ("Keep Willow Creek clear and thriving for river trout", "PEACE", None, None),
            "priya-potter": ("Save 145g for cobalt-glazed evening festival lanterns", "WEALTH", 145, None),
        },
    },
    {
        "arcId": "arc-autumn-stockpile-and-licensing",
        "conflicts": [
            {
                "title": "Winter Pantry Stockpile & Berry Rationing",
                "description": (
                    "Nora, Owen, and Elena urge setting aside communal winter reserves of berries, bread, and smoked trout, "
                    "while Clara, Tariq, and Mateo want unrestricted seasonal sales to maximize coin earnings."
                ),
                "category": "RESOURCE",
                "sideALabel": "Communal Reserve Quota",
                "sideBLabel": "Unrestricted Seasonal Sales",
                "sideAIds": ["nora-innkeeper", "owen-librarian", "elena-tailor"],
                "sideBIds": ["clara-baker", "tariq-farmer", "mateo-fisher"],
                "tension": 49,
            },
            {
                "title": "Apothecary Tea & Lantern Craft Licensing",
                "description": (
                    "Mei and Priya accuse Lantern Inn and Loom House of imitating their herbal teas and lantern glazes, "
                    "while Nora and Elena insist village hospitality and festival craft belong to everyone."
                ),
                "category": "PRICING",
                "sideALabel": "Exclusive Guild Licensing",
                "sideBLabel": "Open Village Recipes",
                "sideAIds": ["mei-herbalist", "priya-potter"],
                "sideBIds": ["nora-innkeeper", "elena-tailor"],
                "tension": 47,
            },
            {
                "title": "Town Square Forge & Timber Carts Cobblestone Wear",
                "description": (
                    "Owen, Clara, and Mateo complain Bram's iron wagons and Darius's timber carts are cracking Town Square "
                    "cobblestones right outside the bakery and library steps."
                ),
                "category": "ZONING",
                "sideALabel": "Reroute Heavy Supply Carts",
                "sideBLabel": "Direct Square Delivery Access",
                "sideAIds": ["owen-librarian", "clara-baker", "mateo-fisher"],
                "sideBIds": ["bram-blacksmith", "darius-carpenter"],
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
            "darius-carpenter": ["Keep direct timber wagon routes across Town Square", "Stock seasoned oak planks ahead of winter roof repairs"],
            "elena-tailor": ["Ensure winter stockpile reserves include warm linen cloaks", "Keep village craft recipes open for festival collaboration"],
            "mateo-fisher": ["Sell smoked river trout freely during autumn peak demand", "Protect Town Square cobbles from heavy timber and iron carts"],
            "priya-potter": ["Certify authentic Clay Kiln glaze work through licensing", "Grow ceramic lantern sales for winter evenings"],
        },
        "coreWants": {
            "clara-baker": ("Save 140g during unrestricted seasonal sales", "WEALTH", 140, None),
            "bram-blacksmith": ("Save 150g for tempered steel anvil upgrades", "WEALTH", 150, None),
            "mei-herbalist": ("Save 125g to certify Dewdrop Apothecary blends", "WEALTH", 125, None),
            "owen-librarian": ("Preserve square heritage and winter village security", "PEACE", None, None),
            "tariq-farmer": ("Save 135g from peak-season berry harvests", "WEALTH", 135, None),
            "nora-innkeeper": ("Keep Lantern Inn stocked with hearty winter provisions", "SUPPLY", None, "wild_berries"),
            "darius-carpenter": ("Save 155g for winter Timber Mill roofing orders", "WEALTH", 155, None),
            "elena-tailor": ("Save 140g weaving winter cloaks for the reserve", "WEALTH", 140, None),
            "mateo-fisher": ("Save 135g from brisk autumn smoked trout trade", "WEALTH", 135, None),
            "priya-potter": ("Save 145g to license signature Clay Kiln lanterns", "WEALTH", 145, None),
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
            "darius-carpenter": ("Keep Timber Mill stocked with Seasoned Oak Planks", "oak_planks"),
            "elena-tailor": ("Keep Loom House stocked with Woven Linen Cloaks", "linen_cloaks"),
            "mateo-fisher": ("Keep Willow Creek Dock stocked with Smoked River Trout", "river_trout"),
            "priya-potter": ("Keep Clay Kiln stocked with Glazed Clay Lanterns", "glazed_lanterns"),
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


def align_relationships_with_conflicts(
    relationships: list[RelationshipEdge],
    conflicts: list[VillageConflict],
) -> None:
    """v2.5/v2.14: Align starting/reset affinities with MAJOR conflicts (opponents strained/Rival, allies warm)."""
    opposing_counts: dict[tuple[str, str], int] = {}
    allied_pairs: set[tuple[str, str]] = set()
    for c in conflicts:
        if c.status in ("RESOLVED", "COMPROMISED"):
            continue
        for a in c.side_a_ids:
            for b in c.side_b_ids:
                if a != b:
                    pair = canonical_pair(a, b)
                    opposing_counts[pair] = opposing_counts.get(pair, 0) + 1
        for side in (c.side_a_ids, c.side_b_ids):
            for i, a in enumerate(side):
                for b in side[i + 1 :]:
                    if a != b:
                        allied_pairs.add(canonical_pair(a, b))

    opposing_pairs = set(opposing_counts.keys())
    # Opposing pairs take precedence: 1 conflict -> gently strained (0), 2+ conflicts -> Rival (-14)
    for pair, count in opposing_counts.items():
        a, b = pair
        target_aff = -14 if count >= 2 else 0
        target_trust = 18 if count >= 2 else 24
        edge = _find_edge(relationships, a, b)
        if edge is not None:
            if edge.affinity > target_aff:
                adjust_relationship(
                    relationships, a, b, delta_affinity=target_aff - edge.affinity, delta_trust=target_trust - edge.trust
                )
        else:
            adjust_relationship(
                relationships,
                a,
                b,
                delta_affinity=target_aff - 15,
                delta_trust=target_trust - 30,
                gossip="Standing on opposite sides of a village dispute",
            )
    for a, b in allied_pairs - opposing_pairs:
        edge = _find_edge(relationships, a, b)
        if edge is None:
            adjust_relationship(
                relationships, a, b, delta_affinity=23, delta_trust=18, gossip="Shared civic interests in Willowbrook"
            )
        elif edge.affinity < 38:
            adjust_relationship(relationships, a, b, delta_affinity=38 - edge.affinity, delta_trust=8)


# =============================================================================
# 2. Balanced Holistic Emotion Equilibrium Engine (v2.5 Mean-Reverting Calibration)
# =============================================================================

def compute_holistic_emotion(
    *,
    villager: VillagerState,
    conflicts: list[VillageConflict],
    relationships: list[RelationshipEdge],
    nearby_villager_ids: list[str] | None = None,
    recent_event_valence: int = 0,
    llm_mood_hint: str | None = None,
    weather_condition: str | None = None,
    villager_median_gold: float | None = None,
    nearby_villager_golds: dict[str, int] | None = None,
) -> tuple[str, int, list[str]]:
    """Derive balanced mood, valence (-100..+100), and drivers via mean-reverting equilibrium (no -100 spiral!)."""
    drivers: list[str] = []
    target = 0  # v2.11 BUG-V210-01: Neutral centered baseline preventing 79% positive proud drift

    # 1. Physiological needs (balanced positive & negative!)
    n = villager.needs
    if n.hunger <= 20:
        target -= 32
        drivers.append(f"Hungry ({n.hunger}/100)")
    elif n.hunger >= 65:
        target += 8
    if n.energy <= 20:
        target -= 26
        drivers.append(f"Exhausted ({n.energy}/100)")
    elif n.energy >= 65:
        target += 8
    if n.social <= 25:
        target -= 16
        drivers.append("Feeling isolated")
    elif n.social >= 65:
        target += 7
    if n.inspiration >= 65:
        target += 6

    if weather_condition in ("SUNNY", "BREEZY"):
        target += 5
    elif weather_condition in ("RAIN", "THUNDERSTORM"):
        target -= 12

    # 1b. v2.14/v2.31 Relative wealth-standing & inequality pressure (rebalanced to avoid chronic anger spiral)
    med_g = float(villager_median_gold) if villager_median_gold and villager_median_gold > 0 else 85.0
    if villager.gold <= 20 or villager.gold < med_g * 0.30:
        target -= 12
        drivers.append(f"Severe financial strain ({villager.gold}g)")
    elif villager.gold < 35 or villager.gold < med_g * 0.50:
        target -= 7
        drivers.append(f"Tight on coins ({villager.gold}g)")
    elif villager.gold >= 150 or villager.gold >= med_g * 1.75:
        target += 10
        drivers.append(f"Financially secure ({villager.gold}g)")

    if nearby_villager_golds and villager.gold < 50:
        for other_id, other_gold in nearby_villager_golds.items():
            if other_id != villager.id and other_gold >= max(120, villager.gold * 2.5):
                target -= 6
                drivers.append(f"Wealth gap envy near {friendly_entity_name(other_id)}")
                break

    # 1c. v2.29/v2.31 Physical workshop condition, clothing wear & mastery pride
    if villager.shop_condition < 50:
        target -= 10
        drivers.append(f"Shop needs repair ({villager.shop_condition}%)")
    elif villager.shop_condition >= 75 and villager.craft_mastery_tier in ("MASTER", "GRANDMASTER"):
        target += 6
        drivers.append(f"{villager.craft_mastery_tier.title()} craft pride")
    if villager.clothing_wear < 40:
        target -= 6
        drivers.append(f"Worn cloak/gear ({villager.clothing_wear}%)")

    # 2. Objective progress & frustration
    frustrated_wants = [w for w in villager.wants if w.status == "FRUSTRATED"]
    if frustrated_wants:
        target -= min(20, 12 * len(frustrated_wants))
        drivers.append(f"Frustrated: {frustrated_wants[0].title[:38]}")
    elif villager.wants:
        avg_sat = sum(w.satisfaction for w in villager.wants) / len(villager.wants)
        if avg_sat >= 65:
            target += 10
            drivers.append("Objectives thriving")

    # 3. Conflict pressure & OPEN_CONFLICT crises (bounded target — never compounds every hour!)
    worst_conflict: VillageConflict | None = None
    for c in conflicts:
        if c.status not in ("ACTIVE", "ESCALATING"):
            continue
        if villager.id in c.side_a_ids or villager.id in c.side_b_ids:
            if worst_conflict is None or c.tension > worst_conflict.tension:
                worst_conflict = c
    if worst_conflict is not None:
        if worst_conflict.tension >= OPEN_CONFLICT_TENSION_THRESHOLD:
            target -= 22
            drivers.append(f"OPEN CONFLICT: {worst_conflict.title[:30]}")
        elif worst_conflict.tension >= 75:
            target -= 12
            drivers.append(f"Escalating feud: {worst_conflict.title[:30]}")
        elif worst_conflict.tension >= 55:
            target -= 5

    # 4. Nearby Rival / Hostile or Friend / Close Friend presence (v2.31: cap total negative social drag at -24)
    nearby = nearby_villager_ids or []
    near_hostile = False
    near_rival = False
    near_close_friend = False
    social_neg_drag = 0
    for other_id in nearby:
        if other_id == villager.id:
            continue
        aff = lookup_directed_affinity(relationships, villager.id, other_id)
        if aff <= HOSTILE_AFFINITY_THRESHOLD:
            near_hostile = True
            social_neg_drag += 22
            drivers.append(f"Hostile enemy nearby ({friendly_entity_name(other_id)})")
        elif aff <= RIVAL_AFFINITY_THRESHOLD:
            near_rival = True
            social_neg_drag += 12
            drivers.append(f"Rival nearby ({friendly_entity_name(other_id)})")
        elif aff >= CLOSE_FRIEND_DISCOUNT_THRESHOLD:
            near_close_friend = True
            target += 16
            drivers.append(f"With close friend {friendly_entity_name(other_id)}")
        elif aff >= 35:
            target += 8
    target -= min(24, social_neg_drag)

    target = max(-90, min(90, target))
    # Mean-reverting smooth blend + instantaneous event impulse (eliminates -100 runaway!)
    blended = int(round(villager.emotion_valence * 0.55 + target * 0.45)) + int(recent_event_valence)
    if n.hunger <= 20:
        blended = min(blended, -15)
    if n.energy <= 20 and villager.activity != ActivityType.SLEEPING:
        # v2.14 BUG-V213-03: Never show mood='exhausted' with positive emotionValence!
        blended = min(blended, -12)
    elif near_hostile and worst_conflict and worst_conflict.tension >= OPEN_CONFLICT_TENSION_THRESHOLD:
        blended = min(blended, -28)
    valence = max(-100, min(100, blended))

    # Map valence + dominant driver into grounded, balanced emotional spectrum
    if n.hunger <= 20:
        mood = "hungry"
    elif n.energy <= 20 and villager.activity != ActivityType.SLEEPING:
        mood = "exhausted"
    elif (near_hostile and valence <= 5) or (worst_conflict and worst_conflict.tension >= OPEN_CONFLICT_TENSION_THRESHOLD and valence <= -25):
        mood = "angry" if valence <= -45 else "defiant"
        valence = min(valence, -8)
    elif valence <= -45:
        mood = "bitter"
    elif valence <= -22:
        mood = "frustrated" if (frustrated_wants or worst_conflict) else "stressed"
    elif valence <= -10:
        mood = "guarded" if (near_rival or worst_conflict) else "tense"
    elif valence >= 58:
        mood = "proud" if any("thriving" in d or "won" in d.lower() for d in drivers) else "delighted"
    elif valence >= 44:
        mood = "delighted"
    elif valence >= 26:
        mood = "warm" if near_close_friend else "hopeful"
    elif valence >= 6:
        mood = "content"
    else:
        mood = "thoughtful"

    # Respect an LLM mood hint ONLY when physiologically stable & aligned with holistic valence
    if llm_mood_hint and n.hunger > 20 and n.energy > 20:
        clean_hint = llm_mood_hint.strip().lower()[:32]
        hint_is_negative = clean_hint in NEGATIVE_MOODS or clean_hint in {"annoyed", "skeptical", "concerned", "wary", "tired"}
        if (valence <= -8 and hint_is_negative) or (valence >= 8 and not hint_is_negative):
            mood = clean_hint
        elif hint_is_negative and recent_event_valence <= -12 and valence <= 5:
            mood = clean_hint
            valence = min(valence, -4)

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
            and lookup_directed_affinity(relationships, villager.id, other.id) <= RIVAL_AFFINITY_THRESHOLD
        ]
        if enemies_here:
            enemy = enemies_here[0]
            aff = lookup_directed_affinity(relationships, villager.id, enemy.id)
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
    # v2.15 BUG-V214-01b: Skip extra hustle when tired, hungry, or already flush (>= 160g) so villagers don't burn out.
    frustrated_wealth = next(
        (w for w in villager.wants if w.category == "WEALTH" and w.status == "FRUSTRATED"),
        None,
    )
    if (
        frustrated_wealth is not None
        and villager.activity in (ActivityType.IDLE, ActivityType.SOCIALIZING)
        and villager.needs.energy >= 35
        and villager.needs.hunger >= 35
        and villager.gold < 160
    ):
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

def is_item_export_restricted_by_quota(
    conflicts: list[VillageConflict] | None,
    item_id: str,
    day: int | None = None,
) -> bool:
    """Return True if an active SHARED_RESOURCE_QUOTA binding council policy covers `item_id` (v2.29)."""
    for c in conflicts or ():
        if not is_policy_active(c, day):
            continue
        p_code, affected_items, _expires = resolve_policy_fields(c)
        if p_code == "SHARED_RESOURCE_QUOTA" and (not affected_items or item_id in affected_items):
            return True
    return False


def evaluate_trade_relationship_policy(
    *,
    buyer_id: str,
    seller_id: str,
    item_id: str,
    base_unit_price: int,
    conflicts: list[VillageConflict],
    relationships: list[RelationshipEdge],
    is_player_trade: bool = False,
    alliances: list[AlliancePact] | None = None,
    player_reputation: int = 50,
    day: int | None = None,
    base_item_price: int | None = None,
) -> tuple[bool, int, str | None]:
    """Return (allowed, adjusted_unit_price, policy_reason) linking conflicts & directed relationships to market trades."""
    # v2.15/v2.16/v2.26 (6A): Check the NPC's directed view of the counterparty (when Rowan sells to an NPC,
    # inspect buyer -> player rather than player -> buyer!).
    if is_player_trade and seller_id == "player":
        evaluator_id, counterparty_id = buyer_id, seller_id
    else:
        evaluator_id, counterparty_id = seller_id, buyer_id
    aff = lookup_directed_affinity(relationships, evaluator_id, counterparty_id)
    seller_trust = lookup_directed_trust(relationships, evaluator_id, counterparty_id)

    # 1. Hostile breakdown (<= -35): Full shop lockout/embargo for BOTH NPCs and Player!
    if aff <= HOSTILE_AFFINITY_THRESHOLD:
        return (
            False,
            base_unit_price,
            f"Embargoed! {friendly_entity_name(evaluator_id)} refuses all trade with hostile {friendly_entity_name(counterparty_id)} (affinity {aff}).",
        )

    # 2. Faction-wide OPEN_CONFLICT embargo between opposing sides
    # v2.22: High trust (Grudging Respect >= 55) or an active coalition softens a non-hostile
    # OPEN_CONFLICT lockout into a +15% tension surcharge instead of a full boycott.
    open_conflict_surcharge = False
    open_conflict_title: str | None = None
    in_same_coalition = any(
        buyer_id in a.member_ids and seller_id in a.member_ids for a in (alliances or [])
    )

    # 1b. v2.29 Coalition bloc embargo: if every member of seller's alliance views counterparty as rival/hostile
    #     and at least one member is outright HOSTILE (<= -35), the whole bloc refuses trade.
    if not in_same_coalition:
        for pact in alliances or ():
            if evaluator_id in pact.member_ids and counterparty_id not in pact.member_ids and len(pact.member_ids) >= 2:
                member_affs = [lookup_directed_affinity(relationships, mid, counterparty_id) for mid in pact.member_ids]
                if all(a <= RIVAL_AFFINITY_THRESHOLD for a in member_affs) and any(
                    a <= HOSTILE_AFFINITY_THRESHOLD for a in member_affs
                ):
                    return (
                        False,
                        base_unit_price,
                        f"Coalition Embargo ({pact.name}): bloc refuses trade with hostile {friendly_entity_name(counterparty_id)}.",
                    )

    for c in conflicts:
        if c.status == "ESCALATING" and c.tension >= OPEN_CONFLICT_TENSION_THRESHOLD:
            opposing = (buyer_id in c.side_a_ids and seller_id in c.side_b_ids) or (
                buyer_id in c.side_b_ids and seller_id in c.side_a_ids
            )
            if opposing:
                if seller_trust >= 55 or in_same_coalition:
                    open_conflict_surcharge = True
                    open_conflict_title = c.title
                    break
                return (
                    False,
                    base_unit_price,
                    f"OPEN CONFLICT embargo ({c.title}): {friendly_entity_name(evaluator_id)} refuses to trade with opposing faction member {friendly_entity_name(counterparty_id)}.",
                )

    # 2b. v2.29 Coalition solidarity tariff (+25%): if an ally of seller is in OPEN_CONFLICT with counterparty
    coalition_tariff = False
    coalition_tariff_reason: str | None = None
    if not in_same_coalition and not open_conflict_surcharge:
        for pact in alliances or ():
            if evaluator_id not in pact.member_ids or counterparty_id in pact.member_ids:
                continue
            ally_ids = [mid for mid in pact.member_ids if mid != evaluator_id]
            for c in conflicts:
                if c.status == "ESCALATING" and c.tension >= OPEN_CONFLICT_TENSION_THRESHOLD:
                    for aid in ally_ids:
                        if (counterparty_id in c.side_a_ids and aid in c.side_b_ids) or (
                            counterparty_id in c.side_b_ids and aid in c.side_a_ids
                        ):
                            coalition_tariff = True
                            coalition_tariff_reason = f"+25% coalition solidarity tariff ({pact.name} vs {c.title})"
                            break
                if coalition_tariff:
                    break
            if coalition_tariff:
                break

    # 3. NPC-to-NPC Rival Boycott (-10..-34) — v2.26 REAL-V225-01:
    #    - trust < 25: full lockout (unless allied)
    #    - 25 <= trust < 55: +20% rival caution surcharge (prevents 20-day total trade paralysis)
    #    - trust >= 55 (Grudging Respect) or coalition: normal trade
    rival_caution_surcharge = False
    if not is_player_trade and aff <= RIVAL_AFFINITY_THRESHOLD and not in_same_coalition:
        if seller_trust < 25:
            return (
                False,
                base_unit_price,
                f"Trade Boycott: {friendly_entity_name(seller_id)} refused to sell to Rival {friendly_entity_name(buyer_id)} (affinity {aff}, trust {seller_trust}).",
            )
        if seller_trust < 55:
            rival_caution_surcharge = True

    # 4. Price adjustments: tension/rival surcharges, close-friend discount, Rowan credibility & typed policies
    multiplier = 1.0
    reason: str | None = None
    if open_conflict_surcharge:
        multiplier += 0.15
        bond_lbl = "coalition pact" if in_same_coalition else f"Grudging Respect (trust {seller_trust})"
        reason = f"+15% conflict-tension surcharge ({open_conflict_title}; honored via {bond_lbl})"
    elif coalition_tariff:
        multiplier += 0.25
        reason = coalition_tariff_reason
    elif rival_caution_surcharge:
        multiplier += 0.20
        reason = f"+20% rival caution surcharge (affinity {aff}, trust {seller_trust})"
    if is_player_trade:
        if aff <= RIVAL_AFFINITY_THRESHOLD:
            multiplier += 0.30
            reason = f"+30% Rival grudge surcharge (affinity {aff})"
        elif aff >= CLOSE_FRIEND_DISCOUNT_THRESHOLD:
            multiplier -= 0.15
            reason = f"-15% Close-Friend ally discount (affinity {aff})"
        elif player_reputation < 45 and aff < 20:
            # v2.26 (4A): Low-credibility stranger caution surcharge
            multiplier += 0.15
            reason = f"+15% low-credibility caution surcharge (reputation {player_reputation}/100)"

    # v2.26/v2.30 (B1): Apply active, unexpired typed binding conflict policies strictly to affected items
    # (never let an item-less private loan/debt dispute clamp every item in the village).
    policy_delta = 0.0
    for c in conflicts:
        if not is_policy_active(c, day):
            continue
        p_code, affected_items, _expires = resolve_policy_fields(c)
        if p_code is None:
            continue
        is_debt_row = "loan" in c.title.lower() or "debt" in c.title.lower()
        named_items = affected_items or extract_mentioned_item_ids(f"{c.title} {c.description}")
        applies_to_item = (item_id in named_items) or (
            not named_items and not is_debt_row and p_code in ("SHARED_RESOURCE_QUOTA", "COMPROMISE_MODERATE") and c.category == "RESOURCE"
        )
        if p_code == "PRICE_CAP" and applies_to_item:
            policy_delta -= 0.10
            reason = reason or f"Council policy ({p_code}): {(c.policy_effect or '')[:60]}"
        elif p_code == "PRICE_FLOOR" and applies_to_item:
            policy_delta += 0.10
            reason = reason or f"Council policy ({p_code}): {(c.policy_effect or '')[:60]}"
        elif p_code == "SHARED_RESOURCE_QUOTA" and applies_to_item:
            policy_delta -= 0.05
            reason = reason or f"Council policy ({p_code}): {(c.policy_effect or '')[:60]}"
        elif p_code == "COMPROMISE_MODERATE" and applies_to_item:
            policy_delta -= 0.05
            reason = reason or f"Council policy ({p_code}): {(c.policy_effect or '')[:60]}"
    multiplier += max(-MAX_STACKED_POLICY_DELTA, min(MAX_STACKED_POLICY_DELTA, policy_delta))

    adjusted_price = max(2, int(round(base_unit_price * multiplier)))
    # v2.29/v2.30: Hard PRICE_CAP (1.20x base) and PRICE_FLOOR (0.95x base) clamps on local trades (item-scoped).
    if base_item_price is not None and base_item_price > 0:
        has_cap = False
        has_floor = False
        for c in conflicts:
            if not is_policy_active(c, day):
                continue
            p_code, affected_items, _expires = resolve_policy_fields(c)
            if p_code not in ("PRICE_CAP", "PRICE_FLOOR"):
                continue
            named_items = affected_items or extract_mentioned_item_ids(f"{c.title} {c.description}")
            if item_id not in named_items:
                continue
            if p_code == "PRICE_CAP":
                has_cap = True
            elif p_code == "PRICE_FLOOR":
                has_floor = True
        if has_cap:
            adjusted_price = min(adjusted_price, max(2, int(round(base_item_price * 1.20))))
        if has_floor and not has_cap:
            adjusted_price = max(adjusted_price, max(2, int(round(base_item_price * 0.95))))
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
    alliances: list[AlliancePact] | None = None,
) -> list[WorldEvent]:
    """Update crisis_level (OPEN_CONFLICT >= 90), active consequences, crisis showdowns & hostile warning bulletins."""
    spawned_events: list[WorldEvent] = []
    market_mods: list[str] = []
    active_alliances = alliances or []

    def _is_protected_bond(a_id: str, b_id: str, edge_obj: RelationshipEdge | None) -> bool:
        if edge_obj is not None and edge_obj.trust >= 80:
            return True
        return any(a_id in pact.member_ids and b_id in pact.member_ids for pact in active_alliances)

    for c in conflicts:
        was_open = c.is_open_conflict
        if c.status in ("RESOLVED", "COMPROMISED"):
            c.crisis_level = "NORMAL"
            c.is_open_conflict = False
            c.open_conflict_since_day = None
        elif c.tension >= OPEN_CONFLICT_TENSION_THRESHOLD:
            c.crisis_level = "OPEN_CONFLICT"
            c.is_open_conflict = True
            c.status = "ESCALATING"
            if c.open_conflict_since_day is None:
                c.open_conflict_since_day = day
        elif c.tension >= 75:
            c.crisis_level = "ESCALATING"
            c.is_open_conflict = False
            c.open_conflict_since_day = None
        elif c.tension >= 55:
            c.crisis_level = "TENSE"
            c.is_open_conflict = False
            c.open_conflict_since_day = None
        else:
            c.crisis_level = "NORMAL"
            c.is_open_conflict = False
            c.open_conflict_since_day = None

        conseqs: list[str] = []
        if c.is_open_conflict:
            conseqs.append("🚨 OPEN CONFLICT: Faction-wide trade embargo active between Side A and Side B")
            # v2.26/v2.30 (6A/B4): Crisis Supply Shock is strictly scoped to disputed goods.
            if c.category in ("PRICING", "RESOURCE"):
                scope_lbl = "disputed goods"
                conseqs.append(f"📈 +25% Crisis Supply Shock on {scope_lbl}")
                market_mods.append(f"🚨 Crisis Shock (+25% {scope_lbl}): {c.title[:34]}")
            # v2.28/v2.31: Gradual erosion toward -4 (max -8/check, halved to -4 for allies or trust >= 80),
            # then -1/check down to -22 floor so opposing factions fray without locking 79% of the cast as rivals.
            for a in c.side_a_ids:
                for b in c.side_b_ids:
                    if a == b:
                        continue
                    edge = _find_edge(relationships, a, b)
                    if edge is None or edge.affinity > -4:
                        cur_a = edge.affinity if edge else 15
                        max_step = 4 if _is_protected_bond(a, b, edge) else 8
                        drop = min(max_step, cur_a - (-4))
                        adjust_relationship(
                            relationships,
                            a,
                            b,
                            delta_affinity=-drop,
                            delta_trust=-4,
                            gossip=f"Fractured bond during OPEN CONFLICT: {c.title[:60]}",
                        )
                    elif edge.affinity > -22:
                        adjust_relationship(relationships, a, b, delta_affinity=-1, delta_trust=-1)
            # Auto-spawn Public Showdown event once upon crossing into OPEN_CONFLICT!
            showdown_id = f"evt-crisis-{c.conflict_id}-d{day}"
            if not was_open and not any(e.event_id == showdown_id for e in active_events):
                evt = WorldEvent(
                    eventId=showdown_id,
                    title=truncate_clean(f"Public Showdown: {c.title}", 100),
                    description=truncate_clean(
                        f"Tensions boiled over into OPEN CONFLICT ({c.tension}/100)! "
                        "Opposing factions clash in Town Square — a Town Council Vote is urgently needed.",
                        240,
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
            conseqs.append("⚠️ Escalating tensions: opposing-faction bonds erode below Friend")
            # v2.28 BUG-V227-02: Gradual erosion toward 24 (max -10/check, halved to -5 for allies or trust >= 80)
            # instead of slamming 100 -> 24 (-76) in a single tick.
            for a in c.side_a_ids:
                for b in c.side_b_ids:
                    if a == b:
                        continue
                    edge = _find_edge(relationships, a, b)
                    if edge is not None and edge.affinity >= 30:
                        max_step = 3 if _is_protected_bond(a, b, edge) else 6
                        drop = min(max_step, edge.affinity - 24)
                        adjust_relationship(
                            relationships,
                            a,
                            b,
                            delta_affinity=-drop,
                            delta_trust=-4,
                            gossip=f"Strained friendship over {c.title[:60]}",
                        )
        if c.policy_effect and c.status in ("RESOLVED", "COMPROMISED") and is_policy_active(c, day):
            p_code, _p_items, p_exp = resolve_policy_fields(c)
            if c.policy_code is None and p_code is not None:
                c.policy_code = p_code
                c.policy_affected_items = _p_items
                c.policy_expires_day = p_exp
            exp_tag = f" (until D{p_exp})" if p_exp is not None else ""
            code_tag = f"[{p_code}] " if p_code else ""
            conseqs.append(f"🏛️ Binding Policy {code_tag}: {c.policy_effect}{exp_tag}")
            market_mods.append(f"🏛️ {code_tag}{c.policy_effect[:36]}{exp_tag}")
        if c.player_side:
            conseqs.append(f"🧭 Rowan stance: {c.player_side.replace('_', ' ').title()}")
        c.active_consequences = conseqs[:8]

    # Check for Hostile (<= -35) directed relationships -> surface embargoes & villager-authored public warning bulletin!
    hostile_posted_today = any(
        p.day == day and p.post_id.startswith("post-hostile-") for p in bulletin_board
    )
    for edge in relationships:
        fwd_aff = get_directed_affinity(edge, edge.source_id, edge.target_id)
        rev_aff = get_directed_affinity(edge, edge.target_id, edge.source_id)
        fwd_hostile = fwd_aff <= HOSTILE_AFFINITY_THRESHOLD
        rev_hostile = rev_aff <= HOSTILE_AFFINITY_THRESHOLD
        if fwd_hostile or rev_hostile:
            s_name = friendly_entity_name(edge.source_id)
            t_name = friendly_entity_name(edge.target_id)
            if fwd_hostile and rev_hostile:
                market_mods.append(f"🚫 Hostile Embargo: {s_name} ↔ {t_name} ({edge.affinity})")
                hostile_dirs: list[tuple[str, str, int]] = [(edge.source_id, edge.target_id, fwd_aff)]
            elif fwd_hostile:
                market_mods.append(f"🚫 Unilateral Embargo: {s_name} → {t_name} ({fwd_aff})")
                hostile_dirs = [(edge.source_id, edge.target_id, fwd_aff)]
            else:
                market_mods.append(f"🚫 Unilateral Embargo: {t_name} → {s_name} ({rev_aff})")
                hostile_dirs = [(edge.target_id, edge.source_id, rev_aff)]
            for author_id, target_id, dir_aff in hostile_dirs:
                if author_id in villagers and target_id != "player" and not hostile_posted_today:
                    a_name = friendly_entity_name(author_id)
                    tgt_name = friendly_entity_name(target_id)
                    # v2.14 BUG-V213-07: Deduplicate by target_id across a 3-day window so the board isn't spammed!
                    post_id = f"post-hostile-{author_id[:6]}-{target_id[:6]}-w{day // 4}"
                    target_recently_warned = any(
                        p.post_id.startswith("post-hostile-")
                        and (day - p.day) < 3
                        and f"Against {tgt_name}" in p.title
                        for p in bulletin_board
                    )
                    if not target_recently_warned and not any(p.post_id == post_id for p in bulletin_board):
                        hostile_posted_today = True
                        bulletin_board.append(
                            BulletinPost(
                                postId=post_id,
                                author=f"{a_name} ({villagers[author_id].role})",
                                title=truncate_clean(f"Public Warning: Embargo Against {tgt_name}", 80),
                                body=truncate_clean(
                                    f"Due to bitter disputes (affinity {dir_aff}), I am halting all trade with {tgt_name} "
                                    "until the Village Council restores fair terms.",
                                    280,
                                ),
                                zoneId=ZoneId.TOWN_SQUARE,
                                day=day,
                                gameMinute=game_minute,
                                readBy=[author_id],
                            )
                        )
                        if len(bulletin_board) > 20:
                            del bulletin_board[:-20]
                        # v2.21: Posting a public embargo bulletin reveals the grudge and stings target -> author!
                        reveal_directed_grudge(relationships, author_id, target_id)
                        adjust_directed_relationship(
                            relationships,
                            target_id,
                            author_id,
                            delta_affinity=-5,
                            delta_trust=-3,
                            gossip=f"{a_name} posted a public embargo warning against me",
                            count_interaction=False,
                        )
                        tgt_v = villagers.get(target_id)
                        if tgt_v is not None:
                            tgt_v.emotion_valence = max(-100, tgt_v.emotion_valence - 5)
                            note = f"{a_name} posted a public embargo warning against me on the Town Board."
                            tgt_v.known_gossip = [*tgt_v.known_gossip, note][-8:]
        elif edge.affinity <= RIVAL_AFFINITY_THRESHOLD and ("player" in (edge.source_id, edge.target_id)):
            other = edge.target_id if edge.source_id == "player" else edge.source_id
            market_mods.append(f"💸 +30% Rival Surcharge: {friendly_entity_name(other)} ({edge.affinity})")
        elif edge.affinity >= CLOSE_FRIEND_DISCOUNT_THRESHOLD and ("player" in (edge.source_id, edge.target_id)):
            other = edge.target_id if edge.source_id == "player" else edge.source_id
            market_mods.append(f"🤝 -15% Ally Discount: {friendly_entity_name(other)} (+{edge.affinity})")

    market.active_modifiers = market_mods[:12]
    return spawned_events


def thaw_peaceful_rivalries(
    relationships: list[RelationshipEdge],
    conflicts: list[VillageConflict],
) -> int:
    """v2.31: Gently thaw RIVAL (-34..-10) pairs (+2 affinity/day) when they share NO active opposing conflict."""
    opposing_pairs: set[frozenset[str]] = set()
    for c in conflicts:
        if c.status not in ("ACTIVE", "ESCALATING"):
            continue
        for a in c.side_a_ids:
            for b in c.side_b_ids:
                if a != b:
                    opposing_pairs.add(frozenset((a, b)))
    thawed = 0
    for edge in relationships:
        if edge.source_id == "player" or edge.target_id == "player":
            continue
        if frozenset((edge.source_id, edge.target_id)) in opposing_pairs:
            continue
        if HOSTILE_AFFINITY_THRESHOLD < edge.affinity <= RIVAL_AFFINITY_THRESHOLD:
            step = min(2, (RIVAL_AFFINITY_THRESHOLD + 2) - edge.affinity)
            if step > 0:
                adjust_relationship(
                    relationships,
                    edge.source_id,
                    edge.target_id,
                    delta_affinity=step,
                    delta_trust=0,
                    count_interaction=False,
                )
                thawed += 1
    return thawed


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
    alliances: list[AlliancePact] | None = None,
    convened_by_player: bool = True,
    player_reputation: int = 50,
) -> dict[str, Any]:
    """Execute realistic political lobbying (`side_a`/`side_b`) or a Democratic Town Meeting Vote (`compromise`)."""
    from world_sim.market_and_conflicts import apply_conflict_tension_delta

    prev_status_before_vote = conflict.status
    prev_winner_before_vote = conflict.winning_side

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
            note=f"Rowan lobbied for {backed_label}: {note}",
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
            if lookup_directed_affinity(relationships, vid, "player") >= 35 and len(backed_ids) < 3:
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
        p_aff = lookup_directed_affinity(relationships, vid, "player")
        p_trust = lookup_directed_trust(relationships, vid, "player")
        if in_a:
            opp_avg = sum(lookup_directed_affinity(relationships, vid, x) for x in conflict.side_b_ids) / max(1, len(conflict.side_b_ids))
            if conflict.tension <= 55 and opp_avg >= 55 and p_aff >= 20 and p_trust >= 45:
                choice, reason = "compromise", "open to fair middle ground with trusted mediator"
            else:
                choice, reason = "side_a", f"defending {conflict.side_a_label}"
        elif in_b:
            opp_avg = sum(lookup_directed_affinity(relationships, vid, x) for x in conflict.side_a_ids) / max(1, len(conflict.side_a_ids))
            if conflict.tension <= 55 and opp_avg >= 55 and p_aff >= 20 and p_trust >= 45:
                choice, reason = "compromise", "willing to settle amicably with trusted mediator"
            else:
                choice, reason = "side_b", f"defending {conflict.side_b_label}"
        else:
            # Neutral villager votes based on coalition alliance, affinity spread, wallet pressure & mediator trust!
            ally_choice: str | None = None
            ally_reason: str | None = None
            for pact in alliances or []:
                if vid in pact.member_ids:
                    a_allies = [m for m in pact.member_ids if m != vid and m in conflict.side_a_ids]
                    b_allies = [m for m in pact.member_ids if m != vid and m in conflict.side_b_ids]
                    if a_allies and not b_allies:
                        ally_choice = "side_a"
                        ally_reason = f"standing with {pact.name} coalition allies"
                        break
                    if b_allies and not a_allies:
                        ally_choice = "side_b"
                        ally_reason = f"standing with {pact.name} coalition allies"
                        break
            avg_a = sum(lookup_directed_affinity(relationships, vid, x) for x in conflict.side_a_ids) / max(1, len(conflict.side_a_ids))
            avg_b = sum(lookup_directed_affinity(relationships, vid, x) for x in conflict.side_b_ids) / max(1, len(conflict.side_b_ids))
            if ally_choice and ally_reason:
                choice, reason = ally_choice, ally_reason
            elif avg_a - avg_b >= 15 and conflict.tension >= 60:
                choice, reason = "side_a", f"aligned with friends on {conflict.side_a_label}"
            elif avg_b - avg_a >= 15 and conflict.tension >= 60:
                choice, reason = "side_b", f"aligned with friends on {conflict.side_b_label}"
            elif conflict.category == "PRICING" and v.gold < 45 and conflict.tension >= 60:
                choice = infer_price_relief_side(conflict)
                reason = f"strained purse ({v.gold}g) favors price relief"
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
        # v2.7 BUG-V26-02 / v2.25 BUG-V224-02: Cool formal Town Council compromises cleanly to <= 28,
        # and close repeat-compromise EMERGENT disputes as RESOLVED so they cannot flip-flop for weeks.
        repeat_emergent_compromise = conflict.scope == "EMERGENT" and (
            prev_status_before_vote == "COMPROMISED" or prev_winner_before_vote == "compromise"
        )
        conflict.tension = 12 if repeat_emergent_compromise else min(28, max(0, conflict.tension - 20))
        if convened_by_player and player_reputation >= 75:
            # v2.26 (4A): Trusted Pillar Rowan earns +1 extra peace tension drop on compromise
            conflict.tension = max(0, conflict.tension - 1)
        conflict.resolution_note = f"Town Council Compromise: {note}"[:200]
        conflict.status = "RESOLVED" if repeat_emergent_compromise else "COMPROMISED"
        conflict.resolved_day = day
        conflict.policy_effect = f"Balanced compromise adopted ({tallies['compromise']} compromise, {tallies['side_a']}A/{tallies['side_b']}B)"

    p_code, p_items, p_exp = classify_conflict_binding_policy(conflict, winner, day)
    conflict.policy_code = p_code
    conflict.policy_affected_items = p_items
    conflict.policy_expires_day = p_exp
    conflict.is_open_conflict = False
    conflict.crisis_level = "NORMAL"

    # Spawn live Town Square Council Vote event
    council_evt = WorldEvent(
        eventId=_uid(f"evt-vote-d{day}"),
        title=truncate_clean(f"Town Council Vote: {conflict.title}", 100),
        description=truncate_clean(f"Village majority decided: {conflict.policy_effect}.", 240),
        kind="FESTIVAL",
        zoneId=ZoneId.TOWN_SQUARE,
        day=day,
        startMinute=game_minute,
        endMinute=min(1440, game_minute + 60),
        createdBy="town-council",
        active=True,
    )
    active_events.append(council_evt)

    # Update EVERY pair's relationships based on who voted with vs against whom + post-vote embargo cooling!
    vids = list(villagers.keys())
    for i, a in enumerate(vids):
        for b in vids[i + 1 :]:
            va, vb = raw_vote_choice.get(a, "compromise"), raw_vote_choice.get(b, "compromise")
            if va == vb:
                adjust_relationship(
                    relationships, a, b, delta_affinity=6, delta_trust=5, gossip=f"Voted together on {conflict.title}"
                )
            elif {va, vb} == {"side_a", "side_b"}:
                if winner == "compromise":
                    # Compromise vote thaws war-time hostility!
                    adjust_relationship(
                        relationships, a, b, delta_affinity=12, delta_trust=8, gossip=f"Reconciled via Council compromise on {conflict.title}"
                    )
                else:
                    cur_aff = _affinity_between(relationships, a, b)
                    # v2.26/v2.31: Softened opposing post-vote swing (-2, thaw +6 when already <= -20)
                    delta_a = 6 if cur_aff <= -20 else -2
                    adjust_relationship(
                        relationships, a, b, delta_affinity=delta_a, delta_trust=-1 if delta_a < 0 else 3, gossip=f"Council vote settled {conflict.title}"
                    )
            else:
                delta = 4 if winner == "compromise" else -2
                adjust_relationship(
                    relationships, a, b, delta_affinity=delta, delta_trust=2 if winner == "compromise" else -1
                )

    # Update objectives & Holistic Emotion States for every villager (GOOD consequences for winners, BAD for losers!)
    # v2.25 BUG-V224-01: Only shift Rowan ("player") relationships when Rowan convened the vote or actively lobbied;
    # autonomous Steward-convened votes must NOT grant passive +100/+100 while Rowan is AFK.
    player_involved_in_vote = convened_by_player or conflict.player_side in ("side_a", "side_b")
    for vid, v in villagers.items():
        v_choice = raw_vote_choice.get(vid, "compromise")
        if winner == "compromise":
            if player_involved_in_vote:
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
            if player_involved_in_vote:
                adjust_relationship(relationships, "player", vid, delta_affinity=10, delta_trust=7, gossip=f"Won Town Council vote on {conflict.title}")
            for w in v.wants:
                w.satisfaction = clamp_need(w.satisfaction + 25)
                if w.satisfaction >= 85 and w.tier == "EMERGENT":
                    w.status = "SATISFIED"
                elif w.status == "FRUSTRATED":
                    w.status = "ACTIVE"
            v.needs.inspiration = clamp_need(v.needs.inspiration + 10)
            compute_holistic_emotion(
                villager=v, conflicts=[conflict], relationships=relationships, recent_event_valence=38, llm_mood_hint="proud"
            )
        else:
            # Loser: objective frustration setback + bitter/resentful emotion + resentment toward player!
            if player_involved_in_vote:
                adjust_relationship(relationships, "player", vid, delta_affinity=-8, delta_trust=-6, gossip=f"Lost Town Council vote on {conflict.title}")
            for w in v.wants:
                w.satisfaction = clamp_need(w.satisfaction - 22)
                if w.satisfaction < 40:
                    w.status = "FRUSTRATED"
            v.needs.inspiration = clamp_need(v.needs.inspiration - 12)
            compute_holistic_emotion(
                villager=v, conflicts=[conflict], relationships=relationships, recent_event_valence=-36, llm_mood_hint="bitter"
            )
            if v.emotion_valence >= 0:
                v.emotion_valence = -18
                v.mood = "bitter"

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


# =============================================================================
# 6. v2.10 Reputation Equilibrium & Formal Village Coalitions / Alliances
# =============================================================================

def apply_daily_reputation_equilibrium(
    villagers: dict[str, VillagerState],
    relationships: list[RelationshipEdge],
) -> None:
    """v2.10 BUG-V29-02: Prevent reputation ceiling saturation via gentle daily mean-reversion & embargo drag."""
    hostile_counts: dict[str, int] = {vid: 0 for vid in villagers}
    for edge in relationships:
        if edge.affinity <= HOSTILE_AFFINITY_THRESHOLD:
            if edge.source_id in hostile_counts:
                hostile_counts[edge.source_id] += 1
            if edge.target_id in hostile_counts:
                hostile_counts[edge.target_id] += 1
    for vid, v in villagers.items():
        if v.reputation > 75:
            v.reputation = max(65, v.reputation - 2)
        if hostile_counts.get(vid, 0) >= 1:
            v.reputation = max(20, v.reputation - min(6, hostile_counts[vid] * 3))
        elif v.reputation < 35:
            # v2.27 REAL-V226-02: Gentle floor recovery (+1/day toward 35) when a villager has zero hostile edges
            v.reputation = min(35, v.reputation + 1)


_COALITION_NAMES: tuple[str, ...] = (
    "Willowbrook Artisan Guild Pact",
    "Lantern & Hearth Compact",
    "Creekside Mutual Aid Circle",
)


def maybe_dissolve_broken_alliances(
    *,
    villagers: dict[str, VillagerState],
    relationships: list[RelationshipEdge],
    alliances: list[AlliancePact],
    bulletin_board: list[BulletinPost],
    day: int,
    game_minute: int = 0,
) -> list[AlliancePact]:
    """v2.25 BUG-V224-04: Dissolve any AlliancePact whose members have turned hostile or lost trust."""
    if not alliances:
        return []
    dissolved: list[AlliancePact] = []
    remaining: list[AlliancePact] = []
    for pact in alliances:
        members = [m for m in pact.member_ids if m in villagers]
        broken_pair: tuple[str, str, int, int] | None = None
        for i in range(len(members)):
            for j in range(i + 1, len(members)):
                a, b = members[i], members[j]
                aff_ab = lookup_directed_affinity(relationships, a, b)
                aff_ba = lookup_directed_affinity(relationships, b, a)
                aff_avg = _affinity_between(relationships, a, b)
                trust_ab = lookup_directed_trust(relationships, a, b)
                trust_ba = lookup_directed_trust(relationships, b, a)
                min_aff = min(aff_ab, aff_ba, aff_avg)
                min_trust = min(trust_ab, trust_ba)
                if min_aff <= -20 or min_trust <= 20:
                    broken_pair = (a, b, min_aff, min_trust)
                    break
            if broken_pair is not None:
                break
        if broken_pair is None and len(members) >= 2:
            remaining.append(pact)
            continue
        dissolved.append(pact)
        if broken_pair is not None:
            a, b, min_aff, min_trust = broken_pair
            na = villagers[a].name
            nb = villagers[b].name
            bulletin_board.append(
                BulletinPost(
                    postId=_uid(f"post-ally-break-d{day}"),
                    author="Willowbrook Civic Council",
                    title=truncate_clean(f"💔 Pact Dissolved: {pact.name}", 80),
                    body=truncate_clean(
                        f"{na} and {nb} have formally ended the {pact.name} after bitter fallout "
                        f"(affinity {min_aff:+d}, trust {min_trust}). Coalition discounts & voting blocs are over.",
                        280,
                    ),
                    zoneId=ZoneId.TOWN_SQUARE,
                    day=day,
                    gameMinute=game_minute,
                    readBy=list(members),
                )
            )
            note = f"{pact.name} collapsed after fallout between {na} and {nb}!"
            for mid in members:
                villagers[mid].known_gossip = [*villagers[mid].known_gossip, note][-8:]
    if dissolved:
        alliances[:] = remaining
        if len(bulletin_board) > 20:
            del bulletin_board[:-20]
    return dissolved


def maybe_form_village_alliances(
    *,
    villagers: dict[str, VillagerState],
    relationships: list[RelationshipEdge],
    conflicts: list[VillageConflict],
    projects: list[CooperativeProject],
    alliances: list[AlliancePact],
    bulletin_board: list[BulletinPost],
    day: int,
    game_minute: int,
) -> AlliancePact | None:
    """v2.10 FEAT-V210-1: Form bounded (<= 3) village coalitions among Close Friends sharing civic causes."""
    if len(alliances) >= 3:
        return None
    already_allied = {mid for pact in alliances for mid in pact.member_ids}

    # Look for pairs of warm friends (affinity >= 58, trust >= 58) sharing a conflict side or completed project
    candidates: list[tuple[int, str, str, str]] = []
    for edge in relationships:
        a, b = edge.source_id, edge.target_id
        if a not in villagers or b not in villagers or a in already_allied or b in already_allied:
            continue
        if edge.affinity < 58 or edge.trust < 58:
            continue
        cause: str | None = None
        for c in conflicts:
            if c.status in ("ACTIVE", "ESCALATING") and (
                (a in c.side_a_ids and b in c.side_a_ids) or (a in c.side_b_ids and b in c.side_b_ids)
            ):
                cause = f"United stance on {c.title}"
                break
        if cause is None:
            for p in projects:
                if villagers[a].name in p.contributors and villagers[b].name in p.contributors:
                    cause = f"Co-builders of {p.title}"
                    break
        if cause is None and edge.affinity >= 68:
            cause = "Mutual craft solidarity & fair trade across Willowbrook"
        if cause is not None:
            candidates.append((edge.affinity + edge.trust, a, b, cause))

    if not candidates:
        return None
    candidates.sort(key=lambda x: -x[0])
    _, a, b, cause = candidates[0]
    members = [a, b]
    # Optionally invite a 3rd mutual friend (affinity >= 50 with both)
    for vid in villagers:
        if vid in members or vid in already_allied:
            continue
        if lookup_directed_affinity(relationships, vid, a) >= 50 and lookup_directed_affinity(relationships, vid, b) >= 50:
            members.append(vid)
            break

    used_names = {p.name for p in alliances}
    pact_name = next(
        (nm for nm in _COALITION_NAMES if nm not in used_names),
        f"Willowbrook Compact #{len(alliances) + 1}",
    )
    pact = AlliancePact(
        allianceId=_uid(f"ally-d{day}"),
        name=pact_name,
        memberIds=members,
        formedDay=day,
        sharedCause=cause[:140],
        discountPct=10,
    )
    alliances.append(pact)
    member_names = ", ".join(villagers[m].name for m in members)
    bulletin_board.append(
        BulletinPost(
            postId=f"post-ally-{pact.alliance_id[-6:]}-d{day}",
            author="Willowbrook Civic Council",
            title=truncate_clean(f"🤝 Coalition Formed: {pact.name}", 80),
            body=truncate_clean(
                f"{member_names} formed {pact.name} ({pact.shared_cause}) — sharing -10% ally trade terms and coordinated council votes.",
                280,
            ),
            zoneId=ZoneId.TOWN_SQUARE,
            day=day,
            gameMinute=game_minute,
            readBy=[],
        )
    )
    if len(bulletin_board) > 20:
        del bulletin_board[:-20]
    return pact


def are_coalition_allies(alliances: list[AlliancePact], a: str, b: str) -> bool:
    """Return True if `a` and `b` belong to the same active AlliancePact."""
    return any(a in p.member_ids and b in p.member_ids for p in alliances)


# =============================================================================
# 7. v2.11 Day 5 Village Steward Election (Coalition-Aware 10-Villager Vote)
# =============================================================================

_STEWARD_POLICY_BY_VILLAGER: dict[str, tuple[Literal["FAIR_TRADE_REBATE", "HARVEST_FESTIVAL_SPIRIT", "ARTISAN_APPRENTICE_GRANT"], str, str]] = {
    "clara-baker": ("HARVEST_FESTIVAL_SPIRIT", "Warm Hearth & Festival Charter", "+5 village inspiration & social cheer at gatherings"),
    "nora-innkeeper": ("HARVEST_FESTIVAL_SPIRIT", "Lantern Hospitality Accord", "+5 village inspiration & social cheer at gatherings"),
    "tariq-farmer": ("FAIR_TRADE_REBATE", "Fair Harvest Market Charter", "Balanced seasonal produce supply & fair square pricing"),
    "mateo-fisher": ("FAIR_TRADE_REBATE", "Creek & Market Fair-Trade Charter", "Balanced seasonal river & square trade harmony"),
    "mei-herbalist": ("HARVEST_FESTIVAL_SPIRIT", "Apothecary Wellness Charter", "+5 village calm, social warmth & herbal cheer"),
    "owen-librarian": ("ARTISAN_APPRENTICE_GRANT", "Guild Archive & Mastery Grant", "+1 bonus craft XP on every completed artisan sale"),
    "bram-blacksmith": ("ARTISAN_APPRENTICE_GRANT", "Master Forge & Craft Grant", "+1 bonus craft XP on every completed artisan sale"),
    "darius-carpenter": ("ARTISAN_APPRENTICE_GRANT", "Timber Guild Apprenticeship Grant", "+1 bonus craft XP on every completed artisan sale"),
    "elena-tailor": ("FAIR_TRADE_REBATE", "Loom & Craft Fair-Trade Charter", "Fair artisan trade & coalition solidarity"),
    "priya-potter": ("ARTISAN_APPRENTICE_GRANT", "Ceramicists & Kiln Mastery Grant", "+1 bonus craft XP on every completed artisan sale"),
}


def run_village_steward_election(
    *,
    villagers: dict[str, VillagerState],
    relationships: list[RelationshipEdge],
    alliances: list[AlliancePact],
    active_events: list[WorldEvent],
    bulletin_board: list[BulletinPost],
    day: int,
    game_minute: int,
    endorsed_candidate_id: str | None = None,
    player_reputation: int = 50,
) -> StewardTerm:
    """v2.11 FEAT-V211-1: Hold a coalition-aware 10-villager election among top 3 high-reputation candidates."""
    ranked = sorted(
        villagers.values(),
        key=lambda v: (v.reputation, v.craft_xp, v.gold, v.id),
        reverse=True,
    )
    candidates = [v.id for v in ranked[:3]]
    if endorsed_candidate_id and endorsed_candidate_id in villagers and endorsed_candidate_id not in candidates:
        candidates = [*candidates[:2], endorsed_candidate_id]

    tallies: dict[str, int] = {cid: 0 for cid in candidates}
    for vid in villagers:
        if vid in candidates:
            tallies[vid] += 1
            continue
        best_cid = candidates[0]
        best_score = -10**9
        for cid in candidates:
            score = lookup_directed_affinity(relationships, vid, cid) + (villagers[cid].reputation // 3)
            if are_coalition_allies(alliances, vid, cid):
                score += 25
            if endorsed_candidate_id == cid and lookup_directed_trust(relationships, vid, "player") >= 40:
                # v2.26 (4A): Scale endorsement sway by Rowan's credibility tier (+10 Low / +20 Steady / +30 Trusted)
                endorse_bonus = 30 if player_reputation >= 75 else (20 if player_reputation >= 45 else 10)
                score += endorse_bonus
            if score > best_score:
                best_score = score
                best_cid = cid
        tallies[best_cid] += 1

    winner_id = max(candidates, key=lambda cid: (tallies[cid], villagers[cid].reputation, villagers[cid].craft_xp))
    winner = villagers[winner_id]
    policy_code, policy_title, policy_effect = _STEWARD_POLICY_BY_VILLAGER.get(
        winner_id,
        ("ARTISAN_APPRENTICE_GRANT", "Willowbrook Guild Grant", "+1 bonus craft XP on artisan sales"),
    )
    # v2.27 REAL-V226-02: Cap civic award reputation bonus at 85 so repeat winners don't lock out the ballot forever
    if winner.reputation < 85:
        winner.reputation = min(85, winner.reputation + 8)
    apply_valence_boost(winner, 24)
    if winner.needs.hunger > 20 and winner.needs.energy > 20 and winner.emotion_valence >= 10:
        winner.mood = "proud"

    term = StewardTerm(
        stewardId=winner.id,
        stewardName=winner.name,
        electedDay=day,
        policyCode=policy_code,
        policyTitle=policy_title,
        policyEffect=policy_effect,
        voteTallies={villagers[k].name: v for k, v in tallies.items()},
        endorsedCandidateId=endorsed_candidate_id,
    )
    active_events.append(
        WorldEvent(
            eventId=_uid(f"evt-steward-d{day}"),
            title=truncate_clean(f"👑 Steward Inauguration: {winner.name}", 100),
            description=truncate_clean(
                f"{winner.name} was elected Willowbrook Steward ({tallies[winner_id]}/{len(villagers)} votes), enacting '{policy_title}'.",
                240,
            ),
            kind="FESTIVAL",
            zoneId=ZoneId.TOWN_SQUARE,
            day=day,
            startMinute=game_minute,
            endMinute=min(1440, game_minute + 75),
            createdBy="village-council",
            active=True,
        )
    )
    tally_str = ", ".join(f"{villagers[k].name}: {v}" for k, v in tallies.items())
    bulletin_board.append(
        BulletinPost(
            postId=f"post-steward-d{day}",
            author="Willowbrook Civic Council",
            title=truncate_clean(f"👑 Elected Village Steward: {winner.name}!", 80),
            body=truncate_clean(f"Day {day} Election ({tally_str}). {winner.name} enacted '{policy_title}': {policy_effect}.", 280),
            zoneId=ZoneId.TOWN_SQUARE,
            day=day,
            gameMinute=game_minute,
            readBy=[],
        )
    )
    if len(bulletin_board) > 20:
        del bulletin_board[:-20]
    return term


def maybe_run_autonomous_town_vote(
    *,
    conflicts: list[VillageConflict],
    relationships: list[RelationshipEdge],
    villagers: dict[str, VillagerState],
    active_events: list[WorldEvent],
    bulletin_board: list[BulletinPost],
    alliances: list[AlliancePact] | None,
    steward: StewardTerm | None,
    day: int,
    game_minute: int,
    last_autonomous_vote_day: int | None,
) -> tuple[VillageConflict | None, dict[str, Any] | None]:
    """v2.14 BUG-V213-02: Autonomously convene a Town Council vote when a crisis lingers >= 2 days at OPEN_CONFLICT.

    Capped at 1 autonomous vote per in-game day so locked-at-100 crises reach binding resolutions
    without player intervention, while applying realistic losing-faction resentment.
    """
    if game_minute < 660 or game_minute > 1200 or not villagers:
        return None, None
    if last_autonomous_vote_day is not None and last_autonomous_vote_day >= day:
        return None, None

    eligible = [
        c
        for c in conflicts
        if c.status in ("ACTIVE", "ESCALATING")
        and (
            (c.open_conflict_since_day is not None and (day - c.open_conflict_since_day) >= 2)
            or (c.open_conflict_since_day is None and c.tension >= 95 and (day - c.created_day) >= 3)
        )
    ]
    if not eligible:
        return None, None
    eligible.sort(key=lambda c: (c.open_conflict_since_day or c.created_day, -c.tension, c.conflict_id))
    target = eligible[0]

    convener = (
        villagers.get(steward.steward_id)
        if steward and steward.steward_id in villagers
        else max(villagers.values(), key=lambda v: (v.reputation, v.gold, v.id))
    )
    convener_name = convener.name if convener else "Village Council"
    res = execute_conflict_lobbying_or_town_vote(
        conflict=target,
        stance="compromise",
        note=f"Autonomous Town Council vote convened by {convener_name}",
        relationships=relationships,
        villagers=villagers,
        active_events=active_events,
        day=day,
        game_minute=game_minute,
        alliances=alliances,
        convened_by_player=False,
    )
    # Rowan did not trigger this vote; do not mark Rowan as mediator
    target.player_side = None
    target.open_conflict_since_day = None

    # Losing-faction resentment so decisive votes leave realistic lingering tension
    if target.winning_side in ("side_a", "side_b"):
        winners = target.side_a_ids if target.winning_side == "side_a" else target.side_b_ids
        losers = target.side_b_ids if target.winning_side == "side_a" else target.side_a_ids
        for lid in losers:
            lv = villagers.get(lid)
            if lv is not None:
                lv.emotion_valence = max(-100, lv.emotion_valence - 12)
                if lv.needs.hunger > 20 and lv.needs.energy > 20 and lv.emotion_valence <= -18:
                    lv.mood = "bitter" if lv.emotion_valence <= -40 else "frustrated"
            for wid in winners:
                if lid != wid:
                    adjust_directed_relationship(
                        relationships,
                        lid,
                        wid,
                        delta_affinity=-6,
                        delta_trust=-3,
                        gossip=f"Resentful after losing council vote on {target.title[:50]}",
                    )

    bulletin_board.append(
        BulletinPost(
            postId=_uid(f"post-autovote-d{day}"),
            author=f"{convener_name} (Town Council)",
            title=truncate_clean(f"🏛️ Council Vote: {target.title}", 80),
            body=truncate_clean(
                f"{convener_name} convened an emergency Town Council vote after days of deadlock. "
                f"Result: {target.policy_effect or target.status}.",
                280,
            ),
            zoneId=ZoneId.TOWN_SQUARE,
            day=day,
            gameMinute=game_minute,
            readBy=[convener.id] if convener else [],
        )
    )
    if len(bulletin_board) > 20:
        del bulletin_board[:-20]
    return target, res
