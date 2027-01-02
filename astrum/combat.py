"""The combat book: each ship's weapons, her combat state, and what happened (docs/COMBAT.md)."""
from __future__ import annotations

import math
from bisect import bisect_left, bisect_right, insort
from dataclasses import dataclass

import numpy as np

from . import optics, salvo
from .constants import C
from .damage import Damage, _num, care_of, citadel_of, hp_of, salvo_lost
from .systems import OPERATIONAL, OUT, RADIATORS, Systems
from .orders import QUARTERS as QUARTERS_ORDER

ENERGY, KINETIC, PROPELLED = "energy", "kinetic", "propelled"
KIND_OF = {"stack": ENERGY, "strip": ENERGY, "dome": ENERGY, "panel": ENERGY, "turret": KINETIC, "cell": PROPELLED}
WATCH, ATTACK, GQ = 3, 2, 1          # her quarters: III cruising or watching, II moving with an attack order, I general quarters
QUARTERS = {GQ: "general quarters", ATTACK: "attack", WATCH: "watching"}


@dataclass(frozen=True)
class Weapon:
    """One of a class's batteries, as combat reads it."""
    n: int
    id: str
    label: str
    kind: str
    count: int
    engage_km: float | None
    mount: str = ""
    focus: bool = False
    stack: salvo.Stack | None = None    # a stack battery's: what one of its stacks fires
    stacks: int = 1                     # how many stacks
    together: bool = True               # its stacks fire at once (else one at a time, in turn)
    optic: optics.Optic | None = None   # an optical battery's: its apertures
    far_km: float | None = None         # a stack's farthest rated reach (TELVM §3.7: what one spot still does there)
    eff_km: float | None = None         # farthest simulated damage reach (excludes unimplemented crew effects)

    @property
    def interval_s(self) -> float | None:
        """How often the battery can fire a salvo (none stated, or light held as long as she likes:
        None)."""
        if self.stack is None:
            return None
        return self.stack.cycle_s if self.together else self.stack.cycle_s / self.stacks

    @property
    def reach_km(self) -> float | None:
        """How far she uses it on a ship."""
        if self.optic is not None:
            return self.optic.dazzle_km or self.engage_km
        return self.far_km or self.engage_km

    @property
    def effective_km(self) -> float | None:
        """How far the battery deals simulated hull or system damage."""
        if self.optic is not None:
            return self.optic.dazzle_km or self.engage_km
        return self.eff_km or self.far_km or self.engage_km

    @property
    def salvo_channels(self) -> int:
        return self.stack.channels * (self.stacks if self.together else 1) if self.stack else self.count


@dataclass
class Event:
    """A shot: who fired which weapon at whom, when, and when it lands (the damage function's moment)."""
    t: float
    ship: int
    weapon: str
    kind: str
    dir: tuple
    targets: tuple
    lands: float | None
    what: str = "fired"
    source: str = ""
    result: dict | None = None          # a salvo's (astrum/salvo.fire), a dwell's (astrum/optics.dwell)
    salvos: int = 1                     # a merged tick's cycles, fired at once
    harm: dict | None = None            # what it did to her (astrum/damage.py)


def weapons_of(sc) -> list[Weapon]:
    """A class's weapons: its batteries that fire (not its sensor batteries)."""
    out = []
    for n, b in enumerate(getattr(sc, "batteries", None) or []):
        kind = KIND_OF.get(b.get("kind"))
        if kind is None:
            continue
        raw = b.get("raw") or {}
        q = (b.get("engage") or {}).get("q")
        f, st, op = b.get("fig") or {}, None, None
        if b.get("kind") == "stack" and f.get("channels") and f.get("cycle_s"):
            st = salvo.Stack(int(f["channels"]), float(f["energy_gev"]), float(f["current_ka"]), float(f["spread_pct"]) / 100,
                             float(f.get("aperture_mm") or 100) / 1e3, float(f["pulse_mj"]), float(f["cycle_s"]),
                             float(f.get("trim_deg") or 0.0))
        elif b.get("kind") in ("strip", "panel") and f.get("panels") and f.get("panel"):
            op = optics.Optic(int(f["panels"]), float(f["panel"]["aperture_m"]), float(f["panel"]["output_mw"]), f.get("dazzle_km"))
        elif b.get("kind") == "dome" and f.get("count") and f.get("full_phase_aperture_m"):
            op = optics.Optic(int(f["count"]), float(f["full_phase_aperture_m"]), float(f["output_mw"]) / int(f["count"]),
                              f.get("dazzle_km"))
        reach = (f.get("reach") or {}) if st else {}
        far = max((float(v) for v in reach.values() if isinstance(v, (int, float))), default=None) if st else None
        eff = max((float(v) for rk, v in reach.items() if rk not in ("crew", "crew-kill") and isinstance(v, (int, float))), default=None) if st else None
        out.append(Weapon(n, str(raw.get("id") or n), raw.get("label") or str(raw.get("id") or n), kind,
                          int(b.get("count") or 1), float(q.hi) if q is not None and q.hi else None, b.get("kind", ""),
                          bool(b.get("focus")), st, int(raw.get("count") or 1) if st else 1, raw.get("firing", "together") != "alternate",
                          op, far, eff))
    return out


