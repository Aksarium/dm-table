"""SRD 5.2.1 rules used by the table: modifiers, advantage from conditions, saves, damage and areas.

Distances are in grid squares (1 square = 5 ft = 1.5 m). Positions are table millimetres.
"""
import math

ABILITIES = ["str", "dex", "con", "int", "wis", "cha"]
ABILITY_FIELD = {"str": "strength", "dex": "dexterity", "con": "constitution",
                 "int": "intelligence", "wis": "wisdom", "cha": "charisma"}
DAMAGE_TYPES = ["acid", "bludgeoning", "cold", "fire", "force", "lightning", "necrotic", "piercing",
                "poison", "psychic", "radiant", "slashing", "thunder"]
CONE_HALF_ANGLE = math.atan(0.5)   # a Cone is as wide as it is far from its origin


def mod(score: int) -> int:
    return (int(score) - 10) // 2


def score(cs, ab: str) -> int:
    return int(getattr(cs, ABILITY_FIELD[ab], 10))


def ability_mod(cs, ab: str) -> int:
    return mod(score(cs, ab))


def proficiency_for_level(level: int) -> int:
    return 2 + (max(1, int(level)) - 1) // 4


def exhaustion_level(cs) -> int:
    lvl = 0
    for c in cs.conditions:
        if c == "exhaustion":
            lvl = max(lvl, 1)
        elif c.startswith("exhaustion:"):
            try:
                lvl = max(lvl, int(c.split(":", 1)[1]))
            except ValueError:
                pass
    return min(lvl, 6)


def d20_penalty(cs) -> int:
    """2024 Exhaustion: -2 per level to every D20 Test."""
    return -2 * exhaustion_level(cs)


def has(cs, condition: str) -> bool:
    return condition in cs.conditions or (condition == "exhaustion" and exhaustion_level(cs) > 0)


def save_bonus(cs, ab: str) -> int:
    if cs.save_bonus and ab in cs.save_bonus:
        return int(cs.save_bonus[ab])
    prof = cs.proficiency_bonus if (cs.saving_throws or {}).get(ab.upper()) else 0
    return ability_mod(cs, ab) + prof


def initiative_bonus(cs) -> int:
    return ability_mod(cs, "dex") + int(cs.init_bonus or 0)


def spell_save_dc(cs) -> int:
    ab = cs.spell_ability or "int"
    return 8 + ability_mod(cs, ab) + cs.proficiency_bonus


def spell_attack_bonus(cs) -> int:
    ab = cs.spell_ability or "int"
    return ability_mod(cs, ab) + cs.proficiency_bonus


# ------------------------------------------------------------------ distances

def distance_sq(a_pos, a_size, b_pos, b_size, cell_mm: float) -> int:
    """Squares between two creatures as the 2024 grid rules count them (diagonals cost 1).
    Adjacent creatures are 1 square (5 ft) apart."""
    gap_x = abs(a_pos[0] - b_pos[0]) - (max(a_size, 1) + max(b_size, 1)) / 2 * cell_mm
    gap_y = abs(a_pos[1] - b_pos[1]) - (max(a_size, 1) + max(b_size, 1)) / 2 * cell_mm
    gap = max(gap_x, gap_y, 0.0)
    return int(math.floor(gap / cell_mm + 0.5)) + 1


def overlaps(a_pos, a_size, b_pos, b_size, cell_mm: float) -> bool:
    """Do two creatures' spaces overlap? Small and Tiny creatures still fill a whole square here."""
    reach = (max(a_size, 1) + max(b_size, 1)) / 2 * cell_mm - 0.5
    return abs(a_pos[0] - b_pos[0]) < reach and abs(a_pos[1] - b_pos[1]) < reach


# ------------------------------------------------------------------ advantage

def attack_mode(attacker, target, dist: int, ranged: bool, enemy_adjacent: bool = False,
                long_range: bool = False) -> tuple[bool, bool, list[str]]:
    """-> (advantage, disadvantage, reasons) from conditions and range."""
    adv, dis, why = False, False, []

    def add(kind, reason):
        nonlocal adv, dis
        if kind == "adv":
            adv = True
        else:
            dis = True
        why.append(f"{kind}:{reason}")

    for c in ("blinded", "poisoned", "prone", "restrained", "frightened"):
        if has(attacker, c):
            add("dis", f"attacker_{c}")
    if has(attacker, "invisible"):
        add("adv", "attacker_invisible")
    for c in ("blinded", "paralyzed", "petrified", "restrained", "stunned", "unconscious"):
        if has(target, c):
            add("adv", f"target_{c}")
    if has(target, "invisible"):
        add("dis", "target_invisible")
    if has(target, "prone"):
        add("adv" if dist <= 1 else "dis", "target_prone")
    if ranged and enemy_adjacent:
        add("dis", "ranged_in_melee")
    if long_range:
        add("dis", "long_range")
    return adv, dis, why


def auto_crit(target, dist: int) -> bool:
    """A hit on a Paralyzed or Unconscious creature within 5 ft is a Critical Hit."""
    return dist <= 1 and (has(target, "paralyzed") or has(target, "unconscious"))


