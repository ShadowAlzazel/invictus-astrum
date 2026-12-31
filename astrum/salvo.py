"""A stack's salvo: where its channels land on a target, and how many hit (docs/COMBAT.md)."""
from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass

import numpy as np

from .kernels import jit

I_A = 17.0                    # kA, the Alfvén current
BRHO = 3.336                  # T·m of magnetic rigidity per GeV/c
GAMMA_PER_GEV = 1957.0        # electron


@dataclass(frozen=True)
class Stack:
    """What a salvo needs of a stack."""
    channels: int
    gev: float
    current_ka: float
    spread: float             # δ, as a fraction
    aperture_m: float
    pulse_mj: float
    cycle_s: float
    trim_deg: float


@dataclass(frozen=True)
class Hull:
    """A target as a salvo sees her."""
    length_m: float
    beam_m: float
    folded_m: float
    citadel_m: float
    citadel_beam_m: float


@jit
def _F(W: float) -> float:
    term, total, n = W, W, 0
    while term > 1e-17 * total:
        n += 1
        term *= W * W / n
        total += term / (2 * n + 1)
    return total


@jit
def _envelope(R: float, K: float, r0: float) -> float:
    T = R / (r0 * math.sqrt(2.0 / K))
    W = max(T, 1e-12)
    if T > 1.0:                                            # (from F's far side: e^(W²)/2W)
        for _ in range(3):
            W = math.sqrt(math.log(2.0 * T * max(W, 1.0)))
    while _F(W) < T:
        W *= 1.05
    for _ in range(60):
        step = (_F(W) - T) / math.exp(W * W)
        W -= step
        if step < 1e-13 * W:
            break
    return r0 * math.exp(W * W)


@jit
def _count_hits(miss, chan, ox: float, oy: float, A: float, B: float, Ac: float, Bc: float):
    S, N = chan.shape[0], chan.shape[1]
    invA = 1.0 / (A if A > 1e-9 else 1e-9)
    invB = 1.0 / (B if B > 1e-9 else 1e-9)
    invAc = 1.0 / (Ac if Ac > 1e-9 else 1e-9)
    invBc = 1.0 / (Bc if Bc > 1e-9 else 1e-9)
    hits_each = np.empty(S, dtype=np.int64)
    tot_h = 0
    tot_c = 0
    for s in range(S):
        mx = miss[s, 0, 0] - ox
        my = miss[s, 0, 1] - oy
        h = 0
        c = 0
        for k in range(N):
            lx = mx + chan[s, k, 0]
            ly = my + chan[s, k, 1]
            u = lx * invA
            v = ly * invB
            if u * u + v * v <= 1.0:
                h += 1
            uc = lx * invAc
            vc = ly * invBc
            if uc * uc + vc * vc <= 1.0:
                c += 1
        hits_each[s] = h
        tot_h += h
        tot_c += c
    return tot_h, tot_c, hits_each


def spot(st: Stack, range_m: float, field_t: float, muzzle_share: float) -> tuple[float, float]:
    """One channel's spot at range."""
    gamma = st.gev * GAMMA_PER_GEV
    K = 2.0 * st.current_ka / (I_A * gamma ** 3)
    r0 = muzzle_share * st.aperture_m
    b = _envelope(range_m, K, r0)
    sagitta = range_m * range_m * field_t / (2.0 * BRHO * st.gev)
    return math.hypot(st.spread / math.sqrt(3.0) * sagitta, b), b


def presented(h: Hull, axis, los, folded: bool, k: float) -> tuple[float, float, float, float]:
    """Her presented size seen along los (unit, shooter to her) with her hull along axis."""
    ax, ay, az = float(axis[0]), float(axis[1]), float(axis[2])
    if math.isfinite(ax) and math.isfinite(ay) and math.isfinite(az) and ax * ax + ay * ay + az * az > 0.25:
        c = abs(ax * float(los[0]) + ay * float(los[1]) + az * float(los[2]))
    else:
        c = 0.0
    s = math.sqrt(max(0.0, 1.0 - c * c))
    beam = h.folded_m if folded and h.folded_m else h.beam_m
    hk = 0.5 * k
    return (hk * math.sqrt((h.length_m * s) ** 2 + (beam * c) ** 2), hk * beam,
            hk * math.sqrt((h.citadel_m * s) ** 2 + (h.citadel_beam_m * c) ** 2), hk * h.citadel_beam_m)


