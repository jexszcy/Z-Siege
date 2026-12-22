# Guntroller: decisions (2026-12-22)

These override the spec below where they differ.

- Title "Guntroller": gun turrets against robots. Classic tower defense.
- First version: 1 map, 3 towers, 3 enemies, 1 boss, 10 waves, 3 upgrade levels. Fixed road.
- May be sold later: only original or CC0 assets.
- Pixel art, top-down. Pillow-generated placeholder sprites first, swap for CC0 or hand-drawn (Pixelorama) later.
- Sprite sheet animation: 64x64 frames on 48 px tiles. Enemies 4-direction: walk 6, death 6. Towers: idle 4, fire 4. Impact 5.
- Tile map made in Tiled. Enemies follow waypoints with delta time. Turrets rotate smoothly to target.
- Shots mix homing and straight/arcing (can miss), by tower type.
- 1280x720 logical, resizable, F11 fullscreen, 60 FPS. Mouse, keys 1-3 towers, Space next wave, Esc pause.
- Free CC0 sounds and music.
- Python 3.14 in `.venv`. Git commit after each phase.
- Stop after each phase for a playtest.
- Low-end target: dual-core, 4 GB RAM, integrated graphics, Windows 10.

---

# Python 2D Game Development — Tool & Package Collection

## 1. Project Overview

**Objective:** Build lightweight 2D desktop games using Python, primarily targeting Windows desktop environments.

The initial game implementation will follow a Tower Defense-style architecture with:
- 2D rendering.
- Sprite-based graphics.
- Grid-based maps.
- Tower placement and upgrades.
- Enemy movement and wave management.
- Projectile and attack systems.
- Game UI and HUD.
- Animations and particle effects.
- Mouse and keyboard interactions.

### Technical requirements
- Python 3.11+
- CPU-friendly rendering.
- No mandatory internet connection.
- No mandatory GPU or 3D rendering.
- Local asset management.
- Standalone Windows executable support.
- Modular and maintainable codebase.

---

# 2. Core Libraries and Packages

## A. Rendering and Game Engine

### 1. Pygame CE
Package: `pygame-ce`

Purpose: Main 2D rendering and game development framework.

Responsibilities:
- Game loop management.
- Window creation and management.
- Sprite rendering.
- Image and texture loading.
- Keyboard and mouse input.
- Audio playback.
- Collision detection.
- Surface manipulation.
- Frame-rate management.

Installation:

```bash
pip install pygame-ce
```

Documentation:
https://pyga.me/

GitHub:
https://github.com/pygame-community/pygame-ce

Implementation requirements:
- Use a centralized game loop.
- Use delta time for movement and animation.
- Use sprite groups for managing entities.
- Cache frequently used assets.
- Avoid unnecessary surface recreation.
- Separate update and rendering logic.

## B. User Interface

### 2. pygame_gui
Package: `pygame_gui`

Purpose: Build conventional graphical interface elements.

Responsibilities:
- Buttons.
- Text inputs.
- Dropdown menus.
- Sliders.
- Scrollable panels.
- Dialog windows.
- Settings menus.
- UI themes.

Installation:

```bash
pip install pygame_gui
```

Documentation:
https://pygame-gui.readthedocs.io/

Implementation requirements:
- Separate game HUD from menu interfaces.
- Use reusable UI components.
- Support resolution scaling.
- Avoid rebuilding UI elements every frame.
- Ensure UI input does not unintentionally trigger gameplay actions.

### 3. Custom Pygame UI Components

For game-specific interfaces, implement custom components using Pygame CE.

Examples:
- Tower selection panel.
- Tower upgrade panel.
- Resource indicators.
- Wave progression indicator.
- Health bars.
- Tower range indicators.
- Custom game buttons.
- Tooltips.

Use pygame_gui for conventional menus and custom rendering for game-specific HUD elements.

---

# 3. Physics and Collision

### 4. Pymunk
Package: `pymunk`

Purpose: Optional 2D physics engine.

Responsibilities:
- Rigid-body simulation.
- Collision detection.
- Physics-based movement.
- Forces and impulses.
- Physics constraints.

Installation:

```bash
pip install pymunk
```

Documentation:
https://www.pymunk.org/

Implementation requirements:
- Use only when actual physics simulation is necessary.
- Do not use a physics engine for simple tower targeting or predefined enemy paths.
- Prefer lightweight mathematical collision checks for ordinary gameplay.

### 5. NumPy
Package: `numpy`

Purpose: Numerical computation.

