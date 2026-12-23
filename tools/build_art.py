"""Turn the generated pictures in art/raw into game assets. Run: python tools/build_art.py

Sprite sheets were generated on flat magenta. Pictures per theme:
    bg_<theme>.jpg       top-down ground
    zombies_<theme>.jpg  4 rows (walker, runner, brute, bloater) x 4 walk frames, facing right
    mutants_<theme>.jpg  4 rows (splitter, summoner, tanker, flyer) x 4 walk frames
    skeleton.jpg         one row of walk frames
    summoners.jpg        the summoner of each theme, a row each, replaces the mutants row
    bosses_a.jpg, bosses_b.jpg  4 rows (one boss each) x 4 walk frames
    grave.jpg, fire.jpg  one row of animation frames for the scenery
    objects_<theme>.jpg  wall block, prop 1, prop 2, prop 3 (left to right)
plus chars_<survivor>.jpg (every gun pose, in WEAPONS order), icons_*.jpg (shop pictures) and planks.jpg.
Every creature is seen from straight above.
"""

import json
import random
import sys
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from config import TILE_SIZE, ZOOM  # noqa: E402
from systems import bosses  # noqa: E402
from systems.characters import ROSTER  # noqa: E402
from systems.weapons import WEAPONS  # noqa: E402

TILE = round(TILE_SIZE * ZOOM)
RAW = ROOT / "art" / "raw"
ASSETS = ROOT / "assets"

THEMES = ("forest", "highway", "hospital", "graveyard", "warehouse")
# longest side in game px. Each tuple is one 4x4 sheet, a kind per row.
KINDS = {"walker": 76, "runner": 78, "brute": 118, "bloater": 88}
MUTANTS = {"splitter": 92, "summoner": 90, "tanker": 116, "flyer": 122}  # the flyer is all wingspan
SPLITS = {"splitter2": 76, "splitter3": 62, "splitter4": 50}  # the same art, smaller each generation
SKELETON = 92
# wall art: (part of the block that makes one tile, brightness). Smaller part = bigger detail.
WALL_STYLE = {"forest": (0.34, 0.85), "highway": (1.0, 0.8), "hospital": (0.29, 0.66),
              "graveyard": (1.0, 1.15), "warehouse": (0.6, 0.9)}
# A pose's anchor is the middle of the torso. It is measured on the survivor's sheet (the 2064 wide
# reference every other sheet was redrawn from, pose for pose), as px from the pose's top left:
# BACK from the left edge and half way down, except where something sticks out behind.
# The same point on the sheet then serves every survivor, whatever their braid or shoulder plates do.
BACK = 95
TORSO = {"jack_shotgun": (97, 84), "flamethrower": (141, 84), "rpg": (145, 84)}
PLAYER_SCALE = 0.31
BOSS_SHEETS = (("bosses_a", bosses.BOSSES[:4]), ("bosses_b", bosses.BOSSES[4:]))


