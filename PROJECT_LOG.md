# D&D Interactive Table — Project Log

_What was asked, and what we built._

A physical D&D table with a projector, a computer-controlled magnetic mover under the table (CNC), a webcam that tracks ArUco markers on miniatures, and a browser dashboard that runs the whole game.

---

## System Overview

| Component | What it does | Code |
|---|---|---|
| Dashboard (web UI) | Map, characters, effects, camera feed, presets. Player/DM controls | `dashboard/` |
| Vision tracker | Webcam → detects ArUco markers → publishes token positions | `vision/vision_tracker.py` |
| CNC driver | Moves a magnet under the table to drag tokens | `cnc/cnc_driver.py` |
| Renderer | Projects map, tokens, auras and drawings onto the table | `renderer/` |
| State bus | Thread-safe shared state between all modules | `core/state_bus.py` |
| Main entry | Boots everything | `main.py` |

### Key geometry & rules
- Table: **1200 × 800 mm**, grid **24 × 16** (50 mm cells). Projector: **1280 × 720**.
- Token radius = `min(cellW, cellH) * 0.42 * size_cells`
- Aura radius = `size_cells * radius_mult * min(cellW, cellH)`
- Footprint (in grid cells): 0.5 = Small, 1 = Medium, 2 = Large, 3 = Huge, 4 = Gargantuan
- Nudge = ½ cell (25 mm); rotation step = 15°

### Environment
Python 3.14.3 · pygame-ce 2.5.7 (`import pygame`) · Pillow 12.3.0 · Node.js v24.13.0 · FastAPI 0.141.1 · httpx 0.28.1 · OpenCV (optional, for vision)

---

## What Was Asked → What We Built

### 1. Fade bug: drawings disappearing mid-stroke
**Asked:** Strokes started fading before they finished drawing, and the crosshatch pattern scaled incorrectly.

**Built:** Each stroke point now carries its own timestamp (`[x, y, t]`) and expiry uses `fade_elapsed >= fade_duration + last_t`. Stroke width is stored mm-relative and converted per display (`draw_scale` / `projector_width`). Crosshatch ticks render at correct scale.

**Files:** `core/state_bus.py` (`DrawingStroke.is_expired`), `renderer/renderer.py` (`_draw_strokes`)

---

### 2. Persistent buff/debuff "aura" glow system
**Asked:** Persistent glowing auras that scale with the size of the creature.

**Built:** `Aura` state (buff/debuff, color, radius multiplier, created time) per mini. Both the dashboard and the projector render a **pulsing radial glow + ring + inner ring** whose radius scales with `size_cells`. Effects panel lets you pick buff/debuff, color, and 1×–4× radius, and lists/removes active auras.

**Files:** `core/state_bus.py`, `renderer/renderer.py` (`_draw_auras`), `renderer/effects.py`, `dashboard/master_dashboard.py` (`/api/aura`, `/api/aura/remove`), `dashboard/static/dashboard.js` (`renderAurasAndEffects`), `dashboard/templates/dashboard.html`

---

### 3. Live webcam feed in the dashboard
**Asked:** A live camera panel (top-right) showing the ArUco markers so you can assign characters to physical tokens.

**Built:** A top-right panel streams the annotated camera view (`/api/camera_frame`, JPEG, refreshed ~every 400 ms). A green/red dot shows camera health. Detected marker IDs appear as chips under the feed — green if already assigned to a character, amber if unassigned — and clicking a chip opens the "create character" dialog pre-filled with that marker ID.

**Files:** `dashboard/master_dashboard.py` (`/api/camera_frame`), `vision/vision_tracker.py` (`get_frame_jpeg`), `dashboard/templates/dashboard.html`, `dashboard/static/dashboard.js`

---

### 4. Drag-and-drop miniatures with size-based footprints
**Asked:** Place NPC/PC/enemy tokens that occupy their real footprint on the grid.

**Built:** Token sizes via `size_cells`. The map shows the footprint (highlighted when selected), tokens are centered on a square, and selection uses footprint hit-testing. Roster rows and preset cards are **draggable onto the map** (HTML5 drag-and-drop) and snap to cells; map drag (pointer events, mouse + touch) also moves tokens live.

