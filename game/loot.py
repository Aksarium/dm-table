"""Loot for a defeated monster (a simple house rule, not an SRD table):
- coins scaled by Challenge Rating,
- the monster's own gear from its stat block (weapons and armour it carries),
- a chance of one magic item whose rarity fits the CR.
"""
import random

from game import dice

# (max CR, coin dice in gold pieces, magic item chance, rarities that fit)
TIERS = [
    (0.5, "2d6", 0.03, ["common"]),
    (4, "4d10", 0.10, ["common", "uncommon"]),
    (10, "6d10*10", 0.20, ["uncommon", "rare"]),
    (16, "4d6*100", 0.30, ["rare", "very rare"]),
    (99, "6d6*1000", 0.45, ["very rare", "legendary"]),
]


def _tier(cr: float):
    return next(t for t in TIERS if cr <= t[0])


def roll_coins(expr: str, rng) -> int:
    base, _, mult = expr.partition("*")
    return dice.roll(base, rng).total * int(mult or 1)


def monster_gear(m: dict, comp) -> list[dict]:
    """Weapons/armour named in the stat block's Gear line, matched to compendium entries."""
    out = []
    names = [g.strip() for g in (m.get("gear_en") or "").split(",") if g.strip()]
    for g in names:
        count = 1
        low = g.lower()
        if "(" in low:                                  # "Javelins (4)"
            try:
                count = int(low.split("(")[1].split(")")[0])
            except ValueError:
                pass
            low = low.split("(")[0].strip()
        found = None
        for kind, ref in (("weapons", "weapon"), ("armor", "armor")):
            for e in comp.data.get(kind, []):
                en = (e["name"].get("en") or "").lower()
                if en and (en == low or en + "s" == low or en == low.rstrip("s")):
                    found = (ref, e)
                    break
            if found:
                break
        if found:
            ref, e = found
            out.append({"kind": ref, "id": e["id"], "name": e["name"], "quantity": count})
        else:
            out.append({"kind": "gear", "id": "", "name": {"it": g, "en": g}, "quantity": count})
    return out


def generate(m: dict, comp, rng=None) -> dict:
    rng = rng or random.Random()
    cr = float(m.get("cr_num", 0) or 0)
    max_cr, coin_expr, chance, rarities = _tier(cr)
    loot = {"coins_gp": roll_coins(coin_expr, rng), "gear": monster_gear(m, comp), "magic_item": None,
            "rule": "house"}
    if rng.random() < chance:
        pool = [i for i in comp.data.get("magic_items", []) if i.get("rarity") in rarities]
        if pool:
            it = rng.choice(pool)
            loot["magic_item"] = {"kind": "item", "id": it["id"], "name": it["name"], "rarity": it["rarity"]}
    return loot
