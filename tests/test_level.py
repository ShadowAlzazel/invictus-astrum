"""A game LEVEL (astrum/level.py)."""
import time
from types import SimpleNamespace

import pytest

from astrum.level import Clock, load_levels


def _write(tmp_path, name, text):
    (tmp_path / name).write_text(text, encoding="utf-8")


def test_levels_are_checked_and_every_system_is_a_level_alone(tmp_path):
    systems = {"sol": SimpleNamespace(name="Sol"), "tr": SimpleNamespace(name="TRAPPIST-1")}
    scenarios = {"demo": SimpleNamespace(system="sol"), "far": SimpleNamespace(system="tr")}
    _write(tmp_path, "a.toml", '[level]\nid = "a"\nname = "A"\nwarp = 600\n[[system]]\nid = "sol"\nscenario = "demo"\n[[system]]\nid = "tr"\n')
    _write(tmp_path, "b.toml", '[level]\nid = "b"\n[[system]]\nid = "sol"\nscenario = "demo"\n')
    _write(tmp_path, "c.toml", '[level]\nid = "c"\n[[system]]\nid = "sol"\nscenario = "far"\n')
    _write(tmp_path, "d.toml", '[level]\nid = "d"\n[[system]]\nid = "nowhere"\n')
    levels, problems = load_levels(tmp_path, systems, scenarios)
    a = levels["a"]
    assert a.warp == 600 and [x.id for x in a.systems] == ["sol", "tr"] and a.scenarios == ["demo"] and a.scenario_in("tr") is None
    assert "already played in level 'a'" in problems["b.toml"] and "not one of its scenarios" in problems["c.toml"]
    assert "no such system" in problems["d.toml"]
    assert levels["system:tr"].systems[0].id == "tr" and levels["system:tr"].scenarios == [] and levels["system:tr"].source is None


def test_the_clock_runs_at_its_warp_and_stands_paused():
    c = Clock(1000.0, 3600.0, paused=True)
    t0 = c.now()
    time.sleep(0.05)
    assert c.now() == t0 == 1000.0
    c.set(paused=False)
    time.sleep(0.1)
    assert 1000 + 3600 * 0.08 < c.now() < 1000 + 3600 * 0.5
    c.set(warp=0)
    t1 = c.now()
    time.sleep(0.03)
    assert c.now() == pytest.approx(t1) and c.as_dict()["warp"] == 0.0


def test_a_level_is_started_by_the_host_and_its_moment_is_the_servers():
    """Nothing runs before the host starts it."""
    import json
    from astrum.app import create_app
    from astrum.simhost import SimHost
    world = create_app().state.world
    host = SimHost(world)
    req = {"level": "cislunar", "system": "sol", "player": "arcvs"}
    assert json.loads(host.frame(req))["stopped"] == "cislunar"
    assert host.handle("level", {"id": "cislunar", "do": "pause"})["status"] == 409
    start = world.level_start(world.levels["cislunar"])
    r = host.handle("level", {"id": "cislunar", "do": "start"})
    assert r["ok"] and r["clock"]["t"] == pytest.approx(start, abs=3600)
    host.handle("level", {"id": "cislunar", "do": "pause"})
    now = host.clocks["cislunar"].now()
    m = json.loads(host.frame({**req, "lead": 0.2, "t": 0}))
    assert m["clock"]["paused"] and m["clock"]["t"] == pytest.approx(now) and m["t"] == pytest.approx(now) and len(m["ships"]) > 100
    host.handle("level", {"id": "cislunar", "do": "warp", "warp": 600})
    host.handle("level", {"id": "cislunar", "do": "run"})
    m = json.loads(host.frame({**req, "lead": 0.2}))
    lead = m["t"] - m["clock"]["t"]
    assert 600 * 0.2 - 1 <= lead < 600 * (0.2 + 0.05) + 1
    o = host.handle("order", {"scenario": "sol-demo", "unit": "kiki-1", "player": "arcvs", "t": start - 1e6, "g": 0.3,
                              "target": {"bullseye": "burn", "aer": [90, 0, 30000]}})
    issued = o["reply"]["ship"]["goal"]["issued"]
    assert o["ok"] and issued == pytest.approx(host.clocks["cislunar"].now(), abs=600)
    fleet = world.fleets["sol-demo"]
    assert fleet.t0 == pytest.approx(start)
    host.handle("level", {"id": "cislunar", "do": "restart"})
    assert "sol-demo" not in world.fleets and host.clocks["cislunar"].now() == pytest.approx(start, abs=60)
    json.loads(host.frame(req))
    assert world.fleets["sol-demo"] is not fleet and not world.fleets["sol-demo"].c.goal.any()
    assert host.handle("level", {"id": "cislunar", "do": "stop"}) == {"ok": True, "clock": None}
    assert "cislunar" not in host.clocks and "sol-demo" not in world.fleets
    host.stop()


def test_a_running_level_is_flown_watched_or_not():
    """The run-ahead is the levels' tick."""
    from astrum.app import create_app
    from astrum.simhost import SimHost
    world = create_app().state.world
    host = SimHost(world, run_ahead=True)
    try:
        host.handle("level", {"id": "cislunar", "do": "start"})
        host.handle("level", {"id": "cislunar", "do": "pause"})
        now = host.clocks["cislunar"].now()
        deadline = time.monotonic() + 20
        while "sol-demo" not in world.fleets and time.monotonic() < deadline:
            time.sleep(0.05)
        f = world.fleets["sol-demo"]
        while f.t < now + 600 and time.monotonic() < deadline:
            time.sleep(0.05)
        assert f.t >= now + 600
    finally:
        host.stop()


