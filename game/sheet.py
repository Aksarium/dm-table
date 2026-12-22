"""Character sheet helpers: serialization, compendium -> sheet, and the attack/spell options a creature has."""
import dataclasses
import re

from game import rules

AUTOMATION_KEYS = [
    "monster_id", "class_id", "subclass", "init_bonus", "save_bonus", "resistances", "vulnerabilities",
    "immunities", "condition_immunities", "actions", "spell_ids", "spell_ability", "slots_used",
    "concentration", "death_saves", "cr", "player_name", "skills",
]


def sheet_to_dict(cs) -> dict:
    d = dataclasses.asdict(cs)
    d["color"] = list(cs.color)
    d["mods"] = {ab: rules.ability_mod(cs, ab) for ab in rules.ABILITIES}
    d["saves"] = {ab: rules.save_bonus(cs, ab) for ab in rules.ABILITIES}
    d["initiative"] = rules.initiative_bonus(cs)
    if cs.spell_ability or cs.spell_ids:
        d["spell_dc"] = rules.spell_save_dc(cs)
        d["spell_attack"] = rules.spell_attack_bonus(cs)
    return d


def monster_spells(m: dict, comp) -> list[str]:
    """Spells a monster's Spellcasting action names (Italian text), as compendium ids,
    so the DM can cast them with the monster's own save DC and attack bonus."""
    if comp is None:
        return []
    text = " ".join((a.get("text") or {}).get("it", "") for a in m.get("actions", []) + m.get("bonus_actions", [])
                    if re.match(r"(Incantesimi|Spellcasting)", (a.get("name") or {}).get("it", "") or
                                (a.get("name") or {}).get("en", ""))).lower()
    text = re.sub(r"\s+", " ", text)
    if not text:
        return []
    found = []
    for sp in comp.data.get("spells", []):
        name = (sp["name"].get("it") or "").lower()
        if len(name) >= 4 and re.search(r"(?<![\w])" + re.escape(name) + r"(?![\w])", text):
            found.append(sp["id"])
    return found


def monster_to_sheet(m: dict, lang: str = "it", comp=None) -> dict:
    """A compendium monster as the dict the dashboard's sheet builder accepts."""
    scores = m.get("scores", {})
    dex_mod = rules.mod(scores.get("dex", 10))
    actions = []
    for section in ("actions", "bonus_actions", "reactions", "legendary_actions"):
        for k, a in enumerate(m.get(section, [])):
            if not a.get("name", {}).get("it") and not a.get("name", {}).get("en"):
                continue
            actions.append({"id": f"{section}-{k}", "section": section, "name": a["name"],
                            "text": a.get("text", {}), "auto": a.get("auto", {})})
    traits = [t["name"].get(lang) or t["name"].get("it", "") for t in m.get("traits", [])]
    return {
        "name": m["name"].get(lang) or m["name"]["it"],
        "char_type": "enemy",
        "hp": m["hp"], "max_hp": m["hp"], "ac": m["ac"],
        "speed_ft": int(m.get("speed_sq", {}).get("walk", 6) * 5),
        "size_cells": m.get("size_cells", 1),
        "strength": scores.get("str", 10), "dexterity": scores.get("dex", 10),
        "constitution": scores.get("con", 10), "intelligence": scores.get("int", 10),
        "wisdom": scores.get("wis", 10), "charisma": scores.get("cha", 10),
        "proficiency_bonus": m.get("pb", 2),
        "save_bonus": dict(m.get("saves", {})),
        "init_bonus": int(m.get("init_mod", dex_mod)) - dex_mod,
        "resistances": list(m.get("resist", [])), "vulnerabilities": list(m.get("vuln", [])),
        "immunities": list(m.get("immune", [])), "condition_immunities": list(m.get("condition_immune", [])),
        "actions": actions, "abilities": traits,
        "monster_id": m["id"], "cr": m.get("cr_num", 0), "xp": m.get("xp", 0),
        "spell_ids": monster_spells(m, comp),
        "char_class": m["type"].get(lang) or m["type"]["it"],
        "notes": "",
    }


def weapon_options(cs, comp) -> list[dict]:
    """Attacks from equipped compendium weapons in the inventory (plus an unarmed strike)."""
    out = []
    prof = cs.proficiency_bonus
    for idx, item in enumerate(cs.inventory):
        if not item.ref.startswith("weapon:"):
            continue
        w = comp.get("weapons", item.ref.split(":", 1)[1])
        if not w:
            continue
        str_m, dex_m = rules.ability_mod(cs, "str"), rules.ability_mod(cs, "dex")
        if w.get("ranged"):
            ab_mod = dex_m
        elif w.get("finesse"):
            ab_mod = max(str_m, dex_m)
        else:
            ab_mod = str_m
        magic = 0
        mb = re.search(r"\+(\d)", item.name)
        if mb:
            magic = int(mb.group(1))
        dice = w["damage"]["dice"]
        dmg_expr = f"{dice}{ab_mod + magic:+d}" if (ab_mod + magic) else dice
        out.append({
            "id": f"weapon-{idx}", "kind": "weapon", "name": {"it": item.name or w["name"]["it"], "en": w["name"]["en"]},
            "auto": {
                "attack": {"bonus": ab_mod + prof + magic, "kind": "ranged" if w.get("ranged") else "melee",
                           "reach_sq": w.get("reach_sq", 1), "range_sq": w.get("range_sq"),
                           "thrown": w.get("thrown", False)},
                "damage": [{"dice": dmg_expr, "type": w["damage"]["type"]}],
                "versatile": w.get("versatile"),
            },
            "mastery": w.get("mastery", {}),
        })
    str_m = rules.ability_mod(cs, "str")
    out.append({"id": "unarmed", "kind": "weapon", "name": {"it": "Colpo senz'armi", "en": "Unarmed Strike"},
                "auto": {"attack": {"bonus": str_m + prof, "kind": "melee", "reach_sq": 1},
                         "damage": [{"dice": str(max(1, 1 + str_m)), "type": "bludgeoning"}]}})
    return out


def spell_options(cs, comp) -> list[dict]:
    out = []
    for sid in cs.spell_ids:
        sp = comp.get("spells", sid)
        if not sp:
            continue
        out.append({"id": f"spell-{sid}", "kind": "spell", "spell_id": sid, "name": sp["name"],
                    "level": sp["level"], "auto": sp.get("auto", {}), "range": sp.get("range", {}),
                    "concentration": sp.get("concentration", False)})
    return out


def creature_options(cs, comp) -> list[dict]:
    """Everything this creature can attack or cast with, ready for the action picker."""
    opts = [dict(a, kind="action") for a in cs.actions]
    if cs.char_type == "pc" or not cs.actions:
        opts += weapon_options(cs, comp)
    return opts + spell_options(cs, comp)


def slots_for(cs, comp) -> list[int]:
    """Spell slots per level 1-9 for the character's class and level (Warlock: pact slots)."""
    cls = comp.get("classes", cs.class_id) if cs.class_id else None
    if not cls:
        return [0] * 9
    return list(cls.get("slots", {}).get(str(cs.level), [0] * 9))
