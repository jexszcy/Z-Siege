"""Game settings. Tune here. Weapon stats: systems/weapons.py. Zombie stats: entities/zombie.py."""

TITLE = "Z-Siege"
WIDTH, HEIGHT = 1280, 720
FPS = 60
MAX_DT = 0.05  # seconds; a stalled window must not teleport zombies
TILE_SIZE = 48  # world units
ZOOM = 1.5  # screen pixels per world unit
MAP_SIZE = (108, 84)  # tiles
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
REGEN_DELAY = 12.0  # seconds without damage before health creeps back
REGEN_RATE = 1.5  # hp/s
WAVE_HEAL = 0.25  # share of full health a new wave gives back; the fallen get up with half
START_MONEY = 0
SUPPLY_RATE = 10  # shop dollars to a dog tag, for gear bought at home for one run
BUYBACK_PRICE = 100  # dog tags for the first way back in a run; each next one costs double
BUYBACK_TIME = 3.0  # seconds to say yes before the run is over
BUYBACK_ARM = 0.4  # the prompt ignores input this long, so a click still going from the fight spends nothing
BUYBACK_ANIM = 1.2  # seconds of the way back
BUYBACK_BLAST = 170.0  # px: the dead this close burst as you land
GHOST_TIME = 5.0  # seconds unseen and unhurt after it
VANISH_TIME = 5.0  # the marksman's V: seconds unseen
VANISH_EVERY = 30.0  # from one vanishing to the next
VANISH_CRIT = 2.0  # times the gun's critical damage meanwhile; every shot is one

ARMOR_POINTS = 100.0
ARMOR_SOAK = 0.7  # share of each hit the vest takes while it lasts
SCOPE_STEP = 0.07  # extra view per scope star
SNIPER_VIEW = 0.2  # extra view while the sniper rifle is in hand
SNIPER_VIEW_MAXED = 0.35  # and at five stars
VIEW_MAX = 1.0 + SCOPE_STEP * 5 + SNIPER_VIEW  # keeps the player this far from the map's edge
VIEW_TOP = 1.0 + SCOPE_STEP * 5 + SNIPER_VIEW_MAXED  # the widest the camera ever draws
ACCURACY_STEP = 0.1  # less spread per stabiliser star
MAX_STARS = 5
STAR_DAMAGE = 0.25  # extra damage per star above the first, so 5 stars doubles it
TOP_STARS = 2 * MAX_STARS  # damage has a second set of five, for the late game's money
TIER_STEP = 0.25  # each of those multiplies the damage this much further
RADIUS_STEP = 0.1  # wider blast or fire per gear (and rocket) star above the first
BARRICADE_STEP = 0.5  # extra barricade strength per star above the first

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
RISE_TIME = 1.0  # a called skeleton digs its way out before it can move
CAST_TIME = 1.0  # the summoner's gesture
MAX_MINIONS = 3
SLOWMO = 0.2  # how fast the game runs while a boss is introduced or a quest is won
BOSS_INTRO = 5.0  # seconds a boss's banner stays up
BRIEFING = 8.0  # seconds a co-op team has to read what to do before the world moves
OUTRO_PANEL = 2.5  # seconds after a quest is won before the figures show
OUTRO_DONE = 4.5  # and before the buttons work
CALLED_PAY = 0.2  # share of the usual money for a zombie that was called up, not sent by the wave
CALLED_DROP = 0.02  # and how rarely it leaves supplies
BOLT_SPEED = 260.0
CHARGE_RANGE = 260.0  # a tanker starts its charge from this close
CHARGE_WINDUP = 0.7  # the warning before it goes; time to step aside
CHARGE_SPEED = 430.0
HURRY_BEYOND = 560.0  # off screen, zombies rush: they still spawn anywhere without dawdling in
HURRY = 1.8
MED_DROP_HP = 30
PICKUP_REACH = 34.0
# From the first rage level (wave 6) they lunge. The line is fixed at the crouch, so sidestep it.
LUNGE_RANGE = 80.0  # px from the player
LUNGE_WINDUP = 0.15
LUNGE_TIME = 0.32
LUNGE_SPEED = 420.0
LUNGE_EVERY = 3.5