def _radiators(sc) -> int:
    k = (((sc.doc.get("damage") or {}).get("systems") or {}).get("radiator") or {}).get("count") if sc is not None else None
    k = k.get("value") if isinstance(k, dict) else k
    return int(k) if isinstance(k, (int, float)) and k > 0 else RADIATORS


def hull_of(sc, rules) -> salvo.Hull | None:
    """A class as a salvo sees her."""
    if sc is None:
        return None
    h, rate = sc.doc.get("hull") or {}, rules.rates.get(sc.rate or "", {})
    num = lambda x: float(x["value"]) if isinstance(x, dict) and isinstance(x.get("value"), (int, float)) else \
        float(x) if isinstance(x, (int, float)) else None
    wings = h.get("wingspan_m")
    half = num(rate.get("half_beam_m")) or 25.0
    beam = (num(wings.get("spread")) if isinstance(wings, dict) and "spread" in wings else num(wings)) or 2 * half
    folded = (num(wings.get("folded")) if isinstance(wings, dict) and "folded" in wings else None) or 0.0
    length = num(h.get("length_m")) or 100.0
    cit = (sc.doc.get("layout") or {}).get("citadel_m")
    citadel = float(cit[1] - cit[0]) if isinstance(cit, list) and len(cit) == 2 else num(rate.get("citadel_length_m")) or 0.5 * length
    return salvo.Hull(length, beam, folded, citadel, 2 * half)


GUNNERY_KM = (500, 1000, 2000, 5000, 10000, 20000, 50000)
GUNNERY_DRAWS = 4000


