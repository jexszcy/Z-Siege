# Guntroller

Top-down 2D zombie survival for Windows. Offline, CPU only. Replaces the earlier tower defense
spec (see git history), which was not the intended game.

## Commands

    .\.venv\Scripts\python.exe main.py          # play
    .\.venv\Scripts\python.exe test_game.py     # tests
    .\build.ps1                                 # dist\Guntroller\Guntroller.exe

Pictures were generated with Google Flow and are kept in `art/raw/`; `tools/build_art.py` cuts them
into game assets. Maps are generated at run time by `maps/generator.py`, audio from `tools/make_sounds.py`.

## Game

- The character faces the cursor and holds a gun. Starts with a pistol.
- Guns behave like guns: cycle time, semi or full auto, magazine plus chambered round, slower
  reload when empty, recoil that widens spread and settles, wider spread while moving, damage
  falloff, penetration, knockback, ejected casings.
- Wooden plank barricades block the openings. Zombies tear planks off to reach the player.
  Holding E nails them back; letting go keeps the progress. No shooting while repairing, but
  reloading works. The player walks through barricades. Bullets pass between planks and stop at walls and props.
- Each game builds a new large map: a lopsided compound with 6 to 11 barricades, cover and
  spawns. The camera keeps the player in the middle, zoomed 1.5x. Red arrows point to
  off-screen barricades under attack. Zombies spawn anywhere outside the walls, never on screen.
  A mini map (top right) shows walls, cover, barricades, every zombie and the player.
- Five locations: forest, highway, hospital, graveyard, warehouse. Each has its own ground,
  walls, props and horror zombies.
- Endless waves, more zombies each wave and tougher each wave.
  Walker; runner (wave 3, fast, low damage); brute (wave 5, very slow, tanky, huge damage);
  bloater (wave 7, explodes on death).
- Money per kill depends on zombie type and wave.
- Shop (B, pauses the game) sells SMG, shotgun, assault rifle, sniper rifle, ammo packs (no
  limit), gun upgrades from 1 to 5 stars (each star adds 25% damage), med kit, full med kit,
  armor vest, and upgrades for speed, max health, reload speed and repair speed.
  Pistol ammo is unlimited.
- An empty gun reloads by itself when there is ammo for it.
- Health returns after 5 s without damage.

## Controls

WASD move, mouse aim, left click fire, right click reload, wheel change gun, B shop,
hold E repair, Space start next wave, Esc pause, F11 fullscreen, M mute.

## Technical

- Python 3.14, pygame-ce, Pillow (asset tools only). 1280x720 logical, resizable, 60 FPS.
- Hand-painted style, sprite sheet animation. AI-generated pictures: check Google's Flow terms
  before selling the game.
- World units are 48 px tiles; art is built at `ZOOM` times that (rebuild art after changing it).
- Low-end target: dual-core, 4 GB RAM, integrated graphics, Windows 10.
- Layout: `systems/` and `entities/` are the simulation (no drawing), `ui/` draws and reads input.
- Tuning: `config.py`, `systems/weapons.py`, `entities/zombie.py`.
