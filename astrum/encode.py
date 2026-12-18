"""The map's picture of the ships, made from the fleet's arrays."""
from __future__ import annotations

import json

import numpy as np

from .classis import FREE, STATION
from .entity import G0
from .picture import PRIVATE

SCALARS = ("mass_t", "dry_t", "propellant_t", "propellant_share", "dv_left_kms", "dv_spent_kms",
           "max_accel_g", "accel_g", "thrust_mn", "jet_pw", "glow_mw", "heat_share", "cold_left_h", "seen_s", "sig_w",
           "relay_s", "quarters")
GOAL_SCALARS = ("g", "eta_s", "range_km", "closing_kms")
FIGURES = (*SCALARS, "velocity_kms")             # a binary picture's ship figures, as columns (web/src/lib/picture.js)
GOAL_NOW = (*GOAL_SCALARS, "aim_km", "eta_flown")  # how her order stands now: in a binary picture, columns "goal.<key>"


def pack(head: dict, blocks: list) -> bytes:
    """A binary picture: its head's length, the head as JSON, then each block's numbers, 8-byte aligned."""
    text = json.dumps({**head, "blocks": [[k, a.dtype.str[1:], *a.shape] for k, a in blocks]}).encode()
    out = [len(text).to_bytes(4, "little"), text]
    size = 4 + len(text)
    for _, a in blocks:
        out.append(b"\0" * (-size % 8))
        size += -size % 8
        raw = np.ascontiguousarray(a).astype(a.dtype.newbyteorder("<"), copy=False).tobytes()
        out.append(raw)
        size += len(raw)
    return b"".join(out)


def sig6(x: np.ndarray) -> np.ndarray:
    """Six significant figures, every element at once."""
    x = np.asarray(x, dtype=float)
    with np.errstate(divide="ignore", invalid="ignore"):
        mag = np.floor(np.log10(np.abs(np.where(np.isfinite(x) & (x != 0), x, 1.0))))
        scale = 10.0 ** (5 - mag)
        return np.where(np.isfinite(x), np.round(x * scale) / scale, x)


def _values(a: np.ndarray) -> list:
    a = np.asarray(a, dtype=float)
    out = a.tolist()
    bad = ~np.isfinite(a)
    if bad.any():
        if a.ndim == 1:
            for i in np.flatnonzero(bad):
                out[i] = None
        else:
            for i, j in zip(*np.nonzero(bad)):
                out[i][j] = None
    return out