**Files:** `config/settings.py` (`CharacterSheet.size_cells`), `dashboard/static/dashboard.js` (`miniFootprint`, `isInFootprint`, `renderMap`), `dashboard/master_dashboard.py` (`/api/mini/place`), `dashboard/templates/dashboard.html`

---

### 5. Robust character deletion
**Asked:** Deleting a character should work reliably — the client used to show stale edit controls afterwards.

**Built:** `removeChar` now closes the edit panel, clears the local selection and removes the character from the roster **before** the API call. Server roundtrip verified. Pressing `Esc` also closes the edit panel.

**Files:** `dashboard/static/dashboard.js` (`removeChar`, `keydown` handler)

---

### 6. Reusable character presets
**Asked:** Save NPC/PC/enemy templates so you can reuse them instead of re-typing stats.

**Built:** A **Presets** section in the Chars tab. Fill the character sheet in the edit modal, hit "Save Current Edit as Preset". Presets persist to `character_presets.json` on the server, show category/size/HP/AC, and can be **Spawned** (auto-uses the next free marker ID), **Edited** (loads into the create-character modal), **Dragged onto the map**, or **Deleted**. When a character is spawned, its position can be set on the grid.

**Files:** `dashboard/master_dashboard.py` (`/api/presets/save|delete|load`, `_load_presets/_save_presets/_next_free_marker/_preset_summary`), `dashboard/static/dashboard.js`, `dashboard/templates/dashboard.html`, `config/settings.py` (`PRESETS_FILE`)

---

### 7. Tokens disappearing from the table "after a while"
**Asked:** A token put on the table vanishes after a while.

**Built:** Root cause found: stale-time pruning — the dashboard dropped any token not seen by the camera for 5 s and the projector after 2 s, so any brief marker loss (hand over token, glare, mis-detection) made it disappear. **Pruning removed:** tokens stay on the map once placed. `/api/state` now reports `seen` (currently in camera view) and `manual` per token; CNC collision avoidance still ignores long-stale tokens so the magnet stays safe.

**Files:** `dashboard/master_dashboard.py` (`/api/state`), `renderer/renderer.py` (`_draw_miniatures`, `_draw_auras`), `core/state_bus.py`

---

### 8. Click a token → apply a buff/debuff
**Asked:** Click a physical token on the table, then choose a buff or debuff for it.

**Built:** Tap/click a token to select it (footprint-aware, works with touch), then the Effects tab's aura panel applies buff/debuff/color/size to that token. Visualized on both the dashboard and the projector.

**Files:** `dashboard/static/dashboard.js` (`addAura`, selection handlers), `dashboard/templates/dashboard.html`, `renderer/renderer.py`

---

### 9. Drag a token to fix its position — without moving the magnet
**Asked:** If I made a mistake in positioning, drag the token with the mouse to adjust the position on the map, **without** moving the physical magnet under the table.

**Built:** A **Position Mode** toggle in the left panel:
- **Magnet** — drags / nudges / rotates the physical token via the CNC.
- **Virtual** — updates only the map; the magnet never moves.

Any virtual move **freezes camera tracking** for that token (a cyan `FIXED` badge appears), so vision can't snap the position back — exactly the "fix my mistake" case. Selecting a fixed token shows a **"Re-enable camera tracking"** button to resume following the marker. Nudge and rotate buttons route to their virtual counterparts automatically. Map drag works with mouse and touch, shows live feedback, and commits on release.

**Files:** `core/state_bus.py` (`manual_position`, `set_manual_position`, `clear_manual_position`), `dashboard/master_dashboard.py` (`/api/mini/move_virtual`, `/api/mini/nudge_virtual`, `/api/mini/rotate_virtual`, `/api/mini/tracking`), `vision/vision_tracker.py` (tracking suppressed for manual tokens), `dashboard/static/dashboard.js` (drag + `miniIsVirtual` routing), `dashboard/templates/dashboard.html`

---

### 10. Switching tokens: the magnet lets go of one and picks up the next (2026-09-22)
**Asked:** Move one figurine, then a second one, without the first one being dragged along — the magnet has to "unstick" from the first. Also: how should moving and rotating work?

