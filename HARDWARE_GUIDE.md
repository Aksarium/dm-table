# D&D CYBER-PHYSICAL TABLE — HARDWARE ASSEMBLY & WIRING GUIDE

## PART 1: FRAME ASSEMBLY

### Step 1: Build the Base Frame
1. Cut 2020 aluminum extrusion to form a rectangular frame (e.g., 1200mm x 800mm to match your table dimensions)
2. Connect corners with aluminum corner brackets and M5 T-nuts + bolts
3. Ensure the frame is square by measuring diagonals (they must be equal)
4. Add cross-braces every 300-400mm for rigidity

### Step 2: Install Linear Rails/Guides
**For X-axis (long axis, 1200mm):**
1. Mount two parallel 2020 extrusions along the length of the frame (spaced ~600mm apart)
2. Attach MGN12 linear rails (or V-slot wheels) to these rails
3. Install GT2 timing belt pulleys at each end (20-tooth pulleys)
4. Thread GT2 timing belt (6mm width) in a loop, attach to the X-carriage

**For Y-axis (short axis, 800mm):**
1. Mount a perpendicular rail on top of the X-carriage
2. Install linear guides and timing belt similar to X-axis
3. The Y-carriage moves along this rail, carried by the X-axis

### Step 3: Mount the Carriage Platform
1. The Y-carriage should have a flat plate (aluminum or thick acrylic)
2. This plate will carry:
   - The Z-rotation motor (pancake NEMA 17)
   - The magnetic rotation plate
3. Ensure the plate is level and moves smoothly

---

## PART 2: MOTOR MOUNTING

### X-Axis Motor (NEMA 17 Standard)
1. Mount at one end of the X-axis rail
2. Shaft connects to the GT2 pulley that drives the X timing belt
3. Use motor mount brackets (usually included with 2020 extrusion kits)
4. Tighten belt tension with an idler pulley at the opposite end

### Y-Axis Motor (NEMA 17 Standard)
1. Mount at one end of the Y-axis rail (on the X-carriage)
2. Shaft connects to the GT2 pulley that drives the Y timing belt
3. Cable management: use cable chains or drag chains to route wires from the moving Y-motor back to the electronics

### Z-Rotation Motor (NEMA 17 Pancake)
1. **Mount directly ON the Y-carriage plate** (this motor moves with X and Y)
2. Shaft points DOWNWARD (toward the floor, under the table)
3. Attach a small circular plate (acrylic or aluminum, ~40mm diameter) to the shaft
4. Mount **TWO neodymium disc magnets** (5x2mm or 6x2mm) on this plate, spaced ~20mm apart
5. The magnets should be oriented with opposite poles facing DOWN (one N-down, one S-down) to create a "twist" that can rotate the miniature

### SG90 Servo (Magnetic Head Lift Mechanism)
The SG90 servo is the **critical engage/disengage mechanism**. It mechanically raises and lowers the entire Z-rotation motor + magnetic plate assembly by 15mm.

**Mechanical Assembly:**
1. Mount the SG90 servo on the Y-carriage plate, NEXT TO the pancake NEMA 17
2. The servo horn connects to a small lever/arm that lifts the Z-motor + magnet plate assembly
3. When servo is at 0° (M3 S0): the magnet plate is 15mm BELOW the acrylic → **DISENGAGED** (miniature is free)
4. When servo is at ~90° (M3 S1000): the magnet plate presses UP against the acrylic → **ENGAGED** (miniature is magnetically coupled)
5. Use a spring or gravity to ensure the head returns to DOWN position when servo is relaxed

**Design Options for the Lift Mechanism:**
- **Option A — Lever arm**: Servo horn → rigid arm → pushes Z-motor mount upward
- **Option B — Cam**: Servo horn → cam wheel → lifts a platform holding the Z-motor
- **Option C — Direct push**: Servo horn directly pushes the magnet plate up through a slot

**CRITICAL:** The Z-rotation motor (NEMA 17 pancake) must be able to ROTATE freely even while the servo is holding it in the UP (engaged) position. The servo only lifts/lowers — it does NOT prevent rotation. Use a bearing or pivot joint between the servo lift mechanism and the Z-motor mount.

