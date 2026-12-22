"""
D&D Cyber-Physical Table — Global Configuration
"""
import os
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Tuple


class TerrainType(Enum):
    NORMAL = "normal"
    WATER = "water"
    DIFFICULT = "difficult"
    WALL = "wall"
    FOREST = "forest"
    LAVA = "lava"
    ICE = "ice"
    PIT = "pit"
    DOOR = "door"


TERRAIN_COLORS: dict[TerrainType, Tuple[int, int, int]] = {
    TerrainType.NORMAL: (20, 20, 30),
    TerrainType.WATER: (20, 40, 120),
    TerrainType.DIFFICULT: (80, 60, 30),
    TerrainType.WALL: (100, 100, 100),
    TerrainType.FOREST: (20, 80, 30),
    TerrainType.LAVA: (160, 40, 10),
    TerrainType.ICE: (140, 180, 220),
    TerrainType.PIT: (10, 10, 10),
    TerrainType.DOOR: (120, 80, 40),
}

# --- CAMERA ---
CAMERA_ID = 0
CAMERA_WIDTH = 1280
CAMERA_HEIGHT = 720

# --- ARUCO MARKERS ---
ARUCO_DICT_NAME = "DICT_4X4_50"
MARKER_SIZE_MM = 25.0

# --- TABLE PHYSICAL DIMENSIONS ---
TABLE_WIDTH_MM = 1200.0
TABLE_HEIGHT_MM = 800.0
GRID_COLS = 24
GRID_ROWS = 16
CELL_WIDTH_MM = TABLE_WIDTH_MM / GRID_COLS
CELL_HEIGHT_MM = TABLE_HEIGHT_MM / GRID_ROWS

# --- CNC / GRBL ---
GRBL_SERIAL_PORT = "COM3"
GRBL_BAUD_RATE = 115200
GRBL_FEEDRATE_MM_MIN = 3000
GRBL_ROTATION_FEEDRATE = 1500
GRBL_ACCELERATION = 200

# --- SERVO (SG90) — MAGNETIC HEAD ENGAGE/DISENGAGE ---
# The SG90 servo mechanically lifts the magnetic head 15mm to engage
# or lower it to disengage from the miniature through the acrylic.
# Controlled via GRBL spindle PWM (M3 S-value / M5).
# Requires a GRBL servo-compatible fork (e.g., grblHAL with $33=50 for 50Hz PWM).
SERVO_ENGAGE_S = 1000       # M3 S1000 → servo at max angle → head UP (engaged)
SERVO_DISENGAGE_S = 0        # M3 S0 or M5 → servo at min angle → head DOWN (disengaged)
SERVO_LIFT_MM = 15.0         # Vertical travel of magnetic head (mm)
SERVO_SETTLE_TIME_SEC = 0.6  # Wait time for servo to complete movement
SERVO_PWM_FREQ_HZ = 50       # GRBL spindle PWM frequency for servo (set via $33)

# --- MAGNET PLATE ROTATION ---
# G-code axis letter that drives the rotating magnet plate. GRBL 1.1 on an Uno + CNC Shield V3
# only has X/Y/Z, so the pancake motor sits in the Z slot and is commanded as Z
# (set $102 so that 1 "mm" = 1 degree). Use "A" only on firmware with a real 4th axis.
ROTATION_AXIS = "Z"
# Plate angle = marker angle * PLATE_ROTATION_SIGN + PLATE_THETA_OFFSET_DEG.
# Calibrate once: couple a token, read its camera angle and the plate angle, store the difference.
PLATE_THETA_OFFSET_DEG = 0.0
PLATE_ROTATION_SIGN = 1      # set to -1 if tokens spin the opposite way to the dashboard arrow

