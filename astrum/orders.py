"""The order book: every order given to a fleet, as rows."""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

GOTO, BURN, SETG, COAST, COLD, WARM, ACTIVE, PASSIVE, STANCE, QUEUE, FACE, FREE, REFUEL, FIRE, QUARTERS = range(15)
KIND = {"goto": GOTO, "burn": BURN, "setg": SETG, "coast": COAST, "cold": COLD, "warm": WARM,
        "active": ACTIVE, "passive": PASSIVE, "stance": STANCE, "queue": QUEUE, "face": FACE, "free": FREE,
        "refuel": REFUEL, "fire": FIRE, "quarters": QUARTERS}


@dataclass(frozen=True)
class Given:
    """An order as given, once for every ship it goes to."""
    oid: str                       # its id (one order to a formation: one id)
    by: str                        # the unit it was given to
    kind: int
    at: float
    target: dict = field(default_factory=dict)     # goto: {bullseye, player, aer: [deg, deg, m]} | {unit} | {body};
                                                   # stance: {stance, profile} (either, or both);
                                                   # queue: a go-to's target, and after: the order it follows;
                                                   # face: dir, where her hull is to point while she does not burn
                                                   # refuel: kg, the propellant taken on (up to her tanks)
                                                   # fire (a WeaponEngageOrder): weapon, dir, targets
                                                   # quarters: level, 1 general quarters, 2 attack, 3 watching
    label: str | None = None
    g: float = 0.0                 # goto: held; setg: the new g
    burn: dict = field(default_factory=dict)       # burn: g or throttle, bullseye, bearing, elevation, duration_s
    source: str = "scenario"       # or "map"; "ai" (astrum/ai.py); "auto": given by the fleet itself (a leg, a patrol's turn)
    retunes: str | None = None     # setg: the order it retunes (None: whichever she flies)


class _Sorted:
    """Event indices in time order (ties: as given), in a doubling buffer."""

    def __init__(self, cap: int = 64):
        self.n, self.cap, self.ver = 0, cap, 0
        self._ids = np.empty(cap, dtype=np.int64)
        self._at = np.empty(cap, dtype=float)
        self.ids = self._ids[:0]
        self.at = self._at[:0]

    def add(self, e: int, t: float, before: np.ndarray | None = None) -> None:
        n = self.n
        if n == self.cap:
            self.cap *= 2
            ids, at = np.empty(self.cap, dtype=np.int64), np.empty(self.cap, dtype=float)
            ids[:n], at[:n] = self._ids[:n], self._at[:n]
            self._ids, self._at = ids, at
        if n == 0 or t > self._at[n - 1] or (t == self._at[n - 1] and (before is None or not before[self._ids[n - 1]])):
            self._ids[n], self._at[n] = e, t
        else:
            k = int(np.searchsorted(self._at[:n], t, side="right"))
            if before is not None:
                lo = int(np.searchsorted(self._at[:n], t, side="left"))
                while k > lo and before[self._ids[k - 1]]:
                    k -= 1
            self._ids[k + 1 : n + 1] = self._ids[k:n]
            self._at[k + 1 : n + 1] = self._at[k:n]
            self._ids[k], self._at[k] = e, t
        self.n = n + 1
        self.ver += 1
        self.ids, self.at = self._ids[: self.n], self._at[: self.n]

    def before(self, t: float) -> int:
        return int(np.searchsorted(self.at, t - 1e-6, side="right"))

    def strike(self, events: np.ndarray) -> np.ndarray:
        if not self.n or not len(events):
            return np.zeros(0, dtype=np.int64)
        mask = np.isin(self.ids, events)
        where = np.flatnonzero(mask)
        if len(where):
            keep = ~mask
            m = int(keep.sum())
            self._ids[:m] = self.ids[keep]
            self._at[:m] = self.at[keep]
            self.n = m
            self.ver += 1
            self.ids, self.at = self._ids[:m], self._at[:m]
        return where


