![Aksarium DM Table](assets/aksarium_logo.png)

# Start here

If you've been away from this project for a while, read this first: what the project is, what already works, what to buy and in what order to build it. The detailed wiring is in [HARDWARE_GUIDE.md](HARDWARE_GUIDE.md), and what has been built so far is in [PROJECT_LOG.md](PROJECT_LOG.md).

---

## What this project is

A D&D table that helps the Dungeon Master:

- **A projector above the table** shows the battle map, spell areas, auras and drawings on the tabletop.
- **A webcam above the table** reads a small printed square (an *ArUco marker*) on top of each miniature, so the computer knows where every figure stands.
- **A hidden machine under the table** moves a magnet around, like a flat 3D printer without the nozzle. The magnet grabs a miniature through the tabletop and slides and turns it, so the DM can move enemies without touching them.
- **The dashboard** (this app) is where the DM controls everything, from the PC or from a tablet on the same Wi-Fi.

```
            projector + webcam (1.5–2 m above the table, looking down)
                         │
   ┌─────────────────────▼─────────────────────┐
   │  miniature (magnets in its base)          │   ← tabletop (glass/acrylic + white matte film)
   └───────────────────────────────────────────┘
          ▲  magnet head (goes up = grabs, down = lets go)
   ═══════╪═══════ X/Y frame with belts and motors (under the table)
          │
      Arduino + CNC shield  ──USB──  PC running this app  ──Wi-Fi──  tablet/phone
```

## What already works (no hardware needed)

The software is finished enough to use:

- **Desktop shortcut:** *Aksarium DM Table* on your desktop starts it.
- **Without any hardware:** run `python main.py --sim-cnc` from this folder. A simulated magnet moves the tokens on the screen exactly as the real one will. It's the best way to learn the app.
- In the dashboard you can add characters (or ready-made monster presets), track HP and conditions, place tokens, draw on the map, build the scene with houses, walls, trees and more, cast area spells that damage everyone inside, and choose what the players see.
- **⚙ in the top bar:** language (English, Italiano, Русский), feet or meters, and hover help. Hover over any button to see what it does.

What's missing is the physical table: projector, camera and the machine underneath.

## Play a session (phones, combat, the rulebook)

**Players join with their phones.** Android or iPhone, no app store:

1. Start the app on the PC. In the dashboard press **📱 Giocatori** (top bar): a QR code appears.
2. Each player scans it with the phone camera (phones and PC on the same Wi-Fi), writes their name and taps their character.
3. Optional: *Add to Home Screen* (iPhone: Safari → Share; Android: Chrome → ⋮). It then opens full screen like an app.
4. The first time Windows asks whether Python may use the network: allow it on **private networks**, otherwise the phones can't connect.

The phone app is in Italian by default (⚙ on the name at the top → language, meters/feet, sounds).

**On the phone, each player can:**

- see the live map, with every token, the current turn and their own HP;
- **on their turn:** tap *Muovi*, draw the path square by square (it counts meters against their speed), confirm, and the magnet moves their miniature. *Scatto* (Dash) doubles the movement. *Fine turno* passes the turn;
- **at any time, even when it's not their turn:** plan a move or pick a weapon or spell to see its range, its cone, line or sphere, and who would be caught. *Mostra al tavolo* shows the plan on the DM's map;
- attack or cast: pick the targets, then **📱 Tiro digitale** (the app rolls) or **🎲 Dadi veri** (they roll their real dice and type in the number on the d20, then the damage total);
- answer the DM's requests: initiative, saving throws, death saves, concentration. Tap the number showing on the real d20, or *Tira per me*;
- roll any dice (tab *Dadi*), read their sheet and spells, and follow the combat log.

**The rules are applied automatically** (SRD 5.2.1, the official 2024 rules in Italian):

- Initiative: monsters roll on their own, players roll on the phone (or the DM types the number they call out). The turn order is sorted and followed exactly: round, current turn, movement left.
- Attacks: d20 + bonus against the target's **CA** (AC). A natural 20 is a critical hit (double dice), a natural 1 always misses. Advantage and disadvantage come from conditions (prone, blinded, restrained, invisible, …) and long range.
- Area effects and spells: every creature inside rolls its **saving throw** against the DC. Monsters roll automatically with their own save bonuses; players get the request on the phone. Then the damage is **full, half or none**, and resistances, immunities and vulnerabilities are applied.
- At 0 HP a character falls unconscious and makes death saves on their turn. Concentration checks happen when a concentrating caster takes damage. "Recharge 5–6" abilities recharge on their own, and spell slots are tracked.

