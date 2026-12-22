"""Generate the top-down sprite sheets. Run: python tools/make_sprites.py

Everything faces east (0 degrees); the game rotates it. Art is drawn small and doubled.

player.png      one row per gun (pistol, smg, shotgun, rifle, sniper): 6 walk + 4 reload frames
zombie_*.png    rows: walk, attack, death; 6 frames each
barrel.png      4 states: whole, dented, broken, wreck
"""

import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

OUT = Path(__file__).resolve().parent.parent / "assets" / "sprites"
OUTLINE = (18, 18, 24, 255)
SKIN = (222, 174, 134, 255)
METAL = (58, 62, 72, 255)
WOOD = (132, 88, 50, 255)
BLOOD = (128, 22, 26, 255)

STRIDE = (0, 2, 3, 0, -2, -3)


def outlined(img: Image.Image) -> Image.Image:
    edge = Image.new("RGBA", img.size, OUTLINE)
    edge.putalpha(img.getchannel("A").filter(ImageFilter.MaxFilter(3)))
    edge.alpha_composite(img)
    return edge


def double(img: Image.Image) -> Image.Image:
    return img.resize((img.width * 2, img.height * 2), Image.Resampling.NEAREST)


# gun: (barrel end x, body start x, half width)
GUNS = {"pistol": (23, 19, 1), "smg": (25, 17, 2), "shotgun": (29, 15, 1),
        "rifle": (29, 14, 2), "sniper": (31, 13, 1)}


def player(gun: str, frame: int) -> Image.Image:
    """32x32 cell, body centred, gun pointing east. Frames 6-9 are the reload."""
    img = Image.new("RGBA", (32, 32))
    d = ImageDraw.Draw(img)
    stride = STRIDE[frame] if frame < 6 else 0
    d.rectangle((13 + stride, 9, 18 + stride, 12), fill=(48, 44, 40))  # left boot
    d.rectangle((13 - stride, 19, 18 - stride, 22), fill=(48, 44, 40))

    end, start, half = GUNS[gun]
    reload = frame - 6  # -1 or lower while not reloading
    hand_x, hand_y = 19, 17
    if reload >= 0:  # off hand drops to the pouch and comes back with a magazine
        hand_x, hand_y = ((18, 20), (14, 22), (16, 21), (19, 18))[reload]
    d.line((13, 11, 19, 14), fill=(46, 82, 126), width=3)
    d.line((13, 21, hand_x - 2, hand_y + 1), fill=(46, 82, 126), width=3)

    d.rectangle((start, 16 - half, end, 15 + half), fill=METAL)
    if gun in ("shotgun", "sniper", "rifle"):
        d.rectangle((start - 3, 16 - half, start + 1, 15 + half), fill=WOOD if gun != "rifle" else METAL)
    if gun == "shotgun":
        d.rectangle((21, 15, 25, 17), fill=WOOD)
    if gun == "sniper":
        d.rectangle((17, 13, 23, 14), fill=(28, 30, 36))  # scope
    if gun in ("rifle", "smg"):
        d.rectangle((20, 16 + half, 22, 17 + half), fill=METAL)

    d.ellipse((18, 13, 22, 17), fill=SKIN)  # trigger hand
    d.ellipse((hand_x - 2, hand_y - 2, hand_x + 2, hand_y + 2), fill=SKIN)
    if reload in (1, 2):
        d.rectangle((hand_x, hand_y - 1, hand_x + 3, hand_y + 1), fill=METAL)

    d.ellipse((8, 8, 18, 24), fill=(60, 104, 156))  # shoulders
    d.ellipse((10, 11, 20, 21), fill=(84, 62, 44))  # hair
    d.ellipse((16, 13, 20, 19), fill=SKIN)
    return double(outlined(img))


