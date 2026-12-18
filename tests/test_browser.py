"""The map in a real browser: `serve.py --dev` on a free port, opened in headless Chromium
(web/tests/smoke.browser.mjs). Needs node and its playwright package with Chromium
(`npm i -g playwright`, then `npx playwright install chromium`); skipped without them."""
import shutil
import socket
import subprocess
import sys
import time
import urllib.request

import pytest

from conftest import ROOT

SMOKE = ROOT / "web" / "tests" / "smoke.browser.mjs"


def _playwright() -> bool:
    if shutil.which("node") is None:
        return False
    return subprocess.run(["node", "-e", "require.resolve('playwright')"], cwd=ROOT / "web", capture_output=True).returncode == 0


@pytest.mark.slow
@pytest.mark.skipif(not (ROOT / "web" / "dist" / "index.html").exists(), reason="the map is not built (cd web && npm run build)")
@pytest.mark.skipif(not _playwright(), reason="node's playwright is not installed")
def test_the_map_opens_draws_and_gets_its_pictures():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = subprocess.Popen([sys.executable, "serve.py", "--dev", "--port", str(port)], cwd=ROOT,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    try:
        url = f"http://127.0.0.1:{port}/"
        for _ in range(120):
            try:
                urllib.request.urlopen(url + "api/health", timeout=1)
                break
            except OSError:
                assert server.poll() is None, server.stdout.read()
                time.sleep(0.5)
        r = subprocess.run(["node", str(SMOKE), url], cwd=ROOT / "web", capture_output=True, text=True, timeout=120)
        assert r.returncode == 0, r.stdout + r.stderr
    finally:
        server.terminate()
        server.wait(timeout=30)
