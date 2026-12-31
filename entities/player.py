from pygame import Vector2

import config
from systems.weapons import WEAPONS, Gun


class Player:
    def __init__(self, pos: Vector2) -> None:
        self.pos = Vector2(pos)
        self.velocity = Vector2()  # what it really moved last step, for zombies that cut you off
        self.angle = 0.0  # radians, 0 = east
        self.hp = config.PLAYER_HP
        self.armor = 0.0
        self.max_armor = config.ARMOR_POINTS
        self.throwables: dict[str, int] = {}
        self.worn: list[float] = []  # wear on the used rolls of wire in the bag
        self.throw_kind = "frag"  # what G throws
        self.levels: dict[str, int] = {}  # shop upgrades bought
        self.guns = [Gun(WEAPONS[0])]
        self.index = 0
        self.walk_time = 0.0
        self.since_hurt = 99.0
        self.ghost = 0.0  # seconds left unseen and unhurt
        self.vanisher = False  # can vanish with V
        self.vanish_wait = 0.0  # seconds until it can again
        self.deadeye = 0.0  # seconds left in which every shot is a double critical
        self.boosts: dict[str, float] = {}  # the survivor's own multipliers, see systems/characters.py
        self.flash = 0.0  # muzzle flash seconds left
        self.money = 0
        self.character = None  # set by the World
        self.repairing = None  # the barricade being nailed
        self.gone = False  # left a co-op game

    @property
    def max_hp(self) -> float:
        return (config.PLAYER_HP + 25 * self.levels.get("health", 0)) * self.boosts.get("hp", 1.0)

    @property
    def speed(self) -> float:
        return config.PLAYER_SPEED * (1 + 0.12 * self.levels.get("speed", 0))

    @property
    def reload_rate(self) -> float:
        return 1 / (1 - 0.15 * self.levels.get("reload", 0))

    @property
    def repair_rate(self) -> float:
        return 1 + 0.35 * self.levels.get("repair", 0)

    @property
    def view(self) -> float:
        """How much wider than normal the camera sees."""
        return (1 + config.SCOPE_STEP * self.levels.get("scope", 0)
                + ((config.SNIPER_VIEW_MAXED if self.gun.maxed else config.SNIPER_VIEW)
                   if self.gun.spec.aim_line else 0.0))

    def fit(self, gun: Gun) -> None:
        gun.spread_scale = 1 - config.ACCURACY_STEP * self.levels.get("accuracy", 0)
        gun.mag_level = self.levels.get("magazine", 0)

    def equip(self) -> None:
        """Fit the stabiliser and magazines to every gun carried."""
        for gun in self.guns:
            self.fit(gun)

    @property
    def gun(self) -> Gun:
        return self.guns[self.index]

    def owned(self, name: str) -> Gun | None:
        return next((g for g in self.guns if g.spec.name == name), None)

    def switch(self, step: int) -> bool:
        if len(self.guns) < 2:
            return False
        self.gun.cancel_reload()
        self.index = (self.index + step) % len(self.guns)
        return True

    def hurt(self, amount: float) -> None:
        if self.ghost:
            return
        soaked = min(self.armor, amount * config.ARMOR_SOAK)
        self.armor -= soaked
        self.hp = max(0.0, self.hp - (amount - soaked))
        self.since_hurt = 0.0
