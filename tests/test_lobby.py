"""Signing in and lobbies (astrum/accounts.py, astrum/lobby.py, the web process)."""
import pytest
from starlette.websockets import WebSocketDisconnect


@pytest.fixture
def server():
    """One client on one event loop, as the server runs (every user's own session cookie is sent by
    hand, the client keeping none)."""
    from fastapi.testclient import TestClient
    from astrum.app import create_app
    app = create_app(auth=True)
    with TestClient(app) as c:
        yield app, c
    app.state.sim.close()


def _signed(client, name):
    r = client.post("/api/signin", json={"name": name, "password": "1234"})
    assert r.status_code == 200
    client.cookies.clear()
    return {"cookie": f"astrum_session={r.cookies['astrum_session']}"}


def _until(ws, ok=lambda m: True):
    while True:
        m = ws.receive_json()
        if m["kind"] == "error" or ok(m):
            return m


def _members(m):
    return {x["user"]: x["side"] for lb in m["lobbies"] for x in lb["members"]}


def test_signing_in(server):
    app, c = server
    assert c.post("/api/signin", json={"name": "halsey", "password": "nope"}).status_code == 401
    assert c.get("/api/me").json() == {"user": None, "auth": True, "dev": False, "admin": False, "lobby": None, "pictures": "push",
                                       "guest": False, "preview": None}
    h = _signed(c, "halsey")
    assert c.get("/api/me", headers=h).json()["user"] == "Halsey"
    assert c.post("/api/order", json={}, headers=h).status_code != 401
    c.post("/api/signout", headers=h)
    assert c.get("/api/me", headers=h).json()["user"] is None
    assert c.post("/api/order", json={"scenario": "sol-demo"}).status_code == 401
    with pytest.raises(WebSocketDisconnect):
        with c.websocket_connect("/ws") as ws:
            ws.receive_json()


def test_a_lobby_plays_a_level_as_each_member_s_side(server):
    app, a = server
    b = a
    ha, hb = _signed(a, "Halsey"), _signed(b, "Nimitz")
    with a.websocket_connect("/ws/lobby", headers=ha) as la, b.websocket_connect("/ws/lobby", headers=hb) as lb:
        la.send_json({"do": "make", "level": "cislunar"})
        m = _until(lb, lambda m: m["lobbies"])
        lid = m["lobbies"][0]["id"]
        assert m["lobbies"][0]["host"] == "Halsey" and m["you"] == "Nimitz"
        lb.send_json({"do": "join", "lobby": lid})
        _until(la, lambda m: "Nimitz" in _members(m))
        lb.send_json({"do": "start"})
        assert _until(lb, lambda m: False)["kind"] == "error"
        la.send_json({"do": "side", "side": "arcvs"})
        lb.send_json({"do": "side", "side": "ghost"})
        m = _until(la, lambda m: _members(m) == {"Halsey": "arcvs", "Nimitz": "ghost"})
        assert m["kind"] == "lobby"
        assert c_post_level(b, hb, "start").status_code == 403
        la.send_json({"do": "start", "warp": 60})
        _until(lb, lambda m: next(x for x in m["levels"] if x["id"] == "cislunar")["clock"] is not None)
        ask = {"level": "anything", "system": "sol", "view": "master", "player": "arcvs", "lead": 0.05}
        with a.websocket_connect("/ws", headers=ha) as wa, b.websocket_connect("/ws", headers=hb) as wb:
            wa.send_json(ask); wb.send_json(ask)
            pa, pb = wa.receive_json(), wb.receive_json()
        assert pa["clock"]["level"] == pb["clock"]["level"] == "cislunar"
        assert "kiki-1" in pa["ships"] and "kiki-1" not in pb["ships"] and "ghost-1" in pb["ships"]
        assert next(s for s in b.get("/api/meta", headers=hb).json()["scenarios"] if s["id"] == "sol-demo")["view"] == "ghost"
        o = {"scenario": "sol-demo", "unit": "kiki-1", "view": "master", "t": 0, "g": 0.3, "target": {"bullseye": "burn", "aer": [90, 0, 30000]}}
        assert b.post("/api/order", json=o, headers=hb).status_code == 403
        r = a.post("/api/order", json={**o, "id": "h-1"}, headers=ha)
        assert r.status_code == 200 and r.json()["ship"]["goal"]["issued"] > 8e8
        again = a.post("/api/order", json={**o, "id": "h-1", "g": 0.1}, headers=ha)
        assert again.json()["ship"]["goal"]["order_id"] == r.json()["ship"]["goal"]["order_id"] and again.json()["ship"]["goal"]["g"] == 0.3
        la.send_json({"do": "leave"})
        assert _until(lb, lambda m: "Halsey" not in _members(m))["lobbies"][0]["host"] == "Nimitz"
        lb.send_json({"do": "leave"})
        m = _until(lb, lambda m: not m["lobbies"])
        assert next(x for x in m["levels"] if x["id"] == "cislunar")["clock"] is None


