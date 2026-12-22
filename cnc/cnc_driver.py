"""
CNC driver: Serial communication with Arduino running GRBL.
Handles XY movement, magnet-plate rotation, and servo-based magnetic head engage/disengage.

One job = one token command (move / nudge / rotate / face). Jobs run in order from a queue:

  1. RELEASE  — if the magnet is still holding a DIFFERENT token, drop the head (servo down)
                so that token is left behind. It is only let go here, never dragged along.
  2. TRAVEL   — head down (no coupling), drive the carriage straight to the next token.
                While travelling, pre-rotate the plate so its magnets line up with the
                token's current angle — the pickup then doesn't twist the token.
  3. PICKUP   — raise the head (servo up): the token couples through the acrylic.
  4. DRAG     — follow the A* path around the other tokens.
  5. ROTATE   — spin the plate the short way round to the requested facing.
  6. HOLD     — keep holding for MAGNET_HOLD_SEC so quick follow-up nudges/rotations on the
                same token skip steps 1–3. Then drop automatically.

After each release we remember where the dropped token was. If the camera later sees it
moved while the carriage drove away, the magnet did not let go → a warning is published.

Without an Arduino, connect_simulator() runs the same sequence against a fake gantry that
moves the tokens on the map, so the whole flow can be tested from the dashboard.
"""
import math
import threading
import time
from queue import Queue, Empty
from typing import Optional

try:
    import serial
except ImportError:
    serial = None

from config.settings import (
    GRBL_BAUD_RATE,
    GRBL_FEEDRATE_MM_MIN,
    GRBL_MOTION_TIMEOUT_SEC,
    GRBL_ROTATION_FEEDRATE,
    GRBL_SERIAL_PORT,
    MAGNET_HOLD_SEC,
    PLATE_ROTATION_SIGN,
    PLATE_THETA_OFFSET_DEG,
    RELEASE_CHECK_MM,
    RELEASE_TWIST_DEG,
    ROTATION_AXIS,
    SERVO_DISENGAGE_S,
    SERVO_ENGAGE_S,
    SERVO_SETTLE_TIME_SEC,
    SIM_SPEEDUP,
    TABLE_HEIGHT_MM,
    TABLE_WIDTH_MM,
)
from core.state_bus import StateBus
from cnc.pathfinding import AStarPathfinder


class _Aborted(Exception):
    """Raised inside a job when E-STOP was pressed."""


def _wrap180(deg: float) -> float:
    """Normalise an angle difference to (-180, 180]."""
    d = (deg + 180.0) % 360.0 - 180.0
    return 180.0 if d == -180.0 else d


