"""The ship AI (astrum/shipai)."""
import json

import numpy as np
import pytest

from astrum.config import ROOT
from astrum.shipai import EXIT, READY, Machine, Node, load_minerva
from test_combat import _ai, _app, _drive, _hunt


def test_the_minerva_holds_each_stances_readiness_and_holds_ground_by_default(tmp_path):
    M = load_minerva(ROOT / "data" / "minerva.toml")
    assert M.stance == "hold"
    assert {k: s.readiness for k, s in M.stances.items()} == {"aggressive": 1, "guard": 1, "hold": 2, "return-fire": 2, "hold-fire": 3}
    assert M.stances["hold"].moves is False and M.stances["hold-fire"].enter == "never"
    f = tmp_path / "m.toml"
    f.write_text('[minerva]\nstance = "charge"\nblock_s = 0\n[stance.aggressive]\nreadiness = 4\nenter = "seen"\nafter = "home"\n')
    with pytest.raises(ValueError) as e:
        load_minerva(f)
    for x in ("stance is one of", "block_s", "[stance.guard] is needed", "readiness is 1, 2 or 3", "after is one of", "range is one of"):
        assert x in str(e.value)


def test_a_node_is_left_from_the_next_tick_and_after_its_wait():
    m = Machine(0.0)
    node = Node("lost", "lost", ("hold",), wait_s=600.0, on=(("always", EXIT),))
    m.move(100.0, node="lost", target=3)
    assert m.engaged and m.next(100.0, node, lambda c: True) is None
    assert m.next(650.0, node, lambda c: True) is None and m.next(700.0, node, lambda c: True) == EXIT
    tick = Node("await", "await", on=(("destroyed", EXIT), ("alive", "hold")))
    m.move(800.0, node="await")
    assert m.next(810.0, tick, {"destroyed": False, "alive": True}.get) == "hold"
    m.back_to(200.0)
    assert (m.at.node, m.at.since) == ("lost", 100.0)
    m.back_to(50.0)
    assert m.at.node == READY and not m.engaged


def _ghost(tmp_path, map):
    c, world = _app(tmp_path)
    fleet = world.fleet(world.scenarios["sol-demo"])
    c.app.state.sim.host.ai.tick["sol-demo"] = 10.0
    t = fleet.t0 + 600
    assert _hunt(c, t, "aggressive", unit="tf3-es-1", map=map) == 200
    assert c.post("/api/order", json={"scenario": "sol-demo", "view": "master", "unit": "ghost-1", "t": t, "cold": True}).status_code == 200
    c.post("/api/order", json={"scenario": "sol-demo", "view": "master", "unit": "ghost-1", "t": t, "g": 0.3,
                               "target": {"unit": "tf3-es-1"}})
    fleet.reach(t + 44 * 3600)
    i, j = fleet.c.row["tf3-es-1"], fleet.c.row["ghost-1"]
    cap = c.app.state.sim.host.ai.overseer(world.scenarios["sol-demo"], fleet)
    path = [p.node for k, p in enumerate(cap.captains[i].m.history) if not k or p.node != cap.captains[i].m.history[k - 1].node]
    return fleet, cap, i, j, path, [e for e in fleet.combat.log if e.ship == i]


def test_the_spinal_loop_closes_firing_and_passes_a_silenced_target_over(tmp_path):
    """The root's map: she closes to station at her spinal battery's envelope, firing at every tick
    within its effective reach (turn-to-fire: she slews onto the target for the shot without
    dropping her course), her optics held on the target within their dazzle range (each shot a
    WeaponEngageOrder in the book, resolved by the combat book)."""
    fleet, cap, i, j, path, shots = _ghost(tmp_path, "root")
    assert path == ["ready", "close", "ready"]
    B = fleet.book
    turned = [e for e in B.queue if B.ship[e] == i and B.of(e).target.get("turn")]
    assert turned and not _ai(fleet, ("coast",))
    light = [e for e in shots if e.weapon != "spinal"]
    assert fleet.combat.weapon(i, "spinal").reach_km == 49800
    assert {e.weapon for e in light} == {"domes", "strips"} and max(e.result["range_km"] for e in light) <= 40000
    S = fleet.combat.systems
    left = cap.passed_over["arcvs"][j]
    assert cap.captains[i].m.at.node == "ready" and all(e.t <= left for e in shots) and not fleet.combat.out(fleet, j)
    back = [o for o in S.log if o.of is not None and o.row == j and o.kind == "weapon"]
    assert len(back) == 3 and all(o.t - o.of.t == pytest.approx(S.care_of(j, "weapon").fix_s) and o.of.t <= left + 1 for o in back)
    assert S.state(j)["weapon"]["operational"] == 3 and not fleet.combat.disarmed_rows(fleet, len(fleet.c.row))[j]
    assert len(_ai(fleet, ("fire",))) == len(shots)