def test_no_session_changes_nothing(server):
    """Without signing in, nothing shared is written: settings, systems, fleets, orders."""
    app, c = server
    for refused in (c.post("/api/display/settings", json={}), c.post("/api/workshop/save", json={}),
                    c.post("/api/workshop/check", json={}), c.put("/api/fleets/luna-classis-1", json={"units": {}}),
                    c.post("/api/order", json={}), c.post("/api/bullseyes", json={"name": "x"}),
                    c.post("/api/profiles", json={"name": "x"})):
        assert refused.status_code in (401, 403), refused.text


def test_the_session_cookie_is_secure_over_https(server):
    app, c = server
    r = c.post("https://testserver/api/signin", json={"name": "Halsey", "password": "1234"})
    assert "secure" in r.headers["set-cookie"].lower()
    r = c.post("/api/signin", json={"name": "Halsey", "password": "1234"})
    assert "secure" not in r.headers["set-cookie"].lower()


def test_a_guest_looks_at_the_preview_and_gives_nothing():
    """A guest (no account) is shown the preview level, which the server started as it started
    (combat off), as [preview] side."""
    from fastapi.testclient import TestClient
    from astrum.app import create_app
    app = create_app(auth=True, preview=True)
    with TestClient(app) as c:
        me = c.get("/api/me").json()
        assert me["user"] is None and me["preview"]["level"] == "preview" and me["preview"]["focus"] == "earth"
        r = c.post("/api/guest")
        c.cookies.clear()
        g = {"cookie": f"astrum_session={r.cookies['astrum_session']}"}
        me = c.get("/api/me", headers=g).json()
        assert me["user"].startswith("guest-") and me["guest"] and not me["admin"]
        clock = next(x for x in c.get("/api/levels").json() if x["id"] == "preview")["clock"]
        assert clock and clock["combat"] is False and not clock["paused"]
        with c.websocket_connect("/ws", headers=g) as ws:
            ws.send_json({"level": "cislunar", "system": "sol", "view": "master", "lead": 0.05})
            p = ws.receive_json()
        assert p["clock"]["level"] == "preview" and "paris-2" in p["ships"] and len(p["ships"]) == 11
        assert {s["id"]: s["view"] for s in c.get("/api/meta", headers=g).json()["scenarios"]} == {"sol-demo": None, "trappist-demo": None, "preview": "arcvs"}
        o = {"scenario": "preview", "unit": "kiki-1", "g": 0.3, "target": {"body": "moon"}}
        for refused in (c.post("/api/order", json=o, headers=g), c.post("/api/level/preview", json={"do": "pause"}, headers=g),
                        c.post("/api/bullseyes", json={"name": "x"}, headers=g), c.post("/api/profiles", json={"name": "x"}, headers=g),
                        c.post("/api/display/settings", json={}, headers=g), c.post("/api/workshop/save", json={}, headers=g),
                        c.put("/api/fleets/luna-classis-1", json={"units": {}}, headers=g)):
            assert refused.status_code == 403, refused.text
        with pytest.raises(WebSocketDisconnect):
            with c.websocket_connect("/ws/lobby", headers=g) as ws:
                ws.receive_json()
        h = _signed(c, "Halsey")
        with c.websocket_connect("/ws/lobby", headers=h) as lobby:
            assert all(x["id"] != "preview" for x in _until(lobby)["levels"])
            lobby.send_json({"do": "make", "level": "preview"})
            assert "guests'" in _until(lobby, lambda m: False)["detail"]
    app.state.sim.close()