def ship_columns(fleet, pic: dict, t: float, n: int, seen: dict | None = None) -> dict:
    """Every ship row's figures at t, from a picture of the rows (Timeline.at, or the rows now), as
    the player is shown them (seen: astrum/picture.py view)."""
    c = fleet.c
    dry, pmax, fmax, ve = c.dry[:n], c.pmax[:n], c.fmax[:n], c.ve[:n]
    prop, thrust = pic["prop"][:n], pic["thrust"][:n]
    m = dry + prop
    drive = (fmax > 0) & (ve > 0)
    with np.errstate(divide="ignore", invalid="ignore"):
        cols = {
            "mass_t": m / 1e3, "dry_t": dry / 1e3, "propellant_t": prop / 1e3,
            "propellant_share": np.where(pmax > 0, prop / np.where(pmax > 0, pmax, 1.0), 0.0),
            "dv_left_kms": np.where(drive, ve * np.log(m / dry), 0.0) / 1e3, "dv_spent_kms": pic["dvs"][:n] / 1e3,
            "max_accel_g": np.where(drive, fmax / m, 0.0) / G0, "accel_g": thrust / m / G0,
            "thrust_mn": thrust / 1e6, "jet_pw": 0.5 * thrust * ve / 1e15,
            # her heat: what her wings shed now, her store, and how long she can still run cold
            "glow_mw": fleet.signature.radiators(pic["cold"][:n], pic["heat"][:n], c.quiet[:n]) / 1e6,
            "heat_share": np.where(c.store[:n] > 0, pic["heat"][:n] / c.store[:n], np.nan),
            "cold_left_h": np.where(c.coldt[:n] > 0, (c.store[:n] - pic["heat"][:n]) / np.where(c.quiet[:n] > 0, c.quiet[:n], 1.0) / 3600, np.nan),
            "seen_s": seen["seen_s"] if seen else np.full(n, np.nan),
            "sig_w": seen["sig_w"] if seen else np.full(n, np.nan),
            "relay_s": seen["relay_s"] if seen else np.full(n, np.nan),
            "quarters": fleet.quarters_at(t)[:n].astype(float),
        }
    cols = dict(zip(cols, sig6(np.array(list(cols.values())))))
    cols["burning"] = thrust > 0
    cols["active"] = fleet.pinging(t)[:n]
    cols["velocity_kms"] = sig6(pic["v"][:n] / 1e3)
    cols["dir"] = np.round(pic["dir"][:n], 4)
    cols["mode"] = pic["mode"][:n]
    # how each order stands: a ship in formation reads her lead's, aiming at its aim plus her offset
    lead = pic["lead"][:n]
    alive = (lead >= 0) & (pic["mode"][np.maximum(lead, 0)] == FREE)
    src = np.where(alive, lead, np.arange(n))
    aim = np.where(alive[:, None], pic["aim"][src] + pic["off"][:n], pic["aim"][:n])
    arrive = pic["arrive"][src]
    eta = np.where(np.isfinite(arrive) & (arrive > t), arrive - t, pic["eta1"][src])
    with np.errstate(invalid="ignore"):
        rng = np.where(alive, np.linalg.norm(aim - pic["r"][:n], axis=1), pic["rng"][:n])
    cols["goal_on"] = pic["goal"][:n]
    cols["g"], cols["eta_s"], cols["range_km"], cols["closing_kms"] = sig6(np.array([pic["gg"][src], eta, rng / 1e3, pic["clos"][src] / 1e3]))
    cols["aim_km"] = np.round(aim / 1e3, 3)
    cols["eta_flown"] = np.isfinite(arrive)
    cols["mver"] = pic["mver"][:n]
    cols["cold"] = np.where(c.coldt[:n] > 0, (pic["cold"][:n] > 0.5).astype(float), np.nan)
    for k in ("shown", "identified", "lost"):
        cols[k] = seen[k] if seen else np.full(n, k != "lost")
    cols["harm"] = np.where(cols["shown"], fleet.combat.systems.harm_at(n, t), 0)
    old = seen["old"] if seen else np.zeros(n, dtype=bool)
    if old.any():
        cols["active"] = cols["active"] & ~old
        cols["glow_mw"] = np.where(old, np.nan, cols["glow_mw"])
    hidden = seen["hidden"] if seen else np.zeros(n, dtype=bool)
    if hidden.any():
        for k in PRIVATE:
            cols[k] = np.where(hidden, np.nan, cols[k])
        cols["goal_on"] = cols["goal_on"] & ~hidden
        cols["dir"] = np.where(hidden[:, None], np.nan, cols["dir"])
        cols["mver"] = np.where(hidden, 0, cols["mver"])
    return cols


