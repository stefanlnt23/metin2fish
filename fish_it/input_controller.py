from __future__ import annotations

import ctypes
import logging
import queue
import threading
import time
from dataclasses import dataclass

try:
    import pydirectinput

    HAS_PYDIRECTINPUT = True
except ImportError:
    pydirectinput = None
    HAS_PYDIRECTINPUT = False

try:
    import pyautogui

    HAS_PYAUTOGUI = True
except ImportError:
    pyautogui = None
    HAS_PYAUTOGUI = False


USER32 = ctypes.windll.user32
SEND_INPUT = USER32.SendInput
SET_CURSOR_POS = USER32.SetCursorPos
MOUSE_EVENT = USER32.mouse_event

INPUT_KEYBOARD = 1
KEYEVENTF_SCANCODE = 0x0008
KEYEVENTF_KEYUP = 0x0002

MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_RIGHTDOWN = 0x0008
MOUSEEVENTF_RIGHTUP = 0x0010
MOUSEEVENTF_MIDDLEDOWN = 0x0020
MOUSEEVENTF_MIDDLEUP = 0x0040

SCAN_CODES = {
    "1": 0x02,
    "2": 0x03,
    "3": 0x04,
    "4": 0x05,
    "space": 0x39,
}


class KeyBdInput(ctypes.Structure):
    _fields_ = [
        ("wVk", ctypes.c_ushort),
        ("wScan", ctypes.c_ushort),
        ("dwFlags", ctypes.c_ulong),
        ("time", ctypes.c_ulong),
        ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong)),
    ]


class HardwareInput(ctypes.Structure):
    _fields_ = [
        ("uMsg", ctypes.c_ulong),
        ("wParamL", ctypes.c_short),
        ("wParamH", ctypes.c_ushort),
    ]


class MouseInput(ctypes.Structure):
    _fields_ = [
        ("dx", ctypes.c_long),
        ("dy", ctypes.c_long),
        ("mouseData", ctypes.c_ulong),
        ("dwFlags", ctypes.c_ulong),
        ("time", ctypes.c_ulong),
        ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong)),
    ]


class InputUnion(ctypes.Union):
    _fields_ = [
        ("ki", KeyBdInput),
        ("mi", MouseInput),
        ("hi", HardwareInput),
    ]


class Input(ctypes.Structure):
    _fields_ = [("type", ctypes.c_ulong), ("ii", InputUnion)]


@dataclass(slots=True)
class ClickCommand:
    x: int
    y: int
    button: str


@dataclass(slots=True)
class RecoveryCommand:
    number_key: str
    delay_before: float
    gap_before_space: float