def test_a_picture_socket_is_its_session_s(server):
    """Signed out (or another signed in on the same browser), a picture socket opened before is
    closed, not answered as whoever opened it."""
    app, c = server
    h = _signed(c, "Halsey")
    with c.websocket_connect("/ws", headers=h) as ws:
        ws.send_json({"system": "sol", "t": 0})
        assert "error" not in ws.receive_json()
        c.post("/api/signout", headers=h)
        ws.send_json({"system": "sol", "t": 0})
        with pytest.raises(WebSocketDisconnect):
            ws.receive_json()


def c_post_level(client, headers, do):
    return client.post("/api/level/cislunar", json={"do": do}, headers=headers)


def test_the_host_s_rules(server):
    """One member to a side; sides fixed while it runs; anyone may pause it: as the host sets them."""
    app, c = server
    ha, hb = _signed(c, "Halsey"), _signed(c, "Nimitz")
    with c.websocket_connect("/ws/lobby", headers=ha) as la, c.websocket_connect("/ws/lobby", headers=hb) as lb:
        la.send_json({"do": "make", "level": "cislunar"})
        lid = _until(lb, lambda m: m["lobbies"])["lobbies"][0]["id"]
        lb.send_json({"do": "join", "lobby": lid})
        lb.send_json({"do": "rules", "rules": {"anyone_speed": True}})
        assert _until(lb, lambda m: False)["detail"].startswith("only the host")
        la.send_json({"do": "rules", "rules": {"shared_sides": False, "switch_sides": False}})
        la.send_json({"do": "side", "side": "arcvs"})
        _until(lb, lambda m: _members(m).get("Halsey") == "arcvs" and not m["lobbies"][0]["rules"]["shared_sides"])
        lb.send_json({"do": "side", "side": "arcvs"})
        assert "plays that side" in _until(lb, lambda m: False)["detail"]
        lb.send_json({"do": "side", "side": "jadf"})
        la.send_json({"do": "start"})
        _until(lb, lambda m: _members(m).get("Nimitz") == "jadf" and next(x for x in m["levels"] if x["id"] == "cislunar")["clock"])
        lb.send_json({"do": "side", "side": "ghost"})
        assert "fixed while the level runs" in _until(lb, lambda m: False)["detail"]
        lb.send_json({"do": "pause"})
        assert _until(lb, lambda m: False)["detail"].startswith("only the host")
        assert c.post("/api/level/cislunar", json={"do": "pause"}, headers=hb).status_code == 403
        la.send_json({"do": "rules", "rules": {"anyone_speed": True}})
        _until(lb, lambda m: m["lobbies"][0]["rules"]["anyone_speed"])
        lb.send_json({"do": "pause"})
        clock = lambda m: next(x for x in m["levels"] if x["id"] == "cislunar")["clock"] or {}
        assert clock(_until(lb, lambda m: clock(m).get("paused")))["combat"] is True
        assert c.post("/api/level/cislunar", json={"do": "run"}, headers=hb).status_code == 200
        assert c.post("/api/level/cislunar", json={"do": "stop"}, headers=hb).status_code == 403
        la.send_json({"do": "rules", "rules": {"combat": False}})
        m = _until(lb, lambda m: clock(m).get("combat") is False or m["kind"] == "error")
        assert m["kind"] != "error" and not m["lobbies"][0]["rules"]["combat"]


def test_pictures_come_unasked_and_the_server_is_healthy(server):
    """A map watching a running level is sent PICTURE_HZ pictures a second without asking again."""
    import time
    app, c = server
    h = _signed(c, "Fabian")
    with c.websocket_connect("/ws/lobby", headers=h) as lobby:
        lobby.send_json({"do": "make", "level": "cislunar"})
        lobby.send_json({"do": "side", "side": "arcvs"})
        lobby.send_json({"do": "start", "warp": 60})
        _until(lobby, lambda m: next(x for x in m["levels"] if x["id"] == "cislunar")["clock"] and _members(m).get("Fabian"))
        with c.websocket_connect("/ws", headers=h) as ws:
            ws.send_json({"level": "cislunar", "system": "sol"})
            start = time.monotonic()
            got = [ws.receive_json() for _ in range(8)]
            took = time.monotonic() - start
        assert got[0]["full"] and all(not g["full"] for g in got[1:]) and took < 8 / 20 + 1.0
        assert got[-1]["t"] > got[0]["t"]
        health = c.get("/api/health").json()
        assert health["ok"] and health["users_online"] == ["Fabian"] and "cislunar" in health["levels_running"]


