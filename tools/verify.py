"""Done or not done: the data, the map's build and the tests, cheapest first, stopping at the first
failure.

    python tools/verify.py            # everything: before a commit
    python tools/verify.py --quick    # the battles left out (tests marked slow)
    python tools/verify.py --serial   # the tests on one core
"""
import argparse
import importlib.util
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"


def steps(quick: bool, serial: bool) -> list[tuple[str, list[str] | str, Path]]:
    npm = shutil.which("npm")
    tests = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"]
    if quick:
        tests += ["-m", "not slow"]
    if not serial and importlib.util.find_spec("xdist"):
        tests += ["-n", "auto"]                      # pytest-xdist: a worker a core, half the wall time on 4
    return [
        ("data", [sys.executable, str(ROOT / "tools" / "check.py"), "--hours", "6" if quick else "24"], ROOT),
        ("map build", [npm, "run", "build"] if npm else "npm is not installed: the map cannot be built", WEB),
        ("tests" + (" (quick)" if quick else ""), tests, ROOT),
    ]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="The data, the map's build and the tests, stopping at the first failure.")
    ap.add_argument("--quick", action="store_true", help="leave out the tests marked slow (the battles)")
    ap.add_argument("--serial", action="store_true", help="the tests on one core, even with pytest-xdist")
    a = ap.parse_args(argv)
    plan = steps(a.quick, a.serial)
    if not (WEB / "node_modules").is_dir():
        plan[1] = ("map build", "web/node_modules is missing: cd web && npm ci", WEB)
    said, failed = [], None
    for name, cmd, cwd in plan:
        if failed:
            said.append(f"  SKIP  {name}")
            continue
        print(f"\n== {name} ==", flush=True)
        t = time.perf_counter()
        ok = not isinstance(cmd, str) and subprocess.run(cmd, cwd=cwd).returncode == 0
        if isinstance(cmd, str):
            print(cmd)
        said.append(f"  {'PASS' if ok else 'FAIL'}  {name}  ({time.perf_counter() - t:.0f} s)")
        failed = None if ok else name
    print("\n" + "\n".join(said))
    if failed:
        print(f'RESULT: FAIL - step "{failed}" failed. NOT DONE.')
        return 1
    print(f"RESULT: PASS - all {len(plan)} steps passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
