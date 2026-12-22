"""
Vision tracker: Detects ArUco markers on miniatures via webcam.
Publishes real-time {ID: {x_mm, y_mm, theta}} to the StateBus.
Gracefully degrades if OpenCV or camera is not available.
"""
import threading
import time
from typing import Optional

try:
    import cv2
    import numpy as np
except ImportError:
    cv2 = None
    np = None

from config.settings import (
    ARUCO_DICT_NAME,
    CAMERA_HEIGHT,
    CAMERA_ID,
    CAMERA_WIDTH,
)
from core.coordinates import CoordinateTransformer
from core.state_bus import StateBus


class VisionTracker:

    def __init__(self, state_bus: StateBus, transformer: CoordinateTransformer):
        self.state_bus = state_bus
        self.transformer = transformer
        self._thread: Optional[threading.Thread] = None
        self._running = False
        self._cap = None

        self.aruco_dict = None
        self.detector = None
        if cv2 is not None:
            try:
                self.aruco_dict = cv2.aruco.getPredefinedDictionary(
                    getattr(cv2.aruco, ARUCO_DICT_NAME)
                )
                self.detector_params = cv2.aruco.DetectorParameters()
                self.detector = cv2.aruco.ArucoDetector(self.aruco_dict, self.detector_params)
            except Exception:
                self.aruco_dict = getattr(cv2.aruco, f"Dictionary_{ARUCO_DICT_NAME}", None)

    def connect(self) -> bool:
        """Try to open the camera. Returns True if available."""
        if cv2 is None:
            print("[VisionTracker] OpenCV not installed")
            return False
        try:
            cap = cv2.VideoCapture(CAMERA_ID)
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, CAMERA_WIDTH)
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, CAMERA_HEIGHT)
            if cap.isOpened():
                self._cap = cap
                return True
            cap.release()
            return False
        except Exception:
            return False

    def start(self):
        if self._cap is None:
            if not self.connect():
                print("[VisionTracker] Cannot start — no camera connected")
                return
        self._running = True
        self._thread = threading.Thread(target=self._run_loop, daemon=True)
        self._thread.start()

    def stop(self):
        self._running = False
        if self._thread:
            self._thread.join(timeout=3.0)
        if self._cap:
            self._cap.release()
            self._cap = None

    def _run_loop(self):
        if self._cap is None:
            print("[VisionTracker] ERROR: No camera handle")
            return

        while self._running and self.state_bus.running:
            ret, frame = self._cap.read()
            if not ret:
                time.sleep(0.01)
                continue

            self.state_bus.set_camera_frame(frame)

            if self.detector is not None:
                corners, ids, _ = self.detector.detectMarkers(frame)

                if ids is not None:
                    self.state_bus.set_visible_markers(set(ids.flatten().tolist()))
                    for i, marker_id in enumerate(ids.flatten()):
                        marker_corners = corners[i][0]
                        self._process_marker(int(marker_id), marker_corners)
                else:
                    self.state_bus.set_visible_markers(set())

            time.sleep(0.016)

    def _process_marker(self, marker_id: int, corners):
        if np is None:
            return
        center_px = corners.mean(axis=0)
        cx, cy = float(center_px[0]), float(center_px[1])

        if self.transformer.h_cam_to_cnc is None:
            return

        x_mm, y_mm = self.transformer.camera_to_cnc(cx, cy)

        top_left = corners[0]
        top_right = corners[1]
        edge_dx = top_right[0] - top_left[0]
        edge_dy = top_right[1] - top_left[1]
        theta_camera_deg = float(np.degrees(np.arctan2(edge_dy, edge_dx)))

        self.state_bus.update_miniature(marker_id, x_mm, y_mm, theta_camera_deg)

    def get_frame_with_overlays(self):
        frame = self.state_bus.get_camera_frame()
        if frame is None or cv2 is None:
            return None

        corners, ids, _ = (self.detector.detectMarkers(frame)
                           if self.detector else (None, None, None))

        if ids is not None:
            cv2.aruco.drawDetectedMarkers(frame, corners, ids)

        return frame

    def get_frame_jpeg(self, quality: int = 60) -> Optional[bytes]:
        """Return the latest annotated frame encoded as JPEG (for the dashboard feed)."""
        frame = self.get_frame_with_overlays()
        if frame is None or cv2 is None:
            return None
        ok, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, quality])
        if not ok:
            return None
        return buf.tobytes()