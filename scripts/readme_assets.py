"""Make the vector pictures of the README from the mascot in the page.

    python scripts/readme_assets.py [--out docs/assets]

The mascot is drawn once, in src/verbatim/api/static/index.html, and animated by the rules
after the marker in style.css. The pictures are copies of both, one per state, plus a banner.
They use fixed colours on a card of their own, because a picture in a README does not know
whether the page around it is light or dark. They hold no script and no outside reference.
`make assets` runs this script and tests/unit/test_docs.py checks that the files are current.
"""

import argparse
import re
from pathlib import Path

ROOT = Path(__file__).parents[1]
STATIC = ROOT / "src/verbatim/api/static"
MARKER = "/* The mascot."
STATES = ("idle", "thinking", "found", "refuse")
CARD = "#f6f4ee"
FONT = "-apple-system, 'Segoe UI', Helvetica, Arial, sans-serif"
COLOURS = (
    ":root { --edge: #26231f; --lens: #1f7a6d; --glass: #cfe9e4; --glass-opacity: 0.55;"
    " --shadow: rgba(38, 35, 31, 0.14); }"
)
# What a state needs to show: the pet is drawn with every part, the class picks the parts.
PET_BOX = (-14, -26, 210, 212)  # x, y, width, height around the 180 x 176 drawing


def _pet(html: str, state: str) -> str:
    match = re.search(r'<svg id="pet".*?</svg>', html, re.DOTALL)
    assert match, "the mascot is missing from index.html"
    inner = match.group(0)
    inner = re.sub(r'^<svg id="pet" class="pet s-idle" viewBox="[^"]*"[^>]*>', "", inner)
    return re.sub(r"</svg>$", "", inner).replace("\n        ", "\n").strip() + f"\n<!--{state}-->"


def _style(css: str) -> str:
    rules = css[css.index(MARKER) :]
    rules = re.sub(r"/\*.*?\*/", "", rules, flags=re.DOTALL)
    return COLOURS + "\n" + rules.strip() + "\ntext { font-family: " + FONT + "; }"


def _svg(width: int, height: int, body: str, css: str, title: str) -> str:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
        f'width="{width}" height="{height}" role="img" aria-label="{title}">\n'
        f"<title>{title}</title>\n<style>\n{css}\n</style>\n{body}\n</svg>\n"
    )


def _nested(inner: str, state: str, x: float, y: float, scale: float) -> str:
    x0, y0, w, h = PET_BOX
    return (
        f'<svg class="pet s-{state}" x="{x}" y="{y}" width="{w * scale:.1f}" '
        f'height="{h * scale:.1f}" viewBox="{x0} {y0} {w} {h}" overflow="visible">\n'
        f"{inner}\n</svg>"
    )


def _pills(labels: list[str], x: int, y: int) -> list[str]:
    parts: list[str] = []
    for label in labels:
        width = 14 * 2 + round(len(label) * 8.6)
        parts.append(
            f'<rect x="{x}" y="{y}" width="{width}" height="30" rx="15" fill="#e3efec" '
            f'stroke="#1f7a6d" stroke-opacity="0.35"/>'
            f'<text x="{x + width / 2:.1f}" y="{y + 20}" font-size="14" fill="#1f5f55" '
            f'text-anchor="middle" font-weight="600">{label}</text>'
        )
        x += width + 12
    return parts


def build() -> dict[str, str]:
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    css = _style((STATIC / "style.css").read_text(encoding="utf-8"))
    titles = {
        "idle": "Para, the mascot, waiting",
        "thinking": "Para, the mascot, searching with a magnifier",
        "found": "Para, the mascot, jumping because it found a source",
        "refuse": "Para, the mascot, declining to answer",
    }
    files: dict[str, str] = {}
    for state in STATES:
        pet = _nested(_pet(html, state), state, 0, 0, 1)
        card = f'<rect width="210" height="212" rx="24" fill="{CARD}"/>'
        files[f"para-{state}.svg"] = _svg(210, 212, card + "\n" + pet, css, titles[state])
    hero_pet = _nested(_pet(html, "found"), "found", 24, 18, 1)
    hero = "\n".join(
        [
            f'<rect width="880" height="250" rx="28" fill="{CARD}"/>',
            hero_pet,
            '<text x="270" y="108" font-size="64" font-weight="700" fill="#26231f">Verbatim</text>',
            '<text x="272" y="146" font-size="21" fill="#4a463e">'
            "Answers on the EU AI Act and the GDPR</text>",
            '<text x="272" y="176" font-size="21" fill="#1f7a6d" font-weight="600">'
            "that prove every citation.</text>",
            *_pills(["hybrid search", "quotes checked", "measured accuracy"], 272, 196),
        ]
    )
    files["hero.svg"] = _svg(880, 250, hero, css, "Verbatim, with its mascot Para jumping")
    return files


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "docs/assets")
    out = parser.parse_args().out
    out.mkdir(parents=True, exist_ok=True)
    for name, text in build().items():
        (out / name).write_text(text, encoding="utf-8")
        print(f"wrote {out / name}")


if __name__ == "__main__":
    main()
