"""Her crew under a beam, their nerve and their eyes (astrum/crew.py, data/ships/battle.toml)."""
import math
import shutil
from dataclasses import replace

import numpy as np
import pytest

from astrum import known
from astrum.crew import Crews, struck
from astrum.salvo import Hull
from astrum.ships import BATTLE, ShipRegistry
from conftest import ROOT
from test_combat_book import _fleet, _shot

BY, AT = "tf3-lf4-bs-1", "tf3-lf4-ls-1"
HULL = Hull(240.0, 46.0, 46.0, 150.0, 46.0)


def _salvo(citadel=8, F=0.82, spot=(11.8, 3.0), **more):
    return {"hits": citadel, "citadel": citadel, "pulse_mj": 91.2, "fluence_mjm2": F, "spot_m": list(spot), "off_bow_deg": 90.0, **more}


def _crewed(tier=None):
    """The demo's fleet, one ship of it (AT) with a crew of this tier."""
    from astrum.app import World
    from astrum.config import load_config
    w = World(load_config())
    sc = w.scenarios["sol-demo"]
    if tier:
        sc.contacts[AT] = replace(sc.contacts[AT], veterancy=tier)
    f = w.fleet(sc)
    return f, f.c.row[AT]


def test_a_channel_takes_those_inside_its_streak_not_the_whole_crew():
    """TORMENTA's spot at 10,000 km (11.8 by 3.0 m) over a 150 by 46 m citadel."""
    one = struck(_salvo(1), HULL, 1.0)
    assert one == pytest.approx(math.pi * 11.8 * 3.0 / (math.pi / 4 * 150 * 46))
    assert struck(_salvo(8), HULL, 1.0) == pytest.approx(1 - (1 - one) ** 8)
    assert struck(_salvo(1), HULL, 0.5) == pytest.approx(one / 2) and struck(_salvo(8), HULL, 0.0) == 0
    assert struck(_salvo(1, off_bow_deg=0.0), HULL, 1.0) > one                  # end on, each streak is more of her
    assert struck(_salvo(1, spot=(1e4, 1e4)), HULL, 1.0) <= 1.0


def test_they_drop_evenly_over_the_fade_and_a_re_fly_sets_them_back_up():
    C = Crews(1800.0)
    C.strike(3, 100.0, 0.4)
    C.strike(3, 1000.0, 0.5)
    assert C.down(3, 100.0) == 0 and C.down(3, 1000.0) == pytest.approx(0.4 * 0.5) and C.down(3, 9999.0) == pytest.approx(0.7)
    assert C.down(4, 1000.0) == 0
    C.forget(1000.0, {3})
    assert C.down(3, 9999.0) == pytest.approx(0.4) == 1 - C.standing[3]


class Draw:
    """A draw that gives these, in turn."""
    def __init__(self, *got):
        self.got = list(got)

    def random(self):
        return self.got.pop(0)


def test_her_minerva_is_half_of_what_her_crew_is_worth():
    """She is taken as likely as any of them, and drops somewhere within the fade; the rest are at most the other half."""
    C = Crews(1800.0, 0.5)
    C.strike(3, 0.0, 0.4, Draw(0.5))
    assert not C.pilot and C.down(3, 9999.0) == pytest.approx(0.2)
    C.strike(3, 100.0, 1.0, Draw(0.0, 0.5))
    assert not C.minerva_down(3, 999.0) and C.minerva_down(3, 1000.0) and C.down(3, 1000.0) > 0.5
    assert C.down(3, 9999.0) == C.to_come(3) == pytest.approx(1.0)
    C.forget(50.0)
    assert not C.minerva_down(3, 9999.0) and C.to_come(3) == pytest.approx(0.2)


def test_her_minerva_in_her_soup_is_reached_less_often_than_the_others():
    """[rules.damage.crew] minerva_reached: the same streaks, the same draws."""
    bare, soup, rng = Crews(1800.0, 0.5), Crews(1800.0, 0.5, 0.33), np.random.default_rng(1)
    for i in range(4000):
        u = (float(rng.random()), 0.0)
        bare.strike(i, 0.0, 0.3, Draw(*u))
        soup.strike(i, 0.0, 0.3, Draw(*u))
    assert len(soup.pilot) / len(bare.pilot) == pytest.approx(0.33, abs=0.05)
    assert soup.others_down(0, 9999.0) == bare.others_down(0, 9999.0) == pytest.approx(0.3)
    _, f = _fleet()
    assert 0 < f.combat.harm.crews.reached < 1