def offset(at, aim, axis, los) -> tuple[float, float]:
    """Where she is from the point aimed at, on her silhouette's axes (m)."""
    atx, aty, atz = float(at[0]), float(at[1]), float(at[2])
    amx, amy, amz = float(aim[0]), float(aim[1]), float(aim[2])
    dot_a = atx * amx + aty * amy + atz * amz
    ox, oy, oz = atx - dot_a * amx, aty - dot_a * amy, atz - dot_a * amz
    lx, ly, lz = float(los[0]), float(los[1]), float(los[2])
    ax, ay, az = float(axis[0]), float(axis[1]), float(axis[2])
    if math.isfinite(ax) and math.isfinite(ay) and math.isfinite(az):
        dl = ax * lx + ay * ly + az * lz
        e1x, e1y, e1z = ax - dl * lx, ay - dl * ly, az - dl * lz
    else:
        e1x = e1y = e1z = 0.0
    n1 = math.sqrt(e1x * e1x + e1y * e1y + e1z * e1z)
    if n1 < 1e-6:
        if abs(lz) < 0.9:                                  # los × [0, 0, 1]
            e1x, e1y, e1z = ly, -lx, 0.0
        else:                                              # los × [1, 0, 0]
            e1x, e1y, e1z = 0.0, lz, -ly
        n1 = math.sqrt(e1x * e1x + e1y * e1y + e1z * e1z)
    e1x, e1y, e1z = e1x / n1, e1y / n1, e1z / n1
    e2x, e2y, e2z = ly * e1z - lz * e1y, lz * e1x - lx * e1z, lx * e1y - ly * e1x
    return (ox * e1x + oy * e1y + oz * e1z, ox * e2x + oy * e2y + oz * e2z)


def seed(*parts) -> int:
    """A salvo's own draw: the same shot, flown again, lands the same."""
    return int.from_bytes(hashlib.blake2b("|".join(str(p) for p in parts).encode(), digest_size=8).digest(), "little")


def fire(st: Stack, n: int, range_m: float, aim_urad: float, sizes: tuple, rules: dict, rng: np.random.Generator,
         off=(0.0, 0.0), salvos: int = 1) -> dict:
    """Salvos of n channels at range (several: the cycles of a merged tick, each its own aim error)."""
    A, B, Ac, Bc = sizes
    ox, oy = float(off[0]), float(off[1])
    sigma_p = aim_urad * 1e-6 * range_m / math.sqrt(8.0)
    sigma_c = float(rules.get("stack_rating_urad", 0.3)) * 1e-6 * range_m
    miss = rng.normal(0.0, sigma_p, (salvos, 1, 2))
    chan = rng.normal(0.0, sigma_c, (salvos, n, 2))
    tot_h, tot_c, hits_each = _count_hits(miss, chan, ox, oy, A, B, Ac, Bc)
    a, b = spot(st, range_m, float(rules.get("field_nt", 5.0)) * 1e-9, float(rules.get("muzzle_share", 0.25)))
    size = 2.0 * math.sqrt(A * B)
    return {"channels": n * salvos, "salvos": salvos, "range_km": range_m / 1e3,
            "miss_m": math.hypot(float(miss[0, 0, 0]) - ox, float(miss[0, 0, 1]) - oy),
            "off_m": math.hypot(ox, oy), "hits": int(tot_h), "citadel": int(tot_c), "hits_each": hits_each.tolist(),
            "spot_m": [a, b], "pulse_mj": st.pulse_mj, "fluence_mjm2": st.pulse_mj / (math.pi * a * b),
            "presented_m": size, "p_hit": 1.0 - math.exp(-(size / max(aim_urad * 1e-6 * range_m, 1e-9)) ** 2)}
