"""A binary picture (astrum/encode.py pack, web/src/lib/picture.js) read in node is its JSON picture,
frame after frame, for one connection asking each way."""
import json
import shutil
import subprocess

import pytest

from conftest import ROOT

CHECK = ROOT / "web" / "tests" / "picture.check.mjs"


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_a_binary_picture_reads_as_its_json(tmp_path):
    from astrum.app import create_app
    from astrum.simhost import SimHost, give_order
    app = create_app()
    app.state.sim.host.stop()                              # its arrivals would fly times to target between the two asks
    w = app.state.world
    host = SimHost(w, False)
    host.arrivals.stop()
    f = w.fleet(w.scenarios["sol-demo"])
    req = {"system": "sol", "player": "arcvs", "scenario": "sol-demo"}
    t = f.t0 + 600
    f.at(t)
    frames = []
    for k in range(12):
        if k == 4:
            give_order(w, {**req, "unit": "tf2-lf1", "t": t, "g": 0.3, "target": {"body": "moon"}})
        if k == 8:
            req = {**req, "view": "master"}                 # another view: everything sent again
        text = host.frame({**req, "t": t}, conn=1)
        data = host.frame({**req, "t": t, "binary": True}, conn=2)
        assert isinstance(text, str) and isinstance(data, bytes)
        (tmp_path / f"{k:02}.json").write_text(text)
        (tmp_path / f"{k:02}.bin").write_bytes(data)
        frames.append((len(text), len(data)))
        t += 60 if k < 6 else 600
    assert json.loads((tmp_path / "05.json").read_text())["ships"], "the order moved some ships"
    assert all(b < j for j, b in frames), frames
    r = subprocess.run(["node", str(CHECK), str(tmp_path)], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stdout + r.stderr
