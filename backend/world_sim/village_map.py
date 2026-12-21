"""40x30 Tiled-compatible expanded village map, 12 zones/properties, and deterministic 4-neighbor A* pathfinder."""

from __future__ import annotations

import heapq
from functools import lru_cache

from world_sim.models import MAP_HEIGHT, MAP_WIDTH, TileCoord, VillageMapPayload, ZoneId, ZoneMetadata

# Tile palette indices (used by procedural Phaser 3 tileset generator)
TILE_GRASS = 0
TILE_GRASS_ALT = 1
TILE_PATH = 2
TILE_PLAZA = 3
TILE_WATER = 4
TILE_WALL = 5
TILE_ROOF_WARM = 6
TILE_ROOF_COOL = 7
TILE_FLOOR = 8
TILE_FARM_SOIL = 9
TILE_TREE = 10
TILE_FLOWER = 11
TILE_DOOR = 12


ZONES: tuple[ZoneMetadata, ...] = (
    ZoneMetadata(
        id=ZoneId.BAKERY,
        name="Sunlit Bakery",
        description="Warm brick bakery smelling of sourdough, cinnamon rolls, and morning coffee.",
        bounds={"x": 2, "y": 2, "width": 6, "height": 5},
        door=TileCoord(x=5, y=6),
        focalPoint=TileCoord(x=5, y=4),
        color="#f59e0b",
    ),
    ZoneMetadata(
        id=ZoneId.FARM,
        name="Willowbrook Farm",
        description="Sun-drenched vegetable plots, wheat rows, and a wooden produce stand.",
        bounds={"x": 12, "y": 2, "width": 8, "height": 5},
        door=TileCoord(x=15, y=6),
        focalPoint=TileCoord(x=15, y=5),
        color="#84cc16",
    ),
    ZoneMetadata(
        id=ZoneId.FORGE,
        name="Ember Forge",
        description="Stone smithy with a glowing hearth, anvil, and racks of iron farm tools.",
        bounds={"x": 24, "y": 2, "width": 6, "height": 5},
        door=TileCoord(x=26, y=6),
        focalPoint=TileCoord(x=26, y=4),
        color="#ef4444",
    ),
    ZoneMetadata(
        id=ZoneId.PARK,
        name="Whispering Park",
        description="Quiet meadow with wildflower beds, shade trees, and a clear brook pond.",
        bounds={"x": 2, "y": 9, "width": 8, "height": 6},
        door=TileCoord(x=9, y=12),
        focalPoint=TileCoord(x=6, y=12),
        color="#22c55e",
    ),
    ZoneMetadata(
        id=ZoneId.TOWN_SQUARE,
        name="Town Square",
        description="Cobblestone plaza with a central fountain, bulletin board, and gathering benches.",
        bounds={"x": 12, "y": 9, "width": 8, "height": 6},
        door=TileCoord(x=15, y=11),
        focalPoint=TileCoord(x=15, y=12),
        color="#38bdf8",
    ),
    ZoneMetadata(
        id=ZoneId.HERBAL_SHOP,
        name="Dewdrop Apothecary",
        description="Cozy timber herbal shop filled with dried chamomile, mint, and glass tinctures.",
        bounds={"x": 2, "y": 17, "width": 6, "height": 5},
        door=TileCoord(x=5, y=17),
        focalPoint=TileCoord(x=5, y=19),
        color="#10b981",
    ),
    ZoneMetadata(
        id=ZoneId.INN,
        name="Lantern Inn",
        description="Welcoming two-story timber tavern with warm lanterns and evening stew.",
        bounds={"x": 12, "y": 17, "width": 8, "height": 5},
        door=TileCoord(x=15, y=17),
        focalPoint=TileCoord(x=15, y=19),
        color="#a855f7",
    ),
    ZoneMetadata(
        id=ZoneId.LIBRARY,
        name="Starlight Library",
        description="Peaceful brick archive packed with village chronicles, maps, and reading desks.",
        bounds={"x": 24, "y": 17, "width": 6, "height": 5},
        door=TileCoord(x=26, y=17),
        focalPoint=TileCoord(x=26, y=19),
        color="#6366f1",
    ),
    ZoneMetadata(
        id=ZoneId.MILL,
        name="Timber Mill",
        description="Sawmill and carpentry workshop stacked with fragrant cedar beams and oak planks.",
        bounds={"x": 33, "y": 2, "width": 6, "height": 5},
        door=TileCoord(x=35, y=6),
        focalPoint=TileCoord(x=35, y=4),
        color="#d97706",
    ),
    ZoneMetadata(
        id=ZoneId.TAILOR,
        name="Loom House",
        description="Bright weaver's cottage draped with dyed linen cloaks, spindles, and wool skeins.",
        bounds={"x": 33, "y": 9, "width": 6, "height": 5},
        door=TileCoord(x=33, y=11),
        focalPoint=TileCoord(x=35, y=11),
        color="#ec4899",
    ),
    ZoneMetadata(
        id=ZoneId.KILN,
        name="Clay Kiln",
        description="Warm brick pottery studio glowing with glazed lanterns, stoneware, and river clay.",
        bounds={"x": 33, "y": 17, "width": 6, "height": 5},
        door=TileCoord(x=33, y=19),
        focalPoint=TileCoord(x=35, y=19),
        color="#f97316",
    ),
    ZoneMetadata(
        id=ZoneId.DOCK,
        name="Willow Creek Dock",
        description="Sun-bleached riverside pier overlooking Willow Creek with nets, skiffs, and smoked trout.",
        bounds={"x": 12, "y": 24, "width": 10, "height": 5},
        door=TileCoord(x=16, y=24),
        focalPoint=TileCoord(x=16, y=25),
        color="#0ea5e9",
    ),
)

