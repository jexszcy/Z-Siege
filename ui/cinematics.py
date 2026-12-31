"""The moments the game stops to tell you something: what to do, who has arrived, how it went."""

import math
from functools import cache

import pygame

import config
from engine import asset_manager as assets
from systems import quests
from systems.bosses import Boss
from ui.widgets import (ALERT, AMBER, BONE, DIM, EDGE, PANEL, SICK, button, draw_bar, draw_text, plate, shade,
                        wrap)
from ui.world_view import STANDING, player_art, zombie_art

MIDDLE = config.WIDTH // 2
AGAIN = pygame.Rect(MIDDLE - 160, 508, 320, 56)
TITLE = pygame.Rect(MIDDLE - 160, 574, 320, 48)
YES = pygame.Rect(MIDDLE - 250, 446, 240, 56)  # buy back
NO = pygame.Rect(MIDDLE + 10, 446, 240, 56)

GOALS = {
    "forest": ("Survivors with a gold ring are waiting in the woods. Walk into one and they follow you, "
               "{carry} at a time.", "Lead them into the safe room, the green outline. No zombie can get in."),
    "highway": ("Walk over the red fuel cans to pick them up. You can carry {carry}.",
                "Take them to the helicopter in the middle of the map."),
    "hospital": ("Find syringes, inside and out in the yard. You can carry {carry}.",
                 "Touch the sick, ringed in blue, to cure them. Without a syringe they bite."),
    "graveyard": ("Find the gate somewhere in the maze. Some paths lead nowhere.",
                  "The mini map only shows where you have walked."),
    "warehouse": ("Buy better guns first: press B. Space starts the round early.",
                  "Kill every boss of a round to bring on the next."),
}
SURVIVAL = (
    "Zombies come in waves and grow stronger. Every 5th wave enrages them, every 10th brings a boss.",
    "Kills pay money: press B to buy guns, ammo and supplies. Hold E to nail planks back.",
    "Every wave you survive earns dog tags: new survivors, starting gear and a way back from death.",
)
ABILITIES = {"slam": "Ground slam", "regen": "Heals if left alone", "volley": "Bolt volley", "leap": "Leaps",
             "fan": "Fan of bolts", "pool": "Poison pools", "blink": "Teleports away"}


def draw_briefing(screen: pygame.Surface, world, note: str) -> None:
    """What this run is for, before it starts."""
    theme, quest = world.map.theme, world.quest
    shade(screen, 185)
    plate(screen, pygame.Rect(MIDDLE - 430, 100, 860, 520), PANEL, EDGE, 2, 22)
    mode = quests.MODES[quests.mode_of(bool(quest), quest.level if quest else world.difficulty)]
    draw_text(screen, f"{config.THEMES[theme]}  ·  {mode}", 30, (MIDDLE, 140), DIM)
    headline = quests.about(theme, quest.level).split(": ", 1)[1] if quest else "Survive for as long as you can"
    y = 192
    for line in wrap(headline[0].upper() + headline[1:], 600, 36):  # the title face runs wide
        draw_text(screen, line, 36, (MIDDLE, y), AMBER, face="title")
        y += 42
    if quest:
        _picture(screen, theme, (MIDDLE, y + 34))
        y += 92
        steps = [line.format(carry=quests.CARRY) for line in GOALS[theme]]
        if theme != "warehouse":
            steps.append("Hordes will hunt you, and the worst kinds arrive near the end.")
        if theme not in ("graveyard",):
            steps.append("The green arrow and the mini map point the way.")
    else:
        y += 24
        steps = SURVIVAL
    for step in steps:
        for line in wrap(step, 780, 25):
            draw_text(screen, line, 25, (MIDDLE, y), BONE)
            y += 28
        y += 10
    draw_text(screen, "W A S D move   ·   mouse aim and fire   ·   R reload   ·   right click throw   ·   B shop", 21, (MIDDLE, 562), DIM)
    draw_text(screen, note, 30, (MIDDLE, 596), SICK)


