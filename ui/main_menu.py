import pygame

import config
from engine import asset_manager as assets
from engine.animation import Animation
from engine.scene_manager import Scene
from entities.zombie import KINDS
from ui.game_scene import PlayScene
from ui.widgets import DIM, RED, draw_text

BACKGROUND = (26, 30, 36)
HELP = (
    "W A S D: move        Mouse: aim        Left click: fire        Right click: reload",
    "Wheel: change gun        B: shop        Hold E: repair barrels        Space: start wave",
)


class TitleScene(Scene):
    def __init__(self) -> None:
        self.walkers = [
            Animation(assets.sheet(f"sprites/zombie_{k.name}.png", k.sprite)[0], fps=4 + k.speed / 15)
            for k in KINDS.values()
        ]

    def handle(self, event: pygame.event.Event) -> None:
        enter = event.type == pygame.KEYDOWN and event.key == pygame.K_RETURN
        if enter or (event.type == pygame.MOUSEBUTTONDOWN and event.button == 1):
            self.next = PlayScene(back=TitleScene)

    def update(self, dt: float) -> None:
        for walker in self.walkers:
            walker.update(dt)

    def draw(self, screen: pygame.Surface) -> None:
        pygame.mouse.set_visible(True)
        screen.fill(BACKGROUND)
        middle = config.WIDTH // 2
        draw_text(screen, config.TITLE.upper(), 150, (middle, 150), RED)
        for i, (walker, kind) in enumerate(zip(self.walkers, KINDS.values())):
            x = middle + (i * 2 - 3) * 110
            big = pygame.transform.scale_by(walker.frame, 1.6)
            screen.blit(big, big.get_rect(center=(x, 340)))
            draw_text(screen, kind.name.title(), 28, (x, 430), DIM)
        draw_text(screen, "Enter or click to play", 48, (middle, 520))
        for i, line in enumerate(HELP):
            draw_text(screen, line, 28, (middle, 600 + i * 34), DIM)
        draw_text(screen, "F11: fullscreen    M: mute", 24, (middle, config.HEIGHT - 24), DIM)
