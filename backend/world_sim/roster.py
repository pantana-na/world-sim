"""Initial 10-villager roster and 24-hour non-overlapping baseline daily schedules."""

from __future__ import annotations

from world_sim.models import ActivityType, ScheduleBlock, TileCoord, VillagerState, ZoneId


def _schedule(blocks: list[tuple[int, int, ZoneId, ActivityType, str]]) -> list[ScheduleBlock]:
    return [
        ScheduleBlock(
            startMinute=s,
            endMinute=e,
            zoneId=z,
            activity=a,
            description=d,
        )
        for s, e, z, a, d in blocks
    ]


def create_initial_villagers() -> list[VillagerState]:
    """Return the 10 canonical Willowbrook villagers initialized at 06:00."""
    return [
        VillagerState(
            id="clara-baker",
            name="Clara",
            role="Baker",
            personality=(
                "Warm, cheerful early riser who bakes rosemary sourdough and honey buns. "
                "Loves trading neighborhood stories with customers and neighbors."
            ),
            accentColor="#f59e0b",
            homeZone=ZoneId.BAKERY,
            workZone=ZoneId.BAKERY,
            position=TileCoord(x=4, y=4),
            currentZone=ZoneId.BAKERY,
            activity=ActivityType.WORKING,
            activityLabel="Kneading sourdough loaves",
            mood="cheerful",
            schedule=_schedule(
                [
                    (0, 330, ZoneId.BAKERY, ActivityType.SLEEPING, "Resting upstairs above the ovens"),
                    (330, 690, ZoneId.BAKERY, ActivityType.WORKING, "Baking rosemary sourdough and honey buns"),
                    (690, 780, ZoneId.TOWN_SQUARE, ActivityType.SOCIALIZING, "Sharing warm pastries in the Town Square"),
                    (780, 990, ZoneId.BAKERY, ActivityType.WORKING, "Serving afternoon loaves and cinnamon rolls"),
                    (990, 1110, ZoneId.PARK, ActivityType.REFLECTING, "Taking a breezy walk by the park pond"),
                    (1110, 1290, ZoneId.INN, ActivityType.EATING, "Enjoying evening stew and stories at Lantern Inn"),
                    (1290, 1440, ZoneId.BAKERY, ActivityType.SLEEPING, "Winding down for an early morning bake"),
                ]
            ),
        ),
        VillagerState(
            id="bram-blacksmith",
            name="Bram",
            role="Blacksmith",
            personality=(
                "Stoic, steady craftsman with dry humor and deep pride in durable ironwork. "
                "Secretly enjoys Owen's historical tales over evening ale."
            ),
            accentColor="#ef4444",
            homeZone=ZoneId.FORGE,
            workZone=ZoneId.FORGE,
            position=TileCoord(x=26, y=4),
            currentZone=ZoneId.FORGE,
            activity=ActivityType.WORKING,
            activityLabel="Stoking the forge hearth",
            mood="focused",
            schedule=_schedule(
                [
                    (0, 360, ZoneId.FORGE, ActivityType.SLEEPING, "Sleeping beside the banked forge embers"),
                    (360, 720, ZoneId.FORGE, ActivityType.WORKING, "Forging hinges and mending farm plowshares"),
                    (720, 810, ZoneId.INN, ActivityType.EATING, "Having a hearty lunch at Lantern Inn"),
                    (810, 1020, ZoneId.FORGE, ActivityType.WORKING, "Tempering tools and sharpening blades"),
                    (1020, 1140, ZoneId.TOWN_SQUARE, ActivityType.SOCIALIZING, "Checking village repairs in Town Square"),
                    (1140, 1320, ZoneId.INN, ActivityType.SOCIALIZING, "Unwinding with neighbors at Lantern Inn"),
                    (1320, 1440, ZoneId.FORGE, ActivityType.SLEEPING, "Turning in for the night"),
                ]
            ),
        ),
        VillagerState(
            id="mei-herbalist",
            name="Mei",
            role="Herbalist",
            personality=(
                "Observant, gentle botanist fascinated by wild flora, teas, and natural remedies. "
                "Asks thoughtful questions about how everyone is feeling."
            ),
            accentColor="#10b981",
            homeZone=ZoneId.HERBAL_SHOP,
            workZone=ZoneId.HERBAL_SHOP,
            position=TileCoord(x=4, y=19),
            currentZone=ZoneId.HERBAL_SHOP,
            activity=ActivityType.WORKING,
            activityLabel="Sorting chamomile blossoms",
            mood="curious",
            schedule=_schedule(
                [
                    (0, 360, ZoneId.HERBAL_SHOP, ActivityType.SLEEPING, "Resting among lavender sachets"),
                    (360, 540, ZoneId.PARK, ActivityType.WORKING, "Gathering morning dew herbs in Whispering Park"),
                    (540, 750, ZoneId.HERBAL_SHOP, ActivityType.WORKING, "Blending herbal teas and soothing salves"),
                    (750, 870, ZoneId.FARM, ActivityType.SOCIALIZING, "Trading seedlings and garden tips with Tariq"),
                    (870, 1080, ZoneId.HERBAL_SHOP, ActivityType.WORKING, "Tending tinctures at Dewdrop Apothecary"),
                    (1080, 1230, ZoneId.LIBRARY, ActivityType.REFLECTING, "Reading botanical journals with Owen"),
                    (1230, 1440, ZoneId.HERBAL_SHOP, ActivityType.SLEEPING, "Steeping night tea before sleep"),
                ]
            ),
        ),
        VillagerState(
            id="owen-librarian",
            name="Owen",
            role="Librarian",
            personality=(
                "Thoughtful, articulate village historian who remembers old folklore and weather patterns. "
                "Loves discussing books, constellations, and village traditions."
            ),
            accentColor="#6366f1",
            homeZone=ZoneId.LIBRARY,
            workZone=ZoneId.LIBRARY,
            position=TileCoord(x=26, y=19),
            currentZone=ZoneId.LIBRARY,
            activity=ActivityType.REFLECTING,
            activityLabel="Cataloging village chronicles",
            mood="reflective",
            schedule=_schedule(
                [
                    (0, 390, ZoneId.LIBRARY, ActivityType.SLEEPING, "Sleeping in the quiet loft above the stacks"),
                    (390, 510, ZoneId.BAKERY, ActivityType.EATING, "Picking up morning coffee and bread from Clara"),
                    (510, 780, ZoneId.LIBRARY, ActivityType.WORKING, "Archiving chronicles at Starlight Library"),
                    (780, 900, ZoneId.PARK, ActivityType.REFLECTING, "Sketching trees and taking notes in the Park"),
                    (900, 1140, ZoneId.LIBRARY, ActivityType.WORKING, "Hosting quiet afternoon reading hours"),
                    (1140, 1290, ZoneId.TOWN_SQUARE, ActivityType.SOCIALIZING, "Watching dusk settle in the Town Square"),
                    (1290, 1440, ZoneId.LIBRARY, ActivityType.SLEEPING, "Reading a chapter before lights out"),
                ]
            ),
        ),
        VillagerState(
            id="tariq-farmer",
            name="Tariq",
            role="Farmer",
            personality=(
                "Upbeat, generous grower who knows every cloud and soil patch in Willowbrook. "
                "Always eager to share fresh berries, squash, and harvest plans."
            ),
            accentColor="#84cc16",
            homeZone=ZoneId.FARM,
            workZone=ZoneId.FARM,
            position=TileCoord(x=15, y=4),
            currentZone=ZoneId.FARM,
            activity=ActivityType.WORKING,
            activityLabel="Watering morning crops",
            mood="energetic",
            schedule=_schedule(
                [
                    (0, 330, ZoneId.FARM, ActivityType.SLEEPING, "Resting in the farmhouse loft"),
                    (330, 660, ZoneId.FARM, ActivityType.WORKING, "Tending wheat rows and watering vegetables"),
                    (660, 750, ZoneId.BAKERY, ActivityType.SOCIALIZING, "Delivering fresh grain and berries to Clara"),
                    (750, 960, ZoneId.FARM, ActivityType.WORKING, "Harvesting squash and repairing trellises"),
                    (960, 1080, ZoneId.TOWN_SQUARE, ActivityType.SOCIALIZING, "Running the afternoon produce cart"),
                    (1080, 1260, ZoneId.INN, ActivityType.EATING, "Dropping off produce and dining at Lantern Inn"),
                    (1260, 1440, ZoneId.FARM, ActivityType.SLEEPING, "Resting after a full day outdoors"),
                ]
            ),
        ),
        VillagerState(
            id="nora-innkeeper",
            name="Nora",
            role="Innkeeper",
            personality=(
                "Hospitable, lively heart of Willowbrook who notices when someone needs comfort or company. "
                "Organizes cozy evening gatherings and remembers everyone's favorite dishes."
            ),
            accentColor="#a855f7",
            homeZone=ZoneId.INN,
            workZone=ZoneId.INN,
            position=TileCoord(x=15, y=19),
            currentZone=ZoneId.INN,
            activity=ActivityType.WORKING,
            activityLabel="Simmering morning broth",
            mood="welcoming",
            schedule=_schedule(
                [
                    (0, 390, ZoneId.INN, ActivityType.SLEEPING, "Resting upstairs at Lantern Inn"),
                    (390, 600, ZoneId.INN, ActivityType.WORKING, "Tidying tables and preparing hearth stew"),
                    (600, 720, ZoneId.TOWN_SQUARE, ActivityType.SOCIALIZING, "Chatting with villagers at the Town Square"),
                    (720, 930, ZoneId.INN, ActivityType.WORKING, "Serving lunch and greeting travelers"),
                    (930, 1050, ZoneId.HERBAL_SHOP, ActivityType.SOCIALIZING, "Picking up fresh culinary herbs from Mei"),
                    (1050, 1350, ZoneId.INN, ActivityType.SOCIALIZING, "Hosting evening dinner and lively tavern talk"),
                    (1350, 1440, ZoneId.INN, ActivityType.SLEEPING, "Banking the hearth lanterns for the night"),
                ]
            ),
        ),
        VillagerState(
            id="darius-carpenter",
            name="Darius",
            role="Carpenter",
            personality=(
                "Pragmatic, booming-voiced millwright who planes seasoned oak planks and repairs bridges. "
                "Values sturdy timber, honest contracts, and lively craft debates."
            ),
            accentColor="#d97706",
            homeZone=ZoneId.MILL,
            workZone=ZoneId.MILL,
            position=TileCoord(x=35, y=4),
            currentZone=ZoneId.MILL,
            activity=ActivityType.WORKING,
            activityLabel="Planing oak beams at Timber Mill",
            mood="focused",
            schedule=_schedule(
                [
                    (0, 360, ZoneId.MILL, ActivityType.SLEEPING, "Sleeping in the Timber Mill loft"),
                    (360, 720, ZoneId.MILL, ActivityType.WORKING, "Sawing seasoned oak planks and framing beams"),
                    (720, 810, ZoneId.BAKERY, ActivityType.EATING, "Grabbing warm sourdough at Sunlit Bakery"),
                    (810, 1020, ZoneId.MILL, ActivityType.WORKING, "Crafting market stalls and repair timber"),
                    (1020, 1140, ZoneId.DOCK, ActivityType.SOCIALIZING, "Inspecting dock pilings with Mateo"),
                    (1140, 1320, ZoneId.INN, ActivityType.EATING, "Sharing evening stew and craft talk at Lantern Inn"),
                    (1320, 1440, ZoneId.MILL, ActivityType.SLEEPING, "Banking sawdust lanterns for sleep"),
                ]
            ),
        ),
        VillagerState(
            id="elena-tailor",
            name="Elena",
            role="Weaver",
            personality=(
                "Artistic, poised tailor who weaves botanical-dyed linen cloaks and notices every village fashion and rumor. "
                "Proud of fine textile craft and keen on bustling market fairs."
            ),
            accentColor="#ec4899",
            homeZone=ZoneId.TAILOR,
            workZone=ZoneId.TAILOR,
            position=TileCoord(x=35, y=11),
            currentZone=ZoneId.TAILOR,
            activity=ActivityType.WORKING,
            activityLabel="Threading the loom at Loom House",
            mood="inspired",
            schedule=_schedule(
                [
                    (0, 360, ZoneId.TAILOR, ActivityType.SLEEPING, "Resting above Loom House"),
                    (360, 690, ZoneId.TAILOR, ActivityType.WORKING, "Weaving weatherproof linen cloaks and ribbons"),
                    (690, 780, ZoneId.BAKERY, ActivityType.EATING, "Picking up warm sourdough and tea at Sunlit Bakery"),
                    (780, 990, ZoneId.TAILOR, ActivityType.WORKING, "Dyeing cloth with herbal pigments"),
                    (990, 1140, ZoneId.TOWN_SQUARE, ActivityType.SOCIALIZING, "Displaying dyed scarves and chatting in Town Square"),
                    (1140, 1320, ZoneId.INN, ActivityType.EATING, "Dining and catching up on village news at Lantern Inn"),
                    (1320, 1440, ZoneId.TAILOR, ActivityType.SLEEPING, "Folding bolts of linen before sleep"),
                ]
            ),
        ),
        VillagerState(
            id="mateo-fisher",
            name="Mateo",
            role="Fisher",
            personality=(
                "Easygoing, sharp-eyed river boatman who smokes fresh Willow Creek trout and reads the currents. "
                "Dislikes heavy mill runoff or dock tolls and loves trading tall tales."
            ),
            accentColor="#0ea5e9",
            homeZone=ZoneId.DOCK,
            workZone=ZoneId.DOCK,
            position=TileCoord(x=16, y=25),
            currentZone=ZoneId.DOCK,
            activity=ActivityType.WORKING,
            activityLabel="Casting morning nets at Willow Creek Dock",
            mood="calm",
            schedule=_schedule(
                [
                    (0, 330, ZoneId.INN, ActivityType.SLEEPING, "Sleeping in a warm loft room at Lantern Inn"),
                    (330, 690, ZoneId.DOCK, ActivityType.WORKING, "Netting and smoking fresh Willow Creek trout"),
                    (690, 780, ZoneId.INN, ActivityType.EATING, "Delivering smoked trout and eating breakfast with Nora"),
                    (780, 990, ZoneId.DOCK, ActivityType.WORKING, "Mending fishing nets along the sunlit pier"),
                    (990, 1140, ZoneId.TOWN_SQUARE, ActivityType.SOCIALIZING, "Trading smoked trout and river news in Town Square"),
                    (1140, 1290, ZoneId.INN, ActivityType.EATING, "Sharing smoked trout supper and river stories at Lantern Inn"),
                    (1290, 1440, ZoneId.INN, ActivityType.SLEEPING, "Turning in at Lantern Inn after a day by the water"),
                ]
            ),
        ),
        VillagerState(
            id="priya-potter",
            name="Priya",
            role="Ceramicist",
            personality=(
                "Expressive, enterprising potter who fires glazed clay lanterns and stoneware bowls from creek clay. "
                "Champions vibrant evening festivals and fair artisan trade."
            ),
            accentColor="#f97316",
            homeZone=ZoneId.KILN,
            workZone=ZoneId.KILN,
            position=TileCoord(x=35, y=19),
            currentZone=ZoneId.KILN,
            activity=ActivityType.WORKING,
            activityLabel="Shaping clay lanterns at Clay Kiln",
            mood="curious",
            schedule=_schedule(
                [
                    (0, 360, ZoneId.KILN, ActivityType.SLEEPING, "Resting beside the cooling brick kiln"),
                    (360, 720, ZoneId.KILN, ActivityType.WORKING, "Throwing stoneware bowls and glazed clay lanterns"),
                    (720, 810, ZoneId.BAKERY, ActivityType.EATING, "Sharing midday bread and tea at Sunlit Bakery"),
                    (810, 1020, ZoneId.KILN, ActivityType.WORKING, "Firing iridescent cobalt and amber glazes"),
                    (1020, 1140, ZoneId.TOWN_SQUARE, ActivityType.SOCIALIZING, "Hanging sample lanterns across Town Square"),
                    (1140, 1260, ZoneId.INN, ActivityType.EATING, "Sharing evening stew and kiln stories at Lantern Inn"),
                    (1260, 1320, ZoneId.LIBRARY, ActivityType.REFLECTING, "Sketching kiln designs and folklore motifs with Owen"),
                    (1320, 1440, ZoneId.KILN, ActivityType.SLEEPING, "Damping the kiln embers for the night"),
                ]
            ),
        ),
    ]


def active_schedule_block(villager: VillagerState, game_minute: int) -> ScheduleBlock:
    """Return the schedule block covering `game_minute` (0..1439)."""
    if not villager.schedule:
        return ScheduleBlock(
            startMinute=0,
            endMinute=1440,
            zoneId=villager.home_zone,
            activity=ActivityType.IDLE,
            description="Taking a quiet moment in Willowbrook",
        )
    minute = game_minute % 1440
    for block in villager.schedule:
        if block.start_minute <= minute < block.end_minute:
            return block
    return villager.schedule[-1]
