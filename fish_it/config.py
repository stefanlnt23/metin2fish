from __future__ import annotations

import json
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any


if getattr(sys, "frozen", False):
    APP_DIR = Path(sys.executable).resolve().parent
else:
    APP_DIR = Path(__file__).resolve().parent.parent
SETTINGS_PATH = APP_DIR / "fish_it_settings.json"
CIRCLE_CONFIG_PATH = APP_DIR / "fish_it_circle.json"
LOG_PATH = APP_DIR / "fish_it.log"


@dataclass(slots=True)
class CircleConfig:
    center_x: int
    center_y: int
    radius: int
    monitor_index: int = 1

    @classmethod
    def load(cls, path: Path = CIRCLE_CONFIG_PATH) -> "CircleConfig":
        with path.open("r", encoding="utf-8") as handle:
            payload = json.load(handle)
        return cls(
            center_x=int(payload["center_x"]),
            center_y=int(payload["center_y"]),
            radius=int(payload["radius"]),
            monitor_index=int(payload.get("monitor_index", 1)),
        )

    def save(self, path: Path = CIRCLE_CONFIG_PATH) -> None:
        with path.open("w", encoding="utf-8") as handle:
            json.dump(asdict(self), handle, indent=2)


@dataclass(slots=True)
class AppSettings:
    mode: str = "value"
    crop_padding: int = 80
    threshold_blue: int = 95
    threshold_value: int = 170
    min_area: int = 20
    max_area: int = 1200
    blur_size: int = 5
    circle_mask_scale: float = 1.12
    inside_margin: int = 0
    search_max_jump: int = 100
    prediction_frames: int = 3
    velocity_multiplier: float = 1.5
    click_cooldown: float = 0.10
    require_consecutive_inside: int = 1
    click_offset_x: int = 0
    click_offset_y: int = 0
    armed_reentry_required: bool = True
    click_button: str = "left"
    recovery_enabled: bool = True
    recovery_trigger_misses: int = 5
    recovery_min_no_fish_seconds: float = 0.35
    recovery_delay_seconds: float = 2.0
    recovery_key_gap_seconds: float = 0.30
    recovery_cooldown_seconds: float = 4.0
    recovery_cycle: str = "1,2,3,4"
    inactive_detection_enabled: bool = True
    inactive_white_ratio_threshold: float = 0.90
    inactive_trigger_frames: int = 3
    inactive_trigger_seconds: float = 1.0
    inactive_min_no_fish_seconds: float = 1.25
    inactive_recovery_delay_seconds: float = 0.60
    recovery_round_start_timeout_seconds: float = 14.0
    loop_sleep_seconds: float = 0.008
    show_debug: bool = False
    window_name: str = "Fish-it Debug"
    log_every_n_frames: int = 25
    print_to_console: bool = True
    dry_run: bool = False

    @classmethod
    def load(cls, path: Path = SETTINGS_PATH) -> "AppSettings":
        settings = cls()
        if not path.exists():
            settings.save(path)
            return settings

        with path.open("r", encoding="utf-8") as handle:
            payload = json.load(handle)

        if not isinstance(payload, dict):
            raise ValueError(f"{path} must contain a JSON object")

        field_names = set(cls.__dataclass_fields__)
        filtered = {key: value for key, value in payload.items() if key in field_names}
        return cls(**filtered)

    def save(self, path: Path = SETTINGS_PATH) -> None:
        with path.open("w", encoding="utf-8") as handle:
            json.dump(asdict(self), handle, indent=2)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def normalized_blur_size(self) -> int:
        value = max(1, int(self.blur_size))
        if value % 2 == 0:
            value += 1
        return value

    def recovery_keys(self) -> list[str]:
        keys = [part.strip() for part in self.recovery_cycle.split(",") if part.strip()]
        valid = {"1", "2", "3", "4"}
        keys = [key for key in keys if key in valid]
        return keys or ["1", "2", "3", "4"]


