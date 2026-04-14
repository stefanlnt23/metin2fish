from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import cv2
import numpy as np

from .config import AppSettings, CircleConfig


@dataclass(slots=True)
class FishDetection:
    center: tuple[int, int]
    bbox: tuple[int, int, int, int]
    area: float
    contour: Any
    threshold: int


@dataclass(slots=True)
class FrameAnalysis:
    white_ratio: float
    masked_pixel_count: int


class FishDetector:
    def __init__(self, settings: AppSettings):
        self.settings = settings

    def crop_region(self, frame: np.ndarray, circle: CircleConfig) -> tuple[np.ndarray, CircleConfig, dict[str, int]]:
        height, width = frame.shape[:2]
        radius = int(circle.radius) + int(self.settings.crop_padding)

        x1 = max(0, int(circle.center_x) - radius)
        y1 = max(0, int(circle.center_y) - radius)
        x2 = min(width, int(circle.center_x) + radius)
        y2 = min(height, int(circle.center_y) + radius)

        cropped = frame[y1:y2, x1:x2].copy()
        local_circle = CircleConfig(
            center_x=int(circle.center_x) - x1,
            center_y=int(circle.center_y) - y1,
            radius=int(circle.radius),
            monitor_index=int(circle.monitor_index),
        )
        return cropped, local_circle, {"x": x1, "y": y1}

    def _build_circle_mask(self, shape: tuple[int, ...], circle: CircleConfig) -> np.ndarray:
        mask = np.zeros(shape[:2], dtype=np.uint8)
        cv2.circle(
            mask,
            (int(circle.center_x), int(circle.center_y)),
            max(1, int(circle.radius * self.settings.circle_mask_scale)),
            255,
            -1,
        )
        return mask

    def _preprocess_channel(self, frame_bgr: np.ndarray) -> tuple[np.ndarray, int]:
        if self.settings.mode == "blue":
            channel = frame_bgr[:, :, 0]
            threshold = int(self.settings.threshold_blue)
        else:
            hsv = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2HSV)
            channel = hsv[:, :, 2]
            threshold = int(self.settings.threshold_value)

        blur_size = self.settings.normalized_blur_size()
        if blur_size > 1:
            channel = cv2.GaussianBlur(channel, (blur_size, blur_size), 0)
        return channel, threshold

    def find_fish(
        self,
        frame_bgr: np.ndarray,
        circle: CircleConfig,
        previous_center: tuple[int, int] | None = None,
    ) -> tuple[FishDetection | None, np.ndarray, np.ndarray, FrameAnalysis]:
        channel, threshold = self._preprocess_channel(frame_bgr)
        circle_mask = self._build_circle_mask(frame_bgr.shape, circle)

        masked = cv2.bitwise_and(channel, channel, mask=circle_mask)
        _, binary = cv2.threshold(masked, threshold, 255, cv2.THRESH_BINARY_INV)

        kernel = np.ones((3, 3), np.uint8)
        binary = cv2.morphologyEx(binary, cv2.MORPH_OPEN, kernel)
        binary = cv2.morphologyEx(binary, cv2.MORPH_CLOSE, kernel)
        binary = cv2.bitwise_and(binary, binary, mask=circle_mask)

        masked_pixel_count = int(np.count_nonzero(circle_mask))
        white_pixels = int(np.count_nonzero(binary))
        white_ratio = float(white_pixels / masked_pixel_count) if masked_pixel_count > 0 else 0.0
        analysis = FrameAnalysis(
            white_ratio=white_ratio,
            masked_pixel_count=masked_pixel_count,
        )

        contours, _ = cv2.findContours(binary, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

        candidates: list[tuple[float, Any, tuple[float, float], tuple[int, int, int, int], float]] = []
        for contour in contours:
            area = cv2.contourArea(contour)
            if not (self.settings.min_area <= area <= self.settings.max_area):
                continue

            x, y, width, height = cv2.boundingRect(contour)
            center_x = x + width / 2.0
            center_y = y + height / 2.0

            if previous_center is not None:
                jump = float(np.hypot(center_x - previous_center[0], center_y - previous_center[1]))
                if jump > self.settings.search_max_jump:
                    continue
                score = 10000.0 - jump
            else:
                score = float(area)

            candidates.append((score, contour, (center_x, center_y), (x, y, width, height), float(area)))

        if not candidates:
            return None, binary, channel, analysis

        candidates.sort(key=lambda item: item[0], reverse=True)
        _, contour, center, bbox, area = candidates[0]

        moments = cv2.moments(contour)
        if moments["m00"] > 0:
            center_x = int(moments["m10"] / moments["m00"])
            center_y = int(moments["m01"] / moments["m00"])
        else:
            center_x = int(center[0])
            center_y = int(center[1])

        return FishDetection(
            center=(center_x, center_y),
            bbox=bbox,
            area=area,
            contour=contour,
            threshold=threshold,
        ), binary, channel, analysis

    def is_inside_circle(self, point: tuple[float, float], circle: CircleConfig) -> bool:
        px, py = point
        radius = max(1, int(circle.radius) - int(self.settings.inside_margin))
        return (px - circle.center_x) ** 2 + (py - circle.center_y) ** 2 <= radius ** 2
