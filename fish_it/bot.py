from __future__ import annotations

import threading
import time
from collections import deque
from dataclasses import dataclass, replace
from pathlib import Path

import cv2
import mss
import numpy as np

from .config import APP_DIR, CIRCLE_CONFIG_PATH, LOG_PATH, SETTINGS_PATH, AppSettings, CircleConfig
from .detector import FishDetection, FishDetector, FrameAnalysis
from .input_controller import InputWorker
from .logging_utils import build_logger


@dataclass(slots=True)
class BotSnapshot:
    running: bool = False
    frame_count: int = 0
    click_count: int = 0
    recovery_count: int = 0
    misses_in_row: int = 0
    inactive_frames: int = 0
    fish_found: bool = False
    fps: float = 0.0
    white_ratio: float = 0.0
    last_reason: str = "Idle"
    last_error: str = ""


class FishBotController:
    def __init__(self, settings_path: Path = SETTINGS_PATH, circle_path: Path = CIRCLE_CONFIG_PATH):
        self.settings_path = settings_path
        self.circle_path = circle_path
        self._thread: threading.Thread | None = None
        self._stop_event = threading.Event()
        self._snapshot_lock = threading.Lock()
        self._preview_lock = threading.Lock()
        self._snapshot = BotSnapshot()
        self._preview_rgb: np.ndarray | None = None
        self.logger = build_logger(LOG_PATH, print_to_console=True)
        self.input_worker: InputWorker | None = None

    def is_running(self) -> bool:
        return bool(self._thread and self._thread.is_alive())

    def get_snapshot(self) -> BotSnapshot:
        with self._snapshot_lock:
            return replace(self._snapshot)

    def get_preview_frame(self) -> np.ndarray | None:
        with self._preview_lock:
            if self._preview_rgb is None:
                return None
            return self._preview_rgb.copy()

    def start(self, settings: AppSettings | None = None) -> None:
        if self.is_running():
            raise RuntimeError("Bot is already running")

        active_settings = settings or AppSettings.load(self.settings_path)
        circle = CircleConfig.load(self.circle_path)

        self.logger = build_logger(LOG_PATH, print_to_console=active_settings.print_to_console)
        self.logger.info("=== Fish-it bot starting ===")
        self.logger.info("Project directory: %s", APP_DIR)
        self.logger.info("Settings file: %s", self.settings_path)
        self.logger.info("Circle file: %s", self.circle_path)
        self.logger.info("Active settings: %s", active_settings.to_dict())
        self.logger.info("Active circle: %s", circle)

        self._stop_event.clear()
        self._set_snapshot(BotSnapshot(running=True, last_reason="Starting"))
        self._thread = threading.Thread(
            target=self._run,
            name="FishItController",
            args=(active_settings, circle),
            daemon=True,
        )
        self._thread.start()

    def stop(self, timeout: float = 5.0) -> None:
        self._stop_event.set()
        if self.input_worker is not None:
            self.input_worker.stop()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=timeout)
        snapshot = self.get_snapshot()
        self._set_snapshot(replace(snapshot, running=False, last_reason="Stopped"))
        self.logger.info("Fish-it bot stopped")

    def _set_snapshot(self, snapshot: BotSnapshot) -> None:
        with self._snapshot_lock:
            self._snapshot = snapshot

    def _update_snapshot(self, **changes: object) -> None:
        with self._snapshot_lock:
            current = self._snapshot
            for key, value in changes.items():
                setattr(current, key, value)

    def _set_preview_frame(self, frame_rgb: np.ndarray) -> None:
        with self._preview_lock:
            self._preview_rgb = frame_rgb.copy()

    def _run(self, settings: AppSettings, circle: CircleConfig) -> None:
        detector = FishDetector(settings)
        self.input_worker = InputWorker(logger=self.logger, dry_run=settings.dry_run)
        self.input_worker.start()
        preview_every_n_frames = 3
        preview_max_width = 960

        previous_center: tuple[int, int] | None = None
        last_click_time = 0.0
        last_recovery_time = 0.0
        inside_frames = 0
        armed = True
        click_count = 0
        recovery_count = 0
        misses_in_row = 0
        next_recovery_index = 0
        recovery_key_advance_pending = False
        last_fish_seen_time = time.perf_counter()
        pending_recovery_key: str | None = None
        pending_recovery_reason: str = ""
        pending_recovery_due_at = 0.0
        inactive_frames = 0
        inactive_since: float | None = None
        waiting_for_round_start = False
        waiting_for_round_start_until = 0.0
        active_frames_after_recovery = 0
        history: deque[tuple[int, int]] = deque(maxlen=max(2, settings.prediction_frames + 1))
        frame_timestamps: deque[float] = deque(maxlen=60)
        frame_count = 0
        recovery_keys = settings.recovery_keys()

        try:
            with mss.mss() as sct:
                if circle.monitor_index >= len(sct.monitors):
                    raise ValueError(f"Invalid monitor index: {circle.monitor_index}")

                monitor = sct.monitors[circle.monitor_index]
                self.logger.info("Using monitor: %s", monitor)

                if settings.show_debug:
                    cv2.namedWindow(settings.window_name, cv2.WINDOW_NORMAL)

                while not self._stop_event.is_set():
                    now = time.perf_counter()
                    frame_count += 1
                    frame_timestamps.append(now)

                    shot = np.array(sct.grab(monitor))
                    frame = cv2.cvtColor(shot, cv2.COLOR_BGRA2BGR)
                    cropped, local_circle, offset = detector.crop_region(frame, circle)
                    fish, binary, channel, analysis = detector.find_fish(cropped, local_circle, previous_center)

                    debug_frame = cropped.copy()
                    cv2.circle(
                        debug_frame,
                        (local_circle.center_x, local_circle.center_y),
                        local_circle.radius,
                        (0, 255, 0),
                        2,
                    )

                    fish_found = fish is not None
                    current_inside = False
                    reason = "Idle"

                    if fish is not None:
                        misses_in_row = 0
                        last_fish_seen_time = now
                        previous_center = fish.center
                        history.append(fish.center)
                        if waiting_for_round_start and recovery_key_advance_pending:
                            confirmed_key = recovery_keys[next_recovery_index]
                            next_recovery_index = (next_recovery_index + 1) % len(recovery_keys)
                            recovery_key_advance_pending = False
                            self.logger.info(
                                "Recovery with key %s confirmed by fish detection; advancing to %s for the next round",
                                confirmed_key,
                                recovery_keys[next_recovery_index],
                            )
                        waiting_for_round_start = False
                        waiting_for_round_start_until = 0.0
                        active_frames_after_recovery = 0

                        if pending_recovery_key is not None:
                            self.logger.info("Recovery canceled because fish was detected again")
                            pending_recovery_key = None
                            pending_recovery_reason = ""
                            pending_recovery_due_at = 0.0
                        inactive_frames = 0
                        inactive_since = None

                        predicted_x, predicted_y = self._predict_position(settings, history, fish)
                        current_inside = detector.is_inside_circle((predicted_x, predicted_y), local_circle)
                        self._draw_detection(debug_frame, fish, predicted_x, predicted_y)

                        if current_inside:
                            inside_frames += 1
                        else:
                            inside_frames = 0
                            if settings.armed_reentry_required:
                                armed = True

                        in_click_cooldown = (now - last_click_time) < settings.click_cooldown
                        input_busy = bool(self.input_worker and self.input_worker.is_busy())

                        if input_busy:
                            reason = "Input worker busy"
                        elif not current_inside:
                            reason = "Fish outside circle"
                        elif settings.armed_reentry_required and not armed:
                            reason = "Waiting for fish re-entry"
                        elif inside_frames < settings.require_consecutive_inside:
                            reason = f"Inside frames {inside_frames}/{settings.require_consecutive_inside}"
                        elif in_click_cooldown:
                            reason = f"Click cooldown {now - last_click_time:.2f}s"
                        else:
                            screen_x = int(offset["x"] + predicted_x + monitor["left"] + settings.click_offset_x)
                            screen_y = int(offset["y"] + predicted_y + monitor["top"] + settings.click_offset_y)
                            self.input_worker.enqueue_click(screen_x, screen_y, settings.click_button)
                            last_click_time = now
                            click_count += 1
                            inside_frames = 0
                            if settings.armed_reentry_required:
                                armed = False
                            reason = f"Click queued #{click_count}"
                    else:
                        previous_center = None
                        history.clear()
                        inside_frames = 0
                        if settings.armed_reentry_required:
                            armed = True

                        misses_in_row += 1
                        no_fish_duration = now - last_fish_seen_time
                        minigame_inactive = (
                            settings.inactive_detection_enabled
                            and analysis.white_ratio >= settings.inactive_white_ratio_threshold
                        )

                        if minigame_inactive:
                            if inactive_since is None:
                                inactive_since = now
                            inactive_frames += 1
                            active_frames_after_recovery = 0
                        else:
                            inactive_frames = 0
                            inactive_since = None
                            if waiting_for_round_start:
                                active_frames_after_recovery += 1

                        inactive_duration = (now - inactive_since) if inactive_since is not None else 0.0

                        if waiting_for_round_start:
                            if active_frames_after_recovery >= 3:
                                if recovery_key_advance_pending:
                                    confirmed_key = recovery_keys[next_recovery_index]
                                    next_recovery_index = (next_recovery_index + 1) % len(recovery_keys)
                                    recovery_key_advance_pending = False
                                    self.logger.info(
                                        "Recovery with key %s confirmed by minigame activity; advancing to %s for the next round",
                                        confirmed_key,
                                        recovery_keys[next_recovery_index],
                                    )
                                waiting_for_round_start = False
                                waiting_for_round_start_until = 0.0
                                active_frames_after_recovery = 0
                                self.logger.info("Recovery lock cleared after minigame state changed")
                            elif now >= waiting_for_round_start_until:
                                waiting_for_round_start = False
                                waiting_for_round_start_until = 0.0
                                active_frames_after_recovery = 0
                                self.logger.info(
                                    "Recovery lock timed out after %.1fs; allowing another attempt with %s",
                                    settings.recovery_round_start_timeout_seconds,
                                    recovery_keys[next_recovery_index],
                                )

                        can_recover = (
                            settings.recovery_enabled
                            and not waiting_for_round_start
                            and (now - last_recovery_time) >= settings.recovery_cooldown_seconds
                            and misses_in_row >= settings.recovery_trigger_misses
                            and no_fish_duration >= settings.recovery_min_no_fish_seconds
                            and pending_recovery_key is None
                        )

                        can_recover_from_inactive = (
                            settings.recovery_enabled
                            and settings.inactive_detection_enabled
                            and not waiting_for_round_start
                            and (now - last_recovery_time) >= settings.recovery_cooldown_seconds
                            and inactive_frames >= settings.inactive_trigger_frames
                            and inactive_duration >= settings.inactive_trigger_seconds
                            and no_fish_duration >= settings.inactive_min_no_fish_seconds
                            and pending_recovery_key is None
                        )

                        if can_recover_from_inactive:
                            pending_recovery_key = recovery_keys[next_recovery_index]
                            pending_recovery_reason = "inactive_minigame"
                            pending_recovery_due_at = now + settings.inactive_recovery_delay_seconds
                            reason = (
                                f"Inactive minigame {inactive_duration:.1f}s: white {analysis.white_ratio:.2f}, "
                                f"queue {pending_recovery_key} in {settings.inactive_recovery_delay_seconds:.2f}s"
                            )
                        elif can_recover:
                            pending_recovery_key = recovery_keys[next_recovery_index]
                            pending_recovery_reason = "missed_fish"
                            pending_recovery_due_at = now + settings.recovery_delay_seconds
                            reason = f"Recovery armed: {pending_recovery_key} in {settings.recovery_delay_seconds:.1f}s"
                        else:
                            if pending_recovery_key is not None:
                                seconds_left = max(0.0, pending_recovery_due_at - now)
                                if pending_recovery_reason == "inactive_minigame":
                                    reason = (
                                        f"Inactive wait: {pending_recovery_key} in {seconds_left:.1f}s "
                                        f"(white {analysis.white_ratio:.2f})"
                                    )
                                else:
                                    reason = f"Recovery waiting: {pending_recovery_key} in {seconds_left:.1f}s"
                            else:
                                if minigame_inactive:
                                    if no_fish_duration < settings.inactive_min_no_fish_seconds:
                                        reason = (
                                            f"Animation wait {no_fish_duration:.1f}/{settings.inactive_min_no_fish_seconds:.1f}s "
                                            f"(white {analysis.white_ratio:.2f})"
                                        )
                                    else:
                                        reason = (
                                            f"Inactive circle {inactive_duration:.1f}/{settings.inactive_trigger_seconds:.1f}s "
                                            f"({inactive_frames}f, white {analysis.white_ratio:.2f})"
                                        )
                                elif waiting_for_round_start:
                                    seconds_left = max(0.0, waiting_for_round_start_until - now)
                                    reason = f"Waiting for cast state change {seconds_left:.1f}s"
                                else:
                                    reason = f"No fish {misses_in_row}/{settings.recovery_trigger_misses}"

                    if (
                        pending_recovery_key is not None
                        and fish is None
                        and now >= pending_recovery_due_at
                        and self.input_worker is not None
                        and not self.input_worker.is_busy()
                    ):
                        self.input_worker.enqueue_recovery(
                            pending_recovery_key,
                            0.0,
                            settings.recovery_key_gap_seconds,
                        )
                        last_recovery_time = now
                        recovery_count += 1
                        recovery_key_advance_pending = True
                        self.logger.info(
                            "Recovery queued for immediate execution: %s + space (reason=%s white_ratio=%.2f)",
                            pending_recovery_key,
                            pending_recovery_reason or "unknown",
                            analysis.white_ratio,
                        )
                        pending_recovery_key = None
                        pending_recovery_reason = ""
                        pending_recovery_due_at = 0.0
                        misses_in_row = 0
                        inactive_frames = 0
                        inactive_since = None
                        waiting_for_round_start = True
                        waiting_for_round_start_until = now + settings.recovery_round_start_timeout_seconds
                        active_frames_after_recovery = 0
                        reason = f"Recovery queued #{recovery_count}"

                    fps = self._calculate_fps(frame_timestamps)

                    if frame_count % settings.log_every_n_frames == 0:
                        self.logger.info(
                            "frame=%d fish=%s inside=%s misses=%d clicks=%d recoveries=%d reason=%s",
                            frame_count,
                            fish_found,
                            current_inside,
                            misses_in_row,
                            click_count,
                            recovery_count,
                            reason,
                        )

                    self._update_snapshot(
                        running=True,
                        frame_count=frame_count,
                        click_count=click_count,
                        recovery_count=recovery_count,
                        misses_in_row=misses_in_row,
                        inactive_frames=inactive_frames,
                        fish_found=fish_found,
                        fps=fps,
                        white_ratio=analysis.white_ratio,
                        last_reason=reason,
                        last_error="",
                    )

                    panel = None
                    should_refresh_preview = (frame_count % preview_every_n_frames == 0) or settings.show_debug
                    if should_refresh_preview:
                        panel = self._build_debug_panel(
                            debug_frame=debug_frame,
                            channel=channel,
                            binary=binary,
                            fps=fps,
                            click_count=click_count,
                            recovery_count=recovery_count,
                            misses_in_row=misses_in_row,
                            reason=reason,
                            current_inside=current_inside,
                            analysis=analysis,
                            inactive_frames=inactive_frames,
                        )
                        preview_frame = panel
                        if panel.shape[1] > preview_max_width:
                            scale = preview_max_width / float(panel.shape[1])
                            new_size = (preview_max_width, max(1, int(panel.shape[0] * scale)))
                            preview_frame = cv2.resize(panel, new_size, interpolation=cv2.INTER_AREA)
                        self._set_preview_frame(cv2.cvtColor(preview_frame, cv2.COLOR_BGR2RGB))

                    if settings.show_debug:
                        if panel is None:
                            panel = self._build_debug_panel(
                                debug_frame=debug_frame,
                                channel=channel,
                                binary=binary,
                                fps=fps,
                                click_count=click_count,
                                recovery_count=recovery_count,
                                misses_in_row=misses_in_row,
                                reason=reason,
                                current_inside=current_inside,
                                analysis=analysis,
                                inactive_frames=inactive_frames,
                            )
                        cv2.imshow(settings.window_name, panel)
                        key = cv2.waitKey(1) & 0xFF
                        if key == 27:
                            self.logger.info("ESC pressed in debug window")
                            self._stop_event.set()
                            break

                    if settings.loop_sleep_seconds > 0:
                        time.sleep(settings.loop_sleep_seconds)
        except Exception as exc:
            self.logger.exception("Bot loop failed: %s", exc)
            self._update_snapshot(running=False, last_error=str(exc), last_reason="Error")
        finally:
            if settings.show_debug:
                cv2.destroyAllWindows()
            if self.input_worker is not None:
                self.input_worker.stop()
            self._update_snapshot(running=False)

    def _predict_position(
        self,
        settings: AppSettings,
        history: deque[tuple[int, int]],
        fish: FishDetection,
    ) -> tuple[float, float]:
        predicted_x, predicted_y = float(fish.center[0]), float(fish.center[1])
        if len(history) < 2:
            return predicted_x, predicted_y

        old_x, old_y = history[0]
        current_x, current_y = history[-1]
        velocity_x = current_x - old_x
        velocity_y = current_y - old_y

        predicted_x = current_x + velocity_x * settings.velocity_multiplier
        predicted_y = current_y + velocity_y * settings.velocity_multiplier
        return predicted_x, predicted_y

    def _draw_detection(self, debug_frame: np.ndarray, fish: FishDetection, predicted_x: float, predicted_y: float) -> None:
        x, y, width, height = fish.bbox
        cv2.drawContours(debug_frame, [fish.contour], -1, (0, 255, 255), 2)
        cv2.rectangle(debug_frame, (x, y), (x + width, y + height), (0, 0, 255), 1)
        cv2.circle(debug_frame, fish.center, 3, (255, 255, 255), -1)
        cv2.line(debug_frame, fish.center, (int(predicted_x), int(predicted_y)), (255, 0, 0), 2)
        cv2.circle(debug_frame, (int(predicted_x), int(predicted_y)), 3, (255, 0, 0), -1)

    def _build_debug_panel(
        self,
        debug_frame: np.ndarray,
        channel: np.ndarray,
        binary: np.ndarray,
        fps: float,
        click_count: int,
        recovery_count: int,
        misses_in_row: int,
        reason: str,
        current_inside: bool,
        analysis: FrameAnalysis,
        inactive_frames: int,
    ) -> np.ndarray:
        cv2.putText(debug_frame, f"FPS: {fps:.1f}", (10, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (255, 255, 255), 2)
        cv2.putText(debug_frame, f"Inside: {current_inside}", (10, 48), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (255, 255, 255), 2)
        cv2.putText(debug_frame, f"Misses: {misses_in_row}", (10, 72), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (255, 255, 255), 2)
        cv2.putText(debug_frame, f"Clicks: {click_count}", (10, 96), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (255, 255, 255), 2)
        cv2.putText(debug_frame, f"Recoveries: {recovery_count}", (10, 120), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (255, 255, 255), 2)
        cv2.putText(debug_frame, f"White Ratio: {analysis.white_ratio:.2f}", (10, 144), cv2.FONT_HERSHEY_SIMPLEX, 0.60, (255, 255, 255), 2)
        cv2.putText(debug_frame, f"Inactive Frames: {inactive_frames}", (10, 168), cv2.FONT_HERSHEY_SIMPLEX, 0.60, (255, 255, 255), 2)
        cv2.putText(debug_frame, reason, (10, 192), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 255), 2)

        channel_bgr = cv2.cvtColor(channel, cv2.COLOR_GRAY2BGR)
        binary_bgr = cv2.cvtColor(binary, cv2.COLOR_GRAY2BGR)
        return np.hstack([debug_frame, channel_bgr, binary_bgr])

    def _calculate_fps(self, timestamps: deque[float]) -> float:
        if len(timestamps) < 2:
            return 0.0
        elapsed = timestamps[-1] - timestamps[0]
        if elapsed <= 0:
            return 0.0
        return (len(timestamps) - 1) / elapsed


def run_headless() -> None:
    controller = FishBotController()
    controller.start(AppSettings.load())
    try:
        while controller.is_running():
            time.sleep(0.5)
    except KeyboardInterrupt:
        controller.stop()