Responsibilities:
- Vector calculations.
- Distance calculations.
- Coordinate transformations.
- Array processing.
- Efficient numerical operations.

Installation:

```bash
pip install numpy
```

Use NumPy only where it provides a measurable advantage. Avoid introducing unnecessary array conversions in frequently executed rendering operations.

---

# 4. Image and Asset Processing

### 6. Pillow
Package: `Pillow`

Purpose: Image manipulation and processing.

Responsibilities:
- Image resizing.
- Image cropping.
- Transparency processing.
- Sprite sheet preparation.
- Image format conversion.
- Asset preprocessing.

Installation:

```bash
pip install Pillow
```

Documentation:
https://pillow.readthedocs.io/

### 7. Tiled Map Editor + PyTMX

Tool: Tiled Map Editor

Library: `pytmx`

Purpose: Create and load tile-based game maps.

Responsibilities:
- Tile-based map creation.
- Terrain placement.
- Enemy path definition.
- Buildable area definition.
- Map layers.
- Object placement.

Installation:

```bash
pip install pytmx
```

Tiled:
https://www.mapeditor.org/

PyTMX:
https://github.com/bitcraft/pytmx

Recommended usage:
- Create maps visually through Tiled.
- Define enemy routes through object layers.
- Define tower placement zones through tile properties.
- Load map information through PyTMX.

---

# 5. Audio

### 8. Pygame Mixer

Package: Included in Pygame CE.

Purpose: Handle game audio.

Responsibilities:
- Background music.
- Tower attack sounds.
- Enemy damage sounds.
- UI interaction sounds.
- Explosion effects.
- Audio volume settings.

Use local audio assets. Avoid streaming audio from online services.

---

# 6. Performance and Optimization

### 9. CProfile

Package: Python standard library.

Purpose: Identify performance bottlenecks.

Usage:

```bash
python -m cProfile -s cumulative main.py
```

Use it to identify:
- Expensive rendering operations.
- Inefficient entity updates.
- Repeated calculations.
- Excessive asset loading.
- Expensive collision checks.

### 10. PyInstaller

Package: `pyinstaller`

Purpose: Package the game as a standalone Windows executable.

Installation:

```bash
pip install pyinstaller
```

Basic build:

```bash
pyinstaller --noconfirm --windowed --onedir main.py
```

For a single executable:

```bash
pyinstaller --noconfirm --windowed --onefile main.py
```

Implementation requirements:
- Include all necessary game assets.
- Handle resource paths correctly.
- Test on a clean Windows environment.
- Verify that the packaged executable works offline.

---

# 7. Recommended Technology Stack

| Category | Technology | Required |
|---|---|---|
| Main engine | Pygame CE | Yes |
| UI framework | pygame_gui | Yes |
| Custom HUD | Pygame CE | Yes |
| Physics | Pymunk | Optional |
| Numerical operations | NumPy | Optional |
| Image processing | Pillow | Recommended |
| Map editor | Tiled | Recommended |
| Map loading | PyTMX | Optional |
| Audio | Pygame Mixer | Yes |
| Profiling | CProfile | Recommended |
| Packaging | PyInstaller | Yes |

## Initial installation

Install the main dependencies:

```bash
pip install pygame-ce pygame_gui Pillow
```

Optional dependencies:

```bash
pip install pymunk numpy pytmx
```

Packaging:

```bash
pip install pyinstaller
```

---

# 8. Recommended Project Architecture

```text
tower-defense/
│
├── main.py
├── config.py
│
├── engine/
│   ├── game.py
│   ├── game_loop.py
│   ├── renderer.py
│   ├── camera.py
│   ├── asset_manager.py
│   └── scene_manager.py
│
├── entities/
│   ├── base_entity.py
│   ├── tower.py
│   ├── enemy.py
│   ├── projectile.py
│   └── effects.py
│
├── systems/
│   ├── wave_manager.py
│   ├── tower_manager.py
│   ├── enemy_manager.py
│   ├── targeting_system.py
│   ├── pathfinding.py
│   ├── collision_system.py
│   └── economy_system.py
│
├── ui/
│   ├── main_menu.py
│   ├── game_hud.py
│   ├── tower_panel.py
│   ├── upgrade_panel.py
│   ├── pause_menu.py
│   └── settings_menu.py
│
├── maps/
│   ├── map_loader.py
│   └── map_data/
│
├── assets/
│   ├── sprites/
│   ├── tiles/
│   ├── effects/
│   ├── audio/
│   └── fonts/
│
├── utils/
│   ├── math_utils.py
│   ├── constants.py
│   └── resource_paths.py
│
└── requirements.txt
```

