# Z-Siege

Top-down 2D zombie survival for Windows. Plays offline alone or online with friends, CPU only. Replaces the earlier tower defense
spec (see git history), which was not the intended game.

## Before, during and after a run

- **Loading screen.** The game opens fullscreen on its logo with a progress bar while the sounds and
  the title screen's pictures are read. It stays at least 1.5 s; closing, F11 and M work on it.
- **Briefing.** A run opens on what it is for: the job, what to collect and how. Alone, Enter or a
  click starts it; in co-op the world waits 8 s.
- **Starting gear.** From the title screen, guns and throwables can be bought with dog tags
  (a tenth of their shop price) for the next run only. Solo only.
- **Buy back.** On death, solo, a 3 s prompt offers full health and armor for 100 dog tags, double
  each further time in the run. The survivor drops back in, the dead close by burst (bosses stand it),
  and for 5 s nothing sees or hurts them.
- **Boss introduction.** The first time a boss is on a screen, the game drops to a fifth of its
  speed for 5 s under a banner with its picture, name and tricks.
- **Quest complete.** The remaining zombies burst one by one in slow motion, then time, kills, money
  and dog tags count up.
- **Best scores.** Kept in `scores.db` (SQLite) beside the save, never sent anywhere. Survival ranks
  by wave, quests by time.

## Sound

All of it is synthesized by `tools/make_sounds.py`, so nothing is borrowed; `engine/audio.py` plays it.
M mutes all of it.

- **Background.** One 24 s loop for the menus and one for each location (night woods, an open road,
  dead wards, a windy graveyard, a running warehouse), quieter than the effects, cross-faded over
  1.5 s. It stops when a run is over.
- **Zombies.** Groans, attack snarls and death cries for each kind (bosses share a voice, as do
  splitters of every size; skeletons rattle), fainter the farther off, at most three living voices
  and two deaths at once, so a horde is not noise. A hiss warns of a lunge.
- **Moments.** App start, run start, wave start and clear, a new rage level, a boss's arrival, quest
  hordes, team mates falling and getting up, game over and quest won.
- **The rest.** A few takes of every gun, reloads, hits, hurt, explosions, planks breaking and being
  nailed, supplies, the shop and quest steps, and the menus.

## Co-op lobby

Everyone sets a name, previews their survivor (only ones they own) and sees the chosen map and mode.
Start needs every guest to be ready, then counts down from three.

## Quest mode

Chosen next to the place (title screen or co-op lobby), with a difficulty: peaceful, contagious or
deadly. No waves: each place has one job, on a much larger map, with zombies trickling in, hordes
every half minute or so, and nastier kinds once the job is 80 % done.

| Place | Job | Peaceful / contagious / deadly |
|---|---|---|
| Forest | Rescue survivors: they follow (5 at most) to a safe room no zombie can enter. | 10 / 20 / 50 |
| Highway | Carry cans of fuel (5 at most) to the helicopter. | 10 / 20 / 50 |
| Hospital | Find syringes and cure the sick, who bite anyone without one. Some syringes lie in the yard. | 10 / 20 / 50 |
| Graveyard | Find the gate of a maze. | few / some / all dead ends |
| Warehouse | Bosses, in a compound about three times the survival size. | 1 then 1 / 2 then 2 / all eight, twice |

Progress counts what is delivered and what is being carried (in the maze: how much of the map is
uncovered, against what the shortest way uncovers). On contagious and deadly every tenth of it brings
a horde and makes the dead faster and harder, until slow kinds come on as fast as walkers. Bosses join
(not in the warehouse): peaceful one at 80%; contagious at 50% and 80%; deadly one early, one at 50%,
two at 80%.

Finishing pays 30 / 75 / 200 dog tags. In co-op a fallen player gets up after 20 s next to a team
mate, and what they carried is put down where they fell. Called-up zombies (boss hordes,
skeletons) pay a fifth of the usual and rarely drop supplies.

No quest map is square, and each is new every game. Forest: a cabin with a lean-to, ruined huts,
fallen trees and thickets. Highway: a long winding road with a barrier down the middle, jams and
filling stations. Hospital: corridors, a lobby, wards with rows of beds, store rooms, offices and
waiting rooms, in a yard. Graveyard: an irregular maze with burial courts. Warehouse: racks and
offices inside the compound.

