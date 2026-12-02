"""Bullseyes: each player's own reference for azimuth, elevation and range."""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from .frames import ECLIPTIC_J2000, GALACTIC, basis, basis_many, from_aer, pole_frame, rot_z, to_aer, unit
from .model import StellarSystem

DEFAULT_ID = "system"


class BullseyeError(ValueError):
    pass


@dataclass(frozen=True)
class Bullseye:
    id: str
    name: str
    system: str
    origin: dict = field(default_factory=dict)
    up: object = "system"
    ref: object = "system"
    roll_deg: float = 0.0
    owner: str = ""

    def spec(self) -> dict:
        """As players.toml (and bullseyes.toml) has it."""
        return {"id": self.id, "name": self.name, "system": self.system, "origin": dict(self.origin),
                "up": self.up, "ref": self.ref, "roll_deg": self.roll_deg}

    @staticmethod
    def default(system: StellarSystem) -> "Bullseye":
        return Bullseye(DEFAULT_ID, f"{system.name} centre", system.id, {"body": system.root})


@dataclass(frozen=True)
class Resolved:
    """A bullseye at one instant."""
    id: str
    origin: np.ndarray
    axes: np.ndarray

    def aer(self, x) -> tuple[float, float, float]:
        """System-frame point -> (bearing, elevation, range)."""
        return to_aer(self.axes.T @ (np.asarray(x, dtype=float) - self.origin))

    def point(self, bearing: float, elevation: float, rng: float) -> np.ndarray:
        return self.origin + self.axes @ from_aer(bearing, elevation, rng)

    def as_dict(self) -> dict:
        return {"id": self.id, "origin": self.origin.tolist(), "axes": self.axes.T.tolist()}


def _icrs_dir(system: StellarSystem, v_icrs: np.ndarray, what: str) -> np.ndarray:
    T = system.frame.to_icrs
    if T is None:
        raise BullseyeError(f"'{what}' needs {system.name} tied to the sky; its orientation is unknown")
    return T.T @ v_icrs


def _direction(system: StellarSystem, spec, positions, origin, what: str) -> np.ndarray:
    if isinstance(spec, (list, tuple)):
        return unit(spec)
    if spec == "system":
        return np.array([0.0, 0.0, 1.0]) if what == "up" else np.array([1.0, 0.0, 0.0])
    if spec == "ecliptic":
        return _icrs_dir(system, ECLIPTIC_J2000[:, 2], spec)
    if spec == "vernal-equinox":
        return _icrs_dir(system, ECLIPTIC_J2000[:, 0], spec)
    if spec == "galactic":
        return _icrs_dir(system, GALACTIC[:, 2], spec)
    if spec == "galactic-centre":
        return _icrs_dir(system, GALACTIC[:, 0], spec)
    if spec == "icrs":
        return _icrs_dir(system, np.array([0.0, 0.0, 1.0]), spec)
    if isinstance(spec, str) and spec.startswith("pole:"):
        bid = spec[5:]
        if bid not in system.bodies:
            raise BullseyeError(f"no body {bid!r} in {system.name}")
        b, T = system.bodies[bid], system.frame.to_icrs
        if not b.pole or T is None:
            return np.array([0.0, 0.0, 1.0])
        return T.T @ pole_frame(*b.pole)[:, 2]
    if isinstance(spec, str) and spec.startswith("toward:"):
        bid = spec[7:]
        if bid not in positions:
            raise BullseyeError(f"no body {bid!r} in {system.name}")
        return unit(positions[bid] - origin)
    raise BullseyeError(f"unknown direction {spec!r} for {what}")


