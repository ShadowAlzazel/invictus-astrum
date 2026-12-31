"""The server's loaded data (World) and pure map/unit serializers. No web framework imports."""
from __future__ import annotations

import math
import os
import re
import secrets
import tempfile
import threading
import time
import tomllib
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from . import constants as k
from . import display, formations, picture, profiles, workshop
from .bullseye import Bullseye, BullseyeError, from_dict, resolve, resolve_many
from .config import ConfigError, load_style
from .detect import suite, unsimulated
from .entity import ShipSpec, SpecError
from .ephemeris import Ephemeris, Tabled
from .factions import Factions, load_factions
from .fleets import load_fleets
from .level import Level, load_levels
from .loader import VETERANCY, Player, contact_positions, load_players, load_scenarios, load_systems
from .profiles import Profile
from .relay import chain
from .shipai import Minerva, load_minerva
from .ships import ShipRegistry
from .sim import Fleet, Order
from .timescale import iso, utc_to_tdb
from .zones import all_zones, classify

KM = 1e-3


class SystemNotFound(KeyError):
    """Asked for a stellar system id not in World."""

    def __str__(self) -> str:
        return str(self.args[0]) if self.args else "no such system"


class World:
    """Everything loaded from disk, reloaded when files change."""

    def __init__(self, config: dict):
        self.config = config
        self.lock = threading.Lock()
        self._fleet_lock = threading.Lock()
        self.version = 0
        self.errors: dict[str, str] = {}
        self.systems, self.ephemerides, self.players, self.scenarios = {}, {}, {}, {}
        self.drafts: dict[str, tuple] = {}       # workshop previews: "draft" -> (system, ephemeris)
        self.ships: ShipRegistry | None = None
        self.on_fleet: list = []                         # each called (scenario, fleet) when a fleet is built: the ship AI's
        self.display_rules: dict = {}
        self.settings: dict = {}
        self.trees: dict[str, dict] = {}         # scenario id -> formation tree
        self.fleets: dict[str, Fleet] = {}       # scenario id -> its ships, flown; rebuilt on reload, unless a level holds it
        self.fleet_files: dict = {}              # fleet id -> its file (astrum/fleets.py), as loaded
        self.held: dict[str, dict] = {}          # level id -> the copy of its scenarios it plays (hold)
        self._loaded: dict = {}                  # scenario id -> as loaded from disk
        self.levels: dict[str, Level] = {}       # the games (astrum/level.py): each a clock's systems and scenarios
        self.made: dict[str, dict[str, Bullseye]] = {}     # player -> bullseyes commanders made on the map
        self.retired: dict[str, dict[str, Bullseye]] = {}  # ... and deleted: still flown to, never listed
        self.profiles: dict[str, Profile] = {}              # the shared combat profiles (data/profiles.toml), by id
        self.minerva: Minerva | None = None                 # the ship AI's MINERVA: its ReadyStances, its figures (data/minerva.toml)
        self.formations: formations.Presets | None = None   # the shapes a formation takes on a move (data/formations.toml)
        self.profiles_made: dict[str, dict[str, Profile]] = {}  # player -> combat profiles made on the map
        self.tables: dict[str, Tabled] = {}      # system id -> its body table, filled up front (see _prefill)
        self.style = {}
        self._stamp = None
        self._specs: dict[str, ShipSpec | None] = {}
        self._checked = 0.0
        self.salt = secrets.token_bytes(16)      # what a side's track ids are made from: never the same twice
        self.reload()

    def _files(self) -> list[Path]:
        p = self.config["paths"]
        files = [f for k_ in ("systems", "scenarios", "fleets", "levels") for f in Path(p[k_]).glob("*.toml")]
        files += list(Path(p["ships"]).glob("*.toml")) + list((Path(p["ships"]) / "classes").glob("*.toml"))
        return files + [Path(p["players"]), Path(p["players"]).parent / "factions.toml",
                        Path(p["players"]).parent / "profiles.toml", Path(p["players"]).parent / "minerva.toml", Path(p["style"]),
                        Path(p["display"]), Path(p["settings"])]

    def _mtimes(self):
        return tuple(sorted((str(f), f.stat().st_mtime) for f in self._files() if f.exists()))

    def reload(self) -> None:
        p = self.config["paths"]
        errors = {}
        systems, sys_err = load_systems(p["systems"])
        errors.update({f"systems/{k_}": v for k_, v in sys_err.items()})
        fleet_files, fl_err = load_fleets(p["fleets"])
        errors.update({f"fleets/{k_}": v for k_, v in fl_err.items()})
        scenarios, sc_err = load_scenarios(p["scenarios"], fleet_files)
        errors.update({f"scenarios/{k_}": v for k_, v in sc_err.items()})
        players = self.players
        try:
            players = load_players(p["players"])
        except (BullseyeError, KeyError, ValueError) as e:
            errors["players.toml"] = str(e)
        factions = getattr(self, "factions", Factions())
        try:
            factions = load_factions(Path(p["players"]).parent / "factions.toml")
        except (ValueError, tomllib.TOMLDecodeError) as e:
            errors["factions.toml"] = str(e)
        shared = self.profiles
        try:
            shared = profiles.load_shared(Path(p["players"]).parent / "profiles.toml")
        except (OSError, ValueError, tomllib.TOMLDecodeError) as e:
            errors["profiles.toml"] = str(e)
        minerva = self.minerva
        try:
            minerva = load_minerva(Path(p["players"]).parent / "minerva.toml")
        except (OSError, ValueError, tomllib.TOMLDecodeError) as e:
            errors["minerva.toml"] = str(e)
        presets = self.formations
        try:
            presets = formations.load(Path(p["players"]).parent / "formations.toml")
        except (OSError, ValueError, tomllib.TOMLDecodeError) as e:
            errors["formations.toml"] = str(e)
        style = self.style
        try:
            style = load_style(p["style"])
        except (ConfigError, ValueError) as e:
            errors["style.toml"] = str(e)
        ships = self.ships
        try:
            ships = ShipRegistry.load(p["ships"])
            for f in ships.findings:
                if f.level == "error":
                    errors[f"ships/{f.where}"] = f.message
        except (OSError, tomllib.TOMLDecodeError, KeyError) as e:
            errors["ships"] = str(e)
        rules, settings = self.display_rules, self.settings
        try:
            rules = display.load_rules(p["display"])
            settings, problems = display.load_settings(rules, p["settings"])
            for i, msg in enumerate(problems):
                errors[f"settings.toml #{i + 1}"] = msg
        except (ConfigError, tomllib.TOMLDecodeError) as e:
            errors["display.toml"] = str(e)
        made, problem = self._read_made()
        if problem:
            errors["bullseyes.toml"] = problem
        try:
            made_profiles = profiles.load_made(p["profiles"])
        except (OSError, tomllib.TOMLDecodeError) as e:
            made_profiles, errors[Path(p["profiles"]).name] = self.profiles_made, str(e)
        trees = {}
        for fid, fac in factions.items():
            for cid in fac.knows or ():
                if ships and cid not in ships.classes:
                    errors[f"factions.toml/{fid}"] = f"knows {cid!r}: no such ship class"
        for sc_ in scenarios.values():
            for fid in sc_.factions:
                if fid not in factions:
                    errors[f"scenarios/{sc_.id}"] = f"unknown faction {fid!r} in its factions; factions are in data/factions.toml"
        for sc_ in scenarios.values():
            own = {"system"} | {b.id for b in players.get(sc_.player, None).bullseyes.values()
                                if b.system == sc_.system} if sc_.player in players else {"system"}
            for c in sc_.contacts.values():
                if c.role and c.role not in (style or {}).get("formation_role", {}):
                    errors[f"scenarios/{sc_.id}/{c.id}"] = f"unknown role {c.role!r}; roles are in style.toml [formation_role]"
                if c.own_faction and c.faction not in factions:
                    errors[f"scenarios/{sc_.id}/{c.id}"] = f"unknown faction {c.faction!r}; factions are in data/factions.toml"
                elif c.own_faction and sc_.factions and factions.owner(c.faction) not in sc_.factions and c.faction not in sc_.factions:
                    errors[f"scenarios/{sc_.id}/{c.id}"] = f"faction {c.faction!r} is not among the scenario's factions {list(sc_.factions)}"
                if c.profile and c.profile not in shared:
                    errors[f"scenarios/{sc_.id}/{c.id}"] = f"profile {c.profile!r} is not one of data/profiles.toml's"
                if c.ship_class and ships and c.ship_class not in ships.classes:
                    errors[f"scenarios/{sc_.id}/{c.id}"] = f"unknown ship class {c.ship_class!r}"
                b = c.position.get("bullseye", "system") if "aer" in c.position else None
                if b and b not in own:
                    errors[f"scenarios/{sc_.id}/{c.id}"] = f"bullseye {b!r} is not one of player {sc_.player!r}'s in {sc_.system}"
                if c.load and ships and c.ship_class in ships.classes:
                    try:
                        loads = ShipSpec.from_class(ships.classes[c.ship_class]).hull_kg
                        if c.load not in loads:
                            errors[f"scenarios/{sc_.id}/{c.id}"] = f"load {c.load!r} is not one of {sorted(loads)}"
                    except SpecError as e:
                        errors[f"scenarios/{sc_.id}/{c.id}"] = str(e)
            for i, o in enumerate(sc_.orders):
                b = (o.get("burn") or {}).get("bullseye", "system")
                if "burn" in o and b not in own:
                    errors[f"scenarios/{sc_.id}/order {i + 1}"] = f"bullseye {b!r} is not one of player {sc_.player!r}'s"
            for fid in sc_.factions:
                if fid in factions and fid not in players and not any(pl.faction == fid for pl in players.values()):
                    players[fid] = Player(fid, factions[fid].name, {}, fid)
            trees[sc_.id], problems = display.tree([c.__dict__ for c in sc_.contacts.values()], list(style.get("echelon", {})))
            for msg in problems:
                errors[f"scenarios/{sc_.id}/{msg.split(':')[0]}"] = msg.split(": ", 1)[1]
        for pl in players.values():
            for b in pl.bullseyes.values():
                if b.system not in systems:
                    errors[f"players.toml/{pl.id}/{b.id}"] = f"unknown system {b.system!r}"
                    continue
                s = systems[b.system]
                try:
                    resolve(s, b, Ephemeris(s, numerical=False).positions(s.default_epoch), pl.bullseyes)
                except BullseyeError as e:
                    errors[f"players.toml/{pl.id}/{b.id}"] = str(e)
        levels, lv_err = load_levels(p["levels"], {**self.systems, **systems} if sys_err else systems,
                                     {**self.scenarios, **scenarios} if sc_err else scenarios)
        errors.update({f"levels/{k_}": v for k_, v in lv_err.items()})
        with self.lock:
            # a file that fails keeps its last good system on the map; without failures the
            # folder is the truth, so a deleted file's system goes
            if not sys_err:
                self.systems, self.ephemerides = {}, {}
            for sid, s in systems.items():
                self.systems[sid] = s
                self.ephemerides[sid] = Ephemeris(s)
                self.tables[sid] = Tabled(self.ephemerides[sid])
                if self.ephemerides[sid].numerical_error:
                    errors[f"systems/{sid} ephemeris"] = self.ephemerides[sid].numerical_error
            self.tables = {sid: tb for sid, tb in self.tables.items() if sid in self.systems}
            self._loaded = {**self._loaded, **scenarios} if sc_err else scenarios
            self.fleet_files = {**self.fleet_files, **fleet_files} if fl_err else fleet_files
            self.scenarios = self._playing()
            self.players, self.style, self.errors, self.ships = players, style, errors, ships
            self.factions = factions
            self.made, self.retired = made, {}
            self.profiles, self.profiles_made, self.minerva, self.formations = shared, made_profiles, minerva, presets
            self.display_rules, self.settings, self.trees = rules, settings, trees
            self.levels = levels
            self.fleets = {k_: f for k_, f in self.fleets.items() if any(k_ in h for h in self.held.values())}
            self._specs = {}
            self.version += 1
            self._stamp = self._mtimes()
        self._prefill()

    # ---- what a running level plays: a copy of its scenarios as they stood when it started --------
    def _playing(self) -> dict:
        return {**self._loaded, **{k_: v for h in self.held.values() for k_, v in h.items()}}

    def played(self, lid: str, do: str) -> None:
        """A level started (its scenarios, their fleets in them, copied as they stand, and kept with
        the fleets flown from them through every reload), restarted (copied afresh) or stopped
        (let go: the next start reads the files again)."""
        lv = self.levels.get(lid)
        with self.lock:
            if do in ("restart", "stop"):
                for k_ in self.held.pop(lid, {}):
                    self.fleets.pop(k_, None)
            if do in ("start", "restart") and lv is not None and lid not in self.held:
                self.held[lid] = {k_: self._loaded[k_] for k_ in lv.scenarios if k_ in self._loaded}
            self.scenarios = self._playing()

    def check(self) -> None:
        now = time.monotonic()
        if now - self._checked < self.config["live"]["check_seconds"]:
            return
        self._checked = now
        if self._mtimes() != self._stamp:
            self.reload()

    def _prefill(self) -> None:
        days = float(self.config["sim"]["table_days"])
        if days <= 0:
            return
        jobs = []
        for sid, tb in self.tables.items():
            starts = {self.start_time(self.systems[sid])} | {sc.epoch for sc in self.scenarios.values()
                                                             if sc.system == sid and sc.epoch is not None}
            jobs += [(tb, t0) for t0 in starts]

        def run():
            from . import kernels
            kernels.warm_up()
            for tb, t0 in jobs:
                tb.prefill(t0 - 3600.0, t0 + days * 86400.0)
        threading.Thread(target=run, name="table-prefill", daemon=True).start()

    def table(self, sid: str):
        """What the simulation and the map read bodies from."""
        return self.tables.get(sid) if sid not in self.drafts and sid in self.tables else self.get(sid)[1]

    # ---- lookups ----------------------------------------------------------------------------
    def get(self, sid: str):
        """(system, ephemeris) for a saved system or a workshop draft, or None."""
        if sid in self.drafts:
            return self.drafts[sid]
        if sid in self.systems:
            return self.systems[sid], self.ephemerides[sid]
        return None

    def system(self, sid: str):
        got = self.get(sid)
        if got is None:
            raise SystemNotFound(f"no system {sid!r}")
        return got

    # ---- bullseyes commanders make and delete on the map --------------------------------------------
    def _read_made(self) -> tuple[dict, str | None]:
        path, made = Path(self.config["paths"]["bullseyes"]), {}
        if not path.exists():
            return made, None
        try:
            with path.open("rb") as f:
                for d in tomllib.load(f).get("bullseye", []):
                    d = dict(d)
                    player = d.pop("player")
                    b = from_dict(d, owner=player)
                    made.setdefault(player, {})[b.id] = b
        except (tomllib.TOMLDecodeError, BullseyeError, KeyError) as e:
            return made, str(e)
        return made, None

    def _save_made(self) -> None:
        doc = {"bullseye": [{"player": p, **b.spec()} for p, bulls in self.made.items() for b in bulls.values()]}
        text = ("# Bullseyes commanders made on the map. The map writes this file; delete a bullseye there.\n\n"
                + (workshop.dumps(doc) if doc["bullseye"] else ""))
        path = Path(self.config["paths"]["bullseyes"])
        fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(tmp, path)

    def make_bullseye(self, player: str, d: dict, save: bool = True) -> Bullseye:
        """A commander's new bullseye."""
        if player not in self.players:
            raise BullseyeError(f"no player {player!r}")
        got = self.get(d.get("system") or "")
        if got is None:
            raise BullseyeError(f"no system {d.get('system')!r}")
        s, eph = got
        origin = dict(d.get("origin") or {"body": s.root})
        if "point_km" in origin:
            pos = eph.positions(float(origin.get("t", self.start_time(s))))
            p = np.asarray(origin["point_km"], dtype=float) / KM
            carry = origin.get("carry", "auto")
            if carry == "auto":
                where, zones = classify(s, pos, p), all_zones(s)
                carry = min(where["inside_hill"], key=lambda b: zones[b].hill, default=where["dominant"])
            if carry == "fixed":
                origin = {"xyz_km": (p * KM).tolist()}
            elif carry in pos:
                origin = {"body": carry, "offset_km": ((p - pos[carry]) * KM).tolist()}
            else:
                raise BullseyeError(f"no body {carry!r} in {s.name} to carry it")
        bid = d.get("id") or self._new_id(player, s.id, d.get("name") or "bullseye")
        b = from_dict({"id": bid, "name": (d.get("name") or bid).strip(), "system": s.id, "origin": origin,
                       "up": d.get("up", "system"), "ref": d.get("ref", "system"), "roll_deg": d.get("roll_deg", 0.0)},
                      owner=player)
        resolve(s, b, eph.positions(self.start_time(s)), {**self.bullseyes(s.id, player), b.id: b})
        with self.lock:
            self.made.setdefault(player, {})[b.id] = b
            self.retired.get(player, {}).pop(b.id, None)
        if save:
            self._save_made()
        return b

    def drop_bullseye(self, player: str, bid: str, save: bool = True) -> None:
        """Delete a commander's bullseye."""
        b = self.made.get(player, {}).get(bid)
        if b is None:
            raise BullseyeError("the star centre cannot be deleted" if bid == "system" else
                                f"{bid!r} is not a bullseye made on the map by {player!r}")
        with self.lock:
            del self.made[player][bid]
            self.retired.setdefault(player, {})[bid] = b
        if save:
            self._save_made()

    def _new_id(self, player: str, sid: str, name: str) -> str:
        base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "bullseye"
        taken = {"system", *self.players[player].bullseyes, *self.made.get(player, {}), *self.retired.get(player, {})}
        bid, n = base, 1
        while bid in taken:
            n += 1
            bid = f"{base}-{n}"
        return bid

    # ---- combat profiles commanders make and delete on the map --------------------------------------
    def profiles_of(self, player: str | None) -> dict[str, Profile]:
        """The profiles a player reads."""
        return {**self.profiles, **self.profiles_made.get(player or "", {})}

    def profile(self, player: str | None, pid: str | None) -> Profile:
        """A profile by id, the player's own first."""
        return self.profiles_of(player).get(pid or "") or self.profiles[profiles.ROOT]

    def engagement(self, prof: Profile):
        """The engagement a profile flies."""
        return prof.engagement or (self.profiles.get(prof.map) or self.profiles[profiles.ROOT]).engagement

    def make_profile(self, player: str, d: dict, save: bool = True) -> Profile:
        """A commander's new profile, or one of theirs changed (d: id to change one; name, targets,
        range, map: the shared profile whose engagement it flies)."""
        if player not in self.players:
            raise ValueError(f"no player {player!r}")
        problems = profiles.check({k_: v for k_, v in d.items() if k_ != "player"})
        if problems:
            raise ValueError("; ".join(problems))
        pid, own = d.get("id"), self.profiles_made.get(player, {})
        if d.get("map") and d["map"] not in self.profiles:
            raise ValueError(f"map: no shared profile {d['map']!r} to fly the engagement of")
        if pid in self.profiles:
            raise ValueError(f"{pid!r} is shared, and not changed on the map: make a profile of your own")
        if not pid:
            base = re.sub(r"[^a-z0-9]+", "-", d["name"].lower()).strip("-") or "profile"
            pid, n = base, 1
            while pid in own or pid in self.profiles:
                n += 1
                pid = f"{base}-{n}"
        elif pid not in own:
            raise ValueError(f"{pid!r} is not a profile of {player!r}'s")
        pr = profiles.make({**d, "id": pid}, player)
        self.keep_profile(pr, save)
        return pr

    def keep_profile(self, pr: Profile, save: bool = True) -> None:
        """A commander's profile kept (the simulation's side is handed those the web side made)."""
        with self.lock:
            self.profiles_made = {**self.profiles_made, pr.player: {**self.profiles_made.get(pr.player, {}), pr.id: pr}}
        if save:
            profiles.save_made(self.config["paths"]["profiles"], self.profiles_made)

    def drop_profile(self, player: str, pid: str, save: bool = True) -> None:
        """Delete a commander's profile."""
        own = self.profiles_made.get(player, {})
        if pid not in own:
            raise ValueError(f"{pid!r} is shared, and stays" if pid in self.profiles else f"{pid!r} is not a profile of {player!r}'s")
        with self.lock:
            self.profiles_made = {**self.profiles_made, player: {k_: v for k_, v in own.items() if k_ != pid}}
        if save:
            profiles.save_made(self.config["paths"]["profiles"], self.profiles_made)

    def home(self, sc) -> str | None:
        """The scenario's own side: its player's faction."""
        p = self.players.get(sc.player)
        return p.faction if p else None

    def side(self, sc, view: str | None, player: str | None = None) -> str:
        """Whose picture: the view asked for (one of the scenario's factions, or MASTER), else the
        player's faction, else the scenario's own side."""
        if view == picture.MASTER or (view and (view in sc.factions or view in self.factions)):
            return view
        p = self.players.get(player or sc.player)
        return (p.faction if p else None) or self.home(sc) or ""

    def side_player(self, sc, view: str) -> str:
        """The player a side reads its bullseyes as."""
        return next((p.id for p in self.players.values() if p.faction == view), sc.player)

    def bullseyes(self, sid: str, player: str | None, listed: bool = False) -> dict[str, Bullseye]:
        """A player's bullseyes in a system."""
        s = self.get(sid)[0]
        if sid in self.drafts:
            return {"system": Bullseye.default(s)}
        out = {"system": Bullseye.default(s)}
        if player and player in self.players:
            mine = [*self.players[player].bullseyes.values(), *self.made.get(player, {}).values()]
            if not listed:
                mine += self.retired.get(player, {}).values()
            out.update({b.id: b for b in mine if b.system == sid})
        return out

    def resolved(self, sid: str, player: str | None, positions: dict, only: str | None = None) -> dict:
        s = self.get(sid)[0]
        bulls = self.bullseyes(sid, player)
        out = {}
        if only is not None:
            bulls_one = {only: bulls[only]} if only in bulls else {}
            for bid, b in bulls_one.items():
                try:
                    out[bid] = resolve(s, b, positions, bulls)
                except BullseyeError:
                    pass
            return out
        for bid, b in bulls.items():
            try:
                out[bid] = resolve(s, b, positions, bulls)
            except BullseyeError:
                pass
        return out

    def resolved_many(self, sid: str, player: str | None, bid: str, ts) -> tuple | None:
        """One of a player's bullseyes at many moments at once, off the system's table."""
        bulls = self.bullseyes(sid, player)
        tb = self.table(sid)
        if bid not in bulls or not hasattr(tb, "positions_many"):
            return None
        try:
            return resolve_many(self.get(sid)[0], bulls[bid], tb.ids, tb.positions_many(ts), bulls)
        except BullseyeError:
            return None

    def spec(self, class_id: str) -> ShipSpec | None:
        """What the simulation reads from a class, once per load of the data."""
        if class_id not in self._specs:
            sc = self.ships.classes.get(class_id) if self.ships else None
            try:
                spec = ShipSpec.from_class(sc) if sc else None
            except SpecError:
                spec = None
            with self.lock:
                self._specs.setdefault(class_id, spec)
        return self._specs[class_id]

    def fleet(self, sc) -> Fleet | None:
        """A scenario's ships, built the first time they are asked for and kept until the data reloads."""
        got_f = self.fleets.get(sc.id)
        if got_f is not None:
            return got_f
        with self._fleet_lock:
            got_f = self.fleets.get(sc.id)
            if got_f is not None:
                return got_f
            got = self.get(sc.system)
            if got is None or self.ships is None:
                return None
            s, _ = got
            eph = self.table(sc.system)

            def place(t):
                pos = eph.positions(t)
                bulls = self.resolved(sc.system, sc.player, pos)
                return pos, contact_positions(sc, bulls, pos), bulls

            lv = self.level_of(sc.id)
            t0 = self.level_start(lv) if lv else sc.epoch if sc.epoch is not None else self.start_time(s)
            orders = [Order(o["unit"], t0 + float(o["at_s"]), "burn" if "burn" in o else "coast", o.get("burn") or {})
                      for o in sc.orders]
            orders += [Order(c.id, t0, "free", source="scenario") for c in sc.contacts.values()
                       if c.mode == "orbit" and c.ship_class]
            f = Fleet(sc, s, eph, self.ships, place, t0, orders,
                      bullseyes=lambda player, pos, only=None: self.resolved(sc.system, player, pos, only),
                      bullseyes_many=lambda player, bid, ts: self.resolved_many(sc.system, player, bid, ts))
            for fid in sc.factions:
                f.sweeper.watch(fid, picture.own_rows(f, self.factions, fid))
            for hook in self.on_fleet:
                hook(sc, f)
            self.fleets[sc.id] = f
            return f

    def level_of(self, scenario: str) -> Level | None:
        """The level a scenario is played in (one at most)."""
        return next((lv for lv in self.levels.values() if scenario in lv.scenarios), None)

    def level_start(self, lv: Level) -> float:
        """When a level's clock starts."""
        if lv.start_utc:
            return utc_to_tdb(lv.start_utc)
        sc = next((self.scenarios[s] for s in lv.scenarios if s in self.scenarios), None)
        if sc is not None and sc.epoch is not None:
            return sc.epoch
        return self.start_time(self.systems[lv.systems[0].id])

    def start_time(self, s) -> float:
        start = self.config["sim"]["start"]
        if start == "system":
            return s.default_epoch
        if start == "now":
            return utc_to_tdb(datetime.now(timezone.utc))
        return utc_to_tdb(start)