## Commands

    .\.venv\Scripts\python.exe main.py          # play
    .\.venv\Scripts\python.exe test_game.py     # tests
    .\build.ps1                                 # dist\Z-Siege\Z-Siege.exe

Pictures were generated with Google Flow and are kept in `art/raw/`; `tools/build_art.py` cuts them
into game assets; `tools/draw_art.py` draws the few that were not generated (fire, grave, skeleton, the
three equipment icons). Maps are generated at run time by `maps/generator.py`, audio from `tools/make_sounds.py`.

## Co-op

Up to four players, online. One creates a room: their PC is the server. They share a code, pick the
map, everyone picks a survivor they own, and the creator starts.

- Networking is ZeroTier, set up by the game on first use (download from zerotier.com, signature
  check, silent install, firewall rule, one permission prompt). Rooms use an ad-hoc ZeroTier network,
  so there is no account and no server to run. Code = host's ZeroTier node ID + a six letter secret.
- A room is private unless its creator switches Public on. Public rooms are listed for everyone with
  the same version under `z-siege/rooms/v1/` on a free public MQTT broker (`systems/rooms.py`): the
  host's name, map, mode, player count and join code. A listing goes when the room closes, fills or
  starts, or when the host drops off. Anyone can post to the broker, so listings are checked before
  they are shown. If the broker is down the game says so and room codes still work.
- Every network wait shows a turning loader and takes no input. After 60 s it is stopped and the
  player is back on the title screen. Installing ZeroTier is not cut off: it is local work, and
  stopping an installer halfway would break it.
- The host sends numbered turns, 60 a second, holding everyone's keys (a guest holds up to four back to even out the connection); every machine runs the same simulation from
  the same seed (`systems/coop.py`). Checksums end the game if a machine drifts.
- Every kill and wave bonus pays every player. A fallen player gets up at the next wave; the run ends
  when all are down. Nothing pauses; menus and the shop leave you standing still.
- Not built: same Wi-Fi discovery, Bluetooth.

## Updates

The version is in `version.py`. When `REPO` there names the GitHub repository, the game asks it for the
latest release at start, in the background, sending nothing about the player. A newer version puts a
prompt on the title screen: the built game downloads the release zip, closes, copies itself over and
starts again; run from source it opens the release page. Releases are made with `release.ps1`.

## Game

- The character faces the cursor and holds a gun. Starts with a pistol.
- Guns behave like guns: cycle time, semi or full auto, magazine plus chambered round, slower
  reload when empty, recoil that widens spread and settles, wider spread while moving, damage
  falloff, penetration, knockback, ejected casings.
- Wooden plank barricades block the openings. Zombies tear planks off to reach the player.
  Holding E nails them back; letting go keeps the progress. No shooting while repairing, but
  reloading works. The player walks through barricades. Bullets pass between planks and over low cover
  (logs, tyres, beds, carts, wheelchairs, gravestones, barrels: the ones with a short shadow), and stop at
  walls, trees, rocks, vehicles and crate stacks. Nobody walks through either kind.
- Each game builds a new large map: a lopsided compound with 6 to 11 barricades, cover and
  spawns. The camera keeps the player in the middle, zoomed 1.5x. Red arrows point to
  off-screen barricades under attack. Zombies spawn anywhere outside the walls, never on screen.
  A mini map (top right) shows walls, cover, barricades, every zombie and the player.
- Five locations: forest, highway, hospital, graveyard, warehouse. Each has its own ground,
  walls, props and horror zombies. All creatures are drawn from straight above.
- Every location moves: burning wrecks, ambulance lights and blowing paper (highway); fireflies, leaves and
  mist (forest); flickering lamps, sparking cables and drips (hospital); hands clawing out of graves, wisps
  and fog (graveyard); bubbling barrels, steam vents, a turning beacon and sparks (warehouse). Decoration only.
- Three difficulties (peaceful, contagious, deadly): the harder ones send more, tougher, faster waves
  and pay more dog tags. Their bosses get 30% (contagious) or 50% (deadly) more health, damage and
  speed on top, in quests too.
