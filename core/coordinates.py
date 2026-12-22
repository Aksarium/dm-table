"""
Coordinate transformation pipeline:
  Camera Pixels → (Homography H1) → Projector Pixels → (Homography H2) → CNC mm

This module provides:
  - Homography computation from 4-point correspondences
  - Forward and inverse transforms between all coordinate spaces
  - Grid cell ↔ mm conversion utilities
"""
import json
import os
from typing import Optional, Tuple

import cv2
import numpy as np

from config.settings import (
    CALIBRATION_FILE,
    CELL_HEIGHT_MM,
    CELL_WIDTH_MM,
    GRID_COLS,
    GRID_ROWS,
    PROJECTOR_HEIGHT,
    PROJECTOR_WIDTH,
    TABLE_HEIGHT_MM,
    TABLE_WIDTH_MM,
)


class CoordinateTransformer:
    """
    Manages the full coordinate transform pipeline.

    Coordinate spaces:
      1. CAMERA_PX  — Raw pixel coordinates from the webcam (u, v)
      2. PROJ_PX    — Projector pixel coordinates (u, v)
      3. CNC_MM     — Physical table coordinates in millimeters (x, y)

    Two homography matrices bridge these spaces:
      H_cam_to_proj : CAMERA_PX → PROJ_PX
      H_proj_to_cnc : PROJ_PX   → CNC_MM
    """

    def __init__(self):
        self.h_cam_to_proj: Optional[np.ndarray] = None
        self.h_proj_to_cnc: Optional[np.ndarray] = None
        self.h_cam_to_cnc: Optional[np.ndarray] = None

    def compute_homography_from_4_points(
        self,
        src_points: np.ndarray,
        dst_points: np.ndarray,
    ) -> np.ndarray:
        """
        Compute a 3x3 homography matrix from exactly 4 point correspondences.

        Args:
            src_points: (4, 2) array of source points
            dst_points: (4, 2) array of destination points

        Returns:
            3x3 homography matrix H such that dst ~ H * src
        """
        assert src_points.shape == (4, 2), f"Expected (4,2), got {src_points.shape}"
        assert dst_points.shape == (4, 2), f"Expected (4,2), got {dst_points.shape}"

        src = src_points.astype(np.float64)
        dst = dst_points.astype(np.float64)

        H, status = cv2.findHomography(src, dst)
        if H is None or status is None:
            raise ValueError("Homography computation failed. Check point correspondences.")

        return H

    def calibrate(
        self,
        cam_corners_px: np.ndarray,
        proj_corners_px: np.ndarray,
        cnc_corners_mm: np.ndarray,
    ):
        """
        Full calibration from 4 corner correspondences.

        The DM clicks the 4 corners of the projected grid as seen in the camera.
        We know where those corners are in projector pixels and in CNC mm.

        Corner order: top-left, top-right, bottom-right, bottom-left

        Args:
            cam_corners_px:  (4, 2) Camera pixel coords of the 4 table corners
            proj_corners_px: (4, 2) Projector pixel coords of the 4 table corners
            cnc_corners_mm:  (4, 2) CNC mm coords of the 4 table corners
        """
        self.h_cam_to_proj = self.compute_homography_from_4_points(
            cam_corners_px, proj_corners_px
        )
        self.h_proj_to_cnc = self.compute_homography_from_4_points(
            proj_corners_px, cnc_corners_mm
        )
        self.h_cam_to_cnc = self.compute_homography_from_4_points(
            cam_corners_px, cnc_corners_mm
        )

    def camera_to_projector(self, u: float, v: float) -> Tuple[float, float]:
        """Transform camera pixel → projector pixel."""
        if self.h_cam_to_proj is None:
            raise RuntimeError("Not calibrated. Run calibrate() first.")
        return self._apply_homography(self.h_cam_to_proj, u, v)

    def projector_to_cnc(self, u: float, v: float) -> Tuple[float, float]:
        """Transform projector pixel → CNC mm."""
        if self.h_proj_to_cnc is None:
            raise RuntimeError("Not calibrated. Run calibrate() first.")
        return self._apply_homography(self.h_proj_to_cnc, u, v)

    def camera_to_cnc(self, u: float, v: float) -> Tuple[float, float]:
        """Transform camera pixel → CNC mm (direct, avoids double interpolation error)."""
        if self.h_cam_to_cnc is None:
            raise RuntimeError("Not calibrated. Run calibrate() first.")
        return self._apply_homography(self.h_cam_to_cnc, u, v)

    def cnc_to_projector(self, x_mm: float, y_mm: float) -> Tuple[float, float]:
        """Transform CNC mm → projector pixel (inverse of H_proj_to_cnc)."""
        if self.h_proj_to_cnc is None:
            raise RuntimeError("Not calibrated. Run calibrate() first.")
        h_inv = np.linalg.inv(self.h_proj_to_cnc)
        return self._apply_homography(h_inv, x_mm, y_mm)

    def cnc_to_camera(self, x_mm: float, y_mm: float) -> Tuple[float, float]:
        """Transform CNC mm → camera pixel (inverse of H_cam_to_cnc)."""
        if self.h_cam_to_cnc is None:
            raise RuntimeError("Not calibrated. Run calibrate() first.")
        h_inv = np.linalg.inv(self.h_cam_to_cnc)
        return self._apply_homography(h_inv, x_mm, y_mm)

    @staticmethod
    def _apply_homography(H: np.ndarray, u: float, v: float) -> Tuple[float, float]:
        """
        Apply a 3x3 homography to a 2D point.

        [u']   [h11 h12 h13] [u]
        [v'] = [h21 h22 h23] [v]
        [w']   [h31 h32 h33] [1]

        result = (u'/w', v'/w')
        """
        src = np.array([u, v, 1.0], dtype=np.float64)
        dst = H @ src
        if abs(dst[2]) < 1e-10:
            raise ValueError("Homography produced degenerate point (w ≈ 0)")
        return float(dst[0] / dst[2]), float(dst[1] / dst[2])

    @staticmethod
    def mm_to_grid(x_mm: float, y_mm: float) -> Tuple[int, int]:
        """Convert CNC mm to grid cell (col, row). 0-indexed."""
        col = int(x_mm / CELL_WIDTH_MM)
        row = int(y_mm / CELL_HEIGHT_MM)
        col = max(0, min(col, GRID_COLS - 1))
        row = max(0, min(row, GRID_ROWS - 1))
        return col, row

    @staticmethod
    def grid_to_mm(col: int, row: int) -> Tuple[float, float]:
        """Convert grid cell (col, row) to center of cell in CNC mm."""
        x_mm = (col + 0.5) * CELL_WIDTH_MM
        y_mm = (row + 0.5) * CELL_HEIGHT_MM
        return x_mm, y_mm

    @staticmethod
    def angle_between_points(
        x1: float, y1: float, x2: float, y2: float
    ) -> float:
        """
        Compute the angle (degrees) from point 1 to point 2.
        Used for 'face this enemy' commands.
        0° = facing right (+X), 90° = facing up (+Y).
        """
        dx = x2 - x1
        dy = y2 - y1
        return float(np.degrees(np.arctan2(dy, dx)))

    def save(self, filepath: str = CALIBRATION_FILE):
        """Persist calibration matrices to JSON."""
        data = {}
        if self.h_cam_to_proj is not None:
            data["h_cam_to_proj"] = self.h_cam_to_proj.tolist()
        if self.h_proj_to_cnc is not None:
            data["h_proj_to_cnc"] = self.h_proj_to_cnc.tolist()
        if self.h_cam_to_cnc is not None:
            data["h_cam_to_cnc"] = self.h_cam_to_cnc.tolist()

        os.makedirs(os.path.dirname(filepath), exist_ok=True)
        with open(filepath, "w") as f:
            json.dump(data, f, indent=2)

    def load(self, filepath: str = CALIBRATION_FILE) -> bool:
        """Load calibration matrices from JSON. Returns True on success."""
        if not os.path.exists(filepath):
            return False
        try:
            with open(filepath, "r") as f:
                data = json.load(f)
            if "h_cam_to_proj" in data:
                self.h_cam_to_proj = np.array(data["h_cam_to_proj"])
            if "h_proj_to_cnc" in data:
                self.h_proj_to_cnc = np.array(data["h_proj_to_cnc"])
            if "h_cam_to_cnc" in data:
                self.h_cam_to_cnc = np.array(data["h_cam_to_cnc"])
            return True
        except (json.JSONDecodeError, KeyError, ValueError):
            return False
