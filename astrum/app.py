"""The server. It owns the truth and computes everything; the browser draws what it is sent."""
from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
import itertools
import json
import logging
import math
from pathlib import Path
import threading
import time

import numpy as np
from fastapi import Body, FastAPI, HTTPException, Request, Response, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import constants as k
from . import display, kernels, picture, profiles, switches, workshop
from .accounts import COOKIE, Accounts
from .bullseye import BullseyeError
from .combat import gunnery
from .config import ROOT, load_config
from .detect import suite
from .ephemeris import Ephemeris
from .fields import gravity, magnetic, potential
from .fleets import edit as edit_fleet
from .frames import to_spherical
from .gate import Busy, OrderGate
from .level import Level
from .lobby import RULES, Lobbies, Lobby, LobbyError
from .shipai import ACTIONS, AFTERS, CONDITIONS, WEAPONS
from .ships import class_detail, class_summary, rules_dict
from .world import (
    KM,
    SystemNotFound,
    World,
    body_dict,
    chain_of,
    contact_dict,
    fleet_dict,
    formation_role,
    level_dict,
    level_dict_of,
    sensing,
    side_contacts,
)
from .zones import all_zones, classify

log = logging.getLogger("astrum.web")         # who connected, signed in, acted in a lobby, gave an order (serve.py: console and file)
_conn_n = itertools.count(1)    # the map's connections, for the simulation's side to tell apart
LOBBY_SEND_TIMEOUT_S = 5.0


def _is_https(request: Request) -> bool:
    if request.url.scheme == "https":
        return True
    forwarded = request.headers.get("x-forwarded-proto", "")
    return forwarded.split(",")[0].strip().lower() == "https"


