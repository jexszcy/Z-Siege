import pygame

import config
from engine import asset_manager as assets
from engine.animation import Animation
from engine.scene_manager import Scene
from ui.game_scene import PlayScene
from ui.widgets import draw_text

BACKGROUND = (30, 36, 44)


class TitleScene(Scene):
    def __init__(self) -> None:
        rows = assets.sheet("sprites/robot_walk.png", config.FRAME_SIZE)
        self.walkers = [Animation(frames, fps=10) for frames in rows]

    def handle(self, event: pygame.event.Event) -> None:
        if event.type == pygame.KEYDOWN and event.key == pygame.K_RETURN:
            self.next = PlayScene(back=TitleScene)

    def update(self, dt: float) -> None:
        for walker in self.walkers:
            walker.update(dt)

    def draw(self, screen: pygame.Surface) -> None:
        screen.fill(BACKGROUND)
        draw_text(screen, config.TITLE.upper(), 140, (config.WIDTH // 2, 180))
        for i, walker in enumerate(self.walkers):
            big = pygame.transform.scale_by(walker.frame, 2)
            screen.blit(big, big.get_rect(center=(config.WIDTH // 2 + (i * 2 - 3) * 100, 390)))
        draw_text(screen, "Enter: play    F11: fullscreen", 42, (config.WIDTH // 2, 580))