def zombie(size: int, skin: tuple, shirt: tuple, action: str, frame: int, bloat: int = 0, bulk: float = 1.0):
    """size x size cell. bulk widens shoulders, bloat grows a belly."""
    img = Image.new("RGBA", (size, size))
    d = ImageDraw.Draw(img)
    c = size // 2
    s = size / 32  # proportions are designed on a 32 px cell
    body = int(7 * s * bulk)

    def p(*values: float) -> tuple:
        return tuple(round(c + v * s) for v in values)

    if action == "death":
        grow = min(frame, 4)
        d.ellipse(p(-5 - grow * 2, -4 - grow * 1.6, 5 + grow * 2, 4 + grow * 1.6), fill=BLOOD)
        spread = 1 + frame * 0.5
        d.ellipse(p(-4 - spread, -5, 4 + spread, 5), fill=shirt)
        d.line(p(2, -4, 6 + spread, -6 - spread), fill=skin, width=round(2 * s))
        d.line(p(2, 4, 6 + spread, 6 + spread), fill=skin, width=round(2 * s))
        d.ellipse(p(3 + spread, -3, 9 + spread, 3), fill=skin)
        return outlined(img)

    stride = STRIDE[frame]
    for side, step in ((-1, stride), (1, -stride)):
        d.ellipse(p(step - 3, side * 5 - 2, step + 3, side * 5 + 2), fill=(54, 48, 44))
    lunge = (0, 2, 4, 5, 3, 1)[frame] if action == "attack" else 0
    for side, sway in ((-1, stride * 0.4), (1, -stride * 0.4)):
        reach = 10 + lunge + sway
        shoulder = side * body / s * 0.8
        d.line(p(0, shoulder, reach, side * (3 if lunge < 3 else 1.5)), fill=skin, width=max(2, round(2.6 * s * bulk)))
        hand = side * (3 if lunge < 3 else 1.5)
        d.ellipse(p(reach - 1, hand - 1.5, reach + 2, hand + 1.5), fill=skin)
    d.ellipse((c - int(5 * s), c - body - int(s), c + int(4 * s), c + body + int(s)), fill=shirt)
    if bloat:
        d.ellipse(p(-bloat, -bloat, bloat, bloat), fill=skin)
        for spot in ((-4, -3), (2, 4), (-1, 5), (4, -2)):
            d.ellipse(p(spot[0] - 1, spot[1] - 1, spot[0] + 1, spot[1] + 1), fill=(214, 226, 92))
    head = 4.5 if bulk <= 1 else 4
    d.ellipse(p(1 - head, -head, 1 + head, head), fill=skin)
    d.point([p(3, -2), p(3, 2)], fill=(240, 60, 40))
    d.line(p(-3, -1, 0, 1), fill=BLOOD)
    return outlined(img)


ZOMBIES = {  # name: (drawn size, skin, shirt, bloat, bulk)
    "walker": (32, (118, 158, 92), (104, 88, 76), 0, 1.0),
    "runner": (32, (176, 150, 112), (150, 46, 40), 0, 0.85),
    "brute": (48, (88, 124, 86), (58, 52, 72), 0, 1.35),
    "bloater": (40, (150, 168, 70), (86, 74, 50), 8, 1.0),
}


def barrel(state: int) -> Image.Image:
    img = Image.new("RGBA", (24, 24))
    d = ImageDraw.Draw(img)
    if state == 3:  # wreck: scattered staves
        for x, y, x2, y2 in ((3, 5, 9, 9), (14, 3, 17, 10), (6, 16, 13, 19), (16, 15, 21, 18)):
            d.line((x, y, x2, y2), fill=(128, 66, 40), width=2)
        return double(outlined(img))
    d.ellipse((2, 2, 21, 21), fill=(150, 72, 40))
    d.ellipse((5, 5, 18, 18), fill=(176, 92, 48), outline=(92, 44, 30))
    d.ellipse((7, 7, 10, 10), fill=(60, 36, 28))
    if state >= 1:
        d.line((11, 4, 14, 11, 19, 13), fill=(52, 28, 20))
    if state == 2:
        d.polygon(((13, 13), (22, 16), (17, 22)), fill=(0, 0, 0, 0))
        d.line((4, 15, 10, 12, 12, 19), fill=(52, 28, 20), width=2)
    return double(outlined(img))


def strip(frames: list[list[Image.Image]]) -> Image.Image:
    cell = frames[0][0].width
    sheet = Image.new("RGBA", (cell * len(frames[0]), cell * len(frames)))
    for row, images in enumerate(frames):
        for col, image in enumerate(images):
            sheet.paste(image, (col * cell, row * cell))
    return sheet


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    strip([[player(gun, f) for f in range(10)] for gun in GUNS]).save(OUT / "player.png")
    for name, (size, skin, shirt, bloat, bulk) in ZOMBIES.items():
        rows = [
            [double(zombie(size, (*skin, 255), (*shirt, 255), action, f, bloat, bulk)) for f in range(6)]
            for action in ("walk", "attack", "death")
        ]
        strip(rows).save(OUT / f"zombie_{name}.png")
    strip([[barrel(state) for state in range(4)]]).save(OUT / "barrel.png")


if __name__ == "__main__":
    main()