def body_dict(s, b, zones) -> dict:
    o = b.orbit
    z = zones[b.id]
    # a binary component's well is the binary's: the Moon pulls with the Earth, not against it
    well = zones[b.parent] if b.parent and z.hill is None and s[b.parent].components else z
    return {
        "id": b.id, "name": b.name, "kind": b.kind, "parent": b.parent, "components": b.components,
        "gm_km3s2": b.gm * 1e-9, "mass_kg": b.gm / k.G if b.gm else 0.0,
        "radius_km": b.radius * KM, "radius_eq_km": b.radius_eq * KM, "j2": b.j2,
        "pole_radec_deg": [math.degrees(x) for x in b.pole] if b.pole else None,
        "rotation_period_h": (2 * math.pi / b.w_rate / 3600) if b.w_rate else None,
        "luminosity_lsun": b.luminosity / k.L_SUN if b.luminosity else None, "teff_k": b.teff or None,
        "inhabited": b.inhabited, "mass_is_minimum": b.mass_is_minimum, "phase": b.phase,
        "magnetic": None if not b.magnetic else {
            "b_eq_nt": b.magnetic.b_eq * 1e9, "tilt_deg": math.degrees(b.magnetic.tilt), "note": b.magnetic.note},
        "orbit": None if not o else {
            "a_km": o.a * KM, "e": o.e, "i_deg": math.degrees(o.i), "period_d": o.period / k.DAY,
            "periapsis_km": o.periapsis * KM, "apoapsis_km": o.apoapsis * KM},
        "zones": {
            "hill_km": well.hill and well.hill * KM, "soi_km": well.soi and well.soi * KM,
            "well_of": b.parent if well is not z else b.id, "roche_km": z.roche and z.roche * KM,
            "orbis_km": z.orbis and z.orbis * KM, "escape_surface_kms": z.escape_surface and z.escape_surface * KM,
            "hz_km": [x * KM for x in z.hz] if z.hz else None, "snow_line_km": z.snow_line and z.snow_line * KM},
        "display": b.display.__dict__, "sources": b.sources, "notes": b.notes,
    }


