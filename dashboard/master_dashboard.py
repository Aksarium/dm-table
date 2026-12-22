"""
DM Dashboard: FastAPI web server with drawing engine, image terrain, full character sheets.
Optimized for iOS/Android/PC touch and mouse input.
"""
import base64
import io
import json
import math
import os
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional

import uvicorn
from fastapi import FastAPI, File, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from config.settings import (
    BACKGROUND_IMAGE_DIR,
    CELL_HEIGHT_MM,
    CELL_WIDTH_MM,
    CharacterSheet,
    DASHBOARD_HOST,
    DASHBOARD_PORT,
    DEFAULT_FADE_DURATION_SEC,
    GRID_COLS,
    GRID_ROWS,
    InventoryItem,
    MINIATURE_REGISTRY,
    MEDIA_DIR,
    NUDGE_MM,
    PRESETS_FILE,
    PROJECTOR_HEIGHT,
    PROJECTOR_WIDTH,
    ROTATION_NUDGE_DEG,
    TABLE_HEIGHT_MM,
    TABLE_WIDTH_MM,
)
from core.coordinates import CoordinateTransformer
from game.sheet import AUTOMATION_KEYS, sheet_to_dict
from dashboard.game_routes import setup_game
from core.state_bus import ActiveEffect, Aura, DrawingStroke, StateBus
from cnc.cnc_driver import CNCDriver


