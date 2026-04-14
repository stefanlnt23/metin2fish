import sys

from fish_it.circle_setup_ui import run_circle_setup
from fish_it.gui import run_gui


if __name__ == "__main__":
    if "--circle-setup" in sys.argv:
        run_circle_setup()
    else:
        run_gui()