@pytest.mark.slow
def test_pursuit_takes_her_till_destroyed(tmp_path):
    """Pursuit: station, then fire until she is destroyed outright, past disabled."""
    fleet, cap, i, j, path, shots = _ghost(tmp_path, "pursuit")
    assert path == ["ready", "close", "fire", "ready"]
    S = fleet.combat.systems
    assert fleet.combat.destroyed_rows(fleet, fleet.c.n)[j] and all(st["operational"] == 0 for st in S.state(j).values())
    took = {(o.kind, o.by.split(" ")[1]) for s in S.lists for o in S.lists[s] if o.row == j}
    assert S.dazzled.get(j) and ("sensor", "spinal") in took
    gone = max(e.t for e in shots if e.harm and e.harm["destroyed"])
    assert all(e.t <= gone for e in shots) and not (fleet.sensors.off_from[[m for m, (r, _, _) in enumerate(fleet.sensors.mounts)
                                                                          if r == j]] > fleet.sweeper.flown_minute()).any()
    assert not cap.passed_over.get("arcvs")


def test_search_and_destroy_passes_each_target_once_and_coasts_on(tmp_path):
    """Search and Destroy: a burn through where the side reckons the target will be, corrected after
    the burn while the miss is over PASS_MISS of her reach; out of combat once going away from
    it, on as she goes (the profile's after: coast), and that target left."""
    c, world = _app(tmp_path)
    fleet = world.fleet(world.scenarios["sol-demo"])
    t = fleet.t0 + 600
    assert c.post("/api/order", json={"scenario": "sol-demo", "player": "arcvs", "unit": "tf3-es-1", "t": t,
                                      "profile": "search-and-destroy", "stance": "aggressive"}).status_code == 200
    _drive(c, t, t + 34 * 3600)
    burns = [x for x in _ai(fleet, ("burn",)) if x[1] == "tf3-es-1"]
    assert burns and burns[0][3] == "pass the bogey"
    i, j = fleet.c.row["tf3-es-1"], fleet.c.row["ghost-1"]
    pos = [fleet.positions_at(x) for x in np.arange(t + 30 * 3600, t + 34 * 3600, 60.0)]
    miss = min(np.linalg.norm(p["tf3-es-1"] - p["ghost-1"]) for p in pos)
    assert miss < 0.25 * fleet.c.spec[i].engage_km * 1e3
    assert np.linalg.norm(fleet.c.v[i] - fleet.c.v[j]) > 1e5
    cap = c.app.state.sim.host.ai.overseer(world.scenarios["sol-demo"], fleet)
    assert j in cap.captains[i].m.at.left and not any(x[2] == "goto" for x in _ai(fleet) if x[1] == "tf3-es-1")


def test_the_map_is_told_her_readiness_and_where_her_minerva_stands(tmp_path):
    c, world = _app(tmp_path)
    host = c.app.state.sim.host
    fleet = world.fleet(world.scenarios["sol-demo"])
    t = fleet.t0 + 600
    _hunt(c, t)
    _drive(c, t, t + 3600)
    q = lambda T: json.loads(host.frame({"system": "sol", "t": T, "scenario": "sol-demo", "view": "arcvs"},
                                        conn=("arcvs", "q")))["ships"].get("tf3-es-1", {}).get("quarters")
    assert q(t - 300) == 3 and q(t + 3600) == 1
    e = c.get("/api/engagement/sol-demo/tf3-es-1", params={"player": "arcvs", "t": t + 3600}).json()
    assert (e["combat"]["quarters"], e["combat"]["state"], e["readiness"]) == (1, "Aggressive: readiness I", 1)
    assert e["minerva"] == {"node": "close", "label": "Close to station", "engaged": True}
    assert "combat" not in c.get("/api/engagement/sol-demo/tf-3", params={"player": "arcvs", "t": t + 3600}).json()