- Endless waves. Health refills when each wave starts, and clearing one pays a bonus.
  Zombies grow a little every wave: health, speed and damage. Every 5th wave (5, 10, 15, ...) is a
  rage wave: for that wave only they are 25% faster, hit 30% harder, swing 35% faster and lunge twice
  as often, with a coloured light under their feet and a banner saying so. From wave 6 they also head for where the player is going, and lunge when close (a flash, then a dash
  along a fixed line: sidestep it). Zombies come in from their own side from the first wave, more widely
  from wave 6. More can be on the map at once (40, then 50, 60, 70). Late runners outpace a player
  without the speed boost. Kill money grows with their toughness, but from
  wave 1 to 20 both the chance that a kill pays and the sum fall to half (bosses always pay). A zombie that touches the player hits
  at once, then again at its own pace. Off screen they rush, so they can spawn anywhere on the map
  without trickling in.

  | From wave | Zombie | Behaviour |
  |---|---|---|
  | 1 | Walker | Plain. |
  | 3 | Runner | Fast, low damage. |
  | 5 | Brute | Very slow, tanky, huge damage. |
  | 6 | Flyer | Flies over walls, props and planks, lands about two people away, then walks. |
  | 7 | Bloater | Explodes on death. |
  | 8 | Splitter | Splits in two when killed, three times over (15 bodies in all). |
  | 10 | Tanker | Shows a red lane, then charges to where the player was. Stunned afterwards. |
  | 12 | Summoner | Throws weak bolts from range; raises a skeleton every 10 s, at most 3 alive. |

- Kills sometimes drop an ammo box or a med kit (more often from big zombies). Walk over it to
  take it; it blinks and vanishes after 25 s. A med kit waits while health is full.
- Guns: SIG P226 (free), Dual Berettas (automatic, barrels take turns), Desert Eagle, Colt Python,
  MP5K, Remington 870, Saiga-12 (automatic shotgun), AK-47, Remington 700, M2 flamethrower, RPG-7.
  The Remington 700 shows a laser guide and its round goes through every zombie in line.
  Flames pass through a crowd and keep it burning for 2 s. A rocket explodes on what it hits; the
  blast spares the player and the barricades.
- Shop (B, pauses the game): a picture card for every gun, ammo pack, supply and upgrade, with a
  detail panel on the right. Click selects, double-click buys (the panel button buys in one click);
  arrows and Enter do the same. Ammo packs have no limit, gun upgrades go from 1 to 5 stars (each
  adds 25% damage). Refused purchases say why. Pistol ammo is unlimited. "Repair all" puts every
  barricade back to full.
- Throwables and wire (right click uses the selected one, F switches, 5 of each at most). Frag grenade (3 s
  fuse), cluster grenade (six bomblets), land mine (flyers pass over), molotov (fire for 10 s),
  barbed wire: laid at your feet, hurts zombies crossing it, stays until Q picks it up to lay it
  elsewhere. Laid wire counts toward its limit. Flyers pass over fire and wire.
- Barricades can also be bought ($400; barbed wire is $700 a pair): right click nails one two tiles wide ahead of you, toward the mouse.
  E repairs it and Q takes it back once it is whole. The map's own barricades cannot be taken.
- The gear bag (5 levels) lets you carry 2 more of each grenade and mine and 5 more barbed wire per level.
  Barricades gain 2 per level for the first three only.
- Health comes back slowly: 1.5 a second after 12 s unhurt, and a new wave gives back a quarter
  (the fallen get up with half). Supplies on the ground glow, green for health and gold for ammo.
- Every 10th wave ends with a boss: Patient Zero, The Sprinter, Goliath, Nightwing, The Plague, The
  Hydra, The Warlord, The Lich (10 to 80, then round again). Each calls a horde of its own kind and has
  its own tricks (ground slam, leap, volleys, poison pools, blink, healing). At 35% health it enrages:
  faster, harder, tricks come more often. Data: `systems/bosses.py`.
