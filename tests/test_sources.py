"""Every figure in the canon's data carries a source tag (astrum/sources.py, data/sources.toml)."""
from pathlib import Path

from astrum.sources import Sources, check

ROOT = Path(__file__).resolve().parent.parent
LIST = '''checked = ["data/ships/*.toml"]
not_figures = ["order"]
[source."TELVM"]
kind = "canon"
'''


def _untagged(tmp_path, ship: str, sources: str = LIST) -> list[str]:
    (tmp_path / "data" / "ships").mkdir(parents=True)
    (tmp_path / "data" / "sources.toml").write_text(sources, encoding="utf-8")
    (tmp_path / "data" / "ships" / "x.toml").write_text(ship, encoding="utf-8")
    return [f"{u.line} {u.key}" for u in Sources(tmp_path / "data" / "sources.toml").untagged()]


def test_every_figure_in_the_repository_is_tagged():
    assert [str(u) for u in check(ROOT)] == []


def test_a_figure_with_no_tag_fails(tmp_path):
    assert _untagged(tmp_path, '[a]\nname = "Mk II.7b"\nlength_m = 350\norder = 3\n') == ["3 length_m"]


def test_a_tag_on_the_line(tmp_path):
    ship = '''[a]
mass_t = { value = 55000, est = true }
cycle_s = 60          # TEMPORARY: not yet stated
half_beam_m = 45      # TELVM §1.1
share = 0.25          # est., the muzzle beam
'''
    assert _untagged(tmp_path, ship) == []


def test_a_tag_on_the_table_does_not_reach_the_next(tmp_path):
    ship = '''# stations along the hull; est.
[layout]
truss_m = 75

[other]
size_m = 64.3
'''
    assert _untagged(tmp_path, ship) == ["6 size_m"]


def test_a_section_banner_tags_its_tables_until_the_next(tmp_path):
    ship = '''# ---- the wall ----
# R = size / θ (TELVM §1.3)
[wall.citadel]
size_m = 64.3

[wall.silhouette]
size_m = 96.4

# ---- detection ----
[detection]
lost = 1.5
'''
    assert _untagged(tmp_path, ship) == ["11 lost"]


def test_a_files_source_tags_it_and_must_name_a_known_source(tmp_path):
    assert _untagged(tmp_path, '# Source: TELVM (issue 3).\n[a]\nguns = 2\n') == []
    assert _untagged(tmp_path / "b", '# Source: a friend.\n[a]\nguns = 2\n') == ["1 Source", "3 guns"]


def test_a_value_over_several_lines(tmp_path):
    ship = '''[signature]
plume_aspect = [[0, 1.0],
  [180, 0.005]]
tiers = [
  1, 2,         # est.
]
'''
    assert _untagged(tmp_path, ship) == ["2 plume_aspect"]


def test_the_list_of_sources_is_checked(tmp_path):
    bad = LIST + '[source."GHOST"]\nkind = "rumour"\nfile = "docs/canon/GHOST.md"\n'
    assert _untagged(tmp_path, "[a]\n", bad) == ["0 GHOST", "0 GHOST"]
