"""
Build the bilingual (Italian + English) D&D compendium used by the Aksarium dashboard.

Sources (both free under CC-BY-4.0, SRD 5.2.1 / 2024 rules):
  sources/IT_SRD_CC_v5.2.1.pdf   official Italian System Reference Document (Wizards of the Coast)
  sources/en/5e-SRD-*.json       the same content as structured English data (5e-bits/5e-database, MIT)

Italian text is read from the PDF; each Italian entry is paired with its English twin by
numbers (monsters: HP, hit dice, AC, ability scores; spells: level, school, classes, …) so the
table can automate attacks, saves and damage from the structured data while showing Italian.

Run:  python compendium/build_compendium.py
Writes: compendium/data/compendium.json
"""
import json
import os
import re
import sys
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from pdf_reader import HEADING_COLOR, clean, join_spans, open_doc, read_lines, to_blocks  # noqa: E402

PDF = os.path.join(HERE, "sources", "IT_SRD_CC_v5.2.1.pdf")
EN_DIR = os.path.join(HERE, "sources", "en")
OUT_DIR = os.path.join(HERE, "data")

ATTRIBUTION_IT = ("Quest'opera include materiale tratto dal System Reference Document 5.2.1 (\"SRD 5.2.1\") di "
                  "Wizards of the Coast LLC, disponibile all'indirizzo https://www.dndbeyond.com/srd. Il SRD 5.2.1 è "
                  "concesso in licenza ai sensi della licenza di attribuzione 4.0 Internazionale di Creative Commons, "
                  "disponibile all'indirizzo https://creativecommons.org/licenses/by/4.0/legalcode.")
ATTRIBUTION_EN = ("This work includes material from the System Reference Document 5.2.1 (\"SRD 5.2.1\") by Wizards of "
                  "the Coast LLC, available at https://www.dndbeyond.com/srd. The SRD 5.2.1 is licensed under the "
                  "Creative Commons Attribution 4.0 International License, available at "
                  "https://creativecommons.org/licenses/by/4.0/legalcode.")

ABILITIES = ["str", "dex", "con", "int", "wis", "cha"]
AB_IT = {"forza": "str", "destrezza": "dex", "costituzione": "con", "intelligenza": "int", "saggezza": "wis",
         "carisma": "cha"}


def load_en(name):
    with open(os.path.join(EN_DIR, f"5e-SRD-{name}.json"), encoding="utf-8") as f:
        return json.load(f)


def num(s):
    s = s.replace("−", "-").replace("–", "-").replace("+", "").strip()
    return int(s)


def it_float(s):
    return float(s.replace(".", "").replace(",", "."))


def dice_norm(s):
    return re.sub(r"\s+", "", (s or "").replace("−", "-"))


def m_to_squares(m):
    return round(m / 1.5, 2)


# ============================================================ monsters

SECTION_NAMES = {
    "tratti": "traits", "azioni": "actions", "azioni bonus": "bonus_actions", "reazioni": "reactions",
    "azioni leggendarie": "legendary_actions",
}


def is_monster_title(ln):
    s = ln.first
    return s.color == HEADING_COLOR and s.font.startswith("GillSans-SemiBold") and 14.0 <= s.size <= 16.0


def is_group_heading(ln):
    s = ln.first
    return s.color == HEADING_COLOR and s.font.startswith("GillSans-SemiBold") and s.size >= 17


def section_header(ln):
    s = ln.first
    if s.color == HEADING_COLOR and s.font == "GillSans" and 11 <= s.size <= 13:
        return SECTION_NAMES.get(clean(ln.text).lower())
    return None


def parse_monsters(lines):
    monsters = []
    cur = None
    field = None           # label currently being filled
    entry = None           # action/trait being filled
    section = None
    last_entry_x = None

    def flush():
        nonlocal cur
        if cur:
            monsters.append(cur)
        cur = None

    for ln in lines:
        if is_group_heading(ln):
            flush()
            continue
        if is_monster_title(ln):
            flush()
            cur = {"name": clean(ln.text), "type_line": "", "fields": {}, "stats": [], "page": ln.page,
                   "traits": [], "actions": [], "bonus_actions": [], "reactions": [], "legendary_actions": []}
            field = entry = section = None
            continue
        if cur is None:
            continue
        sec = section_header(ln)
        if sec:
            section, entry, field = sec, None, None
            continue
        s0 = ln.first
        if section is None:
            if s0.font == "Optima-Italic" and s0.color != 0x231F20:
                cur["type_line"] = clean(cur["type_line"] + " " + ln.text)
                continue
            if s0.font.startswith("GillSans"):
                # ability table: numbers in GillSans (MOD/SALV headers are grey)
                for s in ln.spans:
                    t = s.text.strip()
                    if s.font == "GillSans" and re.fullmatch(r"[−\-+]?\d+", t):
                        cur["stats"].append(t)
                field = None
                continue
            if s0.font.startswith("Optima"):
                # label/value pairs, possibly two per line (CA … Iniziativa …)
                i = 0
                spans = ln.spans
                consumed = False
                while i < len(spans):
                    sp = spans[i]
                    if sp.font == "Optima-Bold":
                        field = clean(sp.text)
                        vals = []
                        i += 1
                        while i < len(spans) and spans[i].font != "Optima-Bold":
                            vals.append(spans[i])
                            i += 1
                        cur["fields"][field] = clean(join_spans(vals)) if vals else ""
                        consumed = True
                    else:
                        if field:
                            cur["fields"][field] = clean(cur["fields"][field] + " " + join_spans(spans[i:]))
                        consumed = True
                        break
                if consumed:
                    continue
            continue
        # traits / actions sections
        if s0.font.startswith("Optima-BoldItalic") or (s0.bold and s0.italic):
            label = []
            k = 0
            while k < len(ln.spans) and ln.spans[k].bold and ln.spans[k].italic:
                label.append(ln.spans[k])
                k += 1
            raw_label = clean(join_spans(label))
            rest = clean(join_spans(ln.spans[k:]))
            if entry is not None and entry.get("_open"):
                # the bold name wrapped onto this line ("... (3/giorno o 4/giorno nella" + "tana).")
                entry["name"] = clean(entry["name"] + " " + raw_label).rstrip(".").strip()
                entry["_open"] = not raw_label.endswith(".")
                entry["text"] = _join_text(entry["text"], rest) if rest else entry["text"]
                continue
            entry = {"name": raw_label.rstrip(".").strip(), "text": rest,
                     "_open": not raw_label.endswith(".") and not rest}
            cur[section].append(entry)
            last_entry_x = ln.x0
            continue
        if s0.font.startswith("Optima") or s0.font.startswith("Cambria"):
            text = join_spans(ln.spans)
            if entry is None:
                entry = {"name": "", "text": clean(text)}
                cur[section].append(entry)
            else:
                indented = last_entry_x is not None and ln.x0 > last_entry_x + 4 and ln.col == ln.col
                joiner = "\n" if indented and entry["text"] else ""
                if joiner:
                    entry["text"] = entry["text"] + "\n" + clean(text)
                else:
                    entry["text"] = _join_text(entry["text"], text)
            last_entry_x = min(last_entry_x or ln.x0, ln.x0) if not (last_entry_x and ln.x0 > last_entry_x + 4) else last_entry_x
            continue
    flush()
    return monsters


def _join_text(a, b):
    if not a:
        return clean(b)
    if a.endswith("­"):
        return clean(a[:-1] + b)
    return clean(a + " " + b)


def interpret_monster(m):
    f = m["fields"]
    out = {"name_it": m["name"], "page": m["page"], "type_line_it": m["type_line"]}
    out["ac"] = int(re.match(r"\d+", f.get("CA", "0")).group()) if re.match(r"\d+", f.get("CA", "")) else None
    ini = re.match(r"([−\-+]?\d+)\s*\((\d+)\)", f.get("Iniziativa", ""))
    out["init_mod"] = num(ini.group(1)) if ini else 0
    hp = re.match(r"(\d+)\s*\(([^)]*)\)", f.get("PF", ""))
    if hp:
        out["hp"], out["hp_roll"] = int(hp.group(1)), dice_norm(hp.group(2))
    else:
        mm = re.match(r"(\d+)", f.get("PF", ""))
        out["hp"], out["hp_roll"] = (int(mm.group(1)) if mm else None), ""
    out["speed_it"] = f.get("Velocità", "")
    stats = m["stats"]
    if len(stats) >= 18:
        out["scores"] = {ab: int(stats[i * 3].replace("−", "-")) for i, ab in enumerate(ABILITIES)}
        out["saves"] = {ab: num(stats[i * 3 + 2]) for i, ab in enumerate(ABILITIES)}
    else:
        out["scores"], out["saves"] = None, None
    gs = re.match(r"([\d/]+)\s*\(PE\s*([\d.]+)[^;)]*(?:;\s*BC\s*([+−\-]?\d+))?", f.get("GS", ""))
    if gs:
        out["cr"], out["xp"] = gs.group(1), int(gs.group(2).replace(".", ""))
        out["pb"] = num(gs.group(3)) if gs.group(3) else None
    for k_it, k in (("Abilità", "skills_it"), ("Resistenze", "resistances_it"), ("Vulnerabilità", "vulnerabilities_it"),
                    ("Immunità", "immunities_it"), ("Sensi", "senses_it"), ("Lingue", "languages_it"),
                    ("Equipaggiamento", "gear_it")):
        if f.get(k_it):
            out[k] = f[k_it]
    for sec in ("traits", "actions", "bonus_actions", "reactions", "legendary_actions"):
        out[sec] = m[sec]
    return out


