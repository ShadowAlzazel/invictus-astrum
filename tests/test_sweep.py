"""The sensor sweeper: every side, every minute, as the fleet is flown (astrum/detect.py Sweeper)."""
import numpy as np
import pytest

from astrum import kernels, picture
from astrum.sim import Order


def _fleet(hours=30):
    from astrum.app import create_app
    w = create_app().state.world
    f = w.fleet(w.scenarios["sol-demo"])
    f.keep_timeline()
    f.command(Order("kiki", f.t0 + 600, "goto", target={"body": "mars"}, g=0.3, source="map"),
              Order("ghost-3", f.t0 + 1200, "active", source="map"))
    f.reach(f.t0 + hours * 3600)
    f.sweeper.catch_up()
    return w, f


def test_the_culling_never_hides_what_a_sensor_sees():
    """The groups' spheres and each ship's own pass over only what no sensor of theirs could see,
    and the bound only what could not be kept."""
    w, f = _fleet(6)
    tl, S, sig, c = f.timeline, f.sensors, f.signature, f.c
    n = len(c.row)
    X = f.sweeper._block(tl.hi - 119, tl.hi)
    for view, side in f.sweeper.sides.items():
        T, Q = len(X["km"]), len(side.tgt)

        def run(thr_min, bound):
            best = (np.empty((T, Q), dtype=np.int64), np.empty((T, Q)), np.empty((T, Q)), np.empty((T, Q)),
                    np.empty((T, Q), dtype=bool), np.empty((T, Q), dtype=bool), np.empty((T, Q), dtype=bool))
            got = kernels.sweep(X["km"], X["r"], X["v"], X["dir"], X["thrust"], X["cold"], X["heat"], X["ping"], c.ve[:n],
                                c.quiet[:n], S.emit, sig.aspect_deg, sig.aspect_share, sig.cold_share, sig.recover,
                                side.cl_start, side.cl_rows, side.br_start, S.s_start, S.body, S.cos, S.thr, S._every,
                                S._at, S.active, S.reach, side.tgt, side.tb_start, thr_min, S.act_reach, S.classify, S.identify, bound,
                                *best)
            return got, [np.where(best[0] >= 0, x, 0) for x in best]
        (k1, a), (k2, b) = run(S.thr_min, True), run(np.full(n, 1e-300), False)
        assert k1 <= k2 and all(np.array_equal(x, y) for x, y in zip(a, b)), view


def test_a_summary_from_the_hourly_whole_ones_is_the_one_laid_minute_by_minute():
    w, f = _fleet()
    side = f.sweeper.sides["arcvs"]
    assert len(side.snaps) > 20 and side.runs
    m = side.frontier - 37
    built = {name: a.copy() for name, a in side.snaps[-1].items()}
    side.lay(built, side.sightings(0, m))
    got = side.summary(m)
    for name in built:
        assert np.array_equal(np.nan_to_num(built[name]), np.nan_to_num(got[name])), name


def test_flown_again_it_sees_the_same():
    """Forgotten from a minute (as an order in the past does) and swept again."""
    w, f = _fleet()
    side = f.sweeper.sides["jadf"]
    k0 = side.frontier - 600
    before = side.sightings(k0, side.frontier)
    f.sweeper.forget(k0)
    assert side.frontier == k0 - 1
    f.sweeper.catch_up()
    after = side.sightings(k0, side.frontier)
    for a, b in zip(before, after):
        assert np.array_equal(a, b)
    own = picture.own_rows(f, w.factions, "jadf")
    assert f.sweeper.arrived(f.t, "jadf", own)["k"].max() > k0


def test_the_maps_kept_readings_give_what_reading_afresh_gives():
    """The map's readings of the timeline, kept between its pictures (picture.Readings, "map"), are
    what reading it afresh each picture gives, also after an order in the past flies part of it again
    and changes her heat but not her place (the same sighting)."""
    w, f = _fleet(8)
    own = picture.own_rows(f, w.factions, "jadf")
    settings = w.config["picture"]

    def shown(t, keep):
        pic = f.picture(t)
        seen = picture.view(f, pic, t, own, settings, "jadf", keep=keep)
        return pic, seen

    def same(a, b):
        for d, e in zip(a, b):
            for k in d:
                x, y = np.asarray(d[k]), np.asarray(e[k])
                assert x.shape == y.shape and ((x == y) | (x != x) & (y != y)).all(), k

    t = f.t0 + 2 * 3600
    for step in range(40):
        if step == 20:
            f.command(Order("paris-1", t - 1800, "cold", source="map"))    # her heat changes, not where she is
            f.reach(f.t0 + 8 * 3600)
            f.sweeper.catch_up()
        same(shown(t, "map"), shown(t, ""))
        t += 90
    assert len(f.sweeper.sides["jadf"].reads["map"].vals) > 0


