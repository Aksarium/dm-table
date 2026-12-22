"""Checks for the rules engine: dice, initiative order, attacks vs AC, saves (full/half/none), resistances,
requests answered with real dice, movement budgets, death saves, concentration and recharge.

Run from the project folder:  python tests/test_rules_engine.py
"""
import os
import random
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
sys.path.insert(0, ROOT)

from config.settings import CELL_WIDTH_MM, CharacterSheet, InventoryItem
from core.state_bus import StateBus
from game import dice, rules
from game.compendium import Compendium
from game.sheet import monster_to_sheet
from game.table import RuleError, TableGame

failures = []
CELL = CELL_WIDTH_MM


def check(cond, msg):
    print(("PASS " if cond else "FAIL ") + msg)
    if not cond:
        failures.append(msg)


class FixedRng(random.Random):
    """randint returns queued values first (so a test can say "the d20 shows 17"), then a seeded stream."""

    def __init__(self):
        super().__init__(7)
        self.queue = []

    def randint(self, a, b):
        if self.queue:
            v = self.queue.pop(0)
            assert a <= v <= b, (v, a, b)
            return v
        return super().randint(a, b)


def at(col, row):
    return ((col + 0.5) * CELL, (row + 0.5) * CELL)


# ------------------------------------------------------------------ dice
r = dice.roll("2d6+3", random.Random(1))
check(r.total == sum(v for _, v in r.dice) + 3 and len(r.dice) == 2, "2d6+3 rolls two dice plus 3")
check(len(dice.roll("2d6+3", random.Random(1), crit=True).dice) == 4, "critical hit doubles the dice, not the bonus")
check(dice.average("17d6") == 59 and dice.average("1d10+8") == 13, "averages match the stat blocks (59, 13)")
try:
    dice.parse("2d6+rm -rf")
    check(False, "garbage dice rejected")
except ValueError:
    check(True, "garbage dice rejected")
check(dice.combine_modes(True, True) == "normal", "advantage + disadvantage cancel out")

# ------------------------------------------------------------------ table setup
comp = Compendium()
check(comp.available, "compendium.json is built")
bus = StateBus()
moves = []


def mover(mid, x, y):
    moves.append((mid, x, y))
    bus.set_manual_position(mid, x_mm=x, y_mm=y)


rng = FixedRng()
game = TableGame(bus, comp, CELL, mover=mover, rng=rng)

# PC fighter with a longsword, PC wizard, and two monsters from the Italian compendium
fighter = CharacterSheet(marker_id=1, name="Aria", char_type="pc", hp=24, max_hp=24, ac=16, strength=16,
                         dexterity=12, constitution=14, level=3, proficiency_bonus=2, speed_ft=30,
                         saving_throws={"STR": True, "CON": True})
fighter.inventory = [InventoryItem(name="Spada lunga", ref="weapon:longsword", equipped=True)]
wizard = CharacterSheet(marker_id=2, name="Bruno", char_type="pc", hp=14, max_hp=14, ac=12, dexterity=14,
                        intelligence=16, level=5, proficiency_bonus=3, class_id="wizard", spell_ability="int",
                        spell_ids=["fireball", "fire-bolt", "magic-missile", "shield"])
bus.add_character(fighter)
bus.add_character(wizard)

gob = monster_to_sheet(comp.get("monsters", "goblin-warrior"))
check(gob["name"] == "Goblin guerriero" and gob["ac"] == 15 and gob["save_bonus"]["dex"] == 2,
      "compendium goblin -> sheet (Italian name, AC 15, Dex save +2)")
drag = monster_to_sheet(comp.get("monsters", "adult-red-dragon"))
check("fire" in drag["immunities"] and drag["size_cells"] == 3, "dragon sheet: fire immunity, Huge (3 squares)")

from dashboard.master_dashboard import DashboardServer  # noqa: E402  (sheet builder)
g1 = DashboardServer._build_sheet(dict(gob, marker_id=10))
g2 = DashboardServer._build_sheet(dict(gob, marker_id=11, name="Goblin 2"))
dr = DashboardServer._build_sheet(dict(drag, marker_id=20))
for cs in (g1, g2, dr):
    bus.add_character(cs)