@pytest.mark.parametrize("who", ["minerva", "others"])
def test_without_her_minerva_or_all_the_others_she_is_out_with_her_hull_whole(who):
    _, f = _fleet()
    H, S, j, t = f.combat.harm, f.combat.systems, f.c.row[AT], f.t0 + 3600
    H.crews.strike(j, t, 0.9, Draw(0.95))
    assert not f.combat.drop(f, t + 7200)                   # nine in ten of them down, and she fights on
    H.crews.strike(j, t, *((0.1, Draw(0.0, 0.5)) if who == "minerva" else (1.0, Draw(1.0))))
    at = t + (900 if who == "minerva" else 1800)
    assert not f.combat.drop(f, t + 600) and not f.combat.out(f, j)
    assert f.combat.drop(f, at) == [(j, "disabled")]
    assert f.combat.out(f, j) and not f.combat.destroyed(f, j) and not f.combat.weapons[j] and f.c.damage[j] == 0
    got = f.combat.state(f, j, at)
    assert got["minerva_down"] == (who == "minerva") and got["crew_down"] > 0.4 and not f.combat.drop(f, at + 60)
    f.combat.forget(t + 500)
    assert not f.combat.out(f, j) and len(f.combat.weapons[j]) == 3
    f.combat.forget(t - 1)
    assert H.crews.down(j, t + 9999) == 0


def test_a_line_ships_crew_is_harder_to_reach_than_a_frigates():
    """[rules.damage.crew] strength, by rate."""
    _, f = _fleet()
    H, line, frigate = f.combat.harm, f.c.row[BY], f.c.row[AT]
    assert 0 < H.crew_k[line] < H.crew_k[frigate]
    for j, by in ((line, AT), (frigate, BY)):
        H.hit(f, _shot(f, by, f.c.ids[j], _salvo(8)), j, f.t0 + 3600)
    assert H.crews.standing[frigate] < H.crews.standing[line] < 1


def test_a_crew_down_at_a_checkpoint_stays_down_when_flown_again_from_it():
    """The step that ended there is not flown again."""
    _, f = _fleet()
    H, j, t = f.combat.harm, f.c.row[AT], f.t0 + 3600
    H.crews.strike(j, t - 1800, 1.0)
    assert f.combat.drop(f, t)
    f.combat.forget(t)
    assert f.combat.out(f, j) and not f.combat.weapons[j]


def test_a_channel_too_faint_to_drop_them_takes_no_one():
    """Under ~50 Gy they fight on (TORMENTA §8)."""
    _, f = _fleet()
    H, j = f.combat.harm, f.c.row[AT]
    H.hit(f, _shot(f, BY, AT, _salvo(8, F=0.037)), j, f.t0 + 3600)
    assert j not in H.crews.standing


def test_a_thinned_crew_repairs_slower():
    _, f = _fleet()
    H, S, j, t = f.combat.harm, f.combat.systems, f.c.row[AT], f.t0 + 3600
    H.crews.strike(j, t - 1800, 0.25)
    assert S.take(f, j, "weapon", S.weapons[j][0], "damaged", t, "test").back == pytest.approx(t + 1800 / (1 - 0.25 / 2))


