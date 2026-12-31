"""What a player is shown: functions of the truth."""
from __future__ import annotations

import numpy as np

from .detect import SAMPLE_S
from .factions import Factions
from .switches import resolve

C = 299_792_458.0           # m/s
MASTER = "master"
STAGES = ("", "detected", "tracked", "classified", "identified")
PRIVATE = ("mass_t", "dry_t", "propellant_t", "propellant_share", "dv_left_kms", "dv_spent_kms",
           "max_accel_g", "accel_g", "thrust_mn", "jet_pw", "heat_share", "cold_left_h", "cold", "quarters")


def known_units(sc, factions: Factions, view: str | None, home: str | None) -> set:
    """The scenario's units the view holds in its own table."""
    contacts = sc.contacts
    if view == MASTER:
        return set(contacts)
    own = factions.mine(view)
    out = {cid for cid, c in contacts.items() if c.faction in own}
    if view and view == home:
        crewed = set()
        for cid, c in contacts.items():
            if c.ship_class:
                x, seen = c.formation, set()
                while x and x not in seen:
                    seen.add(x)
                    crewed.add(x)
                    x = getattr(contacts.get(x), "formation", None)
        out |= {cid for cid, c in contacts.items() if not c.ship_class and cid not in crewed}
    return out


def own_rows(fleet, factions: Factions, view: str | None) -> np.ndarray:
    """Which of the fleet's ships are the view's own."""
    c = fleet.c
    n = len(c.row)
    if view == MASTER:
        return np.ones(n, dtype=bool)
    mine = factions.mine(view)
    contacts = fleet.scenario.contacts
    return np.array([getattr(contacts.get(c.ids[i]), "faction", None) in mine for i in range(n)], dtype=bool)


def friendly_rows(fleet, factions: Factions, view: str | None) -> np.ndarray:
    """Ships of a faction that answers where the view's does (a member world's force, a sister branch)."""
    c, top = fleet.c, factions.head(view)
    contacts = fleet.scenario.contacts
    return np.array([top is not None and factions.head(getattr(contacts.get(c.ids[i]), "faction", None)) == top
                     for i in range(len(c.row))], dtype=bool)


def journal(fleet, factions: Factions, view: str | None) -> np.ndarray:
    """Which rows' classes the view's side knows (Factions.journal)."""
    c = fleet.c
    knows = factions.journal(view)
    return np.array([knows is None or (c.spec[i] is not None and c.spec[i].class_id in knows) for i in range(len(c.row))],
                    dtype=bool)


class Readings:
    """What a side's picture read of each ship off the timeline for the sighting it shows her by
    (Fleet.past, at the moment her light left her)."""

    def __init__(self):
        self.k = self.d = self.te = None
        self.vals: dict = {}

    def forget(self, k0: int) -> None:
        if self.te is not None:
            self.k[self.te >= self._t0 + k0 * SAMPLE_S - 1e-6] = -1

    def read(self, fleet, te: np.ndarray, X: np.ndarray, k: np.ndarray, d: np.ndarray) -> dict:
        n, tl = len(fleet.c.row), fleet.timeline
        if self.k is None or len(self.k) < n:
            was, self._t0 = self.k, fleet.t0
            self.k, self.d, self.te = np.full(n, -1, dtype=np.int64), np.full(n, np.nan), np.full(n, np.nan)
            if was is not None:
                self.k[: len(was)] = was
            self.vals = {}
        miss = (self.k[X] != k) | (self.d[X] != d)
        if miss.any():
            M = X[miss]
            got = fleet.past(te[miss], M)
            for name, val in got.items():
                if name not in self.vals or len(self.vals[name]) < n:
                    old = self.vals.get(name)
                    self.vals[name] = np.zeros((n, *val.shape[1:]), dtype=val.dtype)
                    if old is not None:
                        self.vals[name][: len(old)] = old
                self.vals[name][M] = val
            sure = (te[miss] >= tl.time(tl.lo)) & (te[miss] < tl.time(tl.hi)) & np.isfinite(got["r"]).all(axis=1)
            self.k[M] = np.where(sure, k[miss], -1)
            self.d[M], self.te[M] = d[miss], te[miss]
        return {name: val[X] for name, val in self.vals.items()}


def view(fleet, pic: dict, t: float, own: np.ndarray, settings: dict, view_id: str = "", friendly=None, knows=None,
         keep: str = "") -> dict:
    """The view's picture made from the truth (pic: Fleet.picture at t), in place, by the functions
    settings turn on; keep names whose readings of the timeline are kept between pictures ("ai", "map")."""
    n = len(own)
    settings = resolve(settings)
    seen = {"seen_s": np.full(n, np.nan), "sig_w": np.full(n, np.nan), "relay_s": np.full(n, np.nan), "shown": np.ones(n, dtype=bool),
            "identified": np.ones(n, dtype=bool), "lost": np.zeros(n, dtype=bool), "old": np.zeros(n, dtype=bool),
            "stage": np.full(n, 4, dtype=np.int8), "seen_k": np.full(n, -1, dtype=np.int64),
            "hidden": ~own if settings["hide_private"] else np.zeros(n, dtype=bool)}
    if own.all():
        return seen
    if t <= fleet.t0 or fleet.timeline is None:
        if settings["detection"]:
            seen["shown"][~own] = False
        return seen
    if settings["detection"]:
        detection(fleet, pic, t, own, seen, view_id, friendly if friendly is not None else np.zeros(n, dtype=bool),
                  settings["relay"], knows if knows is not None else np.ones(n, dtype=bool), settings["old_days"] * 86400.0, keep)
    elif settings["light_delay"]:
        light_delay(fleet, pic, t, own, seen)
    return seen


