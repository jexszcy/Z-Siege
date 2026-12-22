"""Write one Tiled map per location. Run: python tools/make_map.py [--force]

Edit maps/map_data/<theme>.tmx in Tiled afterwards. --force discards those edits.
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MAPS = ROOT / "maps" / "map_data"

COLS, ROWS, TILE = 27, 15, 48  # 1296x720, drawn centred in the 1280 wide window
SPAWNS = ((1, 1), (13, 0), (25, 1), (0, 7), (26, 7), (1, 13), (13, 14), (25, 13))

# Cells are (column, row). compound: left, top, right, bottom of the walls.
# barricades and props: (column, row, width, height); props also name their image (1, 2 or 3).
LAYOUTS = {
    "forest": {
        "compound": (7, 3, 19, 11),
        "barricades": ((12, 3, 2, 1), (12, 11, 2, 1), (7, 6, 1, 2), (19, 6, 1, 2)),
        "props": ((2, 3, 2, 2, 1), (3, 10, 2, 2, 1), (22, 3, 2, 2, 1), (23, 10, 2, 2, 1),
                  (8, 0, 2, 2, 1), (18, 13, 2, 2, 1), (9, 5, 2, 1, 2), (16, 9, 1, 1, 3),
                  (22, 7, 1, 1, 3), (4, 6, 1, 1, 3)),
    },
    "highway": {
        "compound": (5, 4, 21, 10),
        "barricades": ((8, 4, 2, 1), (17, 4, 2, 1), (8, 10, 2, 1), (17, 10, 2, 1), (5, 6, 1, 2), (21, 6, 1, 2)),
        "props": ((2, 2, 3, 2, 1), (22, 11, 3, 2, 1), (10, 1, 3, 2, 2), (15, 12, 3, 2, 2),
                  (15, 6, 3, 2, 1), (7, 8, 1, 1, 3), (19, 5, 1, 1, 3), (2, 11, 1, 1, 3), (24, 2, 1, 1, 3)),
    },
    "hospital": {
        "compound": (6, 2, 20, 12),
        "barricades": ((12, 2, 2, 1), (12, 12, 2, 1), (6, 6, 1, 2), (20, 6, 1, 2)),
        "props": ((8, 4, 2, 1, 1), (8, 10, 2, 1, 1), (17, 4, 2, 1, 1), (17, 10, 2, 1, 1),
                  (10, 7, 1, 1, 2), (16, 7, 1, 1, 2), (2, 3, 2, 1, 1), (23, 11, 2, 1, 1),
                  (3, 10, 1, 1, 3), (23, 4, 1, 1, 3)),
    },
    "graveyard": {
        "compound": (8, 3, 18, 11),
        "barricades": ((12, 3, 2, 1), (12, 11, 2, 1), (8, 6, 1, 2), (18, 6, 1, 2)),
        "props": ((2, 3, 1, 2, 1), (4, 3, 1, 2, 1), (2, 5, 1, 2, 1), (4, 10, 1, 2, 1), (2, 10, 1, 2, 1),
                  (22, 3, 1, 2, 1), (24, 5, 1, 2, 1), (22, 10, 1, 2, 1), (24, 10, 1, 2, 1),
                  (5, 0, 2, 2, 2), (20, 13, 2, 2, 2), (10, 5, 1, 1, 1), (16, 9, 2, 1, 3)),
    },
    "warehouse": {
        "compound": (6, 3, 20, 11),
        "barricades": ((9, 3, 2, 1), (16, 3, 2, 1), (12, 11, 2, 1), (6, 6, 1, 2), (20, 6, 1, 2)),
        "props": ((8, 5, 2, 2, 1), (17, 8, 2, 2, 1), (12, 5, 1, 1, 2), (14, 8, 1, 1, 2), (2, 2, 2, 2, 1),
                  (23, 11, 2, 2, 1), (22, 2, 3, 2, 3), (2, 11, 1, 1, 2), (24, 8, 1, 1, 2)),
    },
}
PLAYER = (13, 7)


def rect_object(number: int, rect: tuple, name: str = "") -> str:
    c, r, w, h = rect
    label = f' name="{name}"' if name else ""
    return f'  <object id="{number}"{label} x="{c * TILE}" y="{r * TILE}" width="{w * TILE}" height="{h * TILE}"/>\n'


def tmx(theme: str) -> str:
    layout = LAYOUTS[theme]
    left, top, right, bottom = layout["compound"]
    openings = {(c + i, r + j) for c, r, w, h in layout["barricades"] for i in range(w) for j in range(h)}
    walls = [
        [
            int((x in (left, right) and top <= y <= bottom or y in (top, bottom) and left <= x <= right)
                and (x, y) not in openings)
            for x in range(COLS)
        ]
        for y in range(ROWS)
    ]
    rows = ",\n".join(",".join(map(str, row)) for row in walls)

    number = 0
    groups = []
    for group_id, (group, rects) in enumerate((
        ("barricades", [(rect, "") for rect in layout["barricades"]]),
        ("props", [(rect[:4], str(rect[4])) for rect in layout["props"]]),
    ), start=3):
        body = ""
        for rect, name in rects:
            number += 1
            body += rect_object(number, rect, name)
        groups.append(f' <objectgroup id="{group_id}" name="{group}">\n{body} </objectgroup>\n')

    markers = ""
    for name, (x, y) in (("player", PLAYER), *(("spawn", cell) for cell in SPAWNS)):
        number += 1
        markers += (
            f'  <object id="{number}" name="{name}" x="{x * TILE + TILE // 2}" '
            f'y="{y * TILE + TILE // 2}"><point/></object>\n'
        )
    groups.append(f' <objectgroup id="5" name="markers">\n{markers} </objectgroup>\n')

    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<map version="1.10" orientation="orthogonal" renderorder="right-down" width="{COLS}" height="{ROWS}" '
        f'tilewidth="{TILE}" tileheight="{TILE}" infinite="0" nextlayerid="6" nextobjectid="{number + 1}">\n'
        f' <tileset firstgid="1" name="wall" tilewidth="{TILE}" tileheight="{TILE}" tilecount="1" columns="1">\n'
        f'  <image source="../../assets/tiles/wall_{theme}.png" width="{TILE}" height="{TILE}"/>\n </tileset>\n'
        ' <imagelayer id="1" name="background">\n'
        f'  <image source="../../assets/backgrounds/{theme}.jpg" width="{COLS * TILE}" height="{ROWS * TILE}"/>\n'
        " </imagelayer>\n"
        f' <layer id="2" name="walls" width="{COLS}" height="{ROWS}">\n'
        f'  <data encoding="csv">\n{rows}\n</data>\n </layer>\n'
        + "".join(groups)
        + "</map>\n"
    )


def main() -> None:
    MAPS.mkdir(parents=True, exist_ok=True)
    for theme in LAYOUTS:
        path = MAPS / f"{theme}.tmx"
        if path.exists() and "--force" not in sys.argv:
            print(f"kept {path.name} (use --force to overwrite)")
            continue
        path.write_text(tmx(theme), encoding="utf-8")


if __name__ == "__main__":
    main()
