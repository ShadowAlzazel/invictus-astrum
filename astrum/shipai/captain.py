"""The CAPTAIN: one ship's, holding where she stands in her MINERVA and moving it on (docs/COMBAT.md)."""
from __future__ import annotations

import itertools
import math

import numpy as np

from ..entity import G0
from ..frames import to_aer
from ..sim import Order
from .minerva import EXIT, READY, Machine

FACE_DEG = 10.0               # her hull turned again once the target has moved off it by this much
PASS_MISS = 0.25              # est.: a pass corrected once its miss is more than this share of her engage range
ROMAN = {1: "I", 2: "II", 3: "III"}
_n = itertools.count()


def _d(a, b) -> float:
    dx = float(a[0]) - float(b[0])
    dy = float(a[1]) - float(b[1])
    dz = float(a[2]) - float(b[2])
    return math.sqrt(dx * dx + dy * dy + dz * dz)


class Captain:
    """One ship's CAPTAIN: her MINERVA (m), and which of her batteries a node reads (kept until her
    batteries change)."""

    def __init__(self, o, i: int):
        self.o, self.i = o, i
        self.m = Machine(o.t0)
        self._chosen: dict = {}                          # battery kind -> (her batteries then, the one a node reads)
        self._far: dict = {}                             # profile -> (her batteries, engagement, farthest it acts at)

    @property
    def fv(self):
        return self.o.fv

    # ---- her batteries ---------------------------------------------------------------------------
    def weapon(self, sel: str):
        """The battery a node reads. focus: her focus, the battery her class is built around."""
        ws = self.fv.weapons[self.i] if self.i < len(self.fv.weapons) else []
        got = self._chosen.get(sel)
        if got is None or got[0] is not ws:                # (kept until her batteries change: a new list then)
            w = next((w for w in ws if w.mount == sel), None) if sel != "focus" else None
            if w is None and sel != "focus":
                w = next((w for w in ws if w.mount == "stack" and w.stack is not None), None)
            got = self._chosen[sel] = (ws, w or next((w for w in ws if w.focus), ws[0] if ws else None))
        return got[1]

    def _farthest(self, prof) -> float:
        ws, eng = self.fv.weapons[self.i], self.o.world.engagement(prof)
        got = self._far.get(id(prof))
        if got is None or got[0] is not ws or got[1] is not eng:
            def reach(n) -> float:
                w = self.weapon(n.weapon)
                rk = w.effective_km if w is not None else None
                far = max(self.envelope_m(w), rk * 1e3 if "fire" in n.do and rk else 0.0)
                if "spine" in n.do:
                    spine = next((x for x in ws if x.stack is not None and x.effective_km), None)
                    if spine is not None:
                        far = max(far, spine.effective_km * 1e3)
                return far
            got = self._far[id(prof)] = (ws, eng, max(reach(n) for n in eng.nodes.values()))
        return got[2]

    def envelope_m(self, w) -> float:
        return w.engage_km * 1e3 if w is not None and w.engage_km else self.o.engage_m[self.i]

    def pace(self, sp, prof) -> float:
        """How soon she is looked at again."""
        o, m, i = self.o, self.m, self.i
        M, j = o.minerva, m.at.target
        node = o.world.engagement(prof).nodes.get(m.at.node)
        if not m.engaged or node is None:
            return M.block_s
        if not self.fv.weapons[i]:                           # silenced: wait until a weapon repairs (at most a block)
            wait = self.fv.next_weapon_back(i, sp.t) - sp.t
            return min(max(wait, o.tick_s), M.block_s)
        if node.wait_s > 0 and sp.t - m.at.since < node.wait_s:
            return min(max(node.wait_s - (sp.t - m.at.since), o.tick_s), M.block_s)
        if j < 0 or not sp.shown[j] or sp.old[j]:
            return o.tick_s
        rj, ri = sp.reckoned(j), sp.r[i]
        rx, ry, rz = float(rj[0]) - float(ri[0]), float(rj[1]) - float(ri[1]), float(rj[2]) - float(ri[2])
        d = math.sqrt(rx * rx + ry * ry + rz * rz)
        env = self._farthest(prof)
        if d <= 1.02 * env:
            return o.tick_s
        vj, vi = sp.v0[j], sp.v[i]
        closing = -(rx * (float(vj[0]) - float(vi[0])) + ry * (float(vj[1]) - float(vi[1]))
                    + rz * (float(vj[2]) - float(vi[2]))) / max(d, 1.0)
        return min(max(0.25 * (d - env) / max(closing, 1.0), o.tick_s), M.block_s)

    # ---- in combat ---------------------------------------------------------------------------------
    def enter(self, sp, j: int, goal, frame: str, prof, rs, held: tuple | None = None) -> list:
        """Into combat on target j: her engagement's first node, with the move she was on (an
        attack-move or a patrol: to resume) and where she stood (her post) to go back to."""
        tg = self.o.move_target(self.i, goal)
        back = None
        if held is not None:
            back = held[0]
        elif "then" in tg:
            back = tg["then"]
        elif tg.get("attack") or tg.get("patrol"):
            if tg.get("pass"):
                back = {"target": {"attack": True, "pass": True, "label": "pass on by"},
                        "g": (goal or {}).get("g") or self._cruise(),
                        "slot": [0.0, 0.0, 0.0]}
            else:
                back = {"target": {k: v for k, v in tg.items() if k != "offset_m"}, "g": goal["g"],
                        "slot": tg.get("offset_m", [0.0, 0.0, 0.0])}
        eng = self.o.world.engagement(prof)
        post = held[1] if held is not None else self._home(sp, frame)
        self.m.move(sp.t, node=eng.start, target=j, back=back, post=post, closing=False)
        return self.wings(sp) + self._do(sp, eng.nodes[eng.start], rs, goal)

    def step(self, sp, rs, prof, goal) -> list:
        """Her engagement moved on a step."""
        m = self.m
        eng = self.o.world.engagement(prof)
        node = eng.nodes.get(m.at.node)
        if node is None:
            m.move(sp.t, node=eng.start)
            return self.wings(sp) + self._do(sp, eng.nodes[eng.start], rs, goal)
        if "answer-fire" in node.do:
            self._answer(sp)
        w_out = self.wings(sp)
        if sp.t - m.at.since < max(node.wait_s, 1e-6):
            return w_out
        holds = self._holds(sp, node, rs, prof)
        quarter = m.at.target >= 0 and bool(sp.yielded[m.at.target]) and not prof.scuttle     # (none but a destroy order fires on)
        go = EXIT if quarter else m.next(sp.t, node, holds)
        if go is None:
            return w_out
        if go == EXIT:
            j = m.at.target
            if j >= 0 and holds("disarmed") and not holds("disabled"):
                self.o.pass_over(self.i, j, sp.t)
            return w_out + self.exit(sp, rs, prof, goal, passed=holds("passed"))
        m.move(sp.t, node=go)
        return w_out + self._do(sp, eng.nodes[go], rs, goal)

    def wings(self, sp, exiting: bool = False) -> list:
        """Fold wings onto the thermal store when lit by optical fire; spread them once safe (C6)."""
        fv, m, i = self.fv, self.m, self.i
        store = float(fv.store[i])
        if float(fv.coldt[i]) <= 0.0 or store <= 0.0:
            return []
        is_cold = bool(fv.cold[i])
        lit = (not exiting) and fv.lit(i, sp.t)
        sid = fv.ids[i]
        if lit and not is_cold and float(fv.heat[i]) < 0.85 * store:
            m.note(folded=True)
            return [Order(sid, sp.t, "cold", target={"label": "fold wings under light"}, source="ai",
                          order_id=self._oid(sp.t, "cold"), by=sid)]
        if (exiting or not lit) and is_cold and m.at.folded:
            m.note(folded=False)
            return [Order(sid, sp.t, "warm", target={"label": "spread wings"}, source="ai",
                          order_id=self._oid(sp.t, "warm"), by=sid)]
        if not is_cold and m.at.folded:
            m.note(folded=False)
        return []

    def _answer(self, sp) -> None:
        i, j = self.i, self.m.at.target
        foes = [a for a in sp.fired_on.get(i, []) if a != j and not sp.silent[a] and not self.o.passed(sp, i, a)]
        if not foes:
            return
        here = sp.r[i]
        a = min(foes, key=lambda a: _d(sp.r[a], here))
        gone = j < 0 or not sp.shown[j] or bool(sp.old[j])
        if gone or _d(sp.r[a], here) < _d(sp.reckoned(j), here):
            self.m.move(sp.t, target=a, closing=False)

    def _holds(self, sp, node, rs, prof):
        fv, m, i = self.fv, self.m, self.i
        j = m.at.target
        gone = j < 0 or not sp.shown[j] or bool(sp.old[j])
        d, opening = math.inf, False
        if not gone:
            rj, ri = sp.reckoned(j), sp.r[i]
            rx, ry, rz = float(rj[0]) - float(ri[0]), float(rj[1]) - float(ri[1]), float(rj[2]) - float(ri[2])
            d = math.sqrt(rx * rx + ry * ry + rz * rz)
            vj, vi = sp.v0[j], sp.v[i]
            opening = (rx * (float(vj[0]) - float(vi[0])) + ry * (float(vj[1]) - float(vi[1]))
                       + rz * (float(vj[2]) - float(vi[2]))) > 0.0
            if not opening and not m.at.closing:
                m.note(closing=True)
        w = env = None

        def get_env() -> tuple:
            nonlocal w, env
            if env is None:
                w = self.weapon(node.weapon)
                env = self.envelope_m(w)
            return w, env

        def check(c: str) -> bool:
            if c == "always":
                return True
            if c == "gone":
                return gone
            if c == "disarmed":
                return j >= 0 and bool(sp.silent[j])
            if c == "disabled":
                return j >= 0 and bool(sp.wrecked[j])
            if c == "alive":
                return not (j >= 0 and bool(sp.wrecked[j]))
            if c == "destroyed":
                return j >= 0 and bool(sp.destroyed[j])
            if c == "lost":
                return gone or d > self.o.reach_m(i, rs.id, prof)
            if c == "in-envelope":
                return not gone and d <= get_env()[1]
            if c == "far":
                return not gone and d > get_env()[1]
            if c == "in-reach":
                if gone:
                    return False
                bw, benv = get_env()
                return d <= (bw.effective_km * 1e3 if bw is not None and bw.effective_km else benv)
            if c == "passed":
                return m.at.closing and opening
            if c == "focus-stack":
                return self._focus_stack()
            if c == "fired-on":
                return bool(sp.fired_on.get(i))
            raise KeyError(c)

        return check

    def _do(self, sp, node, rs, goal) -> list:
        fv, t, i = self.fv, sp.t, self.i
        j, sid = self.m.at.target, fv.ids[i]
        gone = j < 0 or not sp.shown[j] or bool(sp.old[j])
        w = self.weapon(node.weapon)
        g = goal["g"] if goal and goal.get("g") else self._cruise()
        tg = goal["target"] if goal else {}
        on_her = bool(goal) and goal["source"] == "ai" and tg.get("engage") and j >= 0 and tg.get("unit") == fv.ids[j]
        who = "hostile" if j >= 0 and sp.identified[j] else "bogey"
        out = []
        for a in node.do:
            if a in ("station", "pass") and not rs.moves:
                a = "face"
            if a in ("hold", "correct") and not rs.moves:
                continue
            if a == "station" and not gone:
                stand = self.envelope_m(w) * self.o.minerva.station_share
                if not (on_her and abs(tg.get("stand_m", 0.0) - stand) <= 0.01 * stand):
                    out.append(self._order(sp, {"unit": fv.ids[j], "engage": True, "stand_m": stand, "label": f"station on {who}"}, g))
            elif a == "hold":
                if not gone:
                    if not on_her:
                        stand = max(_d(sp.reckoned(j), sp.r[i]), 1e3)
                        out.append(self._order(sp, {"unit": fv.ids[j], "engage": True, "stand_m": stand, "label": f"hold station on {who}"}, g))
                elif not (goal and goal["source"] == "ai" and tg.get("halt")):
                    out.append(self._back(sp, self._home(sp, "system", "hold station"), rest_only=True))
            elif a == "face" and not gone:
                u = sp.reckoned(j) - sp.r[i]
                u = u / max(np.linalg.norm(u), 1.0)
                if not sp.burning[i] and not float(sp.dir0[i] @ u) >= math.cos(math.radians(FACE_DEG)):
                    out.append(Order(sid, t, "face", target={"dir": u.tolist(), "label": f"face the {who}"}, source="ai",
                                     order_id=self._oid(t), by=sid))
            elif a == "fire" and not gone:
                out += self._fire(sp, j, w, who, node)
            elif a == "pass" and not gone:
                out.append(self._pass(sp, j, g, f"pass the {who}"))
            elif a == "correct" and not gone and not sp.burning[i]:
                out.append(self._correct(sp, j))
        return out

    def _focus_stack(self) -> bool:
        w = self.weapon("focus")
        return w is not None and w.stack is not None

    def _bow_off_dir(self, sp, ux: float, uy: float, uz: float, w) -> bool:
        if w is None or w.stack is None:
            return False
        di = sp.dir0[self.i]
        return (float(di[0]) * ux + float(di[1]) * uy + float(di[2]) * uz) < math.cos(math.radians(w.stack.trim_deg))

    def _fire(self, sp, j: int, w, who: str, node) -> list:
        fv, t, i, m = self.fv, sp.t, self.i, self.m
        sid, tick = fv.ids[i], self.o.tick_s
        rj, ri = sp.reckoned(j), sp.r[i]
        dx, dy, dz = float(rj[0]) - float(ri[0]), float(rj[1]) - float(ri[1]), float(rj[2]) - float(ri[2])
        d = math.sqrt(dx * dx + dy * dy + dz * dz)
        inv = 1.0 / max(d, 1.0)
        ux, uy, uz = dx * inv, dy * inv, dz * inv
        ws_i = fv.weapons[i]

        def in_reach(x) -> bool:
            return x is not None and (not x.effective_km or d <= x.effective_km * 1e3)

        chosen = [w] if in_reach(w) else []
        if "spine" in node.do:
            spine = next((x for x in ws_i if x.stack is not None and x not in chosen), None)
            if in_reach(spine):
                chosen.append(spine)
        ws = chosen + [x for x in ws_i if x.optic is not None and x not in chosen and x.effective_km and d <= x.effective_km * 1e3]
        if not ws:
            return []
        fired, out, keep, turn = dict(m.fired()), [], "hold-heading" in node.do, "turn-to-fire" in node.do
        u_list = [ux, uy, uz]
        burning = bool(sp.burning[i])
        tgt_id = fv.ids[j]
        for x in ws:
            every = tick if x.optic is not None else x.interval_s or self.o.minerva.cycle_s
            off = x.stack is not None and self._bow_off_dir(sp, ux, uy, uz, x)
            if off and (keep or (burning and not turn)):
                continue
            if t - fired.get(x.id, -math.inf) < every - 1e-6:
                continue
            extra, k = ({"dwell_s": tick}, 1) if x.optic is not None else ({}, max(1, int(tick / every + 1e-9)))
            if x.stack is not None:
                extra = {"salvos": k} if k > 1 else {}
            if off and burning:
                extra["turn"] = True
            elif off:
                out.append(Order(sid, t, "face", target={"dir": u_list, "label": f"spine on the {who}"}, source="ai",
                                 order_id=self._oid(t), by=sid))
            out.append(Order(sid, t, "fire", target={"weapon": x.id, "dir": u_list, "targets": [tgt_id],
                                                     "label": f"fire {x.label} at the {who}", **extra},
                             source="ai", order_id=self._oid(t, "fire"), by=sid))
            fired[x.id] = t + (k - 1) * every
        if out:
            m.shoot(t, fired)
        return out

    def exit(self, sp, rs, prof, goal, passed: bool = False) -> list:
        """Out of combat, to her ReadyStance."""
        m = self.m
        w_out = self.wings(sp, exiting=True)
        after = prof.after or rs.after
        back, post, j = m.at.back, m.at.post, m.at.target
        m.move(sp.t, node=READY, target=-1, back=None, post=None, closing=False, folded=False,
               left=m.at.left | {j} if passed and j >= 0 else m.at.left)
        if not rs.moves:
            return w_out
        if after == "resume" and back:
            got = self._back(sp, back)
            return w_out + ([got] if got is not None else [])
        if after == "post" and post:
            return w_out + [self._back(sp, post)]
        if after == "coast":
            return w_out + ([self._order(sp, {"label": "out of combat"}, 0.0, kind="coast")] if goal and goal["source"] == "ai" else [])
        return w_out + [self._back(sp, self._home(sp, "system", "hold station"), rest_only=True)]

    def readiness(self, sp, rs, pinging: bool) -> list:
        """Her readiness as her stance sets it."""
        m = self.m
        if (m.at.readiness or 3) == rs.readiness:
            if not m.at.readiness:
                m.move(sp.t, readiness=rs.readiness)
            return []
        sid, t, pinged = self.fv.ids[self.i], sp.t, m.at.pinged
        out = [Order(sid, t, "quarters", target={"level": rs.readiness, "label": f"{rs.label}: readiness {ROMAN[rs.readiness]}"},
                     source="ai", order_id=f"{sid}:ai-q@{t:.0f}", by=sid)]
        if rs.readiness == 1 and not pinging:
            out.append(Order(sid, t, "active", source="ai", order_id=f"{sid}:ai-ping@{t:.0f}", by=sid))
            pinged = True
        elif rs.readiness != 1 and pinging and pinged:
            out.append(Order(sid, t, "passive", source="ai", order_id=f"{sid}:ai-ping@{t:.0f}", by=sid))
            pinged = False
        m.move(t, readiness=rs.readiness, pinged=pinged)
        return out

    # ---- the orders it gives -----------------------------------------------------------------------
    def _oid(self, t: float, what: str = "") -> str:
        return f"{self.fv.ids[self.i]}:ai{'-' + what if what else ''}@{t:.0f}#{next(_n)}"

    def _order(self, sp, target: dict, g: float, kind: str = "goto") -> Order:
        sid = self.fv.ids[self.i]
        return Order(sid, sp.t, kind, target=target, g=g, source="ai", order_id=self._oid(sp.t), by=sid)

    def _cruise(self) -> float:
        spec = self.fv.spec[self.i]
        return spec.cruise_g[1] if spec is not None and spec.cruise_g else 0.5 * float(self.fv.accel[self.i]) / G0

    def _pass(self, sp, j: int, g: float, label: str) -> Order | None:
        i = self.i
        a, T = g * G0, 0.0
        if a <= 0 or not np.isfinite(sp.r[j]).all():
            return None
        rj, vj = sp.reckoned(j), sp.v0[j]
        for _ in range(30):
            D = rj + vj * T - sp.r[i] - sp.v[i] * T
            tb, was = math.sqrt(float(np.linalg.norm(D)) / a), T
            T = 1.5 * tb
            if abs(T - was) < 1e-9 * max(T, 1.0):
                break
        brg, el, _ = to_aer(D)
        sid = self.fv.ids[i]
        burn = {"bullseye": "system", "bearing": math.degrees(brg), "elevation": math.degrees(el), "g": g,
                "duration_s": tb, "pass": self.fv.ids[j], "label": label}
        return Order(sid, sp.t, "burn", burn=burn, source="ai", order_id=self._oid(sp.t), by=sid)

    def _correct(self, sp, j: int) -> Order | None:
        i = self.i
        r, v = sp.reckoned(j) - sp.r[i], sp.v0[j] - sp.v[i]
        T = -float(r @ v) / max(float(v @ v), 1e-9)
        miss = r + v * T
        if T <= 0 or float(np.linalg.norm(miss)) <= PASS_MISS * self.o.engage_m[i]:
            return None
        dv = miss / T
        a = self._cruise() * G0
        brg, el, _ = to_aer(dv)
        sid = self.fv.ids[i]
        burn = {"bullseye": "system", "bearing": math.degrees(brg), "elevation": math.degrees(el), "g": a / G0,
                "duration_s": float(np.linalg.norm(dv)) / a, "pass": self.fv.ids[j], "label": "pass: correction"}
        return Order(sid, sp.t, "burn", burn=burn, source="ai", order_id=self._oid(sp.t), by=sid)

    def _back(self, sp, back: dict, rest_only: bool = False) -> Order | None:
        fv, t, i = self.fv, sp.t, self.i
        tg, slot = back["target"], np.asarray(back.get("slot", (0.0, 0.0, 0.0)), dtype=float)
        if tg.get("pass") and not rest_only:
            burn = (sp.said.get(i) or {}).get("burn") or {}
            if burn.get("attack"):
                return None
            return self._order(sp, {"label": "pass on by", "attack": True, "pass": True}, 0.0, kind="coast")
        target = {**tg, "offset_m": slot.tolist()} if slot.any() else dict(tg)
        a = 0.9 * min(back["g"] * G0, float(fv.accel[i]))
        P0, P1 = (fv.point(tg, t), fv.point(tg, t + 60.0)) if "bullseye" in tg or "body" in tg else (None, None)
        if P0 is None or P1 is None or a <= 0:
            return self._order(sp, target, back["g"])
        d, w = P0 + slot - sp.r[i], sp.v[i] - (P1 - P0) / 60.0
        dist, speed = float(np.linalg.norm(d)), float(np.linalg.norm(w))
        brake = speed * speed / (2 * a)
        if not rest_only and float(w @ d) > 0 and brake <= dist:
            return self._order(sp, target, back["g"])
        stop = sp.r[i] + w * speed / (2 * a) - slot
        if "bullseye" in tg:
            az, el, rng = fv.bull(tg.get("player"), tg["bullseye"], t).aer(stop)
            rest = {"bullseye": tg["bullseye"], "player": tg.get("player"), "aer": [math.degrees(az) % 360, math.degrees(el), rng]}
        else:
            rest = {"body": tg["body"], "at_m": (stop - fv.bodies(t)[tg["body"]]).tolist()}
        done = rest_only or (tg.get("attack") and dist <= brake)
        label = tg.get("label") if rest_only else "brake to rest: attack-move done" if done else f"brake, then {tg.get('label') or 'back'}"
        rest.update(halt=True, label=label)
        if not done:
            rest["then"] = {**back, "slot": slot.tolist()}
        if slot.any():
            rest["offset_m"] = slot.tolist()
        return self._order(sp, rest, back["g"])

    def _home(self, sp, bid: str, label: str | None = None) -> dict:
        fv, t, i, o = self.fv, sp.t, self.i, self.o
        out = {"g": self._cruise(), "slot": [0.0, 0.0, 0.0]}
        place = (sp.said.get(i) or {}).get("place")
        if place and label is None:
            return {**out, "target": {**place, "label": f"back to {place.get('label') or 'her post'}"}}
        r = sp.r[i]
        bodies = fv.bodies(t)
        body = max((x for x in fv.pulls if x.kind != "star" and x.id in bodies),
                   key=lambda x: x.gm / max(float(np.sum((bodies[x.id] - r) ** 2)), 1.0), default=None)
        if bid == "system" and body is not None:
            return {**out, "target": {"body": body.id, "at_m": (r - bodies[body.id]).tolist(),
                                      "label": label or f"back to her post off {body.name}"}}
        player = o.player[o.view[i]]
        b = fv.bull(player, bid, t)
        az, el, rng = b.aer(r)
        return {**out, "target": {"bullseye": bid, "player": player, "aer": [math.degrees(az) % 360, math.degrees(el), rng],
                                  "label": label or "back to her post"}}