class OrderBook:
    COLS = {"at": ((), float, 0.0), "kind": ((), np.int8, GOTO), "ship": ((), np.int64, -1),
            "gid": ((), np.int64, -1), "slot": ((3,), float, 0.0),
            "struck": ((), np.bool_, False),          # withdrawn: out of the queue, kept for the record
            "auto": ((), np.bool_, False),            # given by the fleet itself: struck when it is set back before it
            "ai": ((), np.bool_, False)}              # given by the AI: struck when the map orders her before it

    def __init__(self):
        self.n, self.cap = 0, 64
        for name, (shape, dtype, fill) in self.COLS.items():
            setattr(self, name, np.full((self.cap, *shape), fill, dtype=dtype))
        self.given: list[Given] = []
        self._q = _Sorted(64)
        self._p = _Sorted(16)
        self._st = _Sorted(16)
        self._qtr = _Sorted(16)
        self._w = _Sorted(16)
        self.queue, self._qat = self._q.ids, self._q.at       # events in time order (ties: as given)
        self.pings, self._pat = self._p.ids, self._p.at       # the active and passive ones alone (who pings)
        self.stances = self._st.ids                           # the stance/profile orders alone

    def add(self, g: Given, ship: int, slot=(0.0, 0.0, 0.0), gid: int | None = None) -> int:
        """An event: g given to the ship at row `ship` (gid: g's row, if it already has one)."""
        if gid is None:
            gid = len(self.given)
            self.given.append(g)
        if self.n == self.cap:
            self.cap *= 2
            for name, (shape, dtype, fill) in self.COLS.items():
                old = getattr(self, name)
                setattr(self, name, np.full((self.cap, *shape), fill, dtype=dtype))
                getattr(self, name)[: self.n] = old[: self.n]
        e = self.n
        self.n += 1
        self.at[e], self.kind[e], self.ship[e], self.gid[e], self.slot[e] = g.at, g.kind, ship, gid, slot
        self.auto[e], self.ai[e] = g.source == "auto", g.source == "ai"
        self._q.add(e, g.at, self.ai if g.source == "auto" else None)
        self.queue, self._qat = self._q.ids, self._q.at
        if g.kind in (ACTIVE, PASSIVE):
            self._p.add(e, g.at)
            self.pings, self._pat = self._p.ids, self._p.at
        elif g.kind == STANCE:
            self._st.add(e, g.at)
            self.stances = self._st.ids
        elif g.kind == QUARTERS:
            self._qtr.add(e, g.at)
        elif g.kind in (COLD, WARM):
            self._w.add(e, g.at)
        return e

    def of(self, e: int) -> Given:
        return self.given[int(self.gid[e])]

    def before(self, t: float) -> int:
        """How many events come before t (a checkpoint at t has given exactly these)."""
        return self._q.before(t)

    def last_of(self, kinds: tuple[int, ...], t: float) -> tuple[np.ndarray, np.ndarray]:
        """Of the events of these kinds before t, each ship's last."""
        if kinds == (QUARTERS,):
            q = self._qtr.ids[: self._qtr.before(t)][::-1]
        elif kinds == (STANCE,):
            q = self._st.ids[: self._st.before(t)][::-1]
        else:
            q = self.queue[: self.before(t)][::-1]
            q = q[np.isin(self.kind[q], kinds)]
        ships, first = np.unique(self.ship[q], return_index=True)
        return ships, q[first]

    def last_set(self, ship: int, key: str, t: float) -> int:
        """Her last STANCE event before t that sets this key (stance, profile)."""
        q = self._st.ids[: self._st.before(t)]
        for e in q[self.ship[q] == ship][::-1]:
            if key in self.of(e).target:
                return int(e)
        return -1

    def queued(self, ship: int, after: str, t: float) -> int:
        """Her QUEUE event before t that follows the order with this id."""
        q = self.queue[: self.before(t + 2e-6)]
        for e in q[(self.kind[q] == QUEUE) & (self.ship[q] == ship)][::-1]:
            if self.of(e).target.get("after") == after:
                return int(e)
        return -1

    def auto_after(self, t: float, ships: np.ndarray | None = None) -> np.ndarray:
        """The events the fleet gave itself after t (for these ships)."""
        q = self.queue[self.before(t + 2e-6):]
        q = q[self.auto[q]]
        return q if ships is None else q[np.isin(self.ship[q], ships)]

    def events_of(self, oid: str) -> np.ndarray:
        """The events still in the queue of the order given with this id."""
        ev = self.queue[[self.given[g].oid == oid for g in self.gid[self.queue]]] if len(self.queue) else self.queue
        return ev

    def strike(self, events: np.ndarray) -> np.ndarray:
        """Take events out of the queue (withdrawn)."""
        self.struck[events] = True
        where = self._q.strike(events)
        self.queue, self._qat = self._q.ids, self._q.at
        self._p.strike(events)
        self.pings, self._pat = self._p.ids, self._p.at
        self._st.strike(events)
        self.stances = self._st.ids
        self._qtr.strike(events)
        self._w.strike(events)
        return where

    def pings_before(self, t: float) -> int:
        """How many active and passive events come before t (as before)."""
        return self._p.before(t)

    def stances_before(self, t: float) -> int:
        """How many stance events come before t (as before)."""
        return self._st.before(t)

    def given_since(self, t0: float, given: int, ships: np.ndarray) -> np.ndarray:
        """Of the first `given` events of the queue (those a fleet has given), the ones from t0 on
        for the given ships, in time order."""
        ev = self.queue[self.before(t0):given]
        return ev[np.isin(self.ship[ev], ships)]
