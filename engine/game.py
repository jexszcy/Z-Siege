import pygame

import config
from engine import audio
from systems import updates
from engine.scene_manager import SceneManager
from ui.main_menu import TitleScene


class Game:
    def __init__(self) -> None:
        pygame.mixer.pre_init(22050, -16, 1, 512)  # small buffer so shots are not late
        pygame.init()
        # SCALED keeps the logical resolution and remaps mouse coordinates for us.
        self.screen = pygame.display.set_mode(
            (config.WIDTH, config.HEIGHT), pygame.SCALED | pygame.RESIZABLE
        )
        pygame.display.set_caption(config.TITLE)
        self.clock = pygame.time.Clock()
        audio.start_music()
        updates.current.check()
        self.scenes = SceneManager(TitleScene())

    def run(self) -> None:
        running = True
        while running:
            dt = min(self.clock.tick(config.FPS) / 1000, config.MAX_DT)
            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    running = False
                elif event.type == pygame.KEYDOWN and event.key == pygame.K_F11:
                    pygame.display.toggle_fullscreen()
                elif event.type == pygame.KEYDOWN and event.key == pygame.K_m and not self.scenes.scene.typing:
                    audio.toggle_mute()
                else:
                    self.scenes.scene.handle(event)
            self.scenes.update(dt)
            self.scenes.scene.draw(self.screen)
            pygame.display.flip()
        pygame.quit()  # the window goes at once; leaving a room can take a few seconds more
        self.scenes.scene.close()
