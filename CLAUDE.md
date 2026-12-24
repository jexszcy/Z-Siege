# Z-Siege

Top-down 2D zombie survival for Windows. Design: `SPEC.md`.

    .\.venv\Scripts\python.exe test_game.py     # tests
    .\build.ps1                                 # dist\Z-Siege\Z-Siege.exe

## Point of view (art)

The game is seen from **straight above**. Every creature (survivors, zombies, special zombies, bosses)
is drawn **standing upright** as a camera directly overhead would see it, facing right, like the
survivor sprites:

- the top of the head sits in the middle of the body, a shoulder and arm on each side of it
- arms reach forward; chest, hips and legs are hidden underneath the shoulders
- not longer (left to right) than it is wide (top to bottom)
- never legs trailing behind (it reads as crawling), never a face in profile or a side-view pose

Look at every new sheet against these points before using it. A survivor sheet makes a good camera
reference in Flow.

Walls and props are the exception: seen from above and tilted a little, so each shows its top and a
front face.

Animations are one picture each in `art/raw/anim/`, a 4x3 grid of 12 frames (the names are listed at
the top of `tools/build_art.py`). A missing one is made from the first paintings in `art/raw/`.
Give the generator no reference picture for a new character: it copies the character, not just the camera.

All art is generated: Gemini and ChatGPT by default, Google Flow only when asked for. Never draw or
composite new art in code; `tools/build_art.py` only cuts, sizes and animates the pictures in
`art/raw/`. Flow work goes only in the game's Flow project:
https://flow.google.com/project/96e81bb1-9cc8-4126-be72-5e4699878b02

## Performance and waiting

Optimization comes before new features: the target is 60 fps on a dual core with integrated graphics.
Measure before and after anything that runs every frame.

Anything that talks to the network goes through `systems.tasks.Task` (60 s limit) with a loader from
`ui/loader.py` and takes no input meanwhile. Nothing slow runs on the game's thread.

## Co-op

Every machine runs the same simulation and only key presses travel, so simulation code must be
deterministic: randomness only from `World.rng`, no wall clock, no iteration over sets of strings.
Player actions go through `World.act`. `test_coop_is_deterministic` guards this.

## Branches and releases

- `main`: releases only. Every push to `main` is a release with a new version. No work is committed
  on it directly.
- `staging`: finished features are merged here and conflicts fixed.
- `feature/<name>`: one per feature asked for, branched from `main`. Commit as often as needed.
  Keep it until its work has been pushed to `staging`. A feature that needs another one not yet in
  `main` is branched from that feature, and they are pushed in that order.

**Push a feature** (when the user asks):

1. `git switch staging` (pull first once there is a remote)
2. `git merge --squash feature/<name>`, fix conflicts, run the tests, commit: **one commit per feature**
3. `git push origin staging`
4. Only after that push succeeded, delete the branch: `git branch -D feature/<name>`, and
   `git push origin --delete feature/<name>` if it was on the remote. This deletion is pre-approved.

**Release** (when the user asks to take `staging` to `main`):

1. On `staging`, bump `VERSION` in `version.py` and add a `CHANGELOG.md` entry that summarises every
   change since the last release. Commit as `Release vX.Y.Z`.
2. `git switch main`, `git merge --no-ff staging -m "Release vX.Y.Z"`, `git push origin main`
3. `.\release.ps1` (tests, build, zip, GitHub release with the changelog entry)
4. `git switch staging`, `git merge --ff-only main`, `git push origin staging`

Versions are MAJOR.MINOR.PATCH: patch for fixes, minor for features, major when saves break. The
first release is v1.0.0. The bump happens once per release, not per feature or per commit.

**The old name:** the game was Guntroller. `release.ps1` also publishes each release to
`jexszcy/guntroller`, which v1.0.0 installs still ask. Do not delete that repository or that step.

**First time, when the GitHub repository exists:** set `REPO = "owner/name"` in `version.py` (on a
feature branch), add the remote, push `main` and `staging`. The repository's releases must be public,
or installed games cannot see updates.