def formation_role(style: dict | None, callsign: str) -> str:
    """The role a callsign's words give."""
    roles = (style or {}).get("formation_role", {})
    by_phrase = {tuple(w.lower().split()): r for r, spec in roles.items() for w in spec.get("words", [])}
    words = callsign.lower().split()
    for i in range(len(words)):
        for n in sorted({len(p) for p in by_phrase}, reverse=True):
            if tuple(words[i:i + n]) in by_phrase:
                return by_phrase[tuple(words[i:i + n])]
    return ""


def contact_dict(world: World, c, tree: dict | None = None) -> dict:
    """A unit for the map; its type label comes from its ship class when it names one, and its place
    in the formation tree comes with it (parent, children, ancestors, depth)."""
    d = dict(c.__dict__)
    d.update((tree or {}).get(c.id, {}))
    d["has_position"] = bool(c.position)
    fac = world.factions.get(c.faction or "")
    d["faction"] = world.factions.for_map(c.faction)
    # a ship's name reads with her faction's prefix: AVC Antwerp
    d["name"] = f"{fac.prefix} {c.callsign}" if fac and fac.prefix and c.echelon == "ship" else c.callsign
    if c.echelon != "ship":
        d["role"] = c.role or formation_role(world.style, c.callsign)
    sc = world.ships.classes.get(c.ship_class) if world.ships and c.ship_class else None
    if sc:
        d["class_name"] = sc.name
        if not c.unit_type:
            d["unit_type"] = sc.doc.get("class", {}).get("symbol", "")
    return d