bus.update_miniature(1, *at(5, 5), 0)
bus.update_miniature(2, *at(3, 8), 0)
bus.update_miniature(10, *at(6, 5), 0)      # adjacent to Aria
bus.update_miniature(11, *at(9, 9), 0)
bus.update_miniature(20, *at(14, 4), 0)     # 3x3 dragon: centre of a square here (odd size)

check(rules.distance_sq(at(5, 5), 1, at(6, 5), 1, CELL) == 1, "adjacent creatures are 1 square (5 ft) apart")
check(rules.distance_sq(at(5, 5), 1, at(8, 8), 1, CELL) == 3, "diagonals count 1 square each (2024 grid)")

# ------------------------------------------------------------------ initiative
rng.queue = [11, 4, 9]          # g1, g2, dragon roll d20 in the order they're added
game.start_combat([1, 2, 10, 11, 20])
reqs = game.requests_for()
check(sorted(r["mid"] for r in reqs if r["kind"] == "initiative") == [1, 2], "PCs get an initiative request")
check(game.combat["phase"] == "initiative", "combat waits for the players' initiative")
game.answer(next(r["id"] for r in reqs if r["mid"] == 1), nat=15, mid=1)      # real die: 15 + Dex 1 = 16
check(game._combatant(1)["init"] == 16, "manual initiative: natural 15 + Dex +1 = 16")
try:
    game.answer(next(r["id"] for r in game.requests_for(2)), nat=12, mid=1)
    check(False, "a player can't answer someone else's roll")
except RuleError as e:
    check(e.code == "not_your_request", "a player can't answer someone else's roll")
game.answer(next(r["id"] for r in game.requests_for(2)), nat=None, mid=2)      # digital roll on the phone
check(game.combat["phase"] == "running" and game.combat["round"] == 1, "all initiatives in -> round 1 starts")
order = [c["mid"] for c in game.combat["order"]]
inits = [c["init"] for c in game.combat["order"]]
check(inits == sorted(inits, reverse=True), f"turn order sorted by initiative {inits}")
check(game._combatant(20)["init"] == 9 + 12, "dragon initiative uses its +12 initiative modifier")

# go to Aria's turn
guard = 0
while game.current_mid() != 1 and guard < 10:  # noqa
    game.next_turn()
    guard += 1
check(game.current_mid() == 1, "turns advance to Aria")

# ------------------------------------------------------------------ player attack with real dice
opts = {o["id"]: o for o in game.options(1)}
check("weapon-0" in opts and opts["weapon-0"]["auto"]["attack"]["bonus"] == 5,
      "longsword to-hit = Str +3 + proficiency +2 = +5")
res = game.act(1, "weapon-0", targets=[10], source="manual", by_player=True)
check(res["stage"] == "attack", "manual action waits for the attack die")
res = game.submit_rolls(res["id"], attack_nats={"10": 12}, by_mid=1)   # 12 + 5 = 17 vs AC 15 -> hit
t = res["targets"][0]
check(t["hit"] and not t["crit"] and t["total"] == 17, "natural 12 + 5 = 17 hits AC 15")
check(res["stage"] == "damage", "hit -> waits for the damage dice")
res = game.submit_rolls(res["id"], damage=7, by_mid=1)
check(bus.get_character(10).hp == 3 and res["stage"] == "done", "7 damage from the real dice: goblin 10 -> 3 HP")

res = game.act(1, "weapon-0", targets=[10], source="manual", by_player=True)
res = game.submit_rolls(res["id"], attack_nats={"10": 1}, by_mid=1)
check(not res["targets"][0]["hit"] and res["stage"] == "done", "natural 1 always misses")
rng.queue = [20, 4, 3]
res = game.act(1, "weapon-0", targets=[10], source="auto", by_player=True)
t = res["targets"][0]
check(t["crit"] and len(t["damage"][0]["dice"]["dice"]) == 2, "natural 20 = critical: 2d8 instead of 1d8")
check("dead" in bus.get_character(10).conditions, "goblin at 0 HP is dead")

