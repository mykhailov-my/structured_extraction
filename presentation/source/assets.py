"""Pictures for the deck: line icons, and the recorded demo drawn as terminal windows.

    uv run python presentation/source/assets.py

Icons are 24-unit SVG strokes rasterised by PyMuPDF, in white (for coloured badges) and in
the deck's teal. The terminal windows are the plain-text copies the demo wrote with --record
(presentation/pitch-run.txt for the pitch, presentation/demo-run.txt for all ten scenes), set
in Menlo with the colours the demo prints in a terminal. Writes presentation/source/assets/ and
a manifest of the windows' sizes for deck.js.
"""

import json
import re
import sys
import textwrap
from pathlib import Path

import pymupdf

HERE = Path(__file__).parent
OUT = HERE / "assets"
RUNS = {  # transcript, window title, scenes per backup slide (about 20 lines each)
    "pitch": ("pitch-run.txt", "make pitch  ·  recorded 10 Dec 2026", [[1], [2, 3, 4]]),
    "demo": (
        "demo-run.txt",
        "make demo  ·  recorded 10 Dec 2026",
        [[1, 2], [3, 4, 5], [6, 7], [8, 9], [10]],
    ),
}
MENLO = "/System/Library/Fonts/Menlo.ttc"

ICONS = {
    "search": '<circle cx="11" cy="11" r="7"/><path d="M21 21l-4.35-4.35"/>',
    "database": '<ellipse cx="12" cy="5" rx="8" ry="3"/><path d="M4 5v14c0 1.66 3.58 3 8 3s8-1.34'
    ' 8-3V5"/><path d="M4 12c0 1.66 3.58 3 8 3s8-1.34 8-3"/>',
    "bot": '<rect x="4" y="8" width="16" height="12" rx="2"/><path d="M12 8V4"/>'
    '<circle cx="12" cy="3" r="1"/><path d="M9 13v2M15 13v2M2 14h2M20 14h2"/>',
    "server": '<rect x="3" y="3" width="18" height="7" rx="2"/><rect x="3" y="14" width="18"'
    ' height="7" rx="2"/><path d="M7 6.5h.01M7 17.5h.01"/>',
    "shield": '<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/><path d="M9 12l2 2 4-4"/>',
    "zap": '<path d="M13 2L3 14h9l-1 8 10-12h-9l1-8z"/>',
    "bell": '<path d="M18 8a6 6 0 0 0-12 0c0 7-3 9-3 9h18s-3-2-3-9"/>'
    '<path d="M13.73 21a2 2 0 0 1-3.46 0"/>',
    "activity": '<path d="M22 12h-4l-3 9L9 3l-3 9H2"/>',
    "braces": '<path d="M8 3H7a2 2 0 0 0-2 2v5a2 2 0 0 1-2 2 2 2 0 0 1 2 2v5a2 2 0 0 0 2 2h1"/>'
    '<path d="M16 21h1a2 2 0 0 0 2-2v-5a2 2 0 0 1 2-2 2 2 0 0 1-2-2V5a2 2 0 0 0-2-2h-1"/>',
    "refresh": '<path d="M21 12a9 9 0 1 1-3-6.7L21 8"/><path d="M21 3v5h-5"/>',
    "mail": '<rect x="2" y="4" width="20" height="16" rx="2"/><path d="M22 6l-10 7L2 6"/>',
    "alert": '<path d="M10.29 3.86L1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71'
    ' 3.86a2 2 0 0 0-3.42 0z"/><path d="M12 9v4M12 17h.01"/>',
    "clock": '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 3"/>',
    "lock": '<rect x="4" y="11" width="16" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/>',
    "layers": '<path d="M12 2L2 7l10 5 10-5-10-5z"/><path d="M2 17l10 5 10-5"/>'
    '<path d="M2 12l10 5 10-5"/>',
    "chat": '<path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/>',
    "check": '<path d="M20 6L9 17l-5-5"/>',
    "terminal": '<path d="M4 17l6-6-6-6"/><path d="M12 19h8"/>',
    "flask": '<path d="M9 3h6"/><path d="M10 3v6L4.5 19a2 2 0 0 0 1.8 3h11.4a2 2 0 0 0 1.8-3L14'
    ' 9V3"/><path d="M7 15h10"/>',
    "key": '<circle cx="7.5" cy="15.5" r="4.5"/><path d="M10.7 12.3L21 2"/><path d="M16 7l3 3"/>'
    '<path d="M19 4l2 2"/>',
    "gauge": '<path d="M12 14l4-4"/><path d="M3.34 19a10 10 0 1 1 17.32 0"/>',
    "file": '<path d="M14 3H6a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V9z"/>'
    '<path d="M14 3v6h6"/><path d="M8 13h8M8 17h5"/>',
    "brain": '<circle cx="12" cy="12" r="3"/><path d="M12 3v3M12 18v3M3 12h3M18 12h3M5.6'
    ' 5.6l2.1 2.1M16.3 16.3l2.1 2.1M5.6 18.4l2.1-2.1M16.3 7.7l2.1-2.1"/>',
    "x": '<path d="M18 6L6 18M6 6l12 12"/>',
    "arrow": '<path d="M5 12h14M13 6l6 6-6 6"/>',
    "user": '<circle cx="12" cy="8" r="4"/><path d="M4 21v-1a6 6 0 0 1 6-6h4a6 6 0 0 1 6 6v1"/>',
}
COLOURS = {"white": "#FFFFFF", "teal": "#1F7A7A", "ink": "#15232B", "gold": "#F2A71B"}