def en_monster_key(e):
    scores = tuple(e[a] for a in ("strength", "dexterity", "constitution", "intelligence", "wisdom", "charisma"))
    return (e["hit_points"], dice_norm(e.get("hit_points_roll") or e.get("hit_dice")), scores)


def it_monster_key(m):
    return (m["hp"], m["hp_roll"], tuple(m["scores"][a] for a in ABILITIES)) if m.get("scores") else None


SIZE_EN = {"Minuscola": "Tiny", "Minuscolo": "Tiny", "Piccola": "Small", "Piccolo": "Small", "Media": "Medium",
           "Medio": "Medium", "Grande": "Large", "Enorme": "Huge", "Mastodontica": "Gargantuan",
           "Mastodontico": "Gargantuan"}
SIZE_CELLS = {"Tiny": 0.5, "Small": 0.5, "Medium": 1, "Large": 2, "Huge": 3, "Gargantuan": 4}


def cr_value(cr):
    if cr is None:
        return None
    if isinstance(cr, (int, float)):
        return float(cr)
    if "/" in cr:
        a, b = cr.split("/")
        return int(a) / int(b)
    return float(cr)


def parse_area_en(desc):
    """Area of effect in squares from English rules text (5 ft = 1 square)."""
    d = desc or ""
    m = re.search(r"(\d+)-foot-long,? (\d+)-foot-wide Line", d)
    if m:
        return {"shape": "line", "size_sq": int(m.group(1)) / 5, "width_sq": int(m.group(2)) / 5}
    m = re.search(r"(\d+)-foot-wide,? (\d+)-foot-long Line", d)
    if m:
        return {"shape": "line", "size_sq": int(m.group(2)) / 5, "width_sq": int(m.group(1)) / 5}
    m = re.search(r"(\d+) feet long and (\d+) feet wide", d)
    if m:
        return {"shape": "line", "size_sq": int(m.group(1)) / 5, "width_sq": int(m.group(2)) / 5}
    m = re.search(r"(\d+)-foot-radius,? \d+-foot-?\s?(?:high|tall) Cylinder", d)
    if m:
        return {"shape": "cylinder", "size_sq": int(m.group(1)) / 5}
    m = re.search(r"Cylinder that is \d+ feet tall with a (\d+)-foot radius", d)
    if m:
        return {"shape": "cylinder", "size_sq": int(m.group(1)) / 5}
    m = re.search(r"(\d+)-foot(?:-radius)? (Sphere|Cone|Cube|Emanation|Line|Cylinder)", d)
    if m:
        area = {"shape": m.group(2).lower(), "size_sq": int(m.group(1)) / 5}
        if area["shape"] == "line":
            area["width_sq"] = 1
        return area
    return None


def extra_damage_en(desc, first_type):
    """Second damage type in the same effect ('5d6 Fire damage and 5d6 Radiant damage')."""
    out = []
    for m in re.finditer(r"(\d+d\d+(?:\s*\+\s*\d+)?) (\w+) damage", desc or ""):
        t = m.group(2).lower()
        if t != first_type and t in ("acid", "bludgeoning", "cold", "fire", "force", "lightning", "necrotic",
                                     "piercing", "poison", "psychic", "radiant", "slashing", "thunder"):
            out.append({"dice": dice_norm(m.group(1)), "type": t})
    return out


SPELL_OVERRIDES = {
    # three darts that always hit; one more dart per slot level above 1
    "magic-missile": {"auto_hit": True, "darts": 3, "dart_dice": "1d4+1", "damage_type": "force",
                      "darts_per_slot": 1},
}


def automation_from_en_action(a):
    """Structured automation for one English action: attack roll or saving throw, damage, area."""
    auto = {}
    if a.get("attack_bonus") is not None:
        auto["attack"] = {"bonus": a["attack_bonus"]}
        desc = a.get("desc", "")
        rng = re.search(r"range (\d+)(?:/(\d+))? ft", desc)
        reach = re.search(r"reach (\d+) ft", desc)
        if reach:
            auto["attack"]["reach_sq"] = int(reach.group(1)) / 5
        if rng:
            auto["attack"]["range_sq"] = [int(rng.group(1)) / 5] + ([int(rng.group(2)) / 5] if rng.group(2) else [])
        auto["attack"]["kind"] = "ranged" if "Ranged" in desc.split(":")[0] and "Melee" not in desc.split(":")[0] else \
            ("either" if "Melee or Ranged" in desc else "melee")
    if a.get("dc"):
        dc_val = a["dc"].get("dc_value")
        if dc_val is None:
            m_dc = re.search(r"DC (\d+)", a.get("desc", ""))
            dc_val = int(m_dc.group(1)) if m_dc else None
        if dc_val is not None:
            auto["save"] = {"ability": a["dc"]["dc_type"]["index"], "dc": dc_val,
                            "on_success": a["dc"].get("success_type", "none")}
        area = parse_area_en(a.get("desc", ""))
        if area:
            auto["area"] = area
    dmg = []
    desc = a.get("desc", "")
    for d in a.get("damage", []):
        if not (d.get("damage_dice") and d.get("damage_type")):
            continue
        entry = {"dice": dice_norm(d.get("damage_dice")), "type": d["damage_type"]["index"]}
        # extra damage that only applies in some situations ("... if the attack roll had Advantage")
        pretty = d["damage_dice"].replace("+", " + ")
        pos = desc.find("(" + pretty + ")")
        if pos < 0:
            pos = desc.find("(" + d["damage_dice"] + ")")
        if pos > 0 and dmg:
            tail = desc[pos:].split(".")[0]
            if re.search(r"\b(if|while|when|against)\b", tail):
                entry["conditional"] = clean(tail.split(" damage", 1)[-1].strip(" ,"))
        dmg.append(entry)
    if dmg:
        auto["damage"] = dmg
    if a.get("usage"):
        u = a["usage"]
        auto["usage"] = {k: u[k] for k in ("type", "dice", "min_value", "times") if k in u}
    if a.get("multiattack_type") or a.get("actions"):
        auto["multiattack"] = [{"name": x.get("action_name"),
                                "count": int(x["count"]) if str(x.get("count", 1)).isdigit() else str(x.get("count"))}
                               for x in a.get("actions", [])]
    return auto


def pair_monsters(it_list, en_list):
    en_by_key = defaultdict(list)
    for e in en_list:
        en_by_key[en_monster_key(e)].append(e)
    out, unmatched = [], []
    used = set()
    for m in it_list:
        k = it_monster_key(m)
        cands = [e for e in en_by_key.get(k, []) if e["index"] not in used] if k else []
        if len(cands) > 1 and m.get("ac") is not None:
            cands = [e for e in cands if e["armor_class"][0]["value"] == m["ac"]] or cands
        e = cands[0] if cands else None
        if e:
            used.add(e["index"])
        else:
            unmatched.append(m["name_it"])
        out.append(build_monster(m, e))
    en_only = [e for e in en_list if e["index"] not in used]
    return out, unmatched, en_only


def build_monster(m, e):
    size_it = next((w for w in m["type_line_it"].replace(",", " ").split() if w in SIZE_EN), None)
    size_en = e["size"] if e else SIZE_EN.get(size_it, "Medium")
    rec = {
        "id": e["index"] if e else "it-" + re.sub(r"[^a-z0-9]+", "-", m["name_it"].lower()).strip("-"),
        "name": {"it": m["name_it"], "en": e["name"] if e else ""},
        "size": size_en, "size_cells": SIZE_CELLS.get(size_en, 1),
        "type": {"it": m["type_line_it"], "en": f"{e['size']} {e['type']}, {e['alignment']}" if e else ""},
        "ac": m["ac"], "hp": m["hp"], "hp_roll": m["hp_roll"], "init_mod": m["init_mod"],
        "speed": {"it": m.get("speed_it", ""), "en": ", ".join(f"{k} {v}" for k, v in (e or {}).get("speed", {}).items())},
        "speed_sq": _en_speed_squares(e) if e else _speed_squares(m.get("speed_it", "")),
        "scores": m["scores"], "saves": m["saves"],
        "cr": m.get("cr") if m.get("cr") else (str(e["challenge_rating"]) if e else None),
        "xp": m.get("xp") or (e or {}).get("xp"), "pb": m.get("pb") or (e or {}).get("proficiency_bonus"),
        "page": m["page"],
    }
    rec["cr_num"] = cr_value(rec["cr"])
    for k in ("skills_it", "resistances_it", "vulnerabilities_it", "immunities_it", "senses_it", "languages_it", "gear_it"):
        if m.get(k):
            rec[k] = m[k]
    if e:
        rec["gear_en"] = e.get("gear", "")
        rec["senses_en"] = ", ".join(f"{k.replace('_', ' ')} {v}" for k, v in e.get("senses", {}).items())
        rec["languages_en"] = e.get("languages", "")
        rec["resist"] = [str(x).lower() for x in e.get("damage_resistances", [])]
        rec["vuln"] = [str(x).lower() for x in e.get("damage_vulnerabilities", [])]
        rec["immune"] = [str(x).lower() for x in e.get("damage_immunities", [])]
        rec["condition_immune"] = [(x.get("index") if isinstance(x, dict) else str(x).lower())
                                   for x in e.get("condition_immunities", [])]
    for sec in ("traits", "actions", "bonus_actions", "reactions", "legendary_actions"):
        en_sec = (e or {}).get("special_abilities" if sec == "traits" else sec, []) or []
        items = []
        it_items = m[sec]
        for x in it_items:
            x.pop("_open", None)
        pairs = pair_actions([x for x in it_items if x["name"]], en_sec)
        for a in it_items:
            ea = pairs.get(id(a))
            items.append({"name": {"it": a["name"], "en": ea["name"] if ea else ""},
                          "text": {"it": a["text"], "en": ea["desc"] if ea else ""},
                          "auto": automation_from_en_action(ea) if ea else it_action_automation(a["text"])})
        if not it_items and en_sec:
            items = [{"name": {"it": "", "en": ea["name"]}, "text": {"it": "", "en": ea.get("desc", "")},
                      "auto": automation_from_en_action(ea)} for ea in en_sec]
        rec[sec] = items
    return rec


