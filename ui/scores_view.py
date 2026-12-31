"""The best runs on this PC, a page for each mode."""

from collections.abc import Callable

import pygame

import config
from engine import audio
from engine.scene_manager import Scene
from systems import scores
from systems.profile import NAME_LENGTH, Profile
from systems.quests import MODE_ORDER, MODES, QUESTS
from ui.cinematics import clock
from ui.widgets import AMBER, BONE, DIM, INK, button, draw_text, plate

MIDDLE = config.WIDTH // 2
BACK = pygame.Rect(MIDDLE - 200, 640, 400, 46)
RENAME = pygame.Rect(MIDDLE - 200, 584, 400, 44)
COLUMNS = (("#", 90, "midleft"), ("Name", 140, "midleft"), ("Place", 370, "midleft"), ("Result", 700, "midright"),
           ("Time", 820, "midright"), ("Kills", 920, "midright"), ("Money", 1040, "midright"),
           ("Date", 1190, "midright"))


def tab(index: int) -> pygame.Rect:
    return pygame.Rect(MIDDLE - 620 + index * 208, 100, 200, 40)


class ScoresScene(Scene):
    def __init__(self, back: Callable[[], Scene], mode: int = 0) -> None:
        self.back = back
        self.profile = Profile.load()
        self.draft: str | None = None  # the name being typed
        self._show(mode)

    @property
    def typing(self) -> bool:
        return self.draft is not None

    def _show(self, mode: int) -> None:
        self.mode = mode % len(MODES)
        self.rows = scores.best(self.mode)

    def _leave(self) -> None:
        audio.play("ui_back")
        self.next = self.back()

    def _rename(self) -> None:
        audio.play("ui_click")
        self.draft = self.profile.name

    def handle(self, event: pygame.event.Event) -> None:
        if self.typing:
            if event.type == pygame.TEXTINPUT:
                self.draft = (self.draft + event.text)[:NAME_LENGTH]
            elif event.type == pygame.KEYDOWN:
                if event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                    self.profile.rename(self.draft)
                    self.draft = None
                    audio.play("ui_click")
                elif event.key == pygame.K_ESCAPE:
                    self.draft = None
                    audio.play("ui_back")
                elif event.key == pygame.K_BACKSPACE:
                    self.draft = self.draft[:-1]
        elif event.type == pygame.KEYDOWN:
            if event.key == pygame.K_ESCAPE:
                self._leave()
            elif event.key in (pygame.K_LEFT, pygame.K_RIGHT):
                step = 1 if event.key == pygame.K_RIGHT else -1
                audio.play("ui_move")
                self._show(MODE_ORDER[(MODE_ORDER.index(self.mode) + step) % len(MODE_ORDER)])
            elif event.key == pygame.K_n:
                self._rename()
        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            if BACK.collidepoint(event.pos):
                self._leave()
            elif RENAME.collidepoint(event.pos):
                self._rename()
            for i, mode in enumerate(MODE_ORDER):
                if tab(i).collidepoint(event.pos):
                    audio.play("ui_move")
                    self._show(mode)

    def draw(self, screen: pygame.Surface) -> None:
        pygame.mouse.set_visible(True)
        mouse = pygame.mouse.get_pos()
        screen.fill(INK)
        draw_text(screen, "BEST SCORES", 56, (MIDDLE, 52), BONE, face="title")
        for i, mode in enumerate(MODE_ORDER):
            button(screen, tab(i), MODES[mode], "primary" if mode == self.mode else "plain", mouse)
        plate(screen, pygame.Rect(60, 154, 1160, 416))
        for title, x, anchor in COLUMNS:
            draw_text(screen, title, 22, (x, 180), DIM, anchor)
        if not self.rows:
            draw_text(screen, "No runs yet. Play one and it shows up here.", 30, (MIDDLE, 350), DIM)
        for place, run in enumerate(self.rows, start=1):
            result = f"Wave {run['wave']}" if run["mode"] not in QUESTS else "Won" if run["won"] else "Lost"
            name = run["name"] + (f" +{run['players'] - 1}" if run["players"] > 1 else "")
            row = (str(place), name, config.THEMES.get(run["theme"], run["theme"]), result, clock(run["seconds"]),
                   str(run["kills"]), f"${run['money']}", run["played"])
            for value, (_, x, anchor) in zip(row, COLUMNS):
                draw_text(screen, value, 26, (x, 180 + place * 36), AMBER if place == 1 else BONE, anchor)
        label = f"Your name: {self.draft}_   (Enter saves)" if self.typing \
            else f"Your name: {self.profile.name}   (N to change)"
        button(screen, RENAME, label, "plain", mouse)
        button(screen, BACK, "Back to title  (Esc)", "plain", mouse)
