import re
import tomllib

from astrum.config import ROOT


def test_the_first_paint_is_the_palette():
    """app.css paints the sign-in page before style.toml arrives: the same colours, key for key."""
    palette = tomllib.loads((ROOT / "style.toml").read_text())["palette"]
    css = (ROOT / "web" / "src" / "app.css").read_text()
    first = re.search(r":root \{(.*?)\}", css, re.S).group(1)
    assert dict(re.findall(r"--([\w-]+): (#[0-9a-f]{6});", first)) == palette


def test_no_colour_outside_the_palette():
    """Every colour in the map's source is a token; black stays for shadows."""
    loose = []
    for p in (ROOT / "web" / "src").rglob("*"):
        if p.suffix not in (".svelte", ".js", ".css") or p.name == "app.css":
            continue
        for n, line in enumerate(p.read_text().splitlines(), 1):
            if re.search(r"#[0-9a-fA-F]{3,8}\b(?![\w-])|rgba?\((?!0, 0, 0)\s*\d", line):
                loose.append(f"{p.name}:{n}: {line.strip()[:80]}")
    assert not loose, "\n".join(loose)
