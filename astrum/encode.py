"""The map's picture of the ships, made from the fleet's arrays."""
from __future__ import annotations

import json
import math

import numpy as np

from . import kernels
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
    a = np.ascontiguousarray(x, dtype=float)
    if kernels.HAVE_NUMBA:
        return kernels.sig6_flat(a.ravel()).reshape(a.shape)
    with np.errstate(divide="ignore", invalid="ignore"):
        mag = np.floor(np.log10(np.abs(np.where(np.isfinite(a) & (a != 0), a, 1.0))))
        scale = 10.0 ** (5 - mag)
        return np.where(np.isfinite(a), np.round(a * scale) / scale, a)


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


def _val1(a: np.ndarray, i: int):
    if a.ndim == 1:
        v = float(a[i])
        return v if math.isfinite(v) else None
    row = a[i].tolist()
    return [v if math.isfinite(v) else None for v in row]


def ship_columns(fleet, pic: dict, t: float, n: int, seen: dict | None = None,
                 quarters: np.ndarray | None = None, pinging: np.ndarray | None = None,
                 harm: np.ndarray | None = None) -> dict:
    """Every ship row's figures at t, from a picture of the rows (Timeline.at, or the rows now), as
    the player is shown them (seen: astrum/picture.py view)."""
    c = fleet.c
    rad_w = fleet.signature.radiators(pic["cold"][:n], pic["heat"][:n], c.quiet[:n])
    quarters = fleet.quarters_at(t)[:n] if quarters is None else quarters
    pinging = fleet.pinging(t)[:n] if pinging is None else pinging
    if kernels.HAVE_NUMBA:
        dummy = np.empty(0)
        S, G, vel, aim, burning, eta_flown, cold_out = kernels.ship_figures(
            n, float(t), float(G0), int(FREE),
            c.dry[:n], c.pmax[:n], c.fmax[:n], c.ve[:n], c.store[:n], c.quiet[:n], c.coldt[:n],
            pic["prop"][:n], pic["dvs"][:n], pic["thrust"][:n], pic["heat"][:n], pic["cold"][:n],
            rad_w, quarters,
            pic["v"][:n], pic["r"][:n], pic["lead"][:n], pic["mode"],
            pic["aim"], pic["off"][:n], pic["arrive"], pic["eta1"], pic["rng"][:n], pic["gg"], pic["clos"],
            seen is not None,
            seen["seen_s"] if seen is not None else dummy,
            seen["sig_w"] if seen is not None else dummy,
            seen["relay_s"] if seen is not None else dummy,
        )
        cols = {k: S[i] for i, k in enumerate(SCALARS)}
        cols["burning"] = burning
        cols["active"] = pinging
        cols["velocity_kms"] = vel
        cols["dir"] = np.round(pic["dir"][:n], 4)
        cols["mode"] = pic["mode"][:n]
        cols["goal_on"] = pic["goal"][:n]
        cols["g"], cols["eta_s"], cols["range_km"], cols["closing_kms"] = G[0], G[1], G[2], G[3]
        cols["aim_km"] = np.round(aim / 1e3, 3)
        cols["eta_flown"] = eta_flown
        cols["mver"] = pic["mver"][:n]
        cols["cold"] = cold_out
    else:
        dry, pmax, fmax, ve = c.dry[:n], c.pmax[:n], c.fmax[:n], c.ve[:n]
        prop, thrust = pic["prop"][:n], pic["thrust"][:n]
        m = dry + prop
        drive = (fmax > 0) & (ve > 0)
        has_p = pmax > 0
        store = c.store[:n]
        quiet = c.quiet[:n]
        heat = pic["heat"][:n]
        cold = pic["cold"][:n]
        coldt = c.coldt[:n]
        S = np.empty((len(SCALARS), n))
        with np.errstate(divide="ignore", invalid="ignore"):
            S[0] = m / 1e3
            S[1] = dry / 1e3
            S[2] = prop / 1e3
            S[3] = np.where(has_p, prop / np.where(has_p, pmax, 1.0), 0.0)
            S[4] = np.where(drive, ve * np.log(m / dry), 0.0) / 1e3
            S[5] = pic["dvs"][:n] / 1e3
            S[6] = np.where(drive, fmax / m, 0.0) / G0
            S[7] = thrust / m / G0
            S[8] = thrust / 1e6
            S[9] = 0.5 * thrust * ve / 1e15
            S[10] = rad_w / 1e6
            S[11] = np.where(store > 0, heat / store, np.nan)
            S[12] = np.where(coldt > 0, (store - heat) / np.where(quiet > 0, quiet, 1.0) / 3600, np.nan)
            if seen is not None:
                S[13] = seen["seen_s"]
                S[14] = seen["sig_w"]
                S[15] = seen["relay_s"]
            else:
                S[13:16] = np.nan
            S[16] = quarters
        S = sig6(S)
        cols = {k: S[i] for i, k in enumerate(SCALARS)}
        cols["burning"] = thrust > 0
        cols["active"] = pinging
        cols["velocity_kms"] = sig6(pic["v"][:n] / 1e3)
        cols["dir"] = np.round(pic["dir"][:n], 4)
        cols["mode"] = pic["mode"][:n]
        lead = pic["lead"][:n]
        alive = (lead >= 0) & (pic["mode"][np.maximum(lead, 0)] == FREE)
        src = np.where(alive, lead, np.arange(n))
        aim = np.where(alive[:, None], pic["aim"][src] + pic["off"][:n], pic["aim"][:n])
        arrive = pic["arrive"][src]
        eta = np.where(np.isfinite(arrive) & (arrive > t), arrive - t, pic["eta1"][src])
        with np.errstate(invalid="ignore"):
            rng = np.where(alive, np.linalg.norm(aim - pic["r"][:n], axis=1), pic["rng"][:n])
        cols["goal_on"] = pic["goal"][:n]
        G = np.empty((4, n))
        G[0], G[1], G[2], G[3] = pic["gg"][src], eta, rng / 1e3, pic["clos"][src] / 1e3
        G = sig6(G)
        cols["g"], cols["eta_s"], cols["range_km"], cols["closing_kms"] = G[0], G[1], G[2], G[3]
        cols["aim_km"] = np.round(aim / 1e3, 3)
        cols["eta_flown"] = np.isfinite(arrive)
        cols["mver"] = pic["mver"][:n]
        cols["cold"] = np.where(coldt > 0, (cold > 0.5).astype(float), np.nan)
    for k in ("shown", "identified", "lost"):
        cols[k] = seen[k] if seen else np.full(n, k != "lost")
    cols["harm"] = np.where(cols["shown"], fleet.combat.systems.harm_at(n, t) if harm is None else harm, 0)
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