class SimulatedGrbl:
    """
    Stand-in for GRBL when no Arduino is connected. Executes the same G-code the real
    driver sends, moving the carriage in (sped-up) real time. A token that is under the
    raised head is dragged and rotated with it, like the real magnets would.
    """

    COUPLE_RADIUS_MM = 18.0

    def __init__(self, driver: "CNCDriver"):
        self.driver = driver
        self.bus = driver.state_bus
        self.x = driver.current_x_mm
        self.y = driver.current_y_mm
        self.a = driver.plate_angle_deg
        self.head_up = False
        self.coupled: Optional[int] = None
        self._couple_offset = 0.0

    def command(self, cmd: str) -> str:
        words = cmd.upper().split()
        if not words:
            return "ok"
        op = words[0]
        args = {}
        for w in words[1:]:
            try:
                args[w[0]] = float(w[1:])
            except ValueError:
                pass

        if op in ("G1", "G0"):
            self._move(args.get("X", self.x), args.get("Y", self.y),
                       args.get(ROTATION_AXIS, self.a), args.get("F", GRBL_FEEDRATE_MM_MIN))
        elif op == "M3":
            up = args.get("S", 0) >= (SERVO_ENGAGE_S + SERVO_DISENGAGE_S) / 2
            self._set_head(up)
        elif op == "M5":
            self._set_head(False)
        elif op == "$H":
            self._set_head(False)
            self._move(0.0, 0.0, self.a, GRBL_FEEDRATE_MM_MIN * 2)
        return "ok"

    def _set_head(self, up: bool):
        if up and not self.head_up:
            self.coupled = self._token_under_head()
            if self.coupled is not None:
                m = self.bus.get_miniature(self.coupled)
                # The token snaps onto the magnets: centre on the head, keep its angle
                # relative to the plate from here on.
                self._couple_offset = m.theta_deg - self.a * PLATE_ROTATION_SIGN
                self.bus.set_position(self.coupled, self.x, self.y)
        elif not up:
            self.coupled = None
        self.head_up = up

    def _token_under_head(self) -> Optional[int]:
        best, best_d = None, self.COUPLE_RADIUS_MM
        for mid, m in self.bus.get_all_miniatures().items():
            d = math.hypot(m.x_mm - self.x, m.y_mm - self.y)
            if d <= best_d:
                best, best_d = mid, d
        return best

    def _move(self, tx: float, ty: float, ta: float, feed: float):
        sx, sy, sa = self.x, self.y, self.a
        dist = math.hypot(tx - sx, ty - sy)
        rot = abs(ta - sa)
        if dist > 0.01:
            duration = dist / max(feed, 1.0) * 60.0
        else:
            duration = rot / max(GRBL_ROTATION_FEEDRATE, 1.0) * 60.0
        duration /= max(SIM_SPEEDUP, 0.1)
        steps = max(1, int(duration / 0.03))
        for i in range(1, steps + 1):
            self.driver._check_abort()
            f = i / steps
            self.x, self.y, self.a = sx + (tx - sx) * f, sy + (ty - sy) * f, sa + (ta - sa) * f
            self.driver._on_carriage(self.x, self.y, self.a)
            if self.coupled is not None:
                self.bus.set_position(self.coupled, self.x, self.y,
                                      (self.a * PLATE_ROTATION_SIGN + self._couple_offset) % 360.0)
            time.sleep(duration / steps)


