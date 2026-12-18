"""The README, the limits chapter and the pictures, checked as text (phase 9)."""

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).parents[2]
README = (ROOT / "README.md").read_text(encoding="utf-8")
LIMITS = (ROOT / "docs" / "limits.md").read_text(encoding="utf-8")
ASSETS = ROOT / "docs" / "assets"
SVGS = sorted(ASSETS.glob("*.svg"))


def _targets(text: str) -> list[str]:
    links = re.findall(r"\]\(([^)\s]+)\)", text)
    images = re.findall(r'(?:src|srcset)="([^"]+)"', text)
    return [t for t in links + images if not t.startswith(("http", "#", "mailto:"))]


def test_every_relative_link_and_picture_exists() -> None:
    for name, text in (("README.md", README), ("docs/limits.md", LIMITS)):
        base = ROOT if name == "README.md" else ROOT / "docs"
        for target in _targets(text):
            path = (base / target.split("#")[0]).resolve()
            assert path.exists(), f"{name}: {target}"


def test_the_readme_has_the_expected_sections_in_order() -> None:
    headings = re.findall(r"^## (.+)$", README, re.MULTILINE)
    for earlier, later in (("Results", "Quick start"), ("Quick start", "Architecture")):
        assert headings.index(earlier) < headings.index(later)
    for needed in ("Results", "Quick start", "Architecture", "Limits", "Reproducing the results"):
        assert any(h.startswith(needed) for h in headings), needed


def test_the_results_come_before_everything_but_the_introduction() -> None:
    first = README.index("## ")
    assert README.index("## Results") == first


def test_the_notice_that_this_is_no_legal_advice_is_near_the_top() -> None:
    assert "Not legal advice" in README[:2500]


def test_the_architecture_is_drawn() -> None:
    block = re.search(r"```mermaid\n(.+?)```", README, re.DOTALL)
    assert block
    for part in ("Search", "Validator", "Agent"):
        assert part in block.group(1)


def test_the_readme_links_the_limits_and_the_chapter_covers_them() -> None:
    assert "docs/limits.md" in README
    text = LIMITS.casefold()
    for topic in (
        "legal advice",
        "as-of date",
        "english",
        "42 of them answerable",
        "small local model",
        "supports the statement",
        "judge",
    ):
        assert topic in text, topic


def test_comments_in_code_blocks_stand_above_the_command() -> None:
    """A comment behind a command wraps onto the next line in a narrow window."""
    for name, text in (("README.md", README), ("docs/limits.md", LIMITS)):
        for block in re.findall(r"```(?:bash|sh)\n(.+?)```", text, re.DOTALL):
            for line in block.splitlines():
                assert line.startswith("#") or not re.search(r"\s#\s", line), f"{name}: {line}"


def test_the_name_is_written_with_a_capital_in_the_banner() -> None:
    hero = (ASSETS / "hero.svg").read_text(encoding="utf-8")
    assert ">Verbatim</text>" in hero
    assert ">verbatim</text>" not in hero


def test_the_mascot_is_in_the_readme_with_a_description() -> None:
    images = re.findall(r"<img [^>]*>", README)
    assert any("para" in i or "hero" in i for i in images)
    assert all('alt="' in i for i in images)


def test_the_pictures_exist_for_both_colour_schemes() -> None:
    assert "prefers-color-scheme" in README or "<picture>" in README
    assert (ASSETS / "chat-light.png").is_file()
    assert (ASSETS / "chat-dark.png").is_file()


def test_the_vector_pictures_hold_no_script_and_no_outside_reference() -> None:
    assert len(SVGS) >= 4
    for svg in SVGS:
        text = svg.read_text(encoding="utf-8")
        assert "<script" not in text, svg.name
        assert "onload" not in text and "onclick" not in text, svg.name
        assert "javascript:" not in text, svg.name
        assert not re.search(r"(?:href|src)=[\"']https?:", text), svg.name
        assert "@import" not in text and "url(http" not in text, svg.name
        assert "<foreignObject" not in text, svg.name


def test_the_pictures_move_but_respect_reduced_motion() -> None:
    for svg in SVGS:
        text = svg.read_text(encoding="utf-8")
        if "@keyframes" in text:
            assert "prefers-reduced-motion" in text, svg.name


def test_the_pictures_are_the_ones_the_script_makes(tmp_path: Path) -> None:
    """The mascot is drawn once, in the page. The pictures are copies, made by a script."""
    subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "readme_assets.py"), "--out", str(tmp_path)],
        check=True,
    )
    made = {p.name: p.read_bytes() for p in sorted(tmp_path.glob("*.svg"))}
    assert made == {p.name: p.read_bytes() for p in SVGS}