class DashboardServer:

    def __init__(
        self,
        state_bus: StateBus,
        transformer: CoordinateTransformer,
        cnc_driver: CNCDriver,
    ):
        self.state_bus = state_bus
        self.transformer = transformer
        self.cnc_driver = cnc_driver

        self._presets_cache = None
        self.app = FastAPI(title="D&D Table Dashboard")

        @self.app.middleware("http")
        async def revalidate_ui_files(request: Request, call_next):
            # Make browsers/tablets re-check the page, JS and CSS every time (cheap ETag check on
            # the LAN) so an updated dashboard shows up without clearing the browser cache.
            response = await call_next(request)
            path = request.url.path
            if path == "/" or path.startswith("/static/"):
                response.headers["Cache-Control"] = "no-cache"
            return response

        self.game = None
        self.game_view = None
        setup_game(self)                  # compendium, combat tracker and the phone player app
        self._setup_routes()
        self._thread: Optional[threading.Thread] = None

    def _load_presets(self) -> dict:
        try:
            mtime = os.path.getmtime(PRESETS_FILE)
            if self._presets_cache is None or self._presets_cache[0] != mtime:
                with open(PRESETS_FILE, "r", encoding="utf-8") as f:
                    self._presets_cache = (mtime, json.load(f))
            return json.loads(json.dumps(self._presets_cache[1]))
        except Exception:
            return {"presets": []}

    def _save_presets(self, data: dict):
        tmp = PRESETS_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
        os.replace(tmp, PRESETS_FILE)

    def _next_free_marker(self) -> int:
        taken = set(self.state_bus.characters.keys())
        for i in range(50):
            if i not in taken:
                return i
        return 0

    def _preset_summary(self, p: dict) -> dict:
        sheet = p.get("sheet", {})
        return {
            "name": p.get("name", "Untitled"),
            "category": p.get("category", "enemy"),
            "char_class": sheet.get("char_class", ""),
            "hp": sheet.get("hp", 10),
            "ac": sheet.get("ac", 10),
            "size_cells": sheet.get("size_cells", 1.0),
            "color": list(sheet.get("color", [200, 200, 200])),
            "sheet": sheet,  # full stats, so the dashboard can edit a preset
        }

    def _cnc_or_error(self):
        """The CNC driver if it can take commands, else a JSONResponse explaining why not."""
        if self.cnc_driver is None or not self.cnc_driver.connected:
            return None, JSONResponse(
                {"error": "The magnet is offline. Connect the CNC, start the simulator, or switch to Map only.",
                 "code": "magnet_offline"},
                status_code=503)
        return self.cnc_driver, None

    @staticmethod
    def _target_mm(data: dict) -> tuple[float, float]:
        """Target centre in mm: explicit x_mm/y_mm (lets 2x2 tokens sit on grid corners),
        else the centre of grid_col/grid_row (or target_col/target_row)."""
        if "x_mm" in data and "y_mm" in data:
            x = float(data["x_mm"])
            y = float(data["y_mm"])
        else:
            col = int(data.get("grid_col", data.get("target_col", 0)))
            row = int(data.get("grid_row", data.get("target_row", 0)))
            x = (col + 0.5) * CELL_WIDTH_MM
            y = (row + 0.5) * CELL_HEIGHT_MM
        return (max(0.0, min(x, GRID_COLS * CELL_WIDTH_MM)),
                max(0.0, min(y, GRID_ROWS * CELL_HEIGHT_MM)))

    def _cnc_state(self) -> dict:
        st = self.state_bus.get_cnc_status()
        hold_until = st.pop("hold_until", None)
        st["hold_left"] = round(max(0.0, hold_until - time.time()), 1) if hold_until else 0.0
        st.setdefault("connected", False)
        st.setdefault("simulated", False)
        st.setdefault("queue", [])
        st.setdefault("path", [])
        st["engaged"] = self.state_bus.magnetic_head_engaged
        return st

    def _setup_routes(self):

        @self.app.get("/", response_class=HTMLResponse)
        async def index():
            template_path = Path(__file__).parent / "templates" / "dashboard.html"
            return HTMLResponse(content=template_path.read_text(encoding="utf-8"))

        @self.app.get("/manifest.json")
        async def manifest():
            return JSONResponse({
                "name": "Aksarium DM Table",
                "short_name": "Aksarium",
                "start_url": "/",
                "display": "standalone",
                "background_color": "#14231d",
                "theme_color": "#1a2d26",
                "icons": [
                    {"src": "/static/icons/icon-192.png", "sizes": "192x192", "type": "image/png"},
                    {"src": "/static/icons/icon-512.png", "sizes": "512x512", "type": "image/png"},
                ],
            })

        @self.app.get("/api/state")
        async def get_state():
            minis = self.state_bus.get_all_miniatures()
            characters = self.state_bus.get_all_characters()
            now = time.time()
            on_camera = set(self.state_bus.get_visible_markers())

            mini_data = {}
            for mid, m in minis.items():
                char_sheet = characters.get(mid)
                profile = MINIATURE_REGISTRY.get(mid)

                entry = {
                    "id": mid,
                    "x_mm": round(m.x_mm, 1),
                    "y_mm": round(m.y_mm, 1),
                    "theta_deg": round(m.theta_deg, 1),
                    "grid_col": int(m.x_mm / CELL_WIDTH_MM),
                    "grid_row": int(m.y_mm / CELL_HEIGHT_MM),
                    # Only the webcam counts as "seen"; placing a token by hand also touches last_seen.
                    "seen": mid in on_camera and now - m.last_seen < 2.0,
                    "manual": m.manual_position,
                }

                if char_sheet:
                    size_cells = char_sheet.size_cells
                    entry.update({
                        "name": char_sheet.name,
                        "color": list(char_sheet.color),
                        "char_type": char_sheet.char_type,
                        "hp": char_sheet.hp,
                        "max_hp": char_sheet.max_hp,
                        "temp_hp": char_sheet.temp_hp,
                        "ac": char_sheet.ac,
                        "conditions": char_sheet.conditions,
                        "size_cells": size_cells,
                    })
                elif profile:
                    size_cells = max(1.0, profile.size_mm / CELL_WIDTH_MM)
                    entry.update({
                        "name": profile.name,
                        "color": list(profile.color),
                        "char_type": "unassigned",
                        "hp": None, "max_hp": None, "ac": None,
                        "size_cells": size_cells,
                    })
                else:
                    size_cells = 1.0
                    entry.update({
                        "name": f"ID{mid}",
                        "color": [200, 200, 200],
                        "char_type": "unassigned",
                        "hp": None, "max_hp": None, "ac": None,
                        "size_cells": size_cells,
                    })
                mini_data[str(mid)] = entry

            strokes_data = []
            for s in self.state_bus.get_active_strokes():
                strokes_data.append({
                    "id": s.stroke_id,
                    "points": s.points,
                    "color": s.color,
                    "width": s.width,
                    "pattern": s.pattern,
                    "fade_duration": s.fade_duration,
                    "fade_progress": s.fade_progress,
                    "is_eraser": s.is_eraser,
                    "created_time": s.created_time,
                    "fade_paused": s.fade_paused,
                    "fade_pause_time": s.fade_pause_time,
                    "fade_accum": s.fade_accum,
                })

            char_roster = {str(mid): sheet_to_dict(cs) for mid, cs in characters.items()}

            return JSONResponse({
                "miniatures": mini_data,
                "characters": char_roster,
                "strokes": strokes_data,
                "draw_scale": min(PROJECTOR_WIDTH / TABLE_WIDTH_MM,
                                  PROJECTOR_HEIGHT / TABLE_HEIGHT_MM) * 0.3,
                "projector_width": PROJECTOR_WIDTH,
                "placed_images": [
                    {
                        "id": img.image_id, "filename": img.filename,
                        "x": img.x_norm, "y": img.y_norm,
                        "w": img.width_norm, "h": img.height_norm,
                        "rotation": img.rotation_deg,
                        "is_visible": img.is_visible,
                        "opacity": img.opacity,
                        "z_order": img.z_order,
                        "scale": img.scale,
                    }
                    for img in self.state_bus.get_placed_images()
                ],
                "visible_region": {
                    "col_start": vr.col_start, "row_start": vr.row_start,
                    "col_end": vr.col_end, "row_end": vr.row_end,
                } if (vr := self.state_bus.get_visible_region()) else None,
                "media_files": self._list_media_files(),
                "has_background": self.state_bus.get_background_image() is not None,
                "cnc_busy": self.state_bus.cnc_busy,
                "cnc": self._cnc_state(),
                "magnetic_head_engaged": self.state_bus.magnetic_head_engaged,
                "devices": self.state_bus.get_device_status(),
                "grid": {
                    "cols": GRID_COLS, "rows": GRID_ROWS,
                    "cell_width_mm": CELL_WIDTH_MM,
                    "cell_height_mm": CELL_HEIGHT_MM,
                },
                "active_effects": [
                    {
                        "type": e.effect_type, "source": e.source_mini_id,
                        "target_x": e.target_x_mm, "target_y": e.target_y_mm,
                        "params": e.params,
                        "remaining": max(0, e.duration - (now - e.start_time)),
                    }
                    for e in self.state_bus.get_active_effects()
                ],
                "auras": [
                    {
                        "id": a.aura_id, "mini_id": a.mini_id,
                        "kind": a.kind, "color": list(a.color),
                        "radius_mult": a.radius_mult,
                    }
                    for a in self.state_bus.get_auras()
                ],
                "visible_markers": self.state_bus.get_visible_markers(),
                "presets": [self._preset_summary(p) for p in self._load_presets().get("presets", [])],
                "fade_hold": self.state_bus.fade_hold,
                "game": self.game_view(for_dm=True) if self.game_view else None,
            })

        @self.app.get("/api/background")
        async def get_background():
            data = self.state_bus.get_background_image()
            if data is None:
                return Response(status_code=404)
            return Response(content=data, media_type="image/png")

        @self.app.post("/api/background/upload")
        async def upload_background(file: UploadFile = File(...)):
            os.makedirs(BACKGROUND_IMAGE_DIR, exist_ok=True)
            content = await file.read()
            ext = Path(file.filename).suffix or ".png"
            filename = f"bg_{int(time.time())}{ext}"
            filepath = os.path.join(BACKGROUND_IMAGE_DIR, filename)
            with open(filepath, "wb") as f:
                f.write(content)
            self.state_bus.set_background_image(filepath, content)
            return JSONResponse({"status": "uploaded", "filename": filename})

        @self.app.post("/api/background/clear")
        async def clear_background():
            self.state_bus.set_background_image(None, None)
            return JSONResponse({"status": "cleared"})

        @self.app.post("/api/stroke/add")
        async def add_stroke(request: Request):
            data = await request.json()
            stroke = DrawingStroke(
                stroke_id=0,
                points=data["points"],
                color=data.get("color", "#ff0000"),
                width=float(data.get("width", 4.0)),
                pattern=data.get("pattern", "solid"),
                fade_duration=float(data.get("fade_duration", 0)),
                is_eraser=data.get("is_eraser", False),
                fade_paused=bool(data.get("fade_paused", False)),
            )
            sid = self.state_bus.add_stroke(stroke)
            return JSONResponse({"status": "added", "stroke_id": sid})

        @self.app.post("/api/fade_hold")
        async def set_fade_hold(request: Request):
            data = await request.json()
            self.state_bus.set_fade_hold(bool(data.get("hold", False)))
            return JSONResponse({"status": "ok", "hold": self.state_bus.fade_hold})

        @self.app.post("/api/stroke/remove")
        async def remove_stroke(request: Request):
            data = await request.json()
            self.state_bus.remove_stroke(int(data["stroke_id"]))
            return JSONResponse({"status": "removed"})

        @self.app.post("/api/stroke/append")
        async def append_stroke(request: Request):
            data = await request.json()
            self.state_bus.append_stroke_points(int(data["stroke_id"]), data["points"])
            return JSONResponse({"status": "appended"})

        @self.app.post("/api/stroke/clear")
        async def clear_strokes():
            self.state_bus.clear_all_strokes()
            return JSONResponse({"status": "cleared"})

        @self.app.post("/api/move")
        async def move_miniature(request: Request):
            data = await request.json()
            cnc, err = self._cnc_or_error()
            if err:
                return err
            mini_id = int(data["mini_id"])
            target_x, target_y = self._target_mm(data)
            # Keep the token's facing unless a new one is asked for.
            target_theta = data.get("target_theta_deg")
            target_theta = float(target_theta) if target_theta is not None else None
            job = cnc.move_and_rotate_mini(mini_id, target_x, target_y, target_theta, kind="move")
            return JSONResponse({"status": "queued", "mini_id": mini_id, "job_id": job})

        @self.app.post("/api/nudge")
        async def nudge_miniature(request: Request):
            data = await request.json()
            mini_id = int(data["mini_id"])
            direction = data["direction"]
            step = data.get("step", "full")
            cnc, err = self._cnc_or_error()
            if err:
                return err
            mini_state = self.state_bus.get_miniature(mini_id)
            if mini_state is None:
                return JSONResponse({"error": "Miniature not tracked", "code": "not_tracked"}, status_code=404)
            dist = NUDGE_MM if step == "full" else NUDGE_MM / 2
            dx, dy = {"up": (0, -dist), "down": (0, dist), "left": (-dist, 0), "right": (dist, 0)}.get(direction, (0, 0))
            new_x = max(0, min(mini_state.x_mm + dx, GRID_COLS * CELL_WIDTH_MM))
            new_y = max(0, min(mini_state.y_mm + dy, GRID_ROWS * CELL_HEIGHT_MM))
            job = cnc.move_and_rotate_mini(mini_id, new_x, new_y, None, kind="nudge")
            return JSONResponse({"status": "queued", "mini_id": mini_id, "job_id": job})

        @self.app.post("/api/rotate")
        async def rotate_miniature(request: Request):
            data = await request.json()
            mini_id = int(data["mini_id"])
            direction = data["direction"]
            degrees = float(data.get("degrees", ROTATION_NUDGE_DEG))
            cnc, err = self._cnc_or_error()
            if err:
                return err
            mini_state = self.state_bus.get_miniature(mini_id)
            if mini_state is None:
                return JSONResponse({"error": "Miniature not tracked", "code": "not_tracked"}, status_code=404)
            new_theta = (mini_state.theta_deg + (degrees if direction == "right" else -degrees)) % 360
            job = cnc.move_and_rotate_mini(mini_id, mini_state.x_mm, mini_state.y_mm, new_theta, kind="rotate")
            return JSONResponse({"status": "queued", "mini_id": mini_id, "job_id": job})

        @self.app.post("/api/face_target")
        async def face_target(request: Request):
            data = await request.json()
            mini_id = int(data["mini_id"])
            mini_state = self.state_bus.get_miniature(mini_id)
            if mini_state is None:
                return JSONResponse({"error": "Not found"}, status_code=404)
            if "target_mini_id" in data:
                target_state = self.state_bus.get_miniature(int(data["target_mini_id"]))
                if target_state is None:
                    return JSONResponse({"error": "Target not found"}, status_code=404)
                tx, ty = target_state.x_mm, target_state.y_mm
            else:
                tx, ty = float(data["target_x_mm"]), float(data["target_y_mm"])
            theta = CoordinateTransformer.angle_between_points(mini_state.x_mm, mini_state.y_mm, tx, ty)
            if data.get("virtual"):
                self.state_bus.set_manual_position(mini_id, theta_deg=theta)
                return JSONResponse({"status": "ok", "mini_id": mini_id, "theta_deg": theta})
            cnc, err = self._cnc_or_error()
            if err:
                return err
            job = cnc.move_and_rotate_mini(mini_id, mini_state.x_mm, mini_state.y_mm, theta, kind="face")
            return JSONResponse({"status": "queued", "mini_id": mini_id, "job_id": job})

        @self.app.post("/api/effect")
        async def trigger_effect(request: Request):
            data = await request.json()
            source_id = int(data["source_mini_id"])
            source_state = self.state_bus.get_miniature(source_id)
            if source_state is None:
                return JSONResponse({"error": "Source not found"}, status_code=404)
            params = data.get("params", {})
            # Where the effect starts (circle: its centre) and which way it points (cone/line).
            ox = float(data.get("origin_x_mm", source_state.x_mm))
            oy = float(data.get("origin_y_mm", source_state.y_mm))
            theta = float(data.get("theta_deg", source_state.theta_deg))
            params["source_theta_deg"] = theta
            if data["effect_type"] == "line":
                length = float(params.get("length_mm", 300.0))
                params["end_x_mm"] = ox + length * math.cos(math.radians(theta))
                params["end_y_mm"] = oy + length * math.sin(math.radians(theta))
            effect = ActiveEffect(
                effect_type=data["effect_type"], source_mini_id=source_id,
                target_x_mm=ox, target_y_mm=oy,
                params=params, duration=float(data.get("duration", 3.0)),
            )
            self.state_bus.add_effect(effect)
            return JSONResponse({"status": "triggered"})

        @self.app.post("/api/aura")
        async def add_aura(request: Request):
            data = await request.json()
            mini_id = int(data["mini_id"])
            mini_state = self.state_bus.get_miniature(mini_id)
            if mini_state is None:
                return JSONResponse({"error": "Miniature not found"}, status_code=404)
            aura = Aura(
                mini_id=mini_id,
                kind=data.get("kind", "buff"),
                color=tuple(data.get("color", [255, 215, 90])),
                radius_mult=float(data.get("radius_mult", 2.0)),
            )
            aura_id = self.state_bus.add_aura(aura)
            return JSONResponse({"status": "added", "aura_id": aura_id})

        @self.app.post("/api/aura/remove")
        async def remove_aura(request: Request):
            data = await request.json()
            self.state_bus.remove_aura(int(data["aura_id"]))
            return JSONResponse({"status": "removed"})

        @self.app.get("/api/camera_frame")
        async def camera_frame():
            vision = getattr(self, "vision", None)
            if vision is None:
                return Response(status_code=404)
            jpg = vision.get_frame_jpeg()
            if jpg is None:
                return Response(status_code=404)
            return Response(content=jpg, media_type="image/jpeg")

        @self.app.post("/api/mini/place")
        async def place_mini(request: Request):
            """Virtually place a marker miniature at a grid cell (center square)."""
            data = await request.json()
            mid = int(data["marker_id"])
            x, y = self._target_mm(data)
            theta = float(data.get("theta_deg", 0.0))
            self.state_bus.update_miniature(mid, x, y, theta)
            return JSONResponse({"status": "placed", "marker_id": mid,
                                 "grid_col": int(x / CELL_WIDTH_MM), "grid_row": int(y / CELL_HEIGHT_MM)})

        @self.app.post("/api/mini/move_virtual")
        async def move_virtual(request: Request):
            """Move a miniature on the map WITHOUT commanding the physical magnet.
            Sets the position in software and freezes camera tracking until re-enabled."""
            data = await request.json()
            mid = int(data["marker_id"])
            x, y = self._target_mm(data)
            cur = self.state_bus.get_miniature(mid)
            theta = float(data.get("theta_deg", cur.theta_deg if cur else 0.0))
            self.state_bus.set_manual_position(mid, x_mm=x, y_mm=y, theta_deg=theta)
            return JSONResponse({"status": "ok", "marker_id": mid,
                                 "grid_col": int(x / CELL_WIDTH_MM), "grid_row": int(y / CELL_HEIGHT_MM)})

        @self.app.post("/api/mini/nudge_virtual")
        async def nudge_virtual(request: Request):
            data = await request.json()
            mid = int(data["mini_id"])
            direction = data["direction"]
            step = data.get("step", "full")
            mini_state = self.state_bus.get_miniature(mid)
            if mini_state is None:
                return JSONResponse({"error": "Miniature not tracked", "code": "not_tracked"}, status_code=404)
            dist = NUDGE_MM if step == "full" else NUDGE_MM / 2
            dx, dy = {"up": (0, -dist), "down": (0, dist), "left": (-dist, 0), "right": (dist, 0)}.get(direction, (0, 0))
            new_x = max(0, min(mini_state.x_mm + dx, GRID_COLS * CELL_WIDTH_MM))
            new_y = max(0, min(mini_state.y_mm + dy, GRID_ROWS * CELL_HEIGHT_MM))
            self.state_bus.set_manual_position(mid, x_mm=new_x, y_mm=new_y)
            return JSONResponse({"status": "ok", "mini_id": mid})

        @self.app.post("/api/mini/rotate_virtual")
        async def rotate_virtual(request: Request):
            data = await request.json()
            mid = int(data["mini_id"])
            direction = data["direction"]
            degrees = float(data.get("degrees", ROTATION_NUDGE_DEG))
            mini_state = self.state_bus.get_miniature(mid)
            if mini_state is None:
                return JSONResponse({"error": "Miniature not tracked", "code": "not_tracked"}, status_code=404)
            new_theta = (mini_state.theta_deg + (degrees if direction == "right" else -degrees)) % 360
            self.state_bus.set_manual_position(mid, theta_deg=new_theta)
            return JSONResponse({"status": "ok", "mini_id": mid})

        @self.app.post("/api/mini/tracking")
        async def set_tracking(request: Request):
            """Re-enable (or freeze) camera tracking for a miniature's position."""
            data = await request.json()
            mid = int(data["mini_id"])
            enabled = bool(data.get("enabled", True))
            if enabled:
                self.state_bus.clear_manual_position(mid)
            else:
                self.state_bus.set_manual_position(mid)
            return JSONResponse({"status": "ok", "mini_id": mid, "tracking": enabled})

        @self.app.post("/api/presets/save")
        async def save_preset(request: Request):
            data = await request.json()
            name = str(data.get("name", "")).strip()
            if not name:
                return JSONResponse({"error": "Preset name required", "code": "preset_name_required"}, status_code=400)
            presets = self._load_presets()
            entry = {"name": name, "category": data.get("category", "enemy"), "sheet": data.get("sheet", {})}
            presets["presets"] = [p for p in presets.get("presets", []) if p.get("name") != name]
            presets["presets"].append(entry)
            self._save_presets(presets)
            return JSONResponse({"status": "saved", "preset": self._preset_summary(entry)})

        @self.app.post("/api/presets/delete")
        async def delete_preset(request: Request):
            data = await request.json()
            name = str(data.get("name", ""))
            presets = self._load_presets()
            presets["presets"] = [p for p in presets.get("presets", []) if p.get("name") != name]
            self._save_presets(presets)
            return JSONResponse({"status": "deleted"})

        @self.app.post("/api/presets/load")
        async def load_preset(request: Request):
            data = await request.json()
            name = str(data.get("name", ""))
            presets = self._load_presets()
            preset = next((p for p in presets.get("presets", []) if p.get("name") == name), None)
            if preset is None:
                return JSONResponse({"error": "Preset not found"}, status_code=404)
            marker_id = int(data.get("marker_id", -1))
            if marker_id < 0:
                marker_id = self._next_free_marker()
            sheet = dict(preset.get("sheet", {}))
            sheet["marker_id"] = marker_id
            if "grid_col" in data:
                sheet["grid_col"] = int(data["grid_col"])
            if "grid_row" in data:
                sheet["grid_row"] = int(data["grid_row"])
            cs = self._build_sheet(sheet)
            self.state_bus.add_character(cs)
            if ("grid_col" in data and "grid_row" in data) or ("x_mm" in data and "y_mm" in data):
                x, y = self._target_mm(data)
                self.state_bus.update_miniature(marker_id, x, y, float(data.get("theta_deg", 0.0)))
            return JSONResponse({"status": "loaded", "marker_id": marker_id})

        @self.app.post("/api/character/add")
        async def add_character(request: Request):
            data = await request.json()
            sheet = self._build_sheet(data)
            self.state_bus.add_character(sheet)
            return JSONResponse({"status": "added", "marker_id": sheet.marker_id})

        @self.app.post("/api/character/update")
        async def update_character(request: Request):
            data = await request.json()
            marker_id = int(data["marker_id"])
            updates = {}
            simple_keys = [
                "name", "char_type", "hp", "max_hp", "temp_hp", "ac", "speed_ft",
                "level", "char_class", "race", "alignment", "xp", "proficiency_bonus",
                "inspiration", "strength", "dexterity", "constitution", "intelligence",
                "wisdom", "charisma", "saving_throws", "conditions", "notes",
                "backstory", "abilities", "spells", "grid_col", "grid_row",
                "size_cells", *AUTOMATION_KEYS,
            ]
            for key in simple_keys:
                if key in data:
                    updates[key] = data[key]
            if "color" in data:
                updates["color"] = tuple(data["color"])
            if "inventory" in data:
                updates["inventory"] = [
                    InventoryItem(**item) for item in data["inventory"]
                ]
            self.state_bus.update_character(marker_id, **updates)
            return JSONResponse({"status": "updated"})

        @self.app.post("/api/character/remove")
        async def remove_character(request: Request):
            data = await request.json()
            self.state_bus.remove_character(int(data["marker_id"]))
            return JSONResponse({"status": "removed"})

        @self.app.post("/api/character/damage")
        async def damage_characters(request: Request):
            """Apply damage (positive) or healing (negative) to several characters.
            Damage uses up temporary HP first; HP never goes below 0 or above max."""
            data = await request.json()
            results = []
            for hit in data.get("hits", []):
                mid = int(hit["marker_id"])
                amount = int(hit.get("amount", 0))
                cs = self.state_bus.get_character(mid)
                if cs is None:
                    continue
                hp, temp = cs.hp, cs.temp_hp
                if amount >= 0:
                    absorbed = min(temp, amount)
                    temp -= absorbed
                    hp = max(0, hp - (amount - absorbed))
                else:
                    hp = min(cs.max_hp, hp - amount)
                self.state_bus.update_character(mid, hp=hp, temp_hp=temp)
                results.append({"marker_id": mid, "hp": hp, "temp_hp": temp, "max_hp": cs.max_hp})
            return JSONResponse({"status": "applied", "results": results})

        @self.app.post("/api/cnc/home")
        async def home_cnc():
            cnc, err = self._cnc_or_error()
            if err:
                return err
            cnc.home()
            return JSONResponse({"status": "homing"})

        @self.app.post("/api/cnc/estop")
        async def emergency_stop():
            # Always accepted, even if the driver thinks it is offline.
            if self.cnc_driver is not None:
                self.cnc_driver.emergency_stop()
            return JSONResponse({"status": "emergency_stop"})

        @self.app.post("/api/cnc/engage")
        async def engage_head():
            cnc, err = self._cnc_or_error()
            if err:
                return err
            cnc.engage()
            return JSONResponse({"status": "engaged"})

        @self.app.post("/api/cnc/disengage")
        async def disengage_head():
            cnc, err = self._cnc_or_error()
            if err:
                return err
            cnc.disengage()
            return JSONResponse({"status": "released"})

        @self.app.post("/api/cnc/cancel")
        async def cancel_queue():
            if self.cnc_driver is None:
                return JSONResponse({"status": "cancelled", "dropped": 0})
            dropped = self.cnc_driver.cancel_pending()
            return JSONResponse({"status": "cancelled", "dropped": dropped})

        @self.app.post("/api/device/reconnect")
        async def reconnect_device(request: Request):
            data = await request.json()
            device = data.get("device")
            result = {"status": "no_change"}
            if device == "cnc" and self.cnc_driver is not None:
                if self.cnc_driver.connect():
                    self.cnc_driver.start()
                    self.state_bus.set_device_status("cnc", True)
                    result = {"status": "connected", "device": "cnc"}
                else:
                    result = {"status": "failed", "device": "cnc"}
            elif device == "cnc_sim" and self.cnc_driver is not None:
                self.cnc_driver.connect_simulator()
                self.cnc_driver.start()
                self.state_bus.set_device_status("cnc", True)
                result = {"status": "connected", "device": "cnc_sim"}
            return JSONResponse(result)

        @self.app.post("/api/media/upload")
        async def upload_media(file: UploadFile = File(...)):
            os.makedirs(MEDIA_DIR, exist_ok=True)
            content = await file.read()
            base = os.path.basename(file.filename or "image").replace(" ", "_")
            safe_name = f"media_{int(time.time())}_{base}"
            filepath = os.path.join(MEDIA_DIR, safe_name)
            with open(filepath, "wb") as f:
                f.write(content)
            return JSONResponse({"status": "uploaded", "filename": safe_name})

        @self.app.get("/api/media/{filename:path}")
        async def get_media(filename: str):
            filepath = self._media_path(filename)
            if filepath is None or not os.path.isfile(filepath):
                return Response(status_code=404)
            ext = Path(filename).suffix.lower().lstrip(".")
            mime = {"gif": "image/gif", "png": "image/png", "jpg": "image/jpeg",
                    "jpeg": "image/jpeg", "webp": "image/webp"}.get(ext, "application/octet-stream")
            with open(filepath, "rb") as f:
                return Response(content=f.read(), media_type=mime)

        @self.app.post("/api/media/delete")
        async def delete_media(request: Request):
            data = await request.json()
            filename = str(data["filename"])
            filepath = self._media_path(filename)
            # Only the user's own uploads can be deleted, never built-in scenery or anything outside.
            if filepath is None or os.path.dirname(filepath) != os.path.realpath(MEDIA_DIR):
                return JSONResponse({"error": "Not a library file", "code": "bad_media"}, status_code=400)
            if os.path.isfile(filepath):
                os.remove(filepath)
            return JSONResponse({"status": "deleted"})

        @self.app.post("/api/image/place")
        async def place_image(request: Request):
            data = await request.json()
            img = self.state_bus.add_placed_image(
                filename=data["filename"],
                x_norm=float(data["x"]), y_norm=float(data["y"]),
                width_norm=float(data.get("w", 0.1)),
                height_norm=float(data.get("h", 0.1)),
                rotation_deg=float(data.get("rotation", 0)),
                is_visible=bool(data.get("is_visible", False)),
            )
            return JSONResponse({"status": "placed", "image_id": img.image_id})

        @self.app.post("/api/image/update")
        async def update_image(request: Request):
            data = await request.json()
            updates = {}
            if "x" in data: updates["x_norm"] = float(data["x"])
            if "y" in data: updates["y_norm"] = float(data["y"])
            if "w" in data: updates["width_norm"] = float(data["w"])
            if "h" in data: updates["height_norm"] = float(data["h"])
            if "rotation" in data: updates["rotation_deg"] = float(data["rotation"])
            if "is_visible" in data: updates["is_visible"] = bool(data["is_visible"])
            if "opacity" in data: updates["opacity"] = float(data["opacity"])
            if "z_order" in data: updates["z_order"] = int(data["z_order"])
            if "scale" in data: updates["scale"] = float(data["scale"])
            self.state_bus.update_placed_image(int(data["image_id"]), **updates)
            return JSONResponse({"status": "updated"})

        @self.app.post("/api/image/remove")
        async def remove_image(request: Request):
            data = await request.json()
            self.state_bus.remove_placed_image(int(data["image_id"]))
            return JSONResponse({"status": "removed"})

        @self.app.post("/api/visible_region")
        async def set_visible_region(request: Request):
            data = await request.json()
            self.state_bus.set_visible_region(
                int(data["col_start"]), int(data["row_start"]),
                int(data["col_end"]), int(data["row_end"]),
            )
            return JSONResponse({"status": "updated"})

        static_path = Path(__file__).parent / "static"
        if static_path.exists():
            self.app.mount("/static", StaticFiles(directory=str(static_path)), name="static")

    @staticmethod
    def _media_path(filename: str) -> Optional[str]:
        """Resolve a media filename inside MEDIA_DIR; None if it tries to leave the folder."""
        root = os.path.realpath(MEDIA_DIR)
        path = os.path.realpath(os.path.join(root, filename))
        if os.path.commonpath([root, path]) != root:
            return None
        return path

    def _list_media_files(self) -> list[dict]:
        files = []
        valid_ext = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp"}
        if os.path.exists(MEDIA_DIR):
            for name in os.listdir(MEDIA_DIR):
                if Path(name).suffix.lower() in valid_ext:
                    files.append(name)
        return sorted(files)

    @staticmethod
    def _build_sheet(data: dict) -> CharacterSheet:
        inventory = [
            InventoryItem(**item) for item in data.get("inventory", [])
        ]
        return CharacterSheet(
            marker_id=int(data["marker_id"]),
            name=data.get("name", f"Marker {data['marker_id']}"),
            char_type=data.get("char_type", "pc"),
            hp=int(data.get("hp", 10)),
            max_hp=int(data.get("max_hp", 10)),
            temp_hp=int(data.get("temp_hp", 0)),
            ac=int(data.get("ac", 10)),
            speed_ft=int(data.get("speed_ft", 30)),
            level=int(data.get("level", 1)),
            char_class=data.get("char_class", ""),
            race=data.get("race", ""),
            alignment=data.get("alignment", ""),
            xp=int(data.get("xp", 0)),
            proficiency_bonus=int(data.get("proficiency_bonus", 2)),
            inspiration=data.get("inspiration", False),
            strength=int(data.get("strength", 10)),
            dexterity=int(data.get("dexterity", 10)),
            constitution=int(data.get("constitution", 10)),
            intelligence=int(data.get("intelligence", 10)),
            wisdom=int(data.get("wisdom", 10)),
            charisma=int(data.get("charisma", 10)),
            saving_throws=data.get("saving_throws", {}),
            skills=data.get("skills", {}),
            conditions=data.get("conditions", []),
            notes=data.get("notes", ""),
            backstory=data.get("backstory", ""),
            inventory=inventory,
            abilities=data.get("abilities", []),
            spells=data.get("spells", []),
            color=tuple(data.get("color", [200, 200, 200])),
            grid_col=int(data.get("grid_col", 0)),
            grid_row=int(data.get("grid_row", 0)),
            size_cells=float(data.get("size_cells", 1.0)),
            **{k: data[k] for k in AUTOMATION_KEYS if k in data},
        )

    def start(self):
        @asynccontextmanager
        async def lifespan(app: FastAPI):
            yield
        self.app.router.lifespan_context = lifespan
        self._thread = threading.Thread(target=self._run_server, daemon=True)
        self._thread.start()
        print(f"[Dashboard] Running at http://{DASHBOARD_HOST}:{DASHBOARD_PORT}")

    def _run_server(self):
        uvicorn.run(self.app, host=DASHBOARD_HOST, port=DASHBOARD_PORT, log_level="warning")

    def stop(self):
        if self._thread:
            self._thread.join(timeout=2.0)
