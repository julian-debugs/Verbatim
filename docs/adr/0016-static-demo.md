# 0016 A static demo with stored answers

- Status: accepted
- Date: 2026-12-19

## Context

Phase 9 asks for a demo that anyone can open and that cannot cost money or leak anything. The
plan sketched a Hugging Face Space with stored examples, free questions with a visitor's own key
and a circuit breaker. A Docker Space needs a paid plan on Hugging Face, and only static Spaces
are free. Free questions need a server that runs the search models, which means a host that
costs money or sleeps.

## Decision

- The demo is a **static page with stored answers**, published to **GitHub Pages**. The
  repository is public, Pages costs nothing, and the page lives next to the code. There is no
  server, no provider call, no key and nothing to abuse.
- It is the **same page as the service**: `index.html`, `style.css` and `app.js`. A marker in
  the page (`verbatim-mode` set to `static`) switches the script from `POST /ask` to a stored
  answer. The service page is unchanged and carries no marker. One page means the demo cannot
  drift from the real one, and the tests of the page apply to both.
- **Examples** are written to `demo/examples.json` by `scripts/build_examples.py` from the
  stored test run of the pipeline (`eval/runs/answers-test.json`). The rule is the first
  question of each of the eight categories in the test split, by id. The rule looks at no
  result, so five answered and three refused questions appear as the final run made them, and
  the demo does not show only what went well. Each response has the shape of the service. The
  notices are those of the service. A test checks that every stored quote is still in the
  corpus.
- **A pause before the answer.** The page shows Para searching for three seconds, then the
  stored answer. The pause is only a pause, and the text of the page says that the answers are
  stored. The real time of the local model (up to a minute) is not imitated.
- **No free questions.** The input is disabled and a note names the local version. The
  option with a visitor's own key and a circuit breaker is dropped, because it would need a
  server. The service of phase 7 remains for that, with its limits.
- **Build and publication.** `scripts/build_site.py` writes the files into `_site`, rewrites
  the paths so the page works below `/Verbatim/`, and adds the content security policy as a
  meta tag (`default-src 'none'`, scripts and styles from the same origin only), because Pages
  sends no headers of its own. `pages.yml` builds and deploys on every change of `main`. Only
  the deploy job may write Pages (`pages` and `id-token`).
- No new dependency. The scripts use the standard library and the project.

## Alternatives considered

| Option | Pros | Cons |
| --- | --- | --- |
| GitHub Pages, stored answers (chosen) | Free, same repository, no server, nothing to abuse | No free questions |
| Hugging Face Docker Space | Free questions possible | Needs a paid plan, sleeps when idle |
| Hugging Face static Space | Free | A second place to keep in step, no advantage over Pages |
| Own key of the visitor on a hosted service | Free questions | Needs a host that costs money or sleeps, and a key in a request |
| Video or animated image of a session | Simple | Not interactive, and cannot show a refusal on demand |

## Consequences

- The demo shows eight questions. Anyone who wants to ask their own runs the service (README).
- The stored answers are those of the evaluated model and version. Rebuilding them is a step
  of the script, and the examples change only when the test run files do.