**Built:** The CNC driver now runs every command as one job from a queue:
1. **Release** — if the magnet still holds a *different* token, drop the head first (that token stays behind).
2. **Travel** — head down, drive to the next token; the plate is turned *during* the travel so its magnets line up with that token's current angle (no twist on pickup).
3. **Pickup** → **drag** along the A* path → **rotate the short way** (350°→10° is +20°, not −340°).
4. **Hold** for `MAGNET_HOLD_SEC` (3 s) so follow-up nudges/turns on the same token skip the drop/pickup cycle; then drop automatically.
5. **Release check** — if the camera sees the dropped token move while the carriage drives away, the dashboard warns that the magnet did not let go. Optional `RELEASE_TWIST_DEG = 180` turns leftover attraction into repulsion before driving away.

Bugs fixed on the way: rotation was sent as axis `A`, which GRBL 1.1 on an Uno rejects (now `ROTATION_AXIS = "Z"`); every move reset the token's facing to 0°; GRBL's `ok` was treated as "move finished" (now a `G4` dwell waits for real completion); E-STOP didn't clear queued moves; home/engage ran on the web thread concurrently with moves. Pathfinding uses each token's real base size (before, two adjacent tokens blocked every path and the planner fell back to a straight line through them).

**Simulator:** `python main.py --sim-cnc`, or *Use simulator* in the dashboard, runs the same sequence against a fake gantry that moves tokens on the map — the whole flow can be tested without hardware.

**Files:** `cnc/cnc_driver.py` (rewritten; `SimulatedGrbl`), `cnc/pathfinding.py`, `core/state_bus.py` (`cnc_status`, `set_position`, sized obstacles), `config/settings.py` (`ROTATION_AXIS`, `PLATE_THETA_OFFSET_DEG`, `PLATE_ROTATION_SIGN`, `MAGNET_HOLD_SEC`, `RELEASE_CHECK_MM`, `RELEASE_TWIST_DEG`, `SIM_SPEEDUP`), `dashboard/master_dashboard.py` (`/api/cnc/cancel`, `cnc_sim` device, 503 when the magnet is offline), `main.py` (`--sim-cnc`)

---

### 11. New dashboard UI (2026-09-22)
**Asked:** Change and improve the UI.

**Built:** A three-column console — selected token on the left, the table in the middle, camera + party/effects/media/map on the right (drawers on tablets and phones).
- **Map is true to the table:** 3:2 aspect with square cells, battle-map rulers (A–X, 1–16), stronger line every 5 squares, dimmed area outside what players see. Large/Gargantuan tokens now sit on grid corners and match their footprint. Drawings are normalised to the table, so they land in the same place on the projector.
- **Safe magnet moves:** a single click only *plans* a move (ghost token, dashed line, distance in feet); click again, press Enter or *Move* to go. Dragging a token commits directly. Map-only moves stay instant.
- **The machine is visible:** carriage ring under the table (red when the magnet is up), travel/drag path, phase in the top bar ("driving to Goblin", "holding Elowen (2.1 s)"), move queue with *Clear waiting moves*, *Let go now*, and **Stop** always in the top bar.
- **Token card:** square, facing, AC, HP bar with −5/−1/+1/+5, D&D conditions as chips, camera status.
- Character sheet dialog for add + edit (+ save as preset), roster rows, spell effects with their size in feet, keyboard shortcuts (arrows nudge, Q/E turn, M mode, Enter confirm, Esc cancel).
- **Works offline:** Tailwind CDN removed; plain CSS with system fonts.
- Fixed: template read without UTF-8 on Windows (showed `â€”`), lists re-rendered every 150 ms (dropdowns closed and sliders jumped mid-use), taps fired two moves on touch screens, the camera image was polled (404s) with no camera, the service worker served a stale UI forever, "on camera" was shown for tokens placed by hand, fast move+nudge could arrive out of order.

**Files:** `dashboard/templates/dashboard.html`, `dashboard/static/dashboard.css` (new), `dashboard/static/dashboard.js` (rewritten, drawing engine kept), `dashboard/static/sw.js`, `dashboard/master_dashboard.py` (`Cache-Control: no-cache` for UI files, `x_mm/y_mm` targets)

