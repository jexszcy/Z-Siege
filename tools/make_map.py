"""Generate the tileset and the starter map. Run: python tools/make_map.py [--force]

Edit maps/map_data/compound.tmx in Tiled afterwards. --force discards those edits.
"""

import random
import sys
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
TILESET = ROOT / "assets" / "tiles" / "tileset.png"
MAP = ROOT / "maps" / "map_data" / "compound.tmx"

COLS, ROWS, TILE = 27, 15, 48  # 1296x720, drawn centred in the 1280 wide window
LEFT, TOP, RIGHT, BOTTOM = 7, 3, 19, 11  # compound walls
# (column, row, width, height) of each barrel opening, in tiles
BARRICADES = ((12, TOP, 2, 1), (12, BOTTOM, 2, 1), (LEFT, 6, 1, 2), (RIGHT, 6, 1, 2))
CRATES = ((10, 5), (16, 9))
PLAYER = (13, 7)
SPAWNS = ((1, 1), (13, 0), (25, 1), (1, 7), (25, 7), (1, 13), (13, 14), (25, 13))

GRASS, ROCK, BUSH, FLOOR, THRESHOLD, WALL, CRATE = (0, 1, 2), 3, 4, (5, 6), 7, 8, 9


def noise(base: tuple, specks: tuple, rng: random.Random, count: int = 22) -> Image.Image:
    img = Image.new("RGBA", (16, 16), base)
    for _ in range(count):
        img.putpixel((rng.randrange(16), rng.randrange(16)), (*rng.choice(specks), 255))
    return img


def tileset() -> Image.Image:
    rng = random.Random(3)
    grass = ((54, 76, 50), ((64, 88, 56), (46, 64, 44), (80, 82, 52)))
    tiles = {i: noise(*grass, rng) for i in GRASS}

    tiles[ROCK] = noise(*grass, rng)
    d = ImageDraw.Draw(tiles[ROCK])
    d.ellipse((4, 6, 12, 12), fill=(92, 96, 100), outline=(36, 40, 44))
    d.line((6, 8, 8, 7), fill=(130, 134, 138))

    tiles[BUSH] = noise(*grass, rng)
    d = ImageDraw.Draw(tiles[BUSH])
    for end in ((3, 4), (8, 2), (13, 5), (4, 11), (12, 12)):
        d.line((8, 9, *end), fill=(92, 72, 50))

    for tile_id in FLOOR:
        img = noise((104, 100, 94), ((114, 110, 102), (92, 88, 84)), rng, 14)
        d = ImageDraw.Draw(img)
        d.line((0, 0, 15, 0), fill=(82, 78, 74))
        d.line((0, 0, 0, 15), fill=(82, 78, 74))
        tiles[tile_id] = img

    tiles[THRESHOLD] = noise((96, 78, 58), ((112, 92, 68), (78, 62, 46)), rng)

    wall = Image.new("RGBA", (16, 16), (126, 78, 62))
    d = ImageDraw.Draw(wall)
    for row, y in enumerate((0, 4, 8, 12)):
        d.line((0, y, 15, y), fill=(66, 44, 40))
        for x in ((3, 11) if row % 2 else (7, 15)):
            d.line((x, y, x, y + 3), fill=(66, 44, 40))
    d.rectangle((0, 0, 15, 15), outline=(44, 28, 28))
    tiles[WALL] = wall

    crate = Image.new("RGBA", (16, 16), (150, 110, 62))
    d = ImageDraw.Draw(crate)
    d.rectangle((0, 0, 15, 15), outline=(70, 46, 26))
    d.rectangle((2, 2, 13, 13), outline=(104, 72, 40))
    d.line((2, 2, 13, 13), fill=(104, 72, 40), width=2)
    tiles[CRATE] = crate

    sheet = Image.new("RGBA", (8 * 16, 2 * 16))
    for tile_id, img in tiles.items():
        sheet.paste(img, (tile_id % 8 * 16, tile_id // 8 * 16))
    return sheet.resize((8 * TILE, 2 * TILE), Image.Resampling.NEAREST)


def csv_layer(layer_id: int, name: str, gids: list[list[int]]) -> str:
    rows = ",\n".join(",".join(map(str, row)) for row in gids)
    return (
        f' <layer id="{layer_id}" name="{name}" width="{COLS}" height="{ROWS}">\n'
        f'  <data encoding="csv">\n{rows}\n</data>\n </layer>\n'
    )


def tmx() -> str:
    rng = random.Random(11)
    openings = {(c + i, r + j) for c, r, w, h in BARRICADES for i in range(w) for j in range(h)}
    ground = [[0] * COLS for _ in range(ROWS)]
    walls = [[0] * COLS for _ in range(ROWS)]
    for y in range(ROWS):
        for x in range(COLS):
            inside = LEFT < x < RIGHT and TOP < y < BOTTOM
            edge = not inside and LEFT <= x <= RIGHT and TOP <= y <= BOTTOM
            if (x, y) in openings:
                tile = THRESHOLD
            elif inside or edge:
                tile = rng.choice(FLOOR)
            else:
                tile = rng.choices((*GRASS, ROCK, BUSH), (30, 30, 30, 4, 5))[0]
            ground[y][x] = tile + 1  # gid = tile id + 1
            if edge and (x, y) not in openings:
                walls[y][x] = WALL + 1
            if (x, y) in CRATES:
                walls[y][x] = CRATE + 1

    objects = []
    for c, r, w, h in BARRICADES:
        objects.append(f'x="{c * TILE}" y="{r * TILE}" width="{w * TILE}" height="{h * TILE}"/>')
    barricades = "".join(f'  <object id="{i + 1}" {o}\n' for i, o in enumerate(objects))

    markers = [("player", PLAYER), *(("spawn", cell) for cell in SPAWNS)]
    points = "".join(
        f'  <object id="{len(BARRICADES) + i + 1}" name="{name}" x="{x * TILE + TILE // 2}" '
        f'y="{y * TILE + TILE // 2}"><point/></object>\n'
        for i, (name, (x, y)) in enumerate(markers)
    )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<map version="1.10" orientation="orthogonal" renderorder="right-down" width="{COLS}" '
        f'height="{ROWS}" tilewidth="{TILE}" tileheight="{TILE}" infinite="0" nextlayerid="5" '
        f'nextobjectid="{len(BARRICADES) + len(markers) + 1}">\n'
        f' <tileset firstgid="1" name="terrain" tilewidth="{TILE}" tileheight="{TILE}" '
        'tilecount="16" columns="8">\n'
        f'  <image source="../../assets/tiles/tileset.png" width="{8 * TILE}" height="{2 * TILE}"/>\n'
        " </tileset>\n"
        + csv_layer(1, "ground", ground)
        + csv_layer(2, "walls", walls)
        + f' <objectgroup id="3" name="barricades">\n{barricades} </objectgroup>\n'
        + f' <objectgroup id="4" name="markers">\n{points} </objectgroup>\n</map>\n'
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
