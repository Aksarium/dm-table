"""Headless checks for the CNC pickup/release sequence using the simulated gantry.

Run from the project folder:  python tests/test_cnc_sim.py
"""
import math
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
sys.path.insert(0, ROOT)

import cnc.cnc_driver as drv
drv.SIM_SPEEDUP = 40.0
drv.SERVO_SETTLE_TIME_SEC = 0.2
drv.MAGNET_HOLD_SEC = 0.6

from fastapi.testclient import TestClient
from config.settings import CharacterSheet
from core.state_bus import StateBus
from core.coordinates import CoordinateTransformer
from dashboard.master_dashboard import DashboardServer

failures = []


def check(cond, msg):
    print(("PASS " if cond else "FAIL ") + msg)
    if not cond:
        failures.append(msg)


def make(sim=True):
    bus = StateBus()
    cnc = drv.CNCDriver(bus)
    sent = []
    if sim:
        cnc.connect_simulator()
        orig = cnc._sim.command
        cnc._sim.command = lambda c: (sent.append(c), orig(c))[1]
        cnc.start()
    for mid, x, y, th in [(0, 125, 125, 0.0), (1, 425, 225, 90.0), (2, 275, 125, 0.0)]:
        bus.add_character(CharacterSheet(marker_id=mid, name=f"T{mid}"))
        bus.update_miniature(mid, x, y, th)
    return bus, cnc, sent


def wait_idle(cnc, timeout=20):
    t0 = time.time()
    while time.time() - t0 < timeout:
        st = cnc.status()
        if not st.get("queue") and st.get("phase") in ("idle", "holding"):
            return True
        time.sleep(0.02)
    return False


def pos(bus, mid):
    m = bus.get_miniature(mid)
    return m.x_mm, m.y_mm, m.theta_deg


# 1. single move: token ends at target, magnet holds, then auto-releases
bus, cnc, sent = make()
cnc.move_and_rotate_mini(0, 625, 425, None)
check(wait_idle(cnc), "move finishes")
x, y, th = pos(bus, 0)
check(math.hypot(x - 625, y - 425) < 1, f"token 0 at target (got {x:.1f},{y:.1f})")
check(cnc.held_mini == 0 and bus.magnetic_head_engaged, "magnet keeps holding token 0 right after the move")
time.sleep(1.2)
check(cnc.held_mini is None and not bus.magnetic_head_engaged, "hold expires -> magnet released")

# 2. switch tokens: A is dropped, head travels down to B, B moves, A stays put
bus, cnc, sent = make()
cnc.move_and_rotate_mini(0, 625, 425, None)
cnc.move_and_rotate_mini(1, 825, 525, None)
check(wait_idle(cnc), "two queued moves finish")
ax, ay, _ = pos(bus, 0)
bx, by, _ = pos(bus, 1)
check(math.hypot(ax - 625, ay - 425) < 1, f"token 0 stays where it was dropped (got {ax:.1f},{ay:.1f})")
check(math.hypot(bx - 825, by - 525) < 1, f"token 1 reaches its target (got {bx:.1f},{by:.1f})")
i_rel = max(i for i, c in enumerate(sent) if c.startswith("M3 S0") and i < next(j for j, c2 in enumerate(sent) if "X425.00 Y225.00" in c2))
i_travel = next(j for j, c in enumerate(sent) if "X425.00 Y225.00" in c)
i_up = next(j for j, c in enumerate(sent) if j > i_travel and c.startswith("M3 S1000"))
check(i_rel < i_travel < i_up, "order: drop head -> travel to token 1 -> raise head")
travel_cmd = sent[i_travel]
check("Z" in travel_cmd, f"travel pre-rotates the plate in the same move ({travel_cmd})")
check(cnc.held_mini == 1, "now holding token 1, not token 0")

# 3. follow-up nudges on the held token skip re-pickup
ups_before = sum(c.startswith("M3 S1000") for c in sent)
cnc.move_and_rotate_mini(1, 850, 525, None, kind="nudge")
cnc.move_and_rotate_mini(1, 875, 525, None, kind="nudge")
check(wait_idle(cnc), "nudges finish")
ups_after = sum(c.startswith("M3 S1000") for c in sent)
check(ups_after == ups_before, f"no extra pickups while holding ({ups_after - ups_before} extra)")

