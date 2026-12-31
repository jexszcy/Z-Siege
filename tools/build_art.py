"""Turn the generated pictures in art/raw into game assets. Run: python tools/build_art.py

art/raw/anim holds one picture per animation, a grid of 12 frames (some came as 24) on flat magenta:
    <theme>_<kind>_walk|attack|death.jpg   every location's dead
    <theme>_flyer_fly.jpg, <theme>_summoner_summon.jpg, skeleton_rise.jpg
    boss_<kind>_....jpg                    the bosses, the same everywhere
    player_<survivor>_<gun>_walk|reload.jpg, player_<survivor>_repair.jpg
    civilian_<n>.jpg, grave.jpg, fire.jpg
and single pictures: wall_<theme>.jpg, props_<theme>.jpg, planks.jpg, quest_objects.jpg, heli.jpg.

A picture that has not been generated yet is made from the first set of paintings in art/raw
(zombies_*, mutants_*, chars_*, objects_* and so on), so the game always builds.
Creatures are seen from straight above; walls and props from above, tilted a little.
"""

import json
import math
import random
import sys
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFilter, ImageStat

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from config import TILE_SIZE, ZOOM  # noqa: E402
from maps.generator import PROPS  # noqa: E402
from systems import bosses  # noqa: E402
from systems.characters import ROSTER  # noqa: E402
from systems.weapons import WEAPONS  # noqa: E402

TILE = round(TILE_SIZE * ZOOM)
RAW = ROOT / "art" / "raw"
ANIM = RAW / "anim"
FRAMES = 12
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
PLAYER_SCALE = 0.265  # makes a survivor as big as a walker
SHOULDERS = 84  # screen px across a survivor's shoulders in the animation sheets
# Flow drew some poses smaller than others: one correction per gun, from the width of the heads
GUN_SIZE = {"pistol": 1.05, "duals": 0.96, "deagle": 0.95, "magnum": 0.97, "smg": 1.03, "shotgun": 0.99,
            "jack_shotgun": 1.04, "rifle": 1.09, "lmg": 1.09, "sniper": 1.1, "flamethrower": 1.06, "rpg": 1.07}
# sheets with a few bad frames (turned away, arms lost): the ones worth keeping
USE = {"player_gunslinger_jack_shotgun_reload": (0, 1, 6, 7, 8, 11),  # the rest show a shotgun with no drum
       "player_juggernaut_jack_shotgun_reload": (0, 6, 7, 8, 9, 10, 11),  # the rest swap guns
       "player_juggernaut_rifle_reload": (0, 1, 2, 5, 6, 7, 8, 9, 10, 11),  # the gun jumps level in two
       "player_gunslinger_sniper_reload": (0, 1, 2, 3, 4, 5, 6, 7, 8, 10, 11),  # and level in one
       "forest_flyer_fly": (9, 0, 1, 10, 2, 8, 3, 5, 6, 8, 2, 7)}  # put in order: one flap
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


