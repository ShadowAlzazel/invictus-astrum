"""The OVERSEER: one fleet's ship AI, stepped tick to tick (docs/COMBAT.md)."""
from __future__ import annotations

import math

import numpy as np

from ..classis import DEAD, SHIP
from ..detect import SAMPLE_S
from ..entity import G0
from ..orders import BURN, COAST, GOTO, STANCE
from ..sim import Order
from .captain import Captain, _d
from .minerva import READY

WARM_W = 30e6                 # the warm ship a sensor's range is read against (RANGES "sensor")
NEAR_SLACK = 0.1              # est.: a ready ship looks if a sighting is within her reach and this share more
_ENTER_CODE = {"never": 0, "fired-on": 1, "seen": 2}


def player_of(world, sc, cid: str) -> str | None:
    """The player a unit's profiles are read as."""
    owner = world.factions.owner(sc.contacts[cid].faction)
    return next((p.id for p in world.players.values() if p.faction == owner), None)


def written(world, sc, cid: str, key: str) -> tuple[str | None, str | None]:
    """A unit's stance or profile as the scenario writes it."""
    for u in [cid, *world.trees.get(sc.id, {}).get(cid, {}).get("ancestors", [])]:
        if getattr(sc.contacts[u], key):
            return getattr(sc.contacts[u], key), u
    return None, None


