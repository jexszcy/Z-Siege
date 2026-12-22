import pygame


def frame_index(time: float, fps: float, count: int, loop: bool = True) -> int:
    """Sprite sheet column to show after time seconds, independent of game FPS."""
    index = int(time * fps)
    return index % count if loop else min(index, count - 1)


class Animation:
    def __init__(self, frames: list[pygame.Surface], fps: float, loop: bool = True) -> None:
        self.frames = frames
        self.fps = fps
        self.loop = loop
        self.time = 0.0

    def update(self, dt: float) -> None:
        self.time += dt

    @property
    def frame(self) -> pygame.Surface:
        return self.frames[frame_index(self.time, self.fps, len(self.frames), self.loop)]
