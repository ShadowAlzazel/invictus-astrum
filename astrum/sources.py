"""Every figure in data/ carries a source tag (data/sources.toml): a source named there, est., or
TEMPORARY, on its line, its table, its section or its file."""
from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass
from pathlib import Path

ESTIMATE = re.compile(r"\best\.|\best\s*=\s*true\b|\bTEMPORARY\b")
NUMBER = re.compile(r"(?<![\w.\-])[-+]?\d[\d_]*(?:\.\d+)?(?:[eE][-+]?\d+)?(?![\w])")
LINE = re.compile(r"""^((?:[^#"']|"(?:[^"\\]|\\.)*"|'[^']*')*)(#.*)?$""")      # code, then its comment
KINDS = {"canon", "working"}
SECTION = re.compile(r"^#\s*-{3,}")                                            # "# ---- name ----": a section's banner


@dataclass(frozen=True)
class Untagged:
    path: str
    line: int
    key: str
    why: str

    def __str__(self) -> str:
        return f"{self.path}:{self.line} {self.key}: {self.why}"


class Sources:
    def __init__(self, path: Path):
        with path.open("rb") as f:
            doc = tomllib.load(f)
        self.root = path.parent.parent
        self.checked: list[str] = doc["checked"]
        self.not_figures: set[str] = set(doc["not_figures"])
        self.names: dict[str, dict] = doc["source"]
        self._cites = re.compile("|".join(re.escape(n) for n in sorted(self.names, key=len, reverse=True)))

    def cites(self, text: str) -> bool:
        """Whether the text names a known source or a section of one."""
        return bool(self._cites.search(text)) or "§" in text

    def tagged(self, text: str) -> bool:
        return self.cites(text) or bool(ESTIMATE.search(text))

    def files(self) -> list[Path]:
        return sorted({p for pattern in self.checked for p in self.root.glob(pattern)})

    def untagged(self) -> list[Untagged]:
        """Every figure with no tag, a file's Source citing nothing known, a source's file missing."""
        out = [Untagged("data/sources.toml", 0, name, f"its file {s['file']} is not there")
               for name, s in self.names.items() if s.get("file") and not (self.root / s["file"]).exists()]
        out += [Untagged("data/sources.toml", 0, name, f"kind is one of {sorted(KINDS)}")
                for name, s in self.names.items() if s.get("kind") not in KINDS]
        for p in self.files():
            out += self.scan(p)
        return out

    def scan(self, path: Path) -> list[Untagged]:
        rel = path.relative_to(self.root).as_posix()
        out: list[Untagged] = []
        file_tag = section_tag = table_tag = False
        block: list[str] = []                        # the comment lines just above, unbroken
        started = False
        open_value = None                            # a value over several lines: [line, key, tagged, has a figure]
        for n, raw in enumerate(path.read_text(encoding="utf-8").split("\n"), 1):
            code, comment = LINE.match(raw).groups()
            code, comment = code.strip(), comment or ""
            if not code:
                if not comment:
                    block = []
                    continue
                if not started and re.match(r"#\s*Source:", comment):
                    file_tag = self.tagged(comment)
                    if not file_tag:
                        out.append(Untagged(rel, n, "Source", "cites no source in data/sources.toml, nor est."))
                if SECTION.match(comment):
                    block, section_tag = [comment], False
                else:
                    block.append(comment)
                if block and SECTION.match(block[0]):
                    section_tag = section_tag or self.tagged(comment)
                continue
            started = True
            if open_value is not None:
                open_value[2] |= self.tagged(comment) or bool(ESTIMATE.search(code))
                open_value[3] |= self._has_figure(code)
                if code.count("]") > code.count("[") or code.count("}") > code.count("{"):
                    self._judge(out, rel, open_value, file_tag or section_tag or table_tag)
                    open_value = None
                continue
            if code.startswith("["):
                table_tag = self.tagged(comment) or any(self.tagged(c) for c in block if not SECTION.match(c))
                block = []
                continue
            block = []
            key, eq, value = code.partition("=")
            if not eq:
                continue
            key = key.strip().strip('"')
            if key in self.not_figures:
                continue
            here = [n, key, self.tagged(comment) or bool(ESTIMATE.search(value)), self._has_figure(value)]
            if value.count("[") > value.count("]") or value.count("{") > value.count("}"):
                open_value = here
                continue
            self._judge(out, rel, here, file_tag or section_tag or table_tag)
        return out

    @staticmethod
    def _has_figure(value: str) -> bool:
        value = re.sub(r'"(?:[^"\\]|\\.)*"|\'[^\']*\'', "", value)         # strings: names, notes
        value = re.sub(r"\b[A-Za-z_][\w\-]*\b", "", value)                  # keys of an inline table, true, false
        return bool(NUMBER.search(value))

    @staticmethod
    def _judge(out: list, rel: str, value: list, above: bool) -> None:
        n, key, tagged, figure = value
        if figure and not (tagged or above):
            out.append(Untagged(rel, n, key, "a figure with no source tag (a source, est., or TEMPORARY)"))


def check(root: Path) -> list[Untagged]:
    return Sources(root / "data" / "sources.toml").untagged()