### Cable Management for Z-Motor + Servo
1. Use a flexible cable chain from the Y-carriage back to the frame
2. Route the 4 NEMA 17 motor wires AND the 3 servo wires through this chain
3. This prevents wire tangling as the carriage moves
4. Keep servo signal wire away from motor power wires (reduce interference)

---

## PART 3: CNC SHIELD V3 WIRING

### Arduino Uno + CNC Shield V3 Setup

```
ARDUINO UNO (USB to PC)
    |
    ↓ (plugs directly into)
CNC SHIELD V3 (sits on top of Arduino)
    |
    ├── [X-AXIS SLOT]      → X Motor Driver (A4988) → X Motor (NEMA 17, XY gantry)
    ├── [Y-AXIS SLOT]      → Y Motor Driver (A4988) → Y Motor (NEMA 17, XY gantry)
    ├── [Z-AXIS SLOT]      → Z Motor Driver (A4988) → Z-Rotation Motor (Pancake NEMA 17, theta)
    ├── [A-AXIS SLOT]      → (UNUSED)
    └── [SPINDLE PWM PINS] → SG90 Servo (raises/lowers magnetic head 15mm)
         ├── 5V            → Servo Red wire
         ├── GND           → Servo Brown/Black wire
         └── SIGNAL (D11)  → Servo Orange wire
```

### Detailed Wiring:

**1. Install Motor Drivers on CNC Shield:**
- Insert A4988/DRV8825 drivers into the X, Y, and Z slots on the shield
- **CRITICAL:** Install heatsinks on each driver!
- Adjust the Vref potentiometer on each driver:
  - For A4988: Vref = (Motor Current × 8 × Rsense) / 2
  - For NEMA 17 at 1.5A: Vref ≈ 0.6V (measure with multimeter)
  - For the pancake motor (lower current, ~1A): Vref ≈ 0.4V

**2. Motor Wire Connections:**

Each NEMA 17 has 4 wires (2 coils). Identify coil pairs with a multimeter (wires that have continuity are a pair).

```
MOTOR COIL A (pair 1) → Driver pins: 1A, 1B
MOTOR COIL B (pair 2) → Driver pins: 2A, 2B

Standard NEMA 17 color coding (varies by manufacturer):
  - Coil A: Black + Green (or Red + Blue)
  - Coil B: Red + Blue (or Black + Green)

CNC SHIELD V3 PINOUT (from left to right when looking at shield):
┌─────────────────────────────────────────┐
│  [X]  [Y]  [Z]  [A]  ← Driver slots    │
│                                         │
│  Each slot has pins:                    │
│    STEP | DIR | ENABLE | GND | VMOT     │
│                                         │
│  Power input: 12V+ and GND terminals   │
└─────────────────────────────────────────┘
```

**X-Axis Motor → X Driver on Shield:**
```
Motor Wire     →  Shield X-Slot Pin
─────────────────────────────────────
Black (Coil A) →  1A
Green (Coil A) →  1B
Red   (Coil B) →  2A
Blue  (Coil B) →  2B
```

**Y-Axis Motor → Y Driver on Shield:**
```
Motor Wire     →  Shield Y-Slot Pin
─────────────────────────────────────
Black (Coil A) →  1A
Green (Coil A) →  1B
Red   (Coil B) →  2A
Blue  (Coil B) →  2B
```

**Z-Rotation Motor (Pancake) → Z Driver on Shield:**
```
Motor Wire     →  Shield Z-Slot Pin
─────────────────────────────────────
Black (Coil A) →  1A
Green (Coil A) →  1B
Red   (Coil B) →  2A
Blue  (Coil B) →  2B
```

**IMPORTANT:** If a motor spins the wrong direction, swap the two wires of ONE coil (e.g., swap 1A and 1B).

**3. Power Supply Wiring:**
```
12V DC Power Supply (5A minimum, 10A recommended)
    |
    ├── (+) RED wire → CNC Shield "VMOT" or "12V+" terminal
    └── (-) BLACK wire → CNC Shield "GND" terminal
```

**4. SG90 Servo Wiring (Magnetic Head Engage/Disengage):**

The SG90 servo mechanically raises/lowers the Z-rotation motor + magnetic plate assembly by 15mm to engage or disengage the miniature through the acrylic surface.

