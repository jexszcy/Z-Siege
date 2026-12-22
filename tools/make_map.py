"""Generate the starter tileset and map. Run: python tools/make_map.py [--force]

Edit maps/map_data/level1.tmx in Tiled afterwards. --force discards those edits.
"""

import random
import sys
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
TILESET = ROOT / "assets" / "tiles" / "tileset.png"
MAP = ROOT / "maps" / "map_data" / "level1.tmx"

COLS, ROWS, TILE = 22, 15, 48  # 1056x720; the rest of the window is the sidebar
WAYPOINTS = [(-1, 2), (5, 2), (5, 11), (10, 11), (10, 4), (16, 4), (16, 12), (22, 12)]

GRASS_IDS, DECOR_IDS, ROAD_ID = (0, 1, 2), (3, 4), 8  # road: ids 8..23 by neighbour mask
NEIGHBOURS = ((0, -1, 1), (1, 0, 2), (0, 1, 4), (-1, 0, 8))  # up, right, down, left

GRASS, GRASS_SPECKS = (86, 138, 72), ((98, 154, 80), (76, 124, 66))
DIRT, DIRT_SPECKS, DIRT_EDGE = (176, 140, 96), ((190, 156, 112), (160, 124, 84)), (112, 86, 60)


def ground(base: tuple, specks: tuple, rng: random.Random) -> Image.Image:
    img = Image.new("RGBA", (16, 16), base)
    for _ in range(18):
        img.putpixel((rng.randrange(16), rng.randrange(16)), (*rng.choice(specks), 255))
    return img


def tileset() -> Image.Image:
    rng = random.Random(1)
    tiles = {i: ground(GRASS, GRASS_SPECKS, rng) for i in GRASS_IDS}

    rock = Image.new("RGBA", (16, 16))
    d = ImageDraw.Draw(rock)
    d.ellipse((2, 5, 13, 14), fill=(118, 124, 130), outline=(48, 52, 60))
    d.ellipse((4, 6, 9, 9), fill=(160, 166, 172))
    bush = Image.new("RGBA", (16, 16))
    d = ImageDraw.Draw(bush)
    for box in ((1, 6, 9, 14), (6, 5, 14, 14), (4, 2, 11, 9)):
        d.ellipse(box, fill=(48, 100, 56), outline=(28, 58, 38))
    d.point([(6, 5), (10, 8), (4, 9)], fill=(110, 170, 90))
    tiles[3], tiles[4] = rock, bush

    sides = {1: (0, 0, 15, 1), 2: (14, 0, 15, 15), 4: (0, 14, 15, 15), 8: (0, 0, 1, 15)}
    for mask in range(16):
        road = ground(DIRT, DIRT_SPECKS, rng)
        d = ImageDraw.Draw(road)
        for bit, box in sides.items():
            if not mask & bit:
                d.rectangle(box, fill=DIRT_EDGE)
        tiles[ROAD_ID + mask] = road

    sheet = Image.new("RGBA", (8 * 16, 3 * 16))
    for tile_id, img in tiles.items():
        sheet.paste(img, (tile_id % 8 * 16, tile_id // 8 * 16))
    return sheet.resize((8 * TILE, 3 * TILE), Image.Resampling.NEAREST)


def road_cells() -> set[tuple[int, int]]:
    cells = set()
    for (x1, y1), (x2, y2) in zip(WAYPOINTS, WAYPOINTS[1:]):
        for x in range(min(x1, x2), max(x1, x2) + 1):
            for y in range(min(y1, y2), max(y1, y2) + 1):
                cells.add((x, y))
    return cells


def csv_layer(layer_id: int, name: str, gids: list[list[int]]) -> str:
    rows = ",\n".join(",".join(map(str, row)) for row in gids)
    return (
        f' <layer id="{layer_id}" name="{name}" width="{COLS}" height="{ROWS}">\n'
        f'  <data encoding="csv">\n{rows}\n</data>\n </layer>\n'
    )


def tmx() -> str:
    rng = random.Random(7)
    road = road_cells()
    ground_gids = [[0] * COLS for _ in range(ROWS)]
    decor_gids = [[0] * COLS for _ in range(ROWS)]
    for y in range(ROWS):
        for x in range(COLS):
            if (x, y) in road:
                mask = sum(bit for dx, dy, bit in NEIGHBOURS if (x + dx, y + dy) in road)
                ground_gids[y][x] = ROAD_ID + mask + 1  # gid = tile id + 1
            else:
                ground_gids[y][x] = rng.choice(GRASS_IDS) + 1
                if rng.random() < 0.08:
                    decor_gids[y][x] = rng.choice(DECOR_IDS) + 1

    buildable = "".join(
        f'  <tile id="{i}"><properties><property name="buildable" type="bool" value="true"/>'
        "</properties></tile>\n"
        for i in GRASS_IDS
    )
    centres = [(x * TILE + TILE // 2, y * TILE + TILE // 2) for x, y in WAYPOINTS]
    ox, oy = centres[0]
    points = " ".join(f"{x - ox},{y - oy}" for x, y in centres)
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<map version="1.10" orientation="orthogonal" renderorder="right-down" width="{COLS}" '
        f'height="{ROWS}" tilewidth="{TILE}" tileheight="{TILE}" infinite="0" nextlayerid="4" '
        'nextobjectid="2">\n'
        f' <tileset firstgid="1" name="terrain" tilewidth="{TILE}" tileheight="{TILE}" '
        'tilecount="24" columns="8">\n'
        f'  <image source="../../assets/tiles/tileset.png" width="{8 * TILE}" height="{3 * TILE}"/>\n'
        f"{buildable} </tileset>\n"
        + csv_layer(1, "ground", ground_gids)
        + csv_layer(2, "decor", decor_gids)
        + ' <objectgroup id="3" name="path">\n'
        f'  <object id="1" name="path" x="{ox}" y="{oy}">\n'
        f'   <polyline points="{points}"/>\n'
        "  </object>\n </objectgroup>\n</map>\n"
    )


def main() -> None:
    if (MAP.exists() or TILESET.exists()) and "--force" not in sys.argv:
        sys.exit("Map or tileset exists. Use --force to overwrite your edits.")
    TILESET.parent.mkdir(parents=True, exist_ok=True)
    MAP.parent.mkdir(parents=True, exist_ok=True)
    tileset().save(TILESET)
    MAP.write_text(tmx(), encoding="utf-8")


if __name__ == "__main__":
    main()
