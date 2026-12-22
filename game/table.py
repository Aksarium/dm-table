"""Server-authoritative game state: initiative and turns, actions resolved against AC and saving throws,
requests answered from players' phones (digital roll or the real die they threw), movement budgets and a
shared combat log. Everything here is pure Python so it can be tested with a seeded RNG.
"""
import itertools
import math
import random
import re
import threading
import time
from collections import deque

from game import dice, rules
from game.sheet import creature_options, slots_for

LOG_SIZE = 200


class RuleError(Exception):
    """A request the rules (or the turn order) don't allow. `code` is a stable id for the UI."""

    def __init__(self, code: str, **info):
        super().__init__(code)
        self.code = code
        self.info = info


def _hostile(a, b) -> bool:
    return (a.char_type == "enemy") != (b.char_type == "enemy")


def _alive(cs) -> bool:
    return "dead" not in cs.conditions


class TableGame:
    def __init__(self, state_bus, compendium, cell_mm: float, mover=None, rng=None):
        self.bus = state_bus
        self.comp = compendium
        self.cell = float(cell_mm)
        self.mover = mover                       # mover(mid, x_mm, y_mm) -> None (magnet or virtual)
        self.rng = rng or random.Random()
        self.lock = threading.RLock()
        self._ids = itertools.count(1)
        self.version = 0
        self.log = deque(maxlen=LOG_SIZE)
        self.combat = self._empty_combat()
        self.requests = {}                       # id -> request answered from a phone (or auto-rolled)
        self.resolutions = {}                    # id -> action being resolved
        self.plans = {}                          # mid -> preview a player shared with the table
        self.players = {}                        # mid -> {"name", "seen"}
        self.settings = {"free_move": True, "reveal_monster_hp": False, "auto_player_saves": False,
                         "enforce_turns": True}

    # ================================================================ helpers
    @staticmethod
    def _empty_combat():
        return {"active": False, "round": 0, "turn": -1, "order": [], "phase": "idle"}

    def _next_id(self) -> int:
        return next(self._ids)

    def _touch(self):
        self.version += 1

    def _emit(self, etype: str, **data) -> dict:
        entry = {"id": self._next_id(), "t": round(time.time(), 2), "type": etype, **data}
        self.log.append(entry)
        self._touch()
        return entry

    def _cs(self, mid: int):
        cs = self.bus.get_character(int(mid))
        if cs is None:
            raise RuleError("unknown_creature", marker_id=mid)
        return cs

    def _pos(self, mid: int):
        m = self.bus.get_miniature(int(mid))
        return (m.x_mm, m.y_mm) if m else None

    def _name(self, mid) -> str:
        cs = self.bus.get_character(int(mid))
        return cs.name if cs else f"#{mid}"

    def _dist(self, a: int, b: int) -> int:
        pa, pb = self._pos(a), self._pos(b)
        if pa is None or pb is None:
            return 999
        return rules.distance_sq(pa, self._cs(a).size_cells, pb, self._cs(b).size_cells, self.cell)

    def _combatant(self, mid: int):
        return next((c for c in self.combat["order"] if c["mid"] == int(mid)), None)

    def current_mid(self):
        c = self.combat
        if not c["active"] or c["phase"] != "running" or not (0 <= c["turn"] < len(c["order"])):
            return None
        return c["order"][c["turn"]]["mid"]

    def _update_hp(self, mid: int, **fields):
        self.bus.update_character(int(mid), **fields)

    def _set_condition(self, mid: int, cond: str, on: bool):
        cs = self._cs(mid)
        conds = [c for c in cs.conditions if c != cond]
        if on:
            conds.append(cond)
        self._update_hp(mid, conditions=conds)

    # ================================================================ requests (answered from phones)
    def _request(self, kind: str, mid: int, **data) -> dict:
        req = {"id": self._next_id(), "kind": kind, "mid": int(mid), "name": self._name(mid),
               "created": time.time(), **data}
        self.requests[req["id"]] = req
        self._touch()
        return req

    def requests_for(self, mid=None) -> list[dict]:
        with self.lock:
            return [r for r in self.requests.values() if mid is None or r["mid"] == int(mid)]

    def answer(self, req_id: int, nat=None, total=None, auto: bool = False, by_dm: bool = False,
               mid=None) -> dict:
        """Answer a request with the natural die (a real throw or a digital roll) or an explicit total."""
        with self.lock:
            req = self.requests.get(int(req_id))
            if req is None:
                raise RuleError("request_gone")
            if mid is not None and int(mid) != req["mid"] and not by_dm:
                raise RuleError("not_your_request")
            cs = self._cs(req["mid"])
            bonus = self._request_bonus(req, cs)
            mode = req.get("mode", "normal")
            manual = nat is not None or total is not None
            if total is not None:
                total = int(total)
                nat_v, naturals = None, []
            else:
                if nat is None:
                    nat_v, naturals = dice.d20(self.rng, mode)
                else:
                    nat_v = int(nat)
                    if not 1 <= nat_v <= 20:
                        raise RuleError("bad_die", sides=20)
                    naturals = [nat_v]
                total = nat_v + bonus
            del self.requests[req["id"]]
            self._touch()
            result = {"nat": nat_v, "naturals": naturals, "bonus": bonus, "total": total,
                      "manual": manual and not auto}
            handler = getattr(self, f"_on_{req['kind']}")
            handler(req, cs, result)
            return result

    def _request_bonus(self, req, cs) -> int:
        k = req["kind"]
        if k == "initiative":
            return rules.initiative_bonus(cs) + rules.d20_penalty(cs)
        if k in ("save", "concentration"):
            return rules.save_bonus(cs, req["ability"]) + rules.d20_penalty(cs)
        if k == "check":
            return rules.ability_mod(cs, req["ability"]) + int(req.get("extra", 0)) + rules.d20_penalty(cs)
        return 0   # death saves are a plain d20

    def auto_answer_all(self, mid=None, resolution_id=None) -> int:
        """DM shortcut: roll every pending request digitally."""
        with self.lock:
            ids = [r["id"] for r in list(self.requests.values())
                   if (mid is None or r["mid"] == int(mid)) and
                   (resolution_id is None or r.get("resolution") == int(resolution_id))]
            for rid in ids:
                if rid in self.requests:
                    self.answer(rid, auto=True, by_dm=True)
            return len(ids)

    def request_roll(self, mid: int, kind: str, ability: str, dc=None, label: str = "", mode: str = "normal",
                     extra: int = 0) -> dict:
        """DM asks a player for a save or an ability check."""
        with self.lock:
            if kind not in ("save", "check") or ability not in rules.ABILITIES:
                raise RuleError("bad_request")
            return self._request(kind, mid, ability=ability, dc=dc, label=label, mode=mode, extra=int(extra))

    def _on_save(self, req, cs, result):
        dc = req.get("dc")
        success = None if dc is None else result["total"] >= int(dc)
        self._emit("save", mid=req["mid"], name=cs.name, ability=req["ability"], dc=dc, nat=result["nat"],
                   total=result["total"], success=success, manual=result["manual"], label=req.get("label", ""))
        res = self.resolutions.get(req.get("resolution"))
        if res:
            for tg in res["targets"]:
                if tg["mid"] == req["mid"]:
                    tg["save"] = {"nat": result["nat"], "total": result["total"], "success": success,
                                  "manual": result["manual"]}
            self._advance(res)

    def _on_check(self, req, cs, result):
        dc = req.get("dc")
        self._emit("check", mid=req["mid"], name=cs.name, ability=req["ability"], dc=dc, nat=result["nat"],
                   total=result["total"], success=None if dc is None else result["total"] >= int(dc),
                   manual=result["manual"], label=req.get("label", ""))

    # ================================================================ free rolls
    def free_roll(self, mid, expr: str, manual_total=None, label: str = "", secret: bool = False) -> dict:
        with self.lock:
            try:
                if manual_total is not None:
                    dice.parse(expr)
                    r = {"expr": expr, "total": int(manual_total), "dice": [], "bonus": 0}
                else:
                    r = dice.roll(expr, self.rng).to_dict()
            except ValueError:
                raise RuleError("bad_dice")
            self._emit("roll", mid=mid, name=self._name(mid) if mid is not None else "DM", expr=expr,
                       total=r["total"], dice=r["dice"], manual=manual_total is not None, label=label,
                       secret=secret)
            return r

    # ================================================================ initiative & turns
    def start_combat(self, mids: list[int]) -> dict:
        with self.lock:
            mids = [int(m) for m in mids if self.bus.get_character(int(m))]
            if not mids:
                raise RuleError("no_combatants")
            self.requests = {k: r for k, r in self.requests.items() if r["kind"] != "initiative"}
            self.combat = {"active": True, "round": 0, "turn": -1, "order": [], "phase": "initiative",
                           "started": time.time()}
            for mid in mids:
                self._add_combatant(mid)
            self._emit("combat_start", mids=mids)
            self._maybe_begin()
            return self.combat

    def _add_combatant(self, mid: int):
        cs = self._cs(mid)
        c = {"mid": mid, "name": cs.name, "init": None, "nat": None, "bonus": rules.initiative_bonus(cs),
             "dex": cs.dexterity, "pc": cs.char_type == "pc", "tie": self.rng.random(),
             "moved": 0, "dash": False, "action": False, "bonus_action": False, "reaction": False,
             "recharge": []}
        self.combat["order"].append(c)
        if cs.char_type == "pc":
            self._request("initiative", mid, label="initiative", mode="normal")
        else:
            nat, _ = dice.d20(self.rng)
            self._set_initiative(c, nat + c["bonus"] + rules.d20_penalty(cs), nat, manual=False)
        return c

    def _set_initiative(self, c, total, nat, manual):
        c["init"], c["nat"] = int(total), nat
        self._emit("initiative", mid=c["mid"], name=c["name"], nat=nat, total=int(total), manual=manual)

    def _on_initiative(self, req, cs, result):
        c = self._combatant(req["mid"])
        if c is None:
            return
        self._set_initiative(c, result["total"], result["nat"], result["manual"])
        if self.combat["phase"] == "running":
            self._sort_keep_current()
        self._maybe_begin()

    def set_initiative(self, mid: int, total: int) -> None:
        """DM types an initiative total (e.g. a player said it out loud)."""
        with self.lock:
            c = self._combatant(mid)
            if c is None:
                raise RuleError("not_in_combat")
            for rid, r in list(self.requests.items()):
                if r["kind"] == "initiative" and r["mid"] == int(mid):
                    del self.requests[rid]
            self._set_initiative(c, total, None, manual=True)
            if self.combat["phase"] == "running":
                self._sort_keep_current()
            self._maybe_begin()

    def _sort_key(self, c):
        return (-c["init"], -c["bonus"], -c["dex"], 0 if c["pc"] else 1, c["tie"])

    def _sort_keep_current(self):
        cur = self.current_mid()
        self.combat["order"].sort(key=self._sort_key)
        if cur is not None:
            self.combat["turn"] = next(i for i, c in enumerate(self.combat["order"]) if c["mid"] == cur)

    def _maybe_begin(self, force: bool = False):
        c = self.combat
        if not c["active"] or c["phase"] != "initiative":
            return
        missing = [x for x in c["order"] if x["init"] is None]
        if missing and not force:
            return
        for x in missing:           # DM pressed "begin" without waiting: roll for them
            for rid, r in list(self.requests.items()):
                if r["kind"] == "initiative" and r["mid"] == x["mid"]:
                    del self.requests[rid]
            nat, _ = dice.d20(self.rng)
            self._set_initiative(x, nat + x["bonus"], nat, manual=False)
        c["order"].sort(key=self._sort_key)
        c["phase"], c["round"], c["turn"] = "running", 1, -1
        self._emit("round", round=1)
        self._advance_turn()

    def begin_now(self):
        with self.lock:
            self._maybe_begin(force=True)

    def next_turn(self, by_mid=None) -> dict:
        with self.lock:
            if self.combat["phase"] != "running":
                raise RuleError("combat_not_running")
            if by_mid is not None and int(by_mid) != self.current_mid():
                raise RuleError("not_your_turn")
            self._emit("turn_end", mid=self.current_mid(), name=self._name(self.current_mid()))
            self._advance_turn()
            return self.combat

    def prev_turn(self):
        with self.lock:
            c = self.combat
            if c["phase"] != "running":
                raise RuleError("combat_not_running")
            c["turn"] -= 1
            if c["turn"] < 0:
                c["turn"] = len(c["order"]) - 1
                c["round"] = max(1, c["round"] - 1)
            self._touch()

    def _advance_turn(self):
        c = self.combat
        n = len(c["order"])
        for _ in range(n):
            c["turn"] += 1
            if c["turn"] >= n:
                c["turn"] = 0
                c["round"] += 1
                self._emit("round", round=c["round"])
            cur = c["order"][c["turn"]]
            cs = self.bus.get_character(cur["mid"])
            if cs is None or (cs.char_type != "pc" and not _alive(cs)) or "dead" in cs.conditions:
                continue            # dead creatures don't take turns
            self._start_turn(cur, cs)
            return
        self._touch()

    def _start_turn(self, cur, cs):
        cur.update(moved=0, dash=False, action=False, bonus_action=False, reaction=False)
        self._emit("turn", mid=cur["mid"], name=cs.name, round=self.combat["round"], pc=cur["pc"])
        # Recharge X-Y abilities roll at the start of the monster's turn
        for aid in list(cur["recharge"]):
            act = next((a for a in cs.actions if a["id"] == aid), None)
            usage = (act or {}).get("auto", {}).get("usage", {})
            r = self.rng.randint(1, 6)
            ok = r >= int(usage.get("min_value", 6))
            if ok:
                cur["recharge"].remove(aid)
            self._emit("recharge", mid=cur["mid"], name=cs.name, action=(act or {}).get("name", {}), roll=r,
                       success=ok)
        if cs.char_type == "pc" and cs.hp <= 0 and "dead" not in cs.conditions and "stable" not in cs.conditions:
            self._request("death_save", cs.marker_id, label="death_save")

    def add_to_combat(self, mid: int):
        with self.lock:
            if not self.combat["active"]:
                raise RuleError("combat_not_running")
            if self._combatant(mid):
                return
            c = self._add_combatant(int(mid))
            if self.combat["phase"] == "running" and c["init"] is not None:
                self._sort_keep_current()
            self._touch()

    def remove_from_combat(self, mid: int):
        with self.lock:
            c = self.combat
            idx = next((i for i, x in enumerate(c["order"]) if x["mid"] == int(mid)), None)
            if idx is None:
                return
            cur = self.current_mid()
            c["order"].pop(idx)
            for rid, r in list(self.requests.items()):
                if r["kind"] == "initiative" and r["mid"] == int(mid):
                    del self.requests[rid]
            if not c["order"]:
                self.end_combat()
                return
            if c["phase"] == "running":
                if cur == int(mid):
                    c["turn"] = idx - 1          # the next creature in line takes its turn now
                    self._advance_turn()
                else:
                    c["turn"] = next(i for i, x in enumerate(c["order"]) if x["mid"] == cur)
            self._emit("combat_leave", mid=int(mid), name=self._name(mid))
            self._maybe_begin()

    def end_combat(self):
        with self.lock:
            self.requests = {k: r for k, r in self.requests.items() if r["kind"] not in ("initiative", "death_save")}
            rounds = self.combat.get("round", 0)
            self.combat = self._empty_combat()
            self._emit("combat_end", rounds=rounds)

    # ================================================================ movement
    def movement_budget(self, mid: int) -> dict:
        cs = self._cs(mid)
        speed = cs.speed_ft // 5
        if any(rules.has(cs, c) for c in ("grappled", "restrained", "paralyzed", "petrified", "stunned",
                                          "unconscious")) or cs.hp <= 0:
            speed = 0
        c = self._combatant(mid)
        total = speed * (2 if c and c["dash"] else 1)
        used = c["moved"] if c else 0
        return {"speed": speed, "total": total, "used": used, "left": max(0, total - used)}

    def dash(self, mid: int, by_player: bool = True):
        with self.lock:
            c = self._combatant(mid)
            if c is None:
                raise RuleError("not_in_combat")
            if by_player and self.settings["enforce_turns"] and self.current_mid() != int(mid):
                raise RuleError("not_your_turn")
            if c["action"]:
                raise RuleError("action_used")
            c["dash"], c["action"] = True, True
            self._emit("dash", mid=int(mid), name=c["name"])

    def move(self, mid: int, path_mm: list, by_player: bool = True) -> dict:
        """Move along a path of square centres (mm). Players are limited to their turn and their speed;
        the DM can move anything, any time. Diagonals cost one square, as in the 2024 rules."""
        with self.lock:
            mid = int(mid)
            cs = self._cs(mid)
            start = self._pos(mid)
            if start is None or not path_mm:
                raise RuleError("bad_path")
            pts = [start] + [(float(p[0]), float(p[1])) for p in path_mm]
            steps = sum(max(round(abs(b[0] - a[0]) / self.cell), round(abs(b[1] - a[1]) / self.cell))
                        for a, b in zip(pts, pts[1:]))
            in_combat = self.combat["phase"] == "running" and self._combatant(mid) is not None
            if by_player:
                if in_combat and self.settings["enforce_turns"] and self.current_mid() != mid:
                    raise RuleError("not_your_turn")
                if not in_combat and not self.settings["free_move"] and self.combat["active"]:
                    raise RuleError("wait_for_initiative")
                if in_combat:
                    budget = self.movement_budget(mid)
                    if steps > budget["left"]:
                        raise RuleError("too_far", left=budget["left"], needed=steps)
                end = pts[-1]
                for omid, other in self.bus.get_all_miniatures().items():
                    ocs = self.bus.get_character(omid)
                    if omid == mid or ocs is None or not _alive(ocs):
                        continue
                    if rules.overlaps(end, cs.size_cells, (other.x_mm, other.y_mm), ocs.size_cells, self.cell):
                        raise RuleError("occupied", by=ocs.name)
            c = self._combatant(mid)
            if c and in_combat:
                c["moved"] += steps
            end = pts[-1]
            if self.mover:
                self.mover(mid, end[0], end[1])
            self.plans.pop(mid, None)
            self._emit("move", mid=mid, name=cs.name, squares=steps, to=[round(end[0], 1), round(end[1], 1)])
            return self.movement_budget(mid) if c else {"moved": steps}

    # ================================================================ plans (previews shared with the table)
    def set_plan(self, mid: int, plan):
        with self.lock:
            if plan:
                self.plans[int(mid)] = dict(plan, t=time.time())
            else:
                self.plans.pop(int(mid), None)
            self._touch()

    # ================================================================ actions
    def options(self, mid: int) -> list[dict]:
        return creature_options(self._cs(mid), self.comp)

    def _find_option(self, cs, option_id: str) -> dict:
        opt = next((o for o in creature_options(cs, self.comp) if o["id"] == option_id), None)
        if opt is None:
            raise RuleError("unknown_option", option=option_id)
        return opt

    def _caster_numbers(self, cs) -> tuple[int, int]:
        """(spell save DC, spell attack bonus) for PCs from the sheet, for monsters from Spellcasting."""
        if cs.spell_ability:
            return rules.spell_save_dc(cs), rules.spell_attack_bonus(cs)
        for a in cs.actions:
            txt = (a.get("text") or {}).get("en", "") + " " + (a.get("text") or {}).get("it", "")
            dc = re.search(r"(?:DC|CD)[^\d]{0,45}(\d+)", txt)
            atk = re.search(r"([+-]\d+) (?:to hit|al tiro per colpire)", txt)
            if dc and ("spell" in txt.lower() or "incantesim" in txt.lower()):
                return int(dc.group(1)), int(atk.group(1)) if atk else int(dc.group(1)) - 8
        return 8 + rules.ability_mod(cs, "cha") + cs.proficiency_bonus, rules.ability_mod(cs, "cha") + cs.proficiency_bonus

    def _spell_range_sq(self, spell_id: str):
        sp = self.comp.get("spells", spell_id) or {}
        rng = (sp.get("range") or {}).get("en", "")
        m = re.search(r"(\d+) feet", rng)
        if m:
            return int(m.group(1)) // 5
        if rng.startswith("Touch"):
            return 1
        if rng.startswith("Self"):
            return 0
        m = re.search(r"(\d+) miles?", rng)
        return int(m.group(1)) * 1056 if m else None

    def _spell_damage_dice(self, cs, auto: dict, slot: int) -> tuple[str, str]:
        dtype = auto.get("damage_type", "")
        by_slot = auto.get("damage_by_slot") or {}
        by_lvl = auto.get("damage_by_char_level") or {}
        if by_slot:
            key = str(slot) if str(slot) in by_slot else min(by_slot, key=lambda k: int(k))
            return by_slot[key], dtype
        if by_lvl:
            level = cs.level if cs.char_type == "pc" else max(1, (cs.proficiency_bonus - 2) * 4 + 1)
            best = max((int(k) for k in by_lvl if int(k) <= level), default=min(int(k) for k in by_lvl))
            return by_lvl[str(best)], dtype
        return "", dtype

    def act(self, actor: int, option_id: str, targets=None, aim=None, slot_level=None, source: str = "auto",
            by_player: bool = False, mode_override=None, versatile: bool = False) -> dict:
        """Start resolving an action/attack/spell. source="auto" rolls everything on the server;
        "manual" waits for the real dice (attack d20s, then damage) entered on the phone or dashboard."""
        with self.lock:
            actor = int(actor)
            cs = self._cs(actor)
            if by_player and self.combat["phase"] == "running" and self.settings["enforce_turns"] \
                    and self._combatant(actor) and self.current_mid() != actor:
                raise RuleError("not_your_turn")
            opt = self._find_option(cs, option_id)
            auto = dict(opt.get("auto") or {})
            spell_id = opt.get("spell_id")
            slot = None
            if spell_id:
                level = opt.get("level", 0)
                if level > 0:
                    slot = max(level, int(slot_level or level))
                    if cs.char_type == "pc" and cs.class_id:
                        slots = slots_for(cs, self.comp)
                        used = list(cs.slots_used or [0] * 9)
                        if slot > 9 or used[slot - 1] >= slots[slot - 1]:
                            raise RuleError("no_slot", level=slot)
                        used[slot - 1] += 1
                        self._update_hp(actor, slots_used=used)
                if opt.get("concentration"):
                    if cs.concentration and cs.concentration != spell_id:
                        self._emit("concentration_end", mid=actor, name=cs.name, spell=cs.concentration,
                                   reason="new_spell")
                    self._update_hp(actor, concentration=spell_id)
                    self._set_condition(actor, "concentrating", True)
            usage = auto.get("usage") or {}
            c = self._combatant(actor)
            if usage.get("type") == "recharge on roll" and c:
                if option_id in c["recharge"]:
                    raise RuleError("recharging")
                c["recharge"].append(option_id)

            # ---- who is affected
            target_ids = [int(t) for t in (targets or [])]
            origin = self._pos(actor)
            if auto.get("area") and not target_ids:
                target_ids = self._area_targets(actor, auto["area"], aim, spell_id)
            if by_player:
                self._check_range(actor, opt, auto, target_ids, aim, spell_id)

            res = {"id": self._next_id(), "actor": actor, "actor_name": cs.name, "option": option_id,
                   "name": opt.get("name", {}), "kind": opt.get("kind"), "auto": auto, "slot": slot,
                   "source": source, "stage": "", "targets": [], "created": time.time(), "aim": aim,
                   "damage_roll": None, "by_player": by_player}
            for t in target_ids:
                tcs = self._cs(t)
                res["targets"].append({"mid": t, "name": tcs.name, "dist": self._dist(actor, t)})

            dmg_parts = [dict(d) for d in auto.get("damage", [])]
            if spell_id:
                dexpr, dtype = self._spell_damage_dice(cs, auto, slot or 0)
                if dexpr:
                    dmg_parts = [{"dice": dexpr, "type": dtype}] + [dict(x) for x in auto.get("extra_damage", [])]
                elif auto.get("heal"):
                    heal = (auto.get("heal_by_slot") or {}).get(str(slot or 0)) or auto["heal"]
                    sp = self.comp.get("spells", spell_id) or {}
                    if "spellcasting ability modifier" in (sp.get("text") or {}).get("en", "") and cs.spell_ability:
                        heal = f"{heal}{rules.ability_mod(cs, cs.spell_ability):+d}"
                    res["heal"] = heal
            if versatile and auto.get("versatile"):
                base = dmg_parts[0]["dice"]
                bonus = re.search(r"([+-]\d+)$", base)
                dmg_parts[0]["dice"] = auto["versatile"] + (bonus.group(1) if bonus else "")
            res["damage_parts"] = dmg_parts

            if auto.get("attack") and not auto.get("auto_hit"):
                bonus = auto["attack"].get("bonus")
                if spell_id or bonus is None:
                    bonus = self._caster_numbers(cs)[1]
                res["attack_bonus"] = int(bonus)
                res["stage"] = "attack"
                for tg in res["targets"]:
                    tcs = self._cs(tg["mid"])
                    ranged = auto["attack"].get("kind") == "ranged" or (spell_id and tg["dist"] > 1)
                    long_range = False
                    rng_sq = auto["attack"].get("range_sq")
                    if rng_sq and tg["dist"] > rng_sq[0]:
                        long_range = True
                    adv, dis, why = rules.attack_mode(cs, tcs, tg["dist"], bool(ranged),
                                                      self._enemy_adjacent(actor), long_range)
                    if mode_override == "advantage":
                        adv = True
                        why.append("adv:dm")
                    elif mode_override == "disadvantage":
                        dis = True
                        why.append("dis:dm")
                    tg.update(ac=tcs.ac, mode=dice.combine_modes(adv, dis), why=why,
                              auto_crit=rules.auto_crit(tcs, tg["dist"]))
                if source == "auto":
                    self._roll_attacks(res, {})
            elif auto.get("save"):
                dc = auto["save"].get("dc")
                if dc is None:
                    dc = self._caster_numbers(cs)[0]
                res["save_dc"] = int(dc)
                res["save_ability"] = auto["save"]["ability"]
                res["on_success"] = auto["save"].get("on_success", "none")
                res["stage"] = "damage" if dmg_parts else "saves"
            elif auto.get("auto_hit") or dmg_parts or res.get("heal"):
                res["stage"] = "damage"
                for tg in res["targets"]:
                    tg["hit"] = True
            else:
                res["stage"] = "done"
            self.resolutions[res["id"]] = res
            self._emit("action", mid=actor, name=cs.name, action=opt.get("name", {}), res=res["id"],
                       targets=[t["name"] for t in res["targets"]], slot=slot)
            if c and self.combat["phase"] == "running" and self.current_mid() == actor:
                sec = next((a.get("section") for a in cs.actions if a["id"] == option_id), "actions")
                if spell_id:
                    ct = ((self.comp.get("spells", spell_id) or {}).get("casting_time") or {}).get("en", "")
                    sec = "bonus_actions" if "Bonus Action" in ct else ("reactions" if "Reaction" in ct else sec)
                if sec == "bonus_actions":
                    c["bonus_action"] = True
                elif sec == "reactions":
                    c["reaction"] = True
                elif sec != "legendary_actions":
                    c["action"] = True
            self._advance(res)
            return res

    def _enemy_adjacent(self, actor: int) -> bool:
        cs = self._cs(actor)
        for mid in self.bus.get_all_miniatures():
            o = self.bus.get_character(mid)
            if o is None or mid == actor or not _hostile(cs, o) or not _alive(o) or o.hp <= 0:
                continue
            if any(rules.has(o, x) for x in ("incapacitated", "paralyzed", "stunned", "unconscious", "petrified")):
                continue
            if self._dist(actor, mid) <= 1:
                return True
        return False

    def _area_targets(self, actor, area, aim, spell_id) -> list[int]:
        cs = self._cs(actor)
        origin = self._pos(actor)
        self_range = spell_id is None or (self._spell_range_sq(spell_id) == 0)
        aim_pt = (float(aim["x_mm"]), float(aim["y_mm"])) if aim else None
        sh = rules.area_shape(area, origin, cs.size_cells, aim_pt, self.cell, self_range)
        if sh is None:
            return []
        out = []
        for mid, m in self.bus.get_all_miniatures().items():
            o = self.bus.get_character(mid)
            if o is None or not _alive(o):
                continue
            if mid == actor and sh["type"] != "circle" or (mid == actor and area.get("shape") == "emanation"):
                continue
            if rules.creature_in_shape(sh, (m.x_mm, m.y_mm), o.size_cells, self.cell):
                out.append(mid)
        return out

    def _check_range(self, actor, opt, auto, target_ids, aim, spell_id):
        if spell_id:
            rng = self._spell_range_sq(spell_id)
            if rng:
                for t in target_ids:
                    if auto.get("area") and aim:
                        continue
                    if self._dist(actor, t) > rng:
                        raise RuleError("out_of_range", target=self._name(t), range=rng)
                if aim and auto.get("area"):
                    o = self._pos(actor)
                    d = math.hypot(float(aim["x_mm"]) - o[0], float(aim["y_mm"]) - o[1]) / self.cell
                    if d > rng + 0.75:
                        raise RuleError("out_of_range", range=rng)
            return
        atk = auto.get("attack") or {}
        for t in target_ids:
            d = self._dist(actor, t)
            if atk.get("kind") == "ranged" or (atk.get("thrown") and d > atk.get("reach_sq", 1)):
                long_sq = (atk.get("range_sq") or [0, 0])[1]
                if long_sq and d > long_sq:
                    raise RuleError("out_of_range", target=self._name(t), range=long_sq)
            elif atk and d > atk.get("reach_sq", 1):
                raise RuleError("out_of_reach", target=self._name(t), reach=atk.get("reach_sq", 1))

    # ---- stages ------------------------------------------------------------------------------
    def _roll_attacks(self, res, nats: dict):
        for tg in res["targets"]:
            if "hit" in tg:
                continue
            given = nats.get(str(tg["mid"]), nats.get(tg["mid"]))
            if given is None:
                nat, naturals = dice.d20(self.rng, tg["mode"])
                manual = False
            else:
                nat, naturals, manual = int(given), [int(given)], True
                if not 1 <= nat <= 20:
                    raise RuleError("bad_die", sides=20)
            cs = self._cs(res["actor"])
            total = nat + res["attack_bonus"] + rules.d20_penalty(cs)
            crit = nat == 20
            hit = crit or (nat != 1 and total >= tg["ac"])
            if hit and tg.get("auto_crit"):
                crit = True
            tg.update(nat=nat, naturals=naturals, total=total, hit=hit, crit=crit, manual_attack=manual)
            self._emit("attack", mid=res["actor"], name=res["actor_name"], target=tg["mid"], target_name=tg["name"],
                       action=res["name"], nat=nat, naturals=naturals, total=total, ac=tg["ac"], hit=hit, crit=crit,
                       mode=tg["mode"], why=tg["why"], manual=manual, res=res["id"])

    def submit_rolls(self, res_id: int, attack_nats=None, damage=None, by_mid=None, by_dm=False) -> dict:
        """Real dice from the table: attack naturals per target, then the damage total(s)."""
        with self.lock:
            res = self.resolutions.get(int(res_id))
            if res is None:
                raise RuleError("resolution_gone")
            if by_mid is not None and not by_dm and int(by_mid) != res["actor"]:
                raise RuleError("not_your_action")
            if res["stage"] == "attack":
                # "auto" = roll these digitally; otherwise the natural d20 per target from the real dice
                nats = {} if attack_nats == "auto" else {str(k): v for k, v in (attack_nats or {}).items()}
                if res["source"] == "manual" and not nats and attack_nats != "auto" and not by_dm:
                    raise RuleError("need_dice")
                self._roll_attacks(res, nats)
            elif res["stage"] == "damage" and damage is not None:
                if damage == "auto":
                    res["damage_auto"] = True
                else:
                    res["damage_manual"] = damage
            self._advance(res)
            return res

    def _advance(self, res):
        """Move a resolution forward as far as the dice we have allow."""
        if res["stage"] == "attack":
            if any("hit" not in t for t in res["targets"]):
                return
            res["stage"] = "damage" if any(t["hit"] for t in res["targets"]) else "done"
        if res["stage"] == "damage":
            if not self._roll_damage(res):
                return
            res["stage"] = "saves" if "save_dc" in res else "apply"
        if res["stage"] == "saves":
            pending = False
            for tg in res["targets"]:
                if "save" in tg:
                    continue
                tcs = self._cs(tg["mid"])
                ab = res["save_ability"]
                if rules.save_auto_fail(tcs, ab):
                    tg["save"] = {"nat": None, "total": None, "success": False, "auto_fail": True}
                    self._emit("save", mid=tg["mid"], name=tcs.name, ability=ab, dc=res["save_dc"], nat=None,
                               total=None, success=False, auto_fail=True, res=res["id"])
                    continue
                adv, dis, why = rules.save_mode(tcs, ab)
                mode = dice.combine_modes(adv, dis)
                if tcs.char_type == "pc" and not self.settings["auto_player_saves"]:
                    if not any(r.get("resolution") == res["id"] and r["mid"] == tg["mid"]
                               for r in self.requests.values()):
                        self._request("save", tg["mid"], ability=ab, dc=res["save_dc"], mode=mode, why=why,
                                      resolution=res["id"], label=res["name"])
                    pending = True
                    continue
                nat, naturals = dice.d20(self.rng, mode)
                total = nat + rules.save_bonus(tcs, ab) + rules.d20_penalty(tcs)
                ok = total >= res["save_dc"]
                tg["save"] = {"nat": nat, "naturals": naturals, "total": total, "success": ok}
                self._emit("save", mid=tg["mid"], name=tcs.name, ability=ab, dc=res["save_dc"], nat=nat,
                           total=total, success=ok, manual=False, res=res["id"])
            if pending:
                return
            res["stage"] = "apply"
        if res["stage"] == "apply":
            self._apply(res)
            res["stage"] = "done"
        if res["stage"] == "done":
            res["finished"] = time.time()
            self._touch()
            # keep a few finished resolutions so phones can show the outcome
            done = sorted((r for r in self.resolutions.values() if r["stage"] == "done"), key=lambda r: r["id"])
            for old in done[:-8]:
                self.resolutions.pop(old["id"], None)

    def _roll_damage(self, res) -> bool:
        """Roll (or take the entered) damage. Returns False while waiting for a manual damage roll."""
        cs = self._cs(res["actor"])
        parts = res["damage_parts"]
        heal = res.get("heal")
        manual = res.get("damage_manual")
        if res["source"] == "manual" and manual is None and not res.get("damage_auto") and (parts or heal):
            return False
        hit_targets = [t for t in res["targets"] if t.get("hit", True)]
        if heal:
            total = int(manual) if manual is not None and not isinstance(manual, dict) else dice.roll(heal, self.rng).total
            for t in hit_targets:
                t["heal"] = total
            res["damage_roll"] = {"heal": total, "manual": manual is not None}
            return True
        auto = res["auto"]
        if auto.get("auto_hit") and auto.get("darts"):
            darts = auto["darts"] + (int(res.get("slot") or 1) - 1) * auto.get("darts_per_slot", 0)
            per = {t["mid"]: 0 for t in hit_targets}
            for i in range(darts):
                if not hit_targets:
                    break
                t = hit_targets[i % len(hit_targets)]
                per[t["mid"]] += dice.roll(auto["dart_dice"], self.rng).total
            for t in hit_targets:
                t["damage"] = [{"amount": per[t["mid"]], "type": auto.get("damage_type", "force")}]
            res["damage_roll"] = {"darts": darts}
            return True
        shared = "save_dc" in res or len(hit_targets) > 1 and not auto.get("attack")
        rolled_once = None
        for t in hit_targets:
            if "save_dc" not in res and not t.get("hit"):
                continue
            comps = []
            for k, p in enumerate(parts):
                if p.get("conditional") and not ("advantage" in p["conditional"].lower() and
                                                 t.get("mode") == "advantage"):
                    continue
                comps.append((k, p))
            if isinstance(manual, dict):
                amount = int(manual.get(str(t["mid"]), manual.get(t["mid"], 0)))
                t["damage"] = [{"amount": amount, "type": comps[0][1]["type"] if comps else ""}]
                continue
            if manual is not None:
                t["damage"] = [{"amount": int(manual), "type": comps[0][1]["type"] if comps else ""}]
                continue
            if shared and rolled_once is not None:
                t["damage"] = [dict(x) for x in rolled_once]
                continue
            out = []
            for k, p in comps:
                r = dice.roll(p["dice"], self.rng, crit=bool(t.get("crit")))
                out.append({"amount": max(0, r.total), "type": p.get("type", ""), "dice": r.to_dict()})
            t["damage"] = out
            if shared:
                rolled_once = out
        res["damage_roll"] = {"manual": manual is not None}
        return True

    def _apply(self, res):
        for t in res["targets"]:
            tcs = self._cs(t["mid"])
            if t.get("heal"):
                if "dead" not in tcs.conditions:
                    self.heal(t["mid"], t["heal"], source=res["actor_name"])
                continue
            if not t.get("damage"):
                continue
            outcome = "full"
            if "save_dc" in res and t.get("save", {}).get("success"):
                outcome = "half" if res["on_success"] == "half" else "none"
            elif "save_dc" not in res and not t.get("hit", True):
                outcome = "none"
            total, notes = 0, []
            for part in t["damage"]:
                amt = part["amount"]
                if outcome == "half":
                    amt //= 2
                elif outcome == "none":
                    amt = 0
                adj, note = rules.adjust_damage(amt, part.get("type", ""), tcs)
                if note:
                    notes.append(f"{part.get('type')}:{note}")
                total += adj
            t["outcome"], t["final"] = outcome, total
            self.damage(t["mid"], total, crit=bool(t.get("crit")), source=res["actor_name"],
                        detail={"outcome": outcome, "notes": notes, "res": res["id"],
                                "types": [p.get("type") for p in t["damage"]]})

    # ================================================================ hit points
    def damage(self, mid: int, amount: int, crit: bool = False, source: str = "", detail=None) -> dict:
        with self.lock:
            cs = self._cs(mid)
            detail = detail or {}
            if amount <= 0:
                self._emit("damage", mid=mid, name=cs.name, amount=0, hp=cs.hp, source=source, **detail)
                return {"hp": cs.hp}
            was_zero = cs.hp <= 0
            out = rules.apply_hp_damage(cs, amount)
            self._update_hp(mid, hp=out["hp"], temp_hp=out["temp_hp"])
            self._emit("damage", mid=mid, name=cs.name, amount=amount, hp=out["hp"], max_hp=cs.max_hp,
                       temp_absorbed=out["absorbed"], source=source, **detail)
            if cs.char_type == "pc":
                if out["instant_death"]:
                    self._die(mid, cs, "massive_damage")
                elif was_zero and "dead" not in cs.conditions:
                    ds = dict(cs.death_saves or {"s": 0, "f": 0})
                    ds["f"] += 2 if crit else 1
                    self._set_condition(mid, "stable", False)
                    self._update_hp(mid, death_saves=ds)
                    self._emit("death_fail", mid=mid, name=cs.name, failures=ds["f"])
                    if ds["f"] >= 3:
                        self._die(mid, cs, "death_saves")
                elif out["dropped"]:
                    self._set_condition(mid, "unconscious", True)
                    self._update_hp(mid, death_saves={"s": 0, "f": 0})
                    self._emit("down", mid=mid, name=cs.name)
            elif out["dead"]:
                self._die(mid, cs, "hp")
            if out["hp"] > 0 and (cs.concentration or "concentrating" in cs.conditions):
                dc = rules.concentration_dc(amount)
                if cs.char_type == "pc" and not self.settings["auto_player_saves"]:
                    self._request("concentration", mid, ability="con", dc=dc, label="concentration")
                else:
                    nat, _ = dice.d20(self.rng)
                    total = nat + rules.save_bonus(cs, "con")
                    self._concentration_result(mid, cs, dc, nat, total, manual=False)
            elif out["hp"] <= 0 and (cs.concentration or "concentrating" in cs.conditions):
                self._end_concentration(mid, cs, "incapacitated")
            return out

    def _on_concentration(self, req, cs, result):
        self._concentration_result(req["mid"], cs, req["dc"], result["nat"], result["total"], result["manual"])

    def _concentration_result(self, mid, cs, dc, nat, total, manual):
        ok = total >= dc
        self._emit("concentration", mid=mid, name=cs.name, dc=dc, nat=nat, total=total, success=ok, manual=manual)
        if not ok:
            self._end_concentration(mid, cs, "failed_save")

    def _end_concentration(self, mid, cs, reason):
        spell = cs.concentration
        self._update_hp(mid, concentration="")
        self._set_condition(mid, "concentrating", False)
        self._emit("concentration_end", mid=mid, name=cs.name, spell=spell, reason=reason)

    def _die(self, mid, cs, reason):
        conds = [c for c in cs.conditions if c not in ("stable",)]
        if "dead" not in conds:
            conds.append("dead")
        self._update_hp(mid, conditions=conds, hp=0)
        self._emit("dead", mid=mid, name=cs.name, reason=reason, pc=cs.char_type == "pc")
        for rid, r in list(self.requests.items()):
            if r["mid"] == int(mid) and r["kind"] in ("death_save", "concentration"):
                del self.requests[rid]

    def heal(self, mid: int, amount: int, source: str = "") -> dict:
        with self.lock:
            cs = self._cs(mid)
            if "dead" in cs.conditions:
                raise RuleError("is_dead")
            hp = min(cs.max_hp, cs.hp + max(0, int(amount)))
            self._update_hp(mid, hp=hp)
            if hp > 0 and cs.char_type == "pc":
                self._set_condition(mid, "unconscious", False)
                self._set_condition(mid, "stable", False)
                self._update_hp(mid, death_saves={"s": 0, "f": 0})
                for rid, r in list(self.requests.items()):
                    if r["mid"] == int(mid) and r["kind"] == "death_save":
                        del self.requests[rid]
            self._emit("heal", mid=mid, name=cs.name, amount=int(amount), hp=hp, max_hp=cs.max_hp, source=source)
            return {"hp": hp}

    def _on_death_save(self, req, cs, result):
        nat = result["nat"] if result["nat"] is not None else result["total"]
        ds = dict(cs.death_saves or {"s": 0, "f": 0})
        if nat == 20:
            self._emit("death_save", mid=cs.marker_id, name=cs.name, nat=nat, outcome="revive", manual=result["manual"])
            self.heal(cs.marker_id, 1, source="death_save")
            return
        if nat == 1:
            ds["f"] += 2
        elif nat >= 10:
            ds["s"] += 1
        else:
            ds["f"] += 1
        self._update_hp(cs.marker_id, death_saves=ds)
        outcome = "success" if nat >= 10 else "failure"
        if ds["f"] >= 3:
            self._emit("death_save", mid=cs.marker_id, name=cs.name, nat=nat, outcome="dead", manual=result["manual"],
                       saves=ds)
            self._die(cs.marker_id, cs, "death_saves")
        elif ds["s"] >= 3:
            self._set_condition(cs.marker_id, "stable", True)
            self._update_hp(cs.marker_id, death_saves={"s": 0, "f": 0})
            self._emit("death_save", mid=cs.marker_id, name=cs.name, nat=nat, outcome="stable",
                       manual=result["manual"], saves=ds)
        else:
            self._emit("death_save", mid=cs.marker_id, name=cs.name, nat=nat, outcome=outcome,
                       manual=result["manual"], saves=ds)

    # ================================================================ rests & slots
    def long_rest(self, mids):
        with self.lock:
            for mid in mids:
                cs = self._cs(mid)
                conds = [c for c in cs.conditions if c not in ("unconscious", "stable")]
                self._update_hp(mid, hp=cs.max_hp, temp_hp=0, slots_used=[0] * 9, death_saves={"s": 0, "f": 0},
                                conditions=conds)
            self._emit("long_rest", mids=[int(m) for m in mids])

    # ================================================================ snapshot
    def cancel(self, res_id: int):
        with self.lock:
            res = self.resolutions.pop(int(res_id), None)
            if res:
                for rid, r in list(self.requests.items()):
                    if r.get("resolution") == res["id"]:
                        del self.requests[rid]
                self._emit("cancel", res=res["id"], name=res["actor_name"], action=res["name"])

    def combat_view(self) -> dict:
        c = self.combat
        order = []
        for x in c["order"]:
            cs = self.bus.get_character(x["mid"])
            order.append({"mid": x["mid"], "name": cs.name if cs else x["name"], "init": x["init"], "pc": x["pc"],
                          "dead": bool(cs and "dead" in cs.conditions), "moved": x["moved"], "dash": x["dash"],
                          "action": x["action"], "bonus_action": x["bonus_action"], "reaction": x["reaction"],
                          "recharging": list(x["recharge"])})
        cur = self.current_mid()
        return {"active": c["active"], "phase": c["phase"], "round": c["round"], "turn": c["turn"],
                "current": cur, "order": order,
                "budget": self.movement_budget(cur) if cur is not None and self.bus.get_character(cur) else None}
