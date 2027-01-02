"""Where a hit lands: her parts as boxes, from where the shooter stands (astrum/shape.py)."""
import shutil

import pytest

from astrum.combat import hull_of, off_bow
from astrum.damage import shape_of
from astrum.ships import ShipRegistry
from conftest import ROOT

SHIPS = ROOT / "data" / "ships"


@pytest.fixture(scope="module")
def reg():
    return ShipRegistry.load(SHIPS)


def _shape(reg, cid):
    sc = reg.classes[cid]
    return shape_of(sc, hull_of(sc, reg.rules), reg.rules.damage)


def _of(shares, kind):
    return sum(v for part in shares.values() for (k, _), v in part.items() if k == kind)


def test_her_bow_hides_her_drive_and_her_stern_bares_it(reg):
    for cid in reg.classes:
        sh = _shape(reg, cid)
        assert _of(sh.shares(0), "drive") == 0 < _of(sh.shares(180), "drive"), cid
    from_ahead, astern = (_shape(reg, "phalaena").shares(d)["citadel"] for d in (0, 180))
    assert astern[("drive", None)] > 0.4 and ("weapon", "spinal") in from_ahead and ("weapon", "spinal") not in astern


def test_shares_are_a_part_of_the_channels_from_every_bearing(reg):
    for cid in reg.classes:
        sh = _shape(reg, cid)
        for deg in range(0, 181, 5):
            for cold in (False, True):
                got = sh.shares(deg, cold, (("drive", 4.0),))
                assert all(v >= 0 for p in got.values() for v in p.values()), (cid, deg)
                assert all(sum(p.values()) <= 1 + 1e-9 for p in got.values()), (cid, deg)


def test_the_incapacitator_lands_four_times_as_often_on_a_drive(reg):
    sh = _shape(reg, "phalaena")
    plain, laid = sh.shares(90)["hull"], sh.shares(90, lean=(("drive", 4.0),))["hull"]
    assert laid[("drive", None)] == pytest.approx(4 * plain[("drive", None)])
    assert laid[("weapon", "optical")] == plain[("weapon", "optical")]


def test_folded_wings_are_not_hit(reg):
    sh = _shape(reg, "papilion")
    assert _of(sh.shares(90), "radiator") > 0 == _of(sh.shares(90, cold=True), "radiator")


def test_the_bearing_is_off_her_bow():
    assert off_bow((1, 0, 0), (-1, 0, 0)) == 0 and off_bow((1, 0, 0), (1, 0, 0)) == 180
    assert off_bow((2, 0, 0), (0, 1, 0)) == pytest.approx(90) and off_bow((0, 0, 0), (1, 0, 0)) == 90


def test_a_battle_reads_where_the_shooter_stands_and_how_she_aims():
    """Astern of her, an Incapacitator's channels on her citadel take her drive; from ahead none do."""
    from dataclasses import replace
    from astrum.app import World
    from astrum.config import load_config
    w = World(load_config())
    sc = w.scenarios["sol-demo"]
    sc.contacts["tf2-lf1-ls-1"] = replace(sc.contacts["tf2-lf1-ls-1"], spread="incapacitator")
    f = w.fleet(sc)
    H, j = f.combat.harm, f.c.row["tf3-lf4-ls-1"]
    imoogi, plain = f.c.row["tf2-lf1-ls-1"], f.c.row["tf3-lf4-bs-1"]
    assert dict(H.lean[imoogi]) == {"drive": 4.0} and not H.lean[plain]
    drive = ("drive", None)
    assert H.shares(imoogi, j, 90.0, False)["hull"][drive] > 3.9 * H.shares(plain, j, 90.0, False)["hull"][drive]
    assert drive not in H.shares(imoogi, j, 0.0, False)["citadel"]


def test_a_figure_changed_in_the_file_moves_the_share(reg, tmp_path):
    """data/ships/shapes.toml is the whole of it: no code to touch."""
    shutil.copytree(SHIPS, tmp_path / "ships")
    p = tmp_path / "ships" / "shapes.toml"
    text = p.read_text()
    assert text.count("at_m = [220, 240]") == 1 and text.count("drive = { value = 4.0") == 1
    p.write_text(text.replace("at_m = [220, 240]", "at_m = [225, 235]").replace("drive = { value = 4.0", "drive = { value = 2.0"))
    new = ShipRegistry.load(tmp_path / "ships")
    assert new.ok and new.rules.damage["spread"]["incapacitator"]["drive"]["value"] == 2.0
    k = ("drive", None)
    assert _shape(new, "phalaena").shares(90)["hull"][k] == pytest.approx(_shape(reg, "phalaena").shares(90)["hull"][k] / 2)
