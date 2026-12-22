import pygame

import config
from engine import asset_manager as assets
from engine.animation import Animation
from engine.scene_manager import Scene
from entities.zombie import KINDS
from ui.game_scene import PlayScene
from ui.widgets import DIM, GOLD, RED, WHITE, draw_text
from ui.world_view import zombie_art
from utils.resource_paths import resource

BACKGROUND = (14, 14, 18)
HELP = (
    "W A S D: move        Mouse: aim        Left click: fire        Right click: reload",
    "Wheel: change gun        B: shop        Hold E: repair barricade        Space: start wave",
)
CARD = (228, 128)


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
        for kind in KINDS.values():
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
        screen.fill(BACKGROUND)
        middle = config.WIDTH // 2
        draw_text(screen, config.TITLE.upper(), 130, (middle, 90), RED)
        draw_text(screen, "Choose where to survive: click a place, or arrows and Enter", 30, (middle, 176), DIM)
        for i, (theme, thumb) in enumerate(zip(self.themes, self.thumbs)):
            rect = card(i)
            chosen = i == TitleScene.selected
            screen.blit(thumb, rect)
            pygame.draw.rect(screen, GOLD if chosen else (70, 72, 80), rect.inflate(6, 6), 3, border_radius=4)
            draw_text(screen, config.THEMES[theme], 30, (rect.centerx, rect.bottom + 22), WHITE if chosen else DIM)
        for i, (walker, kind) in enumerate(zip(self.walkers, KINDS.values())):
            x = middle + (i * 2 - 3) * 110
            big = pygame.transform.smoothscale_by(walker.frame, 1.2)
            screen.blit(big, big.get_rect(center=(x, 465)))
            draw_text(screen, kind.name.title(), 26, (x, 546), DIM)
        for i, line in enumerate(HELP):
            draw_text(screen, line, 28, (middle, 604 + i * 32), DIM)
        draw_text(screen, "F11: fullscreen    M: mute", 24, (middle, config.HEIGHT - 24), DIM)