def gunnery(registry, cid: str, target: str, tier: str = "rated", hp: float | None = None, aspect: str = "broadside",
            battery: str | None = None) -> dict:
    """A class's stack battery against another's hull, by range."""
    classes, rules = registry.classes, registry.rules
    sc, tc = classes[cid], classes[target]
    stacks = [w for w in weapons_of(sc) if w.stack is not None]
    w = next((x for x in stacks if x.id == battery), None) or next((x for x in stacks if x.focus), None) or (stacks or [None])[0]
    hull = hull_of(tc, rules)
    if w is None or hull is None:
        return {"battery": None, "batteries": [], "rows": []}
    srules = dict(getattr(rules, "salvo", {}) or {})
    d = dict(getattr(rules, "damage", {}) or {})
    open_mjm2, cit = _num(d.get("open_mjm2"), 82.7), citadel_of(rules, tc)
    k = srules.get("size_k", 0.479)
    k = float(k["value"] if isinstance(k, dict) else k)
    los = np.array([1.0, 0.0, 0.0])
    axis = np.array([0.0, 1.0, 0.0]) if aspect == "broadside" else los
    sizes = salvo.presented(hull, axis, los, False, k)
    a = sc.aim.get(tier) or sc.aim.get("rated")
    aim = float(a.value) if a is not None and a.value else 6.5
    hp = float(hp) if hp else hp_of(rules, tc)
    marks = {km: None for km in GUNNERY_KM}
    if w.engage_km:
        marks[w.engage_km] = "her envelope"
    if w.far_km:
        marks[w.far_km] = "her farthest reach"
    tiers = {kind: {st: _num(v, np.inf) for st, v in (t or {}).items() if st in ("damaged", "disabled", "destroyed")}
             for kind, t in (d.get("systems") or {}).items()}
    n, rows = w.salvo_channels, []
    for km in sorted(marks):
        rng = np.random.default_rng(salvo.seed(cid, target, w.id, tier, aspect, f"{km:.0f}"))
        r = salvo.fire(w.stack, n, km * 1e3, aim, sizes, srules, rng, salvos=GUNNERY_DRAWS)
        share = min(1.0, r["fluence_mjm2"] / open_mjm2)
        every = salvo_lost({**r, "hits": n, "citadel": 0}, open_mjm2, cit)
        mean = salvo_lost(r, open_mjm2, cit) / GUNNERY_DRAWS
        kills = hp / mean if mean > 0 else None
        rows.append({"km": km, "mark": marks[km], "fluence_mjm2": r["fluence_mjm2"], "share": share,
                     "all_hull_mj": every, "all_citadel_mj": every * cit, "hits": r["hits"] / GUNNERY_DRAWS,
                     "citadel": r["citadel"] / GUNNERY_DRAWS, "mean_mj": mean, "salvos": kills,
                     "time_s": kills * w.interval_s if kills is not None and w.interval_s else None,
                     "takes": {kind: next((st for st in ("destroyed", "disabled", "damaged") if r["fluence_mjm2"] >= t.get(st, np.inf)), None)
                               for kind, t in tiers.items()}})
    return {"battery": {"id": w.id, "label": w.label, "channels": n, "interval_s": w.interval_s},
            "batteries": [{"id": x.id, "label": x.label} for x in stacks], "target": target, "tier": tier,
            "aim_urad": aim, "aspect": aspect, "hp": hp, "open_mjm2": open_mjm2, "citadel_factor": cit, "hp_rate": hp_of(rules, tc), "draws": GUNNERY_DRAWS,
            "presented_m": 2 * math.sqrt(sizes[0] * sizes[1]), "rows": rows}