def chain_of(world: World, sc, view: str) -> dict:
    """The view's chain of command as the scenario fixes it (relay.chain)."""
    vigils = set((world.ships.rules.relay or {}).get("vigils", ("salticidae",))) if world.ships else set()
    ships = [cid for cid, c in sc.contacts.items() if c.ship_class]
    views = {world.factions.owner(sc.contacts[s].faction) for s in ships} if view == picture.MASTER else {view}
    out = {"leader": {}, "flagship": set(), "hop": {}}
    for v in views:
        mine = world.factions.mine(v)
        own = [s for s in ships if sc.contacts[s].faction in mine]
        got = chain(sc.contacts, own, {s for s in own if sc.contacts[s].ship_class in vigils})
        out["leader"].update(got["leader"])
        out["flagship"].add(got["flagship"])
        out["hop"].update({s: p[1] for s, p in got["paths"].items()})
    return out


def side_contacts(world: World, sc, view: str) -> list[dict]:
    """The scenario's units in the view's own table (picture.known_units), for the map."""
    home, tree = world.home(sc), world.trees.get(sc.id)
    keep = picture.known_units(sc, world.factions, view, home)
    ch = chain_of(world, sc, view)
    leads: dict[str, list] = {}
    for f, sid in ch["leader"].items():
        leads.setdefault(sid, []).append(f)
    out = []
    for cid in (x for x in sc.contacts if x in keep):
        d = contact_dict(world, sc.contacts[cid], tree)
        if cid in ch["leader"]:
            d["leader"] = ch["leader"][cid]
        if cid in leads or cid in ch["flagship"]:
            d["leads"] = [f for f in leads.get(cid, []) if f in keep]
            d["flagship"] = cid in ch["flagship"]
        if cid in ch["hop"]:
            d["hop"] = ch["hop"][cid]
        if view not in (home, picture.MASTER) and sc.contacts[cid].faction in world.factions.mine(view):
            d["affiliation"] = "friend"
        if view != picture.MASTER:
            d["children"] = [x for x in d.get("children", []) if x in keep]
            d["ancestors"] = [x for x in d.get("ancestors", []) if x in keep]
            if d.get("parent") not in keep:
                d["parent"] = None
        out.append(d)
    return out


