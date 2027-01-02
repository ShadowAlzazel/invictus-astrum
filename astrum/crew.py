"""A ship's crew under a beam: who is down, by when (docs/COMBAT.md)."""
from __future__ import annotations

import math
from bisect import insort

KEYS = {"strength": (0.0, math.inf), "fluence_mjm2": (0.0, math.inf), "fade_s": (0.0, math.inf), "out_at": (0.0, 1.0)}


def struck(r: dict, hull, strength: float) -> float:
    """The share of those standing that a salvo's channels on her citadel take (r: salvo.fire's): each
    the people inside its streak, which lies any way across her (est.: her citadel as a disc of its size)."""
    if strength <= 0.0:
        return 0.0
    a = math.radians(r.get("off_bow_deg", 90.0))
    B = hull.citadel_beam_m
    area = math.pi / 4 * B * math.hypot(hull.citadel_m * math.sin(a), B * math.cos(a))
    edge = math.sqrt(area / math.pi)
    one = min(1.0, strength * math.pi * min(r["spot_m"][0], edge) * min(r["spot_m"][1], edge) / area)
    return 1.0 - (1.0 - one) ** r["citadel"]


class Crews:
    """A fleet's crews, by row: when each was struck, and what share of those standing it took."""

    def __init__(self, fade_s: float):
        self.fade_s = fade_s
        self.hits: dict[int, list[tuple[float, float]]] = {}
        self.standing: dict[int, float] = {}              # once all those struck so far have dropped

    def strike(self, i: int, t: float, share: float) -> None:
        if share > 0.0:
            insort(self.hits.setdefault(i, []), (t, share))
            self.standing[i] = self.standing.get(i, 1.0) * (1.0 - share)

    def down(self, i: int, t: float) -> float:
        """The share of her crew down at t."""
        left, down = 1.0, 0.0
        for at, share in self.hits.get(i, ()):
            if at > t:
                break
            down += left * share * (min(1.0, (t - at) / self.fade_s) if self.fade_s > 0 else 1.0)
            left *= 1.0 - share
        return down

    def forget(self, t: float, rows=None) -> None:
        """Struck from t on: not yet (it is flown again)."""
        for i, got in self.hits.items():
            if rows is None or i in rows:
                got[:] = [x for x in got if x[0] < t - 1e-9]
                self.standing[i] = math.prod(1.0 - share for _, share in got)
