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
REGEN_DELAY = 8.0  # seconds without damage before health returns; a new wave refills it anyway
REGEN_RATE = 4.0  # hp/s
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
LAND_DISTANCE = 110.0  # a flying zombie drops about two people away
KEEP_DISTANCE = 220.0  # a summoner stays this far, close enough to be seen
SUMMON_EVERY = 10.0
MAX_MINIONS = 3
BOLT_SPEED = 260.0
CHARGE_RANGE = 260.0  # a tanker starts its charge from this close
CHARGE_WINDUP = 0.7  # the warning before it goes; time to step aside
CHARGE_SPEED = 430.0
HURRY_BEYOND = 560.0  # off screen, zombies rush: they still spawn anywhere without dawdling in
HURRY = 1.8
MED_DROP_HP = 30
PICKUP_REACH = 34.0
MAX_ALIVE = 40  # ponytail: separation is O(n^2); use a spatial hash before raising this a lot
