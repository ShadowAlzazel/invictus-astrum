"""What a side takes a ship it has struck for, by sight (astrum/known.py)."""
import numpy as np
import pytest

from astrum import known
from astrum.combat import Event
from astrum.shipai.view import View
from test_combat_book import _fleet

BY, AT = "tf3-lf4-bs-1", "raider-1"


@pytest.fixture
def seen():
    """The fleet, a raider made dark (no plume, no pings, her wings cold), and what ARCVS takes her for at t."""
    _, f = _fleet()
    f.reach(f.t0 + 4 * 3600)
    own = np.array([s.startswith("tf") for s in f.c.ids[: len(f.combat.weapons)]])
    j, tl = f.c.row[AT], f.timeline
    tl.thrust[:, j], tl.cold[:, j] = 0.0, 1.0
    f.pinging = lambda t: np.zeros(len(f.c.row), dtype=bool)
    return f, j, lambda t, lag=0.0: int(known.known(f, "arcvs", own, t, np.full(len(own), lag), relayed=False)[j])


def _shot(f, by, at, t, hits=3, km=5000.0):
    r = {"hits": hits, "citadel": 0, "channels": 8, "range_km": km, "pulse_mj": 91.2, "fluence_mjm2": 0.0}
    f.combat._add(Event(t, f.c.row[by], "spinal", "energy", (1.0, 0.0, 0.0), (f.c.row[at],), t, "fired", "ai", r))


def test_a_ship_gone_dark_is_a_wreck_only_once_struck_and_watched(seen):
    f, j, takes = seen
    t = f.t0 + 7200
    assert takes(t) == 0                                   # dark, never struck: she may only be hiding
    _shot(f, BY, AT, t - 600, hits=0)
    assert takes(t) == 0
    _shot(f, BY, AT, t - 300)
    assert takes(t - 200) == 0 and takes(t) == known.WRECK
    assert takes(t, lag=250.0) == 0                        # what is seen of her is that much older


@pytest.mark.parametrize("sign", ["plume", "wings", "ping", "shot"])
def test_any_sign_of_life_and_she_is_no_wreck(seen, sign):
    f, j, takes = seen
    t = f.t0 + 7200
    _shot(f, BY, AT, t - 300)
    if sign == "plume":
        f.timeline.thrust[f.timeline.slot(119), j] = 1.0
    elif sign == "wings":
        f.timeline.cold[f.timeline.slot(119), j] = 0.0
    elif sign == "ping":
        f.pinging = lambda t: np.ones(len(f.c.row), dtype=bool)
    else:
        _shot(f, AT, BY, t - 30)
    assert takes(t) == 0


def test_a_wrecks_wings_go_cold(seen):
    f, j, takes = seen
    t = f.t0 + 7200
    f.timeline.cold[:, j] = 0.0
    _shot(f, BY, AT, t - 300)
    assert takes(t) == 0
    f.combat.systems.gone[j] = (t - 300, "disabled")
    assert takes(t) == known.WRECK
    k = 118
    assert f.sweeper._block(k, k)["cold"][0, j] == 1.0


def test_silenced_is_one_that_fired_was_struck_and_stopped(seen):
    f, j, takes = seen
    t = f.t0 + 7200
    f.timeline.cold[:, j] = 0.0                            # her wings warm: no wreck
    _shot(f, BY, AT, t - 400)
    assert takes(t) == 0                                   # she has not fired: she may be waiting to
    _shot(f, AT, BY, t - 500)
    assert takes(t) == known.SILENT and takes(t - 390) == 0
    assert takes(t + 2000) == 0                            # not struck for half an hour: her crew may have a battery back
    _shot(f, AT, BY, t + 10)
    assert takes(t + 20) == 0


def test_a_far_shot_she_could_not_answer_does_not_silence_her(seen):
    f, j, takes = seen
    t = f.t0 + 7200
    f.timeline.cold[:, j] = 0.0
    _shot(f, AT, BY, t - 500)
    _shot(f, BY, AT, t - 400, km=f.combat.reach_km[j] + 1)
    assert takes(t) == 0


def test_her_end_is_known_by_the_flash_to_a_side_with_a_ship_near(seen):
    f, j, takes = seen
    t, i = f.t0 + 7200, f.c.row[BY]
    _shot(f, BY, AT, t - 10)
    f.combat.blown[j] = t
    assert takes(t + 30) == 0
    f.combat.flashes.clear()
    s = f.timeline.slot(120)
    f.timeline.r[s, i] = f.timeline.r[s, j] + [6e7, 0.0, 0.0]
    assert takes(t + 0.1) == 0 and takes(t + 0.3) == known.DESTROYED
    f.combat.forget(t - 60)
    assert not f.combat.blown and not f.combat.flashes and not f.combat.struck[j] and takes(t + 0.3) == 0


def test_the_captain_is_handed_no_truth_of_whom_she_fights():
    assert not {"dead", "destroyed", "disarmed"} & set(dir(View))


def test_by_sight_off_every_side_knows_at_once(seen):
    f, j, takes = seen
    f.registry.rules.detection["by_sight"] = False
    try:
        t = f.t0 + 7200
        assert takes(t) == 0
        f.combat.systems.weapons[j] = []
        assert takes(t) == known.SILENT
        f.c.damage[j] = 1e9
        assert takes(t) == known.DESTROYED
    finally:
        f.registry.rules.detection["by_sight"] = True