- Dog tags: each cleared wave gives 5 + wave, boss waves 50 more. They buy survivors, saved in
  `%APPDATA%\Z-Siege\save.json`. Press C on the title screen.

  | Survivor | Price | Traits |
  |---|---|---|
  | Survivor | free | none |
  | Gunslinger | 1200 | Colt Python, quick hands and tool belt maxed, every barricade repaired each wave, barbed wire 30% stronger and longer lasting |
  | Juggernaut | 1800 | 260 health and armor, both refilled each wave, heals 4x faster, Desert Eagle, drum mag maxed |
  | Marksman | 1950 | Remington 700, scope maxed, V: unseen and unhurt 5 s every 30 s, every shot a double critical meanwhile |
  | Demolitionist | 6000 | RPG, frags, clusters and mines filled up each wave, explosives 30% harder, speed maxed |

  In a quest each tenth of the job counts as a wave.
- Five stars unlock a trick on every gun (the last star costs ten first steps):
  SIG P226: the last round of a magazine explodes like a frag grenade. Dual Berettas: 1700 rounds a minute.
  Desert Eagle: the damage of a 2-star Remington 700. Colt Python: fires the shotgun's blast. MP5K: a 100-round
  magazine before drum mags. Remington 870: a free second shot. Saiga-12: the same, and throws zombies back.
  AK-47: 1700 rounds a minute that go through everything. M249: 1700 rounds a minute and no reloading.
  Remington 700: ricochets into 10 more zombies and sees farther. Flamethrower: slows, and leaves the ground
  burning for 2 s. RPG-7: each star widens the blast; at five, a cluster grenade goes off with every rocket.
- Damage has a second set of five stars (red) on every gun and every throwable that hurts, each 25% more on top.
  They are priced for the late game. The RPG's damage comes only from them (50% each); its first set widens
  the blast. Its bomblets take a quarter of the rocket's damage, not the thrown cluster's.
- One cluster grenade takes a quarter of a boss's full health at most.
- Critical hits for the one-round guns: SIG 15% x2, Desert Eagle 20% x2.5, Colt 25% x3, Remington 700 35% x3.
- Each boss killed brings a companion (`systems/companions.py`, three at most): a random survivor who follows
  and shoots from a spot of their own near you, changing it every few seconds. Zombies ignore them. T, or Team in
  the shop, shows your guns and companions: drag a gun onto one (or click both) to hand it over. You no longer
  carry it and it spends your ammo until you take it back. Without ammo they use their own pistol.
- Barbed wire wears out: 40 zombie-seconds, 20 more per star. A five-star mine is back 25 s after it goes off.
- Each throwable has 1 to 5 stars too (`systems/throwables.py`). Frag, cluster, mine and molotov: more damage
  and a wider blast. At five: cluster bomblets burst into more, a mine is replaced where it went off (Q picks it
  up), a molotov slows. Barbed wire: damage, then a second set of five stars that slows. Barricade: stronger.
- Equipment with 1 to 5 stars: Scope (7% wider view per star; the sniper rifle adds 20% while it is in
  hand), Stabiliser (10% tighter spread per star, every gun), Drum mag (15% more rounds per star,
  every gun).
- An empty gun reloads by itself when there is ammo for it.
- Health also creeps back after 8 s without damage.

## Controls

WASD move, mouse aim, left click fire, right click use the selected gear, R reload, wheel or 1-9 and 0 change gun, B shop,
F switch gear, Q pick up, C survivors (title), hold E repair, Space start next wave, Esc pause (Q twice to quit), F11 fullscreen (the game opens fullscreen), M mute.

## Technical

- Python 3.14, pygame-ce, Pillow (asset tools only). 1280x720 logical, resizable, 60 FPS.
- Hand-painted style, sprite sheet animation. AI-generated pictures: check Google's Flow terms
  before selling the game.
- World units are 48 px tiles; art is built at `ZOOM` times that (rebuild art after changing it).
- One look for every screen (`ui/widgets.py`): dark chamfered plates, bone text, amber prices.
  Fonts: Black Ops One and Barlow Condensed (SIL Open Font License, in `assets/fonts/`).
- Low-end target: dual-core, 4 GB RAM, integrated graphics, Windows 10.
- Layout: `systems/` and `entities/` are the simulation (no drawing), `ui/` draws and reads input.
- Tuning: `config.py`, `systems/weapons.py`, `entities/zombie.py`.