def save_auto_fail(cs, ab: str) -> bool:
    if ab in ("str", "dex"):
        return any(has(cs, c) for c in ("paralyzed", "stunned", "unconscious", "petrified"))
    return False


def save_mode(cs, ab: str) -> tuple[bool, bool, list[str]]:
    adv, dis, why = False, False, []
    if ab == "dex" and has(cs, "restrained"):
        dis = True
        why.append("dis:restrained")
    return adv, dis, why


# ------------------------------------------------------------------ damage

def adjust_damage(amount: int, dtype: str, cs) -> tuple[int, str]:
    """Apply immunity, resistance and vulnerability (2024 order: resistance, then vulnerability)."""
    if amount <= 0:
        return 0, ""
    dtype = (dtype or "").lower()
    if dtype and dtype in (cs.immunities or []):
        return 0, "immune"
    note = ""
    resisted = dtype and dtype in (cs.resistances or []) or has(cs, "petrified")
    if resisted:
        amount //= 2
        note = "resistant"
    if dtype and dtype in (cs.vulnerabilities or []):
        amount *= 2
        note = (note + "+vulnerable") if note else "vulnerable"
    return amount, note


def apply_hp_damage(cs, amount: int) -> dict:
    """Temporary HP first, never below 0. Reports drop to 0 and instant death (PCs)."""
    hp, temp = cs.hp, cs.temp_hp
    absorbed = min(temp, amount)
    temp -= absorbed
    rest = amount - absorbed
    was_up = hp > 0
    overflow = rest - hp
    hp = max(0, hp - rest)
    out = {"hp": hp, "temp_hp": temp, "absorbed": absorbed, "taken": rest,
           "dropped": was_up and hp == 0, "instant_death": False, "dead": False}
    if hp == 0:
        if cs.char_type == "pc":
            out["instant_death"] = overflow >= cs.max_hp
        else:
            out["dead"] = True
    return out


def concentration_dc(damage: int) -> int:
    return min(30, max(10, damage // 2))


# ------------------------------------------------------------------ areas

def area_shape(area: dict, origin: tuple[float, float], origin_size: float, aim: tuple[float, float] | None,
               cell_mm: float, self_range: bool) -> dict | None:
    """Turn an automation area ({shape, size_sq, width_sq}) into a concrete shape on the table.
    Mirrors the dashboard's JS geometry so previews and results always agree."""
    shape = area.get("shape")
    size = float(area.get("size_sq", 0)) * cell_mm
    ox, oy = origin
    if shape == "emanation" or (shape in ("sphere", "cylinder") and self_range and aim is None):
        return {"type": "circle", "ox": ox, "oy": oy, "radius": size + max(origin_size, 1) * cell_mm / 2}
    if aim is None:
        return None
    ax, ay = aim
    if shape in ("sphere", "cylinder"):
        # points of origin sit on grid intersections
        cx, cy = round(ax / cell_mm) * cell_mm, round(ay / cell_mm) * cell_mm
        return {"type": "circle", "ox": cx, "oy": cy, "radius": size}
    theta = math.atan2(ay - oy, ax - ox)
    if shape == "cone":
        return {"type": "cone", "ox": ox, "oy": oy, "theta": theta, "len": size, "half": CONE_HALF_ANGLE}
    if shape == "line":
        width = float(area.get("width_sq", 1)) * cell_mm
        return {"type": "line", "ox": ox, "oy": oy, "theta": theta, "len": size, "width": width}
    if shape == "cube":
        if self_range:
            # a cube that starts at the caster's space and extends toward the aim
            half = max(origin_size, 1) * cell_mm / 2
            return {"type": "line", "ox": ox + math.cos(theta) * half, "oy": oy + math.sin(theta) * half,
                    "theta": theta, "len": size, "width": size}
        cx, cy = round(ax / cell_mm) * cell_mm, round(ay / cell_mm) * cell_mm
        return {"type": "square", "ox": cx, "oy": cy, "half": size / 2}
    return None


def point_in_shape(sh: dict, x: float, y: float) -> bool:
    dx, dy = x - sh["ox"], y - sh["oy"]
    t = sh["type"]
    if t == "circle":
        return math.hypot(dx, dy) <= sh["radius"] + 0.01
    if t == "square":
        return abs(dx) <= sh["half"] + 0.01 and abs(dy) <= sh["half"] + 0.01
    along = dx * math.cos(sh["theta"]) + dy * math.sin(sh["theta"])
    across = -dx * math.sin(sh["theta"]) + dy * math.cos(sh["theta"])
    if t == "line":
        return -0.01 <= along <= sh["len"] + 0.01 and abs(across) <= sh["width"] / 2 + 0.01
    if math.hypot(dx, dy) > sh["len"] or along <= 0:
        return False
    return abs(math.atan2(across, along)) <= sh["half"] + 0.001


def creature_in_shape(sh: dict, pos: tuple[float, float], size_cells: float, cell_mm: float) -> bool:
    """Caught if any part of its space is inside: sample a 3x3 grid across the footprint."""
    n = max(size_cells, 1)
    h = n * cell_mm / 2 * 0.9
    return any(point_in_shape(sh, pos[0] + fx * h, pos[1] + fy * h) for fx in (-1, 0, 1) for fy in (-1, 0, 1))
