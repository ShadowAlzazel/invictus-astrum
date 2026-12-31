"""A fleet's flight, kept: every row's state at sample times a minute apart, and every change to
what each row was given, from the moment it was given."""
from __future__ import annotations

import math

import numpy as np

from . import kernels
from .classis import DEAD

MAX_SAMPLES = 2048                     # a minute apart: a day and a half, back and ahead
ROOM = 256                             # est.: rows past the fleet's it holds from the start: the leads a day and a half of
                                       # orders to formations makes (a dead lead's row is given again after that)

FIELDS = {                             # name -> (shape after the row, dtype, empty)
    "r": ((3,), float, math.nan), "v": ((3,), float, 0.0), "prop": ((), float, 0.0), "dvs": ((), float, 0.0),
    "aim": ((3,), float, 0.0), "thrust": ((), float, 0.0), "rng": ((), float, math.nan), "clos": ((), float, math.nan),
    "eta1": ((), float, math.inf), "arrive": ((), float, math.nan),
    "dir": ((3,), float, 0.0),                 # where her hull points: her drive's axis
    "heat": ((), float, 0.0), "cold": ((), float, 0.0),
}
HOW = ("aim", "thrust", "rng", "clos", "eta1", "arrive")    # how her order stands: only one order's samples mix


class Versions:
    """Every change to what a row has been given, numbered across the fleet (version 0: no row at
    all, a lead not made yet or gone)."""

    COLS = {
        "since": ((), float, math.inf), "nxt": ((), np.int64, 0), "prev": ((), np.int64, 0),
        "ts": ((), float, -math.inf), "r": ((3,), float, math.nan), "v": ((3,), float, 0.0),
        "prop": ((), float, 0.0), "dvs": ((), float, 0.0),
        "gg": ((), float, 0.0), "goal": ((), np.bool_, False), "lead": ((), np.int64, -1),
        "off": ((3,), float, 0.0), "mode": ((), np.int8, DEAD),
    }

    def __init__(self):
        self.n, self.cap = 1, 256
        for name, (shape, dtype, empty) in self.COLS.items():
            setattr(self, name, np.full((self.cap, *shape), empty, dtype=dtype))
        self.said: list[dict | None] = [None]
        self.last = np.zeros(256, dtype=np.int64)         # each row's newest version; each version's prev, the one before

    def new(self, i: int, since: float, said: dict, **cols) -> int:
        if self.n == self.cap:
            self.cap *= 2
            for name, (shape, dtype, empty) in self.COLS.items():
                old = getattr(self, name)
                setattr(self, name, np.full((self.cap, *shape), empty, dtype=dtype))
                getattr(self, name)[: self.n] = old[: self.n]
        v = self.n
        self.n += 1
        self.since[v] = since
        for name, x in cols.items():
            getattr(self, name)[v] = x
        self.said.append(said)
        if i >= len(self.last):
            self.last = np.concatenate([self.last, np.zeros(max(i + 1, 2 * len(self.last)) - len(self.last), dtype=np.int64)])
        self.prev[v] = p = self.last[i]
        if p:
            self.nxt[p] = v
        self.last[i] = v
        return v

    def cut(self, i: int, last: int) -> None:
        """Row i was set back: its versions after `last` are gone (0: all of them)."""
        if i >= len(self.last):
            return
        v = self.last[i]
        while v > last:
            v = self.prev[v]
        self.last[i] = v
        self.nxt[v] = 0

    def cut_all(self, last: np.ndarray) -> None:
        """Every row was set back to the version given for it (rows past the end: to none)."""
        for i in np.flatnonzero(self.last):
            self.cut(int(i), int(last[i]) if i < len(last) else 0)

    def at(self, t: float, n: int) -> np.ndarray:
        """The version each of rows 0..n is on at t: her newest, stepped back past those begun after t."""
        out = np.zeros(n, dtype=np.int64)
        m = min(n, len(self.last))
        out[:m] = self.last[:m]
        while True:
            later = np.flatnonzero((self.since[out] > t + 1e-6) & (out > 0))
            if not len(later):
                return out
            out[later] = self.prev[out[later]]

    def at_rows(self, t: float, rows: np.ndarray) -> np.ndarray:
        """The version each given row is on at t."""
        rows = np.asarray(rows, dtype=np.int64)
        out = np.where(rows < len(self.last), self.last[np.minimum(rows, len(self.last) - 1)], 0)
        while True:
            later = np.flatnonzero((self.since[out] > t + 1e-6) & (out > 0))
            if not len(later):
                return out
            out[later] = self.prev[out[later]]


