import pygame

import config
from engine import asset_manager as assets
from engine.animation import Animation
from engine.scene_manager import Scene
from entities.zombie import KINDS
from ui.game_scene import PlayScene
from ui.widgets import AMBER, BONE, DIM, EDGE, INK, PANEL, draw_text, plate
from ui.world_view import zombie_art
from utils.resource_paths import resource

HELP = (
    "W A S D: move        Mouse: aim        Left click: fire        Right click: reload",
    "Wheel or 1-8: change gun        B: shop        Hold E: repair barricade        Space: start wave",
)
CARD = (228, 128)
BESTIARY = [kind for kind in KINDS.values() if kind.weight]  # in the order they appear


def card(index: int) -> pygame.Rect:
    gap = 16
    left = (config.WIDTH - len(config.THEMES) * (CARD[0] + gap) + gap) // 2
    return pygame.Rect((left + index * (CARD[0] + gap), 210), CARD)


class TitleScene(Scene):
    selected = 0  # remembered between visits

    def __init__(self) -> None:
        self.themes = list(config.THEMES)
        self.thumbs = [
            pygame.transform.smoothscale(pygame.image.load(resource("backgrounds", f"{t}.jpg")).convert(), CARD)
            for t in self.themes
        ]
        self._load_walkers()

    def _load_walkers(self) -> None:
        theme = self.themes[TitleScene.selected]
        self.walkers = []
        for kind in BESTIARY:
            sheet, cell = zombie_art(theme, kind.name)
            self.walkers.append(Animation(assets.sheet(sheet, cell)[0], fps=4 + kind.speed / 15))

    def _select(self, index: int) -> None:
        TitleScene.selected = index % len(self.themes)
        self._load_walkers()

    def _play(self) -> None:
        self.next = PlayScene(back=TitleScene, theme=self.themes[TitleScene.selected])

    def handle(self, event: pygame.event.Event) -> None:
        if event.type == pygame.KEYDOWN:
            if event.key == pygame.K_RETURN:
                self._play()
            elif event.key in (pygame.K_LEFT, pygame.K_a):
                self._select(TitleScene.selected - 1)
            elif event.key in (pygame.K_RIGHT, pygame.K_d):
                self._select(TitleScene.selected + 1)
            elif 0 <= event.key - pygame.K_1 < len(self.themes):
                self._select(event.key - pygame.K_1)
        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            for i in range(len(self.themes)):
                if card(i).collidepoint(event.pos):
                    self._select(i)
                    self._play()

    def update(self, dt: float) -> None:
        for walker in self.walkers:
            walker.update(dt)

    def draw(self, screen: pygame.Surface) -> None:
        pygame.mouse.set_visible(True)
        screen.fill(INK)
        middle = config.WIDTH // 2
        draw_text(screen, config.TITLE.upper(), 112, (middle, 92), (222, 76, 60), face="title")
        draw_text(screen, "Choose where to survive: click a place, or arrows and Enter", 28, (middle, 176), DIM)
        mouse = pygame.mouse.get_pos()
        for i, (theme, thumb) in enumerate(zip(self.themes, self.thumbs)):
            rect = card(i)
            chosen = i == TitleScene.selected
            edge = AMBER if chosen else BONE if rect.collidepoint(mouse) else EDGE
            plate(screen, rect.inflate(12, 12).union(rect.move(0, 40)), PANEL, edge, 3 if chosen else 2)
            screen.blit(thumb, rect)
            draw_text(screen, config.THEMES[theme], 27, (rect.centerx, rect.bottom + 20), BONE if chosen else DIM)
        for i, (walker, kind) in enumerate(zip(self.walkers, BESTIARY)):
            x = middle + (i - (len(BESTIARY) - 1) / 2) * 148
            big = pygame.transform.smoothscale_by(walker.frame, 0.7)
            screen.blit(big, big.get_rect(center=(x, 470)))
            draw_text(screen, kind.name.title(), 24, (x, 552), DIM)
        plate(screen, pygame.Rect(middle - 470, 582, 940, 88))
        for i, line in enumerate(HELP):
            draw_text(screen, line, 25, (middle, 608 + i * 34), BONE)
        draw_text(screen, "F11: fullscreen    M: mute", 20, (middle, config.HEIGHT - 22), DIM)