def resolve(system: StellarSystem, b: Bullseye, positions: dict[str, np.ndarray],
            others: dict[str, "Bullseye"] | None = None, _depth: int = 0) -> Resolved:
    if _depth > 8:
        raise BullseyeError(f"bullseye {b.id!r}: origins refer to each other in a loop")
    o = b.origin or {"body": system.root}
    if "body" in o:
        if o["body"] not in positions:
            raise BullseyeError(f"bullseye {b.id!r}: no body {o['body']!r} in {system.name}")
        origin = positions[o["body"]] + np.asarray(o.get("offset_km", (0, 0, 0)), dtype=float) * 1e3
    elif "xyz_km" in o:
        origin = np.asarray(o["xyz_km"], dtype=float) * 1e3
    elif "aer" in o:
        src_id = o.get("from", DEFAULT_ID)
        src = Bullseye.default(system) if src_id == DEFAULT_ID else (others or {}).get(src_id)
        if src is None:
            raise BullseyeError(f"bullseye {b.id!r}: origin is placed from unknown bullseye {src_id!r}")
        az, el, rng = o["aer"]
        origin = resolve(system, src, positions, others, _depth + 1).point(math.radians(az), math.radians(el), rng * 1e3)
    else:
        raise BullseyeError(f"bullseye {b.id!r}: origin needs body, xyz_km or aer")

    # axes from fixed directions (not toward a body) are the same at every moment: worked out once
    fixed = not any(isinstance(x, str) and x.startswith("toward:") for x in (b.up, b.ref))
    key = (id(system), b.id, str(b.up), str(b.ref), b.roll_deg)
    axes = _FIXED_AXES.get(key) if fixed else None
    if axes is None:
        up = _direction(system, b.up, positions, origin, "up")
        ref = _direction(system, b.ref, positions, origin, "ref")
        if abs(float(np.dot(unit(ref), up))) > 0.999:
            raise BullseyeError(f"bullseye {b.id!r}: 000 is parallel to Eve; choose another reference")
        axes = basis(ref, up) @ rot_z(-math.radians(b.roll_deg))
        if fixed:
            if len(_FIXED_AXES) > 1024:
                _FIXED_AXES.clear()
            _FIXED_AXES[key] = axes
    return Resolved(b.id, origin, axes)


_FIXED_AXES: dict[tuple, np.ndarray] = {}


def resolve_many(system: StellarSystem, b: Bullseye, ids: list[str], P: np.ndarray,
                 others: dict[str, "Bullseye"] | None = None, _depth: int = 0) -> tuple[np.ndarray, np.ndarray]:
    """resolve at many moments at once, from the bodies' positions then (P: T × len(ids) × 3)."""
    if _depth > 8:
        raise BullseyeError(f"bullseye {b.id!r}: origins refer to each other in a loop")
    col = {bid: k for k, bid in enumerate(ids)}
    body = lambda bid: P[:, col[bid]] if bid in col else _no_body(system, b, bid)
    T = len(P)
    o = b.origin or {"body": system.root}
    if "body" in o:
        origin = body(o["body"]) + np.asarray(o.get("offset_km", (0, 0, 0)), dtype=float) * 1e3
    elif "xyz_km" in o:
        origin = np.broadcast_to(np.asarray(o["xyz_km"], dtype=float) * 1e3, (T, 3))
    elif "aer" in o:
        src_id = o.get("from", DEFAULT_ID)
        src = Bullseye.default(system) if src_id == DEFAULT_ID else (others or {}).get(src_id)
        if src is None:
            raise BullseyeError(f"bullseye {b.id!r}: origin is placed from unknown bullseye {src_id!r}")
        az, el, rng = o["aer"]
        O, A = resolve_many(system, src, ids, P, others, _depth + 1)
        origin = O + A @ from_aer(math.radians(az), math.radians(el), rng * 1e3)
    else:
        raise BullseyeError(f"bullseye {b.id!r}: origin needs body, xyz_km or aer")
    toward = [x[7:] for x in (b.up, b.ref) if isinstance(x, str) and x.startswith("toward:")]
    if not toward:
        first = {bid: P[0, k] for bid, k in col.items()}
        return origin, np.broadcast_to(resolve(system, b, first, others, _depth).axes, (T, 3, 3))
    dirs = []
    for spec, what in ((b.up, "up"), (b.ref, "ref")):
        if isinstance(spec, str) and spec.startswith("toward:"):
            d = body(spec[7:]) - origin
            dirs.append(d / np.linalg.norm(d, axis=-1, keepdims=True))
        else:
            dirs.append(np.broadcast_to(_direction(system, spec, {}, None, what), (T, 3)))
    up, ref = dirs
    if (np.abs(np.sum(ref * up, axis=-1)) > 0.999).any():
        raise BullseyeError(f"bullseye {b.id!r}: 000 is parallel to Eve; choose another reference")
    return origin, basis_many(ref, up) @ rot_z(-math.radians(b.roll_deg))


def _no_body(system: StellarSystem, b: Bullseye, bid: str):
    raise BullseyeError(f"bullseye {b.id!r}: no body {bid!r} in {system.name}")


def from_dict(d: dict, owner: str = "") -> Bullseye:
    known = {"id", "name", "system", "origin", "up", "ref", "roll_deg"}
    unknown = set(d) - known
    if unknown:
        raise BullseyeError(f"bullseye {d.get('id')!r}: unknown keys {sorted(unknown)}")
    return Bullseye(id=d["id"], name=d.get("name", d["id"]), system=d["system"], origin=d.get("origin", {}),
                    up=d.get("up", "system"), ref=d.get("ref", "system"), roll_deg=float(d.get("roll_deg", 0.0)),
                    owner=owner)
