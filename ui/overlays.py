"""Pause and death screens."""

import pygame

import config
from ui.widgets import ALERT, AMBER, BONE, DIM, SICK, button, draw_text, plate, shade

MIDDLE = config.WIDTH // 2
RESUME = pygame.Rect(MIDDLE - 160, 318, 320, 56)
QUIT = pygame.Rect(MIDDLE - 160, 388, 320, 56)
AGAIN = pygame.Rect(MIDDLE - 160, 414, 320, 56)
TITLE = pygame.Rect(MIDDLE - 160, 482, 320, 48)


def draw_pause(screen: pygame.Surface, mouse: tuple, quit_armed: bool, title: str = "PAUSED") -> None:
    shade(screen, 170)
    plate(screen, pygame.Rect(MIDDLE - 230, 210, 460, 300), cut=18)
    draw_text(screen, title, 52, (MIDDLE, 262), face="title")
    button(screen, RESUME, "Resume  (Esc)", "primary", mouse)
    button(screen, QUIT, "Click again to end this run" if quit_armed else "Quit to title  (Q)",
           "danger" if quit_armed else "plain", mouse)
    draw_text(screen, "1-9/wheel: guns.  G: use.  F: switch.  X: pick up.  E: repair.", 21, (MIDDLE, 474), DIM)


def draw_death(screen: pygame.Surface, mouse: tuple, world, place: str, total: int,
               again: str = "Play again  (Enter)") -> None:
    """The end of a run, lost or, in a quest, won."""
    shade(screen, 190, (0, 24, 0) if world.won else (30, 0, 0))
    plate(screen, pygame.Rect(MIDDLE - 270, 180, 540, 380), cut=22)
    if world.won:
        draw_text(screen, "QUEST COMPLETE", 56, (MIDDLE, 250), SICK, face="title")
        line = f"You made it through the {place}"
    else:
        draw_text(screen, "YOU DIED", 72, (MIDDLE, 250), ALERT, face="title")
        line = f"The {place} quest failed" if world.quest else f"You held the {place} until wave {world.wave}"
    draw_text(screen, line, 30, (MIDDLE, 322), BONE)
    draw_text(screen, f"{world.kills} zombies killed", 30, (MIDDLE, 354), AMBER)
    draw_text(screen, f"+{world.tags} dog tags  ({total} saved for survivors)", 24, (MIDDLE, 388), DIM)
    button(screen, AGAIN, again, "primary", mouse)
    button(screen, TITLE, "Change location  (Esc)", "plain", mouse)