def sensing(world: World, cid: str) -> dict:
    """A class's sensors as the simulation fits and sweeps them (astrum/detect.py), what she gives
    off to others' (her rads; astrum/signature.py), and the rules a track is made out by."""
    reg = world.ships
    rules, sig = reg.rules, reg.rules.signature or {}
    spec = world.spec(cid)
    sd = spec.as_dict() if spec else {}
    quiet = sd.get("quiet_mw") or 0.0
    return {"suite": suite(reg, reg.classes[cid]), "unsimulated": unsimulated(reg, reg.classes[cid]),
            "rules": rules.detection, "relay": {**rules.relay, "vigil": cid in rules.relay.get("vigils", ())},
            "gives_off": {"warm_mw": quiet, "store_emptying_mw": quiet * (1 + float(sig.get("recover", 4))),
                          "cold_mw": quiet * float(sig.get("cold_share", 0.01)) if sd.get("cold_h") else None,
                          "cold_h": sd.get("cold_h") or None} if spec else None}


def fleet_dict(world: World, fl, units: bool = False) -> dict:
    """A fleet as the Fleets screen shows it."""
    ships = [c for c in fl.units if c.get("class")]
    by = {}
    for c in ships:
        by[c["class"]] = by.get(c["class"], 0) + 1
    fac = world.factions.get(fl.faction)
    out = {"id": fl.id, "name": fl.name, "faction": fl.faction, "faction_name": fac.name if fac else fl.faction,
           "notes": fl.notes, "ships": len(ships), "formations": len(fl.units) - len(ships),
           "by_class": dict(sorted(by.items(), key=lambda kv: -kv[1])),
           "scenarios": [{"id": s.id, "placed": len(ships) - len(s.undeployed.get(fl.id, ()))}
                         for s in world._loaded.values() if fl.id in s.fleets]}
    if units:
        classes, by_id = world.ships.classes, {c["id"]: c for c in fl.units}

        def above(c, key):
            while c is not None and c.get(key) is None:
                c = by_id.get(c.get("formation"))
            return c.get(key) if c else None
        kids: dict = {}
        for c in fl.units:
            kids.setdefault(c.get("formation"), []).append(c)

        def first_ship(c):
            for k_ in kids.get(c["id"], []):
                got = k_["id"] if k_.get("class") else first_ship(k_)
                if got:
                    return got
            return None
        lead = {c["id"]: c.get("flag") or first_ship(c) for c in fl.units if not c.get("class")}
        flagship = next((lead[c["id"]] for c in fl.units if not c.get("formation") and not c.get("class")), None)
        out["units"] = [{"id": c["id"], "callsign": c.get("callsign", c["id"]), "echelon": c.get("echelon", "ship"),
                         "veterancy": c.get("veterancy", ""), "handed": above(by_id.get(c.get("formation")), "veterancy") or "rated",
                         "flag": c.get("flag", ""), "first": "" if c.get("class") else first_ship(c) or "",
                         "leads": [f for f, s in lead.items() if s == c["id"]], "flagship": c["id"] == flagship,
                         "formation": c.get("formation"), "class": c.get("class", ""), "hull_number": str(c.get("hull_number", "")),
                         "class_name": classes[c["class"]].name if c.get("class") in classes else "",
                         "affiliation": above(c, "affiliation") or "unknown", "status": c.get("status", []),
                         "role": "" if c.get("class") else c.get("role") or formation_role(world.style, c.get("callsign", "")),
                         "unit_type": c.get("unit_type") or (classes[c["class"]].doc.get("class", {}).get("symbol", "")
                                                             if c.get("class") in classes else "")} for c in fl.units]
        out["classes"] = sorted(({"id": k_, "name": v.name} for k_, v in classes.items() if v.drive), key=lambda x: x["name"])
        crew = world.ships.rules.crew
        out["tiers"] = [{"id": t, "name": (crew.get(t) or {}).get("label", t)} for t in VETERANCY]
    return out


