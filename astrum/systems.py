"""A ship's systems, by state (docs/COMBAT.md)."""
from __future__ import annotations

import math
from bisect import bisect_left, insort
from dataclasses import dataclass

import numpy as np

from .detect import NEVER, SAMPLE_S

OPERATIONAL, DAMAGED, DISABLED, DESTROYED = "operational", "damaged", "disabled", "destroyed"
OUT = (DAMAGED, DISABLED, DESTROYED)
HARM = {DAMAGED: 1, DISABLED: 2, DESTROYED: 3}     # how a ship stands, for the map: 0 whole
KINDS = ("weapon", "sensor", "drive", "radiator")
RADIATORS = 2                     # a ship's radiators where her class does not say ([damage.systems.radiator] count)


@dataclass(frozen=True)
class Care:
    """What a kind of a ship's system does when hit, and what her damage control does for it (her
    class's [damage.systems.KIND])."""
    hits: int = 1
    degrades: bool = False
    share: float = 1.0
    repairable: tuple = ()
    fix_s: float = math.inf


NO_CARE = Care()


def _within(got: list | None, t: float) -> bool:
    """Whether t is inside one of these stretches (from, until), in time order."""
    if not got:
        return False
    k = bisect_left(got, (t + 1e-9, math.inf))
    return any(s <= t + 1e-9 < u for s, u in got[max(k - 2, 0):k])


@dataclass(frozen=True)
class Out:
    """A system taken out (or degraded, or back again)."""
    t: float
    row: int
    kind: str
    key: object                   # a weapon, a sensor mount's index, "drive", a radiator's index
    state: str
    by: str = ""
    back: float = math.inf
    degraded: bool = False
    was: object = None
    of: object = None


