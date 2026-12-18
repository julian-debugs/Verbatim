# 0015 Checks on every change, and delivery

- Status: accepted
- Date: 2026-12-18

## Context

Until phase 7 the CI ran lint, types and tests. Nothing checked whether a change made the
answers worse, whether the image still builds, or whether a dependency has a known
vulnerability. The test split is frozen (ADR 0012), the language model of the evaluation runs
locally and takes hours, and a pull request must finish in minutes without a key.

## Decision

- **Smoke evaluation** (`make smoke`, `verbatim.evaluation.smoke`). It reads the dev split only
  and needs neither a model nor a network.
  - It checks every quote that a stored model draft proposed against the corpus again, and
    computes the answer metrics of the stored runs (plain pipeline and agent) again.
  - It runs the BM25 search over the dev questions again.
  - It compares all of this with `eval/baseline.json`. A metric may fall by 0.005 at most,
    which only absorbs rounding, because the replay is deterministic.
  - It compares a fingerprint of the prompts, the answer schema and the chunking with the one
    in the baseline. If it differs, the check fails and asks for a new measurement.
- **What the smoke evaluation shows and what it does not.** The replay gives the same numbers
  for the same files and the same code, which is why it can be a gate. It shows that the
  validator, the metrics and the search still behave as they did when the answers were
  measured, and that nobody changed what the answers depend on without measuring again. It
  does not show whether a new prompt is better or worse, because the stored answers were
  written by the old one. For a changed prompt, the gate is the fingerprint: the pull request
  stays red until the evaluation was run again and the baseline written on purpose with
  `make baseline`. Whether the new numbers are good is then read from the run files.
- The **nightly run** (`eval-nightly.yml`, also by hand) runs the smoke evaluation and all five
  search variants over the dev questions with their models, and shows how far the means moved
  from the committed run files. A drop of more than 0.05 fails the run, because the models can
  differ slightly between platforms (ADR 0014). The results are a download of the run and are
  never committed. Answers from a provider are made only on a manual start, only with the
  repository secret `GEMINI_API_KEY`, and are named as a separate series, because the
  evaluation itself used a local model, which does not run on a hosted runner in useful time.
- A run over many questions (`make answers`, the nightly run) asks again after 20 seconds, up to
  six times, when the only provider is limited (429) or busy (5xx). The judge already did
  this. The class `RetryingModel` now lives in `verbatim.llm.retry` and serves both. Waiting
  changes when an answer arrives and never its content, and the cache key does not contain it,
  so ADR 0012 is not touched. A single question from `make ask` does not wait.
- The **image** is built on every pull request without being pushed. A **tag** `v*` checks the
  code again and publishes the image to `ghcr.io/<repository>` with the version and the commit
  as tags. Only that job may write packages.
- **Actions are pinned to a full commit** with the version as a comment. A tag can be moved,
  a commit cannot. Dependabot proposes the updates, together with those of the Python
  packages and the base image. Each workflow sets its permissions and a time limit, no
  workflow uses `pull_request_target`, and a test checks all of this.
- **pip-audit** checks the locked packages that run in the service (`uv export --no-dev`).
  It runs through `uvx`, so it is no dependency of the project. A new advisory can turn an
  unrelated pull request red. That is intended, and the fix is an update or a reasoned
  exception.
- **CodeQL** analyses the Python code, the JavaScript of the page and the workflows.
- **Branch protection** on `main` requires a pull request and the four checks of `ci.yml`
  and forbids force pushes and deletion. It does not require a review, because the project has
  one maintainer.

## Alternatives considered

| Option | Pros | Cons |
| --- | --- | --- |
| Replay of the stored answers with a fingerprint (chosen) | Deterministic, fast, no key, and an unmeasured prompt change cannot pass | Cannot judge a new prompt, only demand its measurement |
| Run a provider model in every pull request | Would judge a new prompt | Needs a key in CI, is slow, and a different model than the evaluation, so it is not comparable |
| Replay from the answer cache with the full search | Would also replay the cache keys | Needs the search models and the exact ranking, which can differ between platforms (ADR 0014) |
| Pin actions to major versions | Less to maintain | A moved tag changes what runs, with write access in the release job |
| `pip-audit` as a dev dependency | Runs locally with `uv run` | A new dependency for a tool that is only needed in CI |

## Consequences

- A change of a prompt, the schema or the chunking costs a new run of the evaluation before it
  can merge. This is deliberate and follows from ADR 0012.
- The baseline is a file in the repository and is changed only by `make baseline`.
- The nightly run downloads the search models, which are cached between runs.