class InputWorker:
    def __init__(self, logger: logging.Logger, dry_run: bool = False):
        self.logger = logger
        self.dry_run = dry_run
        self._queue: queue.Queue[ClickCommand | RecoveryCommand | None] = queue.Queue()
        self._stop_event = threading.Event()
        self._busy_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._mouse_backend = self._choose_mouse_backend()
        self._stopped = True

    def _choose_mouse_backend(self) -> str:
        if HAS_PYDIRECTINPUT:
            try:
                pydirectinput.PAUSE = 0
                pydirectinput.FAILSAFE = True
            except Exception:
                pass
            return "pydirectinput"

        if HAS_PYAUTOGUI:
            pyautogui.PAUSE = 0
            pyautogui.FAILSAFE = True
            return "pyautogui"

        return "native"

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return

        self._stop_event.clear()
        self._stopped = False
        self._thread = threading.Thread(target=self._run, name="FishItInputWorker", daemon=True)
        self._thread.start()
        self.logger.info("Input worker started with mouse backend: %s", self._mouse_backend)

    def stop(self, timeout: float = 3.0) -> None:
        if self._stopped:
            return
        self._stop_event.set()
        self._queue.put(None)
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=timeout)
        self._busy_event.clear()
        self._stopped = True
        self.logger.info("Input worker stopped")

    def enqueue_click(self, x: int, y: int, button: str) -> None:
        self._queue.put(ClickCommand(x=x, y=y, button=button))

    def enqueue_recovery(self, number_key: str, delay_before: float, gap_before_space: float) -> None:
        self._queue.put(
            RecoveryCommand(
                number_key=number_key,
                delay_before=float(delay_before),
                gap_before_space=float(gap_before_space),
            )
        )

    def is_busy(self) -> bool:
        return self._busy_event.is_set() or not self._queue.empty()

    def _run(self) -> None:
        while not self._stop_event.is_set():
            try:
                command = self._queue.get(timeout=0.2)
            except queue.Empty:
                continue

            if command is None:
                continue

            self._busy_event.set()
            try:
                if isinstance(command, ClickCommand):
                    self._handle_click(command)
                elif isinstance(command, RecoveryCommand):
                    self._handle_recovery(command)
            except Exception as exc:
                self.logger.exception("Input command failed: %s", exc)
            finally:
                self._busy_event.clear()

    def _handle_click(self, command: ClickCommand) -> None:
        if self.dry_run:
            self.logger.info("DRY_RUN click at (%d, %d) button=%s", command.x, command.y, command.button)
            return

        if self._mouse_backend == "pydirectinput":
            pydirectinput.moveTo(command.x, command.y)
            pydirectinput.click(x=command.x, y=command.y, button=command.button)
        elif self._mouse_backend == "pyautogui":
            pyautogui.click(x=command.x, y=command.y, button=command.button)
        else:
            self._native_mouse_click(command.x, command.y, command.button)

        self.logger.info("Mouse click sent at (%d, %d) button=%s", command.x, command.y, command.button)

    def _handle_recovery(self, command: RecoveryCommand) -> None:
        self.logger.info(
            "Recovery scheduled: sleep %.2fs then press %s and space",
            command.delay_before,
            command.number_key,
        )
        if command.delay_before > 0:
            time.sleep(command.delay_before)

        if self.dry_run:
            self.logger.info("DRY_RUN recovery would press %s then space", command.number_key)
            return

        self._tap_key(command.number_key)
        if command.gap_before_space > 0:
            time.sleep(command.gap_before_space)
        self._tap_key("space")
        self.logger.info("Recovery input sent: %s then space", command.number_key)

    def _tap_key(self, key_name: str, hold_time: float = 0.05) -> None:
        scan_code = SCAN_CODES[key_name]
        extra = ctypes.c_ulong(0)

        key_down = InputUnion()
        key_down.ki = KeyBdInput(0, scan_code, KEYEVENTF_SCANCODE, 0, ctypes.pointer(extra))
        down_result = SEND_INPUT(
            1,
            ctypes.pointer(Input(ctypes.c_ulong(INPUT_KEYBOARD), key_down)),
            ctypes.sizeof(Input),
        )

        time.sleep(hold_time)

        key_up = InputUnion()
        key_up.ki = KeyBdInput(0, scan_code, KEYEVENTF_SCANCODE | KEYEVENTF_KEYUP, 0, ctypes.pointer(extra))
        up_result = SEND_INPUT(
            1,
            ctypes.pointer(Input(ctypes.c_ulong(INPUT_KEYBOARD), key_up)),
            ctypes.sizeof(Input),
        )

        if down_result != 1 or up_result != 1:
            self.logger.warning(
                "SendInput reported a keyboard failure for key=%s (down=%s up=%s last_error=%s)",
                key_name,
                down_result,
                up_result,
                ctypes.GetLastError(),
            )

    def _native_mouse_click(self, x: int, y: int, button: str) -> None:
        SET_CURSOR_POS(int(x), int(y))

        if button == "right":
            down_flag, up_flag = MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP
        elif button == "middle":
            down_flag, up_flag = MOUSEEVENTF_MIDDLEDOWN, MOUSEEVENTF_MIDDLEUP
        else:
            down_flag, up_flag = MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP

        MOUSE_EVENT(down_flag, 0, 0, 0, 0)
        time.sleep(0.01)
        MOUSE_EVENT(up_flag, 0, 0, 0, 0)
