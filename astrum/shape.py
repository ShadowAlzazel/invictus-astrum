"""Where a hit lands on a ship: her parts as boxes, and the share of her each shows from a bearing (docs/COMBAT.md)."""
from __future__ import annotations

import math
from dataclasses import dataclass

KINDS = ("weapon", "sensor", "drive", "radiator")
ENDS = ("both", "bow", "aft", "none")
KEYS = {"is", "battery", "at_m", "size_m", "off_m", "count", "solid", "ends"}
STEP_DEG = 5                            # est.: shares are worked out every so many degrees off her bow
ROLL = 2.0 / math.pi                    # a side's mean breadth seen from every side about her axis
DEFAULT_LENGTH_M = 100.0                # the hull [rules.damage] shape is drawn for


@dataclass(frozen=True)
class Part:
    kind: str
    battery: str | None
    at_m: tuple[float, float]
    size_m: tuple[float, float]
    off_m: float = 0.0
    count: int = 1
    solid: float = 1.0
    ends: str = "both"

    def side_m2(self) -> float:
        """Seen from abeam."""
        return self.count * self.solid * (self.at_m[1] - self.at_m[0]) * ROLL * sum(self.size_m)

    def end_m2(self, ahead: bool) -> float:
        shows = self.ends == "both" or self.ends == ("bow" if ahead else "aft")
        return self.count * self.solid * self.size_m[0] * self.size_m[1] if shows else 0.0


def check(parts, length_m: float | None, batteries: set[str]) -> list[str]:
    """What is wrong with a shape as written (batteries: the ids of hers that fire)."""
    num = lambda x: isinstance(x, (int, float)) and not isinstance(x, bool)
    pair = lambda x: isinstance(x, list) and len(x) == 2 and all(map(num, x))
    if not isinstance(parts, list) or not all(isinstance(p, dict) for p in parts):
        return ["shape is a list of parts"]
    out = []
    for n, p in enumerate(parts, 1):
        at = f"shape, part {n}"
        out += [f"{at}: unknown key {k!r} (one of {sorted(KEYS)})" for k in set(p) - KEYS]
        if p.get("is") not in KINDS:
            out.append(f"{at}: is one of {list(KINDS)}")
        if "battery" in p and (p.get("is") != "weapon" or p["battery"] not in batteries):
            out.append(f"{at}: battery is one of hers that fires ({sorted(batteries)}), on a weapon")
        if not pair(p.get("at_m")) or not 0 <= p["at_m"][0] < p["at_m"][1]:
            out.append(f"{at}: at_m is [from, to], metres from the bow")
        elif length_m and p["at_m"][1] > length_m + 1e-6:
            out.append(f"{at}: at_m ends at {p['at_m'][1]:g} m, past her {length_m:g} m")
        if not pair(p.get("size_m")) or min(p["size_m"]) <= 0:
            out.append(f"{at}: size_m is [across, deep], metres above zero")
        if not (num(p.get("solid", 1)) and 0 < p.get("solid", 1) <= 1):
            out.append(f"{at}: solid is above 0, to 1")
        if not (isinstance(p.get("count", 1), int) and p.get("count", 1) > 0):
            out.append(f"{at}: count is a whole number above zero")
        if not (num(p.get("off_m", 0)) and p.get("off_m", 0) >= 0):
            out.append(f"{at}: off_m is metres, zero or more")
        if p.get("ends", "both") not in ENDS:
            out.append(f"{at}: ends is one of {list(ENDS)}")
    guns = [p for p in parts if p.get("is") == "weapon"]
    if not any("battery" not in p for p in guns):
        out += [f"shape: no part is her battery {b!r}: nothing could hit it" for b in sorted(batteries - {p["battery"] for p in guns})]
    return out


class Shape:
    """A class's parts against her hull as a salvo sees it (salvo.Hull)."""

    def __init__(self, parts: list[dict], hull, citadel_at: tuple[float, float] | None = None, scale: float = 1.0):
        self.hull = hull
        mid = hull.length_m / 2
        self.citadel_at = citadel_at or (mid - hull.citadel_m / 2, mid + hull.citadel_m / 2)
        self.parts = [Part(p["is"], p.get("battery"), tuple(scale * x for x in p["at_m"]), tuple(scale * x for x in p["size_m"]),
                           scale * p.get("off_m", 0.0), p.get("count", 1), p.get("solid", 1.0), p.get("ends", "both")) for p in parts]
        self._kept: dict = {}

    def shares(self, off_bow_deg: float, cold: bool = False, lean: tuple = ()) -> dict:
        """Of the channels on her hull, and on her citadel, the share each part takes, seen from
        off_bow_deg off her bow (0: from dead ahead); lean: (kind, how many times its share), the
        shooter's. -> {"hull" | "citadel": {(kind, battery): share}}"""
        deg = STEP_DEG * round(off_bow_deg / STEP_DEG)
        key = (deg, cold, lean)
        if key not in self._kept:
            self._kept[key] = self._shares(math.radians(deg), cold, dict(lean))
        return self._kept[key]

    def _shares(self, a: float, cold: bool, lean: dict) -> dict:
        h, s, c = self.hull, math.sin(a), abs(math.cos(a))
        beam = h.folded_m if cold and h.folded_m else h.beam_m
        quarter = math.pi / 4
        citadel = quarter * math.hypot(h.citadel_m * s, h.citadel_beam_m * c) * h.citadel_beam_m
        hull = quarter * math.hypot(h.length_m * s, beam * c) * beam - citadel
        area = {"hull": {}, "citadel": {}}
        for p in self.parts:
            if cold and p.kind == "radiator":
                continue
            within = p.off_m <= h.citadel_beam_m / 2
            (lo, hi), (c0, c1) = p.at_m, self.citadel_at
            inside = max(0.0, min(hi, c1) - max(lo, c0)) / (hi - lo) if within else 0.0
            side, end = s * p.side_m2(), c * p.end_m2(math.cos(a) > 0)
            on = {"citadel": side * inside + end * within, "hull": side * (1 - inside) + end * (not within)}
            if hull <= 0.01 * citadel:                  # her citadel is the whole of her
                on = {"citadel": side + end}
            for where, m2 in on.items():
                if m2 > 1e-6:
                    area[where][(p.kind, p.battery)] = area[where].get((p.kind, p.battery), 0.0) + m2
        out = {}
        for where, whole in (("hull", hull), ("citadel", citadel)):
            sh = {k: m2 / whole * lean.get(k[0], 1.0) for k, m2 in area[where].items()}
            over = max(1.0, sum(sh.values()))
            out[where] = {k: v / over for k, v in sh.items()}
        return out
