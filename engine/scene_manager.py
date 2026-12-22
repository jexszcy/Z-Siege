import pygame


class Scene:
    next: "Scene | None" = None  # set this to change scenes

    def handle(self, event: pygame.event.Event) -> None: ...

    def update(self, dt: float) -> None: ...

    def draw(self, screen: pygame.Surface) -> None: ...


class SceneManager:
    def __init__(self, scene: Scene) -> None:
        self.scene = scene

    def update(self, dt: float) -> None:
        self.scene.update(dt)
        upcoming, self.scene.next = self.scene.next, None
        if upcoming:
            self.scene = upcoming