@pytest.mark.parametrize("flat_z", [True, False])
def test_spatial_grid_matches_brute_force_on_large_fleet(flat_z):
    """F8: the adaptive 3D cell grid over observer groups matches brute-force sweeps bit-for-bit
    on a 1,000-ship synthetic fleet (both ecliptic-flat and 3D spherical distributions)."""
    rng = np.random.default_rng(7 if flat_z else 19)
    n_obs, n_tgt = 500, 500
    n = n_obs + n_tgt
    T = 4
    AU = 1.496e11
    km = np.arange(T, dtype=np.int64)
    # 125 observer formations of 4 ships each across 25 branches; 500 targets in 125 target branches
    R = np.empty((T, n, 3))
    for g in range(125):
        cx, cy = rng.uniform(-5 * AU, 5 * AU, 2)
        cz = rng.uniform(-0.05 * AU, 0.05 * AU) if flat_z else rng.uniform(-5 * AU, 5 * AU)
        for k in range(4):
            o = g * 4 + k
            R[:, o, 0] = cx + rng.normal(0, 1e8)
            R[:, o, 1] = cy + rng.normal(0, 1e8)
            R[:, o, 2] = cz + rng.normal(0, 1e8)
    for g in range(125):
        cx, cy = rng.uniform(-5 * AU, 5 * AU, 2)
        cz = rng.uniform(-0.05 * AU, 0.05 * AU) if flat_z else rng.uniform(-5 * AU, 5 * AU)
        for k in range(4):
            j = n_obs + g * 4 + k
            R[:, j, 0] = cx + rng.normal(0, 2e8)
            R[:, j, 1] = cy + rng.normal(0, 2e8)
            R[:, j, 2] = cz + rng.normal(0, 2e8)
    V = rng.normal(0, 1e4, (T, n, 3))
    DIR = rng.normal(0, 1, (T, n, 3))
    DIR /= np.linalg.norm(DIR, axis=2, keepdims=True)
    # Mix of cold, warm, and occasional burning targets (so both grid and fallback paths are exercised)
    THRUST = np.zeros((T, n))
    burn = rng.random((T, n)) < 0.05
    THRUST[burn] = 1e6
    COLD = (rng.random((T, n)) < 0.4).astype(float)
    HEAT = np.zeros((T, n))
    PING = rng.random((T, n)) < 0.1
    ve = np.full(n, 5e5)
    quiet = np.full(n, 3e7)
    emit = np.full(n, 1e6)
    aspect_deg = np.array([0.0, 90.0, 180.0])
    aspect_share = np.array([1.0, 0.3, 0.05])
    cl_rows = np.arange(n_obs, dtype=np.int64)
    cl_start = np.arange(0, n_obs + 1, 4, dtype=np.int64)
    br_start = np.arange(0, 126, 5, dtype=np.int64)
    tgt = np.arange(n_obs, n, dtype=np.int64)
    tb_start = np.arange(0, n_tgt + 1, 4, dtype=np.int64)
    # 2 sensors per observer (1 passive omnidirectional, 1 active), 0 for targets
    s_start = np.zeros(n + 1, dtype=np.int64)
    s_start[1:n_obs + 1] = np.arange(2, 2 * n_obs + 1, 2)
    s_start[n_obs + 1:] = 2 * n_obs
    S_cnt = 2 * n_obs
    body = np.zeros((S_cnt, 3))
    body[:, 0] = 1.0
    cosr = np.full(S_cnt, -1.0)
    thr = np.full(S_cnt, 1e-13)
    every = np.ones(S_cnt, dtype=np.int64)
    at = np.zeros(S_cnt, dtype=np.int64)
    active = np.zeros(S_cnt, dtype=bool)
    active[1::2] = True
    reach = np.where(active, 5e10, 0.0)
    thr_min = np.full(n, np.inf)
    thr_min[:n_obs] = 1e-13
    act_reach = np.zeros(n)
    act_reach[:n_obs] = 5e10

    def run(tmin, bound):
        best = (np.empty((T, n_tgt), dtype=np.int64), np.empty((T, n_tgt)), np.empty((T, n_tgt)), np.empty((T, n_tgt)),
                np.empty((T, n_tgt), dtype=bool), np.empty((T, n_tgt), dtype=bool), np.empty((T, n_tgt), dtype=bool))
        k = kernels.sweep(km, R, V, DIR, THRUST, COLD, HEAT, PING, ve, quiet, emit, aspect_deg, aspect_share, 0.01, 4.0,
                          cl_start, cl_rows, br_start, s_start, body, cosr, thr, every, at, active, reach, tgt, tb_start,
                          tmin, act_reach, 4.0, 25.0, bound, *best)
        return k, [np.where(best[0] >= 0, x, 0) for x in best]

    k_grid, a = run(thr_min, True)
    k_brute, b = run(np.full(n, 1e-300), False)
    assert k_grid <= k_brute
    assert all(np.array_equal(x, y) for x, y in zip(a, b))

