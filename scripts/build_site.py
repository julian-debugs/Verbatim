"""Build the static demo: the page of the service, without a server (ADR 0016).

    python scripts/build_site.py [--out _site]

The files are those of the service. Only the page is rewritten: it is marked as static, loads
its script and style from its own folder (a project page lives below a path) and carries its
content security policy as a meta tag, because GitHub Pages sends no headers of its own.
"""

import argparse
import shutil
from pathlib import Path

ROOT = Path(__file__).parents[1]
STATIC = ROOT / "src/verbatim/api/static"
POLICY = (
    "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
    "connect-src 'self'; base-uri 'none'; form-action 'none'"
)
HEAD = (
    '<meta name="verbatim-mode" content="static">\n'
    f'  <meta http-equiv="Content-Security-Policy" content="{POLICY}">\n'
)


def page() -> str:
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    html = html.replace("/static/", "")
    assert "<head>" in html, "index.html has no head"
    return html.replace("<head>\n", "<head>\n  " + HEAD, 1)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "_site")
    out = parser.parse_args().out
    out.mkdir(parents=True, exist_ok=True)
    (out / "index.html").write_text(page(), encoding="utf-8")
    for name in ("app.js", "style.css"):
        shutil.copyfile(STATIC / name, out / name)
    shutil.copyfile(ROOT / "demo/examples.json", out / "examples.json")
    (out / ".nojekyll").write_text("", encoding="utf-8")
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