class CombatBook:
    """A fleet's combat book: the weapons of each of its ships (by row), her aim and her hull as a
    salvo sees them, the damage model, and the log."""

    def __init__(self, fleet, registry):
        classes = getattr(registry, "classes", {}) or {}
        rules = getattr(registry, "rules", None)
        self.rules = dict(getattr(rules, "salvo", {}) or {})
        self.optics = dict(getattr(rules, "optics", {}) or {})
        k = self.rules.get("size_k", 0.479)
        self.size_k = float(k["value"] if isinstance(k, dict) else k)
        by_class: dict[str, tuple] = {}
        self.weapons: list[list[Weapon]] = []
        self.aim: list[float] = []                       # µrad, at her crew's tier
        self.hulls: list[salvo.Hull | None] = []
        contacts = getattr(getattr(fleet, "scenario", None), "contacts", {}) or {}
        for sid, spec in zip(fleet.c.ids[: fleet.c.n], fleet.c.spec[: fleet.c.n]):
            cid = getattr(spec, "class_id", None)
            if cid not in by_class:
                sc = classes.get(cid)
                by_class[cid] = (weapons_of(sc) if sc else [], hull_of(sc, rules) if sc and rules else None, sc)
            ws, hull, sc = by_class[cid]
            self.weapons.append(list(ws))
            self.hulls.append(hull)
            tier = getattr(contacts.get(sid), "veterancy", None) or "rated"
            a = (sc.aim.get(tier) or sc.aim.get("rated")) if sc is not None and sc.aim else None
            self.aim.append(float(a.value) if a is not None and a.value else 6.5)
        rads = [_radiators(classes.get(getattr(spec, "class_id", None))) for spec in fleet.c.spec[: fleet.c.n]]
        crew = getattr(rules, "crew", {}) or {}
        cares = [care_of(classes.get(getattr(spec, "class_id", None)), rules,
                         _num((crew.get(getattr(contacts.get(sid), "veterancy", None) or "rated") or {}).get("repair_k"), 1.0))
                 for sid, spec in zip(fleet.c.ids[: fleet.c.n], fleet.c.spec[: fleet.c.n])]
        self.systems = Systems(fleet, self.weapons, rads, [c for c, _ in cares])
        self.systems.tiers = [t for _, t in cares]
        self.harm = Damage(fleet, registry, self.systems, self.hulls)
        self.log: list[Event] = []                       # by time
        self._mine: dict[int, list[Event]] = {}          # each ship's shots, by time
        self._shots: dict[tuple, list[float]] = {}       # (ship, weapon id): when it fired, in order
        self.struck: dict[int, list[Event]] = {}         # each ship: the shots that told on her, by time (a side's own it saw land)
        self.blown: dict[int, float] = {}                # a ship destroyed outright: when
        self.flashes: dict[tuple, float] = {}            # when a side knew of it (astrum/known.py), kept
        self.reach_km = [max((w.effective_km or 0.0 for w in ws), default=0.0) for ws in self.weapons]   # all her batteries whole
        self.version = 0                     # moves on whenever a ship's combat state or the log changes

    def weapon(self, i: int, wid: str) -> Weapon | None:
        return next((w for w in (self.weapons[i] if i < len(self.weapons) else []) if w.id == wid), None)

    def changed(self) -> None:
        self.version += 1

    def fire(self, fleet, i: int, t: float, g) -> Event | None:
        """A WeaponEngageOrder given to her at t (g: the order as given; target {weapon, dir,
        targets, salvos, dwell_s})."""
        ev = self._fire_one(fleet, i, t, g, None)
        if ev is not None:
            self.changed()
        return ev

    def fire_batch(self, fleet, batch: list[tuple[int, float, object]], on_harm=None) -> list[Event]:
        """Resolve a same-moment batch of WeaponEngageOrders in one kinematics pass (C1)."""
        if len(batch) <= 1:
            out = []
            for i, t, g in batch:
                if self.out(fleet, i):
                    continue
                ev = self._fire_one(fleet, i, t, g, None)
                if ev is not None:
                    self.changed()
                    if ev.harm and on_harm is not None:
                        for j in ev.targets:
                            on_harm(j, ev.harm)
                    out.append(ev)
            return out
        c, t = fleet.c, batch[0][1]
        involved: set[int] = set()
        for i, _, g in batch:
            involved.add(i)
            for s in g.target.get("targets", ()):
                j = c.row.get(s)
                if j is not None:
                    involved.add(j)
        rows = np.array(sorted(involved), dtype=np.int64)
        idx = {int(k): p for p, k in enumerate(rows.tolist())}
        ts_c = c.t[rows]
        dt = t - ts_c
        r = c.r[rows] + c.v[rows] * dt[:, None]
        v = c.v[rows].astype(float, copy=True)
        hull_dir = c.dir[rows].astype(float, copy=True)
        cold = c.cold[rows].astype(float, copy=True)
        ahead = ts_c > t + 1e-6
        if ahead.any():
            past_rows = rows[ahead]
            was = fleet.past(np.full(len(past_rows), t, dtype=float), past_rows)
            r[ahead] = was["r"]
            v[ahead] = was["v"]
            hull_dir[ahead] = was["dir"]
            cold[ahead] = was["cold"]
        snap = (idx, r, v, hull_dir, cold)
        out = []
        for i, at, g in batch:
            if self.out(fleet, i):
                continue
            ev = self._fire_one(fleet, i, at, g, snap)
            if ev is not None:
                if ev.harm and on_harm is not None:
                    for j in ev.targets:
                        on_harm(j, ev.harm)
                out.append(ev)
        if out:
            self.changed()
        return out

    def _fire_one(self, fleet, i: int, t: float, g, snap) -> Event | None:
        c, tg = fleet.c, g.target
        w = self.weapon(i, tg.get("weapon", ""))
        if w is None or self.out(fleet, i):
            fleet.findings.append(f"{c.ids[i]}: no weapon {tg.get('weapon')!r} to fire")
            return None
        if w.interval_s and t - self.last_salvo(i, w.id, t) < w.interval_s - 1e-6:
            fleet.findings.append(f"{c.ids[i]}: {w.label} has not cycled ({w.interval_s:.0f} s) at {t:.0f}")
            return None
        targets = tuple(c.row[s] for s in tg.get("targets", ()) if s in c.row)
        salvos = max(1, int(tg.get("salvos", 1))) if w.stack is not None else 1
        ev = Event(t, i, w.id, w.kind, tuple(tg.get("dir") or (0.0, 0.0, 0.0)), targets, None,
                   "fired" if w.kind == ENERGY else "launched", g.source, None, salvos)
        resolve = RESOLVE.get(w.mount)
        if resolve is not None and targets:
            getattr(self, resolve)(fleet, ev, w, tg, snap)
        elif w.kind != ENERGY:
            self.launch(fleet, ev, w, tg)
        self._add(ev, w)
        if ev.what == "fired" and ev.result is not None:
            for k in targets:
                ev.harm = damage(fleet, ev, k, ev.lands)
                if ev.harm and ev.harm["destroyed"]:
                    self.blown.setdefault(k, ev.lands)
        return ev

    def _geometry(self, fleet, i: int, j: int, t: float, snap=None):
        if snap is not None:
            idx, r, v, hull_dir, cold = snap
            pi, pj = idx[i], idx[j]
            ri, rj, vi, vj = r[pi], r[pj], v[pi], v[pj]
            dx, dy, dz = float(rj[0] - ri[0]), float(rj[1] - ri[1]), float(rj[2] - ri[2])
            d = math.sqrt(dx * dx + dy * dy + dz * dz)
            light = d / C
            at = (dx + float(vj[0] - vi[0]) * light,
                  dy + float(vj[1] - vi[1]) * light,
                  dz + float(vj[2] - vi[2]) * light)
            di, dj = hull_dir[pi], hull_dir[pj]
            return at, light, ((float(di[0]), float(di[1]), float(di[2])),
                                (float(dj[0]), float(dj[1]), float(dj[2]))), (float(cold[pi]), float(cold[pj]))
        c = fleet.c
        ti, tj = float(c.t[i]), float(c.t[j])
        if ti <= t + 1e-6 and tj <= t + 1e-6:
            dti, dtj = t - ti, t - tj
            ri, rj, vi, vj = c.r[i], c.r[j], c.v[i], c.v[j]
            dx = float(rj[0]) + float(vj[0]) * dtj - (float(ri[0]) + float(vi[0]) * dti)
            dy = float(rj[1]) + float(vj[1]) * dtj - (float(ri[1]) + float(vi[1]) * dti)
            dz = float(rj[2]) + float(vj[2]) * dtj - (float(ri[2]) + float(vi[2]) * dti)
            d = math.sqrt(dx * dx + dy * dy + dz * dz)
            light = d / C
            at = (dx + (float(vj[0]) - float(vi[0])) * light,
                  dy + (float(vj[1]) - float(vi[1])) * light,
                  dz + (float(vj[2]) - float(vi[2])) * light)
            di, dj = c.dir[i], c.dir[j]
            hull_dir = ((float(di[0]), float(di[1]), float(di[2])),
                        (float(dj[0]), float(dj[1]), float(dj[2])))
            return at, light, hull_dir, (float(c.cold[i]), float(c.cold[j]))
        r = np.array([c.r[k] + c.v[k] * (t - c.t[k]) for k in (i, j)])
        v, hull_dir, cold = c.v[[i, j]].astype(float), c.dir[[i, j]].astype(float), c.cold[[i, j]].astype(float)
        ahead = np.array([ti, tj]) > t + 1e-6
        if ahead.any():
            was = fleet.past(np.array([t, t]), np.array([i, j]))
            for a, name in ((r, "r"), (v, "v"), (hull_dir, "dir"), (cold, "cold")):
                a[ahead] = was[name][ahead]
        d = float(np.linalg.norm(r[1] - r[0]))
        at = r[1] - r[0] + (v[1] - v[0]) * (d / C)
        return (float(at[0]), float(at[1]), float(at[2])), d / C, (
            (float(hull_dir[0, 0]), float(hull_dir[0, 1]), float(hull_dir[0, 2])),
            (float(hull_dir[1, 0]), float(hull_dir[1, 1]), float(hull_dir[1, 2])),
        ), (float(cold[0]), float(cold[1]))

    def _stack(self, fleet, ev: Event, w: Weapon, tg: dict, snap=None) -> None:
        at, light, hull_dir, cold = self._geometry(fleet, ev.ship, ev.targets[0], ev.t, snap)
        ev.lands = ev.t + light
        d = math.sqrt(at[0] * at[0] + at[1] * at[1] + at[2] * at[2])
        if d > 0.0:
            raw_aim = tg.get("dir")
            aim = (float(raw_aim[0]), float(raw_aim[1]), float(raw_aim[2])) if raw_aim else (at[0] / d, at[1] / d, at[2] / d)
            if tg.get("turn"):
                hull_dir = (aim, hull_dir[1])
            ev.result = self._salvo(fleet, ev.ship, ev.targets[0], w, ev.t, at, d, aim, hull_dir, cold, ev.salvos)
            ev.what = "out of arc" if ev.result is None else "fired"

    def _optic(self, fleet, ev: Event, w: Weapon, tg: dict, snap=None) -> None:
        at, light, _, _ = self._geometry(fleet, ev.ship, ev.targets[0], ev.t, snap)
        ev.lands = ev.t + light
        aim = self.aim[ev.ship] * self.harm.aim_factor(ev.ship, ev.t)
        ev.result = optics.dwell(w.optic, math.sqrt(at[0] * at[0] + at[1] * at[1] + at[2] * at[2]), aim, float(tg.get("dwell_s", 10.0)), self.optics)

    def launch(self, fleet, ev: Event, w: Weapon, tg: dict) -> None:
        """A projectile away: logged as launched. To come: a kinetic round flown as a coasting row
        (its muzzle velocity on her own, then gravity alone); a missile as a row under its own
        burn, steered by its seeker, then coasting; either bursting or striking near its target,
        when the damage function is handed it."""
        ev.what = "launched"

    def _salvo(self, fleet, i: int, j: int, w: Weapon, t: float, at: tuple, d: float, aim: tuple, hull_dir, cold,
               salvos: int = 1) -> dict | None:
        sx, sy, sz = hull_dir[0]
        if not (math.isfinite(sx) and math.isfinite(sy) and math.isfinite(sz)):
            return None
        sn = math.sqrt(sx * sx + sy * sy + sz * sz)
        if sn < 0.5:
            return None
        ax, ay, az = aim
        an = max(math.sqrt(ax * ax + ay * ay + az * az), 1e-12)
        ax, ay, az = ax / an, ay / an, az / an
        if (sx * ax + sy * ay + sz * az) / sn < math.cos(math.radians(w.stack.trim_deg)):
            return None
        hull = self.hulls[j] if j < len(self.hulls) else None
        if hull is None:
            return None
        los = (at[0] / d, at[1] / d, at[2] / d)
        tx, ty, tz = hull_dir[1]
        axis = (tx if math.isfinite(tx) else 0.0, ty if math.isfinite(ty) else 0.0, tz if math.isfinite(tz) else 0.0)
        sizes = salvo.presented(hull, axis, los, bool(cold[1] > 0.5), self.size_k)
        rng = np.random.default_rng(salvo.seed(fleet.scenario.id if fleet.scenario else "", fleet.c.ids[i], w.id, f"{t:.3f}"))
        out = salvo.fire(w.stack, w.salvo_channels, d, self.aim[i] * self.harm.aim_factor(i, t), sizes, self.rules, rng,
                         salvo.offset(at, (ax, ay, az), axis, los), salvos)
        out["off_bow_deg"] = off_bow(axis, los)
        return out

    def _add(self, ev: Event, w: Weapon | None = None) -> None:
        if not self.log or ev.t >= self.log[-1].t:
            self.log.append(ev)
        else:
            insort(self.log, ev, key=_t)
        mine = self._mine.setdefault(ev.ship, [])
        if not mine or ev.t >= mine[-1].t:
            mine.append(ev)
        else:
            insort(mine, ev, key=_t)
        if _told(ev):
            for j in ev.targets:
                insort(self.struck.setdefault(j, []), ev, key=_t)
        shots = self._shots.setdefault((ev.ship, ev.weapon), [])
        pair = (ev.t, self._last_of(ev, w))
        if not shots or ev.t >= shots[-1][0]:
            shots.append(pair)
        else:
            insort(shots, pair)

    def _last_of(self, ev: Event, w: Weapon | None = None) -> float:
        w = w if w is not None else self.weapon(ev.ship, ev.weapon)
        return ev.t + (ev.salvos - 1) * ((w.interval_s or 0.0) if w is not None else 0.0)

    def last_salvo(self, i: int, wid: str, t: float) -> float:
        """When her battery last fired before t (out of arc too: it was fired; a merged tick's
        salvos: its last), else -inf."""
        times = self._shots.get((i, wid))
        if not times:
            return -np.inf
        if times[-1][0] < t - 1e-9:
            return times[-1][1]
        k = bisect_left(times, t - 1e-9, key=lambda x: x[0])
        return times[k - 1][1] if k else -np.inf

    def fired_last(self, i: int, t: float) -> tuple[float, float]:
        """When she last fired by t, and up to when those shots went on (a dwell held, a merged
        tick's last salvo); -inf each if she has not."""
        mine = self._mine.get(i, [])
        at, until = None, -np.inf
        for k in range(bisect_right(mine, t, key=_t) - 1, -1, -1):
            e = mine[k]
            if e.what == "out of arc":
                continue
            if at is not None and e.t < at - 1e-9:            # (a tick's shots are fired at one moment)
                break
            at = e.t
            until = max(until, e.t + float((e.result or {}).get("dwell_s", 0.0)), self._last_of(e))
        return (-np.inf if at is None else at), until

    def destroyed(self, fleet, j: int) -> bool:
        return self.harm.destroyed(fleet, j)

    def out(self, fleet, j: int) -> bool:
        """Out of the fight: destroyed, disabled (her drive and every battery out, or her crew down), or surrendered."""
        return self.harm.destroyed(fleet, j) or (j < len(self.weapons) and (self.systems.disabled(j) or j in self.systems.yielded))

    def out_rows(self, fleet, n: int) -> np.ndarray:
        out = fleet.c.damage[:n] >= self.harm.hp[:n]
        d = self.systems.disabled_rows()
        out[: min(n, len(d))] |= d[:n]
        out[[i for i in self.systems.yielded if i < n]] = True
        return out

    def destroyed_rows(self, fleet, n: int) -> np.ndarray:
        """Destroyed outright: her hit points gone."""
        return fleet.c.damage[:n] >= self.harm.hp[:n]

    def disarmed_rows(self, fleet, n: int) -> np.ndarray:
        """Out of the fight, or silenced."""
        out = self.out_rows(fleet, n)
        d = self.systems.disarmed_rows()
        out[: min(n, len(d))] |= d[:n]
        return out

    def partners(self, t: float, rows: set[int]) -> set[int]:
        """Whoever fired at these rows from t on, or was fired at by them."""
        out = set()
        for e in self.log[bisect_left(self.log, t - 1e-9, key=_t):]:
            if e.ship in rows or rows & set(e.targets):
                out.add(e.ship)
                out.update(e.targets)
        return out - rows

    def mend(self, fleet, t: float, rows=None) -> None:
        """Her damage control by t (Systems.mend)."""
        if self.systems.mend(fleet, t, None if rows is None else set(int(x) for x in rows)):
            self.changed()

    def drop(self, fleet, t: float, rows=None) -> list[tuple[int, str]]:
        """The crews that have given out by t (Damage.drop)."""
        got = self.harm.drop(fleet, t, None if rows is None else set(int(x) for x in rows))
        if got:
            self.changed()
        return got

    def forget(self, t: float, rows=None) -> None:
        """What happened from t on goes (it is flown again)."""
        rows = None if rows is None else set(int(x) for x in rows)
        k = bisect_left(self.log, t - 1e-9, key=_t)
        tail = self.log[k:]
        keep = [e for e in tail if rows is not None and e.ship not in rows and not rows & set(e.targets)]
        self.systems.forget(t, rows)
        self.harm.crews.forget(t, rows)
        self.blown = {j: at for j, at in self.blown.items() if at < t - 1e-9 or (rows is not None and j not in rows)}
        self.flashes.clear()
        if len(keep) == len(tail):
            return
        gone = {id(e) for e in tail} - {id(e) for e in keep}
        self.log[k:] = keep
        for j, got in self.struck.items():
            got[:] = [e for e in got if id(e) not in gone]
        for s in {e.ship for e in tail if id(e) in gone}:
            mine = self._mine[s]
            j = bisect_left(mine, t - 1e-9, key=_t)
            mine[j:] = [e for e in mine[j:] if id(e) not in gone]
            for key in [key for key in self._shots if key[0] == s]:
                times = self._shots[key]
                times[bisect_left(times, t - 1e-9, key=lambda x: x[0]):] = [(e.t, self._last_of(e)) for e in mine[j:] if e.weapon == key[1]]
        self.changed()

    def state(self, fleet, i: int, t: float | None = None) -> dict:
        """Her combat state, as the map reads it."""
        c, label = fleet.c, None
        down = {id(o.key): o.state for s in OUT for o in self.systems.lists[s] if o.row == i and o.kind == "weapon"}
        mine = self.weapons[i] if i < len(self.weapons) else []
        every = sorted([*mine, *(o.key for s in OUT for o in self.systems.lists[s] if o.row == i and o.kind == "weapon")],
                       key=lambda w: w.n)
        weapons = [{"id": w.id, "label": w.label, "kind": w.kind, "count": w.count, "engage_km": w.engage_km, "reach_km": w.reach_km,
                    "salvo": w.salvo_channels if w.stack else None, "interval_s": w.interval_s,
                    "state": down.get(id(w), OPERATIONAL)} for w in every]
        mine = self._mine.get(i, [])
        k = len(mine) if t is None else bisect_right(mine, t + 1e-6, key=_t)
        last = mine[k - 1] if k else None
        keys = ("channels", "hits", "citadel", "salvos", "range_km", "fluence_mjm2", "hull_mjm2", "effects")
        last = None if last is None else {"t": last.t, "weapon": last.weapon, "what": last.what,
                                          "target": fleet.c.ids[last.targets[0]] if last.targets else None,
                                          **{k: last.result[k] for k in keys if last.result and k in last.result},
                                          **({"lost_mj": last.harm["lost_mj"], "took": last.harm["systems"]} if last.harm else {})}
        q = int(c.quarters[i])
        if t is not None:
            q = int(fleet.quarters_at(t)[i])
            ships, ords = fleet.book.last_of((QUARTERS_ORDER,), t)
            k = np.flatnonzero(ships == i)
            label = fleet.book.of(ords[k[0]]).target.get("label") if len(k) else None
        hp = float(self.harm.hp[i]) if i < len(self.harm.hp) else float("inf")
        return {"quarters": q, "quarters_name": QUARTERS.get(q, ""), "state": label, "damage": float(c.damage[i]),
                "hp": hp if np.isfinite(hp) else None, "destroyed": bool(self.harm.destroyed(fleet, i)),
                "disabled": bool(i < len(self.weapons) and self.systems.disabled(i)),
                "surrendered": i in self.systems.yielded, "crew_down": self.harm.crews.others_down(i, fleet.t if t is None else t),
                "minerva_down": self.harm.crews.minerva_down(i, fleet.t if t is None else t), "weapons": weapons,
                "systems": self.systems.state(i) if i < len(self.weapons) else {}, "last": last}


