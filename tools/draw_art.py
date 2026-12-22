"""Draw the few pictures that were not generated, as magenta sheets for build_art.py.

Run: python tools/draw_art.py  (then python tools/build_art.py)
Makes art/raw/fire.jpg, grave.jpg, icons_gear.jpg and skeleton.jpg. Replace any of them with a
painted sheet of the same layout and do not run this again for it.
"""

import math
import random

from PIL import Image, ImageChops, ImageDraw, ImageEnhance

from build_art import RAW, blobs, keyed

MAGENTA = (255, 0, 255)
INK = (24, 18, 16)
BONE = (214, 200, 152)
SHADE = (166, 150, 108)


def sheet(width: int, height: int) -> tuple[Image.Image, ImageDraw.ImageDraw]:
    image = Image.new("RGB", (width, height), MAGENTA)
    return image, ImageDraw.Draw(image)


def bar(d, points, width: int, fill) -> None:
    """A thick limb with an ink rim and round joints."""
    for color, size in ((INK, width + 8), (fill, width)):
        d.line(points, fill=color, width=size, joint="curve")
        for x, y in points:
            d.ellipse((x - size / 2, y - size / 2, x + size / 2, y + size / 2), fill=color)


def oval(d, x: float, y: float, rx: float, ry: float, fill, rim: int = 4) -> None:
    d.ellipse((x - rx, y - ry, x + rx, y + ry), fill=fill, outline=INK, width=rim)


def skeleton() -> None:
    """Seen from above, facing right: skull between the shoulders, sword held forward."""
    image, d = sheet(1376, 768)
    for frame, stride in enumerate((-28, 0, 28, 0)):
        x, y = 172 + frame * 344, 384
        at = lambda px, py: (x + px, y + py)
        for side in (-1, 1):  # legs trail behind
            reach = stride * side
            bar(d, [at(-46, side * 16), at(-70 + reach / 2, side * 30), at(-98 + reach, side * 24)], 13, SHADE)
            oval(d, x - 104 + reach, y + side * 24, 17, 10, BONE)
        oval(d, x - 46, y, 20, 30, SHADE)
        bar(d, [at(-46, 0), at(4, 0)], 14, BONE)
        for i in range(4):
            half = 24 + i * 7
            for side in (-1, 1):
                bar(d, [at(-34 + i * 13, 0), at(-40 + i * 13, side * half * 0.7), at(-30 + i * 13, side * half)], 7, BONE)
        bar(d, [at(14, -52), at(8, 0), at(14, 52)], 15, BONE)
        for side in (-1, 1):
            oval(d, x + 12, y + side * 52, 16, 16, BONE)
            bar(d, [at(12, side * 52), at(46 - side * stride / 5, side * 60), at(84, side * 12)], 12, BONE)
        bar(d, [at(66, 0), at(96, 0)], 10, (92, 62, 40))  # grip, guard, blade
        bar(d, [at(98, -24), at(98, 24)], 11, (122, 96, 60))
        d.polygon([at(104, -11), at(166, -8), at(188, 0), at(166, 8), at(104, 11)], fill=(150, 140, 128), outline=INK)
        d.line([at(110, 0), at(176, 0)], fill=(116, 84, 62), width=3)
        for side in (-1, 1):
            oval(d, x + 84, y + side * 8, 11, 9, BONE)
        oval(d, x + 30, y, 38, 34, BONE, 5)
        oval(d, x + 20, y - 7, 20, 15, (232, 222, 180), 0)
        d.line([at(2, 4), at(18, -2), at(24, 8), at(38, 6)], fill=SHADE, width=3)
        for side in (-1, 1):
            oval(d, x + 58, y + side * 13, 9, 10, (60, 30, 80), 3)
            oval(d, x + 61, y + side * 13, 4, 5, (206, 130, 255), 0)
    image.save(RAW / "skeleton.jpg", quality=95)


def flame(d, x: float, y: float, size: float, color, rng: random.Random) -> None:
    """A round base with ragged tongues licking upward."""
    points = [(x + math.cos(a) * size, y + math.sin(a) * size * 0.62) for a in [i * math.pi / 8 for i in range(9)]]
    tongues = 5
    for i in range(tongues):
        left = x - size + i * 2 * size / tongues
        tall = size * (0.7 + 1.5 * math.sin(math.pi * (i + 0.5) / tongues)) * rng.uniform(0.7, 1.25)
        points += [(left, y - size * 0.2), (left + size / tongues + rng.uniform(-0.3, 0.3) * size, y - tall)]
    points.append((x + size, y - size * 0.2))
    d.polygon(points, fill=color)


def fire() -> None:
    image, d = sheet(1376, 768)
    for frame in range(5):
        rng = random.Random(frame + 3)
        x = 138 + frame * 275
        for size, color, drop in ((100, (206, 52, 16), 0), (72, (255, 132, 26), 14), (42, (255, 222, 108), 28)):
            flame(d, x, 500 + drop, size, color, rng)
    image.save(RAW / "fire.jpg", quality=95)


