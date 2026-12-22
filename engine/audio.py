"""Sound effects and music. Silently does nothing on a machine without an audio device."""

from functools import cache

import pygame

from utils.resource_paths import resource

muted = False


@cache
def _sound(name: str) -> pygame.mixer.Sound:
    return pygame.mixer.Sound(resource("audio", f"{name}.wav"))


def play(name: str) -> None:
    if pygame.mixer.get_init() and not muted:
        _sound(name).play()


def start_music() -> None:
    if pygame.mixer.get_init():
        pygame.mixer.set_num_channels(32)
        pygame.mixer.music.load(resource("audio", "music.wav"))
        pygame.mixer.music.set_volume(0.5)
        pygame.mixer.music.play(-1)


def toggle_mute() -> None:
    global muted
    muted = not muted
    if pygame.mixer.get_init():
        if muted:
            pygame.mixer.music.pause()
            pygame.mixer.stop()
        else:
            pygame.mixer.music.unpause()