**The DM runs combat from the *Scontro* tab** (right panel): choose who fights → *Inizia il combattimento* → *Turno successivo ▶*. Select a monster to see its actions: click one, click the targets (or aim the area on the map), then *Tira tutto* or *Dadi veri*. Pending player rolls appear there too, with *Tira per tutti* when you don't want to wait.

**The rulebook is in the *Manuale* tab**, in Italian: 330 monsters with full stat blocks, 339 spells, 258 magic items, weapons, armor, the 12 classes with features and tables, species, backgrounds, feats, the glossary and the rules chapters. From there you can:

- **put a monster on the table** (it arrives with every stat, action, save and resistance, and joins the fight if one is running);
- **teach a spell**, **give an item or weapon**, or **apply a class** (level, saves, spell slots, features) to a character;
- roll **loot** for a monster: coins by CR, its own gear, and a chance of a magic item. This is a house rule, not an official table.

The DM can also run the dashboard from an iPad or tablet: the QR panel shows that address too.

**About the rulebook text:** it's the official *System Reference Document 5.2.1* in Italian, which Wizards of the Coast publishes under the Creative Commons CC-BY-4.0 license (free to use, with credit). It's the core of the 2024 rules, not the full books you own. The credit line is shown in the app. How it's built is in [compendium/README.md](compendium/README.md).

---

## Build it in stages

Don't buy everything at once. Each stage is useful on its own, and each one teaches you what you need for the next.

| Stage | What you get | Rough cost | Difficulty |
|---|---|---|---|
| **0. Software only** | Learn the app with the simulator | free | none |
| **1. Projector + camera** | A digital battle map on your real table, tokens tracked by camera, you move minis by hand | €450–1,000 | easy (mounting only) |
| **2. Electronics on the desk** | Motors spinning on your desk, controlled by the app; learn safely before building the frame | €80–150 | beginner electronics |
| **3. The X/Y frame** | The machine under the table moves the magnet anywhere | €150–300 | the hardest stage: mechanics |
| **4. Magnet head** | The magnet lifts, grabs, turns and lets go of miniatures | €40–120 | moderate |

Prices are rough 2026 ranges in euros for AliExpress/Amazon-type shops. Check local prices.

### Stage 1: projector and camera

| Item | Qty | Notes | ≈ € |
|---|---|---|---|
| Short-throw projector, 1080p, ≥ 3,000 lumens | 1 | **Check that it can point straight down.** Many projectors overheat facing the floor. Laser/LED models are usually fine, or use a 45° mirror. | 350–800 |
| Webcam, 1080p, with manual/lockable focus | 1 | e.g. Logitech C920 class | 30–70 |
| Overhead mount (floor boom, C-stand or ceiling arm) | 1–2 | Must not wobble. The camera sits next to the projector. | 40–120 |
| HDMI cable 5 m + active USB extension 5 m | 1 each | from the PC to the ceiling | 20–35 |
| White matte surface (poster board / matte vinyl) | 1 | a clean screen on your table | 10–30 |
| Sticker paper for ArUco markers (25 mm, dictionary 4×4) | 1 pack | print, cut, stick on top of each mini | 10 |

After stage 1, run `start.bat --calibrate` to align camera and projector (see *Projector Not Aligned* under Troubleshooting in HARDWARE_GUIDE.md).

### Stage 2: electronics on the desk

| Item | Qty | Notes | ≈ € |
|---|---|---|---|
| Arduino Uno R3 (a clone is fine) | 1 | the brain of the machine | 8–25 |
| CNC Shield V3 | 1 | plugs on top of the Uno | 4–8 |
| Stepper drivers **TMC2209** (quiet) | 4 | Much quieter than A4988/DRV8825, which matters at a game table. Get heatsinks. | 15–30 |
| NEMA 17 stepper motor, 1.5–2 A | 3 | two for X (one per long side), one for Y | 30–45 |
| NEMA 17 "pancake" motor (20–25 mm thick) | 1 | turns the magnet plate | 8–12 |
| 12 V ≥ 5 A power brick (closed laptop-style) | 1 | **Avoid open mains power supplies** as a beginner. | 15–25 |
| Metal-gear servo **MG90S** | 2 | lifts the magnet; one spare. Better than the SG90. | 6–10 |
| Barrel-jack to screw-terminal adapter, jumper wires | 1 set | | 5 |

**Tool you must have:** a cheap multimeter (€15–25), needed to set the current on the stepper drivers.

### Stage 3: the X/Y frame under the table

**Easiest route:** buy a ready-made X/Y frame kit, sold as *laser engraver* or *pen plotter* frame kits built from V-slot aluminium. Pick one whose working area covers your table's play area. The kit replaces most of the list below, and many include motors and a controller.

**Build-it-yourself route** (the design in HARDWARE_GUIDE.md, 1200 × 800 mm):