SETTING_GROUPS: list[dict[str, Any]] = [
    {
        "section": "Detection",
        "items": [
            {"key": "mode", "label": "Mode", "field_type": "choice", "options": ["value", "blue"], "description": "Image channel used for fish detection."},
            {"key": "crop_padding", "label": "Crop Padding", "field_type": "int", "options": (0, 500), "description": "Extra pixels around the circle used for tracking."},
            {"key": "threshold_blue", "label": "Threshold Blue", "field_type": "int", "options": (0, 255), "description": "Threshold used when mode is blue."},
            {"key": "threshold_value", "label": "Threshold Value", "field_type": "int", "options": (0, 255), "description": "Threshold used when mode is value."},
            {"key": "min_area", "label": "Min Area", "field_type": "int", "options": (1, 10000), "description": "Smallest contour accepted as fish."},
            {"key": "max_area", "label": "Max Area", "field_type": "int", "options": (1, 100000), "description": "Largest contour accepted as fish."},
            {"key": "blur_size", "label": "Blur Size", "field_type": "int", "options": (1, 31), "description": "Gaussian blur kernel. Odd values work best."},
            {"key": "circle_mask_scale", "label": "Mask Scale", "field_type": "float", "options": (0.5, 3.0), "description": "Scales the detection mask around the circle."},
            {"key": "inside_margin", "label": "Inside Margin", "field_type": "int", "options": (0, 200), "description": "Shrinks the clickable inside zone."},
            {"key": "search_max_jump", "label": "Search Max Jump", "field_type": "int", "options": (1, 1000), "description": "Maximum pixel jump between tracked fish frames."},
            {"key": "prediction_frames", "label": "Prediction Frames", "field_type": "int", "options": (1, 20), "description": "History length used to predict motion."},
            {"key": "velocity_multiplier", "label": "Velocity Multiplier", "field_type": "float", "options": (0.0, 5.0), "description": "How far ahead to predict the fish position."},
        ],
    },
    {
        "section": "Clicking",
        "items": [
            {"key": "click_cooldown", "label": "Click Cooldown", "field_type": "float", "options": (0.0, 5.0), "description": "Minimum delay between queued clicks."},
            {"key": "require_consecutive_inside", "label": "Consecutive Inside", "field_type": "int", "options": (1, 20), "description": "Frames required inside the circle before click."},
            {"key": "click_offset_x", "label": "Click Offset X", "field_type": "int", "options": (-300, 300), "description": "Horizontal click offset from predicted center."},
            {"key": "click_offset_y", "label": "Click Offset Y", "field_type": "int", "options": (-300, 300), "description": "Vertical click offset from predicted center."},
            {"key": "armed_reentry_required", "label": "Require Re-entry", "field_type": "bool", "options": None, "description": "Require fish to leave and re-enter before another click."},
            {"key": "click_button", "label": "Click Button", "field_type": "choice", "options": ["left", "right", "middle"], "description": "Mouse button used for clicking."},
        ],
    },
    {
        "section": "Recovery",
        "items": [
            {"key": "recovery_enabled", "label": "Recovery Enabled", "field_type": "bool", "options": None, "description": "Enable smart key recovery when fish is missing repeatedly."},
            {"key": "recovery_trigger_misses", "label": "Trigger Misses", "field_type": "int", "options": (1, 100), "description": "Consecutive misses before recovery runs."},
            {"key": "recovery_min_no_fish_seconds", "label": "Min No-Fish Time", "field_type": "float", "options": (0.0, 10.0), "description": "Extra debounce so brief detection drops do not trigger recovery."},
            {"key": "recovery_delay_seconds", "label": "Delay Before Key", "field_type": "float", "options": (0.0, 20.0), "description": "Sleep before pressing 1/2/3/4."},
            {"key": "recovery_key_gap_seconds", "label": "Key Gap", "field_type": "float", "options": (0.01, 3.0), "description": "Delay between number key and Space."},
            {"key": "recovery_cooldown_seconds", "label": "Recovery Cooldown", "field_type": "float", "options": (0.0, 30.0), "description": "Minimum delay between recovery attempts."},
            {"key": "recovery_cycle", "label": "Recovery Cycle", "field_type": "str", "options": None, "description": "Comma-separated sequence, for example 1,2,3,4."},
            {"key": "inactive_detection_enabled", "label": "Inactive Detect", "field_type": "bool", "options": None, "description": "Detect the ended minigame by watching for an all-white circle mask."},
            {"key": "inactive_white_ratio_threshold", "label": "Inactive White Ratio", "field_type": "float", "options": (0.50, 1.00), "description": "If the binary circle is whiter than this, treat the minigame as inactive."},
            {"key": "inactive_trigger_frames", "label": "Inactive Frames", "field_type": "int", "options": (1, 60), "description": "Consecutive inactive frames required before recovery triggers."},
            {"key": "inactive_trigger_seconds", "label": "Inactive Seconds", "field_type": "float", "options": (0.1, 10.0), "description": "How long the circle must stay inactive before recovery can trigger."},
            {"key": "inactive_min_no_fish_seconds", "label": "Inactive No-Fish Wait", "field_type": "float", "options": (0.0, 10.0), "description": "Minimum time to wait after the fish disappears before inactive recovery can fire."},
            {"key": "inactive_recovery_delay_seconds", "label": "Inactive Delay", "field_type": "float", "options": (0.0, 5.0), "description": "Short delay before pressing the next number and Space after inactive detection."},
            {"key": "recovery_round_start_timeout_seconds", "label": "Round Start Timeout", "field_type": "float", "options": (1.0, 30.0), "description": "How long to wait after a recovery attempt before allowing another retry."},
        ],
    },
    {
        "section": "Runtime",
        "items": [
            {"key": "loop_sleep_seconds", "label": "Loop Sleep", "field_type": "float", "options": (0.0, 0.2), "description": "Small sleep each loop to reduce CPU spikes."},
            {"key": "show_debug", "label": "External Debug Window", "field_type": "bool", "options": None, "description": "Open a separate OpenCV preview window in addition to the in-app Live View tab."},
            {"key": "window_name", "label": "Window Name", "field_type": "str", "options": None, "description": "Title for the debug window."},
            {"key": "log_every_n_frames", "label": "Log Every N Frames", "field_type": "int", "options": (1, 5000), "description": "Write runtime info to the log every N frames."},
            {"key": "print_to_console", "label": "Print To Console", "field_type": "bool", "options": None, "description": "Also mirror logs into the terminal."},
            {"key": "dry_run", "label": "Dry Run", "field_type": "bool", "options": None, "description": "Detect and queue actions without sending real input."},
        ],
    },
]
