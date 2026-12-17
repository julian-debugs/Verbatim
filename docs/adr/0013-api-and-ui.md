# 0013 API with FastAPI and a plain page

- Status: accepted
- Date: 2026-12-17

## Context

Phase 7 turns the pipeline into a service. It needs a typed interface, a page that shows the
answer with its sources and the notice that this is not legal advice, and safeguards: the
generator is a small local model that answers one question in about 20 seconds, and an online
provider has a free quota that a stranger could use up.

## Decision

- FastAPI with Pydantic schemas, served by uvicorn. New dependencies: `fastapi` and `uvicorn`.
  `httpx2` joins the dev group because the test client of Starlette needs it.
- `POST /ask` runs the plain pipeline (V6). The agent stays on the command line, because on
  the test split it did not beat the pipeline (docs/error-analysis.md).
- One question is answered at a time. A second one gets a clear "busy" answer instead of a
  queue that outgrows the quota.
- Limits are read from environment variables: length of the question, requests per minute and
  IP, requests per day. They are kept in memory.
- The page is a static HTML file with its own script and style, served by the same app. The
  script builds the page with `textContent`, never with `innerHTML`, and the page is served
  with a content security policy that allows only its own files.
- Answers always carry the notice that they are not legal advice and what the check covers.
  The notice comes from the server, not from the page.
- Logs are structured and hold the duration, the outcome and counts. They hold neither the
  question nor any key. Errors of a provider reach the visitor as a plain message, not as the
  text of the provider.
- The rate limit holds client addresses in memory only. They are never written, and the access
  log of uvicorn, which would write them, is off.

## Alternatives considered

| Option | Pros | Cons |
| --- | --- | --- |
| FastAPI with a static page | Typed schemas, tests without a server, no front end build | The page is written by hand |
| Gradio or Streamlit | A page in a few lines | Many new dependencies, little control over the layout and the notice |
| Flask | Small | No schemas out of the box, more code for validation |
| Only `http.server` | No dependency | Everything else by hand, including input checks |

## Consequences

- The limits live in one process. With several workers each would count on its own, so the
  service runs with one worker. A shared store would be needed to scale out.
- The address of the client is the one the server sees. Behind a proxy it would be the proxy,
  so forwarded headers are not trusted until a deployment needs them.
- The page is a chat with a mascot in 2D, drawn as an inline SVG and animated with CSS. It
  needs no dependency and no file besides HTML, CSS and one script. Because of the policy, the
  figure uses classes and no `style` attributes, and it stands still when the system asks for
  less motion. The figure is an original design.
- Everything that changes the answer stays in `answering`. The API wraps it, so the results
  of ADR 0012 stay valid.
