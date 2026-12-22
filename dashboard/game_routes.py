"""Game API: compendium, combat tracker, rules resolution and the phone player app.

Players open http://<pc-address>:8000/player on any phone or tablet (Android or iPhone, no app store:
"Add to Home screen" installs it). The page stays in sync over a WebSocket (/ws/table), with plain
polling of /api/table as a fallback.
"""
import asyncio
import io
import json
import socket
import time
from pathlib import Path

from fastapi import Request, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse, JSONResponse, Response

from config.settings import CELL_HEIGHT_MM, CELL_WIDTH_MM, DASHBOARD_PORT, GRID_COLS, GRID_ROWS, InventoryItem
from game import rules
from game.compendium import default as default_compendium
from game.sheet import creature_options, monster_to_sheet, sheet_to_dict, slots_for
from game.table import RuleError, TableGame

TEMPLATES = Path(__file__).parent / "templates"


def lan_address() -> str:
    """The PC's address on the local network (what phones should open)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))     # no packet is sent; this just picks the LAN interface
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


def _err(e: RuleError, status: int = 409):
    return JSONResponse({"error": e.code, "code": e.code, **e.info}, status_code=status)


def _hp_state(cs) -> str:
    if "dead" in cs.conditions:
        return "dead"
    if cs.hp <= 0:
        return "down"
    if cs.hp <= cs.max_hp / 2:
        return "bloodied"
    return "ok"


def setup_game(server):
    """Attach the rules engine and its routes to a DashboardServer."""
    app = server.app
    bus = server.state_bus
    comp = default_compendium()

    def mover(mid, x, y):
        cnc = server.cnc_driver
        if cnc is not None and cnc.connected and game.settings.get("magnet_moves", True):
            cnc.move_and_rotate_mini(int(mid), x, y, None, kind="move")
        else:
            bus.set_manual_position(int(mid), x_mm=x, y_mm=y)

    game = TableGame(bus, comp, CELL_WIDTH_MM, mover=mover)
    game.settings["magnet_moves"] = True
    server.game = game

    # ------------------------------------------------------------------ snapshots
    def tokens(for_dm: bool) -> list[dict]:
        reveal = for_dm or game.settings["reveal_monster_hp"]
        out = []
        chars = bus.get_all_characters()
        for mid, m in bus.get_all_miniatures().items():
            cs = chars.get(mid)
            if cs is None:
                continue
            t = {"id": mid, "name": cs.name, "x": round(m.x_mm, 1), "y": round(m.y_mm, 1),
                 "theta": round(m.theta_deg, 1), "size": cs.size_cells, "color": list(cs.color),
                 "type": cs.char_type, "conditions": cs.conditions, "hp_state": _hp_state(cs)}
            if cs.char_type != "enemy" or reveal:
                t.update(hp=cs.hp, max_hp=cs.max_hp, temp_hp=cs.temp_hp)
            if cs.char_type != "enemy" or for_dm:
                t["ac"] = cs.ac
            out.append(t)
        return out

    def scrub(entry: dict, for_dm: bool) -> dict:
        """Players don't learn monster AC or remaining HP from the log (unless the DM reveals HP)."""
        if for_dm:
            return entry
        e = {k: v for k, v in entry.items() if k != "ac"}
        if "hp" in e and not game.settings["reveal_monster_hp"]:
            cs = bus.get_character(e.get("mid", -1))
            if cs is None or cs.char_type == "enemy":
                e.pop("hp", None)
                e.pop("max_hp", None)
        return e

    def game_view(mid=None, for_dm=False) -> dict:
        with game.lock:
            log = [scrub(e, for_dm) for e in list(game.log)[-80:] if for_dm or not e.get("secret")]
            if for_dm:
                reqs = list(game.requests.values())
                ress = list(game.resolutions.values())
            else:
                reqs = game.requests_for(mid) if mid is not None else []
                ress = [r for r in game.resolutions.values()
                        if mid is not None and (r["actor"] == mid or any(t["mid"] == mid for t in r["targets"]))]
            view = {
                "version": game.version,
                "combat": game.combat_view(),
                "requests": reqs,
                "resolutions": [_strip_resolution(r, for_dm) for r in ress],
                "log": log,
                "plans": {str(k): v for k, v in game.plans.items()},
                "players": {str(k): {"name": v.get("name", ""), "online": time.time() - v.get("seen", 0) < 6}
                            for k, v in game.players.items()},
                "settings": dict(game.settings),
            }
        return view

    def _strip_resolution(r, for_dm):
        r = dict(r)
        r.pop("auto", None)
        if not for_dm:
            r["targets"] = [{k: v for k, v in t.items() if k != "ac"} for t in r["targets"]]
        return r

    def me_view(mid: int):
        cs = bus.get_character(mid)
        if cs is None:
            return None
        d = sheet_to_dict(cs)
        d["options"] = creature_options(cs, comp) if comp.available else []
        d["slots"] = slots_for(cs, comp) if comp.available else [0] * 9
        try:
            d["budget"] = game.movement_budget(mid)
        except RuleError:
            d["budget"] = None
        return d

    def table_snapshot(mid=None, for_dm=False) -> dict:
        vr = bus.get_visible_region()
        snap = {
            "t": round(time.time(), 2),
            "grid": {"cols": GRID_COLS, "rows": GRID_ROWS, "cw": CELL_WIDTH_MM, "ch": CELL_HEIGHT_MM},
            "tokens": tokens(for_dm),
            "images": [{"id": i.image_id, "file": i.filename, "x": i.x_norm, "y": i.y_norm, "w": i.width_norm,
                        "h": i.height_norm, "rot": i.rotation_deg, "op": i.opacity, "z": i.z_order,
                        "scale": i.scale}
                       for i in bus.get_placed_images() if i.is_visible],
            "visible_region": {"c0": vr.col_start, "r0": vr.row_start, "c1": vr.col_end, "r1": vr.row_end} if vr else None,
            "background": bus.get_background_image() is not None,
            "game": game_view(mid, for_dm),
        }
        if mid is not None:
            snap["me"] = me_view(mid)
        return snap

    server.game_view = game_view      # /api/state includes this for the DM dashboard

    # ------------------------------------------------------------------ pages
    @app.get("/player", response_class=HTMLResponse)
    async def player_page():
        return HTMLResponse((TEMPLATES / "player.html").read_text(encoding="utf-8"),
                            headers={"Cache-Control": "no-cache"})

    @app.get("/player/manifest.json")
    async def player_manifest():
        return JSONResponse({
            "name": "Aksarium Giocatore", "short_name": "Aksarium", "start_url": "/player", "scope": "/",
            "display": "standalone", "orientation": "any",
            "background_color": "#14231d", "theme_color": "#1a2d26",
            "icons": [{"src": "/static/icons/icon-192.png", "sizes": "192x192", "type": "image/png"},
                      {"src": "/static/icons/icon-512.png", "sizes": "512x512", "type": "image/png"}],
        })

    @app.get("/api/net/info")
    async def net_info(request: Request):
        ip = lan_address()
        port = request.url.port or DASHBOARD_PORT          # the port this page was really opened on
        return JSONResponse({"ip": ip, "port": port, "player_url": f"http://{ip}:{port}/player",
                             "dm_url": f"http://{ip}:{port}/"})

    @app.get("/api/qr.svg")
    async def qr_svg(text: str):
        import segno
        buf = io.BytesIO()
        segno.make(text[:500], error="m").save(buf, kind="svg", scale=6, border=2, dark="#10231b", light="#ffffff")
        return Response(buf.getvalue(), media_type="image/svg+xml")

    # ------------------------------------------------------------------ sync
    @app.get("/api/table")
    async def table(mid: int | None = None, dm: int = 0):
        if mid is not None:
            game.players.setdefault(mid, {"name": ""})["seen"] = time.time()
        return JSONResponse(table_snapshot(mid, bool(dm)), headers={"Cache-Control": "no-store"})

    @app.websocket("/ws/table")
    async def table_ws(websocket: WebSocket):
        await websocket.accept()
        q = websocket.query_params
        mid = int(q["mid"]) if q.get("mid", "").lstrip("-").isdigit() else None
        for_dm = q.get("dm") == "1"
        last = None
        try:
            while True:
                if mid is not None:
                    game.players.setdefault(mid, {"name": ""})["seen"] = time.time()
                snap = table_snapshot(mid, for_dm)
                stamp = snap.pop("t")
                key = json.dumps(snap, ensure_ascii=False, separators=(",", ":"))
                if key != last:                 # only send when something actually changed
                    snap["t"] = stamp
                    await websocket.send_text(json.dumps(snap, ensure_ascii=False, separators=(",", ":")))
                    last = key
                await asyncio.sleep(0.25)
        except (WebSocketDisconnect, RuntimeError):
            pass
        finally:
            if mid is not None and mid in game.players:
                game.players[mid]["seen"] = time.time()

    # ------------------------------------------------------------------ compendium
    @app.get("/api/compendium/index")
    async def compendium_index(request: Request):
        if not comp.available:
            return JSONResponse({"error": "Compendium not built", "code": "no_compendium"}, status_code=404)
        body = comp.index_gzip()
        if "gzip" in request.headers.get("accept-encoding", ""):
            return Response(body, media_type="application/json",
                            headers={"Content-Encoding": "gzip", "Cache-Control": "max-age=3600"})
        import gzip
        return Response(gzip.decompress(body), media_type="application/json")

    @app.get("/api/compendium/search")
    async def compendium_search(q: str, kinds: str = ""):
        return JSONResponse({"results": comp.search(q, kinds.split(",") if kinds else None)})

    @app.get("/api/compendium/{kind}/{eid}")
    async def compendium_entry(kind: str, eid: str):
        e = comp.get(kind, eid)
        if e is None:
            return JSONResponse({"error": "Not found", "code": "not_found"}, status_code=404)
        return JSONResponse(e)

    @app.post("/api/compendium/spawn")
    async def spawn_monster(request: Request):
        """Put a compendium monster on the table with its full stat block (and in combat if one is running)."""
        data = await request.json()
        m = comp.get("monsters", str(data.get("monster_id", "")))
        if m is None:
            return JSONResponse({"error": "Unknown monster", "code": "not_found"}, status_code=404)
        sheet = monster_to_sheet(m, data.get("lang", "it"), comp)
        mid = int(data.get("marker_id", -1))
        if mid < 0:
            mid = server._next_free_marker()
        if data.get("name"):
            sheet["name"] = str(data["name"])[:40]
        if data.get("roll_hp") and m.get("hp_roll"):
            from game import dice
            sheet["hp"] = sheet["max_hp"] = max(1, dice.roll(m["hp_roll"]).total)
        sheet["color"] = data.get("color", [196, 64, 52])
        sheet["marker_id"] = mid
        cs = server._build_sheet(sheet)
        bus.add_character(cs)
        if "x_mm" in data or "grid_col" in data:
            x, y = server._target_mm(data)
            if cs.size_cells >= 2 and cs.size_cells % 2 == 0 and "x_mm" not in data:
                x, y = x - CELL_WIDTH_MM / 2, y - CELL_HEIGHT_MM / 2     # even-sized creatures sit on a corner
            bus.update_miniature(mid, x, y, 0.0)
        if game.combat["active"] and data.get("join_combat", True):
            try:
                game.add_to_combat(mid)
            except RuleError:
                pass
        return JSONResponse({"status": "spawned", "marker_id": mid, "name": cs.name})

    @app.get("/api/compendium/loot")
    async def compendium_loot(monster_id: str = "", marker_id: int | None = None):
        """Loot for a monster (house rule): coins by CR, its gear, maybe a magic item."""
        if marker_id is not None and not monster_id:
            cs = bus.get_character(marker_id)
            monster_id = cs.monster_id if cs else ""
        m = comp.get("monsters", monster_id)
        if m is None:
            return JSONResponse({"error": "Unknown monster", "code": "not_found"}, status_code=404)
        from game.loot import generate
        return JSONResponse(generate(m, comp))

    @app.post("/api/character/learn")
    async def learn_spell(request: Request):
        data = await request.json()
        cs = bus.get_character(int(data["marker_id"]))
        sid = str(data.get("spell_id", ""))
        if cs is None or comp.get("spells", sid) is None:
            return JSONResponse({"error": "Not found", "code": "not_found"}, status_code=404)
        ids = [s for s in cs.spell_ids if s != sid]
        if not data.get("remove"):
            ids.append(sid)
        bus.update_character(cs.marker_id, spell_ids=ids)
        return JSONResponse({"status": "ok", "spell_ids": ids})

    @app.post("/api/character/give")
    async def give_item(request: Request):
        """Add a compendium weapon / armour / magic item to a character's inventory."""
        data = await request.json()
        cs = bus.get_character(int(data["marker_id"]))
        kind = {"weapon": "weapons", "armor": "armor", "item": "magic_items"}.get(data.get("kind"))
        e = comp.get(kind, str(data.get("id", ""))) if kind else None
        if cs is None or e is None:
            return JSONResponse({"error": "Not found", "code": "not_found"}, status_code=404)
        lang = data.get("lang", "it")
        name = e["name"].get(lang) or e["name"]["it"]
        inv = list(cs.inventory)
        same = next((i for i in inv if i.ref == f"{data['kind']}:{e['id']}" and data.get("kind") == "item"), None)
        if same is not None:          # stack identical magic items (potions, ammunition)
            same.quantity += int(data.get("quantity", 1))
            bus.update_character(cs.marker_id, inventory=inv)
            return JSONResponse({"status": "ok", "ac": cs.ac})
        inv.append(InventoryItem(name=name, quantity=int(data.get("quantity", 1)), ref=f"{data['kind']}:{e['id']}",
                                 equipped=data.get("kind") in ("weapon", "armor"),
                                 description=(e.get("sub") or {}).get(lang, "") if kind == "magic_items" else ""))
        updates = {"inventory": inv}
        if kind == "armor" and data.get("equip", True):
            ac = e.get("ac", {})
            if ac.get("shield"):
                updates["ac"] = cs.ac + ac["base"]
            else:
                dexm = rules.ability_mod(cs, "dex") if ac.get("dex") else 0
                if ac.get("max_dex") is not None:
                    dexm = min(dexm, ac["max_dex"])
                updates["ac"] = ac["base"] + dexm
        bus.update_character(cs.marker_id, **updates)
        return JSONResponse({"status": "ok", "ac": updates.get("ac", cs.ac)})

    @app.post("/api/character/coins")
    async def give_coins(request: Request):
        """Add gold (as a stacked "Monete d'oro" inventory line) to a character."""
        data = await request.json()
        cs = bus.get_character(int(data["marker_id"]))
        if cs is None:
            return JSONResponse({"error": "Not found", "code": "not_found"}, status_code=404)
        gp = int(data.get("gp", 0))
        inv = list(cs.inventory)
        purse = next((i for i in inv if i.ref == "coins:gp"), None)
        if purse is None:
            purse = InventoryItem(name=data.get("label", "Monete d'oro (mo)"), quantity=0, ref="coins:gp")
            inv.append(purse)
        purse.quantity = max(0, purse.quantity + gp)
        bus.update_character(cs.marker_id, inventory=inv)
        return JSONResponse({"status": "ok", "gp": purse.quantity})

    @app.post("/api/character/class")
    async def set_class(request: Request):
        """Apply a compendium class: saving throw proficiencies, spellcasting ability, proficiency bonus."""
        data = await request.json()
        cs = bus.get_character(int(data["marker_id"]))
        cls = comp.get("classes", str(data.get("class_id", "")))
        if cs is None or cls is None:
            return JSONResponse({"error": "Not found", "code": "not_found"}, status_code=404)
        level = int(data.get("level", cs.level))
        lang = data.get("lang", "it")
        saves = {ab.upper(): ab in cls.get("saves", []) for ab in rules.ABILITIES}
        # class features up to this level go on the sheet ("Capacità"), keeping anything the DM wrote by hand
        feats = [f"{f['name'].get(lang) or f['name']['it']} ({f['level']})" for f in cls.get("features", [])
                 if f["level"] <= level and "sottoclasse" not in f["name"]["it"].lower()]
        old_class_feats = {f"{f['name'].get(lang) or f['name']['it']} ({f['level']})" for f in cls.get("features", [])}
        abilities = [a for a in cs.abilities if a not in old_class_feats] + feats
        bus.update_character(cs.marker_id, class_id=cls["id"], level=level, char_class=cls["name"].get(lang, ""),
                             saving_throws=saves, spell_ability=cls.get("spell_ability") or "",
                             proficiency_bonus=rules.proficiency_for_level(level), abilities=abilities)
        return JSONResponse({"status": "ok"})

    # ------------------------------------------------------------------ helpers for handlers
    async def body(request: Request) -> dict:
        try:
            return await request.json()
        except Exception:
            return {}

    def run(fn, *a, **kw):
        try:
            out = fn(*a, **kw)
            return JSONResponse({"status": "ok", "result": out, "game": game_view(for_dm=True)})
        except RuleError as e:
            return _err(e)

    def run_player(mid, fn, *a, **kw):
        try:
            out = fn(*a, **kw)
            if isinstance(out, dict) and "targets" in out and "actor" in out:
                out = _strip_resolution(out, False)
            return JSONResponse({"status": "ok", "result": out, "game": game_view(mid)})
        except RuleError as e:
            return _err(e)

    @app.get("/api/combat/options")
    async def combat_options(marker_id: int):
        """What a creature can do (for the DM's action picker), with its caster numbers."""
        view = me_view(marker_id)
        if view is None:
            return JSONResponse({"error": "unknown_creature", "code": "unknown_creature"}, status_code=404)
        cs = bus.get_character(marker_id)
        dc, atk = game._caster_numbers(cs)
        return JSONResponse({"options": view["options"], "slots": view["slots"], "slots_used": view["slots_used"],
                             "budget": view["budget"], "level": cs.level, "spell_dc": dc, "spell_attack": atk,
                             "monster_id": cs.monster_id})

    # ------------------------------------------------------------------ DM: combat control
    @app.post("/api/combat/start")
    async def combat_start(request: Request):
        d = await body(request)
        mids = d.get("marker_ids") or [mid for mid in bus.get_all_characters() if bus.get_miniature(mid)]
        return run(game.start_combat, mids)

    @app.post("/api/combat/begin")
    async def combat_begin():
        return run(game.begin_now)

    @app.post("/api/combat/next")
    async def combat_next():
        return run(game.next_turn)

    @app.post("/api/combat/prev")
    async def combat_prev():
        return run(game.prev_turn)

    @app.post("/api/combat/end")
    async def combat_end():
        return run(game.end_combat)

    @app.post("/api/combat/add")
    async def combat_add(request: Request):
        d = await body(request)
        return run(game.add_to_combat, int(d["marker_id"]))

    @app.post("/api/combat/remove")
    async def combat_remove(request: Request):
        d = await body(request)
        return run(game.remove_from_combat, int(d["marker_id"]))

    @app.post("/api/combat/initiative")
    async def combat_initiative(request: Request):
        d = await body(request)
        return run(game.set_initiative, int(d["marker_id"]), int(d["total"]))

    @app.post("/api/combat/settings")
    async def combat_settings(request: Request):
        d = await body(request)
        for k in ("free_move", "reveal_monster_hp", "auto_player_saves", "enforce_turns", "magnet_moves"):
            if k in d:
                game.settings[k] = bool(d[k])
        game._touch()
        return JSONResponse({"status": "ok", "settings": game.settings})

    @app.post("/api/combat/request_roll")
    async def combat_request_roll(request: Request):
        d = await body(request)
        return run(game.request_roll, int(d["marker_id"]), d.get("kind", "save"), d.get("ability", "dex"),
                   d.get("dc"), d.get("label", ""), d.get("mode", "normal"))

    @app.post("/api/combat/auto_answer")
    async def combat_auto_answer(request: Request):
        d = await body(request)
        return run(game.auto_answer_all, d.get("marker_id"), d.get("resolution_id"))

    @app.post("/api/combat/answer")
    async def combat_answer(request: Request):
        """DM answers a request for a player (e.g. the player said their die out loud)."""
        d = await body(request)
        return run(game.answer, int(d["request_id"]), d.get("nat"), d.get("total"), by_dm=True)

    @app.post("/api/combat/act")
    async def combat_act(request: Request):
        d = await body(request)
        return run(game.act, int(d["actor"]), str(d["option_id"]), d.get("targets"), d.get("aim"),
                   d.get("slot_level"), d.get("source", "auto"), False, d.get("mode"), bool(d.get("versatile")))

    @app.post("/api/combat/submit")
    async def combat_submit(request: Request):
        d = await body(request)
        return run(game.submit_rolls, int(d["resolution_id"]), d.get("attack_nats"), d.get("damage"), None, True)

    @app.post("/api/combat/cancel")
    async def combat_cancel(request: Request):
        d = await body(request)
        return run(game.cancel, int(d["resolution_id"]))

    @app.post("/api/combat/hp")
    async def combat_hp(request: Request):
        """Damage (with type, so resistances apply) or healing from the DM."""
        d = await body(request)
        mid, amount = int(d["marker_id"]), int(d.get("amount", 0))
        if d.get("heal"):
            return run(game.heal, mid, amount, "DM")
        cs = bus.get_character(mid)
        if cs is None:
            return JSONResponse({"error": "unknown_creature", "code": "unknown_creature"}, status_code=404)
        adj, note = rules.adjust_damage(amount, d.get("type", ""), cs)
        return run(game.damage, mid, adj, bool(d.get("crit")), "DM", {"notes": [note] if note else []})

    @app.post("/api/combat/long_rest")
    async def combat_long_rest(request: Request):
        d = await body(request)
        mids = d.get("marker_ids") or [m for m, c in bus.get_all_characters().items() if c.char_type == "pc"]
        return run(game.long_rest, mids)

    @app.post("/api/combat/move")
    async def combat_move(request: Request):
        d = await body(request)
        return run(game.move, int(d["marker_id"]), d["path"], False)

    @app.post("/api/roll")
    async def dm_roll(request: Request):
        d = await body(request)
        return run(game.free_roll, None, str(d.get("expr", "1d20")), d.get("total"), d.get("label", ""),
                   bool(d.get("secret")))

    # ------------------------------------------------------------------ players (phones)
    def player_mid(d) -> int:
        mid = int(d["marker_id"])
        cs = bus.get_character(mid)
        if cs is None:
            raise RuleError("unknown_creature")
        return mid

    @app.get("/api/play/characters")
    async def play_characters():
        now = time.time()
        out = []
        for mid, cs in bus.get_all_characters().items():
            if cs.char_type not in ("pc", "ally"):
                continue
            p = game.players.get(mid, {})
            out.append({"marker_id": mid, "name": cs.name, "class": cs.char_class, "level": cs.level,
                        "color": list(cs.color), "player": cs.player_name,
                        "online": now - p.get("seen", 0) < 5})
        others = sum(1 for cs in bus.get_all_characters().values() if cs.char_type not in ("pc", "ally"))
        return JSONResponse({"characters": sorted(out, key=lambda c: c["name"]), "others": others},
                            headers={"Cache-Control": "no-store"})

    @app.post("/api/play/join")
    async def play_join(request: Request):
        d = await body(request)
        try:
            mid = player_mid(d)
        except RuleError as e:
            return _err(e, 404)
        name = str(d.get("player", ""))[:30]
        game.players[mid] = {"name": name, "seen": time.time()}
        bus.update_character(mid, player_name=name)
        game._emit("join", mid=mid, name=bus.get_character(mid).name, player=name)
        return JSONResponse({"status": "ok", "marker_id": mid})

    @app.post("/api/play/answer")
    async def play_answer(request: Request):
        d = await body(request)
        mid = int(d["marker_id"])
        return run_player(mid, game.answer, int(d["request_id"]), d.get("nat"), d.get("total"), False, False, mid)

    @app.post("/api/play/roll")
    async def play_roll(request: Request):
        d = await body(request)
        mid = int(d["marker_id"])
        return run_player(mid, game.free_roll, mid, str(d.get("expr", "1d20")), d.get("total"), d.get("label", ""))

    @app.post("/api/play/move")
    async def play_move(request: Request):
        d = await body(request)
        mid = int(d["marker_id"])
        return run_player(mid, game.move, mid, d.get("path") or [], True)

    @app.post("/api/play/dash")
    async def play_dash(request: Request):
        d = await body(request)
        mid = int(d["marker_id"])
        return run_player(mid, game.dash, mid, True)

    @app.post("/api/play/end_turn")
    async def play_end_turn(request: Request):
        d = await body(request)
        mid = int(d["marker_id"])
        return run_player(mid, game.next_turn, mid)

    @app.post("/api/play/plan")
    async def play_plan(request: Request):
        d = await body(request)
        mid = int(d["marker_id"])
        return run_player(mid, game.set_plan, mid, d.get("plan"))

    @app.post("/api/play/act")
    async def play_act(request: Request):
        d = await body(request)
        mid = int(d["marker_id"])
        return run_player(mid, game.act, mid, str(d["option_id"]), d.get("targets"), d.get("aim"),
                          d.get("slot_level"), d.get("source", "auto"), True, None, bool(d.get("versatile")))

    @app.post("/api/play/submit")
    async def play_submit(request: Request):
        d = await body(request)
        mid = int(d["marker_id"])
        return run_player(mid, game.submit_rolls, int(d["resolution_id"]), d.get("attack_nats"), d.get("damage"),
                          mid, False)

    @app.post("/api/play/cancel")
    async def play_cancel(request: Request):
        d = await body(request)
        mid = int(d["marker_id"])
        res = game.resolutions.get(int(d["resolution_id"]))
        if res is None or res["actor"] != mid:
            return _err(RuleError("not_your_action"))
        return run_player(mid, game.cancel, res["id"])

    return game
