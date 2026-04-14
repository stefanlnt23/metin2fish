from __future__ import annotations

import subprocess
import sys
import tkinter as tk
from tkinter import messagebox, ttk

from PIL import Image, ImageTk

from .bot import FishBotController
from .config import APP_DIR, CIRCLE_CONFIG_PATH, SETTINGS_PATH, AppSettings, CircleConfig, SETTING_GROUPS


SURFACE = "#0d1624"
SURFACE_ALT = "#132033"
PANEL = "#182538"
CARD = "#1f2f47"
CARD_ALT = "#233653"
ACCENT = "#5bd1b3"
ACCENT_SOFT = "#8ce3cf"
TEXT = "#eff6ff"
TEXT_MUTED = "#9fb3cb"
BORDER = "#30445f"


SETTING_GUIDANCE: dict[str, dict[str, str]] = {
    "mode": {
        "benefit": "Chooses which image information the detector trusts most when separating the fish from the water.",
        "tuning": "Use `value` when brightness contrast works best. Try `blue` if the fish stands out more strongly in the blue channel.",
    },
    "crop_padding": {
        "benefit": "Keeps the fish visible a little outside the main circle so tracking does not drop too early.",
        "tuning": "Raise it if fish disappears near the edge. Lower it if background clutter starts entering the search area.",
    },
    "threshold_blue": {
        "benefit": "Controls how aggressively the blue-channel filter picks up darker fish pixels.",
        "tuning": "Lower it if the fish is missing. Raise it if the mask catches too much background noise.",
    },
    "threshold_value": {
        "benefit": "Controls how bright or dark a pixel must be before it becomes part of the fish mask in value mode.",
        "tuning": "Raise it if the fish is not showing. Lower it if the whole circle turns white too easily.",
    },
    "min_area": {
        "benefit": "Removes tiny blobs so the bot ignores dust, sparkles, and random visual noise.",
        "tuning": "Raise it if the bot tracks specks. Lower it if the fish vanishes completely.",
    },
    "max_area": {
        "benefit": "Rejects huge contours so the bot does not mistake the entire circle for a fish.",
        "tuning": "Lower it if giant false blobs appear. Raise it if legitimate fish shapes get rejected.",
    },
    "blur_size": {
        "benefit": "Smooths noisy pixels before thresholding, which can make the fish contour steadier.",
        "tuning": "Increase it when the mask flickers. Decrease it when too much detail gets washed away.",
    },
    "circle_mask_scale": {
        "benefit": "Expands or shrinks the area where the detector is allowed to look for the fish.",
        "tuning": "Increase it if the fish sits just outside the circle edge. Decrease it if outside objects are being detected.",
    },
    "inside_margin": {
        "benefit": "Shrinks the safe click zone so clicks happen more clearly inside the circle.",
        "tuning": "Raise it for safer, later clicks. Lower it for faster clicks near the edge.",
    },
    "search_max_jump": {
        "benefit": "Stops the tracker from teleporting to unrelated shapes between frames.",
        "tuning": "Raise it if fast fish movement breaks tracking. Lower it if tracking jumps to random blobs.",
    },
    "prediction_frames": {
        "benefit": "Uses recent movement history to predict where the fish will be next.",
        "tuning": "Keep this low for responsiveness. Raise it slightly only if motion is smooth and prediction feels unstable.",
    },
    "velocity_multiplier": {
        "benefit": "Projects the fish forward so clicks land where it is going, not where it used to be.",
        "tuning": "Raise it if clicks lag behind. Lower it if the prediction shoots ahead too far.",
    },
    "click_cooldown": {
        "benefit": "Prevents click spam when the fish stays in a valid position.",
        "tuning": "Lower it for faster reactions. Raise it if the bot double-clicks too much.",
    },
    "require_consecutive_inside": {
        "benefit": "Requires the fish to stay valid for multiple frames before clicking, improving confidence.",
        "tuning": "Increase it for safer clicks. Decrease it for maximum speed.",
    },
    "click_offset_x": {
        "benefit": "Offsets the click horizontally to compensate for capture or aim bias.",
        "tuning": "Use this only if the bot consistently lands too far left or right.",
    },
    "click_offset_y": {
        "benefit": "Offsets the click vertically to compensate for capture or aim bias.",
        "tuning": "Use this only if the bot consistently lands too high or low.",
    },
    "armed_reentry_required": {
        "benefit": "Makes the bot wait for the fish to leave and re-enter before clicking again, which reduces spam.",
        "tuning": "Leave it on for stability. Turn it off only if you need more aggressive behavior.",
    },
    "click_button": {
        "benefit": "Sets which mouse button is used for the final fish click.",
        "tuning": "Usually `left` is correct. Change it only if your game setup expects something else.",
    },
    "recovery_enabled": {
        "benefit": "Lets the bot restart the minigame automatically when fish is gone or the round ends.",
        "tuning": "Keep this on unless you are testing detection only.",
    },
    "recovery_trigger_misses": {
        "benefit": "Controls how many no-fish frames are tolerated before recovery logic starts considering a restart.",
        "tuning": "Raise it if restart is too eager. Lower it if the bot waits too long after the minigame ends.",
    },
    "recovery_min_no_fish_seconds": {
        "benefit": "Adds time-based debounce so short tracking drops do not immediately restart the round.",
        "tuning": "Raise it if recovery interrupts real tracking. Lower it if restart feels too slow.",
    },
    "recovery_delay_seconds": {
        "benefit": "Waits before pressing the next number key so the game has time to settle.",
        "tuning": "Lower it for faster restarts. Raise it if the game ignores the restart sequence when sent too quickly.",
    },
    "recovery_key_gap_seconds": {
        "benefit": "Adds spacing between the number key and `Space` so both register reliably.",
        "tuning": "Increase it if either the number key or `Space` seems to get missed.",
    },
    "recovery_cooldown_seconds": {
        "benefit": "Prevents recovery from being spammed too quickly back-to-back.",
        "tuning": "Raise it if restart attempts feel noisy. Lower it if the bot waits too long between attempts.",
    },
    "recovery_cycle": {
        "benefit": "Defines which number keys are rotated through when a new round is started.",
        "tuning": "Use `1,2,3,4` if each successful cast should move to the next slot. Use a single key like `1` only if all bait lives in one slot.",
    },
    "inactive_detection_enabled": {
        "benefit": "Uses the fully white circle as a direct clue that the minigame ended.",
        "tuning": "Leave this enabled if the white-circle state is reliable on your setup.",
    },
    "inactive_white_ratio_threshold": {
        "benefit": "Sets how white the mask must be before the bot treats the minigame as inactive.",
        "tuning": "Lower it if the mask is almost white but not perfect. Raise it if false inactive detection happens.",
    },
    "inactive_trigger_frames": {
        "benefit": "Requires the inactive white-circle signal to persist for multiple frames before acting on it.",
        "tuning": "Raise it if the inactive signal flickers. Lower it if you want faster restart after the round ends.",
    },
    "inactive_trigger_seconds": {
        "benefit": "Measures the white inactive state in real time so recovery can wait for a full second instead of a few frames.",
        "tuning": "Set this around `1.0` if the fish-disappear state needs to stay white for a full second before restart.",
    },
    "inactive_min_no_fish_seconds": {
        "benefit": "Waits out the fish-disappear animation before the bot is allowed to press the restart keys.",
        "tuning": "Raise it if the bot restarts while the game is still animating. Lower it only if restart feels obviously late.",
    },
    "inactive_recovery_delay_seconds": {
        "benefit": "Adds a tiny pause before restarting after an inactive circle is confirmed.",
        "tuning": "Raise it if the game needs an extra beat after the animation wait before accepting the number key.",
    },
    "recovery_round_start_timeout_seconds": {
        "benefit": "Controls how long the bot waits after a restart attempt before retrying the same bait slot.",
        "tuning": "Raise it if cast or bait animations are long. Lower it only if retries feel too delayed after a genuine failure.",
    },
    "loop_sleep_seconds": {
        "benefit": "Balances reaction speed against CPU usage.",
        "tuning": "Lower it for speed. Raise it if CPU use is too heavy.",
    },
    "show_debug": {
        "benefit": "Opens a separate OpenCV window in addition to the built-in Live View tab.",
        "tuning": "Leave this off unless you specifically want the external debug window.",
    },
    "window_name": {
        "benefit": "Sets the title of the optional external debug window.",
        "tuning": "Cosmetic only in most cases.",
    },
    "log_every_n_frames": {
        "benefit": "Controls how often runtime status is written to the log.",
        "tuning": "Lower it for more detail. Raise it for quieter logs.",
    },
    "print_to_console": {
        "benefit": "Mirrors logs to the terminal while the bot runs.",
        "tuning": "Turn it off if you want a quieter run and only need the log file later.",
    },
    "dry_run": {
        "benefit": "Lets you test vision and decisions without sending real clicks or key presses.",
        "tuning": "Use this while calibrating safely. Turn it off only for real automation.",
    },
}


