"""
Calibration wizard: Interactive tool for computing homography matrices.
The DM clicks the 4 corners of the projected grid in the camera view.
"""
import threading
from typing import Optional

import cv2
import numpy as np

from config.settings import (
    GRID_COLS,
    GRID_ROWS,
    PROJECTOR_HEIGHT,
    PROJECTOR_WIDTH,
    TABLE_HEIGHT_MM,
    TABLE_WIDTH_MM,
)
from core.coordinates import CoordinateTransformer
from core.state_bus import StateBus


class CalibrationWizard:

    def __init__(self, state_bus: StateBus, transformer: CoordinateTransformer):
        self.state_bus = state_bus
        self.transformer = transformer
        self.clicked_points: list[tuple[int, int]] = []
        self._window_name = "Calibration - Click 4 corners (TL, TR, BR, BL)"

    def run_interactive(self) -> bool:
        """
        Opens an OpenCV window showing the camera feed.
        The DM clicks the 4 corners of the projected grid:
          1. Top-left
          2. Top-right
          3. Bottom-right
          4. Bottom-left

        Returns True if calibration succeeded.
        """
        frame = self.state_bus.get_camera_frame()
        if frame is None:
            print("[Calibration] No camera frame available. Is vision tracker running?")
            return False

        self.clicked_points = []

        cv2.namedWindow(self._window_name, cv2.WINDOW_NORMAL)
        cv2.setMouseCallback(self._window_name, self._mouse_callback)

        while len(self.clicked_points) < 4:
            frame = self.state_bus.get_camera_frame()
            if frame is None:
                continue

            display = frame.copy()

            for i, (px, py) in enumerate(self.clicked_points):
                cv2.circle(display, (px, py), 8, (0, 255, 0), -1)
                cv2.putText(display, str(i + 1), (px + 10, py - 10),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 0), 2)

            if len(self.clicked_points) >= 2:
                pts = np.array(self.clicked_points, dtype=np.int32)
                cv2.polylines(display, [pts], len(self.clicked_points) >= 4, (0, 255, 255), 2)

            cv2.putText(
                display,
                f"Click corner {len(self.clicked_points) + 1}/4  (ESC to cancel)",
                (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 0), 2,
            )

            cv2.imshow(self._window_name, display)
            key = cv2.waitKey(50) & 0xFF
            if key == 27:
                cv2.destroyAllWindows()
                return False

        cv2.destroyAllWindows()
        return self._compute_and_save()

    def _mouse_callback(self, event, x, y, flags, param):
        if event == cv2.EVENT_LBUTTONDOWN and len(self.clicked_points) < 4:
            self.clicked_points.append((x, y))
            print(f"[Calibration] Point {len(self.clicked_points)}: ({x}, {y})")

    def _compute_and_save(self) -> bool:
        if len(self.clicked_points) != 4:
            print("[Calibration] Need exactly 4 points")
            return False

        cam_corners = np.array(self.clicked_points, dtype=np.float64)

        proj_corners = np.array([
            [0, 0],
            [PROJECTOR_WIDTH, 0],
            [PROJECTOR_WIDTH, PROJECTOR_HEIGHT],
            [0, PROJECTOR_HEIGHT],
        ], dtype=np.float64)

        cnc_corners = np.array([
            [0, 0],
            [TABLE_WIDTH_MM, 0],
            [TABLE_WIDTH_MM, TABLE_HEIGHT_MM],
            [0, TABLE_HEIGHT_MM],
        ], dtype=np.float64)

        try:
            self.transformer.calibrate(cam_corners, proj_corners, cnc_corners)
            self.transformer.save()
            print("[Calibration] SUCCESS - matrices saved")
            return True
        except Exception as e:
            print(f"[Calibration] FAILED: {e}")
            return False

    def calibrate_from_preset(self):
        """
        Use known projector corner positions to skip the click step.
        Useful when the projector and camera are perfectly aligned.
        """
        cam_corners = np.array([
            [100, 50],
            [1180, 50],
            [1180, 670],
            [100, 670],
        ], dtype=np.float64)

        proj_corners = np.array([
            [0, 0],
            [PROJECTOR_WIDTH, 0],
            [PROJECTOR_WIDTH, PROJECTOR_HEIGHT],
            [0, PROJECTOR_HEIGHT],
        ], dtype=np.float64)

        cnc_corners = np.array([
            [0, 0],
            [TABLE_WIDTH_MM, 0],
            [TABLE_WIDTH_MM, TABLE_HEIGHT_MM],
            [0, TABLE_HEIGHT_MM],
        ], dtype=np.float64)

        self.transformer.calibrate(cam_corners, proj_corners, cnc_corners)
        self.transformer.save()
        print("[Calibration] Preset calibration saved")