# 4. rotation takes the short way round (350 -> 10 is +20, not -340)
bus, cnc, sent = make()
bus.update_miniature(2, 275, 125, 350.0)
cnc.move_and_rotate_mini(2, 275, 125, 350.0)
wait_idle(cnc)
before = cnc.plate_angle_deg
cnc.move_and_rotate_mini(2, 275, 125, 10.0)
wait_idle(cnc)
check(abs((cnc.plate_angle_deg - before) - 20.0) < 0.6, f"plate turned {cnc.plate_angle_deg - before:+.1f} deg (want +20)")
check(abs(pos(bus, 2)[2] - 10.0) < 0.6, f"token faces 10 deg (got {pos(bus, 2)[2]:.1f})")
rot_cmds = [c for c in sent if c.startswith("G1 Z")]
check(bool(rot_cmds) and not any(c.startswith("G1 A") for c in sent), "rotation uses the Z axis (Uno CNC shield), not A")

# 5. path goes around a token sitting on the straight line
bus, cnc, sent = make()
bus.update_miniature(2, 375, 125, 0.0)   # blocker between 0 (125,125) and the target
cnc.move_and_rotate_mini(0, 625, 125, None)
wait_idle(cnc)
path = [c for c in sent if c.startswith("G1 X") and "Z" not in c]
min_d = 1e9
for c in path:
    parts = dict((w[0], float(w[1:])) for w in c.split()[1:])
    min_d = min(min_d, math.hypot(parts["X"] - 375, parts["Y"] - 125))
check(len(path) >= 2, f"drag uses {len(path)} waypoints (detour)")
check(pos(bus, 2)[:2] == (375, 125), "blocker token was not touched")

# 6. dashboard API
bus, cnc, sent = make(sim=False)
dash = DashboardServer(bus, CoordinateTransformer(), cnc)
client = TestClient(dash.app)
html = client.get("/").text
check("\u00e2\u20ac" not in html, "index page has no mojibake")
r = client.post("/api/move", json={"mini_id": 0, "target_col": 5, "target_row": 5})
check(r.status_code == 503 and "offline" in r.json().get("error", ""), "move with magnet offline -> clear 503 error")
r = client.post("/api/device/reconnect", json={"device": "cnc_sim"})
check(r.json().get("status") == "connected", "simulator can be started from the dashboard")
st = client.get("/api/state").json()
check(st["cnc"]["simulated"] and st["cnc"]["connected"], "state reports simulated CNC")
r = client.post("/api/move", json={"mini_id": 4, "x_mm": 100, "y_mm": 100})
time.sleep(0.5)
check(cnc.status().get("warning", "").startswith("Move failed"), "moving an unknown token reports a warning")
r = client.post("/api/move", json={"mini_id": 0, "x_mm": 600, "y_mm": 400})
check(r.json()["status"] == "queued", "move queued with x_mm/y_mm")
wait_idle(cnc)
x, y, th = pos(bus, 0)
check(math.hypot(x - 600, y - 400) < 1 and abs(th - 0.0) < 0.1, "move keeps facing (no reset to 0 deg)")
r = client.post("/api/mini/move_virtual", json={"marker_id": 1, "x_mm": 500, "y_mm": 300})
check(bus.get_miniature(1).manual_position and pos(bus, 1)[:2] == (500, 300), "virtual move sets position + freezes tracking")

# 7. E-STOP cancels queued jobs and drops the head
cnc.move_and_rotate_mini(0, 100, 700, None)
cnc.move_and_rotate_mini(2, 1100, 700, None)
time.sleep(0.05)
client.post("/api/cnc/estop")
time.sleep(0.4)
st = cnc.status()
check(not bus.magnetic_head_engaged, "E-STOP drops the magnet")
check(len(st.get("queue", [])) == 0, "E-STOP empties the queue")
check(st.get("phase") == "stopped", "phase shows stopped")

print()
print("ALL PASSED" if not failures else f"{len(failures)} FAILED")
os._exit(0 if not failures else 1)
