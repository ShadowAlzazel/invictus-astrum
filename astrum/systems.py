"""A ship's systems, by state (docs/COMBAT.md): OPERATIONAL, then DAMAGED, DISABLED or DESTROYED.

Her systems are her batteries, her sensor mounts, her drive and her radiators. What runs reads
only what is operational, and holds no flag to look at each time: her weapons are the combat
book's list of hers (astrum/combat.py), her sensors the cones the sweep is handed (detect.Sensors,
a mount out from a minute on), her drive her thrust (fmax), her radiators the share of them that
shed (shed). A system taken out leaves those, and goes to the list of its state, which only holds
it (what it was, since when, and by what). Her class says, kind by kind ([damage.systems], a Care
each): how many channels it takes before it goes (hits); whether damaged is out or degraded (still
working at its share: her drive's thrust, a radiator's shedding; a sensor sweeps on); and which
states her damage control repairs, and in how long (Systems.mend, as the fleet flies: back in
what runs, its record kept). Destroyed is not hers to repair, nor anything of a wreck's: that is
salvage's, a tender's. A ship disabled (her drive and every battery out, or
every sensor and radiator: she can neither see nor shed the heat of firing) or destroyed (at her
hit points, astrum/damage.py) has every system out: a wreck neither fires, burns, nor sweeps.

A sensor looking back at light is dazzled while it is held on her (TORMENTA §6.7.4: a shutter
closes in microseconds, dazzle recovers in seconds): an entry of hers in the dazzled list, from
then until the dwell ends, which takes nothing off what runs (her side still sees) and spoils her
own aim (Damage.aim_factor).

Every change is a dated record, so a re-fly from a moment sets them back (forget) and makes them
again as it flies; her columns (fmax, shed) go back with her checkpoint.
"""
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
    class's [damage.systems.KIND]): how many channels it takes before it goes, whether damaged is
    still working at a share of itself (degraded) or out, and which states her crew repairs, and in
    how long (her class's time, times her crew's)."""
    hits: int = 1
    degrades: bool = False
    share: float = 1.0
    repairable: tuple = ()
    fix_s: float = math.inf


NO_CARE = Care()


@dataclass(frozen=True)
class Out:
    """A system taken out (or degraded, or back again): whose, which, to what state, when, and by
    what (a shot of the log, or her damage control); when her crew has it back (back), and what it
    was before (was: a degraded record it went on from; of: the record a repair undid)."""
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
    """A fleet's systems by state: each ship's operational ones (by kind), the lists of the rest,
    and the records of each change, in time order."""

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
        self.gone: dict[int, tuple] = {}              # a wreck's row: when she went out, and as what
        self.dazzled: dict[int, list] = {}            # a row: when light dazzled her, and until when, in time order
        self.heated: dict[int, list] = {}             # a row: light on her radiators (from, until, fluence held so far), in time order
        self.worn: dict[tuple, list] = {}             # (row, kind, key): when channels reached it, in time order
        self.degraded: dict[tuple, Out] = {}          # (row, kind, key): damaged and still working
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
        """A channel reached it at t: whether that is as many as it takes ([damage.systems] hits),
        since her crew last had it back."""
        got = self.worn.setdefault((i, kind, key), [])
        insort(got, t)
        since = max((o.t for o in self.log if o.of is not None and o.row == i and o.kind == kind and o.key == key and o.t <= t),
                    default=-math.inf)
        return sum(1 for x in got if since < x <= t + 1e-9) >= self.care_of(i, kind).hits

    def take(self, fleet, i: int, kind: str, key, state: str, t: float, by: str = "") -> Out | None:
        """One of her operational systems out, to a state, at t: off what runs, onto its list; or,
        damaged where her class says damaged is degraded, still working at its share. None if it
        was not operational, or is degraded already and this is no worse."""
        if key not in self.operational(i, kind):
            return None
        cur, cr = self.degraded.get((i, kind, key)), self.care_of(i, kind)
        if cur is not None and state == DAMAGED:
            return None
        degrade = state == DAMAGED and cr.degrades and i not in self.gone
        back = t + cr.fix_s if state in cr.repairable and i not in self.gone else math.inf
        o = Out(t, i, kind, key, state, by, back, degrade, cur)
        if cur is not None:                              # (degraded before: it goes on from that)
            self.lists[DAMAGED] = [x for x in self.lists[DAMAGED] if x is not cur]
            del self.degraded[(i, kind, key)]
        if degrade:
            self.degraded[(i, kind, key)] = o
        else:
            self._off(fleet, i, kind, key, t)
        self._show(fleet, i, kind)
        self._disabled = None
        insort(self.log, o, key=lambda x: x.t)
        self.lists[state].append(o)
        return o

    def _off(self, fleet, i: int, kind: str, key, t: float) -> None:
        if kind == "weapon":
            self.weapons[i] = [w for w in self.weapons[i] if w is not key]
        elif kind == "sensor":
            self.sensors[i].remove(key)
            self.S.off([key], int(np.floor((t - fleet.t0) / SAMPLE_S + 1e-9)) + 1)   # (it swept the minute it was hit)
        elif kind == "drive":
            self.drive[i] = False
        else:
            self.radiators[i].remove(key)

    def _on(self, i: int, kind: str, key) -> None:
        if kind == "weapon":
            self.weapons[i] = sorted([*self.weapons[i], key], key=lambda w: w.n)
        elif kind == "sensor":
            insort(self.sensors[i], key)                 # (in order: a draw of one is the same again)
            self.S.off([key], NEVER)
        elif kind == "drive":
            self.drive[i] = True
        else:
            insort(self.radiators[i], key)

    def _show(self, fleet, i: int, kind: str) -> None:
        """Her columns as her systems stand: her thrust (her drive, at its share degraded), and the
        share of her thermal store her radiators shed (each degraded one at its share)."""
        c = fleet.c
        if kind == "drive":
            d = self.degraded.get((i, "drive", "drive"))
            c.fmax[i] = 0.0 if not self.drive[i] else self.fmax[i] * (self.care_of(i, "drive").share if d else 1.0)
        elif kind == "radiator" and self.rads[i]:
            sh = self.care_of(i, "radiator").share
            c.shed[i] = sum(sh if (i, "radiator", k) in self.degraded else 1.0 for k in self.radiators[i]) / self.rads[i]

    def mend(self, fleet, t: float, rows=None) -> list[Out]:
        """Her damage control: each system out (or degraded) that her crew repairs, working again
        once its time is up, by t (a wreck's are not hers to repair: salvage, a tender's). Returns
        the records of each."""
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
            insort(self.log, r, key=lambda x: x.t)
            out.append(r)
        if out:
            self._disabled = None
        return out

    def take_all(self, fleet, i: int, state: str, t: float, by: str = "") -> list[Out]:
        """Every system of hers still operational, out: disabled or destroyed (she is a wreck from t)."""
        self.gone.setdefault(i, (t, state))
        return [o for kind in KINDS for key in list(self.operational(i, kind))
                if (o := self.take(fleet, i, kind, key, state, t, by)) is not None]

    def disabled(self, i: int) -> bool:
        """Mission-killed: her drive and every battery out, or every sensor mast and radiator (blind,
        and nothing to shed the heat of firing), whatever else still works. Degraded is working."""
        return bool(self.had[i]) and ((not self.drive[i] and not self.weapons[i])
                                      or (bool(self.saw[i]) and not self.sensors[i] and not self.radiators[i]))

    def harm_at(self, n: int, t: float) -> np.ndarray:
        """How each of the first n rows stands at t: 0 whole, 1 damaged (a system out, or degraded,
        and not yet back), 2 disabled, 3 destroyed (HARM)."""
        out = np.zeros(n, dtype=np.int8)
        back = {id(o.of): o.t for o in self.log if o.of is not None}
        for s in OUT:
            for o in self.lists[s]:
                if o.row < n and o.t <= t + 1e-6:
                    out[o.row] = 1
        for o in self.log:                               # (back by now: as it stood at t)
            if o.of is not None and o.row < n and o.of.t <= t + 1e-6 < o.t:
                out[o.row] = 1
        for i, (s, state) in self.gone.items():
            if i < n and s <= t + 1e-6:
                out[i] = HARM[state]
        return out

    def dazzle(self, i: int, t: float, until: float) -> None:
        """Light held on her from t to until: dazzled."""
        insort(self.dazzled.setdefault(i, []), (t, until))

    def heat(self, i: int, t: float, until: float, F: float) -> float:
        """Light held on her radiators from t to until at fluence F: what they have taken, the held
        light before it added if it ran on to t (light held tick after tick is one hold)."""
        got = self.heated.setdefault(i, [])
        s = (got[-1][2] if got and got[-1][1] >= t - 1.0 else 0.0) + F     # (within a second: light time drifts)
        got.append((t, max(until, got[-1][1] if got else until), s))
        return s

    def cooled(self, i: int, t: float) -> None:
        """A radiator of hers ruined at t: the next is another, its light held from nothing."""
        got = self.heated.setdefault(i, [])
        got.append((t, t - 1.0, 0.0))

    def dazzled_at(self, i: int, t: float) -> bool:
        got = self.dazzled.get(i)
        if not got:
            return False
        k = bisect_left(got, (t + 1e-9, float("inf")))
        return any(s <= t + 1e-9 < u for s, u in got[max(k - 2, 0):k])

    def disarmed_rows(self) -> np.ndarray:
        """Silenced: every battery she had out, whatever else still works."""
        return self.armed & np.array([not w for w in self.weapons], dtype=bool)

    def disabled_rows(self) -> np.ndarray:
        if self._disabled is None:
            self._disabled = np.array([self.disabled(i) for i in range(len(self.weapons))], dtype=bool)
        return self._disabled

    def forget(self, t: float, rows=None) -> None:
        """What was taken out (or degraded, or repaired) from t on is as it was before (it is flown
        again): every ship's, or the given rows'. Her columns go back with her checkpoint; the lists,
        the sweep's mounts and what was worn here."""
        k = bisect_left(self.log, t - 1e-9, key=lambda x: x.t)
        undo = [o for o in self.log[k:] if rows is None or o.row in rows]
        keep = lambda i, s: s < t - 1e-9 or (rows is not None and i not in rows)
        self.gone = {i: g for i, g in self.gone.items() if keep(i, g[0])}
        for book in (self.dazzled, self.heated):
            for i, got in book.items():
                if rows is None or i in rows:
                    got[:] = [x for x in got if x[0] < t - 1e-9]
        for (i, *_), got in self.worn.items():
            if rows is None or i in rows:
                got[:] = [x for x in got if x < t - 1e-9]
        if not undo:
            return
        self._disabled = None
        gone = {id(o) for o in undo}
        self.log[k:] = [o for o in self.log[k:] if id(o) not in gone]
        for o in reversed(undo):
            if o.of is not None:                         # a repair undone: out (or degraded) again
                p = o.of
                if id(p) in gone:                        # (itself undone: it was never out)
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
            if o.was is not None and id(o.was) not in gone:     # (degraded before it went on: degraded again)
                self.lists[DAMAGED].append(o.was)
                self.degraded[(o.row, o.kind, o.key)] = o.was
                self._off_quiet(o.row, o.kind, o.key, keep=True)

    def _off_quiet(self, i: int, kind: str, key, keep: bool = False) -> None:
        """Out again on a re-fly, as it was (the sweep's mount off from the minute it went before)."""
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
        """Her systems as the map reads them: each kind's count by state (a degraded one, damaged)."""
        deg = {k: sum(1 for (r, kk, _) in self.degraded if r == i and kk == k) for k in KINDS}
        out = {k: {OPERATIONAL: len(self.operational(i, k)) - deg[k]} | {s: 0 for s in OUT} for k in KINDS}
        for s in OUT:
            for o in self.lists[s]:
                if o.row == i:
                    out[o.kind][s] += 1
        return out