def level_dict(world: World, s) -> dict:
    """A system as the level selector shows it."""
    kinds: dict[str, int] = {}
    for b in s:
        kinds[b.kind] = kinds.get(b.kind, 0) + 1
    src = Path(s.source) if s.source else None
    return {
        "id": s.id, "name": s.name, "frame": s.frame.description, "tied": s.frame.to_icrs is not None,
        "start": world.start_time(s), "start_utc": iso(world.start_time(s)),
        "distance_pc": s.frame.distance / k.PC if s.frame.distance else None,
        "stars": [b.name for b in s.stars()], "counts": kinds,
        "warnings": sum(f.level == "warning" for f in s.findings),
        "file": src.name if src else None,
        "workshop_made": bool(src and src.exists() and src.read_text(encoding="utf-8").startswith(workshop.WORKSHOP_MARK)),
        "numerical": bool(s.ephemeris), "notes": s.notes, "sources": s.sources,
    }


def level_dict_of(world: World, lv: Level, clock: dict | None) -> dict:
    """A level as the landing page shows it."""
    return {"id": lv.id, "name": lv.name, "notes": lv.notes, "warp": lv.warp, "own": lv.source is None,
            "start": (t0 := world.level_start(lv)), "start_utc": iso(t0), "clock": clock,
            "systems": [{"id": x.id, "name": world.systems[x.id].name if x.id in world.systems else x.id, "scenario": x.scenario,
                         "scenario_name": world.scenarios[x.scenario].name if x.scenario in world.scenarios else None}
                        for x in lv.systems]}