try:
    game.act(2, "spell-fire-bolt", targets=[11], by_player=True)
    check(False, "acting out of turn is refused")
except RuleError as e:
    check(e.code == "not_your_turn", "acting out of turn is refused")

# ------------------------------------------------------------------ movement budget
b = game.movement_budget(1)
check(b["total"] == 6 and b["left"] == 6, "30 ft speed = 6 squares")
game.move(1, [at(5, 4), at(5, 3)], by_player=True)
check(game.movement_budget(1)["left"] == 4 and moves[-1][0] == 1, "moving 2 squares leaves 4; magnet asked to move")
try:
    game.move(1, [at(5, 9)], by_player=True)
    check(False, "moving past your speed is refused")
except RuleError as e:
    check(e.code == "too_far" and e.info["left"] == 4, "moving past your speed is refused")
bus.set_manual_position(2, x_mm=at(5, 5)[0], y_mm=at(5, 5)[1])     # Bruno steps next to Aria
try:
    game.move(1, [at(5, 4), at(5, 5)], by_player=True)
    check(False, "ending in an occupied square is refused")
except RuleError as e:
    check(e.code == "occupied", "ending in an occupied square is refused")
bus.set_manual_position(2, x_mm=at(3, 8)[0], y_mm=at(3, 8)[1])
try:
    game.dash(1)
    check(False, "Dash after attacking is refused (the Attack action was used)")
except RuleError as e:
    check(e.code == "action_used", "Dash after attacking is refused (the Attack action was used)")
game._combatant(1)["action"] = False           # as if Aria hadn't attacked this turn
game.dash(1)
check(game.movement_budget(1)["left"] == 10, "Dash doubles the movement (12 - 2 used = 10)")
game.next_turn(by_mid=1)
check(game.current_mid() != 1, "player ends the turn from the phone")

# ------------------------------------------------------------------ dragon breath: save -> full / half / none
for _ in range(10):
    if game.current_mid() == 20:
        break
    game.next_turn()
dr_opts = {o["name"]["it"]: o for o in game.options(20)}
breath = next(o for n, o in dr_opts.items() if n.startswith("Soffio di fuoco"))
bus.update_character(2, resistances=["fire"])                 # Bruno has fire resistance
bus.update_character(1, hp=30, max_hp=40)
hp_g2 = bus.get_character(11).hp
rng.queue = [6] * 17                                          # 17d6 all sixes = 102 damage
res = game.act(20, breath["id"], aim={"x_mm": at(3, 5)[0], "y_mm": at(3, 5)[1]})
names = sorted(t["name"] for t in res["targets"])
check("Aria" in names and "Bruno" in names and "Goblin 2" not in names,
      f"60-ft cone toward the party catches Aria and Bruno, not the goblin behind the dragon ({names})")
check(res["stage"] == "saves" and len(game.requests_for(1)) == 1 and len(game.requests_for(2)) == 1,
      "players get a Dex saving throw request (DC 21)")
req1 = game.requests_for(1)[0]
check(req1["ability"] == "dex" and req1["dc"] == 21, "save request: Dexterity DC 21")
game.answer(req1["id"], nat=20, mid=1)           # 20 + 1 = 21 -> success -> half
game.answer(game.requests_for(2)[0]["id"], nat=3, mid=2)   # fail -> full, resisted
a_hp, b_hp = bus.get_character(1).hp, bus.get_character(2).hp
check(a_hp == 0, f"Aria saved: half of 102 = 51 -> 0 HP ({a_hp})")
check("unconscious" in bus.get_character(1).conditions and "dead" not in bus.get_character(1).conditions,
      "PC at 0 HP falls unconscious (leftover 21 < max HP 40, so no instant death)")
check(b_hp == 0 and "dead" in bus.get_character(2).conditions,
      "Bruno failed: 102 resisted -> 51, leftover 37 >= 14 max HP -> instant death")

# ------------------------------------------------------------------ death saves
bus.update_character(2, conditions=[], hp=14)
for _ in range(10):
    game.next_turn()
    if game.current_mid() == 1:
        break