# The demo's terminal colours (service/demo.py's STYLE), on a dark window.
INK = {
    "text": (0.84, 0.87, 0.89),
    "head": (0.37, 0.83, 0.78),
    "dim": (0.52, 0.58, 0.62),
    "ok": (0.48, 0.85, 0.56),
    "bad": (1.0, 0.45, 0.45),
    "warn": (0.95, 0.76, 0.31),
    "req": (0.78, 0.57, 0.92),
}
WINDOW = (0.06, 0.09, 0.12)
DOTS = [(1.0, 0.37, 0.34), (1.0, 0.74, 0.18), (0.16, 0.78, 0.25)]


def icons() -> None:
    for name, body in ICONS.items():
        for colour, hex_ in COLOURS.items():
            svg = (
                '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
                f'stroke="{hex_}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">'
                f"{body}</svg>"
            )
            page = pymupdf.open(stream=svg.encode(), filetype="svg")[0]
            page.get_pixmap(matrix=pymupdf.Matrix(12, 12), alpha=True).save(
                OUT / f"icon-{name}-{colour}.png"
            )


def style(line: str) -> str:
    """The style the demo printed this line in, from its shape (the copy is plain text)."""
    text = line.strip()
    if line.startswith(("━━", "structured_extraction ·", "Done:")):
        return "head"
    if line.startswith("→ "):
        return "req"
    if line.startswith("   "):
        return "dim"
    if "400 Bad Request" in text or re.match(r"\d: 429", text):
        return "bad"
    if text.startswith(("log:", '[{"alert"', "waits for a person", "reports.user@example.com (")):
        return "warn"
    if text.startswith(
        (
            "answered ·",
            "needs_confirmation ·",
            "200 · cached",
            "outbox: 1",
            "202 ·",
            "200 · anthropic",
            "the phone and the ІПН in the trace and the log: 0",
        )
    ):
        return "ok"
    if re.match(r"(\d+\.\d+ s  |tool  |trace |\[S\d\]|found and masked|the trace's question|"
                r"posting_stats is served|the key holds|refused by|INCR|GET /v1/jobs|"
                r"\(the limit|agent_|outbox: 0|200 · (yes|the same))", text):  # fmt: skip
        return "dim"
    return "text"


def scenes(transcript: str) -> dict[int, list[str]]:
    found: dict[int, list[str]] = {}
    current = 0
    for line in transcript.splitlines():
        if m := re.match(r"━━ (\d+)/\d+", line):
            current = int(m.group(1))
        elif line.startswith("Done:"):
            current = 0
        # the scene's caption (the slide's title says it), not its timed SSE events
        caption = (
            line.startswith("   ")
            and line[3:4] not in " 0123456789"  # wrapped answers and timings are output
            and "API up" not in line
        )
        if current and line.strip() and not caption:
            found.setdefault(current, []).append(line)
    return found


def wrap(lines: list[str], cols: int) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    for line in lines:
        kind = style(line)
        if line.startswith("━━"):  # the header's rule is decoration: cut it to the width
            out.append((kind, line[:cols]))
            continue
        lead = len(line) - len(line.lstrip(" "))
        pieces = textwrap.wrap(
            line.strip(),
            cols - lead,
            subsequent_indent="  ",
            break_long_words=True,
            break_on_hyphens=False,
        )
        out.extend((kind, " " * lead + piece) for piece in pieces or [""])
    return out


def terminal(
    lines: list[tuple[str, str]], path: Path, cols: int, title: str, size: float = 13
) -> dict:
    font = pymupdf.Font(fontfile=MENLO)
    char = font.text_length("M", fontsize=size)
    step = size * 1.42
    pad, top = 24, 50
    width = pad * 2 + char * cols
    height = top + step * len(lines) + pad
    doc = pymupdf.open()
    page = doc.new_page(width=width, height=height)
    page.draw_rect(page.rect, color=None, fill=WINDOW, radius=12 / min(width, height))
    for i, colour in enumerate(DOTS):
        page.draw_circle((pad + 6 + i * 20, 22), 6, color=None, fill=colour)
    page.insert_text(
        ((width - font.text_length(title, fontsize=11)) / 2, 26),
        title,
        fontsize=11,
        fontname="menlo",
        fontfile=MENLO,
        color=INK["dim"],
    )
    page.draw_line((0, 40), (width, 40), color=(0.16, 0.2, 0.24), width=1)
    y = top + size
    for kind, text in lines:
        page.insert_text(
            (pad, y), text, fontsize=size, fontname="menlo", fontfile=MENLO, color=INK[kind]
        )
        y += step
    page.get_pixmap(matrix=pymupdf.Matrix(3, 3), alpha=True).save(path)
    return {"file": path.name, "w": width, "h": height}


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    icons()
    cols = 104
    manifest: dict[str, list[dict]] = {}
    for name, (file, title, groups) in RUNS.items():
        found = scenes((HERE.parent / file).read_text("utf-8"))
        wanted = sorted({n for group in groups for n in group})
        if sorted(found) != wanted:
            print(f"{file} has scenes {sorted(found)}, not {wanted}", file=sys.stderr)
            return 1
        manifest[name] = []
        for n, group in enumerate(groups, 1):
            lines = wrap([line for scene in group for line in found[scene]], cols)
            picture = OUT / f"terminal-{name}-{n}.png"
            manifest[name].append(terminal(lines, picture, cols, title) | {"scenes": group})
    (OUT / "manifest.json").write_text(json.dumps(manifest, indent=1) + "\n", "utf-8")
    for name, items in manifest.items():
        for item in items:
            print(name, item["file"], round(item["h"]), item["scenes"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
