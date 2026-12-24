# Z-Siege

Top-down 2D zombie survival for Windows, alone or in online co-op for up to four.

## Play

1. Open [the latest release](https://github.com/jexszcy/Z-Siege/releases/latest).
2. Download `Z-Siege-v<version>.zip` (not "Source code").
3. Right click the zip, choose **Extract All**.
4. Open the `Z-Siege` folder and run `Z-Siege.exe`.

Keep `Z-Siege.exe` next to its `_internal` folder: the pictures, sounds and libraries are in there.
Windows may warn about an unknown publisher, because the game is not code-signed: choose
**More info**, then **Run anyway**.

Co-op uses [ZeroTier](https://www.zerotier.com/); the game offers to install it the first time.

## Build from source

    python -m venv .venv
    .\.venv\Scripts\pip install -r requirements.txt
    .\.venv\Scripts\python.exe main.py        # play
    .\.venv\Scripts\python.exe test_game.py   # tests
    .\build.ps1                               # dist\Z-Siege\Z-Siege.exe