class Systems:
    """A fleet's systems by state."""

    def __init__(self, fleet, weapons: list, radiators: list | None = None, care: list | None = None):
        c, S = fleet.c, fleet.sensors
        n = len(weapons)
        self.S, self.t0 = S, fleet.t0
        self.weapons = weapons                       # the combat book's own lists: operational batteries
        self.sensors = [[] for _ in range(n)]        # operational sensor mounts
        for m, (i, _, _) in enumerate(S.mounts):
            if i < n:
                self.sensors[i].append(m)
        self.drive = [bool(c.fmax[i] > 0) for i in range(n)]
        self.fmax = [float(c.fmax[i]) for i in range(n)]                   # her drive whole
        self.rads = [(radiators[i] if radiators else RADIATORS) if c.store[i] > 0 else 0 for i in range(n)]   # her class's count
        self.radiators = [list(range(k)) for k in self.rads]          # (her thermal store shed through all of them)
        self.care = care or [{} for _ in range(n)]                    # each row's Care by kind (else NO_CARE)
        self.had = np.array([self.drive[i] or bool(weapons[i]) for i in range(n)])   # a drive or a battery to lose
        self.armed = np.array([bool(weapons[i]) for i in range(n)])                  # a battery to lose
        self.saw = np.array([bool(self.sensors[i]) and bool(self.radiators[i]) for i in range(n)])   # masts and radiators to lose
        self.count = [sum(len(self.operational(i, k)) for k in KINDS) for i in range(n)]   # all she has
        self.gone: dict[int, tuple] = {}              # a wreck's row: when she went out, and as what
        self.dazzled: dict[int, list] = {}            # a row: when light dazzled her, and until when, in time order
        self.heated: dict[int, list] = {}             # a row: light on her radiators (from, until, fluence held so far), in time order
        self.lit: dict[int, list] = {}                # a row: radiator-threatening light held on her (from, until), even while cold
        self.worn: dict[tuple, list] = {}             # (row, kind, key): when channels reached it, in time order
        self._repaired: dict[tuple, list] = {}        # (row, kind, key): when damage control restored it, in time order
        self.degraded: dict[tuple, Out] = {}          # (row, kind, key): damaged and still working
        self.upset: dict[int, list] = {}              # a row: her electronics scrambled (from, until), in time order
        self.yielded: dict[int, float] = {}           # a row: when she struck her colours
        self.fit = lambda i, t: 1.0                   # the share of her crew on their feet: her repairs go by it
        self.lists = {s: [] for s in OUT}
        self.log: list[Out] = []
        self._disabled = None                         # (every row's, made when asked, kept until a change)

    def care_of(self, i: int, kind: str) -> Care:
        return self.care[i].get(kind, NO_CARE) if i < len(self.care) else NO_CARE

    def operational(self, i: int, kind: str) -> list:
        if kind == "weapon":
            return self.weapons[i]
        if kind == "sensor":
            return self.sensors[i]
        if kind == "drive":
            return ["drive"] if self.drive[i] else []
        return self.radiators[i]

    def wear(self, i: int, kind: str, key, t: float) -> bool:
        """A channel reached it at t."""
        got = self.worn.setdefault((i, kind, key), [])
        if not got or t >= got[-1]:
            got.append(t)
        else:
            insort(got, t)
        rep = self._repaired.get((i, kind, key))
        since = max((x for x in rep if x <= t), default=-math.inf) if rep else -math.inf
        return sum(1 for x in got if since < x <= t + 1e-9) >= self.care_of(i, kind).hits

    def take(self, fleet, i: int, kind: str, key, state: str, t: float, by: str = "") -> Out | None:
        """One of her operational systems out, to a state, at t."""
        if key not in self.operational(i, kind):
            return None
        cur, cr = self.degraded.get((i, kind, key)), self.care_of(i, kind)
        if cur is not None and state == DAMAGED:
            return None
        degrade = state == DAMAGED and cr.degrades and i not in self.gone
        back = t + cr.fix_s / max(self.fit(i, t), 0.01) if state in cr.repairable and i not in self.gone else math.inf
        o = Out(t, i, kind, key, state, by, back, degrade, cur)
        if cur is not None:
            self.lists[DAMAGED] = [x for x in self.lists[DAMAGED] if x is not cur]
            del self.degraded[(i, kind, key)]
        if degrade:
            self.degraded[(i, kind, key)] = o
        else:
            self._off(fleet, i, kind, key, t)
        self._show(fleet, i, kind)
        self._disabled = None
        if not self.log or o.t >= self.log[-1].t:
            self.log.append(o)
        else:
            insort(self.log, o, key=lambda x: x.t)
        self.lists[state].append(o)
        return o

    def _off(self, fleet, i: int, kind: str, key, t: float) -> None:
        if kind == "weapon":
            self.weapons[i] = [w for w in self.weapons[i] if w is not key]
        elif kind == "sensor":
            self.sensors[i].remove(key)
            self.S.off([key], int(np.floor((t - fleet.t0) / SAMPLE_S + 1e-9)) + 1)
        elif kind == "drive":
            self.drive[i] = False
        else:
            self.radiators[i].remove(key)

    def _on(self, i: int, kind: str, key) -> None:
        if kind == "weapon":
            self.weapons[i] = sorted([*self.weapons[i], key], key=lambda w: w.n)
        elif kind == "sensor":
            insort(self.sensors[i], key)
            self.S.off([key], NEVER)
        elif kind == "drive":
            self.drive[i] = True
        else:
            insort(self.radiators[i], key)

    def _show(self, fleet, i: int, kind: str) -> None:
        c = fleet.c
        if kind == "drive":
            d = self.degraded.get((i, "drive", "drive"))
            c.fmax[i] = 0.0 if not self.drive[i] or i in self.yielded else self.fmax[i] * (self.care_of(i, "drive").share if d else 1.0)
        elif kind == "radiator" and self.rads[i]:
            sh = self.care_of(i, "radiator").share
            c.shed[i] = sum(sh if (i, "radiator", k) in self.degraded else 1.0 for k in self.radiators[i]) / self.rads[i]

    def mend(self, fleet, t: float, rows=None) -> list[Out]:
        """Her damage control: each system out (or degraded) that her crew repairs, working again
        once its time is up, by t (a wreck's are not hers to repair: salvage, a tender's)."""
        due = sorted((o for s in OUT for o in self.lists[s] if o.back <= t + 1e-9 and o.row not in self.gone
                      and (rows is None or o.row in rows)), key=lambda o: (o.back, o.row))
        out = []
        for o in due:
            self.lists[o.state] = [x for x in self.lists[o.state] if x is not o]
            if o.degraded:
                del self.degraded[(o.row, o.kind, o.key)]
            else:
                self._on(o.row, o.kind, o.key)
            self._show(fleet, o.row, o.kind)
            r = Out(o.back, o.row, o.kind, o.key, OPERATIONAL, "damage control", of=o)
            if not self.log or r.t >= self.log[-1].t:
                self.log.append(r)
            else:
                insort(self.log, r, key=lambda x: x.t)
            rep = self._repaired.setdefault((o.row, o.kind, o.key), [])
            if not rep or r.t >= rep[-1]:
                rep.append(r.t)
            else:
                insort(rep, r.t)
            out.append(r)
        if out:
            self._disabled = None
        return out

    def take_all(self, fleet, i: int, state: str, t: float, by: str = "") -> list[Out]:
        """Every system of hers still operational, out."""
        self.gone.setdefault(i, (t, state))
        return [o for kind in KINDS for key in list(self.operational(i, kind))
                if (o := self.take(fleet, i, kind, key, state, t, by)) is not None]

    def share_out(self, i: int) -> float:
        """The share of her systems out (one degraded still works)."""
        had = self.count[i]
        return 1.0 - sum(len(self.operational(i, k)) for k in KINDS) / had if had else 0.0

    def surrender(self, fleet, i: int, t: float) -> None:
        """She strikes: no more shots, her drive cut."""
        self.yielded[i] = t
        self._show(fleet, i, "drive")

    def disabled(self, i: int) -> bool:
        """Mission-killed: her drive and every battery out, or every sensor mast and radiator
        (blind, and nothing to shed the heat of firing), whatever else still works."""
        return bool(self.had[i]) and ((not self.drive[i] and not self.weapons[i])
                                      or (bool(self.saw[i]) and not self.sensors[i] and not self.radiators[i]))

    def harm_at(self, n: int, t: float) -> np.ndarray:
        """How each of the first n rows stands at t."""
        out = np.zeros(n, dtype=np.int8)
        for s in OUT:
            for o in self.lists[s]:
                if o.row < n and o.t <= t + 1e-6:
                    out[o.row] = 1
        for o in self.log:
            if o.of is not None and o.row < n and o.of.t <= t + 1e-6 < o.t:
                out[o.row] = 1
        for i, s in self.yielded.items():
            if i < n and s <= t + 1e-6:
                out[i] = HARM[DISABLED]
        for i, (s, state) in self.gone.items():
            if i < n and s <= t + 1e-6:
                out[i] = HARM[state]
        return out

    def dazzle(self, i: int, t: float, until: float) -> None:
        """Light held on her from t to until."""
        got = self.dazzled.setdefault(i, [])
        if not got or (t, until) >= got[-1]:
            got.append((t, until))
        else:
            insort(got, (t, until))

    def mark_lit(self, i: int, t: float, until: float) -> None:
        """Radiator-threatening light held on her from t to until (even while wings are folded)."""
        got = self.lit.setdefault(i, [])
        if not got or (t, until) >= got[-1]:
            got.append((t, until))
        else:
            insort(got, (t, until))

    def lit_at(self, i: int, t: float) -> bool:
        got = self.lit.get(i)
        if not got:
            return False
        k = bisect_left(got, (t + 1e-9, float("inf")))
        return any(s <= t + 1e-9 <= u + 1e-6 for s, u in got[max(k - 4, 0):k])

    def heat(self, i: int, t: float, until: float, F: float) -> float:
        """Light held on her radiators from t to until at fluence F."""
        got = self.heated.setdefault(i, [])
        s = (got[-1][2] if got and got[-1][1] >= t - 1.0 else 0.0) + F
        got.append((t, max(until, got[-1][1] if got else until), s))
        return s

    def cooled(self, i: int, t: float) -> None:
        """A radiator of hers ruined at t."""
        got = self.heated.setdefault(i, [])
        got.append((t, t - 1.0, 0.0))

    def dazzled_at(self, i: int, t: float) -> bool:
        return _within(self.dazzled.get(i), t)

    def scramble(self, i: int, t: float, until: float) -> None:
        """A channel's dose upsets her electronics from t to until."""
        insort(self.upset.setdefault(i, []), (t, until))

    def upset_at(self, i: int, t: float) -> bool:
        return _within(self.upset.get(i), t)

    def disarmed_rows(self) -> np.ndarray:
        """Silenced: every battery she had out, whatever else still works."""
        return self.armed & np.array([not w for w in self.weapons], dtype=bool)

    def disabled_rows(self) -> np.ndarray:
        if self._disabled is None:
            self._disabled = np.array([self.disabled(i) for i in range(len(self.weapons))], dtype=bool)
        return self._disabled

    def forget(self, t: float, rows=None) -> None:
        """What was taken out (or degraded, or repaired) from t on is as it was before (it is flown
        again)."""
        k = bisect_left(self.log, t - 1e-9, key=lambda x: x.t)
        undo = [o for o in self.log[k:] if rows is None or o.row in rows]
        keep = lambda i, s: s < t - 1e-9 or (rows is not None and i not in rows)
        self.gone = {i: g for i, g in self.gone.items() if keep(i, g[0])}
        self.yielded = {i: s for i, s in self.yielded.items() if keep(i, s)}
        for book in (self.dazzled, self.upset, self.heated, self.lit):
            for i, got in book.items():
                if rows is None or i in rows:
                    got[:] = [x for x in got if x[0] < t - 1e-9]
        for (i, *_), got in self.worn.items():
            if rows is None or i in rows:
                got[:] = [x for x in got if x < t - 1e-9]
        for (i, *_), got in self._repaired.items():
            if rows is None or i in rows:
                got[:] = [x for x in got if x < t - 1e-9]
        if not undo:
            return
        self._disabled = None
        gone = {id(o) for o in undo}
        self.log[k:] = [o for o in self.log[k:] if id(o) not in gone]
        for o in reversed(undo):
            if o.of is not None:
                p = o.of
                if id(p) in gone:
                    continue
                self.lists[p.state].append(p)
                if p.degraded:
                    self.degraded[(p.row, p.kind, p.key)] = p
                else:
                    self._off_quiet(p.row, p.kind, p.key)
                continue
            self.lists[o.state] = [x for x in self.lists[o.state] if x is not o]
            if o.degraded:
                if self.degraded.get((o.row, o.kind, o.key)) is o:
                    del self.degraded[(o.row, o.kind, o.key)]
            elif o.key not in self.operational(o.row, o.kind):
                self._on(o.row, o.kind, o.key)
            if o.was is not None and id(o.was) not in gone:
                self.lists[DAMAGED].append(o.was)
                self.degraded[(o.row, o.kind, o.key)] = o.was
                self._off_quiet(o.row, o.kind, o.key, keep=True)

    def _off_quiet(self, i: int, kind: str, key, keep: bool = False) -> None:
        if keep:
            return
        if kind == "weapon":
            self.weapons[i] = [w for w in self.weapons[i] if w is not key]
        elif kind == "sensor":
            if key in self.sensors[i]:
                self.sensors[i].remove(key)
            p = next((o for s in OUT for o in self.lists[s] if o.row == i and o.kind == "sensor" and o.key == key), None)
            if p is not None:
                self.S.off([key], int(np.floor((p.t - self.t0) / SAMPLE_S + 1e-9)) + 1)
        elif kind == "drive":
            self.drive[i] = False
        elif key in self.radiators[i]:
            self.radiators[i].remove(key)

    def state(self, i: int) -> dict:
        """Her systems as the map reads them."""
        deg = {k: sum(1 for (r, kk, _) in self.degraded if r == i and kk == k) for k in KINDS}
        out = {k: {OPERATIONAL: len(self.operational(i, k)) - deg[k]} | {s: 0 for s in OUT} for k in KINDS}
        for s in OUT:
            for o in self.lists[s]:
                if o.row == i:
                    out[o.kind][s] += 1
        return out