def _picture(screen: pygame.Surface, theme: str, center: tuple) -> None:
    """The thing to look for."""
    if theme == "warehouse":
        return
    if theme == "forest":
        sheet = assets.image("quest/civilians.png")
        cell = sheet.get_height() // 4
        image = pygame.transform.rotate(sheet.subsurface((0, cell, cell, cell)), 90)
    else:
        name = {"highway": "fuel", "hospital": "syringe", "graveyard": "gate"}[theme]
        image = assets.image(f"quest/{name}.png")
    image = pygame.transform.smoothscale_by(image, min(150 / image.get_width(), 72 / image.get_height()))
    screen.blit(image, image.get_rect(center=center))


@cache
def _portrait(kind: str) -> pygame.Surface:
    sheet, cell = zombie_art("", kind)
    frame = assets.sheet(sheet, cell)[0][0]
    frame = frame.subsurface(frame.get_bounding_rect())
    frame = pygame.transform.rotate(frame, -90)  # facing down, toward the player reading
    return pygame.transform.smoothscale_by(frame, 190 / max(frame.get_size()))


def draw_boss_banner(screen: pygame.Surface, banner: list[Boss], left: float) -> None:
    """Over the slowed game: bars close in, and the newcomer is named. left: seconds still to show."""
    shown = config.BOSS_INTRO - left
    slide = min(1.0, shown / 0.35, max(0.0, left) / 0.35)  # in, and out again
    bar = round(64 * slide)
    screen.fill((0, 0, 0), (0, 0, config.WIDTH, bar))
    screen.fill((0, 0, 0), (0, config.HEIGHT - bar, config.WIDTH, bar))
    boss = banner[-1]
    x = round(-900 * (1 - slide) ** 2)
    strip = pygame.Rect(x + 60, 430, 840, 190)
    plate(screen, strip, (24, 8, 8, 235), ALERT, 3, 22)
    picture = _portrait(boss.kind.name)
    screen.blit(picture, picture.get_rect(center=(strip.x + 112, strip.centery)))
    text = strip.x + 230
    draw_text(screen, "BOSS ARRIVED" if len(banner) == 1 else f"{len(banner)} BOSSES ARRIVED", 30,
              (text, strip.y + 34), ALERT, "midleft", "title")
    draw_text(screen, boss.title.upper(), 56, (text, strip.y + 82), BONE, "midleft", "title")
    tricks = [ABILITIES[a] for a in boss.abilities] + ["Calls a horde", "Enrages when hurt"]
    for i, line in enumerate(wrap("  ·  ".join(tricks), strip.right - text - 20, 24)[:2]):
        draw_text(screen, line, 24, (text, strip.y + 128 + i * 26), AMBER, "midleft")
    if len(banner) > 1:
        names = "with " + ", ".join(b.title for b in banner[:-1])
        draw_text(screen, wrap(names, strip.right - text - 20, 20)[0], 20, (text, strip.y + 176), DIM, "midleft")


def draw_buyback(screen: pygame.Surface, mouse: tuple, left: float, price: int, tags: int) -> None:
    """You are down: a few seconds to pay your way back before the run is over."""
    shade(screen, 170, (30, 0, 0))
    plate(screen, pygame.Rect(MIDDLE - 310, 190, 620, 340), PANEL, ALERT, 3, 22)
    draw_text(screen, "BUY BACK?", 60, (MIDDLE, 244), ALERT, face="title")
    draw_text(screen, "Continue the battle with full health and armor", 28, (MIDDLE, 306), BONE)
    draw_text(screen, f"{price} dog tags  ·  you have {tags}", 26, (MIDDLE, 342), AMBER)
    draw_bar(screen, (MIDDLE - 250, 376, 500, 14), left / config.BUYBACK_TIME, ALERT)
    draw_text(screen, str(math.ceil(left)), 40, (MIDDLE, 418), BONE, face="title")
    button(screen, YES, "Buy back  (Enter)", "primary", mouse)
    button(screen, NO, "Give up  (Esc)", "plain", mouse)
    draw_text(screen, "Double-click Buy back, or press Enter", 20, (MIDDLE, 516), DIM)