_EMPTY_I32 = np.zeros(0, dtype=np.int32)
_EMPTY_F32 = np.zeros(0, dtype=np.float32)
_EMPTY_F32_3 = np.zeros((0, 3), dtype=np.float32)
_EMPTY_F64_3 = np.zeros((0, 3), dtype=np.float64)
_EMPTY_U8 = np.zeros(0, dtype=np.uint8)


def _diff(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    d = a != b
    if a.dtype.kind == "f" and d.any():
        d &= ~(np.isnan(a) & np.isnan(b))
    return d if a.ndim == 1 else d.any(axis=1)


_REST_BIN = ("burning", "active", "cold", "shown", "identified", "lost", "harm", "mode", "goal_on", "mver")
_REST_JSON = (*_REST_BIN, "dir", *GOAL_NOW)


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
        if full:
            ones = np.ones(n, dtype=bool)
            changed = {k: ones for k in cols}
            any_changed = n > 0
        else:
            new = np.fromiter((a is not None and a != b for a, b in zip(ids, prev_ids)), dtype=bool, count=n)
            has_new = bool(new.any())
            changed = {}
            any_changed = has_new
            for k, col in cols.items():
                d = _diff(col, prev[k])
                if has_new:
                    d |= new
                changed[k] = d
                if not any_changed and d.any():
                    any_changed = True
        out = {}
        if not any_changed:
            return out, full
        said = fleet.versions.said
        got: dict[int, dict] = {}
        as_columns = blocks is not None
        if as_columns:
            blocks += self._columns(cols, ids, changed, said)
        else:
            for k in FIGURES:
                at = np.flatnonzero(changed[k])
                if len(at):
                    vk = _values(cols[k][at])
                    for i, v in zip(at.tolist(), vk):
                        if ids[i] is not None:
                            got.setdefault(i, {})[k] = v
        rest = _REST_BIN if as_columns else _REST_JSON
        if full:
            rest_rows = range(n)
        else:
            mask = np.zeros(n, dtype=bool)
            for k in rest:
                mask |= changed[k]
            rest_rows = np.flatnonzero(mask).tolist()
        if rest_rows:
            burning, goal_on = cols["burning"].tolist(), cols["goal_on"].tolist()
            ch = {k: changed[k].tolist() for k in rest}
            for i in rest_rows:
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
                    vdir = _val1(cols["dir"], i)
                    d["dir"] = None if None in vdir else vdir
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
                    d["goal"] = None if g is None else g if as_columns else {**g, **self._goal_now(cols, i)}
                elif g is not None and not as_columns:
                    now = self._goal_now(cols, i, only={k for k in GOAL_NOW if ch[k][i]})
                    if now:
                        d["goal"] = now
        for i in sorted(got):
            if got[i]:
                out[ids[i]] = got[i]
        return out, full

    @staticmethod
    def _columns(cols: dict, ids: list, changed: dict, said) -> list:
        """The changed rows of each figure, her heading and her order's standing, and their values."""
        n = len(ids)
        named = np.fromiter((x is not None for x in ids), dtype=bool, count=n)
        all_named = bool(named.all())
        out = []
        for k in (*FIGURES, "dir"):
            ch = changed[k]
            col = cols[k]
            if not ch.any():
                out += [("@" + k, _EMPTY_I32), (k, _EMPTY_F32_3 if col.ndim == 2 else _EMPTY_F32)]
                continue
            at = np.flatnonzero(ch if all_named else (ch & named))
            vals = col[at].astype(np.float32, copy=False) if len(at) else (_EMPTY_F32_3 if col.ndim == 2 else _EMPTY_F32)
            out += [("@" + k, at.astype(np.int32)), (k, vals)]
        named_goal = cols["goal_on"] if all_named else (named & cols["goal_on"])
        if named_goal.any():
            mver = cols["mver"]
            given = [v for v in np.unique(mver[named_goal]).tolist() if (said[v] or {}).get("goal") is not None]
            has = named_goal & np.isin(mver, given) if given else None
        else:
            has = None
        has_any = has is not None and bool(has.any())
        whole = has & (changed["mver"] | changed["goal_on"]) if has_any else None
        whole_any = whole is not None and bool(whole.any())
        kinds = {"aim_km": (np.float64, _EMPTY_F64_3), "eta_flown": (np.uint8, _EMPTY_U8)}
        for k in GOAL_NOW:
            dt, empty = kinds.get(k, (np.float32, _EMPTY_F32))
            if not has_any or (not whole_any and not changed[k].any()):
                out += [("@goal." + k, _EMPTY_I32), ("goal." + k, empty)]
                continue
            mask = (whole | (has & changed[k])) if whole_any else (has & changed[k])
            at = np.flatnonzero(mask)
            vals = cols[k][at].astype(dt, copy=False) if len(at) else empty
            out += [("@goal." + k, at.astype(np.int32)), ("goal." + k, vals)]
        return out

    @staticmethod
    def _goal_now(cols: dict, i: int, only: set | None = None) -> dict:
        keys = only if only is not None else GOAL_NOW
        return {k: bool(cols["eta_flown"][i]) if k == "eta_flown" else _val1(cols[k], i) for k in keys}
