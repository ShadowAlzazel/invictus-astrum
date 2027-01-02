"""Battle damage: what a hit does to a ship (docs/COMBAT.md)."""
from __future__ import annotations

import numpy as np

from . import crew, salvo
from .shape import DEFAULT_LENGTH_M, Shape
from .systems import DAMAGED, DESTROYED, DISABLED, Care

TIERS = (DESTROYED, DISABLED, DAMAGED)
SURRENDERED = "surrendered"


def _num(x, default: float) -> float:
    if isinstance(x, dict):
        x = x.get("value")
    return float(x) if isinstance(x, (int, float)) else default


def hp_of(rules, sc) -> float:
    """A class's hit points (MJ)."""
    own = (sc.doc.get("damage") or {}).get("hp_mj") if sc is not None else None
    if own is not None:
        return _num(own, 5000.0)
    hp = (dict(getattr(rules, "damage", {}) or {}).get("hp_mj")) or {}
    return _num(hp.get(sc.rate or ""), _num(hp.get("default"), 5000.0))


def citadel_of(rules, sc) -> float:
    """How many times a channel on her citadel counts."""
    own = (sc.doc.get("damage") or {}).get("citadel_factor") if sc is not None else None
    return _num(own if own is not None else (dict(getattr(rules, "damage", {}) or {})).get("citadel_factor"), 2.0)


def care_of(sc, rules, repair_k: float = 1.0) -> tuple[dict, dict]:
    """Her class's [damage.systems]."""
    d = dict(getattr(rules, "damage", {}) or {})
    rules_t = {k: {s: _num(v, np.inf) for s, v in (t or {}).items() if s in TIERS} for k, t in (d.get("systems") or {}).items()}
    own = ((sc.doc.get("damage") or {}).get("systems") or {}) if sc is not None else {}
    care, tiers = {}, {}
    for kind in set(rules_t) | set(own):
        s = own.get(kind) or {}
        fl = {k: _num(v, np.inf) for k, v in (s.get("fluence") or {}).items() if k in TIERS}
        tiers[kind] = fl or rules_t.get(kind, {})
        fix = _num(s.get("repair_s"), np.inf) * repair_k
        care[kind] = Care(max(1, int(_num(s.get("hits"), 1))), s.get("damaged") == "degraded", _num(s.get("degraded_share"), 1.0),
                          tuple(s.get("repairable") or ()), fix)
    return care, tiers


def salvo_lost(r: dict, open_mjm2: float, citadel: float) -> float:
    """What a salvo (astrum/salvo.fire) takes off her (MJ)."""
    return r["pulse_mj"] * min(1.0, r["fluence_mjm2"] / open_mjm2) * ((r["hits"] - r["citadel"]) + citadel * r["citadel"])


def shape_of(sc, hull, rules_damage: dict) -> Shape | None:
    """A class's parts: her own, else the rules' drawn out to her length."""
    if hull is None:
        return None
    own = (sc.doc.get("damage") or {}).get("shape")
    at = (sc.doc.get("layout") or {}).get("citadel_m")
    at = tuple(at) if isinstance(at, list) and len(at) == 2 else None
    if own:
        return Shape(own, hull, at)
    return Shape(rules_damage.get("shape") or [], hull, at, hull.length_m / DEFAULT_LENGTH_M)


def _lands(shares: dict | None, n: int, rng) -> list[tuple]:
    """The parts n channels land on (those on none left out)."""
    if not shares:
        return []
    cdf = np.cumsum(list(shares.values()))
    got = np.searchsorted(cdf, rng.random(int(n)), side="right")
    parts = list(shares)
    return [parts[g] for g in got.tolist() if g < len(parts)]