def keyed(path: Path) -> Image.Image:
    """Magenta to transparency, without a pink fringe."""
    rgb = Image.open(path).convert("RGB")
    r, g, b = rgb.split()
    magenta = ImageChops.subtract(ImageChops.darker(r, b), g)
    alpha = magenta.point(lambda v: 0 if v > 120 else 255 if v < 60 else (120 - v) * 255 // 60)
    fringe = ImageChops.multiply(alpha.point(lambda v: 255 if v < 250 else 0).filter(ImageFilter.MaxFilter(7)),
                                 magenta.point(lambda v: 255 if v > 25 else 0))
    r = Image.composite(ImageChops.darker(r, ImageChops.add(g, Image.new("L", rgb.size, 30))), r, fringe)
    b = Image.composite(ImageChops.darker(b, ImageChops.add(g, Image.new("L", rgb.size, 30))), b, fringe)
    return Image.merge("RGBA", (r, g, b, alpha))


def blobs(img: Image.Image, count: int) -> list[tuple[int, int, int, int]]:
    """Bounding boxes of the count largest separate figures, in reading order."""
    step = 4
    small = img.getchannel("A").resize((img.width // step, img.height // step))
    small = small.point(lambda v: 255 if v > 100 else 0)
    width, height = small.size
    pixels, seen, found = small.load(), set(), []
    for y in range(height):
        for x in range(width):
            if not pixels[x, y] or (x, y) in seen:
                continue
            stack, members = [(x, y)], []
            seen.add((x, y))
            while stack:
                cx, cy = stack.pop()
                members.append((cx, cy))
                for nx in (cx - 1, cx, cx + 1):
                    for ny in (cy - 1, cy, cy + 1):
                        if 0 <= nx < width and 0 <= ny < height and pixels[nx, ny] and (nx, ny) not in seen:
                            seen.add((nx, ny))
                            stack.append((nx, ny))
            xs, ys = [m[0] for m in members], [m[1] for m in members]
            box = (min(xs) * step, min(ys) * step, (max(xs) + 1) * step, (max(ys) + 1) * step)
            found.append((len(members), box))
    if len(found) < count:
        raise ValueError(f"expected {count} separate figures, found {len(found)}")
    boxes = [box for _, box in sorted(found, reverse=True)[:count]]
    # Reading order: group into rows by vertical centre, then left to right.
    boxes.sort(key=lambda b: b[1] + b[3])
    rows, current = [], [boxes[0]]
    for box in boxes[1:]:
        previous = current[-1]
        if (box[1] + box[3]) / 2 - (previous[1] + previous[3]) / 2 > (previous[3] - previous[1]) * 0.6:
            rows.append(current)
            current = []
        current.append(box)
    rows.append(current)
    return [box for row in rows for box in sorted(row)]


def alone(sprite: Image.Image) -> Image.Image:
    """Erase slivers of neighbouring figures that fell inside this figure's box."""
    mask = sprite.getchannel("A").point(lambda v: 255 if v > 40 else 0)
    pixels, (width, height), groups, seen = mask.load(), mask.size, [], set()
    for start in ((x, y) for y in range(height) for x in range(width)):
        if not pixels[start] or start in seen:
            continue
        seen.add(start)
        group, stack = [], [start]
        while stack:
            x, y = stack.pop()
            group.append((x, y))
            for near in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                if 0 <= near[0] < width and 0 <= near[1] < height and pixels[near] and near not in seen:
                    seen.add(near)
                    stack.append(near)
        groups.append(group)
    keep = Image.new("L", mask.size)
    for point in max(groups, key=len):
        keep.putpixel(point, 255)
    sprite.putalpha(ImageChops.multiply(sprite.getchannel("A"), keep.filter(ImageFilter.MaxFilter(5))))
    return sprite


def place(cell: int, sprite: Image.Image, anchor: tuple, angle: float = 0.0, dx: float = 0.0) -> Image.Image:
    """Put sprite so that anchor lands in the middle of a cell, then turn it about that point."""
    canvas = Image.new("RGBA", (cell, cell))
    canvas.alpha_composite(sprite, (round(cell / 2 - anchor[0] + dx), round(cell / 2 - anchor[1])))
    return canvas.rotate(angle, Image.Resampling.BICUBIC) if angle else canvas


def outlined(sprite: Image.Image) -> Image.Image:
    """Dark rim so figures stand out from the painted ground."""
    padded = Image.new("RGBA", (sprite.width + 4, sprite.height + 4))
    padded.alpha_composite(sprite, (2, 2))
    rim = Image.new("RGBA", padded.size, (0, 0, 0, 255))
    rim.putalpha(padded.getchannel("A").filter(ImageFilter.MaxFilter(3)).point(lambda v: v * 220 // 255))
    rim.alpha_composite(padded)
    return rim


def shrink(sprite: Image.Image, scale: float) -> Image.Image:
    size = (max(1, round(sprite.width * scale)), max(1, round(sprite.height * scale)))
    return outlined(sprite.resize(size, Image.Resampling.LANCZOS))


def strip(rows: list[list[Image.Image]]) -> Image.Image:
    cell = rows[0][0].width
    sheet = Image.new("RGBA", (cell * max(map(len, rows)), cell * len(rows)))
    for row, frames in enumerate(rows):
        for col, frame in enumerate(frames):
            sheet.paste(frame, (col * cell, row * cell))
    return sheet


def build_players() -> None:
    survivors, torsos, scale = {}, [], PLAYER_SCALE * ZOOM
    for character in ROSTER:  # the plain survivor comes first and sets the anchors
        art = keyed(RAW / f"chars_{character.key}.jpg")
        unit = 2064 / art.width  # Flow draws it smaller than the reference
        boxes = blobs(art, len(WEAPONS))
        if not torsos:
            for spec, (left, top, _, bottom) in zip(WEAPONS, boxes):
                x, y = TORSO.get(spec.key, (BACK, (bottom - top) * unit / 2))
                torsos.append((left * unit + x, top * unit + y))
        survivors[character.key] = [
            (shrink(art.crop(box), scale * unit),
             ((torso[0] - box[0] * unit) * scale + 2, (torso[1] - box[1] * unit) * scale + 2))
            for box, torso in zip(boxes, torsos)]
    muzzles = {key: [round(sprite.width - anchor[0] - 2) for sprite, anchor in poses] for key, poses in survivors.items()}
    cell = 2 * max(map(max, muzzles.values())) + 24
    for key, poses in survivors.items():
        rows = []
        for sprite, anchor in poses:
            walk = [place(cell, sprite, anchor, sway) for sway in (0, 3, 5, 0, -5, -3)]
            reload = [place(cell, sprite, anchor, angle, dx) for angle, dx in ((-10, -2), (-20, -5), (-14, -3), (-5, 0))]
            rows.append(walk + reload)
        strip(rows).save(ASSETS / "sprites" / f"player_{key}.png")
    (ASSETS / "sprites" / "player.json").write_text(json.dumps({"cell": cell, "muzzle": muzzles}))


def blood_pool(cell: int, radius: float, seed: int) -> Image.Image:
    rng = random.Random(seed)
    pool = Image.new("RGBA", (cell, cell))
    d = ImageDraw.Draw(pool)
    mid = cell / 2
    for _ in range(14):
        x, y = mid + rng.uniform(-radius, radius) * 0.7, mid + rng.uniform(-radius, radius) * 0.6
        r = rng.uniform(0.25, 0.6) * radius
        d.ellipse((x - r, y - r, x + r, y + r), fill=(96, 8, 12, 215))
    return pool.filter(ImageFilter.GaussianBlur(1.2))


def zombie_sheet(theme: str, kind: str, crops: list, longest: int, seed: int) -> int:
    """Walk, attack and death rows from four walk frames. Returns the cell size."""
    scale = longest * ZOOM / max(max(c.size) for c in crops)
    sprites = [shrink(c, scale) for c in crops]
    cell = int(max(max(s.size) for s in sprites) * 1.3) // 2 * 2
    mid = [(s.width / 2, s.height / 2) for s in sprites]
    walk = [place(cell, sprites[i], mid[i]) for i in (0, 1, 2, 3, 2, 1)]
    attack = [place(cell, sprites[0], mid[0], dx=longest * ZOOM * lunge) for lunge in (0, 0.05, 0.11, 0.15, 0.08, 0.03)]
    death = []
    for i in range(6):
        body = ImageEnhance.Brightness(sprites[0]).enhance(1 - i * 0.09)
        size = 1 - i * 0.025
        body = body.resize((round(body.width * size), round(body.height * size)))
        frame = blood_pool(cell, longest * ZOOM * (0.12 + i * 0.07), seed)
        frame.alpha_composite(place(cell, body, (body.width / 2, body.height / 2), i * 14))
        death.append(frame)
    folder = ASSETS / "sprites" / theme
    folder.mkdir(parents=True, exist_ok=True)
    strip([walk, attack, death]).save(folder / f"zombie_{kind}.png")
    return cell


def walk_rows(name: str, kinds: dict) -> dict:
    """kind -> its four cut-out frames, from a sheet with one kind per row."""
    art = keyed(RAW / f"{name}.jpg")
    found = sorted(blobs(art, 4 * len(kinds)), key=lambda b: b[1] + b[3])  # top to bottom, then
    boxes = [box for i in range(0, len(found), 4) for box in sorted(found[i:i + 4])]  # left to right
    return {kind: [alone(art.crop(box)) for box in boxes[row * 4:row * 4 + 4]] for row, kind in enumerate(kinds)}


def sprinter(walkers: list) -> list:
    """The runner: the walker's top view made lean and flushed, shoulders twisting as it sprints.

    The painted runners were stretched out side-on and read as crawling.
    """
    frames = []
    for walker, twist in zip(walkers, (13, 0, -13, 0)):
        r, g, b, a = walker.resize((round(walker.width * 1.1), round(walker.height * 0.74)),
                                   Image.Resampling.LANCZOS).split()
        flushed = Image.merge("RGBA", (r.point(lambda v: min(255, v * 118 // 100)), g.point(lambda v: v * 74 // 100),
                                       b.point(lambda v: v * 70 // 100), a))
        frames.append(flushed.rotate(twist, Image.Resampling.BICUBIC, expand=True))
    return frames


def build_zombies(theme: str) -> dict:
    frames = walk_rows(f"zombies_{theme}", KINDS) | walk_rows(f"mutants_{theme}", MUTANTS)
    frames |= walk_rows("skeleton", {"skeleton": SKELETON})
    frames["runner"] = sprinter(frames["walker"])
    # the summoners first painted with the other specials were side-on: one upright row per theme
    frames["summoner"] = walk_rows("summoners", dict.fromkeys(THEMES))[theme]
    frames |= {name: frames["splitter"] for name in SPLITS}
    sizes = KINDS | MUTANTS | SPLITS | {"skeleton": SKELETON}
    return {kind: zombie_sheet(theme, kind, frames[kind], longest, row * 10 + 1)
            for row, (kind, longest) in enumerate(sizes.items())}


def build_bosses() -> dict:
    """One look per boss, whatever the map."""
    cells = {}
    for name, group in BOSS_SHEETS:
        frames = walk_rows(name, {boss.kind.name: 0 for boss in group})
        for row, boss in enumerate(group):
            cells[boss.kind.name] = zombie_sheet("bosses", boss.kind.name, frames[boss.kind.name],
                                                 round(boss.kind.radius * 5.2), row + 101)
    return cells


def build_objects(theme: str) -> None:
    art = keyed(RAW / f"objects_{theme}.jpg")
    boxes = sorted(blobs(art, 4))
    wall = art.crop(boxes[0])
    inset = round(wall.width * 0.04)  # lose the outline so neighbouring blocks join
    wall = wall.crop((inset, inset, wall.width - inset, wall.height - inset))
    part, brightness = WALL_STYLE[theme]
    wall = wall.crop((0, 0, round(wall.width * part), round(wall.height * part)))
    wall = ImageEnhance.Brightness(wall.resize((TILE, TILE), Image.Resampling.LANCZOS)).enhance(brightness)
    ImageDraw.Draw(wall).rectangle((0, 0, TILE - 1, TILE - 1), outline=(20, 16, 14, 255))
    wall.save(ASSETS / "tiles" / f"wall_{theme}.png")
    for number, box in enumerate(boxes[1:], start=1):
        prop = art.crop(box)
        prop.thumbnail((320, 320), Image.Resampling.LANCZOS)
        outlined(prop).save(ASSETS / "props" / f"{theme}_{number}.png")


def build_quest() -> None:
    """Quest pictures: the people to save, what to collect, the way out and the helicopter."""
    folder = ASSETS / "quest"
    folder.mkdir(parents=True, exist_ok=True)
    art = keyed(RAW / "civilians.jpg")
    people = [alone(art.crop(box)) for box in blobs(art, 24)]  # 4 people x 6 walk frames
    scale = 70 / max(max(p.size) for p in people)
    people = [shrink(p, scale) for p in people]
    cell = max(max(p.size) for p in people) + 4
    sheet = Image.new("RGBA", (cell * 6, cell * 4))
    for i, person in enumerate(people):
        sheet.alpha_composite(person, (i % 6 * cell + (cell - person.width) // 2,
                                       i // 6 * cell + (cell - person.height) // 2))
    sheet.save(folder / "civilians.png")

    art = keyed(RAW / "quest_objects.jpg")
    fuel, syringe, left, right = sorted(blobs(art, 4))
    gate = (left[0], min(left[1], right[1]), right[2], max(left[3], right[3]))
    for name, box, longest in (("fuel", fuel, 46), ("syringe", syringe, 52), ("gate", gate, TILE * 4)):
        picture = art.crop(box)
        picture.thumbnail((longest, longest), Image.Resampling.LANCZOS)
        outlined(picture).save(folder / f"{name}.png")

    art = keyed(RAW / "heli.jpg")
    for name, box, longest in zip(("heli", "rotor"), sorted(blobs(art, 2)), (460, 380)):
        picture = art.crop(box)
        picture.thumbnail((longest, longest), Image.Resampling.LANCZOS)
        picture.save(folder / f"{name}.png")


def build_planks() -> None:
    art = keyed(RAW / "planks.jpg")
    for number, box in enumerate(blobs(art, 4)):
        plank = art.crop(box).resize((round(104 * ZOOM), round(15 * ZOOM)), Image.Resampling.LANCZOS)
        outlined(plank).save(ASSETS / "sprites" / f"plank_{number}.png")


ICON_SHEETS = {
    "icons_guns": ("pistol", "smg", "shotgun", "jack_shotgun", "rifle", "sniper", "flamethrower", "rpg"),
    "icons_items": ("medkit", "fullkit", "armor", "speed", "health", "reload", "repair", "ammo"),
    "icons_arms": ("duals", "deagle", "magnum", "frag", "cluster", "mine", "molotov", "tags"),
    "icons_deploy": ("wire", "fixall"),
}


ICON_SHEETS["icons_gear"] = ("scope", "accuracy", "magazine")
ICON_COLUMNS = {"icons_guns": 2, "icons_items": 4, "icons_gear": 3, "icons_arms": 4, "icons_deploy": 2}


def build_icons() -> None:
    folder = ASSETS / "icons"
    folder.mkdir(parents=True, exist_ok=True)
    for sheet, names in ICON_SHEETS.items():
        art = keyed(RAW / f"{sheet}.jpg")
        # The sheet is a known grid, so order by rows of that width rather than guessing.
        boxes = sorted(blobs(art, len(names)), key=lambda b: b[1] + b[3])
        columns = ICON_COLUMNS[sheet]
        ordered = [box for i in range(0, len(boxes), columns) for box in sorted(boxes[i:i + columns])]
        for name, box in zip(names, ordered):
            picture = art.crop(box)
            picture.thumbnail((360, 240), Image.Resampling.LANCZOS)
            picture.save(folder / f"{name}.png")


def build_effect(name: str, count: int, longest: int) -> None:
    """One row of animation frames -> a strip of square cells, standing on a common floor."""
    art = keyed(RAW / f"{name}.jpg")
    crops = [art.crop(box) for box in sorted(blobs(art, count))]
    scale = longest * ZOOM / max(max(c.size) for c in crops)
    sprites = [shrink(c, scale) for c in crops]
    cell = max(max(s.size) for s in sprites)
    frames = []
    for sprite in sprites:
        frame = Image.new("RGBA", (cell, cell))
        frame.alpha_composite(sprite, ((cell - sprite.width) // 2, cell - sprite.height))
        frames.append(frame)
    strip([frames]).save(ASSETS / "sprites" / f"{name}.png")


def build_background(theme: str) -> None:
    art = Image.open(RAW / f"bg_{theme}.jpg").convert("RGB")
    target = (round(1296 * ZOOM), round(720 * ZOOM))
    scale = max(target[0] / art.width, target[1] / art.height)
    art = art.resize((round(art.width * scale), round(art.height * scale)), Image.Resampling.LANCZOS)
    left, top = (art.width - target[0]) // 2, (art.height - target[1]) // 2
    art = art.crop((left, top, left + target[0], top + target[1]))
    ImageEnhance.Brightness(art).enhance(0.82).save(ASSETS / "backgrounds" / f"{theme}.jpg", quality=90)


def main() -> None:
    for folder in ("sprites", "tiles", "props", "backgrounds"):
        (ASSETS / folder).mkdir(parents=True, exist_ok=True)
    build_players()
    build_planks()
    build_icons()
    build_quest()
    build_effect("grave", 4, 70)
    build_effect("fire", 5, 60)
    cells = {}
    for theme in THEMES:
        build_background(theme)
        build_objects(theme)
        cells[theme] = build_zombies(theme)
    cells["bosses"] = build_bosses()
    (ASSETS / "sprites" / "zombies.json").write_text(json.dumps(cells))


if __name__ == "__main__":
    main()