def test_the_profiles_say_their_engagements_and_the_minerva_for_the_map(tmp_path):
    c, _ = _app(tmp_path)
    got = c.get("/api/profiles", params={"player": "arcvs"}).json()
    root = got["profiles"][0]
    assert root["root"] and root["engagement"]["start"] == "close" and set(root["engagement"]["nodes"]) >= {"close", "fire", "lost"}
    assert got["minerva"]["stance"] == "hold" and got["minerva"]["stances"]["aggressive"]["readiness"] == 1
    assert got["stances"]["hold"].startswith("Hold ground:") and {"station", "fire"} <= set(got["actions"])
    assert "spines" not in got and "focus-stack" in got["conditions"]
    assert {n.get("spine") for n in root["engagement"]["nodes"].values()} == {None}
    bal = next(p for p in got["profiles"] if p["id"] == "ballistic")
    assert bal["name"] == "Ballistic orders" and set(bal["engagement"]["nodes"]) == {"close", "keep", "coast", "lost"}
    used = {w["if"] for p in got["profiles"] for n in p["engagement"]["nodes"].values() for w in n["on"]}
    assert used <= set(got["conditions"])


def test_a_quiet_scenario_is_not_pictured_for_the_ship_ai(tmp_path, monkeypatch):
    """Ready ships look once a block only if the sweep holds a ship within reach of one (_near)."""
    from astrum import pictures as P
    c, world = _app(tmp_path)
    sc = world.scenarios["sol-demo"]
    fleet = world.fleet(sc)
    seen = []
    real = P.Pictures.side_picture
    monkeypatch.setattr(P.Pictures, "side_picture", lambda self, sc, fl, view, t, pic, tracks=True:
                        seen.append((view, tracks)) or real(self, sc, fl, view, t, pic, tracks))
    t = fleet.t0 + 600
    fleet.reach(t + 6 * 3600)
    assert not any(tr for _, tr in seen) and len(seen) == 4
    assert {x[3] for x in _ai(fleet, ("quarters",)) if x[1].startswith("tf2")} == {"Return fire: readiness II"}


def test_a_stack_off_the_aim_follows_the_node_and_her_focus():
    """Standing orders, and a coast."""
    from types import SimpleNamespace

    from astrum.combat import Weapon
    from astrum.optics import Optic
    from astrum.salvo import Stack
    from astrum.shipai.captain import Captain
    from astrum.shipai.minerva import Node

    stack = Weapon(0, "spinal", "spinal", "energy", 1, 1500.0, "stack", True,
                   Stack(8, 1.0, 1.0, 0.01, 0.1, 1.0, 10.0, 2.0), 1, True, None, 100000.0)
    light = Weapon(1, "strips", "strips", "energy", 1, None, "strip", False, None, 1, True, Optic(1, 1.0, 1.0, 40000.0), None)
    pic = SimpleNamespace(t=100.0, r=np.array([[0.0, 0.0, 0.0], [1000.0, 0.0, 0.0]]),
                          dir0=np.array([[0.0, 1.0, 0.0], [1.0, 0.0, 0.0]]), burning=np.array([True, False]),
                          shown=np.array([True, True]), old=np.array([False, False]), identified=np.array([True, False]))
    pic.reckoned = lambda j: pic.r[j]
    ov = SimpleNamespace(t0=0.0, tick_s=10.0, minerva=SimpleNamespace(cycle_s=60.0, station_share=0.9),
                         fv=SimpleNamespace(ids=["kiki", "ghost"], weapons=[[stack, light]], spec=[None, None]))
    cap = Captain(ov, 0)
    cap._cruise = lambda: 0.3
    cap.weapon = lambda kind: stack
    cap.envelope_m = lambda w: 1e6

    def fire(battery, node):
        cap.m = Machine(0.0)
        return [o.kind for o in cap._fire(pic, 1, battery, "bogey", node)]

    def kinds(node_id, burning, aimed=False, battery=stack):
        pic.burning[0] = burning
        pic.dir0[0] = np.array([1.0, 0.0, 0.0] if aimed else [0.0, 1.0, 0.0])
        do = {"keep": ("fire", "spine", "hold-heading"), "coast": ("fire", "spine")}.get(node_id, ("fire",))
        node = Node(node_id, node_id, do, weapon="focus")
        return fire(battery, node)

    assert kinds("close", True) == ["fire"] and kinds("keep", True) == ["fire"] and kinds("coast", True) == ["fire"]
    assert kinds("close", False) == ["face", "fire", "fire"] and kinds("coast", False) == ["face", "fire", "fire"]
    assert kinds("keep", False) == ["fire"]
    assert kinds("keep", True, aimed=True) == ["fire", "fire"] and "face" not in kinds("close", False, aimed=True)
    dome = Weapon(1, "domes", "domes", "energy", 1, 40000.0, "dome", True, None, 1, True, Optic(5, 1.0, 1.0, 40000.0), None)
    ov.fv.weapons[0] = [dome, stack]
    cap.weapon = lambda kind: dome
    off = kinds("coast", False, battery=dome)
    assert off == ["fire", "face", "fire"]
    assert fire(dome, Node("close", "close", ("fire",))) == ["fire"]

    pic.burning[0], pic.dir0[0] = True, np.array([0.0, 1.0, 0.0])
    ov.fv.weapons[0] = [stack, light]
    cap.weapon = lambda kind: stack
    rs = SimpleNamespace(moves=True)

    def do(node):
        cap.m = Machine(0.0)
        cap.m.move(pic.t, target=1)
        return [o.kind for o in cap._do(pic, node, rs, None)]

    coasting = Node("coast", "Coast", ("station", "fire"), weapon="focus")
    assert do(coasting) == ["goto", "fire"]
    keeping = Node("keep", "Keep", ("fire",), weapon="focus")
    assert do(keeping) == ["fire"]