class Damage:
    """A fleet's damage model: each row's hit points (inf for what cannot be hit: a formation's
    lead, a ship with no class), the figures a hit is weighed by, and her systems."""

    def __init__(self, fleet, registry, systems, hulls: list):
        rules = getattr(registry, "rules", None)
        d = dict(getattr(rules, "damage", {}) or {})
        classes = getattr(registry, "classes", {}) or {}
        self.systems = systems
        self.open_mjm2 = _num(d.get("open_mjm2"), 82.7)
        self.citadel = np.full(len(fleet.c.ids), _num(d.get("citadel_factor"), 2.0))    # by row: her class's
        self.tiers = {k: {s: _num(v, np.inf) for s, v in (t or {}).items() if s in TIERS}
                      for k, t in (d.get("systems") or {}).items()}
        self.tiers_of = getattr(systems, "tiers", None) or []        # each row's (her class's), else these
        contacts = getattr(getattr(fleet, "scenario", None), "contacts", {}) or {}
        leans = {k: tuple((kind, _num(x, 1.0)) for kind, x in (v or {}).items() if kind in self.tiers)
                 for k, v in (d.get("spread") or {}).items()}
        self.shape: list[Shape | None] = []              # by row: her class's parts
        self.lean: list[tuple] = []                      # by row: how her own aim leans among a target's
        made: dict = {}
        men, upset, tiers = d.get("crew") or {}, d.get("upset") or {}, getattr(rules, "crew", {}) or {}
        self.hulls = hulls
        self.crew_dose = _num(men.get("fluence_mjm2"), np.inf)
        self.crew_k = np.zeros(len(fleet.c.ids))                       # by row: how hard a streak bites, by her rate
        self.crew_out = _num(men.get("out_at"), np.inf)
        self.crews = crew.Crews(_num(men.get("fade_s"), 0.0), _num(men.get("minerva"), 0.0), _num(men.get("minerva_reached"), 1.0))
        systems.fit = lambda i, t: 1.0 - self.crews.down(i, t)
        self.upset_dose, self.upset_aim, self.upset_s = _num(upset.get("fluence_mjm2"), np.inf), _num(upset.get("aim"), 1.0), _num(upset.get("for_s"), 0.0)
        at = [_num((tiers.get(getattr(contacts.get(s), "veterancy", None) or "rated") or {}).get("surrender_at"), 1.0) for s in fleet.c.ids[: fleet.c.n]]
        self.yields_at = [x if x < 1.0 else np.inf for x in at]          # by row: the share out at which she strikes (inf: never)
        light = d.get("light") or {}
        self.dazzle_aim = _num(light.get("dazzle_aim"), 1.25)
        self.radiator_held = _num(light.get("radiator_mjm2"), 1.2)
        self.hp = np.full(len(fleet.c.ids), np.inf)
        for i, spec in enumerate(fleet.c.spec[: fleet.c.n]):
            sc = classes.get(getattr(spec, "class_id", None))
            if sc is not None:
                self.hp[i], self.citadel[i] = hp_of(rules, sc), citadel_of(rules, sc)
                self.crew_k[i] = crew.strength_of(men, sc.rate)
                if sc.id not in made:
                    made[sc.id] = shape_of(sc, hulls[i], d)
            self.shape.append(made.get(sc.id) if sc is not None else None)
            own = getattr(contacts.get(fleet.c.ids[i]), "spread", None) or ((sc.doc.get("damage") or {}).get("spread") if sc is not None else None)
            self.lean.append(leans.get(own, ()))

    def aim_factor(self, i: int, t: float) -> float:
        """What her aim error is multiplied by at t."""
        S = self.systems
        return max(self.dazzle_aim if S.dazzled_at(i, t) else 1.0, self.upset_aim if S.upset_at(i, t) else 1.0)

    def drop(self, fleet, t: float, rows=None) -> list[tuple[int, str]]:
        """The crews that have given out by t: each ship's row, and whether she is disabled or strikes."""
        S, got = self.systems, []
        at = t - 1e-6                                     # (in the step that ends at t: a checkpoint at t has it)
        for i in self.crews.standing:
            level = min(self.crew_out, self.yields_at[i])
            if self.crews.to_come(i) < level or i in S.gone or (rows is not None and i not in rows):
                continue
            down = self.crews.down(i, t)
            if down >= self.crew_out:
                S.take_all(fleet, i, DISABLED, at, "her MINERVA down" if self.crews.minerva_down(i, t) else "her crew down")
                got.append((i, DISABLED))
            elif down >= self.yields_at[i] and i not in S.yielded:
                S.surrender(fleet, i, at)
                got.append((i, SURRENDERED))
        return got

    def destroyed(self, fleet, j: int) -> bool:
        return bool(j < len(self.hp) and fleet.c.damage[j] >= self.hp[j])

    def tier(self, kind: str, F: float, j: int = -1) -> str | None:
        """The state a fluence F (MJ/m²) puts a system of a kind of hers in."""
        own = self.tiers_of[j] if 0 <= j < len(self.tiers_of) else None
        t = (own or {}).get(kind) or self.tiers.get(kind, {})
        return next((s for s in TIERS if F >= t.get(s, np.inf)), None)

    def hit(self, fleet, ev, j: int, t: float) -> dict:
        """A shot that landed on her."""
        r, c, S = ev.result or {}, fleet.c, self.systems
        if j >= len(S.weapons) or self.destroyed(fleet, j):
            return {"lost_mj": 0.0, "systems": [], "destroyed": False, "disabled": False, "surrendered": False}
        rng = None

        def get_rng():
            nonlocal rng
            if rng is None:
                rng = np.random.default_rng(salvo.seed(fleet.scenario.id if fleet.scenario else "", c.ids[ev.ship], ev.weapon,
                                                       f"{ev.t:.3f}", c.ids[j], "harm"))
            return rng

        by, took, was = None, [], S.disabled(j) or j in S.gone
        lost = 0.0
        if "hits" in r:
            F = r["fluence_mjm2"]
            lost = salvo_lost(r, self.open_mjm2, self.citadel[j])
            nh, nc = r["hits"] - r["citadel"], r["citadel"]
            if nh > 0 or nc > 0:
                if F >= self.upset_dose and self.upset_s > 0:
                    S.scramble(j, t, t + self.upset_s)
                if nc > 0 and F >= self.crew_dose and self.hulls[j] is not None:
                    self.crews.strike(j, t, crew.struck(r, self.hulls[j], self.crew_k[j]),
                                      np.random.default_rng(salvo.seed(fleet.scenario.id if fleet.scenario else "", c.ids[ev.ship], ev.weapon,
                                                                       f"{ev.t:.3f}", c.ids[j], "minerva")))
                shares = self.shares(ev.ship, j, r.get("off_bow_deg", 90.0), bool(c.cold[j]))
                for part, n in (("hull", nh), ("citadel", nc)):
                    if n <= 0:
                        continue
                    for kind, battery in _lands(shares.get(part), n, get_rng()):
                        state = self.tier(kind, F, j)
                        if state:
                            by = by or f"{c.ids[ev.ship]} {ev.weapon} @{ev.t:.0f}"
                            took += self._take(fleet, j, kind, state, t, by, get_rng(), battery)
        elif "held_mjm2" in r:
            lost = r["energy_mj"] * min(1.0, r["hull_mjm2"] / self.open_mjm2)
            fx = r.get("effects", ())
            dwell_s = float(r["dwell_s"])
            if r["held_mjm2"] >= self.radiator_held * 0.1 and S.radiators[j]:
                S.mark_lit(j, t, t + dwell_s)
            if ("dazzle" in fx or "ir-window" in fx) and S.sensors[j]:     # blind while it is held (§6.7.3, §6.7.4)
                S.dazzle(j, t, t + dwell_s)
            if "window-cracked" in fx and S.sensors[j]:
                by = by or f"{c.ids[ev.ship]} {ev.weapon} @{ev.t:.0f}"
                took += self._take(fleet, j, "sensor", DAMAGED, t, by, get_rng())
            elif not c.cold[j] and S.radiators[j]:
                held = S.heat(j, t, t + dwell_s, r["held_mjm2"])
                state = self.tier("radiator", held, j) if held >= self.radiator_held else None
                if state:
                    by = by or f"{c.ids[ev.ship]} {ev.weapon} @{ev.t:.0f}"
                    took += self._take(fleet, j, "radiator", state, t, by, get_rng())
                    S.cooled(j, t)
        if lost > 0:
            c.damage[j] += lost
        destroyed = self.destroyed(fleet, j)
        disabled = not destroyed and not was and S.disabled(j)
        if destroyed or disabled:
            by = by or f"{c.ids[ev.ship]} {ev.weapon} @{ev.t:.0f}"
            took += S.take_all(fleet, j, DESTROYED if destroyed else DISABLED, t, by)
        surrendered = bool(took) and j not in S.gone and j not in S.yielded and S.share_out(j) >= self.yields_at[j]
        if surrendered:
            S.surrender(fleet, j, t)
        return {"lost_mj": lost, "systems": [(o.kind, _name(o), o.state) for o in took], "destroyed": destroyed,
                "disabled": disabled, "surrendered": surrendered}

    def shares(self, i: int, j: int, off_bow_deg: float, cold: bool) -> dict:
        """Where i's channels land on j, seen from off_bow_deg off her bow (Shape.shares)."""
        sh = self.shape[j]
        return sh.shares(off_bow_deg, cold, self.lean[i]) if sh is not None else {}

    def _take(self, fleet, j: int, kind: str, state: str, t: float, by: str, rng, battery: str | None = None) -> list:
        ops = self.systems.operational(j, kind)
        if battery is not None:
            ops = [w for w in ops if w.id == battery]
        if not ops:
            return []
        key = ops[int(rng.integers(len(ops)))]
        if not self.systems.wear(j, kind, key, t):
            return []
        o = self.systems.take(fleet, j, kind, key, state, t, by)
        return [o] if o is not None else []


def _name(o) -> str:
    return o.key.label if o.kind == "weapon" else f"{o.kind} {o.key}" if o.kind != "drive" else "drive"
