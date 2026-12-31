"""Choose a survivor, or buy one with the dog tags earned by lasting waves."""

from collections.abc import Callable
from functools import cache

import pygame

import config
from engine import asset_manager as assets, audio
from engine.scene_manager import Scene
from systems.characters import ROSTER, TRAITS, Character
from systems.profile import Profile
from systems.weapons import WEAPONS
from ui.world_view import STANDING, player_art
from ui.widgets import (ALERT, AMBER, BONE, DIM, EDGE, INK, PANEL, RAISED, SICK, Clicks, button, draw_text, plate,
                        wrap)

BACK = pygame.Rect(config.WIDTH // 2 - 140, 640, 280, 50)


def card(index: int) -> pygame.Rect:
    return pygame.Rect(38 + index * 244, 140, 228, 490)


@cache
def _picture(key: str, traits: tuple, width: int, height: int) -> pygame.Surface:
    gun = next((TRAITS[t].gun for t in traits if TRAITS[t].gun), WEAPONS[0].key)
    frame = pygame.transform.rotate(assets.sheet(*player_art(key, gun))[0][STANDING], 90)
    frame = frame.subsurface(frame.get_bounding_rect())  # the figure alone, so a long rifle still fits
    return pygame.transform.smoothscale_by(frame, min(1.5, width / frame.get_width(), height / frame.get_height()))


def portrait(screen: pygame.Surface, character: Character, center: tuple, width: int = 200, height: int = 210) -> None:
    """The survivor holding what they start with."""
    picture = _picture(character.key, character.traits, width, height)
    screen.blit(picture, picture.get_rect(center=center))


class RosterScene(Scene):
    def __init__(self, back: Callable[[], Scene]) -> None:
        self.back = back
        self.profile = Profile.load()
        self.selected = next(i for i, c in enumerate(ROSTER) if c.key == self.profile.chosen)
        self.message = ""
        self.clicks = Clicks()

    def _pick(self, index: int) -> None:
        self.selected = index % len(ROSTER)
        character = ROSTER[self.selected]
        short = character.price - self.profile.tags
        new = character.key not in self.profile.owned
        picked = self.profile.pick(character)
        audio.play("deny" if not picked else "buy" if new else "ui_click")
        self.message = "" if picked else f"{character.name}: {short} more dog tags needed"

    def _leave(self) -> None:
        audio.play("ui_back")
        self.next = self.back()

    def handle(self, event: pygame.event.Event) -> None:
        if event.type == pygame.KEYDOWN:
            if event.key in (pygame.K_ESCAPE, pygame.K_c):
                self._leave()
            elif event.key == pygame.K_RETURN:
                self._pick(self.selected)
            elif event.key in (pygame.K_LEFT, pygame.K_a, pygame.K_RIGHT, pygame.K_d):
                step = -1 if event.key in (pygame.K_LEFT, pygame.K_a) else 1
                audio.play("ui_move")
                self.selected, self.message = (self.selected + step) % len(ROSTER), ""
        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            if BACK.collidepoint(event.pos):
                self._leave()
            for i in range(len(ROSTER)):
                if card(i).collidepoint(event.pos):
                    twice = self.clicks.twice(i, pygame.time.get_ticks())
                    if twice or ROSTER[i].key in self.profile.owned:  # choosing one you have costs nothing
                        self._pick(i)
                    else:
                        self.selected, self.message = i, ""
                        audio.play("ui_move")

    def update(self, dt: float) -> None:
        pass

    def draw(self, screen: pygame.Surface) -> None:
        pygame.mouse.set_visible(True)
        screen.fill(INK)
        middle, mouse = config.WIDTH // 2, pygame.mouse.get_pos()
        draw_text(screen, "SURVIVORS", 64, (middle, 62), BONE, face="title")
        draw_text(screen, f"{self.profile.tags} dog tags. Double-click to buy.", 26, (middle, 116), AMBER)
        for i, character in enumerate(ROSTER):
            rect = card(i)
            owned = character.key in self.profile.owned
            chosen = character.key == self.profile.chosen
            edge = AMBER if i == self.selected else BONE if rect.collidepoint(mouse) else EDGE
            plate(screen, rect, RAISED if chosen else PANEL, edge, 3 if i == self.selected else 2)
            screen.set_clip(rect)
            portrait(screen, character, (rect.centerx, rect.y + 116), height=200)
            screen.set_clip(None)
            draw_text(screen, character.name, 30, (rect.centerx, rect.y + 236), face="title")
            y = rect.y + 272
            for trait in character.traits:
                for line in wrap(TRAITS[trait].note, rect.width - 24, 21):
                    draw_text(screen, line, 21, (rect.centerx, y), BONE)
                    y += 22
                y += 5
            if not character.traits:
                draw_text(screen, "No special traits", 21, (rect.centerx, y), DIM)
            label, color = ("Selected", SICK) if chosen else ("Click to select", BONE) if owned else (
                f"{character.price} tags", AMBER if self.profile.tags >= character.price else DIM)
            draw_text(screen, label, 30, (rect.centerx, rect.bottom - 24), color)
        if self.message:
            draw_text(screen, self.message, 24, (middle, 706), ALERT)
        button(screen, BACK, "Back  (Esc)", "plain", mouse)
