"""Read-only access to compendium/data/compendium.json (SRD 5.2.1, Italian + English)."""
import gzip
import json
import os
import threading
import unicodedata

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_FILE = os.path.join(ROOT, "compendium", "data", "compendium.json")
KINDS = ("monsters", "spells", "magic_items", "weapons", "armor", "classes", "glossary", "feats", "species", "manual")


def fold(s: str) -> str:
    """Lowercase without accents, so "velocita" finds "velocità"."""
    return "".join(c for c in unicodedata.normalize("NFD", (s or "").lower()) if unicodedata.category(c) != "Mn")


class Compendium:
    def __init__(self, path: str = DATA_FILE):
        self.path = path
        self._lock = threading.Lock()
        self._data = None
        self._by_id = {}
        self._index_gz = None

    @property
    def available(self) -> bool:
        return os.path.exists(self.path)

    def _load(self):
        with self._lock:
            if self._data is not None:
                return
            with open(self.path, encoding="utf-8") as f:
                data = json.load(f)
            by_id = {}
            for kind in KINDS:
                items = data.get(kind, [])
                if kind in ("glossary", "feats", "species"):
                    for k, e in enumerate(items):
                        e.setdefault("id", f"{kind}-{k}")
                by_id[kind] = {e["id"]: e for e in items if "id" in e}
            self._data, self._by_id = data, by_id

    @property
    def data(self) -> dict:
        self._load()
        return self._data

    def meta(self) -> dict:
        return self.data.get("meta", {})

    def get(self, kind: str, eid: str):
        self._load()
        return self._by_id.get(kind, {}).get(eid)

    # ------------------------------------------------------------ summaries for lists and search
    def index(self) -> dict:
        d = self.data
        return {
            "meta": d.get("meta", {}),
            "monsters": [{"id": m["id"], "name": m["name"], "cr": m.get("cr"), "cr_num": m.get("cr_num", 0),
                          "type": m["type"], "size": m.get("size"), "ac": m["ac"], "hp": m["hp"], "xp": m.get("xp")}
                         for m in d["monsters"]],
            "spells": [{"id": s["id"], "name": s["name"], "level": s["level"], "school": s["school"],
                        "classes": s["classes"], "concentration": s["concentration"], "ritual": s["ritual"],
                        "area": (s.get("auto") or {}).get("area"), "save": ((s.get("auto") or {}).get("save") or {}).get("ability"),
                        "attack": bool((s.get("auto") or {}).get("attack"))}
                       for s in d["spells"]],
            "magic_items": [{"id": i["id"], "name": i["name"], "rarity": i["rarity"], "category": i["category"],
                             "attunement": i["attunement"]} for i in d["magic_items"]],
            "weapons": [{"id": w["id"], "name": w["name"], "damage": w["damage"], "category": w["category"],
                         "cost": w["cost"], "mastery": w["mastery"], "properties": w["properties"]} for w in d["weapons"]],
            "armor": [{"id": a["id"], "name": a["name"], "ac_text": a["ac_text"], "category": a["category"],
                       "cost": a["cost"]} for a in d["armor"]],
            "classes": [{"id": c["id"], "name": c["name"], "hit_die": c.get("hit_die"),
                         "spell_ability": c.get("spell_ability")} for c in d["classes"]],
            "glossary": [{"id": g["id"], "term": g["term"], "tag": g.get("tag", ""), "condition": g.get("condition")}
                         for g in d["glossary"]],
            "feats": [{"id": f["id"], "title": f["title"]} for f in d["feats"]],
            "species": [{"id": s["id"], "title": s["title"]} for s in d["species"]],
            "manual": [{"id": c["id"], "title": c["title"], "pages": c["pages"]} for c in d["manual"]],
        }

    def index_gzip(self) -> bytes:
        if self._index_gz is None:
            raw = json.dumps(self.index(), ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            self._index_gz = gzip.compress(raw, 6)
        return self._index_gz

    def search(self, q: str, kinds=None, limit: int = 40) -> list[dict]:
        qf = fold(q).strip()
        if not qf:
            return []
        out = []
        for kind in kinds or ("monsters", "spells", "magic_items", "weapons", "armor", "glossary", "feats"):
            for e in self.data.get(kind, []):
                names = e.get("name") or {"it": e.get("term") or e.get("title", "")}
                hay = fold(names.get("it", "")) + " | " + fold(names.get("en", ""))
                if qf in hay:
                    rank = 0 if fold(names.get("it", "")).startswith(qf) else 1
                    out.append((rank, kind, e["id"], names))
        out.sort(key=lambda x: (x[0], fold(x[3].get("it", ""))))
        return [{"kind": k, "id": i, "name": n} for _, k, i, n in out[:limit]]


_default = None


def default() -> Compendium:
    global _default
    if _default is None:
        _default = Compendium()
    return _default
