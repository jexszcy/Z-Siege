"""Generate placeholder pixel-art sprite sheets. Run: python tools/make_sprites.py

robot_walk.png: 6 columns (frames) x 4 rows (down, left, right, up), 64 px cells.
"""

from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

OUT = Path(__file__).resolve().parent.parent / "assets" / "sprites"

OUTLINE = (20, 22, 30, 255)
BODY = (130, 148, 166, 255)
LIGHT = (184, 198, 210, 255)
DARK = (82, 94, 112, 255)
EYE = (255, 82, 64, 255)

BOB = (0, 1, 1, 0, 1, 1)
LIFT_LEFT = (0, 1, 2, 0, 0, 0)
LIFT_RIGHT = (0, 0, 0, 0, 1, 2)
STRIDE = (3, 2, 0, -3, -2, 0)


def robot(frame: int, facing: str) -> Image.Image:
    """One 32x32 frame facing "down", "up" or "left"."""
    img = Image.new("RGBA", (32, 32))
    d = ImageDraw.Draw(img)
    y = -BOB[frame]
    if facing == "left":
        stride = STRIDE[frame]
        d.rectangle((15 - stride, 22, 17 - stride, 28 - LIFT_RIGHT[frame]), fill=DARK)
        d.rectangle((15 + stride, 22, 17 + stride, 28 - LIFT_LEFT[frame]), fill=BODY)
        d.rectangle((12, 14 + y, 20, 23 + y), fill=BODY)
        d.rectangle((11, 5 + y, 20, 13 + y), fill=LIGHT)
        d.rectangle((11, 8 + y, 13, 10 + y), fill=EYE)
        d.line((16, 16 + y, 16 - stride, 22 + y), fill=DARK, width=3)
    else:
        lifts = (LIFT_LEFT[frame], LIFT_RIGHT[frame])
        for leg_x, arm_x, lift in zip((11, 18), (6, 23), lifts):
            d.rectangle((leg_x, 22, leg_x + 2, 28 - lift), fill=DARK)
            d.rectangle((arm_x, 15 + y - lift, arm_x + 2, 22 + y - lift), fill=DARK)
        d.rectangle((9, 14 + y, 22, 23 + y), fill=BODY)
        d.rectangle((11, 5 + y, 20, 13 + y), fill=LIGHT)
        if facing == "down":
            d.rectangle((12, 8 + y, 14, 10 + y), fill=EYE)
            d.rectangle((17, 8 + y, 19, 10 + y), fill=EYE)
            d.rectangle((13, 17 + y, 18, 20 + y), fill=LIGHT)
        else:
            for line_y in (16, 18, 20):
                d.line((12, line_y + y, 19, line_y + y), fill=DARK)
    d.line((15, 2 + y, 15, 4 + y), fill=DARK)
    d.point((15, 1 + y), fill=EYE)

    outline = Image.new("RGBA", img.size, OUTLINE)
    outline.putalpha(img.getchannel("A").filter(ImageFilter.MaxFilter(3)))
    cell = Image.new("RGBA", img.size)
    ImageDraw.Draw(cell).ellipse((8, 26, 23, 31), fill=(0, 0, 0, 70))
    cell.alpha_composite(outline)
    cell.alpha_composite(img)
    return cell


def main() -> None:
    sheet = Image.new("RGBA", (6 * 32, 4 * 32))
    for frame in range(6):
        left = robot(frame, "left")
        right = left.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
        for row, cell in enumerate((robot(frame, "down"), left, right, robot(frame, "up"))):
            sheet.paste(cell, (frame * 32, row * 32))
    OUT.mkdir(parents=True, exist_ok=True)
    sheet.resize((sheet.width * 2, sheet.height * 2), Image.Resampling.NEAREST).save(OUT / "robot_walk.png")


if __name__ == "__main__":
    main()
