"""Checks for the dashboard API: area damage, aimed effects, presets, scenery files, media path safety.

Run from the project folder:  python tests/test_dashboard_api.py
Uses a temporary presets file, so your real character_presets.json is not touched.
"""
import math
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
sys.path.insert(0, ROOT)

from fastapi.testclient import TestClient

import dashboard.master_dashboard as md
from config.settings import MEDIA_DIR, CharacterSheet
from core.state_bus import StateBus
from core.coordinates import CoordinateTransformer

tmpdir = tempfile.mkdtemp(prefix="aksarium_test_")
md.PRESETS_FILE = os.path.join(tmpdir, "presets.json")

failures = []


def check(cond, msg):
    print(("PASS " if cond else "FAIL ") + msg)
    if not cond:
        failures.append(msg)


bus = StateBus()
bus.add_character(CharacterSheet(marker_id=1, name="Elowen", hp=20, max_hp=20, temp_hp=5))
bus.add_character(CharacterSheet(marker_id=2, name="Pip", hp=18, max_hp=18))
bus.update_miniature(1, 125, 125, 0.0)
bus.update_miniature(2, 225, 125, 0.0)
client = TestClient(md.DashboardServer(bus, CoordinateTransformer(), None).app)

# --- area damage ---------------------------------------------------------------------------
r = client.post("/api/character/damage", json={"hits": [{"marker_id": 1, "amount": 8}, {"marker_id": 2, "amount": 50}, {"marker_id": 9, "amount": 5}]})
res = {x["marker_id"]: x for x in r.json()["results"]}
check(res[1]["temp_hp"] == 0 and res[1]["hp"] == 17, f"temp HP absorbs damage first (hp {res[1]['hp']}, temp {res[1]['temp_hp']})")
check(res[2]["hp"] == 0, "HP never drops below 0")
check(9 not in res, "tokens without a sheet are skipped")
client.post("/api/character/damage", json={"hits": [{"marker_id": 1, "amount": -10}]})
check(bus.get_character(1).hp == 20, "healing stops at max HP")

# --- aimed effects -----------------------------------------------------------------------------
client.post("/api/effect", json={"source_mini_id": 1, "effect_type": "line", "origin_x_mm": 125, "origin_y_mm": 125,
                                 "theta_deg": 90, "params": {"length_mm": 300, "width_mm": 50}})
eff = bus.get_active_effects()[-1]
check(abs(eff.params["end_x_mm"] - 125) < 0.01 and abs(eff.params["end_y_mm"] - 425) < 0.01,
      f"line points where it was aimed (end {eff.params['end_x_mm']:.0f},{eff.params['end_y_mm']:.0f})")
client.post("/api/effect", json={"source_mini_id": 1, "effect_type": "circle", "origin_x_mm": 600, "origin_y_mm": 400,
                                 "params": {"radius_mm": 200}})
eff = bus.get_active_effects()[-1]
check((eff.target_x_mm, eff.target_y_mm) == (600, 400), "circle lands on the chosen point, not on the caster")

# --- presets ---------------------------------------------------------------------------------------
r = client.post("/api/presets/save", json={"name": "", "sheet": {}})
check(r.status_code == 400 and r.json().get("code") == "preset_name_required", "empty preset name -> error code for translation")
client.post("/api/presets/save", json={"name": "Owlbear", "category": "enemy", "sheet": {"hp": 59, "max_hp": 59, "size_cells": 2}})
p = client.get("/api/state").json()["presets"][0]
check(p["sheet"]["hp"] == 59, "state includes the full preset sheet (for editing)")
r = client.post("/api/presets/load", json={"name": "Owlbear", "x_mm": 500, "y_mm": 300})
m = bus.get_miniature(r.json()["marker_id"])
check((m.x_mm, m.y_mm) == (500, 300), "a preset can spawn on a grid corner (x_mm/y_mm)")

# --- scenery files and media path safety -----------------------------------------------------------
r = client.get("/api/media/scenery/tree.png")
check(r.status_code == 200 and r.headers["content-type"] == "image/png", "built-in scenery images are served")
check(md.DashboardServer._media_path("../main.py") is None, "media paths cannot leave the media folder")
check(client.get("/api/media/%2E%2E/main.py").status_code == 404, "encoded ../ is refused")

outside = os.path.join(tmpdir, "do_not_delete.txt")
open(outside, "w").write("keep me")
rel = os.path.relpath(outside, MEDIA_DIR)
r = client.post("/api/media/delete", json={"filename": rel})
check(r.status_code == 400 and os.path.exists(outside), "delete refuses files outside the media folder")
r = client.post("/api/media/delete", json={"filename": "scenery/tree.png"})
check(r.status_code == 400 and os.path.exists(os.path.join(MEDIA_DIR, "scenery", "tree.png")), "built-in scenery cannot be deleted")

r = client.post("/api/move", json={"mini_id": 1, "x_mm": 100, "y_mm": 100})
check(r.status_code == 503 and r.json().get("code") == "magnet_offline", "magnet offline -> error code for translation")

print()
print("ALL PASSED" if not failures else f"{len(failures)} FAILED")
os._exit(0 if not failures else 1)