| Item | Qty | Notes | ≈ € |
|---|---|---|---|
| 2020 **V-slot** aluminium extrusion | ~7 m total | Ask the shop to cut it: 2 × 1300, 3 × 900, plus braces. V-slot with wheels is easier to line up than steel rails. | 25–45 |
| V-slot gantry plates with wheels | 3 | two ride the long sides, one rides the cross bar | 15–30 |
| Corner brackets, M5 screws, T-nuts (kit) | 1 kit | | 15–25 |
| GT2 timing belt, 6 mm wide | ~7 m | | 8–12 |
| GT2 pulleys 20 teeth (5 mm bore) + idlers | 4 + 4 | | 8–12 |
| Belt tensioners / clamps | 4 | | 5 |
| Mechanical limit switches | 3 | for homing | 3–5 |
| Cable chain 10 × 15 mm | 2 m | keeps wires from snagging | 8–12 |
| 4-core wire for motors | 5 m | | 8 |

### Stage 4: magnet head and tabletop

| Item | Qty | Notes | ≈ € |
|---|---|---|---|
| Neodymium magnets N52, **10 × 3 mm** | 4 | on the rotating plate (2 used, 2 spare) | 5 |
| Neodymium magnets **6 × 2 mm** | 100 pack | two in every miniature base | 8–12 |
| PTFE (Teflon) pads / mouse skates | 1 pack | under the minis so they slide | 5–10 |
| Small plate, shaft, bearing for the lift | a few | 3D-printed parts help a lot (makerspace or print service) | 10–30 |
| Tabletop **4 mm tempered glass** 1200 × 800, polished edges | 1 | local glass shop. Much stiffer than acrylic (3 mm acrylic sags this wide). | 50–100 |
| Matte white vinyl / projection film for the top | 1 | the projection surface, and what minis slide on | 15–30 |

**Before buying the tabletop:** get a small offcut of the glass/acrylic you plan to use and test that a magnet under it can drag and turn a mini on top. This one test decides the magnet sizes.

### Tools

Multimeter · hex keys 2.5/3 mm · screwdrivers · spanner set · drill · tape measure + square · zip ties · double-sided tape. A soldering iron and access to a 3D printer are helpful but optional.

---

## What you need to learn (in this order)

1. **The app**, with `python main.py --sim-cnc`.
2. **Arduino IDE**: install it, plug in the Uno, upload a sketch.
3. **GRBL**: the free firmware that turns an Arduino into a CNC controller. Upload GRBL 1.1 to the Uno.
4. **Universal Gcode Sender (UGS)**: a free program to jog motors by hand and change GRBL `$` settings. Test every motor with UGS **before** using this app.
5. **Setting driver current (Vref)** with the multimeter. Every stepper driver guide shows this.
6. **Belt tension and squaring a frame**: any "V-slot build" video covers it.

Good search terms for videos: *"Arduino CNC shield GRBL tutorial"*, *"TMC2209 Vref"*, *"V-slot gantry build"*, *"DIY pen plotter build"*. A local **makerspace** can help with 3D printing, tools and advice.

---

## Safety

- Unplug the power **before** touching any wire. **Never unplug a motor while powered**: it destroys the driver instantly.
- Use a closed 12 V power brick, not an open mains supply, unless you know mains wiring.
- N52 magnets are strong. They pinch skin and snap together hard. Keep them away from phones, cards, pacemakers and **small children** (swallowed magnets are a medical emergency).
- Give the projector airflow. Don't let it face down unless its manual allows it.
- The red **Stop** button in the app halts the machine and drops the magnet. Know where it is.

---

## Handy commands

```bash
python main.py --sim-cnc                              # practise with the simulated magnet
python main.py                                        # full system (CNC + camera + projector)
python main.py --browser --no-cnc --no-vision --no-renderer   # dashboard only, in the browser
python tests/test_cnc_sim.py                          # check the magnet logic still works
python tests/test_dashboard_api.py                    # check damage, presets, scenery and safety
python tests/test_rules_engine.py                     # check initiative, attacks, saves, damage, death saves
python tests/test_game_api.py                         # check the phone app API, sync and the rulebook
node tests/check_i18n.js                              # check every text exists in Italian, English and Russian
python compendium/build_compendium.py                 # rebuild the Italian rulebook data from the SRD PDF
python make_icon.py                                   # rebuild the Aksarium icons
python make_scenery.py                                # rebuild the built-in scenery pictures
powershell -ExecutionPolicy Bypass -File create_shortcut.ps1  # recreate the desktop shortcut
```

On a tablet: connect to the same Wi-Fi and open `http://<your PC's IP>:8000`, then *Add to Home Screen*. It gets the Aksarium icon too. Players use `http://<your PC's IP>:8000/player` (the **📱 Giocatori** button shows it as a QR code).
