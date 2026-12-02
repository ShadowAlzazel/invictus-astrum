"""The picture processor: each side's picture of a scenario, for whoever reads one.

The simulation flies the fleet and takes orders; what each side may know of it is made here, once
per moment, by the same functions the map's pictures are (astrum/picture.py: what its sensors saw,
as reported to its flagship). The ship AI is handed its sides' pictures (side_picture) at the
flight's front edge (astrum/ai.py), as a browser is handed its side's; a reader reads only what is
in the picture and answers with orders, through the order book like anyone else.

Subscribers may also be handed every side at the map's clock (publish): pictured when its clock
has moved PICTURE_STEP_S of game time since the last, at most every PICTURE_WALL_S of wall time,
nor more than PICTURE_SHARE of the time, and again soon after orders are given (poke). Every side
is swept as the fleet flies (astrum/detect.py Sweeper): a picture only reads what it has made. Run
in a thread of its own beside the run-ahead (threaded), or stepped by hand (publish: tests and tools).
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from functools import cached_property

import numpy as np

from . import picture


@dataclass
class SidePicture:
    """One side's picture at t, by the fleet's rows: its own ships as they are; every other ship as
    it was seen (NaN: not shown); and what each of its own ships is doing."""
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
    wrecked: np.ndarray | None = None               # shown, and out of the fight: destroyed or disabled (known for it)

    def reckoned(self, j: int) -> np.ndarray:
        """Where she is now, as the side reckons it: where she was seen, on at her velocity then."""
        return self.now[j]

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
        """The side's picture at t, from the fleet's (pic: Fleet.picture at t, not changed). Without
        tracks, its own ships only, no sweep read: a side on return fire needs only who is engaging
        its ships, which they know by being fired on."""
        side = self.host._side(sc, fleet, view)
        n, own, V = len(fleet.c.row), side.own, fleet.versions
        said, on = Said(V, pic, own), {}
        for a in np.flatnonzero(~own[:n] & pic["goal"][:n]).tolist():       # who flies an engage on one of ours
            goal = (V.said[pic["mver"][a]] or {}).get("goal")
            j = fleet.c.row.get(goal["target"].get("unit")) if goal else None
            if goal and goal["target"].get("engage") and j is not None and own[j]:
                on.setdefault(j, []).append(a)
        pic = {k: (v.copy() if isinstance(v, np.ndarray) else v) for k, v in pic.items()}
        true_r = pic["r"][:n].copy()
        if tracks:
            with fleet.lock:
                seen = picture.view(fleet, pic, t, own, self.world.config["picture"], view, side.friendly, side.knows, keep=True)
            shown, ident, old, age = seen["shown"], seen["identified"], seen["old"], np.where(own, 0.0, seen["seen_s"])
        else:
            shown, ident, old, age = own.copy(), own.copy(), np.zeros(n, dtype=bool), np.where(own, 0.0, np.nan)
        hide = lambda x: np.where(shown.reshape(-1, *([1] * (x.ndim - 1))), x, np.nan)   # nothing of a ship not shown
        r = hide(pic["r"][:n])
        for attackers in on.values():                # a ship engaging one of ours shows where she is by it
            r[attackers] = true_r[attackers]
            age[attackers] = 0.0
            shown[attackers] = True
        wrecked = shown & fleet.combat.out_rows(fleet, n)
        return SidePicture(sc, fleet, side, t, r, hide(pic["v"][:n]), hide(pic["dir"][:n]), shown & (pic["thrust"][:n] > 0),
                           shown, ident, old, said, on, age, wrecked)