def test_an_order_is_given_once_by_its_id_and_a_user_may_not_flood():
    """The same id again (a retry), or the same order straight after (a double click), is answered
    as the first and not given again."""
    import asyncio
    from astrum.gate import Busy, OrderGate
    given = []

    async def run():
        gate = OrderGate(limit=3, span_s=10)
        send = lambda n: (lambda: asyncio.sleep(0, result=given.append(n) or n))
        assert await gate.give("a", "x1", {"u": 1}, send(1)) == ("given", 1)
        assert await gate.give("a", "x1", {"u": 1}, send(2)) == ("again", 1)
        assert await gate.give("a", "x2", {"u": 1}, send(3)) == ("again", 1)
        assert await gate.give("a", "x3", {"u": 2}, send(4)) == ("given", 4)
        assert await gate.give("a", "x4", {"u": 1}, send(5)) == ("given", 5)
        try:
            await gate.give("a", "x5", {"u": 3}, send(6))
            raise AssertionError("not refused")
        except Busy:
            pass
        assert await gate.give("b", "x5", {"u": 3}, send(7)) == ("given", 7)
    asyncio.run(run())
    assert given == [1, 4, 5, 7]


def test_asked_pictures_are_answered_once_each():
    """[server] pictures = "ask"."""
    import time
    from fastapi.testclient import TestClient
    from astrum.app import create_app
    from astrum.config import load_config
    cfg = load_config()
    cfg["server"] = {**cfg["server"], "pictures": "ask"}
    app = create_app(cfg, auth=True)
    with TestClient(app) as c:
        h = _signed(c, "Scipio")
        assert c.get("/api/me", headers=h).json()["pictures"] == "ask"
        with c.websocket_connect("/ws/lobby", headers=h) as lobby:
            for m in ({"do": "make", "level": "cislunar"}, {"do": "side", "side": "jadf"}, {"do": "start", "warp": 60}):
                lobby.send_json(m)
            _until(lobby, lambda m: next(x for x in m["levels"] if x["id"] == "cislunar")["clock"] and _members(m).get("Scipio"))
            with c.websocket_connect("/ws", headers=h) as ws:
                ws.send_json({"level": "cislunar", "system": "sol", "lead": 0.02, "step": 1 / 60})
                first = ws.receive_json()
                time.sleep(0.6)
                ws.send_json({"level": "cislunar", "system": "sol", "lead": 0.02, "step": 1 / 60})
                second = ws.receive_json()
        assert first["full"] and not second["full"] and second["t"] - first["t"] > 60 * 0.25
    app.state.sim.close()


def test_dev_needs_no_sign_in():
    """serve.py --dev: every browser is [dev] user, already the host of a lobby of [dev] level (a
    scenario's id will do), on its side, the level started; pictures as [dev] says."""
    from fastapi.testclient import TestClient
    from astrum.app import create_app
    from astrum.config import load_config
    cfg = load_config()
    cfg["dev"] = {**cfg["dev"], "level": "sol-demo", "side": "jadf", "pictures": "ask"}
    app = create_app(cfg, dev=True)
    with TestClient(app) as c:
        me = c.get("/api/me").json()
        assert (me["user"], me["dev"], me["pictures"], me["lobby"] is not None) == ("dev", True, "ask", True)
        with c.websocket_connect("/ws/lobby") as lobby:
            m = _until(lobby, lambda m: _members(m).get("dev"))
        assert _members(m)["dev"] == "jadf" and next(x for x in m["levels"] if x["id"] == "cislunar")["clock"]
        assert next(s for s in c.get("/api/meta?view=arcvs").json()["scenarios"] if s["id"] == "sol-demo")["view"] == "jadf"
        with c.websocket_connect("/ws") as ws:
            ws.send_json({"level": "cislunar", "system": "sol"})
            assert ws.receive_json()["full"]
    app.state.sim.close()


