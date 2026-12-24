"""What the player sees while the game is busy."""

from collections.abc import Callable

import pygame
from pygame import Vector2

import config
from engine.scene_manager import Scene
from systems.tasks import Task
from ui.widgets import AMBER, BONE, INK, draw_bar, draw_text, shade, wrap

MIDDLE = config.WIDTH // 2


def draw_loader(screen: pygame.Surface, message: str, fraction: float | None = None, y: int = 320) -> None:
    """A turning ring of dots, what is being waited for and, when known, how far along it is."""
    turn = pygame.time.get_ticks() // 70
    for i in range(12):
        age = (turn - i) % 12  # the newest dot is the brightest
        color = [int(a + (b - a) * (1 - age / 12)) for a, b in zip(INK, AMBER)]
        pygame.draw.circle(screen, color, Vector2(MIDDLE, y) + Vector2(0, -34).rotate(i * 30), 6)
    for i, line in enumerate(wrap(message, 760, 30)):
        draw_text(screen, line, 30, (MIDDLE, y + 78 + i * 34), BONE)
    if fraction is not None:
        draw_bar(screen, (MIDDLE - 180, y + 150, 360, 10), fraction, AMBER)


def flash(message: str = "Loading...") -> None:
    """Put a loading screen up right now, before something that holds the game's own thread."""
    screen = pygame.display.get_surface()
    shade(screen, 215)
    draw_loader(screen, message)
    pygame.display.flip()


class Leaving(Scene):
    """Out of a co-op room, which ZeroTier can take several seconds over."""

    def __init__(self, then: Callable[[], Scene]) -> None:
        from systems import zerotier  # its imports are slow, and the splash screen needs this module first

        self.then = then
        self.task = Task(lambda cancel: zerotier.leave())

    def update(self, dt: float) -> None:
        if self.task.done or self.task.overdue:
            self.next = self.then()

    def draw(self, screen: pygame.Surface) -> None:
        screen.fill(INK)
        draw_loader(screen, "Leaving the room...")

    def close(self) -> None:
        from systems import zerotier

        zerotier.leave()  # the window is closing and the thread would die with it
