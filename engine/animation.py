import pygame


class Animation:
    """Play sprite sheet frames at a fixed rate, independent of game FPS."""

    def __init__(self, frames: list[pygame.Surface], fps: float, loop: bool = True) -> None:
        self.frames = frames
        self.fps = fps
        self.loop = loop
        self.time = 0.0

    def update(self, dt: float) -> None:
        self.time += dt

    @property
    def done(self) -> bool:
        return not self.loop and self.time * self.fps >= len(self.frames)

    @property
    def frame(self) -> pygame.Surface:
        index = int(self.time * self.fps)
        if self.loop:
            return self.frames[index % len(self.frames)]
        return self.frames[min(index, len(self.frames) - 1)]