---

### 12. Aksarium brand, desktop icon and a beginner guide (2026-09-23)
**Asked:** An original desktop icon under the name Aksarium, and a reminder of what the project is, what to buy and how to assemble it.

**Built:** A generated mark — a hooded golden miniature whose silhouette is the letter A (face opening = counter, red sash = crossbar), standing on the tabletop with a horseshoe magnet underneath and field lines rising through it. `make_icon.py` renders it with simplified 16–32 px frames, and writes the Windows icon, PWA/touch icons and a logo banner. The dashboard header, tab title, manifest and native window are now "Aksarium DM Table". `create_shortcut.ps1` puts the shortcut on the real Desktop folder with the new icon (replacing the old "Aksarium DND Master App" link). [START_HERE.md](START_HERE.md) explains the project and gives a staged build plan with a shopping list.

**Files:** `make_icon.py`, `assets/aksarium_icon.ico|.png`, `assets/aksarium_logo.png`, `app.ico`, `app_icon.png`, `dashboard/static/icons/`, `create_shortcut.ps1`, `START_HERE.md`, `dashboard/templates/dashboard.html`, `dashboard/master_dashboard.py` (manifest), `main.py`, `window.py`

---

### 13. Languages, meters, area damage, scenery, presets, hover help (2026-09-23)
**Asked:** Italian and Russian; meters as well as feet; area spells like dragon breath should damage everyone inside; buildings and surroundings; presets couldn't be made; more explanation when hovering over things.

**Built:**
- **Languages:** English, Italian, Russian (official D&D terms: PF/CA, хиты/КД), chosen in the ⚙ menu; the first visit follows the browser language. All text lives in `dashboard/static/i18n.js`; server errors carry a `code` the dashboard translates.
- **Units:** feet or meters in the ⚙ menu (1 square = 5 ft = 1.5 m) for distances, spell sizes, speeds and the custom area size. Data is still stored in feet.
- **Area attacks:** select the caster, pick a spell, aim on the map (live preview highlights who is inside; 5e cone = 53°, lines 5 ft wide, points of origin on grid corners). A panel rolls the damage once, lists every target with Hit / Saved-for-half, and *Apply damage* updates HP (temp HP first). Built-in: dragon's breath, burning hands, cone of cold, fireball, shatter, lightning bolt, spirit guardians, plus a custom area. The projector now draws circles at the true scale and lines in the aimed direction (both were wrong before).
- **Scenery:** 18 top-down objects generated by `make_scenery.py` into `media_library/scenery/` (tree, house, tower, wall, door, fence, pond, campfire, crates…). Placed from the new Objects tab, snapped to the grid, turnable 90°, shown on the projector (its rotation direction was also mirrored before — fixed).
- **Presets:** clear *New preset* button (sheet opens in preset mode), *Edit* opens the full preset, *Save as preset* on the token card, and *Add starter monsters* (goblin, orc, skeleton, zombie, wolf, bandit, ogre, owlbear, young red dragon).
- **Hover help:** every control explains itself after a moment (press-and-hold on touch); hovering a token shows HP, AC, speed, conditions and camera state; hovering an object shows its size and visibility. Can be turned off in ⚙.
- **Security fix:** `/api/media/*` and `/api/media/delete` accepted `../` paths, so a request could read or delete any file on the PC. Now restricted to the media folder; built-in scenery can't be deleted.

**Files:** `dashboard/static/i18n.js` (new), `dashboard/static/dashboard.js`, `dashboard/templates/dashboard.html`, `dashboard/static/dashboard.css`, `dashboard/master_dashboard.py` (`/api/character/damage`, aimed `/api/effect`, media path guard, error codes, full preset sheet), `renderer/effects.py`, `renderer/renderer.py`, `make_scenery.py`, `media_library/scenery/`, `tests/test_dashboard_api.py`

### 14. The rulebook in Italian: compendium from the official SRD 5.2.1 (2026-09-27)
**Asked:** a complete D&D manual with monsters and their stats, loot, weapons and items, *specifically in Italian*, plus every ability and spell to give to players. The books at home are paper copies, so the data had to come from a legal online source.

