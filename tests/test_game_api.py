"""Checks for the game API: compendium, spawning monsters, combat over HTTP, the phone sync (WebSocket),
player requests answered with real dice and players limited to their own turn.

Run from the project folder:  python tests/test_game_api.py
"""
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
sys.path.insert(0, ROOT)

from fastapi.testclient import TestClient

import dashboard.master_dashboard as md
from config.settings import CELL_WIDTH_MM as CELL, CharacterSheet
from core.coordinates import CoordinateTransformer
from core.state_bus import StateBus

md.PRESETS_FILE = os.path.join(tempfile.mkdtemp(prefix="aksarium_game_"), "presets.json")
failures = []


def check(cond, msg):
    print(("PASS " if cond else "FAIL ") + msg)
    if not cond:
        failures.append(msg)


bus = StateBus()
bus.add_character(CharacterSheet(marker_id=1, name="Aria", char_type="pc", hp=30, max_hp=30, ac=16, strength=16,
                                 dexterity=12, level=3))
bus.update_miniature(1, 2.5 * CELL, 2.5 * CELL, 0)
server = md.DashboardServer(bus, CoordinateTransformer(), None)
client = TestClient(server.app)

r = client.get("/api/compendium/index", headers={"Accept-Encoding": "gzip"})
idx = r.json()
check(r.status_code == 200 and len(idx["monsters"]) > 300 and len(idx["spells"]) > 300,
      f"compendium index: {len(idx['monsters'])} monsters, {len(idx['spells'])} spells")
check(idx["meta"]["license"] == "CC-BY-4.0" and "Wizards" in idx["meta"]["attribution"]["it"],
      "attribution (CC-BY-4.0) is shipped with the data")
res = client.get("/api/compendium/search", params={"q": "palla di fuoco"}).json()["results"]
check(res and res[0]["id"] == "fireball", "search 'palla di fuoco' finds Fireball")
res = client.get("/api/compendium/search", params={"q": "velocita"}).json()["results"]
check(any("velocità" in x["name"]["it"].lower() for x in res), "search ignores accents (velocita -> velocità)")
e = client.get("/api/compendium/spells/fireball").json()
check(e["name"]["it"] == "Palla di fuoco" and e["auto"]["save"]["ability"] == "dex", "spell entry with automation")

r = client.post("/api/compendium/spawn", json={"monster_id": "goblin-warrior", "grid_col": 3, "grid_row": 2}).json()
gid = r["marker_id"]
cs = bus.get_character(gid)
check(cs and cs.name == "Goblin guerriero" and cs.ac == 15 and cs.actions, "spawned goblin has stats and actions")
st = client.get("/api/state").json()
check(st["characters"][str(gid)]["saves"]["dex"] == 2 and st["game"] is not None,
      "/api/state carries full sheets (saves) and the game view")

r = client.post("/api/character/give", json={"marker_id": 1, "kind": "weapon", "id": "longsword"}).json()
check(r["status"] == "ok" and bus.get_character(1).inventory[-1].ref == "weapon:longsword", "give a longsword")
r = client.post("/api/character/give", json={"marker_id": 1, "kind": "armor", "id": "chain-mail"}).json()
check(r["ac"] == 16, "chain mail sets AC 16")

# combat over HTTP
r = client.post("/api/combat/start", json={"marker_ids": [1, gid]}).json()
check(r["status"] == "ok" and r["game"]["combat"]["phase"] == "initiative", "combat starts, waits for Aria")
snap = client.get("/api/table", params={"mid": 1}).json()
req = [q for q in snap["game"]["requests"] if q["kind"] == "initiative"]
check(len(req) == 1 and snap["me"]["name"] == "Aria", "phone sees its initiative request and its sheet")
check(all("ac" not in t for t in snap["tokens"] if t["type"] == "enemy"), "players don't see monster AC")
check(all("hp" not in t for t in snap["tokens"] if t["type"] == "enemy"), "players don't see monster HP by default")

r = client.post("/api/combat/initiative", json={"marker_id": gid, "total": 5}).json()
check(r["status"] == "ok", "DM can set a creature's initiative by hand")
with client.websocket_connect("/ws/table?mid=1") as ws:
    first = ws.receive_json()
    check(first["game"]["requests"][0]["kind"] == "initiative", "WebSocket pushes the table to the phone")
    r = client.post("/api/play/answer", json={"marker_id": 1, "request_id": req[0]["id"], "nat": 19}).json()
    check(r["status"] == "ok" and r["result"]["total"] == 20, "real die 19 + Dex 1 = initiative 20")
    pushed = ws.receive_json()
    check(pushed["game"]["combat"]["phase"] == "running", "the change is pushed right away (combat running)")

snap = client.get("/api/table", params={"mid": 1}).json()
check(snap["game"]["combat"]["current"] == 1, "Aria (20) acts first")
opt = next(o for o in snap["me"]["options"] if o["id"] == "weapon-0")
r = client.post("/api/play/act", json={"marker_id": 1, "option_id": opt["id"], "targets": [gid],
                                       "source": "manual"}).json()
