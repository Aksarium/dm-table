# Aksarium DM Table

A Dungeons & Dragons table that runs the battle for the Dungeon Master. A projector draws the map on the tabletop, a webcam tracks the miniatures, a magnet under the table moves them, and players take their turns from their phones.

![The DM dashboard during a fight](docs/dashboard.png)

**Status:** the software works today, with a simulator standing in for the hardware. The physical table isn't built yet.

## What it does

- **DM dashboard:** the battle map, tokens, hit points, conditions, drawings, scenery and spell areas, on a PC or tablet. In English, Italian and Russian.
- **Phone app for players:** scan a QR code, pick a character and play. Players move, attack, cast and roll from the phone, or type in the number on their real dice.
- **Rules engine:** initiative, attacks against AC, saving throws, area damage, resistances, death saves, concentration and spell slots.
- **Moving miniatures:** a driver for a GRBL machine under the table picks up one miniature, drags it around the others and lets go before it fetches the next. It includes a simulator.
- **Camera tracking:** OpenCV reads the ArUco marker on each miniature, so the map always matches the table.
- **Rulebook:** 330 monsters, 339 spells and 258 magic items, searchable in Italian with the English names alongside.

<img src="docs/phone.png" alt="The phone app on a player's turn" width="260">

## Try it without any hardware

```
pip install -r requirements.txt
python main.py --browser --sim-cnc --no-vision --no-renderer
```

The dashboard opens at `http://localhost:8000`. For phones on the same Wi-Fi, press **Players** and scan the code.

## How it's organised

| Folder | What's inside |
| --- | --- |
| `dashboard/` | Web server (FastAPI, WebSockets), the DM dashboard and the phone app |
| `game/` | Dice, rules, combat tracker and loot |
| `cnc/` | Magnet driver, path finding and the simulator |
| `vision/`, `calibration/` | Marker tracking, and lining up the camera with the projector |
| `renderer/` | What the projector shows on the table |
| `compendium/` | Rulebook data and the parser that builds it |
| `core/`, `config/` | Shared state, coordinates and settings |

[START_HERE.md](START_HERE.md) is the full guide, [HARDWARE_GUIDE.md](HARDWARE_GUIDE.md) covers the wiring and the frame, and [PROJECT_LOG.md](PROJECT_LOG.md) lists what was built and why.

## Tests

136 checks cover the rules engine, the web API, the dashboard and the simulated magnet. One more script checks that every text exists in all three languages.

```
python tests/test_rules_engine.py
python tests/test_game_api.py
python tests/test_dashboard_api.py
python tests/test_cnc_sim.py
node tests/check_i18n.js
```

The API tests also need `httpx`.

## Next steps

- [ ] Build the table: projector and camera first, then the magnet frame
- [ ] Difficult terrain and cover
- [ ] Conditions that spells apply on their own, such as paralysis after a failed save
- [ ] Save and load a whole session

## Rules content and licences

This work includes material from the System Reference Document 5.2.1 ("SRD 5.2.1") by Wizards of the Coast LLC, available at https://www.dndbeyond.com/srd. The SRD 5.2.1 is licensed under the Creative Commons Attribution 4.0 International License, available at https://creativecommons.org/licenses/by/4.0/legalcode.

The English rules data comes from [5e-bits/5e-database](https://github.com/5e-bits/5e-database), under the MIT licence in `compendium/sources/5e-database-LICENSE.md`.

This is a personal project. Wizards of the Coast doesn't endorse it.