```
SG90 SERVO        →  CNC SHIELD V3 SPINDLE PINS
─────────────────────────────────────────────────
Red   (+5V)       →  5V pin (on spindle header)
Brown/Black (GND) →  GND pin (on spindle header)
Orange (Signal)  →  SPINDLE PWM pin (D11 on Arduino Uno)
```

**IMPORTANT:** GRBL's default spindle PWM frequency is ~1kHz, but the SG90 servo requires 50Hz (20ms period). You MUST either:

> **Correction (2026-09-22):** grblHAL does **not** run on the Arduino Uno (ATmega328P); it only
> supports 32-bit boards. On the Uno use a GRBL build patched for 50 Hz servo output (the
> "GRBL servo / pen plotter" forks), or move to a 32-bit controller — see *Controller options* at the end.

**Option A (Recommended): Use firmware with servo PWM (grblHAL on a 32-bit board, or a servo-patched GRBL on the Uno)**
1. Flash grblHAL (https://github.com/grblHAL) on a supported 32-bit board instead of standard GRBL
2. Set spindle PWM frequency: `$33=50` (50Hz for servo)
3. Map servo range: M3 S0 = 0° (head DOWN), M3 S1000 = ~180° (head UP)

**Option B: Use a separate servo controller**
1. Connect SG90 signal to Arduino digital pin (e.g., D12) NOT used by CNC shield
2. Upload a small servo sketch to a SECOND Arduino (or use I2C servo board like PCA9685)
3. The main Python app sends engage/disengage commands to this controller

**Option C: Hardware PWM converter**
1. Use a PCA9685 I2C servo driver board ($5)
2. Connect SDA/SCL from Arduino A4/A5 to the PCA9685
3. SG90 connects to one of the 16 PWM channels on the PCA9685
4. Python app sends I2C commands to control servo angle

**Servo Mechanical Setup:**
```
                    ACRYLIC TABLE (3mm)
                    ─────────────────────
                    ↑                    ↑
          [Miniature with magnets on top]
                    ↑ (magnetic coupling)
    ┌──────────────────────────┐
    │  MAGNETIC PLATE (2 magnets) │ ← rotates (NEMA 17 pancake)
    │  attached to servo horn     │
    │                            │
    │  SG90 SERVO               │ ← raises/lowers 15mm
    │  (mounts on Y-carriage)    │
    └──────────────────────────┘
              ↑
         Y-CARRIAGE (moves on XY gantry)

When servo_angle = 1000 (M3 S1000):  head UP → magnets touch acrylic → ENGAGED
When servo_angle = 0    (M3 S0):     head DOWN → magnets 15mm below → DISENGAGED
```

**5. Arduino Connection:**
- The CNC Shield plugs directly onto the Arduino Uno (no extra wiring needed)
- Connect Arduino to PC via USB-B cable
- Arduino is powered via USB (separate from the 12V motor power)

### Limit Switches (Optional but Recommended):
```
CNC Shield V3 has limit switch pins:
  X-STOP | Y-STOP | Z-STOP | A-STOP

Connect mechanical limit switches:
  - One pin → STOP pin on shield
  - Other pin → GND

Place switches at the physical limits of X and Y travel.
GRBL will use these for homing ($H command).
```

---

## PART 4: ACRYLIC TABLE SURFACE & MAGNETICS

### Step 1: Prepare the Acrylic Sheet
1. Cut 3mm acrylic to your table dimensions (1200mm x 800mm or custom)
2. **CRITICAL:** Must be 3mm or thinner! Thicker acrylic kills magnetic pull.
3. Matte finish preferred (reduces projector glare)
4. Mount the acrylic on top of the frame, leaving a 50-100mm gap between the acrylic and the gantry below

### Step 2: Prepare the Miniature Bases
For each miniature:
1. Drill/mount **TWO small neodymium magnets** (5x2mm) under the base, spaced ~20mm apart
2. Orient magnets: one N-down, one S-down (matching the carriage plate)
3. Stick **PTFE/Teflon mouse skates** on the bottom of the base (around the magnets)
4. The teflon pads should protrude ~0.5mm below the magnets (prevents scratching)
5. Test: the miniature should slide smoothly on the acrylic when the carriage magnets are near

### Step 3: Test Magnetic Coupling
1. Place the carriage under the acrylic
2. Place a miniature on top
3. Move the carriage manually — the miniature should follow
4. Rotate the Z-motor — the miniature should rotate
5. If coupling is weak: use stronger magnets or thinner acrylic

---

## PART 5: VISION & PROJECTION MOUNTING

### Webcam Mounting:
1. Mount the webcam **directly above the center of the table**
2. Height: ~1.5-2 meters above the table surface
3. Angle: pointing straight down (perpendicular to table)
4. Use a sturdy arm/bracket (camera must not vibrate)
5. Connect via USB to the Master PC

### Short-Throw Projector Mounting:
1. Mount **next to the webcam**, at the same height
2. Angle the projector to cover the entire table surface
3. Short-throw projectors can be close (0.5-1m) and still project a large image
4. Connect via HDMI to the Master PC (as a second display)
5. In Windows Display Settings: extend displays, set projector to full resolution

### ArUco Markers:
1. Print ArUco markers (4x4 dictionary, IDs 0-7 for your miniatures)
2. Size: 25mm x 25mm (matches MARKER_SIZE_MM in config)
3. Stick markers on TOP of each miniature (facing the camera)
4. Laminate or use clear tape to protect from wear

---

## PART 6: GRBL FIRMWARE SETUP

### Flash GRBL to Arduino:

**For standard GRBL (no servo support):**
1. Download GRBL v1.1: https://github.com/gnea/grbl/releases
2. Open Arduino IDE
3. Load the GRBL library
4. Upload the GRBL sketch to your Arduino Uno
5. Open a serial monitor at 115200 baud
6. You should see: `Grbl 1.1h ['$' for help]`
7. Note: M3/M5 will toggle spindle enable but NOT control a servo properly (wrong PWM frequency)

**For servo support (RECOMMENDED — grblHAL on a 32-bit board; it does not fit on the Uno):**
1. Download grblHAL: https://github.com/grblHAL
2. Follow the grblHAL build instructions for your 32-bit board (the Uno is not supported)
3. Upload grblHAL to that board — or, staying on the Uno, flash a servo-patched GRBL build
4. Set spindle PWM to 50Hz for servo: send `$33=50` via serial
5. Now M3 S0–S1000 maps to servo 0°–180° (M3 S0 = head DOWN, M3 S1000 = head UP)

**Alternative: Use a PCA9685 I2C servo board**
1. Wire PCA9685 SDA→Arduino A4, SCL→Arduino A5, VCC→5V, GND→GND
2. SG90 servo → PCA9685 channel 0
3. Flash standard GRBL (no M3/M5 needed — Python app controls servo via I2C directly)
4. Modify cnc_driver.py to use `smbus2` library for I2C servo control instead of M3/M5

### Configure GRBL Settings:
Send these commands via serial (adjust for your setup):
```
$$
$0=10      (X step pulse, microseconds)
$1=25      (Y step pulse, microseconds)
$2=25      (Z step pulse, microseconds)
$3=0       (Step port invert mask)
$100=80    (X steps/mm — calibrate: steps per revolution / belt pitch / pulley teeth)
$101=80    (Y steps/mm — same calculation)
$102=80    (Z steps per DEGREE — the rotation motor sits in the Z slot and is commanded as Z)
$110=3000  (X max rate, mm/min)
$111=3000  (Y max rate, mm/min)
$112=1500  (Z max rate, degrees/min — rotation speed; raise it if turns feel slow)
$120=200   (X acceleration, mm/sec^2)
$121=200   (Y acceleration, mm/sec^2)
$122=100   (Z acceleration, degrees/sec^2)
$130=1200  (X max travel, mm)
$131=800   (Y max travel, mm)
$132=100000 (Z max travel — set very high: the plate turns the short way each time, so its angle keeps adding up)
$20=1      (Soft limits enabled)
$21=0      (Hard limits disabled — enable after installing limit switches)
$22=1      (Homing cycle enabled)

--- IF USING grblHAL for servo ---
$30=1000   (Max spindle speed — maps to servo max angle)
$31=0      (Min spindle speed — maps to servo min angle)
$33=50     (Spindle PWM frequency = 50Hz for SG90 servo)
-------------------------------
```

---

## PART 7: LAUNCHING THE APPLICATION

### On PC (Windows):

**First Time Setup:**
1. Install Python 3.10+ from python.org (check "Add to PATH")
2. Open Command Prompt in the DND folder:
   ```
   cd path\to\dm-table
   pip install -r requirements.txt
   ```

**Create Desktop Shortcut:**
1. Right-click the Start menu → Windows PowerShell
2. Run:
   ```powershell
   Set-ExecutionPolicy -Scope CurrentUser -ExecutionPolicy RemoteSigned
   cd path\to\dm-table
   .\create_shortcut.ps1
   ```
3. A shortcut "DnD Table Master" will appear on your desktop

**Custom D&D Icon:**
1. Find/download a D&D icon in .ico format (e.g., dragon, d20)
2. Place it at: `assets\dnd_icon.ico`
3. Right-click the desktop shortcut → Properties → Change Icon
4. Browse to your .ico file → OK

**Launch:**
- Double-click the desktop shortcut, OR
- Run: `start.bat`
- The app will auto-install dependencies on first run

**Command Line Options:**
```
start.bat                    # Full launch (all modules)
start.bat --no-cnc           # Skip CNC (testing without hardware)
start.bat --no-vision        # Skip camera (testing without webcam)
start.bat --no-renderer      # Skip projector output
start.bat --calibrate        # Run calibration wizard after startup
```

### On Phone/Tablet (iOS & Android):

**The Dashboard is a web app accessible from any device on your local network.**

1. **Start the app on your PC** (see above)
2. **Note your PC's local IP address:**
   - Open Command Prompt → type `ipconfig` → look for "IPv4 Address" (e.g., 192.168.1.100)
3. **On your phone/tablet:**
   - Connect to the SAME WiFi network as your PC
   - Open Safari (iOS) or Chrome (Android)
   - Navigate to: `http://YOUR_PC_IP:8000`
   - Example: `http://192.168.1.100:8000`

**Install as App (PWA):**

*On iOS (Safari):*
1. Navigate to `http://YOUR_PC_IP:8000`
2. Tap the Share button (square with arrow)
3. Tap "Add to Home Screen"
4. Name it "D&D Table" → Add
5. The app now launches fullscreen like a native app

*On Android (Chrome):*
1. Navigate to `http://YOUR_PC_IP:8000`
2. Tap the three-dot menu → "Install app" or "Add to Home screen"
3. Confirm → the app appears as an icon on your home screen

**Using the Dashboard on Mobile:**
- Touch drawing works with finger (select Draw tool from bottom toolbar)
- Tap miniatures to select them
- Use the movement d-pad for precise positioning
- Rotate with the L/R buttons
- Upload map images from your phone's photo library
- All character stats editable with native keyboard

---

## TROUBLESHOOTING

### Motors Not Moving:
1. Check power supply is ON and delivering 12V
2. Check motor driver Vref is set correctly (not too low)
3. Check motor wires are connected to the correct coil pairs
4. Open serial monitor → send `G1 X100 F1000` → motor should move

### Motor Spinning Wrong Direction:
- Swap the two wires of ONE coil pair (e.g., swap 1A and 1B)

### Magnetic Coupling Too Weak:
- Use thinner acrylic (2mm instead of 3mm)
- Use stronger magnets (N52 grade instead of N42)
- Reduce gap between carriage and acrylic
- Check that the servo is fully raising the magnetic head (test with MAG UP button)

### Servo Not Moving / Magnetic Head Stuck:
- Check servo wiring: Red→5V, Brown/Black→GND, Orange→Signal (spindle PWM pin)
- Verify GRBL firmware supports servo PWM (use grblHAL with $33=50)
- Test manually: send `M3 S1000` via serial monitor → servo should move to max angle
- Test manually: send `M5` via serial monitor → servo should relax to min angle
- If using PCA9685: verify I2C address and wiring (SDA→A4, SCL→A5)
- Check servo power: SG90 draws ~200mA peak — ensure 5V supply can handle it
- If servo jitters: add a 100µF capacitor across 5V and GND near the servo

### Miniature Not Moving When CNC Moves:
- Verify magnetic head is ENGAGED (check MAG: ON status in dashboard)
- Check servo is actually raising the magnets to touch the acrylic
- Ensure magnets on carriage and miniature are oriented with MATCHING poles
- Check that teflon pads are clean and not worn
- Verify the Z-rotation motor shaft is not binding the lift mechanism

### Camera Not Detecting Markers:
- Ensure markers are 25mm and printed clearly
- Check camera focus (manual focus preferred)
- Increase lighting (markers need good contrast)
- Run calibration wizard: `start.bat --calibrate`

### Projector Not Aligned:
- Run calibration: `start.bat --calibrate`
- Click the 4 corners of the projected grid in the camera view
- Calibration saves to `calibration_data.json`

### Dashboard Not Accessible from Phone:
- Ensure PC and phone are on the SAME WiFi network
- Check Windows Firewall: allow Python through (port 8000)
- Try accessing from PC browser first: `http://localhost:8000`

---

## QUICK START CHECKLIST

- [ ] Frame assembled and square
- [ ] Linear rails installed and smooth
- [ ] X and Y motors mounted with timing belts
- [ ] Z-rotation (pancake) motor mounted on carriage
- [ ] SG90 servo mounted on carriage (raises/lowers magnetic head 15mm)
- [ ] Servo mechanically linked to Z-rotation motor + magnet plate assembly
- [ ] CNC Shield V3 installed on Arduino with 3 drivers
- [ ] Motor wires connected to correct driver pins (X, Y, Z slots)
- [ ] SG90 servo wired to spindle PWM pins (5V, GND, Signal)
- [ ] Power supply connected (12V+ and GND)
- [ ] Arduino flashed with grblHAL (for 50Hz servo PWM) OR servo controller wired
- [ ] GRBL settings configured ($100, $101, $102, $33=50 for servo)
- [ ] Acrylic sheet mounted (3mm or thinner)
- [ ] Magnets installed on carriage plate (2 magnets, opposite poles)
- [ ] Magnets installed on miniature bases (2 magnets, matching poles)
- [ ] Teflon pads on miniature bases
- [ ] Webcam mounted overhead, pointing down
- [ ] Projector mounted, covering table surface
- [ ] ArUco markers printed and attached to miniatures
- [ ] Python + dependencies installed on Master PC
- [ ] Desktop shortcut created
- [ ] Calibration run (camera → projector → CNC mapping)
- [ ] Servo engage/disengage tested (MAG UP / MAG DN buttons)
- [ ] Full movement sequence tested (engage → move → rotate → disengage)
- [ ] Dashboard accessible from phone/tablet

**You're ready to play!**

---

## PART 8: NOTES FOR THE CURRENT SOFTWARE (2026-09-22)

**Rotation axis.** `config/settings.py → ROTATION_AXIS = "Z"`. GRBL 1.1 on an Uno has only X, Y and Z,
so the pancake motor in the Z slot is driven with `G1 Z<degrees>`. Only change this to `"A"` on
firmware with a real 4th axis.

**Homing without a Z switch.** Stock GRBL 1.1 homes Z *first* (`HOMING_CYCLE_0 = Z`). The rotation
axis has no limit switch, so `$H` will stop with *ALARM:9*. Before flashing, edit `config.h`:
`#define HOMING_CYCLE_0 ((1<<X_AXIS)|(1<<Y_AXIS))` and remove `HOMING_CYCLE_1`.

**Pickup / release sequence (what the code does now).**
1. If the magnet still holds another token, drop the head (servo down) — that token stays behind.
2. Drive to the next token with the head down, turning the plate on the way so its magnets line up
   with the token's current angle (no twist on pickup).
3. Raise the head, drag along the A* path, turn the short way round.
4. Keep holding for `MAGNET_HOLD_SEC` (default 3 s) so follow-up nudges skip the drop/pickup, then drop.
5. If the camera sees the dropped token move more than `RELEASE_CHECK_MM` while the carriage drives
   away, the dashboard warns: *the magnet did not let go*.

**Plate calibration.** Couple one token, note the angle the dashboard shows for it and the plate angle,
and put the difference in `PLATE_THETA_OFFSET_DEG`. If tokens turn the opposite way to the arrow,
set `PLATE_ROTATION_SIGN = -1`.

**Testing without hardware.** `python main.py --sim-cnc` (or *Use simulator* in the dashboard) runs the
same sequence against a simulated gantry that moves the tokens on the map.

**Controller options.** If the Uno becomes the bottleneck (servo PWM, 4th axis, homing), a 32-bit
board running FluidNC or grblHAL can drive X, Y, the rotation stepper *and* an RC servo natively,
and keeps the same G-code interface this software already speaks.
