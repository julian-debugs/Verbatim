# 0014 Tracing with OpenTelemetry, and the container

- Status: accepted
- Date: 2026-12-17

## Context

Phase 7 asks that every request shows up as a trace, and that the service starts with
`docker compose up`. A trace should answer where the time went and what happened when a
provider was limited. The questions of visitors are not to be stored, so a trace must not hold
them. The machine has 16 GB of memory, and on a Mac a container cannot use the graphics chip,
so a model in a container is much slower than one started natively.

## Decision

- Use OpenTelemetry. `opentelemetry-api` is already there through FastAPI. New dependencies:
  `opentelemetry-sdk` and `opentelemetry-exporter-otlp-proto-http`.
- One span per request (`ask`) with the outcome, the status and counts, and a child span for
  the search and one for each model call, with provider, model, tokens and finish reason. The
  spans are made by wrappers around the retriever and the model. The answering code is
  unchanged, so ADR 0012 stays valid.
- FastAPI makes a span for each request and route on its own. The spans above sit below it,
  so one trace runs from the request to the model call. The check of `/health` by the container
  adds a trace every thirty seconds.
- The index stays in memory and Qdrant is not used. The corpus has about 1,700 chunks, and an
  approximate search would change the system that was measured in phase 6 (ADR 0005).
- A provider that is skipped (limit, server error) becomes an event on the current span, with
  the name of the provider and the status code, never the body of its response.
- A span holds no question, no quote and no key. A test checks the spans of the service. The
  spans that FastAPI makes on its own are outside that test, so they were checked on a running
  stack: a question of 2,100 characters, one of two characters, one above the limit and a body
  that is not JSON each left a trace with the status 422 and without any of their text, and the
  same holds for the logs. A provider that was down left the event `provider_unavailable` on
  the span of the model call, marked the request as an error and showed no text of the error.
- Export happens only if `OTEL_EXPORTER_OTLP_ENDPOINT` is set. Without it the spans are
  dropped and nothing is sent anywhere. Each log line carries the trace id.
- The backend in Compose is Jaeger, one container that takes OTLP and has a page to look at
  the traces.
- The image has two stages. The first installs the locked dependencies, the second holds the
  environment, the processed texts and the code, runs as a user without rights and listens on
  `0.0.0.0` inside the container. Compose publishes the port on `127.0.0.1` only.
- Models of the search are downloaded on first start into a volume, not into the image.
- The passages are embedded in batches of 16 inside the container (`VERBATIM_EMBED_BATCH`).
  The default stays 256, as in all measured results. One call with 256 for the 1,711 chunks
  peaked at 7.5 GB of memory and took 233 seconds, which does not fit in a container of 8 GB.
  With 16 it peaks at 0.9 GB and takes 101 seconds. The vectors differ by at most 0.0004 per
  value (cosine 0.9999998 at the lowest), and the ten best dense results of 63 of the 64 dev
  and test questions are the same lists. The service is therefore not bit for bit the system of
  ADR 0012, and the results describe the default.
- The language model is the Ollama of the host (`host.docker.internal`) or an online provider.
  Compose has no Ollama container.

## Alternatives considered

| Option | Pros | Cons |
| --- | --- | --- |
| OpenTelemetry and Jaeger | Open standard, one small container, no database to run | Fewer features for model calls than a tool built for them |
| Langfuse, self-hosted | Built for model calls, shows prompts and costs | Needs Postgres, ClickHouse and Redis next to it, stores prompts, which would hold the questions |
| Only structured logs | Nothing more to run | No view of where the time went |
| Ollama in Compose | Everything starts in one command | No graphics chip on a Mac, several times slower |
| Models inside the image | Starts offline | An image of more than a gigabyte that is rebuilt for every code change |

## Consequences

- On Docker Desktop for Mac every request reaches the container from the same gateway
  address, so the limit per client becomes one limit for everyone there. Behind a proxy it
  would be the same until forwarded headers are trusted (ADR 0013).
- The first start needs a network to download the models. Later starts use the volume.
- The trace shows the time of each model call and the provider that answered, which is what a
  limit of a provider leaves behind: an event, and a later provider in the chain.
