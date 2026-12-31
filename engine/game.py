import pygame

import config
from engine import audio
from utils.resource_paths import resource
from engine.scene_manager import SceneManager
from ui.splash import SplashScene


class Game:
    def __init__(self) -> None:
        # Small buffer so shots are not late. No changes allowed: the mixer stays in the sound files'
        # own format and SDL converts the mix, not every file on load (4x the memory at 48 kHz stereo).
        pygame.mixer.pre_init(22050, -16, 1, 512, allowedchanges=0)
        pygame.init()
        pygame.display.set_icon(pygame.image.load(resource("icons", "app.png")))  # before the window opens
        # SCALED keeps the logical resolution and remaps mouse coordinates for us.
        self.screen = pygame.display.set_mode(
            (config.WIDTH, config.HEIGHT), pygame.SCALED | pygame.RESIZABLE
        )
        pygame.display.set_caption(config.TITLE)
        pygame.display.toggle_fullscreen()  # opens fullscreen, as F11 would leave it; F11 goes back to a window
        self.clock = pygame.time.Clock()
        self.scenes = SceneManager(SplashScene())
        self.scenes.scene.draw(self.screen)  # the logo at once, not a black window
        pygame.display.flip()
        audio.start()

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
            audio.ambience(self.scenes.scene.ambience)  # does nothing until it changes
            self.scenes.scene.draw(self.screen)
            pygame.display.flip()
        pygame.quit()  # the window goes at once; leaving a room can take a few seconds more
        self.scenes.scene.close()