ZONE_BY_ID: dict[ZoneId, ZoneMetadata] = {z.id: z for z in ZONES}


def _place_building(
    ground: list[list[int]],
    buildings: list[list[int]],
    roofs: list[list[int]],
    walkable: list[list[bool]],
    bx: int,
    by: int,
    bw: int,
    bh: int,
    door: TileCoord,
    roof_tile: int,
) -> None:
    for y in range(by, by + bh):
        for x in range(bx, bx + bw):
            is_edge = x == bx or x == bx + bw - 1 or y == by or y == by + bh - 1
            if x == door.x and y == door.y:
                ground[y][x] = TILE_DOOR
                buildings[y][x] = -1
                walkable[y][x] = True
            elif is_edge:
                buildings[y][x] = TILE_WALL
                walkable[y][x] = False
                if y == by:
                    roofs[y][x] = roof_tile
            else:
                ground[y][x] = TILE_FLOOR
                walkable[y][x] = True


@lru_cache(maxsize=1)
def build_village_map() -> VillageMapPayload:
    """Build the deterministic 32x24 Tiled-compatible village map and walkability grid."""
    ground: list[list[int]] = [
        [TILE_GRASS_ALT if (x + y) % 5 == 0 else TILE_GRASS for x in range(MAP_WIDTH)]
        for y in range(MAP_HEIGHT)
    ]
    buildings: list[list[int]] = [[-1 for _ in range(MAP_WIDTH)] for _ in range(MAP_HEIGHT)]
    roofs: list[list[int]] = [[-1 for _ in range(MAP_WIDTH)] for _ in range(MAP_HEIGHT)]
    props: list[list[int]] = [[-1 for _ in range(MAP_WIDTH)] for _ in range(MAP_HEIGHT)]
    walkable: list[list[bool]] = [[True for _ in range(MAP_WIDTH)] for _ in range(MAP_HEIGHT)]

    # Outer border trees (keep map framed cleanly)
    for x in range(MAP_WIDTH):
        for y in (0, MAP_HEIGHT - 1):
            props[y][x] = TILE_TREE
            walkable[y][x] = False
    for y in range(MAP_HEIGHT):
        for x in (0, MAP_WIDTH - 1):
            props[y][x] = TILE_TREE
            walkable[y][x] = False

    # Main horizontal & vertical dirt/cobblestone avenues connecting all 12 zones
    for x in range(2, MAP_WIDTH - 2):
        for y in (7, 8, 15, 16, 22, 23):
            ground[y][x] = TILE_PATH
    for y in range(2, 26):
        for x in (10, 11, 21, 22, 31, 32):
            ground[y][x] = TILE_PATH

    # Scenic Willow Creek along south district (y=27..28, non-walkable water) + wooden dock deck (12..21, 24..25)
    for y in (27, 28):
        for x in range(2, MAP_WIDTH - 2):
            ground[y][x] = TILE_WATER
            walkable[y][x] = False
    for y in (24, 25):
        for x in range(12, 22):
            ground[y][x] = TILE_FLOOR
            walkable[y][x] = True
    # Creekside wildflowers along west & east riverbanks (y=25)
    for fx in (4, 6, 8, 25, 28, 34, 36):
        props[25][fx] = TILE_FLOWER

    # Town Square plaza (center 12..19, 9..14) with central decorative fountain (15..16, 11)
    for y in range(9, 15):
        for x in range(12, 20):
            ground[y][x] = TILE_PLAZA
    # 2x1 ornamental fountain (non-walkable centerpiece, door/focal point sits right beside it)
    props[11][16] = TILE_WATER
    walkable[11][16] = False
    props[11][17] = TILE_WATER
    walkable[11][17] = False

    # Whispering Park (2..9, 9..14): flowers + small pond at (3..4, 10..11) + trees at corners
    for y in range(10, 12):
        for x in range(3, 5):
            ground[y][x] = TILE_WATER
            walkable[y][x] = False
    for fx, fy in ((6, 10), (7, 10), (5, 13), (8, 13)):
        props[fy][fx] = TILE_FLOWER
    for tx, ty in ((2, 9), (2, 14)):
        props[ty][tx] = TILE_TREE
        walkable[ty][tx] = False

    # Willowbrook Farm (12..19, 2..6): walkable soil rows
    for y in range(2, 7):
        for x in range(12, 20):
            ground[y][x] = TILE_FARM_SOIL

    # Place the 8 enclosed buildings (Bakery, Forge, Herbal Shop, Inn, Library, Mill, Tailor, Kiln)
    building_specs = [
        (ZoneId.BAKERY, TILE_ROOF_WARM),
        (ZoneId.FORGE, TILE_ROOF_WARM),
        (ZoneId.HERBAL_SHOP, TILE_ROOF_COOL),
        (ZoneId.INN, TILE_ROOF_WARM),
        (ZoneId.LIBRARY, TILE_ROOF_COOL),
        (ZoneId.MILL, TILE_ROOF_WARM),
        (ZoneId.TAILOR, TILE_ROOF_COOL),
        (ZoneId.KILN, TILE_ROOF_WARM),
    ]
    for zone_id, roof_tile in building_specs:
        z = ZONE_BY_ID[zone_id]
        _place_building(
            ground=ground,
            buildings=buildings,
            roofs=roofs,
            walkable=walkable,
            bx=z.bounds["x"],
            by=z.bounds["y"],
            bw=z.bounds["width"],
            bh=z.bounds["height"],
            door=z.door,
            roof_tile=roof_tile,
        )

    # Decorative flowers near East side meadow (23..30, 9..14)
    for fx, fy in ((25, 10), (27, 11), (26, 13), (28, 12)):
        props[fy][fx] = TILE_FLOWER

    return VillageMapPayload(
        width=MAP_WIDTH,
        height=MAP_HEIGHT,
        tileSize=32,
        layers={
            "ground": ground,
            "buildings": buildings,
            "roofs": roofs,
            "props": props,
        },
        walkable=walkable,
        zones=list(ZONES),
    )