ds = [r for r in game.requests_for(1) if r["kind"] == "death_save"]
check(len(ds) == 1, "unconscious PC gets a death saving throw at the start of the turn")
game.answer(ds[0]["id"], nat=20, mid=1)
check(bus.get_character(1).hp == 1 and "unconscious" not in bus.get_character(1).conditions,
      "natural 20 on a death save: back up with 1 HP")

# ------------------------------------------------------------------ concentration + immunity + half/none
game.settings["enforce_turns"] = False
bus.update_character(2, concentration="", slots_used=[0] * 9)
res = game.act(2, "spell-fireball", aim={"x_mm": 14 * CELL, "y_mm": 4 * CELL}, slot_level=3, source="auto")
dtarget = next((t for t in res["targets"] if t["mid"] == 20), None)
check(dtarget is not None and dtarget.get("final") == 0, "fireball on the red dragon: immune to fire -> 0")
check(bus.get_character(2).slots_used[2] == 1, "casting Fireball used a 3rd-level slot")
check(game.combat_view()["order"] and res["save_dc"] == 8 + 3 + 3, "wizard save DC = 8 + Int 3 + prof 3 = 14")
bus.update_character(2, slots_used=[4, 3, 2, 0, 0, 0, 0, 0, 0])
try:
    game.act(2, "spell-fireball", aim={"x_mm": 14 * CELL, "y_mm": 4 * CELL}, slot_level=3)
    check(False, "no 3rd-level slots left -> refused")
except RuleError as e:
    check(e.code == "no_slot", "no 3rd-level slots left -> refused")

bus.update_character(20, concentration="hold-person")
before = len(game.log)
game.damage(20, 40, source="test")
conc = [e for e in list(game.log)[before:] if e["type"] == "concentration"]
check(len(conc) == 1 and conc[0]["dc"] == 20, "40 damage -> automatic Con save DC 20 for a concentrating monster")

# recharge: breath marked as used, can't be used again until recharged
try:
    game.act(20, breath["id"], aim={"x_mm": at(3, 5)[0], "y_mm": at(3, 5)[1]})
    check(False, "Fire Breath can't be reused before it recharges")
except RuleError as e:
    check(e.code == "recharging", "Fire Breath can't be reused before it recharges")

# magic missile always hits: 3 darts at 1st level, +1 per slot level
bus.update_character(2, slots_used=[0] * 9)
res = game.act(2, "spell-magic-missile", targets=[11], slot_level=2)
check(res["damage_roll"]["darts"] == 4 and res["targets"][0]["hit"], "Magic Missile at 2nd level: 4 darts, auto-hit")

# conditions: attacking a prone target from far away has disadvantage, restrained Dex saves too
adv, dis, why = rules.attack_mode(bus.get_character(1), CharacterSheet(marker_id=99, name="x", conditions=["prone"]),
                                  4, True)
check(dis and not adv, "ranged attack at a prone target has disadvantage")
check(rules.save_auto_fail(CharacterSheet(marker_id=98, name="y", conditions=["paralyzed"]), "dex"),
      "paralyzed creatures fail Dex saves automatically")

# cantrips scale with character level, spells with the slot used
bus.update_character(2, slots_used=[0] * 9, level=5)
res = game.act(2, "spell-fire-bolt", targets=[11], source="manual")
check(res["damage_parts"][0]["dice"] == "2d10", "Fire Bolt at character level 5 deals 2d10")
game.cancel(res["id"])
bus.update_character(2, level=7)
res = game.act(2, "spell-fireball", aim={"x_mm": 20 * CELL, "y_mm": 14 * CELL}, slot_level=4, source="manual")
check(res["damage_parts"][0]["dice"] == "9d6", "Fireball with a 4th-level slot deals 9d6")
game.cancel(res["id"])

game.end_combat()
check(not game.combat["active"] and not [r for r in game.requests.values() if r["kind"] == "initiative"],
      "ending combat clears turn state")

print()
print("ALL PASSED" if not failures else f"{len(failures)} FAILED")
sys.exit(1 if failures else 0)
