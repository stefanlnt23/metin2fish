from __future__ import annotations

import tkinter as tk
from tkinter import messagebox, ttk

import cv2
import mss
import numpy as np
from PIL import Image, ImageTk

from .config import CIRCLE_CONFIG_PATH, CircleConfig


class CircleSetupApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("Fish-it Circle Setup")
        self.root.geometry("1100x760")

        self.monitor_index = tk.IntVar(value=1)
        self.status_var = tk.StringVar(value="Choose your monitor, drag a circle over the fishing area, then save.")
        self.circle_info_var = tk.StringVar(value="Circle: not set")

        self.monitors: list[dict[str, int]] = []
        self.frame_bgr: np.ndarray | None = None
        self.photo: ImageTk.PhotoImage | None = None
        self.circle_center: tuple[int, int] | None = None
        self.circle_radius = 80
        self.drag_start: tuple[int, int] | None = None
        self.scale_x = 1.0
        self.scale_y = 1.0

        self._build_ui()
        self._load_monitors()

    def _build_ui(self) -> None:
        top = ttk.Frame(self.root, padding=8)
        top.pack(fill="x")

        ttk.Label(top, text="Monitor").pack(side="left")
        self.monitor_combo = ttk.Combobox(top, state="readonly", width=42)
        self.monitor_combo.pack(side="left", padx=(6, 8))
        self.monitor_combo.bind("<<ComboboxSelected>>", self._on_monitor_change)

        ttk.Button(top, text="Refresh Preview", command=self.refresh_preview).pack(side="left", padx=4)
        ttk.Button(top, text="Reset Circle", command=self.reset_circle).pack(side="left", padx=4)
        ttk.Button(top, text="Save Circle", command=self.save_circle).pack(side="left", padx=4)

        body = ttk.Frame(self.root, padding=(8, 0, 8, 8))
        body.pack(fill="both", expand=True)

        self.canvas = tk.Canvas(body, bg="#161616", highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<ButtonPress-1>", self.on_mouse_down)
        self.canvas.bind("<B1-Motion>", self.on_mouse_drag)
        self.canvas.bind("<ButtonRelease-1>", self.on_mouse_up)

        bottom = ttk.Frame(self.root, padding=8)
        bottom.pack(fill="x")
        ttk.Label(bottom, textvariable=self.circle_info_var).pack(side="left")
        ttk.Label(bottom, textvariable=self.status_var).pack(side="right")

    def _load_monitors(self) -> None:
        with mss.mss() as sct:
            self.monitors = sct.monitors

        if len(self.monitors) <= 1:
            raise RuntimeError("No monitors detected by mss")

        items = []
        for index in range(1, len(self.monitors)):
            monitor = self.monitors[index]
            items.append(f"{index}: {monitor['width']}x{monitor['height']} at ({monitor['left']},{monitor['top']})")

        self.monitor_combo["values"] = items
        self.monitor_combo.current(0)
        self.monitor_index.set(1)
        self.refresh_preview()

    def _on_monitor_change(self, _event=None) -> None:
        self.monitor_index.set(self.monitor_combo.current() + 1)
        self.circle_center = None
        self.circle_radius = 80
        self.refresh_preview()

    def refresh_preview(self) -> None:
        with mss.mss() as sct:
            monitor = sct.monitors[self.monitor_index.get()]
            shot = np.array(sct.grab(monitor))
            self.frame_bgr = cv2.cvtColor(shot, cv2.COLOR_BGRA2BGR)

        if self.circle_center is None and self.frame_bgr is not None:
            height, width = self.frame_bgr.shape[:2]
            self.circle_center = (width // 2, height // 2)
            self.circle_radius = max(30, min(width, height) // 8)

        self.draw_preview()

    def reset_circle(self) -> None:
        if self.frame_bgr is None:
            return
        height, width = self.frame_bgr.shape[:2]
        self.circle_center = (width // 2, height // 2)
        self.circle_radius = max(30, min(width, height) // 8)
        self.draw_preview()
        self.status_var.set("Circle reset to center")

    def draw_preview(self) -> None:
        if self.frame_bgr is None:
            return

        frame = self.frame_bgr.copy()
        if self.circle_center is not None:
            center_x, center_y = self.circle_center
            cv2.circle(frame, (center_x, center_y), int(self.circle_radius), (0, 255, 0), 2)
            cv2.circle(frame, (center_x, center_y), 4, (0, 0, 255), -1)
            cv2.putText(
                frame,
                f"Center=({center_x}, {center_y}) Radius={int(self.circle_radius)}",
                (10, 28),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.75,
                (255, 255, 255),
                2,
            )
            self.circle_info_var.set(f"Circle: center=({center_x}, {center_y}) radius={int(self.circle_radius)}")

        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        image = Image.fromarray(rgb)
        canvas_width = max(100, self.canvas.winfo_width())
        canvas_height = max(100, self.canvas.winfo_height())
        image.thumbnail((canvas_width, canvas_height), Image.Resampling.LANCZOS)

        self.scale_x = self.frame_bgr.shape[1] / image.width
        self.scale_y = self.frame_bgr.shape[0] / image.height

        self.photo = ImageTk.PhotoImage(image)
        self.canvas.delete("all")
        self.canvas.create_image(canvas_width // 2, canvas_height // 2, image=self.photo, anchor="center")

    def _canvas_to_frame(self, x: int, y: int) -> tuple[int, int]:
        if self.photo is None or self.frame_bgr is None:
            return 0, 0

        canvas_width = self.canvas.winfo_width()
        canvas_height = self.canvas.winfo_height()
        image_width = self.photo.width()
        image_height = self.photo.height()
        left = (canvas_width - image_width) // 2
        top = (canvas_height - image_height) // 2

        frame_x = int((x - left) * self.scale_x)
        frame_y = int((y - top) * self.scale_y)
        height, width = self.frame_bgr.shape[:2]
        frame_x = max(0, min(width - 1, frame_x))
        frame_y = max(0, min(height - 1, frame_y))
        return frame_x, frame_y

    def on_mouse_down(self, event) -> None:
        if self.frame_bgr is None:
            return
        self.drag_start = self._canvas_to_frame(event.x, event.y)
        self.circle_center = self.drag_start
        self.circle_radius = 10
        self.draw_preview()

    def on_mouse_drag(self, event) -> None:
        if self.drag_start is None:
            return
        frame_x, frame_y = self._canvas_to_frame(event.x, event.y)
        start_x, start_y = self.drag_start
        self.circle_center = (start_x, start_y)
        self.circle_radius = max(10, int(np.hypot(frame_x - start_x, frame_y - start_y)))
        self.draw_preview()

    def on_mouse_up(self, event) -> None:
        self.on_mouse_drag(event)
        self.drag_start = None
        self.status_var.set("Circle updated. Save when you are happy with it.")

    def save_circle(self) -> None:
        if self.circle_center is None:
            messagebox.showerror("No circle", "Draw a circle first.")
            return

        config = CircleConfig(
            center_x=int(self.circle_center[0]),
            center_y=int(self.circle_center[1]),
            radius=int(self.circle_radius),
            monitor_index=int(self.monitor_index.get()),
        )
        config.save(CIRCLE_CONFIG_PATH)
        messagebox.showinfo("Saved", f"Circle saved to\n{CIRCLE_CONFIG_PATH}")
        self.status_var.set(f"Saved circle to {CIRCLE_CONFIG_PATH}")


def run_circle_setup() -> None:
    root = tk.Tk()
    app = CircleSetupApp(root)
    root.after(200, app.draw_preview)
    root.mainloop()
