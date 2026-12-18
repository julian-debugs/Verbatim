"""The page as text: what the content security policy and the notice require of it."""

import re
from pathlib import Path

STATIC = Path(__file__).parents[2] / "src" / "verbatim" / "api" / "static"
HTML = (STATIC / "index.html").read_text(encoding="utf-8")
CSS = (STATIC / "style.css").read_text(encoding="utf-8")
JS = (STATIC / "app.js").read_text(encoding="utf-8")
STATES = ("idle", "thinking", "found", "refuse")


def test_nothing_is_inline() -> None:
    # The policy allows own files only. An inline style or script would be blocked.
    assert not re.search(r"<style|<script(?![^>]*\bsrc=)", HTML)
    assert not re.search(r"\sstyle\s*=", HTML)
    assert not re.search(r"\son[a-z]+\s*=", HTML)


def test_the_script_does_not_write_html_or_run_strings() -> None:
    for banned in (
        "innerHTML",
        "outerHTML",
        "insertAdjacentHTML",
        "document.write",
        "eval(",
        "new Function",
    ):
        assert banned not in JS, banned


def test_the_script_sets_no_inline_style() -> None:
    assert ".style." not in JS
    assert 'setAttribute("style"' not in JS


def test_the_notices_are_always_on_the_page() -> None:
    text = HTML.lower()
    assert "not legal advice" in text
    assert "confidential" in text


def test_the_mascot_is_decoration_and_every_state_is_drawn_and_styled() -> None:
    assert re.search(r'<svg[^>]*id="pet"[^>]*aria-hidden="true"', HTML)
    for part in ("eyes-open", "eyes-up", "eyes-happy", "eyes-flat", "dots", "spark", "mark"):
        assert f'class="{part}"' in HTML or f"{part} " in HTML, part
    for state in STATES:
        assert f".s-{state}" in CSS, state


def test_every_state_the_script_sets_is_styled() -> None:
    used = set(re.findall(r'setPet\("(\w+)"', JS))
    assert used
    assert used <= set(STATES)
    assert set(STATES) <= used | {"idle"}


def test_motion_and_colour_schemes_are_respected() -> None:
    assert "prefers-reduced-motion" in CSS
    assert "prefers-color-scheme: dark" in CSS


def test_the_chat_can_be_read_by_a_screen_reader() -> None:
    assert 'role="log"' in HTML
    assert re.search(r'<label[^>]*for="question"', HTML)


def test_only_links_to_eur_lex_are_made_clickable() -> None:
    assert "https://eur-lex.europa.eu/" in JS
    assert "noopener" in JS


def test_the_note_for_the_static_demo_is_in_the_page_and_hidden_by_default() -> None:
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    assert re.search(r'<p id="static-note"[^>]*\bhidden\b', html)


def test_the_page_asks_for_no_icon_file() -> None:
    assert 'rel="icon" href="data:,"' in HTML