def test_the_lobby_sets_the_picture_s_switches(server):
    """The host sets the picture's switches for the lobby."""
    app, c = server
    ha, hb = _signed(c, "Halsey"), _signed(c, "Nimitz")
    with c.websocket_connect("/ws/lobby", headers=ha) as la, c.websocket_connect("/ws/lobby", headers=hb) as lb:
        la.send_json({"do": "make", "level": "cislunar"})
        lid = _until(lb, lambda m: m["lobbies"])["lobbies"][0]["id"]
        lb.send_json({"do": "join", "lobby": lid})
        la.send_json({"do": "side", "side": "arcvs"})
        lb.send_json({"do": "side", "side": "arcvs"})
        la.send_json({"do": "start", "warp": 0})
        _until(lb, lambda m: _members(m) == {"Halsey": "arcvs", "Nimitz": "arcvs"} and next(x for x in m["levels"] if x["id"] == "cislunar")["clock"])
        lb.send_json({"do": "picture", "picture": {"detection": False}})
        assert _until(lb, lambda m: False)["detail"].startswith("only the host")

        def tracks(h, conn):
            with c.websocket_connect("/ws", headers=h) as ws:
                ws.send_json({"level": "cislunar", "system": "sol", "picture": {"detection": False}})
                return len(ws.receive_json().get("tracks", {}))
        seen = tracks(hb, 1)
        la.send_json({"do": "picture", "picture": {"detection": False}})
        assert _until(lb, lambda m: m["lobbies"][0]["picture"] == {"detection": False})
        assert tracks(hb, 2) > seen


def test_the_session_cookie_is_secure_behind_https_proxy(server):
    """Reverse proxy setting X-Forwarded-Proto: https still marks the session cookie Secure."""
    app, c = server
    r = c.post("/api/signin", json={"name": "Halsey", "password": "1234"}, headers={"x-forwarded-proto": "https"})
    assert r.status_code == 200 and "secure" in r.headers["set-cookie"].lower()


def test_order_gate_forgets_expired_users():
    """OrderGate._forget prunes expired _ids, _last, and _given entries."""
    import asyncio
    from astrum.gate import OrderGate

    async def run():
        gate = OrderGate(limit=5, span_s=0.01, repeat_s=0.01, keep_s=0.01)
        async def ok():
            return 1
        assert await gate.give("transient", "oid-1", {"u": 1}, ok) == ("given", 1)
        assert ("transient", "oid-1") in gate._ids and "transient" in gate._last and "transient" in gate._given
        await asyncio.sleep(0.03)
        assert await gate.give("other", "oid-2", {"u": 2}, ok) == ("given", 1)
        assert ("transient", "oid-1") not in gate._ids and "transient" not in gate._last and "transient" not in gate._given
    asyncio.run(run())


def test_simhost_does_not_import_fastapi():
    """The sim process (astrum.world + astrum.simhost) stays free of FastAPI/Starlette."""
    import subprocess
    import sys
    from conftest import ROOT
    r = subprocess.run([sys.executable, "-c", "import sys, astrum.simhost, astrum.world; assert 'fastapi' not in sys.modules"],
                       cwd=ROOT, capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stdout + r.stderr


def test_process_sim_fails_pending_calls_when_child_dies():
    """If the sim child exits with calls in flight, ProcessSim rejects pending futures instead of hanging."""
    import asyncio
    from astrum.config import load_config
    from astrum.simhost import ProcessSim

    async def run():
        sim = ProcessSim(load_config(), run_ahead=False)
        try:
            assert isinstance(await sim.call("levels", None), dict)
            sim.proc.terminate()
            sim.proc.join(timeout=5)
            with pytest.raises(RuntimeError):
                await asyncio.wait_for(sim.call("levels", None), timeout=2.0)
        finally:
            sim.close()
    asyncio.run(run())


def test_simhost_handles_concurrent_frames_safely(tmp_path):
    """Concurrent frame requests on the same and different connections do not corrupt encoders or shared state."""
    from concurrent.futures import ThreadPoolExecutor
    from astrum.config import load_config
    from astrum.simhost import SimHost
    from astrum.world import World

    w = World(load_config())
    host = SimHost(w, run_ahead=False)
    try:
        host.level({"id": "cislunar", "do": "start", "warp": 0})
        req = {"level": "cislunar", "system": "sol", "view": "arcvs", "player": "arcvs", "binary": True}
        with ThreadPoolExecutor(4) as pool:
            futs = [pool.submit(host.handle, "frame", (req, k % 2)) for k in range(24)]
            out = [f.result() for f in futs]
        assert all(isinstance(x, bytes) and len(x) > 100 for x in out)
    finally:
        host.stop()