# --- PICKUP / RELEASE ---
# After a move, keep the magnet raised under the same token for this long so follow-up
# nudges/rotations skip the drop → travel → re-pickup cycle. A command for a different
# token always drops first. 0 = release immediately after every move.
MAGNET_HOLD_SEC = 3.0
# If a token we just released drifts more than this while the carriage travels away,
# the magnet did not let go (head not low enough / magnets too strong) → warn the DM.
RELEASE_CHECK_MM = 12.0
# Optional "unstick" twist: after dropping the head, turn the plate this many degrees before
# driving away. With an N/S magnet pair, 180 turns leftover attraction into repulsion.
# Costs time (180° at GRBL_ROTATION_FEEDRATE); enable only if tokens still follow the carriage.
RELEASE_TWIST_DEG = 0.0
# Time allowed for GRBL to finish buffered motion before giving up (long diagonal moves).
GRBL_MOTION_TIMEOUT_SEC = 60.0
# Simulator (no Arduino): how much faster than real time the fake gantry moves.
SIM_SPEEDUP = 2.0

# --- PROJECTOR ---
PROJECTOR_WIDTH = 1280
PROJECTOR_HEIGHT = 720
PROJECTOR_FULLSCREEN = False

# --- HOMOGRAPHY ---
CALIBRATION_FILE = os.path.join(os.path.dirname(__file__), "..", "calibration_data.json")

# --- PATHFINDING ---
PATHFINDING_GRID_COLS = GRID_COLS * 2
PATHFINDING_GRID_ROWS = GRID_ROWS * 2
MINIATURE_RADIUS_MM = 22.0      # radius of a Medium (1-square) base; scaled by size_cells
OBSTACLE_CLEARANCE_MM = 6.0     # extra gap kept between the dragged base and other bases

# --- DASHBOARD ---
DASHBOARD_HOST = "0.0.0.0"
DASHBOARD_PORT = 8000

# --- MAGNET ROTATION ---
MAGNET_PLATE_RADIUS_MM = 20.0
ROTATION_SPEED_DEG_SEC = 90.0
ROTATION_NUDGE_DEG = 15.0

# --- MOVEMENT ---
NUDGE_MM = CELL_WIDTH_MM / 2

# --- MEDIA LIBRARY ---
MEDIA_DIR = os.path.join(os.path.dirname(__file__), "..", "media_library")
os.makedirs(MEDIA_DIR, exist_ok=True)

# --- CHARACTER PRESETS ---
PRESETS_FILE = os.path.join(os.path.dirname(__file__), "..", "character_presets.json")

# --- DRAWING ---
DEFAULT_FADE_DURATION_SEC = 7.0
DRAWING_UPLOAD_DIR = os.path.join(os.path.dirname(__file__), "..", "uploads")
BACKGROUND_IMAGE_DIR = os.path.join(os.path.dirname(__file__), "..", "backgrounds")

DRAWING_BRUSH_PRESETS = {
    "thin": 2,
    "normal": 4,
    "thick": 8,
    "xthick": 14,
    "highlight": 22,
}

DRAWING_PATTERN_PRESETS = ["solid", "dashed", "dotted", "crosshatch"]


@dataclass
class InventoryItem:
    name: str
    quantity: int = 1
    weight_lb: float = 0.0
    description: str = ""
    equipped: bool = False
    # Compendium link: "weapon:longsword", "armor:chain-mail", "item:bag-of-holding" ("" = free text item)
    ref: str = ""


@dataclass
class AbilityScore:
    name: str
    score: int = 10
    modifier: int = 0

    def __post_init__(self):
        self.modifier = (self.score - 10) // 2