def _en_speed_squares(e):
    out = {}
    for k, v in (e.get("speed") or {}).items():
        mm = re.match(r"(\d+)", str(v))
        if mm and k in ("walk", "fly", "swim", "climb", "burrow"):
            out[k] = int(mm.group(1)) / 5
    return out


NAME_EQUIV = {"multiattacco": "multiattack", "incantesimi": "spellcasting",
              "resistenza leggendaria": "legendary resistance"}


def _sig_it(text):
    t = text.replace("\u2212", "-")
    bonus = re.search(r"Tiro per colpire[^:]*:\s*([+-]\d+)", t)
    dc = re.search(r"CD\s*(\d+)", t)
    dice = {dice_norm(x) for x in re.findall(r"(\d+d\d+(?:\s*[+-]\s*\d+)?)", t)}
    return (int(bonus.group(1)) if bonus else None, int(dc.group(1)) if dc else None, dice)


def _sig_en(desc):
    bonus = re.search(r"Attack Roll:\s*([+-]\d+)", desc)
    dc = re.search(r"DC\s*(\d+)", desc)
    dice = {dice_norm(x) for x in re.findall(r"(\d+d\d+(?:\s*[+-]\s*\d+)?)", desc)}
    return (int(bonus.group(1)) if bonus else None, int(dc.group(1)) if dc else None, dice)


def pair_actions(it_items, en_items):
    """Italian actions are sorted alphabetically in Italian, English ones in English:
    pair them by what they contain (attack bonus, DC, damage dice), name hints, then order."""
    scores = []
    for i, a in enumerate(it_items):
        si = _sig_it(a["text"])
        for j, ea in enumerate(en_items):
            se = _sig_en(ea.get("desc", ""))
            sc = 0
            if si[0] is not None and si[0] == se[0]:
                sc += 3
            if si[1] is not None and si[1] == se[1]:
                sc += 3
            sc += 2 * len(si[2] & se[2])
            if NAME_EQUIV.get(a["name"].lower().split(" (")[0]) == ea["name"].lower().split(" (")[0]:
                sc += 5
            scores.append((sc, i, j))
    scores.sort(key=lambda x: -x[0])
    used_i, used_j, out = set(), set(), {}
    for sc, i, j in scores:
        if sc <= 0 or i in used_i or j in used_j:
            continue
        used_i.add(i)
        used_j.add(j)
        out[id(it_items[i])] = en_items[j]
    rest_i = [i for i in range(len(it_items)) if i not in used_i]
    rest_j = [j for j in range(len(en_items)) if j not in used_j]
    if len(rest_i) == 1 and len(rest_j) == 1:
        out[id(it_items[rest_i[0]])] = en_items[rest_j[0]]
    else:
        # several purely descriptive entries left: pair by the first word of the name if we can
        for i, j in zip(rest_i, rest_j):
            out[id(it_items[i])] = en_items[j]
    return out


def _speed_squares(txt):
    out = {}
    for m in re.finditer(r"(?:(\w+)\s+)?(\d+(?:,\d+)?)\s*m", txt):
        kind = (m.group(1) or "walk").lower()
        kind = {"scalata": "climb", "nuoto": "swim", "volo": "fly", "scavo": "burrow"}.get(kind, "walk")
        out.setdefault(kind, m_to_squares(it_float(m.group(2))))
    return out


DMG_IT = {"acido": "acid", "contundenti": "bludgeoning", "freddo": "cold", "fuoco": "fire", "forza": "force",
          "fulmine": "lightning", "necrotici": "necrotic", "perforanti": "piercing", "veleno": "poison",
          "psichici": "psychic", "radiosi": "radiant", "taglienti": "slashing", "tuono": "thunder"}


def it_action_automation(text):
    """Fallback when there is no English twin: read attack/save/damage from the Italian text."""
    auto = {}
    atk = re.search(r"Tiro per colpire (in mischia|a distanza|in mischia o a distanza):\s*([+−\-]\d+)", text)
    if atk:
        auto["attack"] = {"bonus": num(atk.group(2)),
                          "kind": {"in mischia": "melee", "a distanza": "ranged"}.get(atk.group(1), "either")}
    sv = re.search(r"Tiro salvezza su (\w+):\s*CD\s*(\d+)", text)
    if sv:
        auto["save"] = {"ability": AB_IT.get(sv.group(1).lower(), "dex"), "dc": int(sv.group(2)),
                        "on_success": "half" if re.search(r"Successo:\s*metà", text) else "none"}
    dmg = []
    for mm in re.finditer(r"\d+\s*\(([\dd\s+−\-]+)\)\s*danni\s*(?:da\s+)?(\w+)", text):
        dmg.append({"dice": dice_norm(mm.group(1)), "type": DMG_IT.get(mm.group(2).lower(), mm.group(2).lower())})
    if dmg:
        auto["damage"] = dmg
    return auto


# ============================================================ spells

SCHOOL_IT = {"abiurazione": "abjuration", "ammaliamento": "enchantment", "divinazione": "divination",
             "evocazione": "conjuration", "illusione": "illusion", "invocazione": "evocation",
             "necromanzia": "necromancy", "trasmutazione": "transmutation"}
CLASS_IT = {"bardo": "bard", "chierico": "cleric", "druido": "druid", "mago": "wizard", "paladino": "paladin",
            "ranger": "ranger", "stregone": "sorcerer", "warlock": "warlock", "barbaro": "barbarian",
            "guerriero": "fighter", "ladro": "rogue", "monaco": "monk"}
SPELL_LABELS = {"Tempo di lancio:": "casting_time", "Gittata:": "range", "Componenti:": "components",
                "Durata:": "duration"}


def is_entry_heading(ln):
    s = ln.first
    return s.color == HEADING_COLOR and s.font.startswith("GillSans-SemiBold") and 11.5 <= s.size <= 12.5


def parse_spells(lines):
    spells, cur, field = [], None, None
    for ln in lines:
        if is_entry_heading(ln):
            if cur and not cur["school_line"] and not cur["body_lines"]:
                # a spell name that wrapped onto two lines
                cur["name"] = clean(cur["name"] + " " + ln.text)
                continue
            if cur:
                spells.append(cur)
            cur = {"name": clean(ln.text), "school_line": "", "fields": {}, "body_lines": [], "page": ln.page}
            field = None
            continue
        if cur is None or ln.is_heading():
            continue
        s0 = ln.first
        if s0.font == "Cambria-Italic" and not cur["fields"] and not cur["body_lines"]:
            cur["school_line"] = clean(cur["school_line"] + " " + ln.text)
            continue
        if s0.font.startswith("GillSans"):
            lab = clean(s0.text)
            if lab in SPELL_LABELS:
                field = SPELL_LABELS[lab]
                cur["fields"][field] = clean(join_spans(ln.spans[1:]))
            elif field:
                cur["fields"][field] = _join_text(cur["fields"][field], ln.text)
            continue
        cur["body_lines"].append(ln)
    if cur:
        spells.append(cur)
    out = []
    for sp in spells:
        blocks = to_blocks(sp["body_lines"])
        text, higher = [], ""
        for b in blocks:
            if b.label.lower().startswith(("utilizzo di uno slot", "potenziamento del trucchetto")):
                higher = (b.label + " " + b.text).strip()
            elif b.kind == "li":
                text.append("• " + b.text)
            elif b.kind == "row":
                text.append(b.text)
            else:
                text.append((b.label + " " + b.text).strip() if b.label else b.text)
        sl = sp["school_line"]
        m = re.match(r"(?:Trucchetto di (\w+)|(\w+) di (\d)\S* livello)\s*\(([^)]*)\)", sl)
        if m:
            school = (m.group(1) or m.group(2)).lower()
            level = 0 if m.group(1) else int(m.group(3))
            classes = [CLASS_IT.get(c.strip().lower(), c.strip().lower()) for c in m.group(4).split(",")]
        else:
            school, level, classes = "", None, []
        out.append({"name_it": sp["name"], "page": sp["page"], "school_line_it": sl,
                    "school": SCHOOL_IT.get(school, school), "level": level, "classes": sorted(classes),
                    "casting_time_it": sp["fields"].get("casting_time", ""), "range_it": sp["fields"].get("range", ""),
                    "components_it": sp["fields"].get("components", ""), "duration_it": sp["fields"].get("duration", ""),
                    "text_it": "\n".join(t for t in text if t), "higher_it": higher})
    return out


