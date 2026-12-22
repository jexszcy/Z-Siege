"""Run: python test_game.py"""

import os

os.environ["SDL_VIDEODRIVER"] = "dummy"

import pygame

import config
from engine import asset_manager as assets
from engine.animation import Animation
from engine.scene_manager import SceneManager
from ui.main_menu import PlayScene, TitleScene


def key(code: int) -> pygame.event.Event:
    return pygame.event.Event(pygame.KEYDOWN, key=code)


def main() -> None:
    pygame.init()
    pygame.display.set_mode((config.WIDTH, config.HEIGHT))

    rows = assets.sheet("sprites/robot_walk.png", config.FRAME_SIZE)
    assert [len(row) for row in rows] == [6, 6, 6, 6]

    loop = Animation(rows[0], fps=10)
    loop.update(0.75)  # frame 7 wraps to 1
    assert loop.frame is rows[0][1] and not loop.done

    once = Animation(rows[0], fps=10, loop=False)
    once.update(2.0)  # holds the last frame
    assert once.frame is rows[0][5] and once.done

    scenes = SceneManager(TitleScene())
    title = scenes.scene
    title.handle(key(pygame.K_RETURN))
    scenes.update(0.016)
    assert isinstance(scenes.scene, PlayScene) and title.next is None
    scenes.scene.handle(key(pygame.K_ESCAPE))
    scenes.update(0.016)
    assert isinstance(scenes.scene, TitleScene)
    print("ok")


if __name__ == "__main__":
    main()
