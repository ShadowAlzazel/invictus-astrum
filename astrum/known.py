"""What a side takes the ships it fights for, by what it sees of them (docs/COMBAT.md)."""
from __future__ import annotations

import math
from bisect import bisect_left, bisect_right
from dataclasses import dataclass

import numpy as np

from .armoury import num
from .constants import C
from .detect import SAMPLE_S
from .relay import relay

SILENT, WRECK, DESTROYED = 1, 2, 3          # as the map's harm: systems.HARM


@dataclass(frozen=True)
class Signs:
    """How long a side watches before it believes ([detection] in data/ships/rules.toml)."""
    dark_s: float
    silent_s: float
    silent_for_s: float
    flash_m: float
    by_sight: bool

    @classmethod
    def of(cls, fleet) -> "Signs":
        d = getattr(getattr(getattr(fleet, "registry", None), "rules", None), "detection", None) or {}
        get = lambda k, x: x if num(d, k) is None else num(d, k)
        return cls(get("dark_s", 120.0), get("silent_s", 120.0), get("silent_for_s", 1800.0), get("flash_km", 100000.0) * 1e3, bool(d.get("by_sight", True)))


def lag_s(fleet, t: float, seen: dict, relayed: bool) -> np.ndarray:
    """How old what is seen of each ship is when it is known: her light's crossing, and its relay to the
    flagship for the side's own picture (a CAPTAIN goes by what the ships there see)."""
    k = seen["seen_k"]
    light = fleet.t0 + k * SAMPLE_S - (t - seen["seen_s"])
    return np.nan_to_num(np.where(k >= 0, np.maximum(light, 0.0) + (np.nan_to_num(seen["relay_s"]) if relayed else 0.0), 0.0))


def known(fleet, view: str, own: np.ndarray, t: float, lag: np.ndarray, relayed: bool) -> np.ndarray:
    """What the side takes each ship not its own for at t: 0 in the fight, SILENT, WRECK, DESTROYED."""
    out = np.zeros(len(own), dtype=np.int8)
    B, signs = fleet.combat, Signs.of(fleet)
    if not signs.by_sight:
        n = len(own)
        out[B.disarmed_rows(fleet, n)] = SILENT
        out[B.out_rows(fleet, n)] = WRECK
        out[B.destroyed_rows(fleet, n)] = DESTROYED
        out[own] = 0
        return out
    for j, shots in B.struck.items():
        if j >= len(own) or own[j]:
            continue
        then = t - float(lag[j])
        if j in B.blown and _flash(fleet, view, own, j, signs.flash_m, relayed) <= t:
            out[j] = DESTROYED
        elif _hit(shots, own, -math.inf, then - signs.dark_s) and _dark(fleet, j, then - signs.dark_s, then):
            out[j] = WRECK
        else:
            began, until = B.fired_last(j, then)             # (one that has not fired yet may only be waiting to)
            since = max(began, then - signs.silent_for_s)
            if math.isfinite(began) and until <= then - signs.silent_s and \
                    _hit(shots, own, since, then - signs.silent_s, B.reach_km[j]):
                out[j] = SILENT
    for j, at in B.systems.yielded.items():                  # (she says so herself, in clear)
        if j < len(own) and not own[j] and at <= t - float(lag[j]):
            out[j] = max(out[j], WRECK)
    return out


def _hit(shots: list, own: np.ndarray, a: float, b: float, within_km: float = math.inf) -> bool:
    """Whether a shot of the side's struck her in [a, b], from no farther than within_km."""
    lo, hi = bisect_left(shots, a, key=_t), bisect_right(shots, b, key=_t)
    return any(own[e.ship] and e.result["range_km"] <= within_km for e in shots[lo:hi])


def _dark(fleet, j: int, a: float, b: float) -> bool:
    """No plume, no ping, no shot and her wings cold, all of [a, b]."""
    tl = fleet.timeline
    if tl is None or tl.lo is None or fleet.combat.fired_last(j, b)[1] > a:
        return False
    k0, k1 = math.ceil((a - fleet.t0) / SAMPLE_S - 1e-9), math.floor((b - fleet.t0) / SAMPLE_S + 1e-9)
    if k0 < tl.lo or k1 > tl.hi or k1 < k0:
        return False
    gone = fleet.combat.systems.gone.get(j, (math.inf,))[0]
    for k in range(k0, k1 + 1):
        s, at = tl.slot(k), fleet.t0 + k * SAMPLE_S
        if tl.thrust[s, j] > 0 or (tl.cold[s, j] <= 0.5 and at < gone):
            return False
        if fleet.sensors.view(k).emit[j] > 0 and fleet.pinging(at)[j]:
            return False
    return True


def _flash(fleet, view: str, own: np.ndarray, j: int, flash_m: float, relayed: bool) -> float:
    """When the side knows of the flash of her end, by its ship near her that saw it first (none near: never)."""
    B, key = fleet.combat, (view, j, relayed)
    got = B.flashes.get(key)
    if got is None:
        at, tl = B.blown[j], fleet.timeline
        k = math.floor((at - fleet.t0) / SAMPLE_S + 1e-9)        # (the minute before: the fleet may be flown past it in part only)
        r = tl.r[tl.slot(k), :len(own)] + tl.v[tl.slot(k), :len(own)] * (at - tl.time(k))
        d = np.linalg.norm(r - r[j], axis=1)
        late = relay(fleet, view, own).delays(r) if relayed else np.zeros(len(own))
        near = own & (d <= flash_m)
        got = B.flashes[key] = at + float(np.min(d[near] / C + np.nan_to_num(late[near]))) if near.any() else math.inf
    return got


def _t(e) -> float:
    return e.t