**Built:**
- **Sources (legal):** the official Italian *SRD 5.2.1* PDF from Wizards of the Coast (CC-BY-4.0) and the English structured data of the open-source `5e-bits/5e-database` 2024 set (MIT; content CC-BY-4.0). No pirated books. The attribution line ships with the data and is shown in the app.
- **`compendium/build_compendium.py`** reads the PDF by layout (two columns, full-width tables, wrapped cells, run-in labels) with `compendium/pdf_reader.py`, then pairs every Italian entry with its English twin by *content* (numbers, dice, DCs, ranges, rarity, name words), not by name. English gives the machine-readable rules; Italian gives the text the table reads.
- **Result (`compendium/data/compendium.json`, 3.3 MB; 31 KB gzipped index):** 330 monsters with full stat blocks and automation (attack bonus, reach/range, save ability + DC + half/none, area shape and size, damage dice and types, recharge), 339 spells (level, school, classes, range, components, duration, attack/save/area/damage, cantrip and upcast scaling, healing), 258 magic items, 38 weapons (dice, properties, mastery, range in squares), 13 armors, 12 classes (traits, 20-level progression, features by level, subclass, spell slots), species and backgrounds, 17 feats, 154 glossary entries (the 15 conditions linked), and 11 rules chapters.
- Known limits: 16 magic items and the Octopus have no English twin in the dataset (the Italian text is complete, only the automation is missing). The two-line column titles of class tables are shown as a caption.

**Files:** `compendium/` (new: `build_compendium.py`, `pdf_reader.py`, `sources/`, `data/compendium.json`, `README.md`), `game/compendium.py`, `game/loot.py`

### 15. Rules engine, combat tracker and the phone app for players (2026-09-27)
**Asked:** a phone version where every player can roll digitally or type in the real die; precise initiative and turns; monsters' AC and saving throws decide automatically whether damage is full, half or none. Then: the phone synchronized with the game, so a player moves on their turn and can plan moves and see ranges or trajectories even when it isn't their turn; Android and iOS; the DM on PC or iPad.