class CNCDriver:
    """
    Drives the 3-axis CNC gantry (X, Y + rotation axis) via GRBL over serial,
    plus an SG90 servo for magnetic head engage/disengage via spindle PWM (M3/M5).
    """

    def __init__(self, state_bus: StateBus):
        self.state_bus = state_bus
        self.pathfinder = AStarPathfinder()
        self._serial = None
        self._sim: Optional[SimulatedGrbl] = None
        self._command_queue: Queue = Queue()
        self._thread: Optional[threading.Thread] = None
        self._running = False
        self._lock = threading.Lock()
        self._serial_lock = threading.Lock()
        self._abort = threading.Event()
        self._job_seq = 0
        self._pending: list[dict] = []

        self.current_x_mm = 0.0
        self.current_y_mm = 0.0
        # Plate angle in axis units, NOT wrapped: the axis turns the short way each time,
        # so this can grow past ±360. Keep $102/$132 set so the axis isn't soft-limited.
        self.plate_angle_deg = 0.0
        self.magnetic_engaged = False
        self.held_mini: Optional[int] = None
        self._hold_until = 0.0
        self._last_release: Optional[dict] = None
        self._publish(phase="offline", connected=False, simulated=False, queue=[], path=[],
                      held_mini=None, warning=None, current_job=None)

    # ------------------------------------------------------------------ connection

    @property
    def connected(self) -> bool:
        return self._sim is not None or (self._serial is not None and self._serial.is_open)

    @property
    def simulated(self) -> bool:
        return self._sim is not None

    def connect(self) -> bool:
        if serial is None:
            print("[CNCDriver] ERROR: pyserial not installed")
            return False
        try:
            self._serial = serial.Serial(
                port=GRBL_SERIAL_PORT,
                baudrate=GRBL_BAUD_RATE,
                timeout=2.0,
                write_timeout=2.0,
            )
            time.sleep(2.0)
            self._serial.reset_input_buffer()

            self._send_grbl_command("$X")
            self._send_grbl_command("G90")
            self._send_grbl_command("G21")
            self._disengage_head()

            print(f"[CNCDriver] Connected to {GRBL_SERIAL_PORT}")
            self._publish(phase="idle", connected=True, simulated=False)
            return True
        except Exception as e:
            print(f"[CNCDriver] ERROR: {e}")
            self._serial = None
            return False

    def connect_simulator(self) -> bool:
        """Run without hardware: a fake gantry that moves tokens on the map."""
        self._sim = SimulatedGrbl(self)
        print("[CNCDriver] Using the simulated gantry (no Arduino)")
        self._publish(phase="idle", connected=True, simulated=True)
        return True

    def disconnect(self):
        if self._serial and self._serial.is_open:
            self._disengage_head()
            self._serial.close()
            print("[CNCDriver] Disconnected")
        self._publish(phase="offline", connected=False)

    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self._running = True
        self._thread = threading.Thread(target=self._process_queue, daemon=True)
        self._thread.start()

    def stop(self):
        self._running = False
        if self._thread:
            self._thread.join(timeout=3.0)

    # ------------------------------------------------------------------ public API (queued)

    def move_and_rotate_mini(
        self,
        mini_id: int,
        target_x_mm: float,
        target_y_mm: float,
        target_theta_deg: Optional[float],
        kind: str = "move",
    ) -> int:
        """Queue a token move. target_theta_deg is the token's facing in camera/map degrees
        (None = keep its current facing). Returns the job id."""
        return self._enqueue({
            "type": "move_rotate",
            "kind": kind,
            "mini_id": mini_id,
            "target_x": max(0.0, min(target_x_mm, TABLE_WIDTH_MM)),
            "target_y": max(0.0, min(target_y_mm, TABLE_HEIGHT_MM)),
            "target_theta": target_theta_deg,
        })

    def home(self) -> int:
        return self._enqueue({"type": "home", "kind": "home", "mini_id": None})

    def engage(self) -> int:
        return self._enqueue({"type": "engage", "kind": "magnet up", "mini_id": None})

    def disengage(self) -> int:
        return self._enqueue({"type": "release", "kind": "release", "mini_id": None})

    def release(self) -> int:
        """Drop whatever the magnet is holding right now (ends the hold early)."""
        return self.disengage()

    def cancel_pending(self) -> int:
        """Drop queued jobs that have not started yet."""
        dropped = 0
        while True:
            try:
                self._command_queue.get_nowait()
                dropped += 1
            except Empty:
                break
        with self._lock:
            self._pending = [j for j in self._pending if j.get("running")]
        self._publish_queue()
        return dropped

    def emergency_stop(self):
        self._abort.set()
        self.cancel_pending()
        if self._serial and self._serial.is_open:
            try:
                self._serial.write(b"!")       # feed hold
                time.sleep(0.3)
                self._serial.write(b"\x18")    # soft reset → GRBL goes to ALARM
                time.sleep(1.0)
                self._serial.reset_input_buffer()
                self._send_grbl_command("$X")  # unlock so we can at least drop the head
            except Exception as e:
                print(f"[CNCDriver] E-STOP serial error: {e}")
        try:
            self._disengage_head()
        except Exception:
            pass
        self.held_mini = None
        self._publish(phase="stopped", held_mini=None, path=[], current_job=None,
                      warning="Emergency stop. Home the carriage before moving tokens again.")
        print("[CNCDriver] Emergency stop triggered, head disengaged")

    def status(self) -> dict:
        return self.state_bus.get_cnc_status()

    # ------------------------------------------------------------------ queue worker

    def _enqueue(self, job: dict) -> int:
        with self._lock:
            self._job_seq += 1
            job["id"] = self._job_seq
            job["queued_at"] = time.time()
            self._pending.append(job)
        self._command_queue.put(job)
        self._publish_queue()
        return job["id"]

    def _process_queue(self):
        while self._running and self.state_bus.running:
            try:
                job = self._command_queue.get(timeout=0.1)
            except Empty:
                if self.held_mini is not None and time.time() >= self._hold_until:
                    self._run_guarded(self._release_held, job=None)
                continue
            self._abort.clear()
            with self._lock:
                job["running"] = True
            self._publish_queue()
            self._run_guarded(self._dispatch, job)
            with self._lock:
                self._pending = [j for j in self._pending if j["id"] != job["id"]]
            self._publish_queue()

    def _run_guarded(self, fn, job):
        self.state_bus.cnc_busy = True
        try:
            fn(job) if job is not None else fn()
        except _Aborted:
            print("[CNCDriver] Job aborted by E-STOP")
        except Exception as e:
            print(f"[CNCDriver] ERROR during job: {e}")
            self._publish(warning=f"Move failed: {e}")
            try:
                self._disengage_head()
            except Exception:
                pass
            self.held_mini = None
        finally:
            self.state_bus.cnc_busy = False
            if not self._abort.is_set():
                self._publish(phase="holding" if self.held_mini is not None else "idle",
                              current_job=None)

    def _dispatch(self, job: dict):
        t = job["type"]
        if t == "move_rotate":
            self._execute_move_rotate(job)
        elif t == "home":
            self._release_held()
            self._publish(phase="homing")
            self._send_grbl_command("$H")
            self._wait_motion()
            self.current_x_mm = self.current_y_mm = 0.0
            self.plate_angle_deg = 0.0
            self._on_carriage(0.0, 0.0, 0.0)
            self._publish(warning=None)
        elif t == "engage":
            self._engage_head()
        elif t == "release":
            if self.held_mini is not None:
                self._release_held()
            else:
                self._disengage_head()

    # ------------------------------------------------------------------ the move sequence

    def _execute_move_rotate(self, job: dict):
        mini_id = job["mini_id"]
        self._publish(current_job={"id": job["id"], "mini_id": mini_id, "kind": job["kind"]})

        # 1. RELEASE a different token we might still be holding.
        if self.held_mini is not None and self.held_mini != mini_id:
            self._release_held()

        # 2 + 3. TRAVEL (head down) to this token and PICK it up.
        if self.held_mini != mini_id:
            mini = self.state_bus.get_miniature(mini_id)
            if mini is None:
                raise RuntimeError(f"token #{mini_id} has no known position on the table")
            self._check_release_drift()
            self._publish(phase="travel", path=[[self.current_x_mm, self.current_y_mm],
                                                [mini.x_mm, mini.y_mm]])
            # One combined move: drive there and pre-align the plate at the same time.
            delta = _wrap180(self._plate_for(mini.theta_deg) - self.plate_angle_deg)
            if abs(delta) >= 0.5:
                self.plate_angle_deg += delta
            self._send_grbl_command(
                f"G1 X{mini.x_mm:.2f} Y{mini.y_mm:.2f} "
                f"{ROTATION_AXIS}{self.plate_angle_deg:.2f} F{GRBL_FEEDRATE_MM_MIN}")
            self.current_x_mm, self.current_y_mm = mini.x_mm, mini.y_mm
            if self._sim is None:
                self._on_carriage(mini.x_mm, mini.y_mm, self.plate_angle_deg)
            self._wait_motion()
            self._check_release_drift()
            self._publish(phase="pickup")
            self._engage_head()
            self.held_mini = mini_id

        # 4. DRAG along a path around the other tokens.
        tx, ty = job["target_x"], job["target_y"]
        path = self.pathfinder.find_path(
            start_mm=(self.current_x_mm, self.current_y_mm),
            goal_mm=(tx, ty),
            obstacles=self.state_bus.get_obstacle_positions(exclude_id=mini_id),
            mover_radius_mm=self.state_bus.get_base_radius(mini_id),
        )
        self._publish(phase="drag", path=[[round(x, 1), round(y, 1)] for x, y in path])
        for wx, wy in path[1:]:
            self._send_gcode_move(wx, wy, GRBL_FEEDRATE_MM_MIN)
        self._wait_motion()

        # 5. ROTATE the short way round.
        target_theta = job["target_theta"]
        if target_theta is not None:
            self._publish(phase="rotate", path=[])
            self._rotate_plate_to(self._plate_for(target_theta))
            self._wait_motion()

        mini = self.state_bus.get_miniature(mini_id)
        final_theta = target_theta if target_theta is not None else (mini.theta_deg if mini else 0.0)
        self.state_bus.set_position(mini_id, tx, ty, final_theta % 360.0)

        # 6. HOLD briefly, or let go right away.
        self._publish(path=[])
        if MAGNET_HOLD_SEC > 0:
            self._hold_until = time.time() + MAGNET_HOLD_SEC
            self._publish(phase="holding", held_mini=mini_id, hold_until=self._hold_until)
        else:
            self._release_held()

    def _release_held(self):
        mid = self.held_mini
        self._publish(phase="release")
        self._disengage_head()
        if RELEASE_TWIST_DEG:
            # Two opposite-pole magnets: turning the lowered plate half a turn puts like poles
            # under like poles, so any leftover pull becomes a push and the token stays put.
            self._send_grbl_command(
                f"G1 {ROTATION_AXIS}{self.plate_angle_deg + RELEASE_TWIST_DEG:.2f} "
                f"F{GRBL_ROTATION_FEEDRATE}")
            self.plate_angle_deg += RELEASE_TWIST_DEG
            self._wait_motion()
        self.held_mini = None
        self._publish(held_mini=None, hold_until=None)
        if mid is not None:
            m = self.state_bus.get_miniature(mid)
            if m is not None:
                self._last_release = {"mini_id": mid, "x": m.x_mm, "y": m.y_mm,
                                      "last_seen": m.last_seen}
            print(f"[CNCDriver] Released token #{mid}")

    def _check_release_drift(self):
        """Warn if the token we just dropped was dragged along by the carriage."""
        rel = self._last_release
        if not rel:
            return
        m = self.state_bus.get_miniature(rel["mini_id"])
        if m is None or m.last_seen <= rel["last_seen"]:
            return  # camera has not seen it since the drop — nothing to compare
        drift = math.hypot(m.x_mm - rel["x"], m.y_mm - rel["y"])
        if drift > RELEASE_CHECK_MM:
            msg = (f"Token #{rel['mini_id']} moved {drift:.0f} mm after release: the magnet "
                   f"did not let go. Check that the head drops fully.")
            print(f"[CNCDriver] WARNING: {msg}")
            self._publish(warning=msg)
        self._last_release = None

    # ------------------------------------------------------------------ plate rotation

    @staticmethod
    def _plate_for(token_theta_deg: float) -> float:
        """Plate angle (wrapped) whose magnets line up with a token facing token_theta_deg."""
        return (token_theta_deg * PLATE_ROTATION_SIGN + PLATE_THETA_OFFSET_DEG) % 360.0

    def _rotate_plate_to(self, wrapped_target_deg: float):
        delta = _wrap180(wrapped_target_deg - self.plate_angle_deg)
        if abs(delta) < 0.5:
            return
        self.plate_angle_deg += delta
        self._send_grbl_command(
            f"G1 {ROTATION_AXIS}{self.plate_angle_deg:.2f} F{GRBL_ROTATION_FEEDRATE}")

    # ------------------------------------------------------------------ low level

    def _engage_head(self):
        """Raise the SG90 servo to engage the magnetic head against the acrylic."""
        self._send_grbl_command(f"M3 S{SERVO_ENGAGE_S}")
        self.magnetic_engaged = True
        self.state_bus.magnetic_head_engaged = True
        self._publish(engaged=True)
        self._sleep(SERVO_SETTLE_TIME_SEC)

    def _disengage_head(self):
        """Lower the SG90 servo to disengage the magnetic head from the acrylic."""
        self._send_grbl_command(f"M3 S{SERVO_DISENGAGE_S}")
        self._send_grbl_command("M5")
        self.magnetic_engaged = False
        self.state_bus.magnetic_head_engaged = False
        self._publish(engaged=False)
        self._sleep(SERVO_SETTLE_TIME_SEC)

    def _send_gcode_move(self, x_mm: float, y_mm: float, feedrate: int):
        self._send_grbl_command(f"G1 X{x_mm:.2f} Y{y_mm:.2f} F{feedrate}")
        self.current_x_mm, self.current_y_mm = x_mm, y_mm
        if self._sim is None:
            self._on_carriage(x_mm, y_mm, self.plate_angle_deg)

    def _wait_motion(self):
        """GRBL answers 'ok' when a move is buffered, not when it is done. A G4 dwell makes
        GRBL finish every buffered move before it answers, so this blocks until the
        carriage has actually arrived."""
        self._send_grbl_command("G4 P0.01", timeout=GRBL_MOTION_TIMEOUT_SEC)

    def _send_grbl_command(self, cmd: str, timeout: float = 5.0) -> str:
        self._check_abort(allow_during_stop=cmd in ("$X", "M5") or cmd.startswith("M3"))
        if self._sim is not None:
            return self._sim.command(cmd)
        if not self._serial or not self._serial.is_open:
            raise RuntimeError(f"CNC not connected (cmd: {cmd})")

        with self._serial_lock:
            self._serial.write(f"{cmd}\n".encode("utf-8"))
            self._serial.flush()
            response = self._wait_for_response(timeout)
        low = response.lower()
        if low.startswith("error"):
            print(f"[CNCDriver] GRBL error: {response} (cmd: {cmd})")
        elif low.startswith("alarm"):
            raise RuntimeError(f"GRBL alarm {response} on '{cmd}' — home or unlock the machine")
        elif low == "timeout":
            raise RuntimeError(f"GRBL did not answer '{cmd}'")
        return response

    def _wait_for_response(self, timeout: float = 5.0) -> str:
        """Read lines until GRBL acknowledges the command (ok / error / ALARM).
        Status and [MSG:...] lines in between are skipped."""
        start = time.time()
        buffer = ""
        while time.time() - start < timeout:
            if self._abort.is_set():
                return "aborted"
            if self._serial.in_waiting > 0:
                buffer += self._serial.read(self._serial.in_waiting).decode("utf-8", errors="ignore")
                while "\n" in buffer:
                    line, buffer = buffer.split("\n", 1)
                    line = line.strip()
                    low = line.lower()
                    if low == "ok" or low.startswith("error") or low.startswith("alarm"):
                        return line
            else:
                time.sleep(0.005)
        return "timeout"

    def _check_abort(self, allow_during_stop: bool = False):
        if self._abort.is_set() and not allow_during_stop:
            raise _Aborted()

    def _sleep(self, seconds: float):
        if self._sim is not None:
            seconds /= max(SIM_SPEEDUP, 0.1)
        time.sleep(seconds)

    def _on_carriage(self, x: float, y: float, a: float):
        self.state_bus.cnc_current_x = x
        self.state_bus.cnc_current_y = y
        self._publish(x_mm=round(x, 1), y_mm=round(y, 1), plate_deg=round(a % 360.0, 1))

    def _publish(self, **fields):
        self.state_bus.set_cnc_status(**fields)

    def _publish_queue(self):
        with self._lock:
            q = [{"id": j["id"], "mini_id": j.get("mini_id"), "kind": j.get("kind"),
                  "running": bool(j.get("running"))} for j in self._pending]
        self._publish(queue=q)