@dataclass
class CharacterSheet:
    marker_id: int
    name: str
    char_type: str = "pc"
    hp: int = 10
    max_hp: int = 10
    temp_hp: int = 0
    ac: int = 10
    speed_ft: int = 30
    level: int = 1
    char_class: str = ""
    race: str = ""
    alignment: str = ""
    xp: int = 0
    proficiency_bonus: int = 2
    inspiration: bool = False

    strength: int = 10
    dexterity: int = 10
    constitution: int = 10
    intelligence: int = 10
    wisdom: int = 10
    charisma: int = 10

    saving_throws: dict[str, bool] = field(default_factory=lambda: {
        "STR": False, "DEX": False, "CON": False,
        "INT": False, "WIS": False, "CHA": False,
    })
    skills: dict[str, int] = field(default_factory=dict)

    conditions: list[str] = field(default_factory=list)
    notes: str = ""
    backstory: str = ""

    inventory: list[InventoryItem] = field(default_factory=list)
    abilities: list[str] = field(default_factory=list)
    spells: list[str] = field(default_factory=list)

    color: Tuple[int, int, int] = (200, 200, 200)
    grid_col: int = 0
    grid_row: int = 0
    # Footprint of the creature in 5ft grid cells (Small=0.5, Medium=1, Large=2, Huge=3, Gargantuan=4).
    size_cells: float = 1.0

    # ---- rules automation (filled from the compendium; all optional) ----
    monster_id: str = ""            # compendium monster this creature was spawned from
    class_id: str = ""              # compendium class id ("wizard") for slots and features
    subclass: str = ""
    init_bonus: int = 0             # initiative bonus on top of the Dex modifier
    save_bonus: dict[str, int] = field(default_factory=dict)  # explicit save totals, e.g. {"dex": 5}
    resistances: list[str] = field(default_factory=list)      # damage types: "fire", "cold", ...
    vulnerabilities: list[str] = field(default_factory=list)
    immunities: list[str] = field(default_factory=list)
    condition_immunities: list[str] = field(default_factory=list)
    actions: list[dict] = field(default_factory=list)         # structured monster/custom actions
    spell_ids: list[str] = field(default_factory=list)        # compendium spells known/prepared
    spell_ability: str = ""                                   # "int" / "wis" / "cha"
    slots_used: list[int] = field(default_factory=lambda: [0] * 9)
    concentration: str = ""                                   # spell id being concentrated on
    death_saves: dict[str, int] = field(default_factory=lambda: {"s": 0, "f": 0})
    cr: float = 0.0
    player_name: str = ""                                     # who plays this PC (phone app)

    def get_modifier(self, score: int) -> int:
        return (score - 10) // 2


@dataclass
class MiniatureProfile:
    marker_id: int
    name: str
    color: Tuple[int, int, int] = (255, 255, 255)
    size_mm: float = 30.0


MINIATURE_REGISTRY: dict[int, MiniatureProfile] = {
    0: MiniatureProfile(0, "Fighter", (220, 50, 50)),
    1: MiniatureProfile(1, "Wizard", (50, 50, 220)),
    2: MiniatureProfile(2, "Rogue", (50, 200, 50)),
    3: MiniatureProfile(3, "Cleric", (220, 220, 50)),
    4: MiniatureProfile(4, "Dragon", (180, 50, 180)),
    5: MiniatureProfile(5, "Goblin A", (100, 180, 100)),
    6: MiniatureProfile(6, "Goblin B", (100, 180, 100)),
    7: MiniatureProfile(7, "Goblin C", (100, 180, 100)),
}


@dataclass
class PlacedImage:
    """An image/GIF placed on the map. Supports layers, opacity, scaling."""
    image_id: int
    filename: str
    x_norm: float = 0.5
    y_norm: float = 0.5
    width_norm: float = 0.1
    height_norm: float = 0.1
    rotation_deg: float = 0.0
    is_visible: bool = False
    is_bg_replacement: bool = False
    opacity: float = 1.0
    z_order: int = 0
    scale: float = 1.0


@dataclass
class VisibleRegion:
    """Defines which part of the table the players see (the projector shows only this)."""
    col_start: int = 4
    row_start: int = 2
    col_end: int = 20
    row_end: int = 14

    def contains(self, col: int, row: int) -> bool:
        return self.col_start <= col < self.col_end and self.row_start <= row < self.row_end
