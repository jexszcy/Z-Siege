import pygame

import config
from engine import asset_manager as assets
from engine.animation import Animation
from engine.scene_manager import Scene

BACKGROUND = (30, 36, 44)


def text(screen: pygame.Surface, message: str, size: int, y: int) -> None:
    surface = assets.font(size).render(message, True, (235, 235, 225))
    screen.blit(surface, surface.get_rect(center=(config.WIDTH // 2, y)))


class TitleScene(Scene):
    def __init__(self) -> None:
        rows = assets.sheet("sprites/robot_walk.png", config.FRAME_SIZE)
        self.walkers = [Animation(frames, fps=10) for frames in rows]

    def handle(self, event: pygame.event.Event) -> None:
        if event.type == pygame.KEYDOWN and event.key == pygame.K_RETURN:
            self.next = PlayScene()

    def update(self, dt: float) -> None:
        for walker in self.walkers:
            walker.update(dt)

    def draw(self, screen: pygame.Surface) -> None:
        screen.fill(BACKGROUND)
        text(screen, config.TITLE.upper(), 140, 180)
        for i, walker in enumerate(self.walkers):
            big = pygame.transform.scale_by(walker.frame, 2)
            screen.blit(big, big.get_rect(center=(config.WIDTH // 2 + (i * 2 - 3) * 100, 390)))
        text(screen, "Enter: play    F11: fullscreen", 42, 580)


class PlayScene(Scene):
    """Placeholder until the map arrives in Phase 2."""

    def handle(self, event: pygame.event.Event) -> None:
        if event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
            self.next = TitleScene()

    def draw(self, screen: pygame.Surface) -> None:
        screen.fill(BACKGROUND)
        text(screen, "Map comes in Phase 2. Esc: back", 48, config.HEIGHT // 2)
