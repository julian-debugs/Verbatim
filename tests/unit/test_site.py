"""The static demo page (ADR 0016): the same files as the service, without a server."""

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[2]
STATIC = ROOT / "src" / "verbatim" / "api" / "static"


@pytest.fixture(scope="module")
def site(tmp_path_factory: pytest.TempPathFactory) -> Path:
    out = tmp_path_factory.mktemp("site")
    subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "build_site.py"), "--out", str(out)], check=True
    )
    return out


def test_the_site_holds_the_page_and_the_examples(site: Path) -> None:
    for name in ("index.html", "app.js", "style.css", "examples.json", ".nojekyll"):
        assert (site / name).is_file(), name
    assert (site / "examples.json").read_bytes() == (ROOT / "demo" / "examples.json").read_bytes()


def test_the_page_says_it_is_static_and_sets_a_policy(site: Path) -> None:
    html = (site / "index.html").read_text(encoding="utf-8")
    assert '<meta name="verbatim-mode" content="static">' in html
    policy = re.search(r'http-equiv="Content-Security-Policy" content="([^"]+)"', html)
    assert policy
    assert "default-src 'none'" in policy.group(1)
    assert "script-src 'self'" in policy.group(1)
    assert "unsafe" not in policy.group(1)


def test_the_page_works_below_a_path(site: Path) -> None:
    """A project page lives at /Verbatim/, so no link may start at the root."""
    html = (site / "index.html").read_text(encoding="utf-8")
    assert "/static/" not in html
    assert not re.search(r'(?:src|href)="/', html)
    assert 'src="app.js"' in html
    assert 'href="style.css"' in html


def test_the_page_has_no_inline_script_or_style(site: Path) -> None:
    html = (site / "index.html").read_text(encoding="utf-8")
    assert not re.search(r"<script(?![^>]*\bsrc=)", html)
    assert "<style" not in html
    assert not re.search(r"\son\w+=", html)
    assert " style=" not in html


def test_the_service_page_is_not_changed_by_the_build(site: Path) -> None:
    original = (STATIC / "index.html").read_text(encoding="utf-8")
    assert "verbatim-mode" not in original
    assert "/static/app.js" in original


def test_in_static_mode_no_question_leaves_the_page() -> None:
    js = (STATIC / "app.js").read_text(encoding="utf-8")
    body = js[js.index("async function ask") :]
    assert body.index("if (STATIC)") < body.index('fetch("/ask"')


def test_the_static_page_holds_no_address_but_eur_lex_and_the_repository(site: Path) -> None:
    for name in ("index.html", "app.js"):
        text = (site / name).read_text(encoding="utf-8")
        for url in re.findall(r"https?://[^\s\"')]+", text):
            assert url.startswith(
                ("https://eur-lex.europa.eu/", "https://github.com/julian-debugs/Verbatim")
            ), (name, url)


def test_examples_are_valid_json_with_a_note(site: Path) -> None:
    data = json.loads((site / "examples.json").read_text(encoding="utf-8"))
    assert data["examples"] and data["note"]
