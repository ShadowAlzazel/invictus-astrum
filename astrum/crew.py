"""A ship's crew under a beam: who is down, by when (docs/COMBAT.md)."""
from __future__ import annotations

import math
from bisect import insort

KEYS = {"strength": (0.0, math.inf), "minerva": (0.0, 1.0), "minerva_reached": (0.0, 1.0), "fluence_mjm2": (0.0, math.inf), "fade_s": (0.0, math.inf), "out_at": (0.0, 1.0)}


def strength_of(men: dict, rate: str | None) -> float:
    """How hard a streak bites a ship of this rate ([rules.damage.crew] strength)."""
    k = men.get("strength")
    k = k.get(rate or "", k.get("default", k.get("value", 0.0))) if isinstance(k, dict) else k
    return float(k or 0.0)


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
    """A fleet's crews, by row: when each was struck, what share of those standing it took, and when
    it took her MINERVA (minerva: her part of what the crew is worth to the ship; reached: how often a
    streak that takes one of them in her place takes her, in her soup)."""

    def __init__(self, fade_s: float, minerva: float = 0.0, reached: float = 1.0):
        self.fade_s, self.minerva, self.reached = fade_s, minerva, reached
        self.hits: dict[int, list[tuple[float, float]]] = {}
        self.standing: dict[int, float] = {}              # once all those struck so far have dropped
        self.pilot: dict[int, list[tuple[float, float]]] = {}      # her MINERVA struck: when, and when she drops

    def strike(self, i: int, t: float, share: float, rng=None) -> None:
        """A salvo takes a share of them; rng: the draw of whether her MINERVA is among them, and of when she drops."""
        if share <= 0.0:
            return
        insort(self.hits.setdefault(i, []), (t, share))
        self.standing[i] = self.standing.get(i, 1.0) * (1.0 - share)
        if rng is not None and rng.random() < share * self.reached:
            insort(self.pilot.setdefault(i, []), (t, t + self.fade_s * rng.random()))

    def others_down(self, i: int, t: float) -> float:
        """The share of her crew but her MINERVA down at t."""
        left, down = 1.0, 0.0
        for at, share in self.hits.get(i, ()):
            if at > t:
                break
            down += left * share * (min(1.0, (t - at) / self.fade_s) if self.fade_s > 0 else 1.0)
            left *= 1.0 - share
        return down

    def minerva_down(self, i: int, t: float) -> bool:
        return any(drops <= t for _, drops in self.pilot.get(i, ()))

    def down(self, i: int, t: float) -> float:
        """How much of what her crew is worth to her is down at t."""
        return self.minerva * self.minerva_down(i, t) + (1.0 - self.minerva) * self.others_down(i, t)

    def to_come(self, i: int) -> float:
        """The same, once all those struck so far have dropped."""
        return self.minerva * bool(self.pilot.get(i)) + (1.0 - self.minerva) * (1.0 - self.standing.get(i, 1.0))

    def forget(self, t: float, rows=None) -> None:
        """Struck from t on: not yet (it is flown again)."""
        for book in (self.hits, self.pilot):
            for i, got in book.items():
                if rows is None or i in rows:
                    got[:] = [x for x in got if x[0] < t - 1e-9]
        for i, got in self.hits.items():
            if rows is None or i in rows:
                self.standing[i] = math.prod(1.0 - share for _, share in got)
