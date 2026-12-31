"""The pause screen."""

import pygame

import config
from ui.widgets import DIM, button, draw_text, plate, shade

MIDDLE = config.WIDTH // 2
RESUME = pygame.Rect(MIDDLE - 160, 318, 320, 56)
QUIT = pygame.Rect(MIDDLE - 160, 388, 320, 56)


def draw_pause(screen: pygame.Surface, mouse: tuple, quit_armed: bool, title: str = "PAUSED") -> None:
    shade(screen, 170)
    plate(screen, pygame.Rect(MIDDLE - 230, 210, 460, 300), cut=18)
    draw_text(screen, title, 52, (MIDDLE, 262), face="title")
    button(screen, RESUME, "Resume  (Esc)", "primary", mouse)
    button(screen, QUIT, "Click again to end this run" if quit_armed else "Quit to title  (Q)",
           "danger" if quit_armed else "plain", mouse)
    draw_text(screen, "1-9/wheel: guns.  R: reload.  Right click: use.  F: switch.  Q: pick up.  E: repair.", 21, (MIDDLE, 474), DIM)
