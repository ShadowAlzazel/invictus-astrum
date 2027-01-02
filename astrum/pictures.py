"""The picture processor: each side's picture of a scenario, for whoever reads one."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from functools import cached_property
import math

import numpy as np

from . import known, picture


@dataclass
class SidePicture:
    """One side's picture at t, by the fleet's rows."""
    scenario: object
    fleet: object
    side: object                      # simhost.Side: its names, its own rows, whom it holds hostile
    t: float
    r: np.ndarray                     # where each is (as seen)
    v: np.ndarray
    dir: np.ndarray                   # where each hull points
    burning: np.ndarray
    shown: np.ndarray                 # in the picture at all (own: always)
    identified: np.ndarray            # known for who she is (own and friends: always)
    old: np.ndarray                   # an old track: where she was last seen, long ago
    said: Mapping = field(default_factory=dict)     # own row -> what she was given (Fleet versions': goal, with its g; place)
    fired_on: dict = field(default_factory=dict)    # own row -> the rows flying an engage order on her
    age: np.ndarray | None = None                   # how old what is shown of each is (s; own: 0)
    standing: np.ndarray | None = None              # what the side takes each for (known.py: 0 in the fight, SILENT, WRECK, DESTROYED; own: 0)
    _reck: dict = field(default_factory=dict, repr=False)

    @cached_property
    def silent(self) -> np.ndarray:
        """Taken for silenced, or out of the fight."""
        return self.standing >= known.SILENT

    @cached_property
    def wrecked(self) -> np.ndarray:
        """Taken for a wreck, or seen destroyed."""
        return self.standing >= known.WRECK

    @cached_property
    def yielded(self) -> np.ndarray:
        """Known to have surrendered."""
        out = np.zeros(len(self.standing), dtype=bool)
        out[[j for j in self.fleet.combat.systems.yielded if j < len(out)]] = True
        return out & self.wrecked

    @cached_property
    def destroyed(self) -> np.ndarray:
        """Her end seen."""
        return self.standing == known.DESTROYED

    @cached_property
    def _bodies(self) -> dict:
        return self.fleet._bodies(self.t)

    def reckoned(self, j: int) -> np.ndarray:
        """Where she is now, as the side reckons it (ballistic: r + v*dt + 0.5*g(r)*dt^2)."""
        got = self._reck.get(j)
        if got is not None:
            return got
        r0 = self.r[j]
        age = 0.0 if self.age is None or not math.isfinite(float(self.age[j])) else float(self.age[j])
        if age <= 0.0 or not np.isfinite(r0).all():
            out = r0
        else:
            v0 = self.v0[j]
            ox = float(r0[0]) + float(v0[0]) * age
            oy = float(r0[1]) + float(v0[1]) * age
            oz = float(r0[2]) + float(v0[2]) * age
            fl = self.fleet
            if fl is not None and getattr(fl, "_pulls", None):
                bodies = self._bodies
                gx = gy = gz = 0.0
                rx, ry, rz = float(r0[0]), float(r0[1]), float(r0[2])
                for b, gm in zip(fl._pulls, fl._gms):
                    bp = bodies[b.id]
                    dx, dy, dz = rx - float(bp[0]), ry - float(bp[1]), rz - float(bp[2])
                    r2 = dx * dx + dy * dy + dz * dz
                    if r2 > 0.0:
                        f = float(gm) / (r2 * math.sqrt(r2))
                        gx -= f * dx
                        gy -= f * dy
                        gz -= f * dz
                h = 0.5 * age * age
                ox += gx * h
                oy += gy * h
                oz += gz * h
            out = np.array([ox, oy, oz])
        self._reck[j] = out
        return out

    @cached_property
    def now(self) -> np.ndarray:
        """Every ship where the side reckons she is now (reckoned), at once."""
        age = np.zeros(len(self.r)) if self.age is None else np.where(np.isfinite(self.age), self.age, 0.0)
        return self.r + self.v0 * age[:, None]

    @cached_property
    def v0(self) -> np.ndarray:
        """Each ship's velocity as seen, nothing (zero) where none is."""
        return np.nan_to_num(self.v)

    @cached_property
    def dir0(self) -> np.ndarray:
        """Where each hull points as seen, nothing (zero) where it is not."""
        return np.nan_to_num(self.dir)


class Said(Mapping):
    """Each of the side's own rows -> what she was given (Fleet versions': goal, with its g; place),
    read when asked for."""

    def __init__(self, V, pic: dict, own: np.ndarray):
        self.V, self.pic, self.rows = V, pic, np.flatnonzero(own)
        self._own, self._got = own, {}

    def __getitem__(self, a: int) -> dict:
        if not (0 <= a < len(self._own) and self._own[a]):
            raise KeyError(a)
        if a not in self._got:
            got = self.V.said[self.pic["mver"][a]] or {}
            goal = got.get("goal")
            self._got[a] = {**got, "goal": {**goal, "g": float(self.pic["gg"][a])} if goal else None}
        return self._got[a]

    def __iter__(self):
        return iter(self.rows.tolist())

    def __len__(self) -> int:
        return len(self.rows)


class Pictures:
    def __init__(self, world, host):
        self.world, self.host = world, host

    def side_picture(self, sc, fleet, view: str, t: float, pic: dict, tracks: bool = True) -> SidePicture:
        """The side's picture at t, from the fleet's (pic: Fleet.picture at t, not changed)."""
        side = self.host._side(sc, fleet, view)
        n, own, V = len(fleet.c.row), side.own, fleet.versions
        said, on = Said(V, pic, own), {}
        for a in np.flatnonzero(~own[:n] & pic["goal"][:n]).tolist():
            goal = (V.said[pic["mver"][a]] or {}).get("goal")
            j = fleet.c.row.get(goal["target"].get("unit")) if goal else None
            if goal and goal["target"].get("engage") and j is not None and own[j]:
                on.setdefault(j, []).append(a)
        true_r, lag = pic["r"][:n], np.zeros(n)
        if tracks:
            sub = {k: pic[k][:n].copy() for k in ("r", "v", "dir", "thrust")}
            with fleet.lock:
                seen = picture.view(fleet, sub, t, own, self.world.config["picture"], view, side.friendly, side.knows, keep="ai")
            lag = known.lag_s(fleet, t, seen, relayed=False)
            shown, ident, old, age = seen["shown"], seen["identified"], seen["old"], np.where(own, 0.0, seen["seen_s"])
            pr, pv, pd, pt = sub["r"], sub["v"], sub["dir"], sub["thrust"]
        else:
            shown, ident, old, age = own.copy(), own.copy(), np.zeros(n, dtype=bool), np.where(own, 0.0, np.nan)
            pr, pv, pd, pt = true_r, pic["v"][:n], pic["dir"][:n], pic["thrust"][:n]
        r = np.where(shown[:, None], pr, np.nan)
        for attackers in on.values():
            r[attackers] = true_r[attackers]
            age[attackers] = 0.0
            shown[attackers] = True
        m3 = shown[:, None]
        standing = np.where(shown, known.known(fleet, view, own, t, lag, relayed=False), 0)
        return SidePicture(sc, fleet, side, t, r, np.where(m3, pv, np.nan), np.where(m3, pd, np.nan), shown & (pt > 0),
                           shown, ident, old, said, on, age, standing)
