"""What the co-op room looks like: who is in it, your survivor, the map, and who is ready."""

from functools import cache

import pygame

import config
from engine import asset_manager as assets
from systems import coop, quests
from systems.characters import BY_NAME, TRAITS
from systems.quests import MODES
from ui.roster import portrait
from ui.widgets import (ALERT, AMBER, BONE, DIM, EDGE, INK, PANEL, RAISED, SICK, button, draw_text, plate, shade, wrap)
from utils.resource_paths import resource

MIDDLE = config.WIDTH // 2
PLAYERS = pygame.Rect(40, 144, 480, 344)
ME = pygame.Rect(545, 144, 340, 344)
MAP = pygame.Rect(900, 144, 340, 344)
ME_PREV = pygame.Rect(ME.x + 14, ME.y + 14, 52, 42)
ME_NEXT = pygame.Rect(ME.right - 66, ME.y + 14, 52, 42)
MAP_PREV = pygame.Rect(MAP.x + 14, MAP.y + 14, 52, 42)
MAP_NEXT = pygame.Rect(MAP.right - 66, MAP.y + 14, 52, 42)
MODE = pygame.Rect(MAP.x + 14, MAP.y + 250, MAP.width - 28, 38)
GO = pygame.Rect(MIDDLE - 200, 508, 400, 56)  # Start for the host, Ready for everyone else
RENAME = pygame.Rect(MIDDLE - 200, 576, 400, 44)
PUBLIC = pygame.Rect(MAP.x, 52, MAP.width, 42)  # the host's: show the room to everyone


@cache
def thumbnail(theme: str, width: int = 312, height: int = 176) -> pygame.Surface:
    picture = pygame.image.load(resource("backgrounds", f"{theme}.jpg")).convert()
    return pygame.transform.smoothscale(picture, (width, height))


def draw_lobby(screen: pygame.Surface, mouse: tuple, room: dict, code: str, hosting: bool, note: str) -> None:
    """room: theme, mode, characters, names, ready, you."""
    if hosting:
        draw_text(screen, "Room code  (C copies it)", 22, (MIDDLE, 80), DIM)
        draw_text(screen, code, 40, (MIDDLE, 114), AMBER, face="title")
    else:
        draw_text(screen, "In the room. The host picks the map and starts.", 26, (MIDDLE, 102), AMBER)

    plate(screen, PLAYERS)
    for i in range(coop.MAX_PLAYERS):
        row = pygame.Rect(PLAYERS.x + 10, PLAYERS.y + 10 + i * 82, PLAYERS.width - 20, 76)
        here = i < len(room["characters"])
        plate(screen, row, RAISED if here else PANEL, AMBER if here and i == room["you"] else EDGE)
        if not here:
            draw_text(screen, "Waiting for a friend", 24, row.center, DIM)
            continue
        character = BY_NAME[room["characters"][i]]
        portrait(screen, character, (row.x + 44, row.centery), 66, 66)
        draw_text(screen, room["names"][i], 30, (row.x + 90, row.y + 24), BONE, "midleft")
        draw_text(screen, character.name, 21, (row.x + 90, row.y + 54), DIM, "midleft")
        label, colour = ("Host", AMBER) if i == 0 else ("Ready", SICK) if room["ready"][i] else ("Not ready", DIM)
        draw_text(screen, label, 26, (row.right - 16, row.centery), colour, "midright")

    mine = BY_NAME[room["characters"][room["you"]]]
    plate(screen, ME)
    button(screen, ME_PREV, "<", "plain", mouse)
    button(screen, ME_NEXT, ">", "plain", mouse)
    draw_text(screen, mine.name, 30, (ME.centerx, ME.y + 35), face="title")
    portrait(screen, mine, (ME.centerx, ME.y + 158), 280, 176)
    lines = [line for trait in mine.traits for line in wrap(TRAITS[trait].note, ME.width - 30, 21)]
    for i, line in enumerate(lines or ["No special traits"]):
        draw_text(screen, line, 21, (ME.centerx, ME.y + 268 + i * 24), BONE if mine.traits else DIM)

    plate(screen, MAP)
    if hosting:
        button(screen, MAP_PREV, "<", "plain", mouse)
        button(screen, MAP_NEXT, ">", "plain", mouse)
    draw_text(screen, config.THEMES[room["theme"]], 30, (MAP.centerx, MAP.y + 35), face="title")
    screen.blit(thumbnail(room["theme"]), (MAP.x + 14, MAP.y + 68))
    mode = room["mode"]
    button(screen, MODE, MODES[mode] + ("  (Q)" if hosting else ""), "plain" if hosting else "off", mouse)
    about_it = quests.about(room["theme"], mode - 1) if mode else "Survive the waves for as long as you can"
    for i, line in enumerate(wrap(about_it, MAP.width - 28, 20)[:2]):
        draw_text(screen, line, 20, (MAP.centerx, MAP.y + 305 + i * 21), BONE)

    if hosting:
        ready = all(room["ready"][1:])
        button(screen, GO, "Start  (Enter)" if ready else "Waiting for everyone to be ready",
               "primary" if ready else "off", mouse)
    else:
        ready = room["ready"][room["you"]]
        button(screen, GO, "Ready. Click to cancel  (R)" if ready else "I'm ready  (R)",
               "plain" if ready else "primary", mouse)
    button(screen, RENAME, f"Your name: {room['names'][room['you']]}   (N to change)", "plain", mouse)
    if note:
        draw_text(screen, note, 22, (PLAYERS.centerx, GO.centery), DIM)


def draw_public(screen: pygame.Surface, mouse: tuple, listing) -> None:
    """listing: systems.rooms.Listing while the room is public."""
    button(screen, PUBLIC, f"Public room: {'on' if listing else 'off'}  (P)", "plain", mouse)
    if not listing:
        note, colour = "Only people with your code can join", DIM
    elif listing.online is None:
        note, colour = "Putting your room on the list...", DIM
    elif listing.online:
        note, colour = "Strangers can join and may see your IP", AMBER
    else:
        note, colour = "Public list unreachable. Share your code.", ALERT
    draw_text(screen, note, 20, (PUBLIC.centerx, PUBLIC.bottom + 20), colour)


def draw_countdown(screen: pygame.Surface, seconds: int, hosting: bool) -> None:
    shade(screen, 225)
    draw_text(screen, "GET READY", 56, (MIDDLE, 220), face="title")
    draw_text(screen, str(max(1, seconds)), 220, (MIDDLE, 380), AMBER, face="title")
    draw_text(screen, "Esc to stop the countdown" if hosting else "R or Esc: not ready yet", 26, (MIDDLE, 540), DIM)