def _same(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    eq = (a == b) | (np.isnan(a) & np.isnan(b)) if a.dtype.kind == "f" else (a == b)
    return eq.reshape(len(a), -1).all(axis=1)


class ShipEncoder:
    """What one connection has been sent, and the changes since."""

    def __init__(self):
        self.key = None
        self.prev: dict | None = None
        self.names: list | None = None
        self.tracks: dict | None = None                # the side's tracks, as last sent (astrum/simhost.py)
        self.ship_ids: list | None = None              # a binary picture's rows and contacts, as last sent
        self.contact_ids: list | None = None

    def encode(self, fleet, cols: dict, ids: list, key, alias: dict | None = None, blocks: list | None = None) -> tuple[dict, bool]:
        """{ship id: figures} to send, and whether it is everything (full); given blocks, the FIGURES,
        her heading and how her order stands go there as columns (the changed rows, then their
        values), and not in the dicts."""
        full = key != self.key or self.prev is None or len(self.prev["mode"]) != len(ids)
        prev, prev_ids, self.key, self.prev, self.names = self.prev, self.names, key, cols, list(ids)
        n = len(ids)
        changed = {k: np.ones(n, dtype=bool) for k in cols} if full else \
            {k: ~_same(np.asarray(cols[k]), np.asarray(prev[k])) for k in cols}
        if not full:
            new = np.array([a is not None and a != b for a, b in zip(ids, prev_ids)], dtype=bool)
            if new.any():
                for k in changed:
                    changed[k] |= new
        out = {}
        said = fleet.versions.said
        rows = np.flatnonzero(np.logical_or.reduce([changed[k] for k in cols]))
        if not len(rows):
            return out, full
        got: dict[int, dict] = {}
        as_columns = blocks is not None
        if as_columns:
            blocks += self._columns(cols, ids, changed, said)
        val = {} if as_columns else {k: _values(cols[k]) for k in (*FIGURES, *GOAL_SCALARS, "aim_km", "dir")}
        for k in () if as_columns else FIGURES:
            vk = val[k]
            for i in np.flatnonzero(changed[k]).tolist():
                if ids[i] is not None:
                    got.setdefault(i, {})[k] = vk[i]
        rest = [k for k in cols if k not in FIGURES and not (as_columns and (k == "dir" or k in GOAL_NOW))]
        ch = {k: changed[k].tolist() for k in rest}
        burning, goal_on = cols["burning"].tolist(), cols["goal_on"].tolist()
        for i in np.flatnonzero(np.logical_or.reduce([changed[k] for k in rest])).tolist():
            if ids[i] is None:
                continue
            d = got.setdefault(i, {})
            if ch["burning"][i]:
                d["burning"] = burning[i]
            if ch["active"][i]:
                d["active"] = bool(cols["active"][i])
            if ch["cold"][i]:
                d["cold"] = None if np.isnan(cols["cold"][i]) else bool(cols["cold"][i])
            for k in ("shown", "identified", "lost"):
                if ch[k][i]:
                    d[k] = bool(cols[k][i])
            if ch["harm"][i]:
                d["harm"] = int(cols["harm"][i])
            if not as_columns and ch["dir"][i]:
                d["dir"] = None if None in val["dir"][i] else val["dir"][i]
            st = said[int(cols["mver"][i])] or {}
            static = ch["mver"][i]
            if ch["mode"][i] or static:
                d["mode"] = "free" if cols["mode"][i] != STATION else "orbit" if st.get("orbit_of") else "station"
            if static or ch["goal_on"][i]:
                d["load"] = st.get("load")
                d["burn"] = st.get("burn") if burning[i] else None
                d["station_at"] = st.get("station_at")
                d["orbit_of"] = st.get("orbit_of")
            elif ch["burning"][i]:
                d["burn"] = st.get("burn") if burning[i] else None
            g = st.get("goal") if goal_on[i] else None
            tg = (g or {}).get("target")
            if alias and isinstance(tg, dict) and tg.get("unit") in alias:
                g = {**g, "target": {**tg, "unit": alias[tg["unit"]]}}
            if static or ch["goal_on"][i]:
                d["goal"] = None if g is None else g if as_columns else {**g, **self._goal_now(cols, val, i)}
            elif g is not None and not as_columns:
                now = self._goal_now(cols, val, i, only={k for k in ("g", "eta_s", "range_km", "closing_kms", "aim_km", "eta_flown") if ch[k][i]})
                if now:
                    d["goal"] = now
        for i in sorted(got):
            if got[i]:
                out[ids[i]] = got[i]
        return out, full

    @staticmethod
    def _columns(cols: dict, ids: list, changed: dict, said) -> list:
        """The changed rows of each figure, her heading and her order's standing, and their values."""
        named = np.array([x is not None for x in ids], dtype=bool)
        out = []
        for k in (*FIGURES, "dir"):
            at = np.flatnonzero(changed[k] & named)
            out += [("@" + k, at.astype(np.int32)), (k, np.asarray(cols[k], dtype=float)[at].astype(np.float32))]
        mver = np.asarray(cols["mver"])
        given = [v for v in np.unique(mver[named & cols["goal_on"]]).tolist() if (said[v] or {}).get("goal") is not None]
        has = named & cols["goal_on"] & np.isin(mver, given)
        whole = has & (changed["mver"] | changed["goal_on"])
        kinds = {"aim_km": np.float64, "eta_flown": np.uint8}
        for k in GOAL_NOW:
            at = np.flatnonzero(whole | (has & changed[k]))
            out += [("@goal." + k, at.astype(np.int32)), ("goal." + k, np.asarray(cols[k])[at].astype(kinds.get(k, np.float32)))]
        return out

    @staticmethod
    def _goal_now(cols: dict, val: dict, i: int, only: set | None = None) -> dict:
        keys = only if only is not None else {"g", "eta_s", "range_km", "closing_kms", "aim_km", "eta_flown"}
        return {k: bool(cols["eta_flown"][i]) if k == "eta_flown" else val[k][i] for k in keys}
