"""
Thread-safe shared state bus for inter-module communication.
"""
import threading
import time
from dataclasses import dataclass, field
from typing import Optional
from collections import defaultdict

import numpy as np

from config.settings import (
    CharacterSheet,
    GRID_COLS,
    GRID_ROWS,
    MINIATURE_RADIUS_MM,
    PlacedImage,
    TerrainType,
    VisibleRegion,
)


@dataclass
class MiniatureState:
    x_mm: float = 0.0
    y_mm: float = 0.0
    theta_deg: float = 0.0
    last_seen: float = 0.0
    is_moving: bool = False
    manual_position: bool = False  # True → vision tracking is suppressed; position is user-set


@dataclass
class ActiveEffect:
    effect_type: str
    source_mini_id: int
    target_x_mm: float
    target_y_mm: float
    params: dict = field(default_factory=dict)
    start_time: float = field(default_factory=time.time)
    duration: float = 3.0


@dataclass
class Aura:
    """Persistent glowing buff/debuff ring locked to a miniature."""
    mini_id: int
    kind: str = "buff"                 # "buff" | "debuff"
    color: tuple = (255, 215, 90)
    radius_mult: float = 2.0           # aura radius as a multiple of the entity footprint
    aura_id: int = 0
    created_time: float = field(default_factory=time.time)


@dataclass
class DrawingStroke:
    stroke_id: int
    points: list[list[float]]
    color: str = "#ff0000"
    width: float = 4.0
    pattern: str = "solid"
    fade_duration: float = 0.0
    created_time: float = field(default_factory=time.time)
    is_eraser: bool = False
    fade_paused: bool = False
    fade_pause_time: Optional[float] = None
    fade_accum: float = 0.0

    @property
    def is_expired(self) -> bool:
        if self.fade_duration <= 0:
            return False
        if not self.points:
            return False
        last_t = max((p[2] for p in self.points if len(p) > 2), default=0.0)
        return self.fade_elapsed >= self.fade_duration + last_t

    @property
    def fade_elapsed(self) -> float:
        if self.fade_duration <= 0:
            return 0.0
        if self.fade_paused and self.fade_pause_time is not None:
            base = (self.fade_pause_time - self.created_time) - self.fade_accum
        else:
            base = time.time() - self.created_time - self.fade_accum
        return max(0.0, base)

    @property
    def fade_progress(self) -> float:
        if self.fade_duration <= 0:
            return 0.0
        return min(1.0, self.fade_elapsed / self.fade_duration)

    def point_age(self, t_offset: float) -> float:
        if self.fade_duration <= 0:
            return 0.0
        return max(0.0, self.fade_elapsed - t_offset)