**Built:**
- **Rules engine (`game/`):** `dice.py` (notation, crits double the dice, advantage), `rules.py` (modifiers, saves, 2024 grid distance, advantage/disadvantage from conditions and long range, auto-crit on paralyzed/unconscious within 5 ft, auto-failed Str/Dex saves, resistance then vulnerability, temp HP, instant death, concentration DC, area geometry), `table.py` (server-authoritative game: initiative with tie-breaks, turn order, rounds, movement budget per turn and Dash, action economy, recharge rolls at turn start, death saves, concentration checks, spell slots, requests answered from phones, a structured log), `sheet.py` (monster to sheet, PC weapon/spell options, class slots).
- **Actions resolve step by step:** attack d20s (digital or entered) → hit/miss/crit vs AC → damage (digital or entered; crits double the dice) → saves (monsters automatic, players asked on the phone) → full/half/none → immunity/resistance/vulnerability → HP, 0 HP, death, concentration. Spells use the caster's DC and attack bonus. Monsters use the numbers in their Spellcasting action, and the spells they list are linked automatically.
- **Phone app (`/player`):** a web app (PWA) for Android and iPhone without an app store; Italian by default. Join by name and character. Live over a WebSocket (`/ws/table`, with polling as a fallback). Map with pinch and pan; turn banner with sound and vibration; move by drawing a square-by-square path within the speed (confirm → magnet or map move); plan at any time and share the plan; weapons and spells with range rings and area templates (cone, line, sphere, cube, emanation) that highlight who is caught; real-dice or digital rolls; requests (initiative, saves, death saves, concentration, checks); free dice roller; sheet; log. Players never see monster AC or exact HP (the DM can reveal HP).
- **DM dashboard:** *Scontro* tab (start, begin, next, previous, end, initiative entry, pending rolls with *roll for all*, the selected or current creature's actions with targeting on the map, real-dice entry for the DM, latest results, ask a player for a roll, long rest, table rules, the log); *Manuale* tab (search and filter the Italian compendium; stat blocks; put monsters on the table with a click, several at once and numbered; teach spells, give items, apply a class with its features; loot); **📱 Giocatori** QR code for the phones; current-turn ring, dice badges and players' shared plans on the map.
- **Loot (house rule, labeled as such):** coins by CR, the monster's own gear matched to compendium weapons and armor, and a chance of a magic item whose rarity fits the CR. One click gives each piece to a character.
- **Shared geometry:** `dashboard/static/rules_geo.js` mirrors `game/rules.py`, so the phone preview, the DM preview and the server agree.
- **Translations:** every new text in Italian, English and Russian (`i18n_game.js`, `i18n_player.js`, `i18n_dm.js`); `node tests/check_i18n.js` checks all 358 keys.

**Files:** `game/*` (new), `dashboard/game_routes.py` (new), `dashboard/templates/player.html`, `dashboard/static/player.js`, `player.css`, `rules_geo.js`, `dm_game.js`, `i18n_game.js`, `i18n_player.js`, `i18n_dm.js` (new), `dashboard/master_dashboard.py`, `dashboard/templates/dashboard.html`, `dashboard/static/dashboard.js` (four small hooks), `dashboard.css`, `sw.js`, `config/settings.py` (automation fields on `CharacterSheet`, `ref` on `InventoryItem`), `requirements.txt` (`segno` for the QR code), `tests/test_rules_engine.py`, `tests/test_game_api.py`, `tests/check_i18n.js`

---

## API Reference (subset)

| Endpoint | Purpose |
|---|---|
| `GET /api/state` | Full dashboard state: grid, minis (`seen`, `manual`, `size_cells`), characters, auras, presets, visible markers |
| `GET /api/camera_frame` | Latest annotated camera image (JPEG) |
| `POST /api/mini/place` | Place/spawn a marker at a grid cell |
| `POST /api/mini/move_virtual` | Move on map only (no magnet), freezes tracking |
| `POST /api/mini/nudge_virtual` / `rotate_virtual` | Virtual nudge / rotate |
| `POST /api/mini/tracking` | Re-enable (or freeze) camera tracking for a token |
| `POST /api/move` / `nudge` / `rotate` / `face_target` | Physical (magnet) motion — queued; `move` accepts `x_mm/y_mm` or `target_col/target_row`; 503 if the magnet is offline |
| `POST /api/cnc/cancel` / `disengage` / `home` / `estop` | Clear waiting moves / let go now / home / emergency stop |
| `POST /api/device/reconnect` `{device: "cnc" \| "cnc_sim"}` | Connect the Arduino, or start the simulated gantry |
| `POST /api/effect` | One-shot 3D effects (cone/circle/line…) |
| `POST /api/aura` / `aura/remove` | Add / remove a persistent buff/debuff |
| `POST /api/presets/save|delete|load` | Character preset management |
| `POST /api/character/add|update|remove` | Character sheet CRUD |
| `POST /api/stroke/*`, `fade_hold`, `background/*`, `media/*`, `image/*`, `visible_region`, `device/*` | Drawing, media, regions, devices |
| `GET /api/compendium/index` · `/search?q=` · `/{kind}/{id}` · `/loot?monster_id=` | Italian rulebook: gzipped index, accent-insensitive search, full entries, house-rule loot |
| `POST /api/compendium/spawn` | Put a compendium monster on the table (full stats; joins a running fight) |
| `POST /api/character/learn` · `give` · `class` · `coins` | Teach a spell, give a weapon/armor/item (armor sets AC), apply a class, add gold |
| `POST /api/combat/start` · `begin` · `next` · `prev` · `end` · `add` · `remove` · `initiative` | Combat tracker (DM) |
| `POST /api/combat/act` · `submit` · `cancel` · `answer` · `auto_answer` · `request_roll` · `hp` · `long_rest` · `settings` · `move` | Actions resolved by the rules engine, dice entry, requests, table rules (DM) |
| `GET /api/combat/options?marker_id=` | A creature's attacks, actions and spells with its caster numbers |
| `GET /player` · `WS /ws/table?mid=` · `GET /api/table?mid=` | Phone app page, live sync, polling fallback |
| `GET /api/play/characters` · `POST /api/play/join, act, submit, answer, move, dash, end_turn, plan, roll, cancel` | Player actions (limited to their own turn in combat) |
| `GET /api/net/info` · `/api/qr.svg?text=` | LAN address and QR code for the phones |

---

## Testing

Automated suites (all passing) live outside the repo, in the temp workspace:
- `test_aura.py` — state-level aura + fade logic
- `test_aura_api.py` — FastAPI `TestClient`: size in state, aura add/remove, **persistence of stale tokens, virtual move blocking vision overwrite, re-tracking**
- `test_patterns.py` — pygame renderer patterns (solid/dashed/dotted/crosshatch/fade, expiry)
- `test_patterns.js` — headless canvas map render, footprint radii, aura glow, effects

In the repo: `python tests/test_dashboard_api.py` — 15 checks: area damage and temp HP, aimed effects, presets, scenery files, media path safety, translated error codes.

In the repo: `python tests/test_rules_engine.py` — 54 checks with seeded dice: initiative order and tie-breaks, manual vs digital rolls, attacks vs AC, natural 1 and 20, crits, movement budget, Dash, occupied squares, dragon breath (cone targeting, Dex saves → half or full, fire resistance, fire immunity), unconscious vs instant death, death saves, concentration DC, recharge, spell slots, Magic Missile, cantrip and upcast scaling, conditions.

In the repo: `python tests/test_game_api.py` — 39 checks over HTTP and WebSocket: compendium index, search and entries, spawning, giving weapons and armor, combat start, phone requests and push, attack with real dice, hidden monster AC and HP for players, movement limits and turn enforcement, loot and coins, monster spellcasting, applying a class, QR.

In the repo: `node tests/check_i18n.js` — every text key exists in Italian, English and Russian.

In the repo: `python tests/test_cnc_sim.py` — 28 checks on the simulated gantry: drop A → travel → pick up B, A stays put, hold/auto-release, no re-pickup while holding, short-way rotation on the Z axis, detour around a blocking token, API errors when the magnet is offline, facing kept on move, E-STOP clears the queue.

Run `python -m py_compile …` / `node --check …` before shipping JS/Python changes, then a `--browser --no-cnc --no-vision --no-renderer` smoke boot on port 8000.

---

## Run It

```powershell
cd path\to\dm-table
python main.py                # full system (CNC + camera + projector)
python main.py --browser --no-cnc --no-vision --no-renderer   # UI-only smoke test
python main.py --sim-cnc      # no Arduino: simulated gantry moves the tokens on the map
```

Dashboard: `http://localhost:8000`

---

## Ideas Not Yet Built (backlog)

- ~~Initiative tracker with round/turn highlighting~~ — done (#15)
- ~~Rules compendium, monster stat blocks, loot~~ — done (#14, #15)
- ~~Player phones: dice, turns, saves~~ — done (#15)
- Difficult terrain and cover (+2/+5) in movement and attacks (the DM applies them by hand for now)
- Conditions applied automatically by spells (e.g. Hold Person → Paralyzed on a failed save); today the log shows the failed save and the DM adds the condition
- Multi-beam spells (Eldritch Blast, Scorching Ray) as one action; today each beam is a separate attack
- Save and load the whole session (characters, combat, map)
- ~~Quick damage/heal on tokens, conditions menu (D&D list)~~ — done (#11)
- ~~Distance/ruler tool with feet readout~~ — planned moves and hover show feet (#11); free ruler still open
- ~~Spell template placement (cone/sphere/line drag)~~ — done (#13, #15)
- Player-facing screen (DM-only content hidden) + fog of war
- ~~Dice roller~~ — on the phones and for the DM (#15); showing rolls on the projector is still open
- Marker tracking smoothing (Kalman/low-pass) to remove jitter
- Camera calibration UI from the dashboard
- Full campaign save/load (snapshot of characters, minis, terrain, images, auras, strokes)
- ~~Magnet path preview before committing a move~~ — straight-line preview + live A* path while dragging (#11)
- ~~Move queue / multi-token scheduling~~ — done (#10)
- Plate calibration helper in the dashboard (measure `PLATE_THETA_OFFSET_DEG`)