def off_bow(axis, los) -> float:
    """How far off her bow (her hull along axis) a shooter stands (los: unit, shooter to her): 0 dead
    ahead, 180 astern; abeam where her heading is not known."""
    n = math.sqrt(axis[0] * axis[0] + axis[1] * axis[1] + axis[2] * axis[2])
    if n < 0.5:
        return 90.0
    c = -(axis[0] * los[0] + axis[1] * los[1] + axis[2] * los[2]) / n
    return math.degrees(math.acos(max(-1.0, min(1.0, c))))


def _told(e: Event) -> bool:
    """Whether whoever fired it saw it do something to her: a channel on her, or light past dazzle."""
    r = e.result if e.what == "fired" else None
    return bool(r) and (r.get("hits", 0) > 0 or any(x != "dazzle" for x in r.get("effects", ())))


def _t(e: Event) -> float:
    return e.t


RESOLVE = {"stack": "_stack", "strip": "_optic", "dome": "_optic", "panel": "_optic"}   # mount -> how a shot is resolved


def damage(fleet, event: Event, target: int, t: float) -> dict:
    """The damage function: what a shot does to her when it lands (an energy weapon's at once, plus
    its light time; a projectile's when it bursts or strikes), by the damage model
    (astrum/damage.py)."""
    return fleet.combat.harm.hit(fleet, event, target, t)


def step(fleet, T0: float, T1: float, rows: np.ndarray) -> None:
    """The combat step: every block, for every ship engaging (rows)."""
    return None
