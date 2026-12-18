<p align="center">
  <img src="docs/assets/hero.svg" alt="Verbatim, with its mascot Para jumping" width="880">
</p>

[![CI](https://github.com/julian-debugs/Verbatim/actions/workflows/ci.yml/badge.svg)](https://github.com/julian-debugs/Verbatim/actions/workflows/ci.yml)

An EU AI Act and GDPR assistant that proves every citation.

> **Not legal advice.** This is a research tool. Answers cite the legal text, but they do not
> replace advice from a qualified lawyer.

## Results

On 48 test questions, 42 of them answerable, run once after the system was fixed
([ADR 0012](docs/adr/0012-final-evaluation.md)). The generator is a small local model
(qwen3.5:4b).

| | Citation recall | Nugget recall | Abstention right |
| --- | --- | --- | --- |
| Model without search, unchecked | 0.20 | 0.27 | 0.79 |
| Pipeline with citation check | 0.51 | 0.48 | 0.71 |
| Agent | 0.43 | 0.40 | 0.53 |

- Without search, none of the 96 quotes the model proposed stands in the law.
- Hybrid search finds 62% of the gold references in the first ten passages and BM25 alone 50%,
  a clear difference. The reranker raises it to 68%, which is not clearly more.
- The agent does not beat the pipeline: it often runs into its step limit and costs about ten
  times the input tokens.
- The pipeline refuses all six questions with a false premise instead of correcting them.

Intervals, paired differences and costs are in [docs/results.md](docs/results.md), the causes in
[docs/error-analysis.md](docs/error-analysis.md). With 42 questions only large differences are
clear. Nugget recall is rated by a model judge that says yes more often than a hand rating
([calibration](docs/judge-calibration.md)).

## Quick start

Requires [uv](https://docs.astral.sh/uv/).

```bash
git clone https://github.com/julian-debugs/Verbatim.git && cd Verbatim

# create .venv from uv.lock and install the git hooks
make install

# lint, type check, tests
make test

# compare the search variants on the dev split
make eval-retrieval

# write docs/results.md and docs/error-cases.md from the stored runs
make report
```

Answers need a language model, by default a local [Ollama](https://ollama.com) server:

```bash
ollama pull qwen3.5:4b

# answer with checked citations
make ask Q='What is an AI system?'

# the dev questions, cached answers are reused
make answers

# the agent with tools
make ask-agent Q='Since when do the prohibitions in Article 5 apply?'

# the agent on the dev questions, compared with the pipeline
make agent-eval

# rate the stored dev answers with the judge (needs its key, ADR 0011)
make judge

# rate a sample of answers by hand, for the calibration
make judge-label

# compare the hand ratings with the judge
make judge-calibration

# the final run on the test split (ADR 0012)
make eval-test

# the service and a plain page on http://127.0.0.1:8000 (ADR 0013)
make serve
```

## Try the demo

**[julian-debugs.github.io/Verbatim](https://julian-debugs.github.io/Verbatim/)** shows stored
answers to eight questions of the evaluation, answers and refusals alike, in the same page as the
service. It has no server behind it, so you cannot ask your own questions there.

## Try the service

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/chat-dark.png">
  <img src="docs/assets/chat-light.png" alt="The chat page: a question about the GDPR, an answer with an opened quote and a link to EUR-Lex, and Para jumping" width="640">
</picture>

The service runs on your own machine and listens on `127.0.0.1` only, so nobody else can reach
it. There is no hosted version, the demo above uses stored answers. It needs a language model: either a local Ollama server as
above, or your own free key of an online provider.

```bash
# then open http://127.0.0.1:8000
make serve

# or with an online provider instead of Ollama (see ADR 0008 for the names)
VERBATIM_PROVIDERS=gemini VERBATIM_GEMINI_MODEL=<model> GEMINI_API_KEY=<your key> make serve
```

The page is a chat window with a small animated mascot, Para, that waits, thinks, finds a source or declines. It follows the light or dark setting of your system.

| Waiting | Searching | Found a source | Declining |
| :---: | :---: | :---: | :---: |
| <img src="docs/assets/para-idle.svg" alt="Para waiting" width="120"> | <img src="docs/assets/para-thinking.svg" alt="Para searching with a magnifier" width="120"> | <img src="docs/assets/para-found.svg" alt="Para jumping because it found a source" width="120"> | <img src="docs/assets/para-refuse.svg" alt="Para declining to answer" width="120"> |

The first start downloads the embedding models. Questions are not stored, and the logs hold
neither the question nor a key nor an address (ADR 0013). Limits per visitor and per day are set
with `VERBATIM_RATE_PER_MINUTE` and `VERBATIM_DAILY_LIMIT`.

### With Docker

```bash
# the service on http://127.0.0.1:8000 and the traces on http://127.0.0.1:16686
make up

# stop the containers
make down
```

The language model is still the Ollama of your machine (the container reaches it as
`host.docker.internal`), or an online provider with your own key set in your shell. The first
start downloads the search models and embeds the texts, which takes a few minutes. They are kept
in volumes, so later starts take seconds. If port 8000 is taken, use `VERBATIM_PORT=8010 make up`.
The container runs without root rights on a read-only file system, and both ports are open on
your machine only (ADR 0014).

## Architecture

```mermaid
flowchart LR
    Q["Question"] --> S["Search<br/>BM25 + dense + reranker"]
    C[("Corpus<br/>AI Act and GDPR<br/>as of 2026-11-27")] --> S
    S --> M["Language model<br/>drafts statements with quotes"]
    AG["Agent<br/>search, get article,<br/>check date, classify risk"] --> M
    M --> V{"Validator<br/>is the quote word for word<br/>in the cited provision?"}
    C --> V
    V -- "at least one quote passes" --> A["Answer with sources<br/>and a disclaimer"]
    V -- "nothing passes" --> R["Abstain"]
```

A question goes through search (hybrid with reranker), a language model that drafts statements
with quotes, and a validator that keeps a statement only if at least one quote appears word for
word in the cited provision. If nothing passes, the assistant abstains. The validator proves that
a quote is in the law, not that it supports the statement.

The agent adds four tools in front of the same validator: search, the exact text of a provision,
the application dates of a provision (a table checked against Article 113, before and after the
Digital Omnibus) and a risk class with verified quotes. It stops after six tool calls. The target
design is in [docs/plan.md](docs/plan.md).

## How the evaluation works

The gold test set is created before the system exists. It is labelled twice and split into dev and
test. Part of the labels were drafted with a language model, as recorded in the guide. See the [labelling guide](eval/testset/labeling-guide.md).

Retrieval is measured deterministically against the gold references (recall@k, MRR and nDCG,
with bootstrap intervals) for BM25, dense, hybrid and reranked search, and for chunks of fixed
length. Answers are measured by rules (citations, abstention, dates) and by a model judge for the
required points, calibrated against hand ratings ([ADR 0011](docs/adr/0011-judge.md)). Variants
are compared question by question.

## Limits

[docs/limits.md](docs/limits.md) lists what the project does not do and what its numbers do not
show. [docs/error-analysis.md](docs/error-analysis.md) names the findings with the questions they
rest on, [docs/error-cases.md](docs/error-cases.md) lists every question with its tags. The main
limits:

- Not legal advice. A checked quote is in the law, which does not mean it supports the statement.
- The texts are those in force on 27 November 2026, in English.
- One small local model, and 48 test questions, so only large differences are clear.
- The judge was calibrated on dev answers only.

## Reproducing the results

The stored runs are in `eval/runs`, so the tables can be rebuilt without a model:

```bash
# writes docs/results.md and docs/error-cases.md from eval/runs
make report

# empty: the files in the repository are what the script makes
git diff
```

On a fresh clone with an empty package cache, `make install`, `make test`, `make smoke` and
`make report` took 13 seconds together on a fast connection, and `git status` stayed clean
afterwards. The first start of the service additionally downloads the search models.

A new run of the answers needs the language model and takes hours (`make eval-test`). The
search part runs in minutes on a laptop (`make eval-retrieval`).

Every pull request replays the stored dev answers and the BM25 search without a model and
compares them with `eval/baseline.json`:

```bash
# check against the baseline
make smoke

# write a new baseline, only after a new measurement
make baseline
```

A changed prompt, answer schema or chunking turns the check red until the evaluation was run
again, because stored answers cannot judge a new prompt ([ADR 0015](docs/adr/0015-ci-and-delivery.md)).
The nightly workflow runs all search variants over the dev questions and keeps the results as a
download. A tag such as `v1.0.0` publishes the image to the GitHub Container Registry.

## Decisions

Architecture decision records live in [docs/adr](docs/adr):

- [0001 Topic choice](docs/adr/0001-topic-choice.md)
- [0002 Python tooling](docs/adr/0002-python-tooling.md)
- [0003 Corpus version](docs/adr/0003-corpus-version.md)
- [0004 HTML parser](docs/adr/0004-html-parser.md)
- [0005 In-memory vector index](docs/adr/0005-vector-index.md)
- [0006 Embeddings with fastembed](docs/adr/0006-embeddings-with-fastembed.md)
- [0007 Reranker](docs/adr/0007-reranker.md)
- [0008 Language model access](docs/adr/0008-llm-access.md)
- [0009 Chunk size](docs/adr/0009-chunk-size.md)
- [0010 Agent as a state machine](docs/adr/0010-agent-state-machine.md)
- [0011 Judge for answer quality](docs/adr/0011-judge.md)
- [0012 Variants and the final run](docs/adr/0012-final-evaluation.md)
- [0013 Service and page](docs/adr/0013-api-and-ui.md)
- [0014 Tracing and the container](docs/adr/0014-tracing-and-container.md)
- [0015 Checks on every change, and delivery](docs/adr/0015-ci-and-delivery.md)
- [0016 A static demo with stored answers](docs/adr/0016-static-demo.md)

## Licence and data sources

Code under the [MIT licence](LICENSE).

The corpus is built from [EUR-Lex](https://eur-lex.europa.eu) (© European Union, reuse under
Decision 2011/833/EU):

| Act | Articles and annexes | Recitals |
| --- | --- | --- |
| AI Act, Regulation (EU) 2024/1689 | Consolidated text of 27 July 2026, including the Digital Omnibus (Regulation (EU) 2026/1744) | Official Journal |
| GDPR, Regulation (EU) 2016/679 | Consolidated text including the 2018 corrigendum | Official Journal |

Consolidated texts are a documentation tool without legal effect. Only the Official Journal is
authentic. See [ADR 0003](docs/adr/0003-corpus-version.md),
[data licences](docs/data-licenses.md) and the
[Omnibus status note](data/status/digital-omnibus.md).

```bash
# download the sources (checked by sha256) and rebuild data/processed
make corpus
```