def create_app(config: dict | None = None, sim: str = "inline", run_ahead: bool = False, auth: bool | None = None,
               dev: bool = False, preview: bool | None = None) -> FastAPI:
    """The web server. The simulation answers its pictures and orders: in a process of its own
    (sim="process", as serve.py runs it), or in this one (sim="inline", sharing this world: for
    tests and tools)."""
    config = config or load_config()
    if dev:
        auth, config = True, {**config, "server": {**config["server"], "pictures": config["dev"]["pictures"]}}
    world = World(config)
    if sim == "process":
        from .simhost import ProcessSim
        sim = ProcessSim(config, run_ahead)
    else:
        from .simhost import InlineSim
        sim = InlineSim(world, run_ahead)
    @asynccontextmanager
    async def lifespan(_):
        pumping, looping = asyncio.create_task(pump()), None
        if dev:
            await dev_lobby()
        if previewing:
            await start_preview()
            looping = asyncio.create_task(loop_preview())
        yield
        pumping.cancel()
        if looping:
            looping.cancel()
        sim.close()

    app = FastAPI(title="Invictus: Astrum", lifespan=lifespan)
    app.state.world, app.state.sim = world, sim

    @app.exception_handler(SystemNotFound)
    async def no_system(_request: Request, exc: SystemNotFound):
        return JSONResponse({"detail": str(exc)}, status_code=404)

    # ---- who asks, and as whom: sign-in, lobbies, and every request bound to them ------------------
    auth = config["server"]["auth"] if auth is None else auth
    accounts, lobbies = Accounts(config["paths"]["users"]), Lobbies()
    app.state.accounts, app.state.lobbies = accounts, lobbies
    hub: dict = {}
    hub_locks: dict = {}
    watching: dict = {}
    gate = OrderGate(config["server"]["orders_limit"], config["server"]["orders_span_s"])
    started, pushed = time.monotonic(), [0, time.monotonic(), 0.0]

    # ---- the guests' page: a level that runs on its own, shown to whoever asks, given nothing --------
    P = config["preview"]
    previewing = auth and not dev and (P["on"] if preview is None else preview)
    shown = Lobby("preview", P["level"], "")
    shown.rules["combat"] = False
    guest_side = None

    async def start_preview() -> None:
        nonlocal previewing, guest_side
        lv = world.levels.get(P["level"])
        out = await level_do({"id": lv.id, "do": "start", "combat": False}) if lv else {"ok": False, "detail": "no such level"}
        if not out["ok"]:
            log.warning("preview %r not started (%s): no guests", P["level"], out["detail"])
            previewing = False
            return
        sides = [x["id"] for x in sides_of(lv)]
        guest_side = P["side"] if P["side"] in sides else sides[0]
        log.info("preview: %s runs, shown to guests as %s", lv.id, guest_side)

    async def loop_preview() -> None:
        while True:
            await asyncio.sleep(60)
            try:
                lv, clock = world.levels.get(P["level"]), (await sim.call("levels", None)).get(P["level"])
                if lv is None:
                    continue
                if clock is None:
                    await level_do({"id": lv.id, "do": "start", "combat": False})
                elif clock["t"] - world.level_start(lv) > P["loop_days"] * 86400:
                    await level_do({"id": lv.id, "do": "restart"})
                    log.info("preview: %s from its start again", lv.id)
            except Exception as e:
                log.warning("preview loop error: %s", e)

    async def level_do(req: dict) -> dict:
        out = await sim.call("level", req)
        if out["ok"] and req.get("do") in ("start", "restart", "stop"):
            world.played(req.get("id"), req["do"])
        return out

    def user_of(conn) -> str | None:
        return accounts.who(conn.cookies.get(COOKIE)) or (config["dev"]["user"] if dev else None)

    async def dev_lobby() -> None:
        d = config["dev"]
        lv = world.levels.get(d["level"]) or world.level_of(d["level"]) or world.levels.get(f"system:{d['level']}")
        if lv is None:
            raise SystemExit(f"--dev: no level, scenario or system {d['level']!r} (levels: {', '.join(world.levels)})")
        lb, _ = lobbies.make(d["user"], lv.id)
        sides = [x["id"] for x in sides_of(lv)]
        lb.choose(d["user"], d["side"] if d["side"] in sides else sides[0], False)
        if not (out := await level_do({"id": lv.id, "do": "start"}))["ok"]:
            raise SystemExit(f"--dev: {out['detail']}")
        log.info("dev: %s hosts %s as %s", d["user"], lv.id, lb.members[d["user"]])

    def where(conn) -> str:
        return f"{conn.client.host}:{conn.client.port}" if conn.client else "?"

    def sides_of(lv: Level) -> list[dict]:
        ids = dict.fromkeys(f for s in lv.scenarios if s in world.scenarios for f in world.scenarios[s].factions)
        return [*({"id": f, "label": world.factions.label(f) if f in world.factions else f} for f in ids),
                {"id": picture.MASTER, "label": "MASTER"}]

    def granted(user: str | None):
        guest = previewing and accounts.is_guest(user)
        lb = shown if guest else lobbies.of(user) if user else None
        lv = world.levels.get(lb.level) if lb else None
        if lv is None:
            return None
        view = guest_side if guest else lb.members.get(user)
        sc = next((world.scenarios[x] for x in lv.scenarios if x in world.scenarios), None)
        return lb, lv, view, ((world.side_player(sc, view) if view else sc.player) if sc else None)

    def bound(req: dict, user: str | None) -> dict:
        if not auth:
            return req
        out = {k: v for k, v in req.items() if k not in ("level", "view", "player", "scenario", "picture")}
        g = granted(user)
        if g is not None:
            lb, lv, view, player = g
            out.update(view=view, player=player, picture=dict(lb.picture))
            if req.get("scenario") in lv.scenarios:
                out["scenario"] = req["scenario"]
            if "level" in req:
                out["level"] = lv.id
        return out

    def signed(request: Request) -> str | None:
        user = user_of(request)
        if auth and user is None:
            raise HTTPException(401, "sign in first")
        return user

    def no_guest(request: Request) -> None:
        if accounts.is_guest(signed(request)):
            raise HTTPException(403, "a guest looks and gives nothing: sign in for that")

    def acting(request: Request) -> str | None:
        no_guest(request)
        return signed(request)

    def levels_now(clocks: dict) -> list[dict]:
        return sorted(({**level_dict_of(world, lv, clocks.get(lv.id)), "sides": sides_of(lv)} for lv in world.levels.values()),
                      key=lambda d: (d["own"], d["name"]))

    async def _send_lobby(sock: WebSocket, msg: dict) -> None:
        lock = hub_locks.get(sock)
        if lock is None:
            return
        try:
            async with lock:
                await asyncio.wait_for(sock.send_json(msg), timeout=LOBBY_SEND_TIMEOUT_S)
        except Exception:
            hub.pop(sock, None)
            hub_locks.pop(sock, None)

    async def push() -> None:
        clocks = await sim.call("levels", None)
        listed = [d for d in levels_now(clocks) if not (previewing and d["id"] == P["level"])]
        state = {"lobbies": lobbies.as_list(set(hub.values())), "levels": listed}
        targets = list(hub.items())
        if targets:
            await asyncio.gather(*(_send_lobby(sock, {"kind": "lobby", "you": user, **state}) for sock, user in targets))

    async def act(user: str, msg: dict) -> None:
        do, closed = msg.get("do"), None
        if msg.get("level") and previewing and msg["level"] == P["level"]:
            raise LobbyError("the preview is the guests': it runs on its own")
        if do == "make":
            lv = world.levels.get(msg.get("level") or "")
            if lv is None:
                raise LobbyError(f"no level {msg.get('level')!r}")
            _, closed = lobbies.make(user, lv.id)
        elif do == "join":
            closed = lobbies.join(user, msg.get("lobby") or "")
        elif do == "leave":
            closed = lobbies.leave(user)
        elif do == "side":
            lb = lobbies.of(user)
            if lb is None or msg.get("side") not in (x["id"] for x in sides_of(world.levels[lb.level])):
                raise LobbyError("not a side of this level")
            lb.choose(user, msg["side"], lb.level in await sim.call("levels", None))
        elif do == "rules":
            lb = lobbies.hosted(user)
            lb.set_rules(msg.get("rules") or {})
            if "combat" in (msg.get("rules") or {}) and lb.level in await sim.call("levels", None):
                out = await level_do({"id": lb.level, "do": "combat", "combat": lb.rules["combat"]})
                if not out["ok"]:
                    raise LobbyError(out["detail"])
        elif do == "picture":
            lobbies.hosted(user).set_picture(msg.get("picture") or {})
        elif do == "level":
            lb, lv = lobbies.hosted(user), world.levels.get(msg.get("level") or "")
            if lv is None or lobbies.holding(lv.id):
                raise LobbyError("no such level, or it has a lobby of its own")
            if lb.level in await sim.call("levels", None):
                raise LobbyError("stop the level first")
            lb.level, lb.members = lv.id, dict.fromkeys(lb.members)
        elif do in ("run", "pause", "warp", "tick"):
            lb = lobbies.of(user)
            if lb is None or not lb.may_time(user):
                raise LobbyError(f"only the host, {lb.host if lb else 'of the lobby'}, works the level's clock (the host's rule)")
            out = await level_do({"id": lb.level, "do": do, "warp": msg.get("warp"), "tick_s": msg.get("tick_s")})
            if not out["ok"]:
                raise LobbyError(out["detail"])
        elif do in ("start", "restart", "stop"):
            lb = lobbies.hosted(user)
            out = await level_do({"id": lb.level, "do": do, "warp": msg.get("warp"), "combat": lb.rules["combat"]})
            if not out["ok"]:
                raise LobbyError(out["detail"])
        else:
            raise LobbyError(f"no lobby action {do!r}")
        if closed is not None:
            await level_do({"id": closed.level, "do": "stop"})

    @app.post("/api/signin")
    async def signin(request: Request, response: Response, req: dict = Body(...)):
        got = accounts.sign_in(req.get("name"), req.get("password"))
        if got is None:
            log.warning("sign-in refused: %r from %s", req.get("name"), where(request))
            raise HTTPException(401, "That name and password do not match")
        log.info("signed in: %s from %s", got[0], where(request))
        response.set_cookie(COOKIE, got[1], httponly=True, samesite="lax", secure=_is_https(request))
        return {"user": got[0]}

    @app.post("/api/guest")
    async def guest(request: Request, response: Response):
        if not previewing:
            raise HTTPException(404, "no preview on this server")
        name, token = accounts.guest()
        log.info("guest: %s from %s", name, where(request))
        response.set_cookie(COOKIE, token, httponly=True, samesite="lax", secure=_is_https(request))
        return {"user": name}

    @app.post("/api/signout")
    async def signout(request: Request, response: Response):
        user = user_of(request)
        if user is not None:
            closed = lobbies.leave(user)
            if closed is not None:
                await level_do({"id": closed.level, "do": "stop"})
            accounts.sign_out(request.cookies.get(COOKIE))
            log.info("signed out: %s from %s", user, where(request))
            await push()
        response.delete_cookie(COOKIE)
        return {"ok": True}

    @app.get("/api/me")
    def me(request: Request):
        user = user_of(request)
        lv = world.levels.get(P["level"]) if previewing else None
        return {"user": user, "auth": auth, "dev": dev, "admin": admin(user), "lobby": (lb := lobbies.of(user)) and lb.id,
                "pictures": "ask" if config["server"].get("pictures") == "ask" else "push",
                "guest": previewing and accounts.is_guest(user),
                "preview": lv and {"level": lv.id, "name": lv.name, "notes": lv.notes, "focus": P["focus"]}}

    @app.websocket("/ws/lobby")
    async def lobby_ws(sock: WebSocket):
        user = user_of(sock)
        if user is None or accounts.is_guest(user):
            await sock.close(code=4401 if user is None else 4403)
            return
        await sock.accept()
        hub[sock] = user
        hub_locks[sock] = asyncio.Lock()
        log.info("lobby socket open: %s from %s", user, where(sock))
        await push()
        try:
            while True:
                msg = await sock.receive_json()
                try:
                    await act(user, msg)
                    log.info("lobby: %s %s", user, json.dumps(msg))
                except LobbyError as e:
                    log.info("lobby: %s %s refused: %s", user, json.dumps(msg), e)
                    await _send_lobby(sock, {"kind": "error", "detail": str(e)})
                await push()
        except WebSocketDisconnect:
            pass
        finally:
            hub.pop(sock, None)
            hub_locks.pop(sock, None)
            log.info("lobby socket closed: %s", user)
            await push()

    @app.get("/api/meta")
    def meta(request: Request, view: str | None = None, player: str | None = None):
        world.check()
        g = granted(user_of(request)) if auth else None
        if auth:
            view, player = (g[2], g[3]) if g else (None, None)
        mine = (lambda sc: g is not None and sc.id in g[1].scenarios) if auth else (lambda sc: True)
        return {
            "version": world.version,
            "systems": [level_dict(world, s) for s in sorted(world.systems.values(), key=lambda s: s.name)],
            "players": [{"id": p.id, "name": p.name, "faction": p.faction,
                         "bullseyes": [{"id": b.id, "name": b.name, "system": b.system, "made": b.id in world.made.get(p.id, {})}
                                       for b in [*p.bullseyes.values(), *world.made.get(p.id, {}).values()]]}
                        for p in world.players.values()],
            "scenarios": [{"id": sc.id, "name": sc.name, "system": sc.system, "player": sc.player, "home": world.home(sc),
                           "view": (side := world.side(sc, view, player)) if mine(sc) else None,
                           "factions": [{"id": f, "name": world.factions[f].name if f in world.factions else f,
                                         "label": world.factions.label(f), "player": world.side_player(sc, f)}
                                        for f in sc.factions],
                           "contacts": side_contacts(world, sc, side) if mine(sc) else []}
                          for sc in world.scenarios.values()],
            "specs": {cid: {**spec.as_dict(), "sensors": suite(world.ships, world.ships.classes[cid])}
                      for cid in (world.ships.classes if world.ships else {}) if (spec := world.spec(cid)) is not None},
            "style": world.style,
            "speed_of_light_kms": k.C * KM,
            "formations": world.formations.as_dict() if world.formations else None,
            "ship_classes": len(world.ships.classes) if world.ships else 0,
            "display": {"rules": world.display_rules, "settings": world.settings},
            "picture": switches.described(config["picture"]),
            "rules": RULES,
        }

    def admin(user: str | None) -> bool:
        return not auth or (dev and user == config["dev"]["user"]) or accounts.role(user) == "admin"

    @app.get("/api/fleets")
    def fleets_list(request: Request):
        world.check()
        return {"fleets": [fleet_dict(world, fl) for fl in world.fleet_files.values()], "admin": admin(user_of(request)),
                "errors": {k: v for k, v in world.errors.items() if k.startswith("fleets/")}}

    @app.get("/api/fleets/{fid}")
    def fleet_one(request: Request, fid: str):
        world.check()
        fl = world.fleet_files.get(fid)
        if fl is None:
            raise HTTPException(404, f"no fleet {fid!r}")
        return {**fleet_dict(world, fl, units=True), "admin": admin(user_of(request))}

    fleet_writing = threading.Lock()

    @app.put("/api/fleets/{fid}")
    def fleet_edit(request: Request, fid: str, req: dict = Body(...)):
        user = user_of(request)
        if not admin(user):
            raise HTTPException(403, "only an admin edits the fleets")
        changes = req.get("units") or {}
        bad = {c["class"] for c in changes.values() if isinstance(c, dict) and c.get("class")} - {
            k for k, v in world.ships.classes.items() if v.drive}
        if bad:
            raise HTTPException(400, f"no ship class {', '.join(sorted(bad))} that flies")
        with fleet_writing:
            fl = world.fleet_files.get(fid)
            if fl is None:
                raise HTTPException(404, f"no fleet {fid!r}")
            path = Path(fl.source)
            before = path.read_text(encoding="utf-8")
            try:
                path.write_text(edit_fleet(before, changes), encoding="utf-8")
            except ValueError as e:
                raise HTTPException(400, str(e))
            world.reload()
            broken = {k: v for k, v in world.errors.items() if k.startswith(("fleets/", "scenarios/"))}
            if broken:
                path.write_text(before, encoding="utf-8")
                world.reload()
                raise HTTPException(400, "; ".join(f"{k}: {v}" for k, v in broken.items()))
        log.info("fleet %s edited by %s: %s", fid, user, ", ".join(f"{u} {sorted(c)}" for u, c in changes.items()))
        return {**fleet_dict(world, world.fleet_files[fid], units=True), "admin": True, "version": world.version}

    @app.get("/api/levels")
    async def levels():
        world.check()
        return levels_now(await sim.call("levels", None))

    @app.post("/api/level/{lid}")
    async def level(lid: str, request: Request, req: dict = Body(...)):
        user = acting(request)
        lb = lobbies.holding(lid)
        if auth and not (lb and (lb.host == user or (req.get("do") in ("run", "pause", "warp", "tick") and lb.may_time(user)))):
            raise HTTPException(403, "only the host of the level's lobby works its clock (or anyone, by the host's rule)")
        out = await level_do({**req, "id": lid})
        if not out["ok"]:
            raise HTTPException(out["status"], out["detail"])
        await push()
        return out

    @app.get("/api/status")
    def status():
        world.check()
        return {"version": world.version, "errors": world.errors, "compiled": kernels.HAVE_NUMBA, "kernels": kernels.status()}

    @app.get("/api/system/{sid}")
    def system(sid: str):
        s, eph = world.system(sid)
        zones = all_zones(s)
        return {
            "id": sid, "name": s.name, "root": s.root, "notes": s.notes, "sources": s.sources,
            "start": world.start_time(s),
            "frame": {"kind": s.frame.kind, "description": s.frame.description, "tied": s.frame.to_icrs is not None,
                      "distance_pc": s.frame.distance / k.PC if s.frame.distance else None},
            "bodies": [body_dict(s, b, zones) for b in s],
            "findings": [f.__dict__ for f in s.findings],
            "numerical_ephemeris": s.ephemeris and {"file": s.ephemeris["file"], "error": eph.numerical_error},
        }

    @app.get("/api/system/{sid}/orbits")
    def orbits(sid: str, t: float):
        s, _ = world.system(sid)
        n = config["sim"]["orbit_samples"]
        return {b.id: {"parent": b.parent, "points": (b.orbit.path(t, n) * KM).ravel().round(3).tolist()}
                for b in s if b.orbit is not None}

    @app.get("/api/system/{sid}/probe")
    def probe(request: Request, sid: str, x: float, y: float, z: float, t: float, player: str | None = None, bullseye: str = "system"):
        player = bound({"player": player}, user_of(request)).get("player")
        s, eph = world.system(sid)
        pos = eph.positions(t)
        p = np.array([x, y, z]) / KM
        where = classify(s, pos, p)
        g = gravity(s, eph, pos, p)
        B = magnetic(s, eph, pos, p, t)
        r, lon, lat = to_spherical(p)
        out = {
            "zone": {**where, "distance_km": where["distance"] * KM,
                     "altitude_km": where["altitude"] and where["altitude"] * KM,
                     "escape_kms": where["escape_velocity"] and where["escape_velocity"] * KM,
                     "orbital_kms": where["orbital_velocity"] and where["orbital_velocity"] * KM},
            "gravity_ms2": float(np.linalg.norm(g)), "gravity_vec": g.tolist(),
            "potential_km2s2": potential(s, pos, p) * 1e-6,
            "magnetic_nt": float(np.linalg.norm(B)) * 1e9,
            "spherical": {"r_km": r * KM, "lon_deg": math.degrees(lon), "lat_deg": math.degrees(lat)},
        }
        rb = world.resolved(sid, player, pos).get(bullseye)
        if rb:
            az, el, rng = rb.aer(p)
            out["aer"] = {"bullseye": bullseye, "bearing_deg": math.degrees(az), "elevation_deg": math.degrees(el),
                          "range_km": rng * KM, "light_s": rng / k.C}
        return out

    # ---- display rules and settings -------------------------------------------------------------
    @app.get("/api/display")
    def display_get():
        world.check()
        return {"rules": world.display_rules, "settings": world.settings}

    @app.post("/api/display/settings")
    def display_save(request: Request, values: dict = Body(...)):
        no_guest(request)
        try:
            merged = display.save_settings(world.display_rules, values, config["paths"]["settings"])
        except ValueError as e:
            raise HTTPException(422, str(e))
        world.reload()
        return {"settings": merged, "version": world.version}

    # ---- ship classes ---------------------------------------------------------------------------
    @app.get("/api/ships")
    def ships():
        world.check()
        reg = world.ships
        if reg is None:
            raise HTTPException(503, "the ship registry did not load")
        return {"version": world.version, "rules": rules_dict(reg),
                "classes": [class_summary(reg, sc) for sc in reg.classes.values()],
                "findings": [f.__dict__ for f in reg.findings]}

    @app.get("/api/ships/{cid}")
    def ship(cid: str):
        reg = world.ships
        if reg is None or cid not in reg.classes:
            raise HTTPException(404, f"no ship class {cid!r}")
        return {**class_detail(reg, reg.classes[cid]), "sensing": sensing(world, cid)}

    @app.get("/api/ships/{cid}/gunnery")
    def ship_gunnery(cid: str, target: str = "phalaena", tier: str = "rated", hp: float | None = None,
                     aspect: str = "broadside", battery: str | None = None):
        reg = world.ships
        if reg is None or cid not in reg.classes or target not in reg.classes:
            raise HTTPException(404, f"no ship class {cid if reg is None or cid not in reg.classes else target!r}")
        return gunnery(reg, cid, target, tier, hp, aspect, battery)

    # ---- the workshop: build systems from the map --------------------------------------------
    presets = Path(config["paths"]["systems"]).parent / "presets.toml"

    @app.get("/api/workshop/schema")
    def workshop_schema():
        return workshop.schema(world.style, presets)

    @app.get("/api/workshop/source/{sid}")
    def workshop_source(sid: str):
        s, _ = world.system(sid)
        if not s.source:
            raise HTTPException(404, f"{sid!r} has no file")
        return workshop.source(Path(s.source))

    def workshop_check_here(doc: dict) -> dict:
        system, findings = workshop.check(doc)
        out = {"ok": system is not None, "findings": [f.__dict__ for f in findings]}
        if system is not None:
            with world.lock:
                world.drafts["draft"] = (system, Ephemeris(system))
            out["draft"] = "draft"
        return out

    @app.post("/api/workshop/check")
    async def workshop_check_and_tell(request: Request, doc: dict = Body(...)):
        no_guest(request)
        out = workshop_check_here(doc)
        if out["ok"]:
            await sim.call("draft", doc)
        return out

    @app.post("/api/workshop/save")
    def workshop_save(request: Request, doc: dict = Body(...), overwrite: bool = False):
        no_guest(request)
        try:
            path = workshop.save(doc, Path(config["paths"]["systems"]), overwrite=overwrite)
        except workshop.WorkshopError as e:
            raise HTTPException(409, str(e))
        world.reload()
        return {"saved": path.name, "id": doc["system"]["id"], "version": world.version}

    @app.post("/api/bullseyes")
    async def bullseye_make(request: Request, req: dict = Body(...)):
        req = {**req, "player": bound(req, acting(request)).get("player")}
        try:
            b = world.make_bullseye(req.get("player") or "", req)
        except (BullseyeError, ValueError, TypeError) as e:
            raise HTTPException(400, str(e))
        await sim.call("bullseye", {"player": req["player"], "make": b.spec()})
        return {"ok": True, "bullseye": {"id": b.id, "name": b.name, "system": b.system, "made": True, "origin": b.origin}}

    @app.delete("/api/bullseyes/{player}/{bid}")
    async def bullseye_drop(request: Request, player: str, bid: str):
        if auth and player != bound({}, acting(request)).get("player"):
            raise HTTPException(403, "not your side's bullseye")
        try:
            world.drop_bullseye(player, bid)
        except BullseyeError as e:
            raise HTTPException(400, str(e))
        await sim.call("bullseye", {"player": player, "drop": bid})
        return {"ok": True}

    @app.get("/api/profiles")
    def profile_list(request: Request, player: str | None = None):
        world.check()
        player = bound({"player": player}, user_of(request)).get("player")
        M = world.minerva
        return {"profiles": [p.as_dict() for p in world.profiles_of(player).values()],
                "stances": {k: f"{s.label}: {s.text}" for k, s in M.stances.items()}, "minerva": M.as_dict(),
                "ranges": profiles.RANGES, "targets": list(profiles.TARGETS), "afters": AFTERS, "actions": ACTIONS,
                "conditions": CONDITIONS, "weapons": list(WEAPONS)}

    @app.post("/api/profiles")
    async def profile_make(request: Request, req: dict = Body(...)):
        req = {**req, "player": bound(req, acting(request)).get("player")}
        try:
            p = world.make_profile(req.get("player") or "", {k: v for k, v in req.items() if k != "player"})
        except ValueError as e:
            raise HTTPException(400, str(e))
        await sim.call("profile", {"player": p.player, "make": p.as_dict()})
        return {"ok": True, "profile": p.as_dict()}

    @app.delete("/api/profiles/{player}/{pid}")
    async def profile_drop(request: Request, player: str, pid: str):
        if auth and player != bound({}, acting(request)).get("player"):
            raise HTTPException(403, "not your side's profile")
        try:
            world.drop_profile(player, pid)
        except ValueError as e:
            raise HTTPException(400, str(e))
        await sim.call("profile", {"player": player, "drop": pid})
        return {"ok": True}

    @app.get("/api/engagement/{scenario}/{unit}")
    async def engagement(request: Request, scenario: str, unit: str, t: float | None = None, view: str | None = None,
                         player: str | None = None, n: int = 3):
        q = bound({"scenario": scenario, "unit": unit, "t": t, "view": view, "player": player, "n": n}, signed(request))
        out = await sim.call("engagement", q)
        if not out["ok"]:
            raise HTTPException(out["status"], out["detail"])
        return out["reply"]

    @app.delete("/api/order/{scenario}/{order_id}")
    async def order_withdraw(request: Request, scenario: str, order_id: str, view: str | None = None, player: str | None = None):
        got = await sim.call("withdraw", bound({"scenario": scenario, "order_id": order_id, "view": view, "player": player}, acting(request)))
        if not got["ok"]:
            raise HTTPException(got.get("status", 404), got.get("detail") or f"no order {order_id!r} from the map in {scenario}")
        return {"ok": True}

    @app.delete("/api/track/{scenario}/{track}")
    async def track_dismiss(request: Request, scenario: str, track: str, view: str | None = None, player: str | None = None):
        if not (await sim.call("dismiss", bound({"scenario": scenario, "track": track, "view": view, "player": player}, acting(request))))["ok"]:
            raise HTTPException(404, f"no track {track!r} in {scenario}")
        return {"ok": True}

    @app.post("/api/order")
    async def order(request: Request, req: dict = Body(...)):
        user, oid = acting(request), req.get("id")
        body = {k: v for k, v in req.items() if k != "id"}
        if auth:
            body = {k: v for k, v in bound(body, user).items() if k != "t"}
            g = granted(user)
            if g is None or g[1].id not in await sim.call("levels", None):
                log.info("order refused (409, no running level): %s from %s, order %s", user, where(request), oid)
                raise HTTPException(409, "your lobby's level is not running")

        async def send():
            out = await sim.call("order", body)
            if not out["ok"]:
                raise HTTPException(out["status"], out["detail"])
            return out["reply"]
        said = f"{user} as {body.get('view')}: {body.get('unit')} {body.get('mode') or next((k for k in ('stance', 'profile', 'cold', 'active', 'free', 'halt') if k in body), 'move')} (order {oid})"
        try:
            how, reply = await gate.give(user, oid, body, send)
        except Busy as e:
            log.warning("order refused, too many: %s", said)
            raise HTTPException(429, str(e))
        except HTTPException as e:
            log.info("order refused (%s %s): %s", e.status_code, e.detail, said)
            raise
        log.info("order %s: %s", "given" if how == "given" else "seen again, not given again", said)
        return reply

    @app.websocket("/ws")
    async def ws(sock: WebSocket):
        user = user_of(sock)
        if auth and user is None:
            await sock.close(code=4401)
            return
        await sock.accept()
        conn = next(_conn_n)
        log.info("picture socket open: %s from %s (#%d)", user, where(sock), conn)
        w = Watch(sock, user, conn)
        try:
            while True:
                req = await sock.receive_json()
                if auth and user_of(sock) != user:
                    await sock.close(code=4401)
                    return
                if req.get("level") and not asking:
                    w.req = {**req, "lead": 2 / hz, "step": 1 / hz}
                    watching[conn] = w
                    await send_picture(w)
                else:
                    watching.pop(conn, None)
                    w.req = None
                    text = await sim.call("frame", (bound(req, user), conn))
                    async with w.sending:
                        await (sock.send_bytes(text) if isinstance(text, bytes) else sock.send_text(text))
        except WebSocketDisconnect:
            return
        finally:
            watching.pop(conn, None)
            log.info("picture socket closed: %s (#%d)", user, conn)
            try:
                await sim.call("close", conn)
            except Exception:
                pass

    # ---- pictures pushed: every map watching a running level, PICTURE_HZ a second ------------------
    hz = config["server"]["picture_hz"]
    asking = config["server"].get("pictures") == "ask"

    class Watch:
        def __init__(self, sock, user, conn):
            self.sock, self.user, self.conn, self.req, self.busy, self.sending = sock, user, conn, None, False, asyncio.Lock()

    async def send_picture(w: "Watch") -> None:
        req = w.req
        if req is None or w.busy:
            return
        w.busy = True
        try:
            if auth and user_of(w.sock) != w.user:
                watching.pop(w.conn, None)
                await w.sock.close(code=4401)
                return
            if auth and granted(w.user) is None:
                text = json.dumps({"error": "you are in no lobby playing it", "stopped": req["level"], "system": req.get("system")})
            else:
                text = await sim.call("frame", (bound(req, w.user), w.conn))
            if w.req is not req:
                return
            if isinstance(text, str) and text.startswith('{"error"'):
                watching.pop(w.conn, None)
            async with w.sending:
                if w.req is not req:
                    return
                await (w.sock.send_bytes(text) if isinstance(text, bytes) else w.sock.send_text(text))
            pushed[0] += 1
        except (WebSocketDisconnect, RuntimeError):
            watching.pop(w.conn, None)
        except Exception as e:
            log.warning("picture push failed for %s (#%d): %s", w.user, w.conn, e)
            watching.pop(w.conn, None)
        finally:
            w.busy = False

    async def pump() -> None:
        while True:
            await asyncio.sleep(1 / hz)
            for w in list(watching.values()):
                if not w.busy:
                    asyncio.create_task(send_picture(w))
            now = time.monotonic()
            if now - pushed[1] >= 5:
                pushed[:] = [0, now, pushed[0] / (now - pushed[1])]

    @app.get("/api/health")
    async def health():
        t0 = time.monotonic()
        try:
            clocks = await asyncio.wait_for(sim.call("levels", None), 2.0)
            answered = round(1e3 * (time.monotonic() - t0), 1)
        except Exception as e:
            clocks, answered = None, f"no answer: {type(e).__name__}"
        alive = getattr(getattr(sim, "proc", None), "is_alive", lambda: True)()
        ok = clocks is not None and alive
        body = {"ok": ok, "uptime_s": round(time.monotonic() - started),
                "sim": {"answers_ms": answered, "process_alive": alive, "compiled": kernels.HAVE_NUMBA},
                "levels_running": clocks or {}, "lobbies": len(lobbies.all),
                "users_online": sorted(set(hub.values())), "sockets": {"lobby": len(hub), "watching_a_level": len(watching)},
                "pictures_a_second": round(pushed[2], 1), "orders": dict(gate.counts), "auth": auth}
        return JSONResponse(body, status_code=200 if ok else 503)

    dist = ROOT / "web" / "dist"
    if dist.exists():
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")
        if (dist / "bodies").exists():
            app.mount("/bodies", StaticFiles(directory=dist / "bodies"), name="bodies")

        @app.get("/")
        def index():
            return FileResponse(dist / "index.html")

        @app.get("/{name}")
        def top_file(name: str):
            f = dist / name
            if f.is_file():
                return FileResponse(f)
            raise HTTPException(404)

    return app