def test_the_battle_tick_is_the_host_s():
    """A level's clock carries its battle tick, one of the MINERVA's (data/minerva.toml ticks),
    engaged_s until the host sets another."""
    import json
    from astrum.app import create_app
    from astrum.simhost import SimHost
    world = create_app().state.world
    host = SimHost(world, run_ahead=True)
    try:
        r = host.handle("level", {"id": "cislunar", "do": "start"})
        assert r["clock"]["tick_s"] == world.minerva.engaged_s and r["clock"]["ticks"] == list(world.minerva.ticks)
        assert host.handle("level", {"id": "cislunar", "do": "tick", "tick_s": 7})["status"] == 400
        assert host.handle("level", {"id": "cislunar", "do": "tick", "tick_s": 60})["clock"]["tick_s"] == 60
        m = json.loads(host.frame({"level": "cislunar", "system": "sol", "player": "arcvs"}))
        assert m["clock"]["tick_s"] == 60
        deadline = time.monotonic() + 20
        while host.ai.tick.get("sol-demo") != 60 and time.monotonic() < deadline:
            time.sleep(0.05)
        assert host.ai.tick["sol-demo"] == 60
    finally:
        host.stop()


def test_the_front_edge_stays_near_the_clock_while_ships_are_engaged():
    """The run-ahead keeps three seconds of the clock's wall time ahead, at least a block, on the
    block grid."""
    from astrum.simhost import front_of
    assert front_of(0.0, 100.0, 1.0) == 1200.0 and front_of(0.0, 100.0, 3600.0) == 11400.0
    assert front_of(0.0, 100.0, 1.0, 10.0) == 110.0 and front_of(0.0, 100.0, 60.0, 10.0) == 130.0
    assert front_of(0.0, 100.0, 3600.0, 10.0) == 1900.0 and front_of(0.0, 100.0, 60.0, 600.0) == 1200.0 and front_of(0.0, 100.0, 1e6, 10.0) == 12 * 3600.0 + 100


def test_a_side_s_picture_is_made_once_for_every_map_of_it():
    """Two maps of one side, asking at once, are sent one picture (one moment, made once), each only
    what changed since its own last."""
    import json
    from astrum.app import create_app
    from astrum.simhost import SimHost
    world = create_app().state.world
    host = SimHost(world)
    host.handle("level", {"id": "cislunar", "do": "start"})
    host.handle("level", {"id": "cislunar", "do": "pause"})
    ask = {"level": "cislunar", "system": "sol", "view": "arcvs", "player": "arcvs", "lead": 0.1}
    a, b = json.loads(host.frame(ask, "a")), json.loads(host.frame(ask, "b"))
    assert a["t"] == b["t"] and a["full"] and b["full"] and a["ships"] == b["ships"] and len(host._shared) == 1
    a2 = json.loads(host.frame(ask, "a"))
    assert not a2["full"] and a2["ships"] == {} and len(host._shared) == 1
    g = json.loads(host.frame({**ask, "view": "ghost", "player": "ghost"}, "c"))
    assert len(host._shared) == 2 and set(g["ships"]) != set(a["ships"])
    host.handle("order", {"scenario": "sol-demo", "unit": "kiki-1", "player": "arcvs", "view": "arcvs", "g": 0.3,
                          "target": {"bullseye": "burn", "aer": [90, 0, 30000]}})
    assert host._shared == {}
    a3 = json.loads(host.frame(ask, "a"))
    assert a3["ships"]["kiki-1"]["goal"]["label"].startswith("090°")
    host.stop()


def test_run_ahead_frame_reads_snapshot_without_flying():
    """F2: on a running level with RunAhead active, a map frame ahead of fleet.t returns the latest
    flown state immediately with behind_s > 0 instead of hijacking fleet.lock to fly."""
    import json
    from astrum.app import create_app
    from astrum.simhost import SimHost

    world = create_app().state.world
    host = SimHost(world, run_ahead=True)
    try:
        host.handle("level", {"id": "cislunar", "do": "start"})
        host.handle("level", {"id": "cislunar", "do": "pause"})
        now = host.clocks["cislunar"].now()
        deadline = time.monotonic() + 20
        while ("sol-demo" not in world.fleets or world.fleets["sol-demo"].t < now + 600) and time.monotonic() < deadline:
            time.sleep(0.05)
        f = world.fleets["sol-demo"]
        assert f.timeline is not None
        # Pause RunAhead's clock far ahead while asking for a frame past f.t: frame must not advance f.t
        was_t = f.t
        host.clocks["cislunar"].set(t=was_t + 7200.0)
        called = []
        orig_reach = f.reach
        f.reach = lambda *a, **kw: (called.append(a), orig_reach(*a, **kw))[1]
        try:
            fr = json.loads(host.frame({"level": "cislunar", "system": "sol", "player": "arcvs"}, conn="snap"))
        finally:
            f.reach = orig_reach
        assert not called, "map frame should not call fleet.reach when RunAhead owns the timeline"
        assert fr["behind_s"] > 0 and fr["t"] <= was_t + 1e-6
    finally:
        host.stop()

