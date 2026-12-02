"""Light on a target: an optical battery's dwell (docs/COMBAT.md)."""
from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass(frozen=True)
class Optic:
    """What a dwell needs of an optical battery."""
    apertures: int
    aperture_m: float
    power_mw: float               # each aperture's
    dazzle_km: float | None


def dwell(op: Optic, range_m: float, aim_urad: float, dwell_s: float, rules: dict) -> dict:
    """The battery held on a target at range for dwell_s."""
    lam = float(rules.get("wavelength_um", 1.03)) * 1e-6
    d = 2.44 * lam * range_m / op.aperture_m
    err = aim_urad * 1e-6 * range_m
    P = op.apertures * op.power_mw * 1e6
    held = P / (math.pi / 4 * d * d)
    hull = P / (math.pi / 4 * max(d, err) ** 2)
    held_mj, hull_mj = held * dwell_s / 1e6, hull * dwell_s / 1e6
    th = rules.get("threshold") or {}
    effects = [k for k in ("mane", "radiator", "mast") if held_mj >= float(th.get(k + "_mjm2", math.inf))]
    if hull >= float(th.get("ir_window_wm2", math.inf)):
        effects.append("ir-window")                       # a thermal-infrared window heated blind while held: open loop (§6.7.3)
    if hull >= float(th.get("window_crack_wm2", math.inf)):
        effects.append("window-cracked")
    if op.dazzle_km and range_m <= op.dazzle_km * 1e3:
        effects.append("dazzle")
    return {"apertures": op.apertures, "range_km": range_m / 1e3, "dwell_s": dwell_s, "spot_m": d, "aim_m": err,
            "held_wm2": held, "hull_wm2": hull, "held_mjm2": held_mj, "hull_mjm2": hull_mj,
            "energy_mj": P * dwell_s / 1e6, "effects": effects}