class StateBus:

    def __init__(self):
        self._lock = threading.RLock()
        self._stroke_counter = 0

        self.miniatures: dict[int, MiniatureState] = defaultdict(MiniatureState)

        self.homography_matrix: Optional[np.ndarray] = None
        self.projector_to_cnc_matrix: Optional[np.ndarray] = None

        self.active_effects: list[ActiveEffect] = []
        self.auras: list[Aura] = []
        self._aura_counter = 0

        self.cnc_busy: bool = False
        self.cnc_current_x: float = 0.0
        self.cnc_current_y: float = 0.0
        self.magnetic_head_engaged: bool = False
        # Snapshot published by the CNC driver for the dashboard (carriage, phase, queue, path…).
        self.cnc_status: dict = {}

        self.dashboard_command: Optional[dict] = None

        self.camera_frame: Optional[np.ndarray] = None
        self.camera_frame_lock = threading.Lock()
        self._visible_markers: set = set()

        self.running: bool = True

        self.terrain_grid: list[list[TerrainType]] = [
            [TerrainType.NORMAL for _ in range(GRID_ROWS)]
            for _ in range(GRID_COLS)
        ]

        self.characters: dict[int, CharacterSheet] = {}

        self.drawing_strokes: list[DrawingStroke] = []
        self.fade_hold: bool = False

        self.background_image_path: Optional[str] = None
        self.background_image_data: Optional[bytes] = None

        self.placed_images: list[PlacedImage] = []
        self._image_counter = 0
        self.visible_region = VisibleRegion()

        self.device_status: dict[str, dict] = {
            "cnc": {"connected": False, "name": "CNC / Arduino GRBL"},
            "camera": {"connected": False, "name": "Webcam (ArUco Vision)"},
            "projector": {"connected": False, "name": "Projector Display"},
            "dashboard": {"connected": True, "name": "DM Dashboard"},
        }

    def set_device_status(self, device: str, connected: bool):
        with self._lock:
            self.device_status[device]["connected"] = connected

    def get_device_status(self) -> dict[str, dict]:
        with self._lock:
            return {k: dict(v) for k, v in self.device_status.items()}

    def update_miniature(self, marker_id: int, x_mm: float, y_mm: float, theta_deg: float):
        with self._lock:
            m = self.miniatures[marker_id]
            m.last_seen = time.time()
            if m.manual_position:
                return
            m.x_mm = x_mm
            m.y_mm = y_mm
            m.theta_deg = theta_deg

    def set_manual_position(
        self,
        marker_id: int,
        x_mm: Optional[float] = None,
        y_mm: Optional[float] = None,
        theta_deg: Optional[float] = None,
    ):
        """Virtually reposition a miniature without moving the physical magnet.
        Disables vision overwrites until clear_manual_position() is called."""
        with self._lock:
            m = self.miniatures[marker_id]
            if x_mm is not None:
                m.x_mm = x_mm
            if y_mm is not None:
                m.y_mm = y_mm
            if theta_deg is not None:
                m.theta_deg = theta_deg
            m.manual_position = True
            m.last_seen = time.time()

    def set_position(self, marker_id: int, x_mm: float, y_mm: float, theta_deg: Optional[float] = None):
        """Record where a token physically is after the magnet moved it.
        Keeps the manual/tracking flag as-is; vision will refine it when it sees the marker."""
        with self._lock:
            m = self.miniatures[marker_id]
            m.x_mm = x_mm
            m.y_mm = y_mm
            if theta_deg is not None:
                m.theta_deg = theta_deg

    def set_cnc_status(self, **fields):
        with self._lock:
            self.cnc_status.update(fields)

    def get_cnc_status(self) -> dict:
        with self._lock:
            return dict(self.cnc_status)

    def clear_manual_position(self, marker_id: int):
        """Re-enable camera tracking for a miniature (vision updates resume)."""
        with self._lock:
            m = self.miniatures.get(marker_id)
            if m is not None:
                m.manual_position = False

    def get_miniature(self, marker_id: int) -> Optional[MiniatureState]:
        with self._lock:
            return self.miniatures.get(marker_id)

    def get_all_miniatures(self) -> dict[int, MiniatureState]:
        with self._lock:
            return dict(self.miniatures)

    def get_obstacle_positions(self, exclude_id: Optional[int] = None) -> list[tuple[float, float, float]]:
        """Every token on the map as (x_mm, y_mm, base_radius_mm).
        Tokens persist on the map once placed, so they are treated as physically present."""
        with self._lock:
            obstacles = []
            for mid, m in self.miniatures.items():
                if mid == exclude_id:
                    continue
                cs = self.characters.get(mid)
                size = max(0.5, cs.size_cells) if cs else 1.0
                obstacles.append((m.x_mm, m.y_mm, MINIATURE_RADIUS_MM * size))
            return obstacles

    def get_base_radius(self, marker_id: int) -> float:
        with self._lock:
            cs = self.characters.get(marker_id)
            return MINIATURE_RADIUS_MM * (max(0.5, cs.size_cells) if cs else 1.0)

    def add_effect(self, effect: ActiveEffect):
        with self._lock:
            self.active_effects.append(effect)

    def get_active_effects(self) -> list[ActiveEffect]:
        with self._lock:
            now = time.time()
            self.active_effects = [e for e in self.active_effects if now - e.start_time < e.duration]
            return list(self.active_effects)

    def add_aura(self, aura: Aura) -> int:
        with self._lock:
            self._aura_counter += 1
            aura.aura_id = self._aura_counter
            self.auras.append(aura)
            return aura.aura_id

    def remove_aura(self, aura_id: int):
        with self._lock:
            self.auras = [a for a in self.auras if a.aura_id != aura_id]

    def get_auras(self) -> list[Aura]:
        with self._lock:
            return list(self.auras)

    def set_camera_frame(self, frame: np.ndarray):
        with self.camera_frame_lock:
            self.camera_frame = frame.copy()

    def get_camera_frame(self) -> Optional[np.ndarray]:
        with self.camera_frame_lock:
            if self.camera_frame is not None:
                return self.camera_frame.copy()
            return None

    def set_visible_markers(self, marker_ids: set):
        with self._lock:
            self._visible_markers = set(marker_ids)

    def get_visible_markers(self) -> list:
        with self._lock:
            return sorted(self._visible_markers)

    def set_dashboard_command(self, command: dict):
        with self._lock:
            self.dashboard_command = command

    def consume_dashboard_command(self) -> Optional[dict]:
        with self._lock:
            cmd = self.dashboard_command
            self.dashboard_command = None
            return cmd

    def set_terrain(self, col: int, row: int, terrain: TerrainType):
        with self._lock:
            if 0 <= col < GRID_COLS and 0 <= row < GRID_ROWS:
                self.terrain_grid[col][row] = terrain

    def set_terrain_area(self, cells: list[tuple[int, int]], terrain: TerrainType):
        with self._lock:
            for col, row in cells:
                if 0 <= col < GRID_COLS and 0 <= row < GRID_ROWS:
                    self.terrain_grid[col][row] = terrain

    def get_terrain(self, col: int, row: int) -> TerrainType:
        with self._lock:
            if 0 <= col < GRID_COLS and 0 <= row < GRID_ROWS:
                return self.terrain_grid[col][row]
            return TerrainType.NORMAL

    def get_full_terrain_grid(self) -> list[list[str]]:
        with self._lock:
            return [[cell.value for cell in row_list] for row_list in self.terrain_grid]

    def add_character(self, sheet: CharacterSheet):
        with self._lock:
            self.characters[sheet.marker_id] = sheet

    def update_character(self, marker_id: int, **kwargs):
        with self._lock:
            if marker_id in self.characters:
                for k, v in kwargs.items():
                    if hasattr(self.characters[marker_id], k):
                        setattr(self.characters[marker_id], k, v)

    def remove_character(self, marker_id: int):
        with self._lock:
            self.characters.pop(marker_id, None)

    def get_character(self, marker_id: int) -> Optional[CharacterSheet]:
        with self._lock:
            return self.characters.get(marker_id)

    def get_all_characters(self) -> dict[int, CharacterSheet]:
        with self._lock:
            return dict(self.characters)

    def add_stroke(self, stroke: DrawingStroke) -> int:
        with self._lock:
            self._stroke_counter += 1
            stroke.stroke_id = self._stroke_counter
            if stroke.fade_duration > 0 and self.fade_hold and not stroke.fade_paused:
                stroke.fade_paused = True
                stroke.fade_pause_time = time.time()
            self.drawing_strokes.append(stroke)
            return stroke.stroke_id

    def set_fade_hold(self, hold: bool):
        now = time.time()
        with self._lock:
            self.fade_hold = bool(hold)
            for s in self.drawing_strokes:
                if s.fade_duration <= 0:
                    continue
                if self.fade_hold and not s.fade_paused:
                    s.fade_paused = True
                    s.fade_pause_time = now
                elif not self.fade_hold and s.fade_paused:
                    if s.fade_pause_time is not None:
                        s.fade_accum += now - s.fade_pause_time
                    s.fade_paused = False
                    s.fade_pause_time = None

    def remove_stroke(self, stroke_id: int):
        with self._lock:
            self.drawing_strokes = [s for s in self.drawing_strokes if s.stroke_id != stroke_id]

    def append_stroke_points(self, stroke_id: int, points: list[list[float]]):
        with self._lock:
            for s in self.drawing_strokes:
                if s.stroke_id == stroke_id:
                    s.points.extend(points)
                    return

    def clear_expired_strokes(self):
        with self._lock:
            self.drawing_strokes = [s for s in self.drawing_strokes if not s.is_expired]

    def clear_all_strokes(self):
        with self._lock:
            self.drawing_strokes.clear()

    def get_active_strokes(self) -> list[DrawingStroke]:
        with self._lock:
            self.clear_expired_strokes()
            return list(self.drawing_strokes)

    def set_background_image(self, path: str, data: bytes):
        with self._lock:
            self.background_image_path = path
            self.background_image_data = data

    def get_background_image(self) -> Optional[bytes]:
        with self._lock:
            return self.background_image_data

    def get_background_image_path(self) -> Optional[str]:
        with self._lock:
            return self.background_image_path

    def add_placed_image(self, filename: str, x_norm: float, y_norm: float,
                         width_norm: float, height_norm: float,
                         rotation_deg: float, is_visible: bool) -> PlacedImage:
        with self._lock:
            self._image_counter += 1
            img = PlacedImage(
                image_id=self._image_counter,
                filename=filename,
                x_norm=x_norm, y_norm=y_norm,
                width_norm=width_norm, height_norm=height_norm,
                rotation_deg=rotation_deg,
                is_visible=is_visible,
            )
            self.placed_images.append(img)
            return img

    def update_placed_image(self, image_id: int, **kwargs):
        with self._lock:
            for img in self.placed_images:
                if img.image_id == image_id:
                    for k, v in kwargs.items():
                        if hasattr(img, k):
                            setattr(img, k, v)
                    return

    def remove_placed_image(self, image_id: int):
        with self._lock:
            self.placed_images = [i for i in self.placed_images if i.image_id != image_id]

    def get_placed_images(self) -> list[PlacedImage]:
        with self._lock:
            return sorted(self.placed_images, key=lambda i: i.z_order)

    def set_visible_region(self, col_start: int, row_start: int, col_end: int, row_end: int):
        with self._lock:
            self.visible_region.col_start = col_start
            self.visible_region.row_start = row_start
            self.visible_region.col_end = col_end
            self.visible_region.row_end = row_end

    def get_visible_region(self) -> VisibleRegion:
        with self._lock:
            return self.visible_region