def find_zone_for_coord(coord: TileCoord) -> ZoneId:
    """Return the zone containing `coord`, or nearest zone focal point if on connecting roads."""
    for zone in ZONES:
        b = zone.bounds
        if b["x"] <= coord.x < b["x"] + b["width"] and b["y"] <= coord.y < b["y"] + b["height"]:
            return zone.id
    best_zone = min(
        ZONES,
        key=lambda z: abs(z.focal_point.x - coord.x) + abs(z.focal_point.y - coord.y),
    )
    return best_zone.id


def astar_path(start: TileCoord, goal: TileCoord, walkable: list[list[bool]] | None = None) -> list[TileCoord]:
    """Compute a deterministic 4-neighbor shortest path from `start` to `goal` (inclusive)."""
    grid = walkable if walkable is not None else build_village_map().walkable
    if start == goal:
        return [start]
    if not grid[start.y][start.x] or not grid[goal.y][goal.x]:
        return []

    def heuristic(a: tuple[int, int], b: tuple[int, int]) -> int:
        return abs(a[0] - b[0]) + abs(a[1] - b[1])

    start_xy = (start.x, start.y)
    goal_xy = (goal.x, goal.y)

    open_heap: list[tuple[int, int, tuple[int, int]]] = [(heuristic(start_xy, goal_xy), 0, start_xy)]
    came_from: dict[tuple[int, int], tuple[int, int]] = {}
    g_score: dict[tuple[int, int], int] = {start_xy: 0}
    closed: set[tuple[int, int]] = set()

    while open_heap:
        _, current_g, current = heapq.heappop(open_heap)
        if current in closed:
            continue
        if current == goal_xy:
            rev: list[TileCoord] = []
            node = current
            while node in came_from:
                rev.append(TileCoord(x=node[0], y=node[1]))
                node = came_from[node]
            rev.append(TileCoord(x=start_xy[0], y=start_xy[1]))
            rev.reverse()
            return rev

        closed.add(current)
        cx, cy = current
        for dx, dy in ((0, -1), (1, 0), (0, 1), (-1, 0)):
            nx, ny = cx + dx, cy + dy
            if not (0 <= nx < MAP_WIDTH and 0 <= ny < MAP_HEIGHT):
                continue
            if not grid[ny][nx]:
                continue
            nxt = (nx, ny)
            tentative_g = current_g + 1
            if tentative_g < g_score.get(nxt, 10**9):
                came_from[nxt] = current
                g_score[nxt] = tentative_g
                f_score = tentative_g + heuristic(nxt, goal_xy)
                heapq.heappush(open_heap, (f_score, tentative_g, nxt))

    return []


def all_walkable_coords(walkable: list[list[bool]] | None = None) -> list[TileCoord]:
    """Return every walkable tile coordinate in row-major order."""
    grid = walkable if walkable is not None else build_village_map().walkable
    return [
        TileCoord(x=x, y=y)
        for y in range(MAP_HEIGHT)
        for x in range(MAP_WIDTH)
        if grid[y][x]
    ]