def test_reckoned_includes_gravity_over_relay_age():
    """Ballistic dead-reckoning includes 0.5*g*age^2 so relayed tracks near a gravity well stay on target."""
    from types import SimpleNamespace
    from astrum.pictures import SidePicture

    r0 = np.array([[1.08e11, 0.0, 0.0]])             # ~Venus orbit (0.72 AU)
    v0 = np.array([[0.0, 35000.0, 0.0]])
    gm = 1.3271244e20                                # Sun GM
    age = 120.0
    fl = SimpleNamespace(_pulls=[SimpleNamespace(id="sun")], _gms=np.array([gm]), _bodies=lambda t: {"sun": np.zeros(3)})
    sp = SidePicture(None, fl, None, 0.0, r0, v0, np.zeros((1, 3)), np.array([False]),
                     np.array([True]), np.array([True]), np.array([False]), age=np.array([age]))
    got = sp.reckoned(0)
    expected_dx = -0.5 * (gm / (1.08e11 ** 2)) * age * age
    assert got[0] - r0[0, 0] == pytest.approx(expected_dx, abs=1e-3)
    assert abs(expected_dx) > 70.0                   # ~82 m shift that linear r + v*age missed
    assert got[1] == pytest.approx(v0[0, 1] * age, rel=1e-9)


def test_captain_folds_wings_when_lit_and_unfolds_when_safe(tmp_path):
    """C6 (TORMENTA §6.7.1): CAPTAIN folds wings onto thermal store when lit by optical fire,
    unfolds once safe/exiting, and never overrides a player's manual stealth cold order."""
    from test_combat import _app
    from astrum.shipai.view import View

    c, world = _app(tmp_path)
    sc = world.scenarios["sol-demo"]
    fleet = world.fleet(sc)
    ov = c.app.state.sim.host.ai.overseer(sc, fleet)
    i = fleet.c.row["tf3-es-1"]
    assert fleet.c.coldt[i] > 0 and fleet.c.store[i] > 0 and not fleet.c.cold[i]
    t = fleet.t0 + 600.0
    fleet.at(t)
    cp = ov.captain(i)
    ov.fv = View(fleet, t)
    sp = type("SP", (), {"t": t})()

    # Not lit -> no wing order
    assert cp.wings(sp) == []
    # Lit by radiator-threatening optical fire -> folds wings
    fleet.combat.systems.mark_lit(i, t - 10.0, t + 20.0)
    ov.fv = View(fleet, t)
    ords = cp.wings(sp)
    assert len(ords) == 1 and ords[0].kind == "cold" and cp.m.at.folded
    fleet.command(*ords)
    assert bool(fleet.c.cold[i])

    # Still lit -> stays folded, no duplicate order
    ov.fv = View(fleet, t + 10.0)
    sp2 = type("SP", (), {"t": t + 10.0})()
    assert cp.wings(sp2) == []

    # No longer lit -> unfolds because CAPTAIN folded them
    fleet.at(t + 60.0)
    ov.fv = View(fleet, t + 60.0)
    sp3 = type("SP", (), {"t": t + 60.0})()
    ords = cp.wings(sp3)
    assert len(ords) == 1 and ords[0].kind == "warm" and not cp.m.at.folded
    fleet.command(*ords)
    assert not bool(fleet.c.cold[i])

    # Player manual stealth cold order -> CAPTAIN must NOT unfold it
    from astrum.sim import Order
    fleet.at(t + 70.0)
    fleet.command(Order("tf3-es-1", t + 70.0, "cold", source="map"))
    assert bool(fleet.c.cold[i]) and not cp.m.at.folded
    ov.fv = View(fleet, t + 80.0)
    assert cp.wings(type("SP", (), {"t": t + 80.0})(), exiting=True) == []


