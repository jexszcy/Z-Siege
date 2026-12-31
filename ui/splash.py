"""The first thing on screen: the logo, while the sounds and the title screen's pictures load.

It imports little, so it is up before the rest of the game has been read in.
"""

import time
from collections.abc import Iterator

import pygame

import config
from engine import asset_manager as assets, audio
from engine.scene_manager import Scene
from ui.loader import draw_loader
from ui.widgets import INK, draw_text

MIDDLE = config.WIDTH // 2
SHOWN_AT_LEAST = 1500  # ms, so it is seen rather than flashes by
SLICE = 0.03  # seconds of loading each frame: the window keeps answering and the ring keeps turning


class SplashScene(Scene):
    ambience = None  # the opening sting is heard on its own

    def __init__(self) -> None:
        self.work = self._load()
        self.loaded = 0.0  # share of the jobs done
        self.began: int | None = None  # ticks when the logo first showed
        self.title: Scene | None = None

    def _load(self) -> Iterator[float]:
        """One small job at a time, giving the share done after each."""
        audio.play("intro")
        from systems import updates  # slow to import, like the title screen, so not before the logo
        from ui.lobby import thumbnail
        from ui.main_menu import BESTIARY, CARD, TitleScene, zombie_art  # and with it the rest of the game

        updates.current.check()
        theme = list(config.THEMES)[TitleScene.selected]
        jobs = [lambda name=name: audio.load(name) for name in audio.names()]
        jobs += [lambda place=place: thumbnail(place, *CARD) for place in config.THEMES]
        jobs += [lambda kind=kind: assets.sheet(*zombie_art(theme, kind.name)) for kind in BESTIARY]
        total = len(jobs) + 2  # the imports above, and the title screen itself
        yield 1 / total
        for done, job in enumerate(jobs, 2):
            job()
            yield done / total
        self.title = TitleScene()
        yield 1.0

    def update(self, dt: float) -> None:
        if self.began is None:
            return  # nothing slow until the logo is on screen
        started = time.perf_counter()
        while self.loaded < 1 and time.perf_counter() - started < SLICE:
            self.loaded = next(self.work)
        if self.loaded >= 1 and pygame.time.get_ticks() - self.began >= SHOWN_AT_LEAST:
            self.next = self.title

    def draw(self, screen: pygame.Surface) -> None:
        if self.began is None:
            self.began = pygame.time.get_ticks()
        screen.fill(INK)
        logo = assets.icon("app", 240, 240)
        screen.blit(logo, logo.get_rect(center=(MIDDLE, 196)))
        draw_text(screen, config.TITLE.upper(), 88, (MIDDLE, 376), (222, 76, 60), face="title")
        # the bar never runs ahead of the loading, and takes the whole showing to fill
        shown = min(self.loaded, (pygame.time.get_ticks() - self.began) / SHOWN_AT_LEAST)
        draw_loader(screen, "Loading...", shown, y=478)
