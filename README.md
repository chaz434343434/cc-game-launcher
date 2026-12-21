# CC Game Launcher

One place for all the CC games. It finds the ones already on your PC, starts them, and downloads the rest
from GitHub.

**Get it:** download `CCGameLauncher.exe` from the [latest release](../../releases/latest) and run it.
It updates itself, and so does every game.

## How it finds your games

Every CC game's exe has a `CCGame` entry in its version info (where Windows keeps the file version).
The launcher reads that tag, so it finds a game even when the exe is renamed or moved.
It looks in the usual places first (its own `CC Games` folder in your user folder, Desktop, Downloads,
Documents), then through all your drives in the background, and remembers what it found for next time.
Nothing is run while looking, and nothing leaves your PC. Older copies made before the tag existed are
recognised by their file name.

## How games update

Each game checks its own GitHub releases when it starts and quietly downloads a newer version
(checked against its size and SHA-256). The new version is swapped in when the game closes, so it never
changes under you mid-game. Next time you play, it's the new one.

## For game makers: adding a game

1. Copy the files in `kit/` into the game: `cc_update.py`, `cc_tag.py`, `cc_promo.py`, `build.py`, `release.py`.
2. Write a `cc_version.py` (see one of the games: `GAME_ID`, `NAME`, `VERSION`, `REPO`, `EXE`, `ENTRY`,
   `DATA`, `EXCLUDE`, `SELFTEST`) and add an `icon.ico`.
3. In the game: call `cc_update.start()` once when it opens, and show `cc_update.poll()`'s message if it
   returns one. Put `cc_promo.Promo()` on the title screen (`handle` its events, `draw` it).
4. `py -3.9 release.py 1.0.0 "First release"` tests, builds, tags, commits, pushes and publishes.
5. Add the game to `games.json` here, with a 480x270 cover in `covers/<id>.png`, and push. Launchers
   already out there read the list from GitHub, so they see the new game without an update.

Run from source: `py -3.9 launcher.py`. Self-test (fake GitHub on localhost, no window):
`py -3.9 launcher.py --selftest out`. Release: `py -3.9 release.py 1.0.1 "What changed"`.