def grave() -> None:
    """A walker from the graveyard sheet, clawing further out of a mound each frame."""
    art = keyed(RAW / "zombies_graveyard.jpg")
    body = art.crop(sorted(blobs(art, 16), key=lambda b: (b[1], b[0]))[0]).rotate(-90, expand=True)
    body = body.resize((round(body.width * 1.6), round(body.height * 1.6)), Image.Resampling.LANCZOS)
    image, _ = sheet(1376, 768)
    # (point of the body over the hole as a share of it, how much shows)
    stages = (((0.2, 0.9), 34), ((0.5, 0.82), 66), ((0.5, 0.62), 80), ((0.5, 0.5), 112))
    for frame, ((ax, ay), radius) in enumerate(stages):
        x, y = 172 + frame * 344, 384
        rng = random.Random(7)
        mound = Image.new("RGBA", (340, 340))
        d = ImageDraw.Draw(mound)
        for _ in range(46):
            a, far = rng.uniform(0, math.tau), rng.uniform(40, 112)
            r = rng.uniform(13, 30)
            oval(d, 170 + math.cos(a) * far, 170 + math.sin(a) * far * 0.74, r, r * 0.75,
                 rng.choice(((82, 60, 44), (66, 48, 36), (98, 74, 52))), 3)
        d.ellipse((74, 98, 266, 242), fill=(34, 24, 20))
        risen = Image.new("RGBA", mound.size)
        risen.alpha_composite(body, (max(0, round(170 - body.width * ax)), max(0, round(170 - body.height * ay))),
                              (max(0, round(body.width * ax - 170)), max(0, round(body.height * ay - 170))))
        hole = Image.new("L", mound.size)
        ImageDraw.Draw(hole).ellipse((170 - radius, 170 - radius, 170 + radius, 170 + radius), fill=255)
        risen = ImageEnhance.Brightness(risen).enhance(0.75 + frame * 0.08)
        risen.putalpha(ImageChops.multiply(risen.getchannel("A"), hole))
        mound.alpha_composite(risen)
        d = ImageDraw.Draw(mound)
        for _ in range(9):  # soil still clinging in front
            a = rng.uniform(0.2, math.pi - 0.2)
            oval(d, 170 + math.cos(a) * (radius + 6), 170 + math.sin(a) * (radius + 6) * 0.8, 17, 12, (90, 66, 46), 3)
        image.paste(mound, (x - 170, y - 170), mound)
    image.save(RAW / "grave.jpg", quality=95)


def gear() -> None:
    image, d = sheet(1376, 768)
    steel, dark, light = (74, 78, 86), (44, 46, 52), (150, 156, 164)

    def box(left, top, right, bottom, fill, radius=14):
        d.rounded_rectangle((left, top, right, bottom), radius, fill=fill, outline=INK, width=6)

    box(70, 340, 390, 410, steel)  # scope: tube, two bells, turret, rings
    box(46, 312, 120, 438, dark)
    box(330, 300, 430, 450, dark)
    box(196, 288, 262, 346, steel, 10)
    for left in (140, 290):
        box(left, 326, left + 30, 424, dark, 6)
    oval(d, 414, 375, 12, 62, (96, 170, 220), 5)
    d.line((82, 356, 370, 356), fill=light, width=8)

    box(520, 316, 790, 400, steel)  # stabiliser: muzzle brake with a laser under it
    for i in range(4):
        box(556 + i * 52, 328, 580 + i * 52, 388, dark, 8)
    box(778, 332, 846, 384, dark, 8)
    box(560, 394, 760, 456, dark)
    oval(d, 764, 425, 20, 22, (240, 40, 40), 5)
    d.line((784, 425, 884, 425), fill=(255, 60, 50), width=10)
    d.line((540, 340, 760, 340), fill=light, width=7)

    oval(d, 1140, 430, 140, 140, steel, 8)  # drum magazine with rounds standing out of the neck
    oval(d, 1140, 430, 96, 96, dark, 6)
    oval(d, 1140, 430, 30, 30, light, 6)
    for i in range(6):
        a = i * math.tau / 6
        oval(d, 1140 + math.cos(a) * 64, 430 + math.sin(a) * 64, 14, 14, (196, 158, 70), 4)
    box(1098, 236, 1182, 312, steel, 8)
    for i in range(3):
        left = 1104 + i * 26
        d.polygon([(left, 214), (left + 11, 180), (left + 22, 214)], fill=(178, 108, 60), outline=INK)
        box(left, 210, left + 22, 250, (222, 180, 78), 4)
    image.save(RAW / "icons_gear.jpg", quality=95)


if __name__ == "__main__":
    skeleton()
    fire()
    grave()
    gear()
