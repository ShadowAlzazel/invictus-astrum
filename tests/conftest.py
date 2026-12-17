import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from astrum.loader import load_system  # noqa: E402


def pytest_configure(config):
    config.addinivalue_line("markers", "slow: a battle or a long re-fly, left out by tools/verify.py --quick")


@pytest.fixture(scope="session")
def sol():
    return load_system(ROOT / "data" / "systems" / "sol.toml")


@pytest.fixture(scope="session")
def acen():
    return load_system(ROOT / "data" / "systems" / "alpha-centauri.toml")


@pytest.fixture(scope="session")
def trappist():
    return load_system(ROOT / "data" / "systems" / "trappist-1.toml")


@pytest.fixture(autouse=True)
def open_server(monkeypatch):
    """Tests ask the server as tools do, each request saying its side and moment ([server] auth off)."""
    import astrum.app as app_module
    real = app_module.create_app
    monkeypatch.setattr(app_module, "create_app",
                        lambda *a, auth=False, preview=False, **kw: real(*a, auth=auth, preview=preview, **kw))


@pytest.fixture(autouse=True)
def no_background_prefill(monkeypatch, request):
    """Every app a test makes would fill its body tables in the background, all at once."""
    if "prefill" not in request.node.name:
        from astrum.app import World
        monkeypatch.setattr(World, "_prefill", lambda self: None)


@pytest.fixture(autouse=True)
def arrivals_stopped(monkeypatch):
    """Every app a test makes starts an arrivals thread (simhost.Arrivals), polling."""
    from astrum import simhost
    made, real = [], simhost.Arrivals.__init__

    def init(self, *a, **kw):
        real(self, *a, **kw)
        made.append(self)
    monkeypatch.setattr(simhost.Arrivals, "__init__", init)
    yield
    for a in made:
        a.stop()


@pytest.fixture(autouse=True)
def timelines_let_go(monkeypatch):
    """Every fleet a test keeps a timeline for holds some 150 MB (its rows and their room, a day and
    a half of samples)."""
    from astrum.sim import Fleet
    made, real = [], Fleet.keep_timeline

    def keep(self):
        made.append(self)
        return real(self)
    monkeypatch.setattr(Fleet, "keep_timeline", keep)
    yield
    for f in made:
        f.timeline = None
