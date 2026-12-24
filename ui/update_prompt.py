"""The "a new version is out" box on the title screen."""

import webbrowser

import pygame

import config
import version
from engine import audio
from systems.updates import Updater, can_install
from ui.loader import draw_loader
from ui.widgets import ALERT, AMBER, BONE, DIM, button, draw_text, plate, shade, wrap

MIDDLE = config.WIDTH // 2
NOW = pygame.Rect(MIDDLE - 290, 480, 280, 54)
LATER = pygame.Rect(MIDDLE + 10, 480, 280, 54)


def _accept(updater: Updater) -> None:
    audio.play("ui_click")
    if updater.state == "asking" and can_install(updater.offer):
        updater.install()
    else:  # from source, or after a failed download
        webbrowser.open(updater.offer.page)
        updater.state = "dismissed"


def _later(updater: Updater) -> None:
    audio.play("ui_back")
    updater.state = "dismissed"


def handle(updater: Updater, event: pygame.event.Event) -> None:
    if updater.state not in ("asking", "failed"):
        return  # downloading: nothing to press
    if event.type == pygame.KEYDOWN and event.key == pygame.K_RETURN:
        _accept(updater)
    elif event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
        _later(updater)
    elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
        if NOW.collidepoint(event.pos):
            _accept(updater)
        elif LATER.collidepoint(event.pos):
            _later(updater)


def draw(screen: pygame.Surface, updater: Updater, mouse: tuple) -> None:
    shade(screen, 200)
    plate(screen, pygame.Rect(MIDDLE - 330, 160, 660, 400), cut=20)
    draw_text(screen, "UPDATE AVAILABLE", 48, (MIDDLE, 212), face="title")
    draw_text(screen, f"Version {updater.offer.version} is out. You have {version.VERSION}.", 28,
              (MIDDLE, 262), AMBER)
    lines = [line for note in updater.offer.notes.splitlines() if note.strip()
             for line in wrap(note.strip(" #"), 580, 21)]
    for i, line in enumerate(lines[:6]):
        draw_text(screen, line, 21, (MIDDLE - 290, 310 + i * 24), BONE, "midleft")
    if updater.state in ("downloading", "restart"):
        draw_loader(screen, "Downloading. The game restarts by itself.", updater.progress, y=400)
        return
    if updater.state == "failed":
        draw_text(screen, "The download failed.", 24, (MIDDLE, 458), ALERT)
    label = "Update now  (Enter)" if updater.state == "asking" and can_install(updater.offer) else "Open download page"
    button(screen, NOW, label, "primary", mouse)
    button(screen, LATER, "Later  (Esc)", "plain", mouse)
