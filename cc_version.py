"""Everything the build and the updater need to know about the launcher."""
GAME_ID = "cc-game-launcher"
NAME = "CC Game Launcher"
VERSION = "1.0.2"
REPO = "chaz434343434/cc-game-launcher"
EXE = "CCGameLauncher.exe"
ENTRY = "launcher.py"
DATA = ["covers", "games.json"]
EXCLUDE = ["numpy", "PIL", "tkinter", "matplotlib", "scipy", "PyInstaller"]
SELFTEST = ["--selftest", "{out}"]