def detection(fleet, pic: dict, t: float, own: np.ndarray, seen: dict, view_id: str, friendly: np.ndarray,
              relayed: bool = True, knows: np.ndarray | None = None, old_s: float = 7 * 86400.0, keep: str = "") -> None:
    """Every ship not the view's own, as its own ships' sensors last saw her."""
    S = fleet.sensors
    n = len(own)
    knows = np.ones(n, dtype=bool) if knows is None else knows
    read = None
    if keep:
        side = fleet.sweeper.side(view_id, own)
        read = side.reads.setdefault(keep, Readings())
    got = fleet.sweeper.arrived(t, view_id, own) if relayed else \
        fleet.sweeper.latest(int(np.floor((t - fleet.t0) / SAMPLE_S + 1e-9)), view_id, own)
    rows = np.flatnonzero(~own)
    seen["shown"][rows] = False
    seen["identified"][rows] = False
    seen["stage"][rows] = 0
    tau_all = fleet.t0 + got["k"] * SAMPLE_S
    rk = got["k"][rows]
    dt_r = t - tau_all[rows]
    in_j = (rk >= 0) & (dt_r <= S.hold_s)
    in_o = (rk >= 0) & (dt_r > S.hold_s) & (dt_r <= S.hold_s + old_s)
    J, O = rows[in_j], rows[in_o]
    pic["r"][rows[~(in_j | in_o)]] = np.nan
    for X in (J, O):
        if not len(X):
            continue
        s_, fl_, d_, tau = got["s"][X], got["flux"][X], got["d"][X], tau_all[X]
        te = tau - d_ / C
        if X is J:
            for name, val in (read.read(fleet, te, X, got["k"][X], d_) if read is not None else fleet.past(te, X)).items():
                if name in pic:
                    pic[name][X] = val
            seen["lost"][X] = (t - (got["arrive"][X] if relayed else tau)) > S.lost * S.period[s_]
        else:
            pic["r"][X] = got["r"][X]
            pic["v"][X], pic["dir"][X] = np.nan, np.nan
            pic["thrust"][X] = 0.0
            if "heat" in pic:
                pic["heat"][X] = np.nan
            if "cold" in pic:
                pic["cold"][X] = np.nan
            seen["old"][X] = True
        seen["shown"][X] = True
        seen["seen_s"][X] = t - te
        seen["sig_w"][X] = fl_ * 4 * np.pi * d_ * d_
        seen["relay_s"][X] = got["arrive"][X] - tau if relayed else 0.0
        seen["seen_k"][X] = got["k"][X]
        ident = got["ident"][X] | friendly[X]
        seen["identified"][X] = ident
        seen["stage"][X] = np.where(ident, 4, np.where(got["cls"][X] & knows[X], 3, np.where(got["n"][X] >= 2, 2, 1)))


def light_delay(fleet, pic: dict, t: float, own: np.ndarray, seen: dict) -> None:
    """Every ship not the player's own, where she was when the light that reaches the nearest of the
    player's own ships at t left her."""
    n = len(own)
    r = pic["r"][:n]
    ok = np.isfinite(r).all(axis=1)
    obs, tgt = np.flatnonzero(own & ok), np.flatnonzero(~own & ok)
    if not len(obs) or not len(tgt):
        return
    O = r[obs]

    def nearest(P):
        D = np.linalg.norm(P[:, None, :] - O[None, :, :], axis=2)
        k = np.argmin(D, axis=1)
        return D[np.arange(len(P)), k], k

    d, _ = nearest(r[tgt])
    for _ in range(2):                                   # (a ship moves metres while her light crosses: twice is plenty)
        te = t - d / C
        then = fleet.past(te, tgt)
        d, k = nearest(then["r"])
    for name, val in then.items():
        pic[name][tgt] = val
    toward = O[k] - then["r"]
    toward /= np.maximum(np.linalg.norm(toward, axis=1, keepdims=True), 1e-9)
    c, sig = fleet.c, fleet.signature
    seen["seen_s"][tgt] = t - te
    seen["sig_w"][tgt] = (sig.plume(then["thrust"], c.ve[tgt], then["dir"], toward)
                          + sig.radiators(then["cold"], then["heat"], c.quiet[tgt])
                          + fleet.sensors.emit[tgt] * fleet.pinging(t)[tgt])
