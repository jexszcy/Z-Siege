"""Game settings. Tune here. Weapon stats: systems/weapons.py. Zombie stats: entities/zombie.py."""

TITLE = "Guntroller"
WIDTH, HEIGHT = 1280, 720
FPS = 60
MAX_DT = 0.05  # seconds; a stalled window must not teleport zombies
TILE_SIZE = 48  # world units
ZOOM = 1.5  # screen pixels per world unit
MAP_SIZE = (72, 56)  # tiles
# theme id -> name on the location screen
THEMES = {
    "forest": "Dark Forest",
    "highway": "Dead Highway",
    "hospital": "Hospital",
    "graveyard": "Graveyard",
    "warehouse": "Warehouse",
}

PLAYER_SPEED = 170.0  # px/s
PLAYER_RADIUS = 16.0
PLAYER_HP = 100.0
REGEN_DELAY = 5.0  # seconds without damage before health returns
REGEN_RATE = 10.0  # hp/s
START_MONEY = 0

ARMOR_POINTS = 100.0
ARMOR_SOAK = 0.7  # share of each hit the vest takes while it lasts
MAX_STARS = 5
STAR_DAMAGE = 0.25  # extra damage per star above the first, so 5 stars doubles it

BARRICADE_HP = 100.0
REPAIR_RATE = 20.0  # hp/s while E is held, so a full rebuild takes 5 s
PLANKS = 5  # per barricade
ALARM_TIME = 2.0  # seconds an off-screen arrow stays after a barricade is hit
FLASH_TIME = 0.09  # muzzle flash and recoil, seconds
REPAIR_REACH = 70.0  # px from the barricade

FIRST_BREAK = 3.0
BREAK_TIME = 12.0  # between waves; Space skips
MAX_ALIVE = 40  # ponytail: separation is O(n^2); use a spatial hash before raising this a lot