---

# 9. Tower Defense Gameplay Architecture

## Tower System

Responsibilities:
- Tower placement.
- Attack range.
- Target selection.
- Attack cooldown.
- Projectile creation.
- Tower upgrades.
- Tower selling.

## Enemy System

Responsibilities:
- Enemy spawning.
- Path following.
- Health management.
- Damage handling.
- Death and removal.
- Reaching the destination.

## Wave Management

Responsibilities:
- Wave progression.
- Enemy spawn intervals.
- Enemy composition.
- Difficulty scaling.
- Wave completion detection.

## Projectile System

Responsibilities:
- Projectile movement.
- Target tracking.
- Collision detection.
- Damage application.
- Impact effects.

## Economy System

Responsibilities:
- Player currency.
- Tower purchase costs.
- Upgrade costs.
- Selling refunds.
- Enemy kill rewards.

## Map System

Responsibilities:
- Tile rendering.
- Walkable paths.
- Buildable areas.
- Enemy route definitions.
- Map boundaries.

---

# 10. Rendering and Performance Guidelines

The coding AI must follow these guidelines:

1. Use a fixed logical resolution with scalable display output.
2. Maintain a consistent game loop.
3. Use delta time for movement and animations.
4. Avoid unnecessary rendering of invisible objects.
5. Cache images, fonts, and frequently rendered text.
6. Reuse loaded surfaces instead of repeatedly loading images.
7. Avoid excessive transparency layers and particle effects.
8. Use simple geometric collision checks whenever possible.
9. Separate game updates from rendering.
10. Avoid blocking operations inside the game loop.
11. Use object pooling for frequently created projectiles and particles when profiling shows allocation overhead.
12. Use spatial partitioning when entity counts justify it.

Suggested initial configuration:

```python
SCREEN_WIDTH = 1280
SCREEN_HEIGHT = 720

TARGET_FPS = 60

TILE_SIZE = 48

GAME_TITLE = "Tower Defense"

INITIAL_GOLD = 500
INITIAL_LIVES = 20
```

These values should remain configurable.

---

# 11. Offline-First Requirements

The entire game must operate locally.

Do not introduce:
- Online asset loading.
- Remote API dependencies.
- Cloud-based game services.
- Online authentication.
- Telemetry services.
- Network-based configuration.
- Remote database dependencies.

All game assets, settings, and save data should be stored locally.

Recommended save location:

```text
%LOCALAPPDATA%/TowerDefense/
├── saves/
├── settings/
└── logs/
```

Use JSON for simple settings and save metadata. Use SQLite only if the game eventually requires more structured persistent data.

---

# 12. Development Phases

Implement the project incrementally.

### Phase 1 — Foundation
- Initialize Pygame CE.
- Create the game window.
- Implement the game loop.
- Implement asset loading.
- Implement scene management.

### Phase 2 — Map
- Implement tile rendering.
- Load maps.
- Define enemy paths.
- Define buildable locations.

### Phase 3 — Gameplay
- Implement enemy movement.
- Implement tower placement.
- Implement targeting.
- Implement projectiles.
- Implement damage and health.

### Phase 4 — Game Progression
- Implement waves.
- Implement player currency.
- Implement upgrades.
- Implement victory and defeat states.

### Phase 5 — Interface
- Main menu.
- Game HUD.
- Tower selection.
- Upgrade panel.
- Pause menu.
- Settings.

### Phase 6 — Polish
- Sprite animations.
- Particle effects.
- Sound effects.
- Visual feedback.
- UI transitions.

### Phase 7 — Optimization and Distribution
- Profile performance.
- Optimize rendering.
- Test on low-end hardware.
- Package with PyInstaller.
- Test offline execution.

---

# 13. Instructions for the AI Coding Agent

When implementing this project:

- Follow modular architecture.
- Use strict type hints where practical.
- Avoid unnecessary abstractions.
- Do not put the entire game implementation in `main.py`.
- Keep rendering, gameplay logic, and UI responsibilities separate.
- Prefer composition over deeply nested inheritance.
- Avoid introducing additional dependencies without a clear reason.
- Keep all external assets locally available.
- Implement features incrementally and test after each phase.
- Do not implement 3D rendering.
- Prioritize stable performance on CPU-only and low-end desktop hardware.

**Primary objective:** Produce a visually polished, lightweight, maintainable 2D desktop game with responsive controls and smooth animations, without requiring high-end hardware or network access.
