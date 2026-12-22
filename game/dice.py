"""Dice notation: "2d6+3", "1d20", "4d8 - 1", "3" — rolled with an injectable RNG so tests are exact."""
import random
import re
from dataclasses import dataclass, field

_TERM = re.compile(r"([+-]?)\s*(\d*)d(\d+)|([+-]?)\s*(\d+)")


@dataclass
class Roll:
    expr: str
    total: int
    dice: list[tuple[int, int]] = field(default_factory=list)   # (sides, value) for every die rolled
    bonus: int = 0

    def to_dict(self) -> dict:
        return {"expr": self.expr, "total": self.total, "dice": [v for _, v in self.dice], "bonus": self.bonus}


def parse(expr: str) -> tuple[list[tuple[int, int, int]], int]:
    """-> ([(sign, count, sides), ...], flat_bonus). Raises ValueError on garbage."""
    s = (expr or "").replace(" ", "").replace("−", "-").lower()
    if not s:
        return [], 0
    pos, dice, bonus = 0, [], 0
    for m in _TERM.finditer(s):
        if m.start() != pos:
            raise ValueError(f"bad dice expression: {expr!r}")
        pos = m.end()
        if m.group(3):
            sign = -1 if m.group(1) == "-" else 1
            count = int(m.group(2) or 1)
            if count > 100 or int(m.group(3)) > 1000:
                raise ValueError("too many dice")
            dice.append((sign, count, int(m.group(3))))
        else:
            bonus += (-1 if m.group(4) == "-" else 1) * int(m.group(5))
    if pos != len(s):
        raise ValueError(f"bad dice expression: {expr!r}")
    return dice, bonus


def roll(expr: str, rng: random.Random | None = None, crit: bool = False) -> Roll:
    """Roll an expression. crit=True doubles the number of dice (SRD critical hit), not the bonus."""
    rng = rng or random
    terms, bonus = parse(expr)
    rolled, total = [], bonus
    for sign, count, sides in terms:
        for _ in range(count * (2 if crit else 1)):
            v = rng.randint(1, sides)
            rolled.append((sides, v))
            total += sign * v
    return Roll(expr=expr, total=total, dice=rolled, bonus=bonus)


def average(expr: str) -> int:
    terms, bonus = parse(expr)
    return int(sum(sign * count * (sides + 1) / 2 for sign, count, sides in terms) + bonus)


def max_value(expr: str) -> int:
    terms, bonus = parse(expr)
    return sum(sign * count * sides for sign, count, sides in terms) + bonus


def d20(rng: random.Random | None = None, mode: str = "normal") -> tuple[int, list[int]]:
    """-> (kept natural value, all naturals). mode: normal / advantage / disadvantage."""
    rng = rng or random
    if mode in ("advantage", "disadvantage"):
        a, b = rng.randint(1, 20), rng.randint(1, 20)
        return (max(a, b) if mode == "advantage" else min(a, b)), [a, b]
    v = rng.randint(1, 20)
    return v, [v]


def combine_modes(advantage: bool, disadvantage: bool) -> str:
    """SRD: having both cancels out, no matter how many sources of each."""
    if advantage and not disadvantage:
        return "advantage"
    if disadvantage and not advantage:
        return "disadvantage"
    return "normal"