def draw_rising(screen: pygame.Surface, world, camera, done: float) -> None:
    """Bought back: rings close on the spot and the survivor drops into them. done runs from 0 to 1."""
    player = world.player
    at = camera.on_screen(player.pos)
    shade(screen, round(150 * min(1.0, done * 4, (1 - done) * 4)))
    for i in range(3):
        closing = done * 1.6 - i * 0.3
        if 0 <= closing < 1:
            pygame.draw.circle(screen, AMBER, at, (220 - 190 * closing) / camera.view, 2 + round(6 * closing))
    pygame.draw.circle(screen, BONE, at, (30 + 6 * math.sin(done * 30)) / camera.view, 3)
    frame = assets.sheet(*player_art(player.character.key, player.gun.spec.key))[0][STANDING]
    height = (1 - done) ** 2  # fast at first, settling into place
    picture = pygame.transform.rotozoom(frame, -math.degrees(player.angle), (1 + 1.8 * height) / camera.view)
    picture.set_alpha(round(255 * min(1.0, done * 1.5)))
    screen.blit(picture, picture.get_rect(center=(at.x, at.y - 160 * height / camera.view)))
    draw_text(screen, "BACK IN THE FIGHT", 44, (MIDDLE, 170), SICK, face="title")


def settled(world) -> bool:
    """May the end screen be acted on yet? A won quest plays out first."""
    return not world.won or world.outro >= config.OUTRO_DONE


def clock(seconds: float) -> str:
    return f"{int(seconds) // 60}:{int(seconds) % 60:02d}"


def draw_result(screen: pygame.Surface, mouse: tuple, world, place: str, total: int, best: bool,
                again: str = "Play again  (Enter)") -> None:
    """The end of a run, lost or, for a quest, won: then the figures count up."""
    if world.won:
        bar = round(64 * min(1.0, world.outro / 0.6))
        screen.fill((0, 0, 0), (0, 0, config.WIDTH, bar))
        screen.fill((0, 0, 0), (0, config.HEIGHT - bar, config.WIDTH, bar))
        if world.outro < config.OUTRO_PANEL:  # watch them burst
            size = 64 + round(24 * max(0.0, 1 - world.outro * 2))
            draw_text(screen, "QUEST COMPLETE", size, (MIDDLE, 140), SICK, face="title")
            return
        count = min(1.0, (world.outro - config.OUTRO_PANEL) / (config.OUTRO_DONE - config.OUTRO_PANEL - 0.5))
    else:
        count = 1.0
    shade(screen, 190, (0, 24, 0) if world.won else (30, 0, 0))
    plate(screen, pygame.Rect(MIDDLE - 300, 90, 600, 550), cut=22)
    if world.won:
        draw_text(screen, "QUEST COMPLETE", 58, (MIDDLE, 150), SICK, face="title")
        line = f"You made it through the {place}"
    else:
        draw_text(screen, "YOU DIED", 72, (MIDDLE, 150), ALERT, face="title")
        line = f"The {place} quest failed" if world.quest else f"You held the {place} until wave {world.wave}"
    draw_text(screen, line, 28, (MIDDLE, 206), BONE)
    if best and count >= 1:
        draw_text(screen, "NEW BEST!", 34, (MIDDLE, 244), AMBER, face="title")
    for i, (label, value) in enumerate((
        ("Time", clock(world.time * count)),
        ("Zombies killed", f"{round(world.kills * count)}"),
        ("Money earned", f"${round(world.earned * count)}"),
        ("Dog tags earned", f"+{round(world.tags * count)}"),
    )):
        y = 296 + i * 44
        draw_text(screen, label, 28, (MIDDLE - 200, y), DIM, "midleft")
        draw_text(screen, value, 34, (MIDDLE + 200, y), BONE, "midright", "title")
    draw_text(screen, f"{total} dog tags saved", 22, (MIDDLE, 476), AMBER)
    if settled(world):
        button(screen, AGAIN, again, "primary", mouse)
        button(screen, TITLE, "Change location  (Esc)", "plain", mouse)