class ScrollableFrame(ttk.Frame):
    def __init__(self, parent: tk.Widget, *, style: str = "App.TFrame"):
        super().__init__(parent, style=style)
        self.canvas = tk.Canvas(self, bg=SURFACE, highlightthickness=0, bd=0)
        self.scrollbar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.inner = ttk.Frame(self.canvas, style=style)
        self.canvas_window = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")

        self.canvas.configure(yscrollcommand=self.scrollbar.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        self.scrollbar.pack(side="right", fill="y")

        self.inner.bind("<Configure>", self._on_inner_configure)
        self.canvas.bind("<Configure>", self._on_canvas_configure)
        self.canvas.bind_all("<MouseWheel>", self._on_mouse_wheel, add="+")

    def _on_inner_configure(self, _event=None) -> None:
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))

    def _on_canvas_configure(self, event) -> None:
        self.canvas.itemconfigure(self.canvas_window, width=event.width)

    def _on_mouse_wheel(self, event) -> None:
        if not self.winfo_ismapped():
            return
        delta = -1 * int(event.delta / 120) if event.delta else 0
        if delta:
            self.canvas.yview_scroll(delta, "units")


class FishItGUI:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("Fish-it Control Center")
        self.root.geometry("1500x960")
        self.root.minsize(1280, 840)
        self.root.configure(bg=SURFACE)

        self.bot = FishBotController()
        self.widgets: dict[str, tuple[str, object, tk.Variable, tk.Widget, dict[str, object]]] = {}
        self.preview_photo: ImageTk.PhotoImage | None = None
        self.start_button: ttk.Button | None = None
        self.stop_button: ttk.Button | None = None

        self.status_var = tk.StringVar(value="Ready")
        self.session_var = tk.StringVar(value="Idle")
        self.circle_var = tk.StringVar(value="Circle: not configured")
        self.preview_hint_var = tk.StringVar(value="Start the bot to see the live detector panel here.")

        self.metric_labels: dict[str, tk.StringVar] = {
            "state": tk.StringVar(value="Idle"),
            "fps": tk.StringVar(value="0.0"),
            "clicks": tk.StringVar(value="0"),
            "recoveries": tk.StringVar(value="0"),
            "misses": tk.StringVar(value="0"),
            "inactive": tk.StringVar(value="0"),
            "white_ratio": tk.StringVar(value="0.00"),
            "fish": tk.StringVar(value="No"),
        }

        self._configure_styles()
        self._build_ui()
        self.load_values()
        self._refresh_circle_summary()
        self._poll_status()
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

    def _configure_styles(self) -> None:
        style = ttk.Style()
        style.theme_use("clam")

        style.configure(".", background=SURFACE, foreground=TEXT, fieldbackground=CARD, bordercolor=BORDER)
        style.configure("App.TFrame", background=SURFACE)
        style.configure("Panel.TFrame", background=PANEL)
        style.configure("Card.TFrame", background=CARD)
        style.configure("CardAlt.TFrame", background=CARD_ALT)
        style.configure("Header.TLabel", background=SURFACE, foreground=TEXT, font=("Segoe UI Semibold", 22))
        style.configure("Subheader.TLabel", background=SURFACE, foreground=TEXT_MUTED, font=("Segoe UI", 10))
        style.configure("Section.TLabel", background=PANEL, foreground=TEXT, font=("Segoe UI Semibold", 13))
        style.configure("Muted.TLabel", background=PANEL, foreground=TEXT_MUTED, font=("Segoe UI", 10))
        style.configure("CardTitle.TLabel", background=CARD, foreground=TEXT, font=("Segoe UI Semibold", 12))
        style.configure("CardKey.TLabel", background=CARD, foreground=TEXT_MUTED, font=("Segoe UI", 9))
        style.configure("CardBody.TLabel", background=CARD, foreground=TEXT_MUTED, font=("Segoe UI", 10), wraplength=430, justify="left")
        style.configure("CardBenefit.TLabel", background=CARD, foreground=ACCENT_SOFT, font=("Segoe UI Semibold", 10), wraplength=430, justify="left")
        style.configure("CardTune.TLabel", background=CARD, foreground="#d6e4ff", font=("Segoe UI", 10), wraplength=430, justify="left")
        style.configure("MetricLabel.TLabel", background=CARD_ALT, foreground=TEXT_MUTED, font=("Segoe UI", 10, "bold"))
        style.configure("MetricValue.TLabel", background=CARD_ALT, foreground=TEXT, font=("Segoe UI Semibold", 20))
        style.configure("Toolbar.TButton", padding=(14, 9), font=("Segoe UI Semibold", 10))
        style.configure("Accent.TButton", padding=(14, 9), background=ACCENT, foreground="#07231a", font=("Segoe UI Semibold", 10))
        style.map("Accent.TButton", background=[("active", ACCENT_SOFT)])
        style.configure("TabNotebook.TNotebook", background=SURFACE, borderwidth=0, tabmargins=(0, 8, 0, 0))
        style.configure("TabNotebook.TNotebook.Tab", background=PANEL, foreground=TEXT_MUTED, padding=(18, 12), font=("Segoe UI Semibold", 10))
        style.map("TabNotebook.TNotebook.Tab", background=[("selected", CARD)], foreground=[("selected", TEXT)])
        style.configure("Inline.TEntry", padding=8)
        style.configure("Inline.TCombobox", padding=6)
        style.configure("Toggle.TCheckbutton", background=CARD, foreground=TEXT)
        style.configure("InlineValue.TLabel", background=CARD, foreground=TEXT_MUTED, font=("Segoe UI", 9))

    def _build_ui(self) -> None:
        shell = ttk.Frame(self.root, style="App.TFrame", padding=18)
        shell.pack(fill="both", expand=True)

        self._build_header(shell)

        notebook = ttk.Notebook(shell, style="TabNotebook.TNotebook")
        notebook.pack(fill="both", expand=True, pady=(18, 0))
        self.notebook = notebook

        overview = ttk.Frame(notebook, style="App.TFrame", padding=6)
        live_view = ttk.Frame(notebook, style="App.TFrame", padding=6)
        notebook.add(overview, text="Overview")
        notebook.add(live_view, text="Live View")

        self._build_overview_tab(overview)
        self._build_live_view_tab(live_view)

        for group in SETTING_GROUPS:
            tab = ttk.Frame(notebook, style="App.TFrame", padding=6)
            notebook.add(tab, text=group["section"])
            self._build_settings_tab(tab, group)

        footer = ttk.Frame(shell, style="App.TFrame")
        footer.pack(fill="x", pady=(14, 0))
        ttk.Label(footer, textvariable=self.status_var, style="Subheader.TLabel").pack(side="left")
        ttk.Label(footer, textvariable=self.session_var, style="Subheader.TLabel").pack(side="right")

    def _build_header(self, parent: ttk.Frame) -> None:
        header = ttk.Frame(parent, style="App.TFrame")
        header.pack(fill="x")

        title_block = ttk.Frame(header, style="App.TFrame")
        title_block.pack(side="left", fill="x", expand=True)
        ttk.Label(title_block, text="Fish-it Control Center", style="Header.TLabel").pack(anchor="w")
        ttk.Label(
            title_block,
            text="Cleaner tabs, built-in live preview, and clearer tuning guidance for catching fish more reliably.",
            style="Subheader.TLabel",
        ).pack(anchor="w", pady=(4, 0))

        tools = ttk.Frame(header, style="App.TFrame")
        tools.pack(side="right")
        ttk.Button(tools, text="Load", style="Toolbar.TButton", command=self.load_values).pack(side="left", padx=4)
        ttk.Button(tools, text="Save", style="Toolbar.TButton", command=self.save_values).pack(side="left", padx=4)
        ttk.Button(tools, text="Defaults", style="Toolbar.TButton", command=self.restore_defaults).pack(side="left", padx=4)
        ttk.Button(tools, text="Circle Setup", style="Toolbar.TButton", command=self.open_circle_setup).pack(side="left", padx=4)
        self.start_button = ttk.Button(tools, text="Start Bot", style="Accent.TButton", command=self.start_bot)
        self.start_button.pack(side="left", padx=4)
        self.stop_button = ttk.Button(tools, text="Stop Bot", style="Toolbar.TButton", command=self.stop_bot)
        self.stop_button.pack(side="left", padx=4)
        self.stop_button.state(["disabled"])

    def _build_overview_tab(self, parent: ttk.Frame) -> None:
        parent.columnconfigure(0, weight=3)
        parent.columnconfigure(1, weight=2)
        parent.rowconfigure(1, weight=1)

        top_left = ttk.Frame(parent, style="Panel.TFrame", padding=18)
        top_left.grid(row=0, column=0, sticky="nsew", padx=(0, 12), pady=(0, 12))
        top_left.columnconfigure((0, 1, 2, 3), weight=1)

        metrics = [
            ("state", "Bot State"),
            ("fps", "Frames / Sec"),
            ("clicks", "Clicks"),
            ("recoveries", "Recoveries"),
            ("misses", "Misses"),
            ("inactive", "Inactive Frames"),
            ("white_ratio", "White Ratio"),
            ("fish", "Fish Visible"),
        ]
        for index, (key, label) in enumerate(metrics):
            row = index // 4
            column = index % 4
            self._make_metric_card(top_left, row, column, label, self.metric_labels[key])

        top_right = ttk.Frame(parent, style="Panel.TFrame", padding=18)
        top_right.grid(row=0, column=1, sticky="nsew", pady=(0, 12))
        ttk.Label(top_right, text="Session Summary", style="Section.TLabel").pack(anchor="w")
        ttk.Label(
            top_right,
            text=(
                "White Ratio and Inactive Frames help you tell when the minigame has ended. "
                "If those rise together, recovery should restart the round."
            ),
            style="Muted.TLabel",
            wraplength=430,
            justify="left",
        ).pack(anchor="w", pady=(10, 10))
        ttk.Label(top_right, textvariable=self.circle_var, style="Muted.TLabel", wraplength=430, justify="left").pack(anchor="w")
        ttk.Label(top_right, text=f"Project folder\n{APP_DIR}", style="Muted.TLabel", justify="left").pack(anchor="w", pady=(10, 0))

        bottom_left = ttk.Frame(parent, style="Panel.TFrame", padding=18)
        bottom_left.grid(row=1, column=0, sticky="nsew", padx=(0, 12))
        ttk.Label(bottom_left, text="How To Tune", style="Section.TLabel").pack(anchor="w")
        ttk.Label(
            bottom_left,
            text=(
                "1. If fish is not detected reliably, start in Detection.\n\n"
                "2. If fish is detected but clicks feel mistimed, use Clicking.\n\n"
                "3. If the minigame ends and does not restart properly, tune Recovery.\n\n"
                "4. Watch the Live View tab while changing values so you can see how the detector responds."
            ),
            style="Muted.TLabel",
            wraplength=720,
            justify="left",
        ).pack(anchor="w", pady=(10, 0))

        bottom_right = ttk.Frame(parent, style="Panel.TFrame", padding=18)
        bottom_right.grid(row=1, column=1, sticky="nsew")
        ttk.Label(bottom_right, text="Quick Actions", style="Section.TLabel").pack(anchor="w")
        ttk.Button(bottom_right, text="Open Circle Setup", style="Toolbar.TButton", command=self.open_circle_setup).pack(anchor="w", pady=(12, 6))
        ttk.Button(bottom_right, text="Save Current Settings", style="Toolbar.TButton", command=self.save_values).pack(anchor="w", pady=6)
        ttk.Button(bottom_right, text="Restore Defaults", style="Toolbar.TButton", command=self.restore_defaults).pack(anchor="w", pady=6)

    def _build_live_view_tab(self, parent: ttk.Frame) -> None:
        parent.columnconfigure(0, weight=3)
        parent.columnconfigure(1, weight=1)
        parent.rowconfigure(0, weight=1)

        preview_panel = ttk.Frame(parent, style="Panel.TFrame", padding=18)
        preview_panel.grid(row=0, column=0, sticky="nsew", padx=(0, 12))
        preview_panel.rowconfigure(1, weight=1)
        preview_panel.columnconfigure(0, weight=1)
        ttk.Label(preview_panel, text="Live Detector View", style="Section.TLabel").grid(row=0, column=0, sticky="w")

        self.preview_container = tk.Label(
            preview_panel,
            bg="#09111a",
            fg=TEXT_MUTED,
            textvariable=self.preview_hint_var,
            font=("Segoe UI", 11),
            bd=0,
            relief="flat",
        )
        self.preview_container.grid(row=1, column=0, sticky="nsew", pady=(12, 0))

        info_panel = ttk.Frame(parent, style="Panel.TFrame", padding=18)
        info_panel.grid(row=0, column=1, sticky="nsew")
        ttk.Label(info_panel, text="How To Read This View", style="Section.TLabel").pack(anchor="w")
        ttk.Label(
            info_panel,
            text=(
                "Left image: the cropped fishing area with the green circle and predicted fish point.\n\n"
                "Middle image: the processed image channel used for detection.\n\n"
                "Right image: the binary mask. If it turns mostly white, the bot may treat the minigame as inactive and restart it."
            ),
            style="Muted.TLabel",
            wraplength=320,
            justify="left",
        ).pack(anchor="w", pady=(10, 12))

        ttk.Label(info_panel, text="Live Status", style="Section.TLabel").pack(anchor="w", pady=(12, 0))
        ttk.Label(info_panel, textvariable=self.status_var, style="Muted.TLabel", wraplength=320, justify="left").pack(anchor="w", pady=(8, 0))
        ttk.Label(info_panel, textvariable=self.session_var, style="Muted.TLabel", wraplength=320, justify="left").pack(anchor="w", pady=(8, 0))

    def _make_metric_card(self, parent: ttk.Frame, row: int, column: int, label: str, variable: tk.StringVar) -> None:
        card = ttk.Frame(parent, style="CardAlt.TFrame", padding=14)
        card.grid(row=row, column=column, sticky="nsew", padx=6, pady=6)
        parent.rowconfigure(row, weight=1)
        parent.columnconfigure(column, weight=1)
        ttk.Label(card, text=label, style="MetricLabel.TLabel").pack(anchor="w")
        ttk.Label(card, textvariable=variable, style="MetricValue.TLabel").pack(anchor="w", pady=(8, 0))

    def _build_settings_tab(self, parent: ttk.Frame, group: dict[str, object]) -> None:
        scroller = ScrollableFrame(parent, style="App.TFrame")
        scroller.pack(fill="both", expand=True)

        container = scroller.inner
        container.columnconfigure(0, weight=1)

        intro = ttk.Frame(container, style="Panel.TFrame", padding=18)
        intro.grid(row=0, column=0, sticky="ew", padx=6, pady=(6, 12))
        ttk.Label(intro, text=str(group["section"]), style="Section.TLabel").pack(anchor="w")
        ttk.Label(
            intro,
            text=self._section_intro_text(str(group["section"])),
            style="Muted.TLabel",
            wraplength=1120,
            justify="left",
        ).pack(anchor="w", pady=(8, 0))

        grid = ttk.Frame(container, style="App.TFrame")
        grid.grid(row=1, column=0, sticky="nsew", padx=6, pady=(0, 12))
        grid.columnconfigure(0, weight=1, uniform="settings")
        grid.columnconfigure(1, weight=1, uniform="settings")

        for index, item in enumerate(group["items"]):
            row = index // 2
            column = index % 2
            self._make_setting_card(grid, row, column, item)

    def _section_intro_text(self, section: str) -> str:
        texts = {
            "Detection": "These settings control how the bot visually finds the fish. If it cannot see the fish reliably, start here.",
            "Clicking": "These settings control when the detected fish turns into a real click. Use them to trade speed for safety.",
            "Recovery": "These settings control how the bot restarts the minigame when fish is gone or the mask turns fully white.",
            "Runtime": "These settings control preview behavior, logs, and resource usage rather than fish logic itself.",
        }
        return texts.get(section, "Adjust these settings to shape how the bot behaves.")

    def _make_setting_card(self, parent: ttk.Frame, row: int, column: int, item: dict[str, object]) -> None:
        card = ttk.Frame(parent, style="Card.TFrame", padding=16)
        card.grid(row=row, column=column, sticky="nsew", padx=8, pady=8)
        parent.rowconfigure(row, weight=1)

        key = str(item["key"])
        guidance = SETTING_GUIDANCE.get(
            key,
            {
                "benefit": "This setting changes how the bot sees, clicks, or recovers during fishing.",
                "tuning": "Adjust it gradually while watching the Live View tab so you can see the effect clearly.",
            },
        )

        ttk.Label(card, text=str(item["label"]), style="CardTitle.TLabel").pack(anchor="w")
        ttk.Label(card, text=key, style="CardKey.TLabel").pack(anchor="w", pady=(2, 8))
        ttk.Label(card, text=str(item["description"]), style="CardBody.TLabel").pack(anchor="w")
        ttk.Label(card, text=f"How it helps: {guidance['benefit']}", style="CardBenefit.TLabel").pack(anchor="w", pady=(10, 0))
        ttk.Label(card, text=f"Tuning tip: {guidance['tuning']}", style="CardTune.TLabel").pack(anchor="w", pady=(8, 12))

        controls = ttk.Frame(card, style="Card.TFrame")
        controls.pack(fill="x")
        controls.columnconfigure(0, weight=0)
        controls.columnconfigure(1, weight=1)
        controls.columnconfigure(2, weight=0)

        variable, widget = self._make_widget(controls, str(item["field_type"]), item["options"])
        ttk.Label(controls, text="Value", style="InlineValue.TLabel").grid(row=0, column=0, sticky="w", padx=(0, 8))
        widget.grid(row=0, column=1, sticky="ew")
        ttk.Label(controls, text=self._build_meta_text(str(item["field_type"]), item["options"]), style="InlineValue.TLabel").grid(
            row=0,
            column=2,
            sticky="e",
            padx=(12, 0),
        )

        self.widgets[key] = (str(item["field_type"]), item["options"], variable, widget, item)

    def _make_widget(self, parent: ttk.Frame, field_type: str, options: object) -> tuple[tk.Variable, tk.Widget]:
        if field_type == "bool":
            variable = tk.BooleanVar(value=False)
            widget = ttk.Checkbutton(parent, variable=variable, style="Toggle.TCheckbutton")
            return variable, widget
        if field_type == "choice":
            variable = tk.StringVar()
            widget = ttk.Combobox(parent, textvariable=variable, values=list(options), state="readonly", width=22, style="Inline.TCombobox")
            return variable, widget
        variable = tk.StringVar()
        widget = ttk.Entry(parent, textvariable=variable, width=24, style="Inline.TEntry")
        return variable, widget

    def _build_meta_text(self, field_type: str, options: object) -> str:
        if field_type == "choice":
            return f"Choices: {', '.join(options)}"
        if field_type in {"int", "float"} and options is not None:
            return f"Range: {options[0]} to {options[1]}"
        if field_type == "bool":
            return "On / Off"
        return "Text"

    def load_values(self) -> None:
        settings = AppSettings.load()
        for key, value in settings.to_dict().items():
            _, _, variable, _, _ = self.widgets[key]
            if isinstance(variable, tk.BooleanVar):
                variable.set(bool(value))
            else:
                variable.set(str(value))
        self.status_var.set(f"Loaded settings from {SETTINGS_PATH}")

    def restore_defaults(self) -> None:
        settings = AppSettings()
        for key, value in settings.to_dict().items():
            _, _, variable, _, _ = self.widgets[key]
            if isinstance(variable, tk.BooleanVar):
                variable.set(bool(value))
            else:
                variable.set(str(value))
        self.status_var.set("Restored in-memory defaults")

    def save_values(self, show_dialog: bool = True) -> AppSettings | None:
        try:
            settings = self._collect_settings()
        except ValueError as exc:
            messagebox.showerror("Validation error", str(exc))
            self.status_var.set(str(exc))
            return None

        settings.save()
        self.status_var.set(f"Saved settings to {SETTINGS_PATH}")
        if show_dialog:
            messagebox.showinfo("Saved", f"Settings saved to\n{SETTINGS_PATH}")
        return settings

    def open_circle_setup(self) -> None:
        if getattr(sys, "frozen", False):
            subprocess.Popen([sys.executable, "--circle-setup"], cwd=str(APP_DIR))
        else:
            subprocess.Popen([sys.executable, str(APP_DIR / "circle_setup.py")], cwd=str(APP_DIR))
        self.status_var.set("Opened circle setup")

    def start_bot(self) -> None:
        if self.bot.is_running():
            self.status_var.set("Bot is already running")
            return
        if not CIRCLE_CONFIG_PATH.exists():
            messagebox.showwarning("Missing circle", "Run Circle Setup first and save your fishing circle.")
            return

        settings = self.save_values(show_dialog=False)
        if settings is None:
            return

        try:
            self.bot.start(settings)
            self.notebook.select(1)
            self.status_var.set("Bot started")
        except Exception as exc:
            messagebox.showerror("Start failed", str(exc))
            self.status_var.set(str(exc))

    def stop_bot(self) -> None:
        if self.bot.is_running():
            self.bot.stop()
        self.status_var.set("Bot stopped")

    def _refresh_circle_summary(self) -> None:
        if not CIRCLE_CONFIG_PATH.exists():
            self.circle_var.set("Circle: not configured yet")
            return

        try:
            circle = CircleConfig.load()
            self.circle_var.set(
                f"Circle: center=({circle.center_x}, {circle.center_y}) radius={circle.radius} monitor={circle.monitor_index}"
            )
        except Exception as exc:
            self.circle_var.set(f"Circle: failed to load ({exc})")

    def _update_preview(self) -> None:
        frame = self.bot.get_preview_frame()
        if frame is None:
            if not self.bot.is_running():
                self.preview_hint_var.set("Start the bot to see the live detector panel here.")
            self.preview_container.configure(image="", textvariable=self.preview_hint_var)
            return

        width = max(500, self.preview_container.winfo_width())
        height = max(300, self.preview_container.winfo_height())
        image = Image.fromarray(frame)
        image.thumbnail((width - 12, height - 12), Image.Resampling.LANCZOS)
        self.preview_photo = ImageTk.PhotoImage(image)
        self.preview_container.configure(image=self.preview_photo, text="")

    def _poll_status(self) -> None:
        snapshot = self.bot.get_snapshot()

        if self.start_button is not None and self.stop_button is not None:
            if snapshot.running:
                self.start_button.state(["disabled"])
                self.stop_button.state(["!disabled"])
            else:
                self.start_button.state(["!disabled"])
                self.stop_button.state(["disabled"])

        self.metric_labels["state"].set("Running" if snapshot.running else "Idle")
        self.metric_labels["fps"].set(f"{snapshot.fps:.1f}")
        self.metric_labels["clicks"].set(str(snapshot.click_count))
        self.metric_labels["recoveries"].set(str(snapshot.recovery_count))
        self.metric_labels["misses"].set(str(snapshot.misses_in_row))
        self.metric_labels["inactive"].set(str(snapshot.inactive_frames))
        self.metric_labels["white_ratio"].set(f"{snapshot.white_ratio:.2f}")
        self.metric_labels["fish"].set("Yes" if snapshot.fish_found else "No")

        self.session_var.set(
            f"Frames: {snapshot.frame_count} | FPS: {snapshot.fps:.1f} | "
            f"Clicks: {snapshot.click_count} | Recoveries: {snapshot.recovery_count} | "
            f"Misses: {snapshot.misses_in_row}"
        )

        if snapshot.last_error:
            self.status_var.set(f"Error: {snapshot.last_error}")
        elif snapshot.running:
            self.status_var.set(snapshot.last_reason)

        self._refresh_circle_summary()
        self._update_preview()
        self.root.after(120, self._poll_status)

    def _collect_settings(self) -> AppSettings:
        payload: dict[str, object] = {}
        for key, (field_type, options, variable, _, _) in self.widgets.items():
            if field_type == "bool":
                payload[key] = bool(variable.get())
                continue

            raw = str(variable.get()).strip()
            if field_type == "choice":
                allowed = list(options)
                if raw not in allowed:
                    raise ValueError(f"{key} must be one of {allowed}")
                payload[key] = raw
                continue

            if field_type == "str":
                payload[key] = raw
                continue

            if field_type == "int":
                try:
                    value = int(raw)
                except Exception as exc:
                    raise ValueError(f"{key} must be an integer") from exc
                minimum, maximum = options
                if not (minimum <= value <= maximum):
                    raise ValueError(f"{key} must be between {minimum} and {maximum}")
                if key == "blur_size" and value % 2 == 0:
                    raise ValueError("blur_size must be odd")
                payload[key] = value
                continue

            if field_type == "float":
                try:
                    value = float(raw)
                except Exception as exc:
                    raise ValueError(f"{key} must be a number") from exc
                minimum, maximum = options
                if not (minimum <= value <= maximum):
                    raise ValueError(f"{key} must be between {minimum} and {maximum}")
                payload[key] = value
                continue

        return AppSettings(**payload)

    def _on_close(self) -> None:
        if self.bot.is_running():
            self.bot.stop()
        self.root.destroy()


def run_gui() -> None:
    root = tk.Tk()
    FishItGUI(root)
    root.mainloop()
