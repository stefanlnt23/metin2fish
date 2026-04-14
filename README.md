# Fish-it

Fresh rebuild of the fishing helper with a threaded design:

- one controller thread for screen capture and fish detection
- one dedicated input thread that serializes mouse clicks and keyboard recovery
- optional Tkinter GUI for settings and launch control
- smart recovery that can wait out the fish-disappear animation before pressing a number key followed by `Space`

## Files

- `run.py` starts the GUI
- `circle_setup.py` lets you draw and save the fishing circle
- `start_bot.py` runs the bot headless
- `fish_it_settings.json` stores settings
- `fish_it_circle.json` is created after saving the circle

## Install

```powershell
cd C:\Users\Sefan\Desktop\Fish-it
python -m pip install -r requirements.txt
```

## Use

1. Run `python circle_setup.py`
2. Save the fishing circle
3. Run `python run.py`
4. Tweak settings if needed, then press `Start Bot`

## Recovery Logic

By default the bot does this:

- if fish is not detected 5 cycles in a row
- wait 2.0 seconds
- if the circle stays mostly white for the configured inactive time, also wait for the post-fish animation window to finish
- press the current key in `1,2,3,4`
- press `Space`
- only advance to the next key after the round actually starts again

You can change these values in the GUI or directly in `fish_it_settings.json`.