def _dice_set(t):
    return {dice_norm(x) for x in re.findall(r"(\d+d\d+(?:\s*[+\-−]\s*\d+)?)", t.replace("−", "-"))}


def _range_ft_from_it(r):
    m = re.search(r"([\d,.]+)\s*(?:metri|m\b)", r)
    return round(it_float(m.group(1)) / 1.5 * 5) if m else None


def _range_ft_from_en(r):
    m = re.search(r"(\d+)\s*(?:feet|foot|ft)", r or "")
    if m:
        return int(m.group(1))
    m = re.search(r"(\d+)\s*miles?", r or "")
    return int(m.group(1)) * 5280 if m else None


AREA_IT = {"linea": "line", "sfera": "sphere", "cono": "cone", "cubo": "cube", "emanazione": "emanation",
           "cilindro": "cylinder"}


def _minutes(txt):
    t = txt.lower()
    m = re.search(r"(\d+)\s*(round|minut|ora|ore|hour|giorn|day|settiman|week|anno|year)", t)
    if not m:
        return "inst" if ("istant" in t or "instant" in t) else ("perm" if ("dissolt" in t or "dispel" in t or "until" in t) else None)
    n, u = int(m.group(1)), m.group(2)
    mult = {"round": 0.1, "minut": 1, "ora": 60, "ore": 60, "hour": 60, "giorn": 1440, "day": 1440,
            "settiman": 10080, "week": 10080, "anno": 525600, "year": 525600}[u]
    return n * mult


def _range_kind(txt):
    t = (txt or "").lower()
    if "tocco" in t or "touch" in t:
        return "touch"
    if t.strip() in ("incantatore", "self") or t.startswith(("incantatore", "self")):
        return "self"
    if "vista" in t or "sight" in t:
        return "sight"
    if "illimitat" in t or "unlimited" in t:
        return "unlimited"
    return None


def _spell_score(sp, e):
    sc = 0
    ecl = sorted(c["index"] for c in e.get("classes", []))
    sc += 4 * len(set(ecl) & set(sp["classes"])) - 3 * len(set(ecl) ^ set(sp["classes"]))
    sc += 3 * len(_dice_set(sp["text_it"] + " " + sp["higher_it"]) &
                  _dice_set(e.get("description", "") + " " + e.get("higher_level", "")))
    rf_it, rf_en = _range_ft_from_it(sp["range_it"]), _range_ft_from_en(e.get("range", ""))
    if rf_it is not None and rf_it == rf_en:
        sc += 3
    rk_it, rk_en = _range_kind(sp["range_it"]), _range_kind(e.get("range", ""))
    if rk_it and rk_it == rk_en:
        sc += 3
    elif rk_it != rk_en:
        sc -= 2
    d_it, d_en = _minutes(sp["duration_it"]), _minutes(e.get("duration", ""))
    if d_it is not None and d_it == d_en:
        sc += 2
    areas_it = {v for k, v in AREA_IT.items() if re.search(r"\b" + k, sp["text_it"].lower())}
    areas_en = {a.lower() for a in re.findall(r"\b(Line|Sphere|Cone|Cube|Emanation|Cylinder)\b", e.get("description", ""))}
    sc += 3 * len(areas_it & areas_en)
    comps_it = set(re.findall(r"\b([VSM])\b", sp["components_it"].split("(")[0]))
    if comps_it == set(e.get("components", [])):
        sc += 1
    conc_it = "concentrazione" in sp["duration_it"].lower()
    if conc_it == bool(e.get("concentration")):
        sc += 1
    return sc


def pair_spells(it_list, en_list):
    """Score every Italian/English candidate pair of the same level and school, then assign the
    best pairs first (global greedy) so two similar spells can't steal each other's twin."""
    it_list = [sp for sp in it_list if sp["level"] is not None]
    idx = defaultdict(list)
    for e in en_list:
        idx[(e["level"], e["school"]["index"])].append(e)
    scored = []
    for i, sp in enumerate(it_list):
        for e in idx.get((sp["level"], sp["school"]), []):
            scored.append((_spell_score(sp, e), i, e["index"]))
    scored.sort(key=lambda x: -x[0])
    en_by_id = {e["index"]: e for e in en_list}
    match, used = {}, set()
    for sc, i, eid in scored:
        if i in match or eid in used:
            continue
        match[i] = eid
        used.add(eid)
    out, unmatched = [], []
    for i, sp in enumerate(it_list):
        e = en_by_id.get(match.get(i))
        if e is None:
            unmatched.append(sp["name_it"])
        out.append(build_spell(sp, e))
    en_only = [e["name"] for e in en_list if e["index"] not in used]
    return out, unmatched, en_only


def spell_automation(e, text_it):
    """Attack/save/area/damage for a spell, read from the structured English entry."""
    auto = {}
    if not e:
        return auto
    desc = (e.get("description") or "")
    if e.get("attack_type"):
        auto["attack"] = {"kind": e["attack_type"]}
    sv = re.search(r"(Strength|Dexterity|Constitution|Intelligence|Wisdom|Charisma) saving throw", desc)
    if sv:
        auto["save"] = {"ability": sv.group(1)[:3].lower(),
                        "on_success": "half" if re.search(r"half as much damage|Half damage|half damage", desc) else "none"}
    area = parse_area_en(desc)
    if area:
        auto["area"] = area
    dmg = e.get("damage") or {}
    if dmg.get("damage_type"):
        auto["damage_type"] = dmg["damage_type"]["index"]
        extra = extra_damage_en(desc, auto["damage_type"])
        if extra:
            auto["extra_damage"] = extra
    if dmg.get("damage_at_slot_level"):
        auto["damage_by_slot"] = {k: dice_norm(v) for k, v in dmg["damage_at_slot_level"].items()}
    if dmg.get("damage_at_character_level"):
        auto["damage_by_char_level"] = {k: dice_norm(v) for k, v in dmg["damage_at_character_level"].items()}
    heal = re.search(r"regains? (?:a number of )?Hit Points equal to (\d+d\d+)", desc)
    if heal:
        auto["heal"] = heal.group(1)
    _add_scaling(auto, desc, e.get("higher_level") or "")
    auto.update(SPELL_OVERRIDES.get(e["index"], {}))
    return auto


def _scale_dice(base, add, steps):
    """1d6 + 2 x 1d6 -> 3d6; different dice are appended (2d8+3 + 1d6 -> 2d8+3+1d6)."""
    m, a = re.match(r"(\d+)d(\d+)(.*)", base), re.match(r"(\d+)d(\d+)", add)
    if not a or steps <= 0:
        return base
    if m and m.group(2) == a.group(2):
        return f"{int(m.group(1)) + steps * int(a.group(1))}d{m.group(2)}{m.group(3)}"
    return f"{base}+{steps * int(a.group(1))}d{a.group(2)}"


def _add_scaling(auto, desc, higher):
    """The dataset stores only the base dice: build full tables from the rules text
    ("Cantrip Upgrade ... levels 5 (2d10), 11 (3d10), and 17 (4d10)" and "... for each spell slot level above 3")."""
    cu = re.search(r"damage increases by \d+d\d+ when you reach levels 5 \((\d+d\d+)\), 11 \((\d+d\d+)\), "
                   r"and 17 \((\d+d\d+)\)", desc)
    if cu and auto.get("damage_by_slot"):
        base = next(iter(auto["damage_by_slot"].values()))
        auto["damage_by_char_level"] = {"1": base, "5": cu.group(1), "11": cu.group(2), "17": cu.group(3)}
        del auto["damage_by_slot"]
    up = re.search(r"(damage|healing) increases by (\d+d\d+) for each (?:spell )?slot level above (\d+)",
                   desc + " " + higher)
    if not up:
        return
    lvl = int(up.group(3))
    if up.group(1) == "damage" and auto.get("damage_by_slot"):
        base = auto["damage_by_slot"].get(str(lvl)) or next(iter(auto["damage_by_slot"].values()))
        auto["damage_by_slot"] = {str(L): _scale_dice(base, up.group(2), L - lvl) for L in range(lvl, 10)}
    elif up.group(1) == "healing" and auto.get("heal"):
        auto["heal_by_slot"] = {str(L): _scale_dice(auto["heal"], up.group(2), L - lvl) for L in range(lvl, 10)}