class Overseer:
    """One fleet's OVERSEER: each ship's CAPTAIN (made when she is first visited), the lists of whom
    to visit, her ranges, what the scenario writes for her, and how far each has been decided
    for."""

    def __init__(self, world, sc, fleet):
        c, F, n = fleet.c, world.factions, len(fleet.c.row)
        self.world, self.minerva = world, world.minerva
        self.view = [F.owner(sc.contacts[c.ids[i]].faction) for i in range(n)]
        self.sides = sorted(set(self.view))
        self.vcode = np.array([self.sides.index(v) for v in self.view], dtype=np.int64)
        self.player = {v: next((p.id for p in world.players.values() if p.faction == v), None) for v in set(self.view)}
        self.written = [(written(world, sc, c.ids[i], "stance")[0], written(world, sc, c.ids[i], "profile")[0]) for i in range(n)]
        S = fleet.sensors
        self.sensor_m = np.zeros(n)                      # her passive suite's reach against a warm ship
        quiet = ~S.active
        np.maximum.at(self.sensor_m, S.row[quiet], np.sqrt(WARM_W / (4 * math.pi * S.thr[quiet])))
        km = lambda i, k: (getattr(c.spec[i], k, None) or 0.0) * 1e3 if c.spec[i] is not None else 0.0
        self.dazzle_m = np.array([km(i, "dazzle_km") for i in range(n)])
        self.engage_m = np.array([km(i, "engage_km") for i in range(n)])
        self.until = np.full(n, -np.inf)                 # each ship decided for up to here: its clock only moves on
        self.captains: list[Captain | None] = [None] * n
        self.engaged: set[int] = set()                   # in combat, able, not a wreck: looked at when due
        self.benched: set[int] = set()                   # in combat as her MINERVA stands, but unable or a wreck
        self.touched: set[int] = set()                   # set back (overrule): where they stand looked at again
        self.due = np.full(n, -np.inf)                   # an engaged ship is looked at again from here (pace)
        self.last_t = -np.inf
        self.tick_s = self.minerva.engaged_s             # an engaged ship's tick (ai.AI.front sets it: the level's battle tick)
        self.combat = True                               # whether ships engage (ai.AI.front sets it: the level's; off, none enters)
        self.ships = np.array([c.kind[i] == SHIP for i in range(n)])
        self.readied = np.zeros(n, dtype=np.int8)        # the readiness her orders last set (0: none yet)
        self.near: dict[str, tuple] = {}                 # side -> (block, its ready rows a sighting is in reach of)
        self.t0 = fleet.t0
        self.looked: dict[str, int] = {}                 # side -> the last block its ready ships looked in
        self._stood = (None, None)
        self._moving = (0, set(), np.inf)                # (book events looked at, ships ever given an attack-move or
        self._passes: dict[int, bool] = {}               # a patrol, the first engage order's moment);
                                                         # ship -> her attack-move passes on by (no braking to station)
        self._reach: dict = {}                           # (row, stance, profile) -> how far out a target takes her in
        self.passed_over: dict[str, dict[int, float]] = {}   # side -> its non-targets: rows its ships left silenced, and when

    # ---- whom a side passes over -----------------------------------------------------------------
    def pass_over(self, i: int, j: int, t: float) -> None:
        """Her side's ships target j no more."""
        self.passed_over.setdefault(self.view[i], {}).setdefault(j, t)

    def passed(self, i: int, j: int) -> bool:
        """Whether her side passes j over."""
        return j in self.passed_over.get(self.view[i], ()) and bool(self.fv.disarmed[j])

    def set_back(self, t: float) -> None:
        """Passed over from t on: not yet (it is decided again)."""
        for rows in self.passed_over.values():
            for j in [j for j, at in rows.items() if at >= t - 1e-9]:
                del rows[j]

    # ---- what each stands in ---------------------------------------------------------------------
    def standing(self, B, t: float) -> tuple[list, list, list, np.ndarray, np.ndarray]:
        """Every ship's ReadyStance, profile, the frame her stance was ordered in, the readiness her
        stance sets, and what takes her into combat at it, at t (kept until a stance is ordered,
        or a profile changed)."""
        k_st = B.stances_before(t + 2e-6)
        key = (B._st.ver, k_st, id(self.world.profiles_made))
        if self._stood[0] == key:
            return self._stood[1]
        st = B.stances[:k_st]
        stance, prof = [list(x) for x in zip(*self.written)] if self.written else ([], [])
        frame = ["system"] * len(stance)
        for e in st:
            g, i = B.of(e), int(B.ship[e])
            if "stance" in g.target:
                stance[i], frame[i] = g.target["stance"], g.target.get("frame", "system")
            if "profile" in g.target:
                prof[i] = g.target["profile"]
        prof = [self.world.profile(self.player[v], p) for v, p in zip(self.view, prof)]
        stance = [s or self.minerva.stance for s in stance]
        S = self.minerva.stances
        got = (stance, prof, frame, np.array([S[x].readiness for x in stance], dtype=np.int8),
               np.array([_ENTER_CODE[S[x].enter] for x in stance], dtype=np.int8))
        self._stood = (key, got)
        return got

    def stance(self, i: int, tg: dict, stance: str) -> str:
        cp = self.captains[i]
        on = ((cp.m.at.back or {}).get("target") or {}) if cp is not None and cp.m.engaged else tg
        return "aggressive" if on.get("attack") else "guard" if on.get("patrol") else stance

    def profile(self, i: int, tg: dict, prof):
        """The profile she fights by."""
        cp = self.captains[i]
        on = ((cp.m.at.back or {}).get("target") or {}) if cp is not None and cp.m.engaged else tg
        if not on.get("attack"):
            return prof
        M = self.minerva
        pid = M.attack_pass if on.get("pass") else M.attack_destroy if on.get("destroy") else M.attack_keep
        return self.world.profile(self.player[self.view[i]], pid)

    def reach_m(self, i: int, stance: str, prof) -> float:
        """How far out a target takes her into combat at a stance (her profile's, else the stance's)."""
        key = (i, stance, id(prof))
        got = self._reach.get(key)
        if got is None:
            r = prof.range.get(stance) or self.minerva.stances[stance].range
            got = self._reach[key] = float(r) * 1e3 if isinstance(r, (int, float)) else {
                "sensor": self.sensor_m[i], "half-sensor": self.sensor_m[i] / 2, "dazzle": self.dazzle_m[i],
                "weapons": self.engage_m[i]}.get(r, 0.0)
        return got

    def move_target(self, i: int, goal) -> dict:
        """The move she is on, as her stance reads it."""
        tg = dict(goal["target"]) if goal and goal.get("target") else {}
        if self._passes.get(i) and not tg.get("engage") and not tg.get("patrol") and not (tg.get("attack") and not tg.get("pass")):
            tg = {**tg, "attack": True, "pass": True, "label": tg.get("label") or "pass on by"}
        return tg

    def captain(self, i: int) -> Captain:
        if self.captains[i] is None:
            self.captains[i] = Captain(self, i)
        return self.captains[i]

    # ---- the stepping ------------------------------------------------------------------------------
    def ticked(self) -> set[int]:
        """The rows ticked finely: the engaged, and whom they engage."""
        out = set(self.engaged)
        for i in self.engaged:
            j = self.captains[i].m.at.target
            if j >= 0:
                out.add(j)
        return out

    def next_due(self, t: float) -> float:
        """When it is to be handed the fleet again."""
        nxt = self.t0 + (math.floor((t - self.t0) / self.minerva.block_s + 1e-9) + 1) * self.minerva.block_s
        if self.engaged:
            nxt = min(nxt, min(float(self.due[i]) for i in self.engaged))
        return max(nxt, self._on_tick(t + 1e-6))

    def _on_tick(self, t: float) -> float:
        return self.t0 + math.ceil((t - self.t0) / self.tick_s - 1e-9) * self.tick_s

    def wants(self, fv, t: float) -> dict[str, bool]:
        """The sides to picture at t, and whether each needs its tracks (what it sees)."""
        self.fv, B = fv, fv.book
        n0, moving, first = self._moving
        passes = self._passes
        if n0 < B.n:
            kinds = B.kind
            for e in range(n0, B.n):
                kind = int(kinds[e])
                if kind not in (GOTO, BURN, COAST):
                    continue
                g, ship = B.of(e), int(B.ship[e])
                tg = g.target if kind == GOTO else {}
                if tg.get("attack") or tg.get("patrol"):
                    moving = moving | {ship}
                    if tg.get("attack"):
                        passes[ship] = bool(tg.get("pass"))
                elif kind == BURN and g.burn.get("attack"):
                    moving = moving | {ship}
                    passes[ship] = True
                elif kind in (GOTO, COAST) and g.source not in ("ai", "auto"):
                    passes.pop(ship, None)
                if tg.get("engage"):
                    first = min(first, float(B.at[e]))
            self._moving = (B.n, moving, first)
        stance, prof, _, ready, enter = self.standing(B, t)
        k = int(np.floor((t - self.t0) / self.minerva.block_s + 1e-9))
        n = len(self.view)
        eng, mov = np.zeros(n, dtype=bool), np.zeros(n, dtype=bool)
        if self.engaged:
            eng[list(self.engaged)] = True
        eff_ready = ready
        if moving:
            act_mov = []
            for i in moving:
                if i >= n:
                    continue
                if self._passes.get(i):
                    act_mov.append(i)
                elif fv.goal[i] and fv.order[i] >= 0:
                    tg = B.of(int(fv.order[i])).target
                    if tg.get("attack") or tg.get("patrol"):
                        act_mov.append(i)
            if act_mov:
                mov[act_mov] = True
                eff_ready = ready.copy()
                eff_ready[act_mov] = 1
        due = eng & (t >= self.due - 1e-6)
        rest = self.ships & ~eng
        if not self.combat:
            enter_eff = np.zeros(n, dtype=np.int8)
        elif mov.any():
            enter_eff = np.where(mov, _ENTER_CODE[self.minerva.stances["aggressive"].enter], enter)
        else:
            enter_eff = enter
        fired_on_mask = rest & (enter_eff == 1)
        if fired_on_mask.any():
            targeted = set()
            for g in np.flatnonzero(fv.goal[:n] & (fv.order[:n] >= 0)):
                tg = B.of(int(fv.order[g])).target
                u = fv.row.get(tg.get("unit")) if tg.get("engage") else None
                if u is not None and u < n and self.view[u] != self.view[g]:
                    targeted.add(self.view[u])
            hit = np.array([v in targeted for v in self.sides])[self.vcode]
            fired_hit = fired_on_mask & hit
        else:
            fired_hit = np.zeros(n, dtype=bool)
        fresh = np.array([k > self.looked.get(v, -1) for v in self.sides])[self.vcode]
        woke = [i for i in self.benched if i < n and fresh[i] and fv.weapons[i] and not fv.wreck[i]]
        if woke:
            due[woke] = True
        touch = due | (rest & (self.readied != eff_ready)) | fired_hit
        out: dict[str, bool] = {}
        for i in np.flatnonzero(touch):
            v = self.view[i]
            out[v] = out.get(v, False) or bool(due[i])
        look: dict[str, list] = {}
        for i in np.flatnonzero(rest & (enter_eff == 2) & fresh):
            look.setdefault(self.view[i], []).append((int(i), "aggressive" if mov[i] else stance[i]))
        for v, rows in look.items():                      # ready ships look once a block, if the sweep has put
            profs = {i: self.profile(i, {"attack": True, "pass": self._passes[i]}, prof[i])
                     if i in moving and i in self._passes else prof[i] for i, _ in rows}
            near = self._near(fv, v, t, rows, profs, n)       # anything within reach of one
            self.near[v] = (k, near)
            if len(near):
                out[v] = True
            else:
                self.looked[v] = k
        return out

    def _near(self, fv, v: str, t: float, items: list, prof: dict, n: int) -> np.ndarray:
        rows = np.array([i for i, _ in items])
        own = self.vcode[:n] == self.sides.index(v)
        k = int(np.floor((t - fv.t0) / SAMPLE_S + 1e-9))
        got = fv.summary(v, own, k)
        live = (got["k"] >= 0) & (t - (fv.t0 + got["k"] * SAMPLE_S) <= fv.hold_s) & ~own
        if not live.any():
            return rows[:0]
        dt = t - fv.at[rows]
        R = fv.r[rows] + fv.v[rows] * dt[:, None]
        reach = np.array([self.reach_m(i, s, prof[i]) for i, s in items])
        reach = reach + (NEAR_SLACK * reach + 0.5 * G0 * dt * dt)
        D = np.linalg.norm(got["r"][live][None] - R[:, None], axis=2)
        return rows[(D <= reach[:, None]).any(axis=1)]

    def decide(self, sp, fv) -> list[Order]:
        """The side's ships on its lists, from its picture (sp) and the fleet's view (fv)."""
        side, t = sp.side, sp.t
        self.fv = fv
        stance, prof, frame, ready, _ = self.standing(fv.book, t)
        prof = list(prof)
        k = int(np.floor((t - self.t0) / self.minerva.block_s + 1e-9))
        block = k > self.looked.get(side.view, -1)
        near = self.near.get(side.view, (None, ()))
        near = set(near[1].tolist()) if block and near[0] == k else set()
        n = len(self.readied)
        mine = np.flatnonzero(side.own[:n] & self.ships)
        wreck, weapons = fv.wreck, fv.weapons
        woke = {i for i in self.benched if block and i < n and weapons[i] and not wreck[i]}
        B = fv.book
        eff_ready = ready.copy()
        for i in self._moving[1]:
            if i >= n:
                continue
            if self._passes.get(i) or (fv.goal[i] and fv.order[i] >= 0 and (
                (tg_ := B.of(int(fv.order[i])).target).get("attack") or tg_.get("patrol")
            )):
                eff_ready[i] = 1
        visit = (self.engaged | woke | set(sp.fired_on) | near
                 | set(mine[self.readied[mine] != eff_ready[mine]].tolist()))
        able = lambda i: fv.fmax[i] > 0 or bool(weapons[i])
        armed = lambda i: bool(weapons[i])
        rows = []
        for i in sorted(i for i in visit if i < n and side.own[i] and self.ships[i]):
            if fv.mode[i] == DEAD or not able(i) or wreck[i]:
                self.readied[i] = eff_ready[i]
            elif t >= self.until[i] - 1e-6:
                rows.append(i)
        ping = fv.pinging
        out, looking, again = [], [], {}
        for i in rows:
            cp = self.captain(i)
            m = cp.m
            if m.engaged and self.combat and t < self.due[i] - 1e-6 and i not in woke and self.readied[i] == eff_ready[i]:
                raw_g = (sp.said.V.said[sp.said.pic["mver"][i]] or {}).get("goal")
                if not raw_g or raw_g["source"] in ("ai", "auto"):
                    continue
            goal = (sp.said.get(i) or {}).get("goal")
            tg = self.move_target(i, goal)
            prof[i] = self.profile(i, tg, prof[i])
            plain = bool(goal) and goal["source"] not in ("ai", "auto") and not (tg.get("attack") or tg.get("patrol"))
            rs = self.minerva.stances[self.stance(i, tg, stance[i])]
            out += cp.readiness(sp, rs, bool(ping[i]))
            self.readied[i] = rs.readiness
            if m.engaged:
                if plain:
                    m.move(t, node=READY, target=-1, back=None, post=None)
                elif rs.enter == "never" or not self.combat:
                    out += cp.exit(sp, rs, prof[i], goal)
                elif armed(i) and (t >= self.due[i] - 1e-6 or i in woke):
                    held = (m.at.back, m.at.post)
                    got = cp.step(sp, rs, prof[i], goal)
                    if not m.engaged and rs.enter == "seen":
                        again[i] = got
                        looking.append((i, rs, goal, held))
                    else:
                        out += got
                    self.due[i] = self._on_tick(t + cp.pace(sp, prof[i]))
                continue
            if plain or rs.enter == "never" or not self.combat or not armed(i):
                continue
            if rs.enter == "fired-on":
                reach = self.reach_m(i, rs.id, prof[i])
                foes = [a for a in sp.fired_on.get(i, []) if _d(sp.r[a], sp.r[i]) <= reach]
                if foes:
                    j = min(foes, key=lambda a: _d(sp.r[a], sp.r[i]))
                    out += cp.enter(sp, j, goal, frame[i], prof[i], rs)
                    self.due[i] = self._on_tick(t + cp.pace(sp, prof[i]))
            elif block and i in near:
                looking.append((i, rs, goal))
        self.until[mine] = np.maximum(self.until[mine], t)
        if looking:
            out += self._look(sp, looking, prof, frame)
        for i, got in again.items():
            if not self.captains[i].m.engaged:
                out += got
        if block:
            self.looked[side.view] = k
        for i in self.engaged | self.benched | self.touched | set(rows):
            cp = self.captains[i] if i < n else None
            if cp is None or cp.m.history[-1].node == READY:
                self.engaged.discard(i)
                self.benched.discard(i)
            elif able(i) and armed(i) and not wreck[i]:
                self.engaged.add(i)
                self.benched.discard(i)
            else:
                self.engaged.discard(i)
                self.benched.add(i)
        self.touched = set()
        self.last_t = max(self.last_t, t)
        return [o for o in out if o is not None]

    def _look(self, sp, items: list, prof: list, frame: list) -> list:
        side = sp.side
        I = np.array([i for i, *_ in items], dtype=np.int64)
        seen = sp.shown & ~sp.old & ~side.own
        live = seen & ~sp.wrecked
        hostile = live & sp.identified & side.hostile
        bogey = live & ~sp.identified
        H = np.array(["hostile" in prof[i].targets for i in I])[:, None]
        U = np.array(["unknown" in prof[i].targets for i in I])[:, None]
        near = (hostile[None] & H) | (bogey[None] & U)
        S = np.array([prof[i].scuttle for i in I])
        if S.any():
            wreck = seen & sp.wrecked & ~self.fv.destroyed[: len(seen)]
            near[S] |= ((wreck & sp.identified & side.hostile)[None] & H[S]) | ((wreck & ~sp.identified)[None] & U[S])
        skip = [j for j in self.passed_over.get(side.view, ()) if self.fv.disarmed[j]]
        if skip:
            near[np.ix_(~S, skip)] = False
        cand = np.flatnonzero(near.any(axis=0))
        if not len(cand):
            return []
        near_c = near[:, cand]
        D = np.linalg.norm(sp.r[cand][None] - sp.r[I][:, None], axis=2)
        reach = np.array([self.reach_m(it[0], it[1].id, prof[it[0]]) for it in items])
        near_c &= D <= reach[:, None]
        if not near_c.any():
            return []
        on = np.zeros(len(cand))
        cand_pos = {int(j): idx for idx, j in enumerate(cand.tolist())}
        for k in self.engaged:
            j = self.captains[k].m.at.target
            if self.view[k] == side.view and j in cand_pos:
                on[cand_pos[j]] += 1
        out = []
        for a in np.argsort([D[a][near_c[a]].min() if near_c[a].any() else np.inf for a in range(len(items))], kind="stable"):
            i, rs, goal, *held = items[a]
            cp = self.captains[i]
            if cp.m.at.left:
                for lj in cp.m.at.left:
                    if lj in cand_pos:
                        near_c[a, cand_pos[lj]] = False
            if near_c[a].any():
                c = np.flatnonzero(near_c[a])
                key = D[a][c] if prof[i].pick == "nearest" else on[c] * 1e30 + D[a][c]
                ci = int(c[np.argmin(key)])
                on[ci] += 1
                j = int(cand[ci])
                out += cp.enter(sp, j, goal, frame[i], prof[i], rs, *held)
                self.due[i] = self._on_tick(sp.t + cp.pace(sp, prof[i]))
        return out

    # ---- for the map -----------------------------------------------------------------------------
    def place_of(self, i: int, prof) -> dict:
        """Where she stands in her MINERVA, as her CAPTAIN last moved it."""
        cp = self.captains[i] if i < len(self.captains) else None
        if i in self.benched:
            return {"node": READY, "label": "out of the fight", "engaged": False}
        if cp is None or not cp.m.engaged:
            return {"node": READY, "label": "ready", "engaged": False}
        node = self.world.engagement(prof).nodes.get(cp.m.at.node)
        return {"node": cp.m.at.node, "label": node.label if node else cp.m.at.node, "engaged": True}