class Timeline:
    def __init__(self, t0: float, dt: float, rows: int):
        self.t0, self.dt = t0, dt
        self.rows = max(rows, 1)
        for name, (shape, dtype, empty) in FIELDS.items():
            setattr(self, name, np.full((MAX_SAMPLES, self.rows, *shape), empty, dtype=dtype))
        self.lo = self.hi = None                # the samples kept: indices lo..hi on the grid

    # ---- the grid ---------------------------------------------------------------------------
    def k_of(self, t: float) -> float:
        return (t - self.t0) / self.dt

    def time(self, k: int) -> float:
        return self.t0 + k * self.dt

    def slot(self, k: int) -> int:
        return k % MAX_SAMPLES

    def covers(self, t: float) -> bool:
        return self.lo is not None and self.time(self.lo) - 1e-6 <= t <= self.time(self.hi) + 1e-6

    def grow(self, rows: int) -> None:
        """Room for more rows (a formation's lead is a row)."""
        if rows <= self.rows:
            return
        new = max(rows, self.rows * 2)
        for name, (shape, dtype, empty) in FIELDS.items():
            old = getattr(self, name)
            arr = np.full((MAX_SAMPLES, new, *shape), empty, dtype=dtype)
            arr[:, : self.rows] = old
            setattr(self, name, arr)
        self.rows = new

    # ---- writing ------------------------------------------------------------------------------
    def open(self, k_first: int, k_last: int) -> np.ndarray:
        """The slots for samples k_first..k_last, which the fleet is about to write."""
        if k_last < k_first:
            return np.zeros(0, dtype=np.int64)
        if self.lo is None or k_first > self.hi + 1 or k_first < self.lo:
            self.lo, self.hi = k_first, k_last
        else:
            self.hi = max(self.hi, k_last)             # written over, or carried on
        if self.hi - self.lo + 1 > MAX_SAMPLES:
            self.lo = self.hi - MAX_SAMPLES + 1
        return np.array([self.slot(k) for k in range(k_first, k_last + 1)], dtype=np.int64)

    def cut(self, t: float) -> None:
        """Forget every sample after t (the fleet was set back to t)."""
        if self.lo is None:
            return
        k = math.floor(self.k_of(t) + 1e-9)
        if k < self.lo:
            self.lo = self.hi = None
        else:
            self.hi = min(self.hi, k)

    def put(self, slots: np.ndarray, rows: np.ndarray, **cols) -> None:
        """Set columns for the given rows at the given slots (a value for all, or one per row)."""
        if not len(slots) or not len(rows):
            return
        ix = np.ix_(slots, rows)
        for name, val in cols.items():
            getattr(self, name)[ix] = val

    # ---- reading ------------------------------------------------------------------------------
    def at(self, t: float, n: int, V: Versions) -> tuple[dict, np.ndarray]:
        """Rows 0..n at t (a moment the timeline covers), and the version each is on."""
        ka = min(max(math.floor(self.k_of(t) + 1e-9), self.lo), self.hi)
        kb = min(ka + 1, self.hi)
        ta, tb = self.time(ka), self.time(kb)
        sa, sb = self.slot(ka), self.slot(kb)
        x = (t - ta) / self.dt if kb > ka else 0.0
        if kernels.HAVE_NUMBA:
            got = kernels.timeline_at(
                n, float(t), float(ta), float(tb), float(x), kb > ka,
                V.last, V.since, V.prev, V.nxt, V.ts, V.r, V.v, V.prop, V.dvs,
                self.r[sa, :n], self.r[sb, :n], self.v[sa, :n], self.v[sb, :n],
                self.prop[sa, :n], self.prop[sb, :n], self.dvs[sa, :n], self.dvs[sb, :n],
                self.heat[sa, :n], self.heat[sb, :n], self.cold[sa, :n],
                self.dir[sa, :n], self.dir[sb, :n], self.aim[sa, :n], self.aim[sb, :n],
                self.thrust[sa, :n], self.thrust[sb, :n], self.rng[sa, :n], self.rng[sb, :n],
                self.clos[sa, :n], self.clos[sb, :n], self.eta1[sa, :n], self.eta1[sb, :n],
                self.arrive[sa, :n], self.arrive[sb, :n],
            )
            keys = ("r", "v", "prop", "dvs", "heat", "cold", "dir", "aim", "thrust", "rng", "clos", "eta1", "arrive")
            return dict(zip(keys, got[:-1])), got[-1]
        A = {name: getattr(self, name)[sa, :n] for name in FIELDS}
        B = {name: getattr(self, name)[sb, :n] for name in FIELDS}
        vt, va, vb = V.at(t, n), V.at(ta - 1e-3, n), V.at(tb - 1e-3, n)
        # the known states either side of t: the samples, or nearer, where she was as a version began
        t0, t1 = np.full(n, ta), np.full(n, tb)
        e0 = {k: A[k].copy() for k in ("r", "v", "prop", "dvs")}
        e1 = {k: B[k].copy() for k in ("r", "v", "prop", "dvs")}
        for w in (vt, V.nxt[vt]):
            ts = V.ts[w]
            left = (ts >= t0 - 1e-6) & (ts <= t + 1e-6)
            right = (ts > t + 1e-6) & (ts < t1)
            for ends, at, pick in ((e0, t0, left), (e1, t1, right)):
                at[pick] = ts[pick]
                for k in ends:
                    ends[k][pick] = getattr(V, k)[w][pick]
        h = t1 - t0
        u = np.where(h > 1e-9, (t - t0) / np.where(h > 1e-9, h, 1.0), 0.0)
        u2, u3, H = u * u, u * u * u, h[:, None]
        U, U2, U3 = u[:, None], u2[:, None], u3[:, None]
        r0, r1, v0, v1 = e0["r"], e1["r"], e0["v"], e1["v"]
        out = {
            "r": (2 * U3 - 3 * U2 + 1) * r0 + (U3 - 2 * U2 + U) * H * v0 + (3 * U2 - 2 * U3) * r1 + (U3 - U2) * H * v1,
            "v": np.where(H > 1e-9, ((6 * U2 - 6 * U) * r0 + (6 * U - 6 * U2) * r1) / np.where(H > 1e-9, H, 1.0)
                          + (3 * U2 - 4 * U + 1) * v0 + (3 * U2 - 2 * U) * v1, v0),
            "prop": e0["prop"] + (e1["prop"] - e0["prop"]) * u,
            "dvs": e0["dvs"] + (e1["dvs"] - e0["dvs"]) * u,
        }
        # where her hull points and her store: drawn straight between the samples
        out["heat"] = A["heat"] + (B["heat"] - A["heat"]) * x
        out["cold"] = A["cold"].copy()
        d = A["dir"] + (B["dir"] - A["dir"]) * x
        with np.errstate(invalid="ignore", divide="ignore"):
            n_ = np.linalg.norm(d, axis=1, keepdims=True)
            out["dir"] = np.where(n_ > 0, d / np.where(n_ > 0, n_, 1.0), A["dir"])
        # how her order stands: drawn straight between samples of the same order, else the side of hers
        same, side = (va == vt) & (vb == vt), (vb == vt) & (kb > ka)
        for k in HOW:
            a, b = A[k], B[k]
            if k == "eta1":
                fin = np.isfinite(a) & np.isfinite(b)
                mix = np.where(fin, np.where(fin, a, 0.0) + (np.where(fin, b, 0.0) - np.where(fin, a, 0.0)) * x, b)
            else:
                mix = a + (b - a) * x if k in ("aim", "rng", "clos") else a
            col = (lambda m: m) if a.ndim == 1 else (lambda m: m[:, None])
            out[k] = np.where(col(same), mix, np.where(col(side), b, a))
        return out, vt