def build_spell(sp, e):
    rec = {
        "id": e["index"] if e else "it-" + re.sub(r"[^a-z0-9]+", "-", sp["name_it"].lower()).strip("-"),
        "name": {"it": sp["name_it"], "en": e["name"] if e else ""},
        "level": sp["level"] if sp["level"] is not None else (e or {}).get("level"),
        "school": sp["school"] or ((e or {}).get("school") or {}).get("index", ""),
        "school_line": {"it": sp["school_line_it"], "en": ""},
        "classes": sp["classes"] or sorted(c["index"] for c in (e or {}).get("classes", [])),
        "casting_time": {"it": sp["casting_time_it"], "en": (e or {}).get("casting_time", "")},
        "range": {"it": sp["range_it"], "en": (e or {}).get("range", "")},
        "components": {"it": sp["components_it"],
                       "en": ", ".join((e or {}).get("components", [])) + (f" ({e['material']})" if e and e.get("material") else "")},
        "duration": {"it": sp["duration_it"], "en": (e or {}).get("duration", "")},
        "concentration": bool((e or {}).get("concentration")) or "concentrazione" in sp["duration_it"].lower(),
        "ritual": bool((e or {}).get("ritual")) or "rituale" in sp["casting_time_it"].lower(),
        "text": {"it": sp["text_it"], "en": (e or {}).get("description", "")},
        "higher": {"it": sp["higher_it"], "en": (e or {}).get("higher_level", "")},
        "auto": spell_automation(e, sp["text_it"]),
        "page": sp["page"],
    }
    return rec


# ============================================================ magic items

RARITY_IT = [("manufatt", "artifact"), ("molto rar", "very rare"), ("non comune", "uncommon"), ("comune", "common"), ("leggendari", "legendary"),
             ("artefatto", "artifact"), ("rarità variabile", "varies"), ("rar", "rare")]
CATEGORY_IT = {"arma": "weapon", "armatura": "armor", "anello": "ring", "bacchetta": "wand", "bastone": "staff",
               "pergamena": "scroll", "pozione": "potion", "verga": "rod", "oggetto meraviglioso": "wondrous item",
               "munizioni": "ammunition", "scudo": "armor"}


def _rarity_it(sub):
    t = sub.lower()
    for k, v in RARITY_IT:
        if re.search(r"\b" + k, t):
            return v
    return ""


def _category_it(sub):
    t = sub.lower()
    for k, v in CATEGORY_IT.items():
        if t.startswith(k):
            return v
    return ""


def parse_magic_items(lines):
    items, cur = [], None
    for ln in lines:
        if is_entry_heading(ln):
            if cur and not cur["sub"] and not cur["body"]:
                cur["name"] = clean(cur["name"] + " " + ln.text)
                continue
            if cur:
                items.append(cur)
            cur = {"name": clean(ln.text), "sub": "", "body": [], "page": ln.page}
            continue
        if cur is None or ln.is_heading():
            continue
        if ln.first.font == "Cambria-Italic" and not cur["body"]:
            cur["sub"] = clean(cur["sub"] + " " + ln.text)
            continue
        cur["body"].append(ln)
    if cur:
        items.append(cur)
    out = []
    for it in items:
        if not it["sub"]:
            continue  # a stray rules heading, not an item
        # the italic subtitle sometimes runs into the first italic sentence of the body
        cut = re.match(r"(.+?(?:\)|rar[oa]|comune|leggendari[oa]|manufatto|variabile))(?:\s+[A-Z].*)$", it["sub"])
        if cut:
            it["sub"] = cut.group(1)
        text = blocks_text(to_blocks(it["body"]))
        out.append({"name_it": it["name"], "sub_it": it["sub"], "text_it": text, "page": it["page"],
                    "rarity": _rarity_it(it["sub"]), "category": _category_it(it["sub"]),
                    "attunement": "sintonia" in it["sub"].lower()})
    return out


def blocks_text(blocks):
    parts = []
    for b in blocks:
        if b.kind in ("h3", "h4"):
            parts.append("## " + b.text)
        elif b.kind == "li":
            parts.append("• " + b.text)
        elif b.kind == "row":
            parts.append("| " + b.text)
        else:
            parts.append((f"**{b.label}** " if b.label else "") + b.text)
    return "\n".join(p for p in parts if p.strip())


def _en_item_category(e):
    first = (e.get("desc") or "").split("\n")[0].lower()
    for k in ("weapon", "armor", "ring", "wand", "staff", "scroll", "potion", "rod", "wondrous item", "ammunition"):
        if first.startswith(k):
            return k
    return (e.get("equipment_category") or {}).get("index", "")


ITEM_WORDS = {
    "pozione": "potion", "anello": "ring", "bacchetta": "wand", "bastone": "staff", "verga": "rod",
    "mantello": "cloak", "stivali": "boots", "guanti": "gloves|gauntlets", "cintura": "belt", "elmo": "helm",
    "amuleto": "amulet", "tunica": "robe", "veste": "robe", "spada": "sword", "scudo": "shield",
    "armatura": "armor|plate|mail", "corno": "horn", "sfera": "sphere|orb", "gemma": "gem", "pietra": "stone",
    "pietre": "stones", "polvere": "dust", "olio": "oil", "unguento": "ointment", "borsa": "bag", "sacca": "bag",
    "zainetto": "haversack", "tappeto": "carpet", "scopa": "broom", "mazza": "mace", "ascia": "axe",
    "martello": "hammer", "arco": "bow", "freccia": "arrow", "munizione": "ammunition", "pugnale": "dagger",
    "tridente": "trident", "lancia": "spear|lance", "giavellotto": "javelin", "faretra": "quiver",
    "collana": "necklace", "bracciali": "bracers", "occhiali": "goggles", "lenti": "lenses|eyes",
    "cappello": "hat", "manuale": "manual", "tomo": "tome", "talismano": "talisman|periapt", "ferri": "horseshoes",
    "manette": "shackles", "barca": "boat", "fortezza": "fortress", "lanterna": "lantern", "specchio": "mirror",
    "cubo": "cube", "mazzo": "deck", "figurina": "figurine", "statuetta": "figurine", "flauto": "pipes",
    "tamburo": "drum", "ampolla": "flask", "bottiglia": "bottle", "caraffa": "decanter", "ventaglio": "fan",
    "piuma": "feather", "perla": "pearl", "diadema": "circlet", "fascia": "headband", "medaglione": "medallion",
    "periapto": "periapt", "scarabeo": "scarab", "pergamena": "scroll", "volare": "flying", "volo": "flying",
    "velocità": "speed|quickness", "guarigione": "healing", "forza": "strength", "gigante": "giant", "giganti": "giant",
    "drago": "dragon", "draghi": "dragon", "fuoco": "fire", "fiamma": "flame", "fiamme": "flame",
    "gelo": "frost", "ghiaccio": "ice", "fulmine": "lightning", "fulmini": "lightning", "tuono": "thunder",
    "veleno": "poison", "resistenza": "resistance", "invisibilità": "invisibility", "protezione": "protection",
    "luce": "light", "notte": "night", "morte": "death", "vita": "life", "saggezza": "wisdom",
    "intelletto": "intellect", "bene": "good", "male": "evil", "guardiano": "guardian", "difesa": "defense",
    "nanica": "dwarven", "nanico": "dwarven", "elfici": "elvenkind", "elfico": "elvenkind|elven", "giaco": "chain|shirt", "animato": "animated",
    "danzante": "dancing", "sentinella": "sentinel", "cavaliere": "cavalier", "resurrezione": "resurrection",
    "anti-incantesimi": "spellguard", "potere": "power", "comando": "command|commanding|leadership", "meraviglie": "wonder",
    "segreti": "secrets", "paralisi": "paralysis", "terrore": "terror", "punizione": "smiting",
    "vendetta": "vengeance", "tempesta": "storm|tempest", "nuotare": "swimming", "camminare": "walking",
    "acqua": "water", "aria": "air", "respirare": "breathing", "evasione": "evasion", "saltare": "jumping",
    "molleggiati": "springing", "luminosità": "radiance", "longevità": "longevity", "crescita": "growth",
    "eroismo": "heroism", "vitalità": "vitality", "starnuto": "sneezing", "soffocamento": "choking",
    "sparizione": "disappearance", "asciutta": "dryness", "illusione": "illusion", "individuazione": "detection",
    "localizzazione": "location", "fortuna": "luck|luckstone", "incantesimi": "spell|spells",
    "assassina": "slaying", "ammazzadraghi": "dragon slayer", "ammazzagiganti": "giant slayer",
    "armi": "weapon", "arma": "weapon", "difensore": "defender", "berserker": "berserker", "maledetta": "cursed",
    "affilata": "sharpness", "vorpal": "vorpal", "sole": "sun", "lama": "blade", "luna": "moon",
    "occhio": "eye", "occhi": "eyes", "mano": "hand", "chiarezza": "clarity", "pensieri": "thoughts",
    "telepatia": "telepathy", "teletrasporto": "teleportation", "mente": "mind", "scudo": "shield",
    "incatenato": "binding", "legare": "binding", "vuoto": "void", "tentacoli": "tentacle", "tentacolo": "tentacle",
    "ragno": "spider", "aracnide": "arachnida", "manta": "manta", "pipistrello": "bat", "gufo": "owl",
    "elementale": "elemental", "elementali": "elemental", "prestigiatore": "conjuring", "trasformazione": "shifting",
    "ricordo": "recall", "gelo": "frost", "acido": "acid", "evocazione": "summoning", "nove": "nine",
    "vite": "lives", "ruba": "stealer", "ladro": "thief", "maestria": "mastery", "controllo": "control",
    "pioggia": "rain", "zolfo": "brimstone", "nascondimento": "hiding", "illuminazione": "lighting",
    "portatile": "portable", "buco": "hole", "tenebre": "darkness", "pace": "peace", "saggio": "sage",
    "comprensione": "comprehension", "puro": "pure", "fede": "faith", "guida": "guidance", "atmosfera": "atmosphere",
    "calore": "warmth", "caldo": "warmth", "freddo": "cold", "suprema": "supreme", "idra": "hydra",
    "nuoto": "swimming", "legame": "binding", "respiro": "breath", "velo": "veil", "campana": "chime",
    "apertura": "opening", "abbondanza": "abundance", "invulnerabilità": "invulnerability",
    "gassosa": "gaseous", "esercizio": "exercise", "azione": "action", "influenza": "influence",
    "nitido": "clear", "pensiero": "thought", "incantata": "glamoured", "borchiato": "studded",
    "anti-veleno": "poison", "ferita": "wound", "rimarginazione": "wound closure", "tuono": "thunder",
    "acrobata": "acrobat", "energetico": "energy", "ladreschi": "thievery", "nutriente": "sustenance",
    "parlanti": "speaking|sending", "salute": "health", "amore": "love", "filtro": "philter",
    "elisir": "elixir", "molti": "many",
}


