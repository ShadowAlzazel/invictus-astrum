"""Where a hit lands: the share of the channels on a class that each of her parts takes (data/ships/shapes.toml).

    python tools/where_hits.py                        # every class, from ahead, abeam and astern
    python tools/where_hits.py phalaena papilion      # these
    python tools/where_hits.py phalaena --spread incapacitator --folded
"""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from astrum.combat import hull_of  # noqa: E402
from astrum.damage import _num, shape_of  # noqa: E402
from astrum.shape import KINDS  # noqa: E402
from astrum.ships import ShipRegistry  # noqa: E402

BEARINGS = ((0, "ahead"), (45, "45°"), (90, "abeam"), (135, "135°"), (180, "astern"))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="The share of the channels on a class that each of her parts takes.")
    ap.add_argument("classes", nargs="*")
    ap.add_argument("--spread", default="regular", help="how the shooter's aim leans ([rules.damage.spread])")
    ap.add_argument("--folded", action="store_true", help="her wings folded")
    a = ap.parse_args(argv)
    reg = ShipRegistry.load(ROOT / "data" / "ships")
    bad = [str(f) for f in reg.findings if f.level == "error"]
    spreads = reg.rules.damage.get("spread") or {}
    for x in [*(c for c in a.classes if c not in reg.classes), *([a.spread] if a.spread not in spreads else [])]:
        bad.append(f"no {x!r} (classes: {', '.join(reg.classes)}; spreads: {', '.join(spreads)})")
    if bad:
        print("\n".join(bad))
        return 1
    lean = tuple((k, _num(v, 1.0)) for k, v in spreads[a.spread].items() if k in KINDS)
    for cid in a.classes or reg.classes:
        sc = reg.classes[cid]
        own = "shape" in (sc.doc.get("damage") or {})
        sh = shape_of(sc, hull_of(sc, reg.rules), reg.rules.damage)
        print(f"\n{cid}{'' if own else ' (no shape of her own: the default)'}, {a.spread}{', wings folded' if a.folded else ''}"
              f"\n  {'% of the channels on her':<28}" + "".join(f"{n:>8}" for _, n in BEARINGS))
        got = [sh.shares(d, a.folded, lean) for d, _ in BEARINGS]
        for where in ("hull", "citadel"):
            for k in sorted({k for g in got for k in g[where]}, key=str):
                print(f"  {where + ': ' + ' '.join(x for x in k if x):<28}" + "".join(f"{100 * g[where].get(k, 0):8.1f}" for g in got))
    return 0


if __name__ == "__main__":
    sys.exit(main())