def figures(img: Image.Image, hose: bool = False) -> list:
    """The frames of an animation grid in reading order, each with the loose bits that belong to it."""
    step = 4
    small = img.getchannel("A").resize((img.width // step, img.height // step)).point(lambda v: 255 if v > 100 else 0)
    width, height = small.size
    pixels, seen, parts = small.load(), set(), []
    for start in ((x, y) for y in range(height) for x in range(width)):
        if not pixels[start] or start in seen:
            continue
        seen.add(start)
        members, stack = [], [start]
        while stack:
            x, y = stack.pop()
            members.append((x, y))
            for near in ((x + i, y + j) for i in (-1, 0, 1) for j in (-1, 0, 1)):
                if 0 <= near[0] < width and 0 <= near[1] < height and pixels[near] and near not in seen:
                    seen.add(near)
                    stack.append(near)
        parts.append(members)
    parts.sort(key=len, reverse=True)
    count = 24 if sum(len(p) > len(parts[0]) * 0.3 for p in parts) > 18 else 12
    cols = 6 if count == 24 or img.width > img.height * 3 else 4  # a wide strip is half of a two-animation sheet
    if len(parts) < count:
        raise ValueError(f"expected {count} frames, found {len(parts)}")

    def middle(members: list) -> tuple:
        return sum(x for x, _ in members) / len(members), sum(y for _, y in members) / len(members)

    mains = sorted(parts[:count], key=lambda p: middle(p)[1])
    mains = [p for i in range(0, count, cols) for p in sorted(mains[i:i + cols], key=lambda p: middle(p)[0])]
    centres = [middle(p) for p in mains]
    owned = [list(p) for p in mains]
    for part in parts[count:]:  # a staff's orb, a claw slash: to the nearest frame, if it is near
        x, y = middle(part)
        gap, index = min((abs(x - cx) + abs(y - cy), i) for i, (cx, cy) in enumerate(centres))
        if gap < width / cols * 0.6 and len(part) > 6:
            owned[index] += part
    # The flamethrower's hose is too thin for the small copy. Each frame grows into what a thickened copy
    # joins to it, all frames at once, so two that touch meet halfway. Only for those sheets: elsewhere it
    # brings back the tip of a thin barrel without the barrel.
    if hose:
        faint = img.getchannel("A").filter(ImageFilter.MaxFilter(5)).resize(small.size).point(
            lambda v: 255 if v > 40 else 0).load()
        label = {point: i for i, members in enumerate(owned) for point in members}
        reached = list(label)
        for x, y in reached:  # grows while it is walked: breadth first
            for near in ((x + i, y + j) for i in (-1, 0, 1) for j in (-1, 0, 1)):
                if 0 <= near[0] < width and 0 <= near[1] < height and near not in label and faint[near]:
                    label[near] = label[x, y]
                    reached.append(near)
                    owned[label[near]].append(near)
    frames = []
    for members in owned:
        mask = Image.new("L", small.size)
        for point in members:
            mask.putpixel(point, 255)
        mask = mask.filter(ImageFilter.MaxFilter(3)).resize(img.size, Image.Resampling.NEAREST)
        figure = img.copy()
        figure.putalpha(ImageChops.multiply(img.getchannel("A"), mask))
        frames.append(figure.crop(figure.getchannel("A").point(lambda v: 255 if v > 40 else 0).getbbox()))
    return frames


def anim(name: str) -> list | None:
    """The 12 frames of a generated sheet, or None while it has not been painted."""
    path = ANIM / f"{name}.jpg"
    if not path.exists():
        return None
    frames = figures(keyed(path), hose="flamethrower" in name)
    frames = frames[::len(frames) // FRAMES]
    keep = USE.get(name, range(FRAMES))
    return [frames[keep[i * len(keep) // FRAMES]] for i in range(FRAMES)]


def lined_up(crops: list) -> list:
    """Frames of one creature on a common canvas, shifted until the body sits still and only limbs move."""
    pad = 48
    size = (max(c.width for c in crops) + pad * 2, max(c.height for c in crops) + pad * 2)
    canvases = []
    for crop in crops:
        canvas = Image.new("RGBA", size)
        canvas.alpha_composite(crop, ((size[0] - crop.width) // 2, (size[1] - crop.height) // 2))
        canvases.append(canvas)
    step = 3
    small = [c.resize((size[0] // step, size[1] // step)).convert("L") for c in canvases]
    result = [canvases[0]]
    reach = pad // step
    for canvas, grey in zip(canvases[1:], small[1:]):
        def miss(move: tuple) -> float:
            return ImageStat.Stat(ImageChops.difference(small[0], ImageChops.offset(grey, *move))).sum[0]

        def best(centre: tuple, span: int, stride: int) -> tuple:
            return min(((centre[0] + x, centre[1] + y) for x in range(-span, span + 1, stride)
                        for y in range(-span, span + 1, stride)), key=miss)

        dx, dy = best(best((0, 0), reach, 4), 3, 1)  # coarse, then fine
        result.append(ImageChops.offset(canvas, dx * step, dy * step))
    return result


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


def torso(frame: Image.Image) -> tuple[float, float, int]:
    """Middle of the shoulders and how wide they are: the columns where the figure is tallest.
    A gun or a boot sticking out is thin, so it does not count."""
    alpha = frame.getchannel("A").point(lambda v: 255 if v > 100 else 0)
    spans = []
    for x in range(frame.width):
        box = alpha.crop((x, 0, x + 1, frame.height)).getbbox()
        spans.append((box[3] - box[1], x, (box[1] + box[3]) / 2) if box else (0, x, 0))
    tall = max(spans)[0]
    wide = [(x, y) for span, x, y in spans if span > tall * 0.72]
    return sum(x for x, _ in wide) / len(wide), sum(y for _, y in wide) / len(wide), tall


# posed() goes by a figure's height, so a sheet that shows legs comes out small: scaled back up until the
# head is as big as on the same survivor's other guns
SIZE = {"player_juggernaut_rpg_walk": 1.01, "player_juggernaut_rpg_reload": 1.12,
        "player_marksman_duals_reload": 1.06,
        "player_demolitionist_rpg_walk": 0.95, "player_demolitionist_rpg_reload": 1.12,
        "player_demolitionist_flamethrower_reload": 1.1, "player_marksman_rpg_walk": 1.05,
        "player_marksman_rpg_reload": 1.14, "player_gunslinger_rpg_walk": 0.99,
        "player_gunslinger_rpg_reload": 1.18, "player_gunslinger_flamethrower_walk": 1.0,
        "player_gunslinger_pistol_reload": 1.05,
        "player_demolitionist_rifle_walk": 0.97, "player_demolitionist_rifle_reload": 1.1,
        "player_demolitionist_sniper_walk": 1.02, "player_demolitionist_sniper_reload": 1.12,
        "player_marksman_sniper_walk": 1.04, "player_marksman_sniper_reload": 1.12,
        "player_marksman_flamethrower_walk": 1.12, "player_marksman_flamethrower_reload": 1.12,
        "player_juggernaut_flamethrower_walk": 1.05, "player_juggernaut_flamethrower_reload": 1.18,
        "player_gunslinger_flamethrower_reload": 1.08,
        "player_survivor_lmg_walk": 1.08, "player_survivor_lmg_reload": 1.1,
        "player_gunslinger_lmg_walk": 1.12, "player_gunslinger_lmg_reload": 1.1,
        "player_juggernaut_lmg_walk": 1.07, "player_juggernaut_lmg_reload": 1.18,
        "player_marksman_lmg_walk": 1.11, "player_marksman_lmg_reload": 1.24,
        "player_demolitionist_lmg_walk": 1.02, "player_demolitionist_lmg_reload": 1.12,
        "player_gunslinger_pistol_walk": 1.03,
        "player_gunslinger_duals_walk": 1.07, "player_gunslinger_duals_reload": 1.2,
        "player_marksman_pistol_walk": 1.09, "player_marksman_pistol_reload": 1.19,
        "player_juggernaut_pistol_walk": 1.06, "player_juggernaut_pistol_reload": 1.06,
        "player_juggernaut_duals_walk": 1.06, "player_juggernaut_duals_reload": 1.06,
        "player_marksman_duals_walk": 1.08,
        "player_demolitionist_deagle_walk": 0.94,
        "player_juggernaut_magnum_walk": 1.06, "player_juggernaut_magnum_reload": 1.06,
        "player_gunslinger_smg_reload": 1.06, "player_marksman_smg_reload": 1.04,
        "player_juggernaut_smg_walk": 1.06, "player_juggernaut_smg_reload": 1.06,
        "player_demolitionist_smg_walk": 0.94,
        "player_gunslinger_shotgun_reload": 1.08, "player_gunslinger_magnum_reload": 1.12,
        "player_juggernaut_shotgun_walk": 1.06, "player_juggernaut_shotgun_reload": 1.06,
        "player_marksman_shotgun_reload": 1.04,
        "player_gunslinger_jack_shotgun_walk": 1.02, "player_gunslinger_jack_shotgun_reload": 1.08,
        "player_juggernaut_jack_shotgun_walk": 1.08, "player_juggernaut_jack_shotgun_reload": 1.08,
        "player_marksman_jack_shotgun_walk": 0.97, "player_marksman_jack_shotgun_reload": 1.02,
        "player_demolitionist_jack_shotgun_walk": 0.99, "player_demolitionist_jack_shotgun_reload": 1.12,
        "player_gunslinger_rifle_walk": 1.03, "player_gunslinger_rifle_reload": 1.16,
        "player_juggernaut_rifle_walk": 1.06, "player_juggernaut_rifle_reload": 1.06,
        "player_marksman_rifle_walk": 1.02, "player_marksman_rifle_reload": 1.04,
        "player_gunslinger_sniper_walk": 1.02, "player_gunslinger_sniper_reload": 1.18,
        "player_juggernaut_sniper_walk": 1.14, "player_juggernaut_sniper_reload": 1.16,
        "player_demolitionist_duals_walk": 1.07,
        "player_demolitionist_flamethrower_walk": 0.93,
        "player_demolitionist_shotgun_walk": 0.92}


def posed(frames: list, size: float = 1.0) -> list:
    """Survivor frames at game size, each with the point it turns about."""
    scale = size * SHOULDERS * ZOOM / 1.5 / sorted(torso(f)[2] for f in frames)[len(frames) // 2]
    out = []
    for frame in frames:
        x, y, _ = torso(frame)
        out.append((shrink(frame, scale), (x * scale + 2, y * scale + 2)))
    return out


BORROWS = {"lmg": "rifle"}  # guns added after the first paintings


def old_poses() -> dict:
    """survivor -> a (sprite, anchor) per gun, from the first paintings of every gun pose."""
    survivors, torsos, scale = {}, [], PLAYER_SCALE * ZOOM
    for character in ROSTER:  # the plain survivor comes first and sets the anchors
        art = keyed(RAW / f"chars_{character.key}.jpg")
        unit = 2064 / art.width  # Flow draws it smaller than the reference
        painted = [w for w in WEAPONS if w.key not in BORROWS]
        boxes = blobs(art, len(painted))
        if not torsos:
            for spec, (left, top, _, bottom) in zip(painted, boxes):
                x, y = TORSO.get(spec.key, (BACK, (bottom - top) * unit / 2))
                torsos.append((left * unit + x, top * unit + y))
        survivors[character.key] = [
            (shrink(art.crop(box), scale * unit * size),
             ((at[0] - box[0] * unit) * scale * size + 2, (at[1] - box[1] * unit) * scale * size + 2))
            for box, at, size in zip(boxes, torsos, (GUN_SIZE[w.key] for w in painted))]
        for spec in WEAPONS[len(painted):]:  # its own walk and reload sheets replace this once painted
            survivors[character.key].append(survivors[character.key][[w.key for w in painted].index(BORROWS[spec.key])])
    return survivors


def cell_for(poses: list) -> int:
    """A cell every frame fits in, however it is turned about its anchor."""
    reach = max(max(x, s.width - x, y, s.height - y) for s, (x, y) in poses)
    return int(reach) * 2 + 24


def build_players() -> None:
    """One sheet per gun (walk, reload) and one for repairing, so only what is in hand is loaded."""
    old = old_poses()
    cells, muzzles = {}, {}
    for character in ROSTER:
        key = character.key
        muzzles[key] = []
        for index, spec in enumerate(WEAPONS):
            name = f"player_{key}_{spec.key}"
            pose = old[key][index]
            walk_art, reload_art = anim(f"{name}_walk"), anim(f"{name}_reload")
            walk = posed(walk_art, SIZE.get(f"{name}_walk", 1.0)) if walk_art else [pose] * FRAMES
            reload = posed(reload_art, SIZE.get(f"{name}_reload", 1.0)) if reload_art else None
            cell = cell_for(walk + (reload or []))
            sway = [0] * FRAMES if walk_art else [round(3 * math.sin(i * math.tau / FRAMES)) for i in range(FRAMES)]
            rows = [[place(cell, sprite, at, sway[i]) for i, (sprite, at) in enumerate(walk)]]
            if reload:
                rows.append([place(cell, sprite, at) for sprite, at in reload])
            else:
                sprite, at = walk[0]
                dips = [math.sin(math.pi * (i + 1) / (FRAMES + 1)) for i in range(FRAMES)]
                rows.append([place(cell, sprite, at, -20 * d, -5 * d) for d in dips])
            strip(rows).save(ASSETS / "sprites" / f"{name}.png")
            cells[f"{key}_{spec.key}"] = cell
            muzzles[key].append(round(max(sprite.width - at[0] for sprite, at in walk) - 2))
        repair_art = anim(f"player_{key}_repair")
        if repair_art:
            repair = posed(repair_art)
            cell = cell_for(repair)
            strip([[place(cell, sprite, at) for sprite, at in repair]]).save(ASSETS / "sprites" / f"player_{key}_repair.png")
            cells[f"{key}_repair"] = cell
    (ASSETS / "sprites" / "player.json").write_text(json.dumps({"cell": cells, "muzzle": muzzles}))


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


def area(frame: Image.Image) -> int:
    return sum(frame.getchannel("A").point(lambda v: 1 if v > 100 else 0).histogram()[1:2])


def resized(frames: list, factor: float) -> list:
    return [f.resize((max(1, round(f.width * factor)), max(1, round(f.height * factor))), Image.Resampling.LANCZOS)
            for f in frames]


def zombie_sheet(theme: str, kind: str, name: str, old: list, longest: int, seed: int) -> int:
    """Rows of 12 frames: walk, attack, death and, for some, a special (fly, summon or rise).
    name: the generated sheets; old: walk frames to use while the walk sheet is missing.
    Returns the cell size."""
    walk = anim(f"{name}_walk")
    fresh = walk is not None
    walk = walk or [old[i * len(old) // FRAMES] for i in range(FRAMES)]
    special = {"flyer": "fly", "summoner": "summon", "skeleton": "rise"}.get(kind.removeprefix("boss_"))
    extra = anim(f"{name}_{special}") if special else None
    folded = 0.8 if special == "fly" and extra else 1.0  # folded wings take less room than spread ones
    walk = resized(walk, longest * folded * ZOOM / max(max(c.size) for c in walk))
    size = sorted(area(f) for f in walk)[FRAMES // 2]

    def matched(frames: list | None, standing: int) -> list | None:
        """Another sheet of the same creature, brought to the walk's size."""
        return frames and resized(frames, (size / area(frames[standing])) ** 0.5)

    attack, death = matched(anim(f"{name}_attack"), 0), matched(anim(f"{name}_death"), 0)
    if special == "fly" and extra:  # sized by its wingspan
        extra = resized(extra, longest * ZOOM / max(max(c.size) for c in extra))
    elif extra:
        extra = matched(extra, -1 if special == "rise" else 0)  # a rising one starts as a mound of earth
    sheets = [walk, attack or [], death or [], extra or []]
    frames = [outlined(f) for f in (lined_up([f for sheet in sheets for f in sheet]) if fresh else
                                    [f for sheet in sheets for f in sheet])]
    walking = [f.getbbox() for f in frames[:FRAMES]] if fresh else []
    pivot = ((min(b[0] for b in walking) + max(b[2] for b in walking)) / 2,
             (min(b[1] for b in walking) + max(b[3] for b in walking)) / 2) if fresh else None
    poses = []
    for frame in frames:
        box = frame.getbbox()
        at = (pivot[0] - box[0], pivot[1] - box[1]) if fresh else ((box[2] - box[0]) / 2, (box[3] - box[1]) / 2)
        poses.append((frame.crop(box), at))
    cell = int(max(cell_for(poses) - 24, longest * ZOOM * 1.3)) // 2 * 2 + 4
    rows, start = [], 0
    for sheet in sheets:
        rows.append([place(cell, sprite, at) for sprite, at in poses[start:start + len(sheet)]])
        start += len(sheet)

    sprite, at = poses[0]
    if not rows[1]:  # no painted attack yet: lunge
        lunge = (0, 0.02, 0.05, 0.08, 0.11, 0.13, 0.15, 0.15, 0.11, 0.08, 0.05, 0.02)
        rows[1] = [place(cell, sprite, at, dx=longest * ZOOM * step) for step in lunge]
    if not rows[2]:  # nor a death: topple into a pool of blood
        for i in range(FRAMES):
            body = ImageEnhance.Brightness(sprite).enhance(1 - i * 0.045)
            shrunk = 1 - i * 0.012
            body = body.resize((round(body.width * shrunk), round(body.height * shrunk)))
            frame = blood_pool(cell, longest * ZOOM * (0.12 + i * 0.035), seed)
            frame.alpha_composite(place(cell, body, (body.width / 2, body.height / 2), i * 7))
            rows[2].append(frame)
    if not rows[3]:
        rows.pop()
    folder = ASSETS / "sprites" / theme
    folder.mkdir(parents=True, exist_ok=True)
    strip(rows).save(folder / f"zombie_{kind}.png")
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
    return {kind: zombie_sheet(theme, kind,
                               "skeleton" if kind == "skeleton" else
                               f"{theme}_{'splitter' if kind in SPLITS else kind}",
                               frames[kind], longest, row * 10 + 1)
            for row, (kind, longest) in enumerate(sizes.items())}


def build_bosses() -> dict:
    """One look per boss, whatever the map."""
    cells = {}
    for name, group in BOSS_SHEETS:
        frames = walk_rows(name, {boss.kind.name: 0 for boss in group})
        for row, boss in enumerate(group):
            kind = boss.kind.name
            cells[kind] = zombie_sheet("bosses", kind, kind, frames[kind], round(boss.kind.radius * 5.2), row + 101)
    return cells


def footprint(theme: str, number: int) -> tuple[int, int]:
    return next((w, h) for n, w, h, _ in PROPS[theme] if n == number)


def build_objects(theme: str) -> None:
    """The wall block and the three props. New art is tilted: a front face below the top."""
    old = keyed(RAW / f"objects_{theme}.jpg")
    old_boxes = sorted(blobs(old, 4))
    painted = ANIM / f"wall_{theme}.jpg"
    if painted.exists():
        art = keyed(painted)
        wall = art.crop(blobs(art, 1)[0])
        inset = round(wall.width * 0.03)  # lose the outline so neighbouring blocks join
        wall = wall.crop((inset, 0, wall.width - inset, wall.height))
        wall = wall.resize((TILE, round(wall.height * TILE / wall.width)), Image.Resampling.LANCZOS)
        wall = ImageEnhance.Brightness(wall).enhance(WALL_STYLE[theme][1])  # walls sit back from the actors
    else:
        wall = old.crop(old_boxes[0])
        inset = round(wall.width * 0.04)
        wall = wall.crop((inset, inset, wall.width - inset, wall.height - inset))
        part, brightness = WALL_STYLE[theme]
        wall = wall.crop((0, 0, round(wall.width * part), round(wall.height * part)))
        wall = ImageEnhance.Brightness(wall.resize((TILE, TILE), Image.Resampling.LANCZOS)).enhance(brightness)
        ImageDraw.Draw(wall).rectangle((0, 0, TILE - 1, TILE - 1), outline=(20, 16, 14, 255))
    wall.save(ASSETS / "tiles" / f"wall_{theme}.png")

    painted = ANIM / f"props_{theme}.jpg"
    art = keyed(painted) if painted.exists() else old
    boxes = sorted(blobs(art, 3)) if painted.exists() else old_boxes[1:]
    for number, box in enumerate(boxes, start=1):
        prop = art.crop(box)
        wide, tall = footprint(theme, number)
        if not painted.exists() and (wide > tall * 1.2 and prop.height > prop.width
                                     or tall > wide * 1.2 and prop.width > prop.height):
            prop = prop.rotate(90, expand=True)  # flat art may be turned to lie along its footprint
        prop.thumbnail((320, 320), Image.Resampling.LANCZOS)
        outlined(prop).save(ASSETS / "props" / f"{theme}_{number}.png")


def painted_or(name: str) -> Path:
    """The remade picture if there is one, else the first painting."""
    return ANIM / f"{name}.jpg" if (ANIM / f"{name}.jpg").exists() else RAW / f"{name}.jpg"


def build_quest() -> None:
    """Quest pictures: the people to save, what to collect, the way out and the helicopter."""
    folder = ASSETS / "quest"
    folder.mkdir(parents=True, exist_ok=True)
    art = keyed(RAW / "civilians.jpg")
    old = [alone(art.crop(box)) for box in blobs(art, 24)]  # 4 people x 6 walk frames
    rows = []
    for i in range(4):
        frames = anim(f"civilian_{i}")
        fresh = frames is not None
        frames = frames or [old[i * 6 + f // 2] for f in range(FRAMES)]
        scale = 70 / max(max(p.size) for p in frames)
        frames = [shrink(f, scale) for f in frames]
        rows.append(lined_up(frames) if fresh else frames)
    cell = max(max(p.size) for row in rows for p in row) // 2 * 2 + 4
    strip([[place(cell, p, (p.width / 2, p.height / 2)) for p in row] for row in rows]).save(folder / "civilians.png")

    art = keyed(painted_or("quest_objects"))
    try:
        parts = blobs(art, 4)
    except ValueError:  # a gate painted with an arch over it is one piece, not two halves
        parts = blobs(art, 3)
    fuel, syringe, *halves = sorted(parts)
    left, top, right, bottom = zip(*halves)
    gate = (min(left), min(top), max(right), max(bottom))
    for name, box, longest in (("fuel", fuel, 46), ("syringe", syringe, 52), ("gate", gate, TILE * 4)):
        picture = art.crop(box)
        picture.thumbnail((longest, longest), Image.Resampling.LANCZOS)
        outlined(picture).save(folder / f"{name}.png")

    art = keyed(painted_or("heli"))
    for name, box, longest in zip(("heli", "rotor"), sorted(blobs(art, 2)), (460, 380)):
        picture = art.crop(box)
        picture.thumbnail((longest, longest), Image.Resampling.LANCZOS)
        picture.save(folder / f"{name}.png")


def build_planks() -> None:
    art = keyed(painted_or("planks"))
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


def build_extra_icons() -> None:
    """The barricade and gear bag cards. Until painted they borrow a picture the game already has."""
    folder, painted = ASSETS / "icons", painted_or("icons_extra")
    gun = painted_or("icons_lmg")
    if gun.exists():
        art = keyed(gun)
        picture = art.crop(blobs(art, 1)[0])
        picture.thumbnail((360, 240), Image.Resampling.LANCZOS)
        picture.save(folder / "lmg.png")
    else:
        Image.open(folder / "rifle.png").save(folder / "lmg.png")
    if painted.exists():
        art = keyed(painted)
        for name, box in zip(("barricade", "pouch"), sorted(blobs(art, 2))):
            picture = art.crop(box)
            picture.thumbnail((360, 240), Image.Resampling.LANCZOS)
            picture.save(folder / f"{name}.png")
        return
    Image.open(ASSETS / "sprites" / "plank_0.png").save(folder / "barricade.png")
    Image.open(folder / "repair.png").save(folder / "pouch.png")


def build_effect(name: str, count: int, longest: int) -> None:
    """A strip of animation frames in square cells, standing on a common floor. count: frames in the first painting."""
    crops = anim(name)
    if not crops:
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


def build_app_icon() -> None:
    """The painted logo, its white corners cut away: the window's icon and the exe's."""
    art = Image.open(RAW / "app_logo.jpg").convert("RGBA")
    for corner in ((0, 0), (art.width - 1, 0), (0, art.height - 1), (art.width - 1, art.height - 1)):
        ImageDraw.floodfill(art, corner, (0, 0, 0, 0), thresh=60)
    art = art.crop(art.getbbox())
    art.resize((256, 256), Image.Resampling.LANCZOS).save(ASSETS / "icons" / "app.png")
    art.resize((256, 256), Image.Resampling.LANCZOS).save(
        ASSETS / "icons" / "app.ico", sizes=[(s, s) for s in (16, 24, 32, 48, 64, 128, 256)])


def main() -> None:
    for folder in ("sprites", "tiles", "props", "backgrounds"):
        (ASSETS / folder).mkdir(parents=True, exist_ok=True)
    build_players()
    build_planks()
    build_icons()
    build_extra_icons()
    build_app_icon()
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