def _item_name_score(name_it, name_en, has_variants=False):
    en = name_en.lower()
    sc = 0
    for w in re.findall(r"[\wàèéìòù'-]+", name_it.lower()):
        tr = ITEM_WORDS.get(w)
        if tr and any(re.search(r"\b" + re.escape(x), en) for x in tr.split("|")):
            sc += 4
    # "+1, +2 o +3" items: the English entry names one bonus or none ("Weapon +3", "Shield")
    plus_it = bool(re.search(r"\+\d", name_it))
    plus_en = bool(re.search(r"\+\d", name_en))
    if plus_it:
        sc += 6 if has_variants else (3 if plus_en else -4)
    elif plus_en:
        sc -= 4
    return sc


def _numbers_it(t):
    nums = set(re.findall(r"\bCD (\d+)", t))
    nums |= {str(round(it_float(x) / 1.5 * 5)) for x in re.findall(r"([\d,]+) metri", t)}
    nums |= set(re.findall(r"(\d+) cariche", t))
    return nums


def _numbers_en(t):
    nums = set(re.findall(r"\bDC (\d+)", t))
    nums |= set(re.findall(r"(\d+) (?:feet|foot)", t))
    nums |= set(re.findall(r"(\d+) charges", t))
    return nums


def pair_magic_items(it_list, en_list, name_map=None):
    """name_map: Italian -> English names (spells, monsters, conditions) found inside descriptions."""
    name_map = name_map or {}
    it_refs = []
    for it in it_list:
        low = it["text_it"].lower()
        it_refs.append({en for itn, en in name_map.items() if len(itn) > 5 and itn in low})
    scored = []
    for i, it in enumerate(it_list):
        for e in en_list:
            desc = e.get("desc", "")
            sc = _item_name_score(it["name_it"], e["name"], bool(e.get("variants")))
            er = ((e.get("rarity") or {}).get("name") or "").lower()
            if it["rarity"] and it["rarity"] in er:
                sc += 2
            if it["category"] and it["category"] == _en_item_category(e):
                sc += 2
            if bool(e.get("attunement")) == it["attunement"]:
                sc += 1
            sc += 2 * len(_dice_set(it["text_it"]) & _dice_set(desc))
            sc += 1.5 * len(_numbers_it(it["text_it"]) & _numbers_en(desc))
            dl = desc.lower()
            sc += 2 * sum(1 for en in it_refs[i] if en in dl)
            li, le = len(it["text_it"]), len(desc) * 1.12
            sc += 2 * min(li, le) / max(li, le, 1)
            scored.append((sc, i, e["index"]))
    scored.sort(key=lambda x: -x[0])
    by_id = {e["index"]: e for e in en_list}
    match, used = {}, set()
    for sc, i, eid in scored:
        if sc < 7 or i in match or eid in used:
            continue
        match[i] = eid
        used.add(eid)
    out = []
    for i, it in enumerate(it_list):
        e = by_id.get(match.get(i))
        auto = {}
        if e:
            heal = re.search(r"regain (\d+d\d+(?:\s*\+\s*\d+)?) Hit Points", e.get("desc", ""))
            if heal:
                auto["heal"] = dice_norm(heal.group(1))
        bonus = re.search(r"\+(\d)", it["name_it"])
        if bonus and it["category"] in ("weapon", "armor", "ammunition"):
            auto["bonus"] = int(bonus.group(1))
        out.append({"id": e["index"] if e else "it-" + re.sub(r"[^a-z0-9]+", "-", it["name_it"].lower()).strip("-"),
                    "name": {"it": it["name_it"], "en": e["name"] if e else ""},
                    "sub": {"it": it["sub_it"], "en": (e.get("desc", "").split("\n")[0] if e else "")},
                    "rarity": it["rarity"], "category": it["category"], "attunement": it["attunement"],
                    "text": {"it": it["text_it"], "en": e.get("desc", "") if e else ""}, "auto": auto,
                    "page": it["page"]})
    return out, [it_list[i]["name_it"] for i in range(len(it_list)) if i not in match]


# ============================================================ weapons & armor

DMG_TYPE_IT = {"taglienti": "slashing", "perforanti": "piercing", "contundenti": "bludgeoning",
               "tagliente": "slashing", "perforante": "piercing", "contundente": "bludgeoning"}
MASTERY_IT = {"vessazione": "vex", "rovesciamento": "topple", "graffio": "nick", "lentezza": "slow",
              "fiaccare": "sap", "spinta": "push", "doppio fendente": "cleave", "colpo di striscio": "graze"}
PROP_IT = {"accurata": "finesse", "leggera": "light", "pesante": "heavy", "due mani": "two-handed",
           "portata": "reach", "lancio": "thrown", "munizioni": "ammunition", "ricarica": "loading",
           "versatile": "versatile"}
COIN_IT = {"mo": "gp", "ma": "sp", "mr": "cp", "me": "ep", "mp": "pp"}


def _cost_it(txt):
    m = re.match(r"([\d.]+)\s*(mo|ma|mr|me|mp)", txt.strip())
    return (int(m.group(1).replace(".", "")), COIN_IT[m.group(2)]) if m else None


def _weapon_score(w, e):
    sc = 0
    d = e.get("damage") or {}
    if d.get("damage_dice") == w["dice"]:
        sc += 2
    if (d.get("damage_type") or {}).get("index") == w["dtype"]:
        sc += 2
    if (e.get("mastery") or {}).get("index") == MASTERY_IT.get(w["mastery_it"].lower()):
        sc += 3
    props_it = {v for k, v in PROP_IT.items() if k in w["properties_it"].lower()}
    props_en = {p_["index"] for p_ in e.get("properties", [])}
    sc += 2 * len(props_it & props_en) - 2 * len(props_it ^ props_en)
    cats = {c["index"] for c in e.get("equipment_categories", [])}
    cat_it = w["category_it"].lower()
    if ("semplici" in cat_it) == bool(cats & {"simple-weapons"}):
        sc += 2
    if ("distanza" in cat_it) == bool(cats & {"ranged-weapons"}):
        sc += 2
    c = e.get("cost") or {}
    if w["cost"] and (c.get("quantity"), c.get("unit")) == w["cost"]:
        sc += 2
    return sc