check(r["status"] == "ok" and r["result"]["stage"] == "attack", "phone starts an attack with real dice")
rid = r["result"]["id"]
r = client.post("/api/play/submit", json={"marker_id": 1, "resolution_id": rid, "attack_nats": {str(gid): 15}}).json()
check(r["result"]["targets"][0]["hit"], "natural 15 + 5 hits the goblin (AC 15)")
check("ac" not in r["result"]["targets"][0], "the phone's result hides the monster's AC")
r = client.post("/api/play/submit", json={"marker_id": 1, "resolution_id": rid, "damage": 12}).json()
check(bus.get_character(gid).hp == 0 and "dead" in bus.get_character(gid).conditions, "12 damage kills the goblin")
plog = client.get("/api/table", params={"mid": 1}).json()["game"]["log"]
dmg = [e for e in plog if e["type"] == "damage" and e["mid"] == gid]
check(dmg and "hp" not in dmg[-1], "the phone's log hides the monster's remaining HP")
dlog = client.get("/api/table", params={"dm": 1}).json()["game"]["log"]
check([e for e in dlog if e["type"] == "damage" and e["mid"] == gid][-1]["hp"] == 0, "the DM's log keeps it")

r = client.post("/api/play/move", json={"marker_id": 1, "path": [[3.5 * CELL, 2.5 * CELL], [4.5 * CELL, 2.5 * CELL]]})
check(r.status_code == 200 and r.json()["result"]["left"] == 4, "phone moves 2 squares, 4 left")
check(bus.get_miniature(1).x_mm == 4.5 * CELL, "the token moved (map-only mode without the magnet)")
r = client.post("/api/play/move", json={"marker_id": 1, "path": [[12.5 * CELL, 2.5 * CELL]]})
check(r.status_code == 409 and r.json()["code"] == "too_far", "too far -> refused with a code the phone translates")

r = client.post("/api/compendium/spawn", json={"monster_id": "goblin-warrior", "grid_col": 9, "grid_row": 9}).json()
check(server.game._combatant(r["marker_id"]) is not None, "a monster spawned mid-fight joins the initiative")
r = client.post("/api/play/end_turn", json={"marker_id": 1}).json()
check(r["status"] == "ok", "player ends the turn")
r = client.post("/api/play/move", json={"marker_id": 1, "path": [[5.5 * CELL, 2.5 * CELL]]})
check(r.status_code == 409 and r.json()["code"] in ("not_your_turn",), "moving on someone else's turn is refused")

r = client.get("/api/compendium/loot", params={"marker_id": gid}).json()
kinds = {g["kind"] for g in r["gear"]}
check(r["coins_gp"] >= 2 and "weapon" in kinds and "armor" in kinds,
      f"goblin loot: {r['coins_gp']} gp and its gear {[g['name']['it'] for g in r['gear']]}")
r = client.post("/api/character/coins", json={"marker_id": 1, "gp": 12}).json()
r = client.post("/api/character/coins", json={"marker_id": 1, "gp": 5}).json()
check(r["gp"] == 17, "coins stack in one purse (12 + 5 = 17 mo)")
r = client.post("/api/compendium/spawn", json={"monster_id": "adult-red-dragon", "grid_col": 18, "grid_row": 12,
                                                "join_combat": False}).json()
dragon = bus.get_character(r["marker_id"])
check({"fireball", "scorching-ray"} <= set(dragon.spell_ids), f"dragon's Spellcasting spells are linked: {dragon.spell_ids}")
opts = client.get("/api/combat/options", params={"marker_id": dragon.marker_id}).json()
check(opts["spell_dc"] == 20 and opts["spell_attack"] == 12, "the dragon casts with its own DC 20 and +12")
r = client.post("/api/character/class", json={"marker_id": 1, "class_id": "fighter", "level": 5}).json()
aria = bus.get_character(1)
check(aria.class_id == "fighter" and aria.proficiency_bonus == 3 and aria.saving_throws["STR"],
      "applying Guerriero level 5: proficiency +3, Str/Con save proficiencies")
check(any(a.startswith("Attacco extra") for a in aria.abilities), f"class features on the sheet: {aria.abilities[:4]}…")
r = client.get("/api/net/info").json()
check(r["player_url"].endswith("/player") and r["player_url"].startswith("http://"), f"player URL for the QR code: {r['player_url']}")
r = client.get("/api/qr.svg", params={"text": r["player_url"]})
check(r.status_code == 200 and r.text.lstrip().startswith("<?xml") or "<svg" in r.text, "QR code SVG")
r = client.get("/player")
check(r.status_code == 200 and "player.js" in r.text, "player page served")

print()
print("ALL PASSED" if not failures else f"{len(failures)} FAILED")
sys.exit(1 if failures else 0)