def test_fire_batch_matches_sequential_fire(tmp_path):
    """C1: CombatBook.fire_batch produces the same hits, harm, and events as sequential fire."""
    from test_combat import _app
    from astrum.orders import FIRE, Given

    c1, w1 = _app(tmp_path / "a")
    c2, w2 = _app(tmp_path / "b")
    f1, f2 = w1.fleet(w1.scenarios["sol-demo"]), w2.fleet(w2.scenarios["sol-demo"])
    t = f1.t0 + 600.0
    f1.at(t); f2.at(t)
    shooters = ["kiki-1", "kiki-2"]
    tgt = "raider-1"
    for f in (f1, f2):
        # Put shooters within 5,000 km of raider-1, bow aimed straight at her
        j = f.c.row[tgt]
        for k, s in enumerate(shooters):
            i = f.c.row[s]
            f.c.r[i] = f.c.r[j] + np.array([5e6 + k * 1e5, 0.0, 0.0])
            f.c.v[i] = f.c.v[j].copy()
            f.c.dir[i] = np.array([-1.0, 0.0, 0.0])
            f.c.t[i] = f.c.t[j] = t
    batch = []
    for s in shooters:
        i = f1.c.row[s]
        for wid, extra in (("spinal", {"salvos": 3}), ("optical", {"dwell_s": 30.0})):
            g = Given(oid=f"{s}:{wid}", by=s, kind=FIRE, at=t,
                      target={"weapon": wid, "dir": [-1.0, 0.0, 0.0], "targets": [tgt], **extra}, source="ai")
            batch.append((i, t, g))
    # Sequential on f1
    for i, at, g in batch:
        if not f1.combat.out(f1, i):
            ev = f1.combat.fire(f1, i, at, g)
            if ev is not None and ev.harm:
                for k in ev.targets:
                    f1._wreck(k, ev.harm)
    # Batched on f2
    f2.combat.fire_batch(f2, batch, on_harm=f2._wreck)
    assert [(e.ship, e.weapon, e.what, e.result, e.harm) for e in f2.combat.log] == \
           [(e.ship, e.weapon, e.what, e.result, e.harm) for e in f1.combat.log]


def test_holding_on_burning_unit_chases_under_thrust(tmp_path):
    """C5: a ship holding on an engaged unit chases under thrust when the target burns away."""
    from test_combat import _app
    from astrum.sim import Order

    c, world = _app(tmp_path)
    sc = world.scenarios["sol-demo"]
    fleet = world.fleet(sc)
    t0 = fleet.t0 + 600.0
    fleet.at(t0)
    chaser, prey = "tf3-es-1", "tf3-es-2"
    i, j = fleet.c.row[chaser], fleet.c.row[prey]
    fleet.command(Order(chaser, t0, "coast", source="map"), Order(prey, t0, "coast", source="map"))
    # Start chaser 2,000 km off prey, matching velocity
    fleet.c.r[i] = fleet.c.r[j] + np.array([2e6, 0.0, 0.0])
    fleet.c.v[i] = fleet.c.v[j].copy()
    fleet.c.t[i] = fleet.c.t[j] = t0
    fleet.command(
        Order(prey, t0 + 1.0, "burn", burn={"g": 0.2, "bullseye": "system", "bearing": 0.0, "elevation": 0.0, "duration_s": 1200.0}, source="map"),
        Order(chaser, t0 + 1.0, "goto", target={"unit": prey, "engage": True, "stand_m": 2e6, "label": "hold"}, g=0.3, source="map"),
    )
    fleet.at(t0 + 1201.0)
    # Prey accelerated at 0.2 g for 1200 s (~1,412 km displacement); chaser must actively burn and hold near 2,000 km
    dist_km = float(np.linalg.norm(fleet.c.r[i] - fleet.c.r[j])) / 1e3
    assert fleet.c.dvs[i] > 1500.0, f"chaser barely burned: dv={fleet.c.dvs[i]}"
    assert dist_km < 2500.0, f"chaser fell behind burning target: dist={dist_km:.0f} km"