def parse_weapons(blocks, en_equipment):
    weapons, seen = [], set()
    category = ""
    for b in blocks:
        if b.kind == "row" and len(b.cells) == 1 and b.lines and b.lines[0].first.italic:
            category = b.text
            continue
        if b.kind != "row" or len(b.cells) < 6 or b.cells[0][1] == "Nome":
            continue
        name, dmg, props, mastery, weight, cost = [clean(c[1]) for c in b.cells[:6]]
        m = re.match(r"(\d+d\d+|\d+)\s+(\w+)", dmg)
        if not m or m.group(2).lower() not in DMG_TYPE_IT or name in seen:
            continue
        seen.add(name)
        weapons.append({"name_it": name, "category_it": category, "damage_it": dmg,
                        "properties_it": "" if props == "\u2014" else props,
                        "mastery_it": mastery, "weight_it": weight, "cost_it": cost,
                        "dice": m.group(1), "dtype": DMG_TYPE_IT.get((m.group(2) or "").lower(), ""),
                        "cost": _cost_it(cost)})
    en_w = [e for e in en_equipment if e.get("damage") and
            any(c["index"] == "weapons" for c in e.get("equipment_categories", []))]
    scored = sorted(((_weapon_score(w, e), i, e["index"]) for i, w in enumerate(weapons) for e in en_w),
                    key=lambda x: -x[0])
    by_id = {e["index"]: e for e in en_w}
    match, used = {}, set()
    for sc, i, eid in scored:
        if sc < 8 or i in match or eid in used:
            continue
        match[i] = eid
        used.add(eid)
    out = []
    for i, w in enumerate(weapons):
        best = by_id.get(match.get(i))
        rng = re.search(r"gittata ([\d,]+)/([\d,]+)", w["properties_it"])
        props_en = ", ".join(p_["name"] for p_ in (best or {}).get("properties", []))
        out.append({"id": best["index"] if best else "it-" + re.sub(r"[^a-z0-9]+", "-", w["name_it"].lower()).strip("-"),
                    "name": {"it": w["name_it"], "en": best["name"] if best else ""},
                    "category": {"it": w["category_it"],
                                 "en": next((c["name"] for c in (best or {}).get("equipment_categories", [])
                                             if c["index"].count("-") == 2), "")},
                    "damage": {"dice": w["dice"], "type": w["dtype"]},
                    "properties": {"it": w["properties_it"], "en": props_en},
                    "mastery": {"it": w["mastery_it"], "en": ((best or {}).get("mastery") or {}).get("name", "")},
                    "weight": {"it": w["weight_it"], "en": f"{best['weight']} lb" if best and best.get("weight") else ""},
                    "cost": {"it": w["cost_it"], "gp": _gp(w["cost"])},
                    # ranges in squares (1 square = 1.5 m)
                    "range_sq": [round(it_float(rng.group(1)) / 1.5), round(it_float(rng.group(2)) / 1.5)] if rng else None,
                    "reach_sq": 2 if "portata" in w["properties_it"].lower() else 1,
                    "finesse": "accurata" in w["properties_it"].lower(),
                    "ranged": "distanza" in w["category_it"].lower(),
                    "thrown": "lancio" in w["properties_it"].lower(),
                    "two_handed": "due mani" in w["properties_it"].lower(),
                    "versatile": (re.search(r"[Vv]ersatile \((\d+d\d+)\)", w["properties_it"]) or [None, None])[1]})
    return out


def _gp(cost):
    if not cost:
        return 0
    q, u = cost
    return q * {"gp": 1, "sp": 0.1, "cp": 0.01, "ep": 0.5, "pp": 10}[u]


def parse_armor(blocks, en_equipment):
    out = []
    category = ""
    en_a = [e for e in en_equipment if e.get("armor_class")]
    for b in blocks:
        if b.kind == "row" and len(b.cells) == 1 and b.lines and b.lines[0].first.italic:
            category = b.text
            continue
        if b.kind != "row" or len(b.cells) < 5:
            continue
        cells = [clean(c[1]) for c in b.cells]
        name, ac_txt = cells[0], cells[1]
        if not re.match(r"^(\+\d+|\d+)(\s*\+\s*modificatore.*)?$", ac_txt):
            continue  # weapon rows have dice here ("1d6 taglienti")
        cost = _cost_it(cells[-1])
        base = int(re.match(r"\+?(\d+)", ac_txt).group(1))
        best = None
        for e in en_a:
            if e["armor_class"].get("base") != base:
                continue
            c = e.get("cost") or {}
            if cost and (c.get("quantity"), c.get("unit")) == cost:
                best = e
                break
        str_min = re.search(r"For (\d+)", cells[2])
        out.append({"id": best["index"] if best else "it-" + re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-"),
                    "name": {"it": name, "en": best["name"] if best else ""},
                    "category": {"it": category, "en": ""},
                    "ac_text": {"it": ac_txt, "en": ""},
                    "ac": {"base": base, "dex": "Des" in ac_txt,
                           "max_dex": int(re.search(r"max (\d+)", ac_txt).group(1)) if "max" in ac_txt else None,
                           "shield": ac_txt.startswith("+")},
                    "stealth_disadvantage": "svantaggio" in cells[3].lower(),
                    "str_minimum": int(str_min.group(1)) if str_min else 0,
                    "weight": {"it": cells[4]}, "cost": {"it": cells[-1], "gp": _gp(cost)}})
    return out


# ============================================================ classes

CLASS_ORDER = ["barbarian", "bard", "cleric", "druid", "fighter", "rogue", "wizard", "monk", "paladin", "ranger",
               "sorcerer", "warlock"]
CLASS_NAME_IT = {"Barbaro": "barbarian", "Bardo": "bard", "Chierico": "cleric", "Druido": "druid",
                 "Guerriero": "fighter", "Ladro": "rogue", "Mago": "wizard", "Monaco": "monk", "Paladino": "paladin",
                 "Ranger": "ranger", "Stregone": "sorcerer", "Warlock": "warlock"}


def parse_classes(blocks, en_classes, en_features, en_levels):
    classes, cur, sub, feat = [], None, None, None
    for b in blocks:
        if b.kind == "h2" and b.text in CLASS_NAME_IT:
            cur = {"id": CLASS_NAME_IT[b.text], "name_it": b.text, "traits": [], "table": [], "intro": [],
                   "features": [], "subclass": None}
            classes.append(cur)
            sub = feat = None
            continue
        if cur is None:
            continue
        if b.kind == "h3" and b.text.lower().startswith("sottoclasse"):
            sub = {"name_it": b.text.split(":", 1)[-1].strip(), "features": []}
            cur["subclass"] = sub
            feat = None
            continue
        if b.kind == "h3" and b.text.lower().startswith("lista degli incantesimi"):
            feat = None
            sub_mode = "spells"
            continue
        m = re.match(r"Livello (\d+):\s*(.+)", b.text) if b.kind in ("h4", "h3") else None
        if m:
            feat = {"level": int(m.group(1)), "name_it": m.group(2).strip(), "blocks": []}
            (sub["features"] if sub else cur["features"]).append(feat)
            continue
        if b.kind == "row" and len(b.cells) >= 3 and clean(b.cells[0][1]) == str(len(cur["table"]) + 1)                 and len(cur["table"]) < 20:
            cur["table"].append([clean(c[1]) for c in b.cells])      # class progression row, wherever it sits
            continue
        if b.kind == "row" and len(b.cells) >= 3 and not cur.get("table_head") and "competenza" in b.text.lower():
            cur["table_head"] = [clean(c[1]) for c in b.cells]
            continue
        if b.kind == "row" and len(b.cells) == 1 and b.text.startswith("Privilegi d"):
            continue
        if b.kind == "row" and feat is None:
            if len(b.cells) == 2 and not cur["features"]:
                cur["traits"].append([clean(b.cells[0][1]), clean(b.cells[1][1])])
            continue          # class spell lists: the spells themselves already carry their classes
        if feat is not None and b.kind in ("p", "li", "row", "h4"):
            feat["blocks"].append(b)
    en_cls = {c["index"]: c for c in en_classes}
    feats_by_class = defaultdict(list)
    for f in en_features:
        cls = (f.get("class") or {}).get("index")
        if cls:
            lv = f.get("level")
            if isinstance(lv, dict):
                lv = int(re.search(r"(\d+)$", lv.get("index", "0")).group(1))
            feats_by_class[cls].append(dict(f, level=lv))
    feat_order = {}
    for lv in en_levels:
        for k, ft in enumerate(lv.get("features", [])):
            feat_order[ft["index"]] = k
    for cls in feats_by_class:
        feats_by_class[cls].sort(key=lambda f: (f["level"], feat_order.get(f["index"], 99)))
    out = []
    for c in classes:
        e = en_cls.get(c["id"], {})
        en_feats = feats_by_class.get(c["id"], [])
        def build(it_feats, is_sub):
            out_f = []
            by_level = defaultdict(list)
            for f in it_feats:
                by_level[f["level"]].append(f)
            for level, group in by_level.items():
                pool = [f for f in en_feats if f.get("level") == level and bool(f.get("subclass")) == is_sub]
                pairs = _pair_features(group, pool)
                for k, f in enumerate(group):
                    ef = pairs.get(k)
                    out_f.append({"level": f["level"], "name": {"it": f["name_it"], "en": ef["name"] if ef else ""},
                                  "text": {"it": blocks_text(f["blocks"]), "en": _desc(ef)}})
            return sorted(out_f, key=lambda f: f["level"])
        feats = build(c["features"], False)
        sub_feats = build(c["subclass"]["features"], True) if c["subclass"] else []
        levels = sorted([lv for lv in en_levels if (lv.get("class") or {}).get("index") == c["id"] and not lv.get("subclass")],
                        key=lambda lv: lv["level"])
        slots, extra = {}, {}
        for lv in levels:
            sc = lv.get("spellcasting") or {}
            row = [sc.get(f"spell_slots_level_{i}", 0) for i in range(1, 10)]
            if any(row):
                slots[str(lv["level"])] = row
            if sc.get("cantrips_known") is not None:
                extra.setdefault("cantrips", {})[str(lv["level"])] = sc.get("cantrips_known")
            if sc.get("spells_known") is not None:
                extra.setdefault("prepared", {})[str(lv["level"])] = sc.get("spells_known")
        spellcasting = e.get("spellcasting") or {}
        out.append({
            "id": c["id"], "name": {"it": c["name_it"], "en": e.get("name", "")},
            "hit_die": e.get("hit_die"),
            "saves": [s_["index"] for s_ in e.get("saving_throws", [])],
            "spell_ability": ((spellcasting.get("spellcasting_ability") or {}).get("index")) if spellcasting else None,
            "traits_it": c["traits"], "table_it": c["table"], "table_head_it": c.get("table_head", []),
            "features": feats,
            "subclass": {"name": {"it": c["subclass"]["name_it"] if c["subclass"] else "", "en": ""},
                         "features": sub_feats},
            "slots": slots, **extra,
        })
    return out