@pytest.mark.parametrize("tier, out, strikes", [("green", 6, True), ("green", 5, False), ("rated", 6, False), ("exceptional", 8, False)])
def test_she_strikes_by_her_crews_nerve(tier, out, strikes):
    """A PHALAENA's nine systems (three batteries, three masts, her drive, two radiators): green at 60% of them out."""
    f, j = _crewed(tier)
    H, S, t = f.combat.harm, f.combat.systems, f.t0 + 3600
    assert S.count[j] == 9
    order = [("sensor", m) for m in S.sensors[j][:3]] + [("weapon", w) for w in S.weapons[j]] + [("drive", "drive"), ("radiator", 0)]
    for kind, key in order[: out - 1]:
        S.take(f, j, kind, key, "disabled", t, "test")
    kind, key = order[out - 1]
    H._take = lambda *a: [S.take(f, j, kind, key, "disabled", t, "test")]
    H.shares = lambda *_: {"hull": {(kind, None): 1.0}}
    got = H.hit(f, _shot(f, BY, AT, {**_salvo(0), "hits": 1}), j, t)
    assert got["surrendered"] == strikes == (j in S.yielded)
    if strikes:
        assert f.combat.out(f, j) and f.c.fmax[j] == 0 and not got["disabled"] and f.combat.state(f, j)["surrendered"]
        S.forget(t - 1)
        assert j not in S.yielded


def test_a_surrendered_ship_is_left_alone_but_for_a_destroy_order(tmp_path):
    """Known by her light; an engagement on her ends, a pursuit's too."""
    from test_battle import RAIDERS, _app, _send
    c, world = _app(tmp_path)
    fleet, t, ours = _send(c, world)
    fleet.reach(t + 60 * 3600)
    rows = [fleet.c.row[s] for s in RAIDERS]
    for j in rows:
        fleet.combat.systems.surrender(fleet, j, fleet.t)
    at = fleet.t
    fleet.reach(t + 84 * 3600)
    assert not [e for e in fleet.combat.log if e.t > at]
    own = np.array([s in ours for s in fleet.c.ids[: fleet.c.n]])
    lag = np.full(len(own), 30.0)
    assert not any(known.known(fleet, "arcvs", own, at + 29, lag, relayed=False)[j] for j in rows)
    assert all(known.known(fleet, "arcvs", own, at + 31, lag, relayed=False)[j] == known.WRECK for j in rows)
    c.post("/api/order", json={"scenario": "sol-demo", "player": "arcvs", "unit": "tf2-lf1", "t": t + 84 * 3600, "g": 0.3, "mode": "attack",
                               "destroy": True, "target": {"body": "venus"}})
    fleet.reach(t + 104 * 3600)
    assert any(e.t > at and set(e.targets) & set(rows) for e in fleet.combat.log)


def test_scrambled_electronics_spoil_her_aim_for_a_minute():
    """TORMENTA §8.5: any channel on her at ~1 Gy or more."""
    _, f = _fleet()
    H, j, t = f.combat.harm, f.c.row[AT], f.t0 + 3600
    H.hit(f, _shot(f, BY, AT, _salvo(1, F=0.0007)), j, t)
    assert H.aim_factor(j, t + 1) == 1.0
    H.hit(f, _shot(f, BY, AT, _salvo(1, F=0.0008)), j, t)
    assert H.aim_factor(j, t + 59) == 1.25 and H.aim_factor(j, t + 61) == 1.0


def test_a_better_crew_sees_a_fainter_ship():
    (f, j), (g, _) = _crewed("exceptional"), _crewed("green")
    mine = f.sensors.row == j
    assert mine.any() and np.allclose(f.sensors.thr[mine] / g.sensors.thr[mine], 0.7 / 1.25)
    assert np.array_equal(f.sensors.thr[~mine], g.sensors.thr[~mine])


def test_a_bad_figure_in_the_battle_file_is_found(tmp_path):
    shutil.copytree(ROOT / "data" / "ships", tmp_path / "ships")
    p = tmp_path / "ships" / BATTLE
    text = p.read_text()
    for a, b in (("out_at = { value = 0.5", "out_at = { value = 50"), ("surrender_at = { value = 0.6", "surrender_at = { value = 60"),
                 ("fade_s =", "fade_min ="), ("strength = { line =", "strength = { lime ="), ("aim = { value = 1.25", "aim = { value = 0.25")):
        assert text.count(a) == 1
        text = text.replace(a, b)
    p.write_text(text)
    got = " ".join(str(f) for f in ShipRegistry.load(tmp_path / "ships").findings)
    for x in ("crew.out_at: a number from 0 to 1", "crew.green.surrender_at: a number", "unknown key 'fade_min'", "missing key 'fade_s'", "strength: by rate", "upset.aim: a number, 1 or more"):
        assert x in got, (x, got)