FEATURE_EQUIV = {"incantesimi": "spellcasting", "attacco extra": "extra attack", "dono epico": "epic boon",
                 "aumento dei punteggi di caratteristica": "ability score improvement", "maestria": "expertise",
                 "padronanza d'armi": "weapon mastery", "stile di combattimento": "fighting style",
                 "evasione": "evasion", "difesa senza armatura": "unarmored defense", "ordine divino": "divine order",
                 "ordine primordiale": "primal order", "druidico": "druidic", "gergo ladresco": "thieves' cant"}


def _pair_features(group, pool):
    """Pair Italian and English features of one level by name equivalents, numbers and length."""
    scores = []
    for i, f in enumerate(group):
        txt = blocks_text(f["blocks"])
        for j, ef in enumerate(pool):
            desc = _desc(ef)
            sc = 0
            if FEATURE_EQUIV.get(f["name_it"].lower()) == ef["name"].lower():
                sc += 10
            if f["name_it"].lower().startswith("sottoclasse") and "subclass" in ef["name"].lower():
                sc += 10
            sc += 2 * len(_dice_set(txt) & _dice_set(desc))
            sc += 1.5 * len(_numbers_it(txt) & _numbers_en(desc))
            li, le = len(txt), len(desc) * 1.12
            sc += 3 * min(li, le) / max(li, le, 1)
            sc += 1 if i == j else 0
            scores.append((sc, i, j))
    scores.sort(key=lambda x: -x[0])
    out, ui, uj = {}, set(), set()
    for sc, i, j in scores:
        if i in ui or j in uj:
            continue
        out[i] = pool[j]
        ui.add(i)
        uj.add(j)
    return out


def _desc(ef):
    if not ef:
        return ""
    d = ef.get("desc") or ef.get("description")
    return "\n".join(d) if isinstance(d, list) else (d or "")


# ============================================================ glossary & conditions

CONDITION_IT = {"accecato": "blinded", "affascinato": "charmed", "assordato": "deafened", "indebolimento": "exhaustion",
                "spaventato": "frightened", "afferrato": "grappled", "incapacitato": "incapacitated",
                "invisibile": "invisible", "paralizzato": "paralyzed", "pietrificato": "petrified",
                "avvelenato": "poisoned", "prono": "prone", "trattenuto": "restrained", "stordito": "stunned",
                "privo di sensi": "unconscious"}


def parse_entries(blocks, level=("h4",)):
    """Generic 'heading + paragraphs' entries (glossary, feats, species, gear)."""
    out, cur = [], None
    for b in blocks:
        if b.kind in level:
            cur = {"title": b.text, "blocks": [], "page": b.page}
            out.append(cur)
        elif cur is not None and b.kind in ("p", "li", "row"):
            cur["blocks"].append(b)
    return [{"title": e["title"], "text": blocks_text(e["blocks"]), "page": e["page"]} for e in out]


def parse_glossary(blocks, en_conditions):
    entries = parse_entries(blocks)
    en_c = {c["index"]: c for c in en_conditions}
    out = []
    for e in entries:
        m = re.match(r"(.+?)\s*\[([^\]]+)\]\s*$", e["title"])
        term, tag = (m.group(1), m.group(2).lower()) if m else (e["title"], "")
        rec = {"term": term, "tag": tag, "text": e["text"], "page": e["page"]}
        cid = CONDITION_IT.get(term.lower())
        if cid and "condizione" in tag:
            rec["condition"] = cid
            ec = en_c.get(cid)
            if ec:
                rec["en"] = {"name": ec["name"], "text": _desc(ec)}
        out.append(rec)
    return out


# ============================================================ manual chapters

CHAPTERS = [
    ("rules", "Come si gioca", 5, 20), ("creation", "Creazione del personaggio", 21, 31),
    ("classes", "Classi", 32, 92), ("origins", "Origini dei personaggi", 93, 97), ("feats", "Talenti", 98, 100),
    ("equipment", "Equipaggiamento", 101, 117), ("spellcasting", "Incantesimi: le regole", 118, 120),
    ("glossary", "Glossario delle regole", 202, 219), ("toolbox", "Strumenti di gioco", 220, 231),
    ("magic-items-rules", "Oggetti magici: le regole", 232, 236), ("monsters-rules", "Mostri: le regole", 289, 293),
]


def serialize_blocks(blocks):
    out = []
    for b in blocks:
        if b.kind == "row":
            out.append(["row", [clean(c[1]) for c in b.cells] or [b.text]])
        elif b.label:
            out.append([b.kind, b.text, b.label])
        else:
            out.append([b.kind, b.text])
    return out


# ============================================================ main

def main():
    doc = open_doc(PDF)
    os.makedirs(OUT_DIR, exist_ok=True)
    report = {}

    it_monsters = [interpret_monster(m) for m in parse_monsters(read_lines(doc, 294, 405))]
    monsters, unmatched, en_only = pair_monsters(it_monsters, load_en("Monsters"))
    report["monsters"] = {"count": len(monsters), "without_english_twin": unmatched,
                          "english_only_forms": len(en_only)}

    spells, sp_unmatched, _ = pair_spells(parse_spells(read_lines(doc, 121, 201)), load_en("Spells"))
    report["spells"] = {"count": len(spells), "without_english_twin": sp_unmatched}

    name_map = {sp["name"]["it"].lower(): sp["name"]["en"].lower() for sp in spells if sp["name"]["en"]}
    name_map.update({m["name"]["it"].lower(): m["name"]["en"].lower() for m in monsters if m["name"]["en"]})
    items, it_unmatched = pair_magic_items(parse_magic_items(read_lines(doc, 237, 288)), load_en("Magic-Items"),
                                           name_map)
    report["magic_items_unmatched"] = it_unmatched
    report["magic_items"] = {"count": len(items), "without_english_twin": len(it_unmatched)}

    equipment = load_en("Equipment")
    eq_blocks = to_blocks(read_lines(doc, 103, 105))
    weapons = parse_weapons(eq_blocks, equipment)
    armor = parse_armor(eq_blocks, equipment)
    report["weapons"] = {"count": len(weapons), "without_english_twin": [w["name"]["it"] for w in weapons if not w["name"]["en"]]}
    report["armor"] = {"count": len(armor), "without_english_twin": [a["name"]["it"] for a in armor if not a["name"]["en"]]}

    classes = parse_classes(to_blocks(read_lines(doc, 32, 92)), load_en("Classes"), load_en("Features"), load_en("Levels"))
    report["classes"] = {c["id"]: {"features": len(c["features"]), "subclass_features": len(c["subclass"]["features"]),
                                   "slot_levels": len(c["slots"])} for c in classes}

    glossary = parse_glossary(to_blocks(read_lines(doc, 202, 219)), load_en("Conditions"))
    report["glossary"] = {"entries": len(glossary), "conditions": sum(1 for g in glossary if g.get("condition"))}

    feats = parse_entries(to_blocks(read_lines(doc, 98, 100)))
    species = parse_entries(to_blocks(read_lines(doc, 93, 97)), level=("h4", "h3"))

    manual = []
    for cid, title, a, b in CHAPTERS:
        manual.append({"id": cid, "title": title, "pages": [a, b], "blocks": serialize_blocks(to_blocks(read_lines(doc, a, b)))})

    data = {
        "meta": {"source": "SRD 5.2.1 (2024)", "license": "CC-BY-4.0", "attribution": {"it": ATTRIBUTION_IT, "en": ATTRIBUTION_EN},
                 "english_data": "5e-bits/5e-database (MIT), SRD content CC-BY-4.0"},
        "monsters": monsters, "spells": spells, "magic_items": items, "weapons": weapons, "armor": armor,
        "classes": classes, "glossary": glossary, "feats": feats, "species": species, "manual": manual,
    }
    path = os.path.join(OUT_DIR, "compendium.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
    report["file"] = {"path": path, "MB": round(os.path.getsize(path) / 1e6, 2)}
    for tmp in ("monsters_test.json", "spells_test.json"):
        try:
            os.remove(os.path.join(OUT_DIR, tmp))
        except OSError:
            pass
    print(json.dumps(report, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
