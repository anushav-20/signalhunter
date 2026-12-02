# SignalHunter — Real-Time Buying Intent Detection Engine

[![CI](https://github.com/anushav-20/signalhunter/actions/workflows/ci.yml/badge.svg)](https://github.com/anushav-20/signalhunter/actions/workflows/ci.yml)
![Tests](https://img.shields.io/badge/tests-18%20total-brightgreen)
![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.11x-009688?logo=fastapi&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16-4169E1?logo=postgresql&logoColor=white)
![Claude](https://img.shields.io/badge/Claude-API-D97757)

**🔗 Live demo:** none. This is a backend service. Clone it and run `pytest -q`, or start the API and open `/docs` for the interactive Swagger UI.

SignalHunter watches business signals and tells sales reps when a company looks ready to buy. It has four parts:

1. **Event intake:** signed webhooks (and an optional Kafka consumer) for funding, hiring, expansion, tech job postings, web visits, product usage and CRM activity.
2. **Signal processing:** validation, de-duplication, retries with a dead-letter queue and a full event history.
3. **Scoring and interpretation:** time-decayed weighted scores, weak signals combined into strong ones, and Claude explanations.
4. **Alerts and analytics:** one Slack alert per real change, a daily report and conversion analysis per signal.

> **Stack:** Python 3.12 · FastAPI · Pydantic · SQLAlchemy 2 · PostgreSQL · Celery + Redis · Kafka consumer adapter (kafka-python) · Claude API · Slack webhooks · Prometheus + Grafana · Docker · Pytest · GitHub Actions

**Two ways to run it:**

| Mode | What runs | Use it for |
| --- | --- | --- |
| **Inline mode** (default) | Events are processed inside the request | Reviewers and tests: no broker needed |
| **Worker mode** (`ASYNC_MODE=celery`) | The API returns `202 queued`; a Celery worker processes the event with retries and a dead-letter table | The real architecture under load |

---

## Contents

- [Why I built this](#why-i-built-this)
- [Screenshots](#screenshots)
- [Features](#features)
- [How it works (diagrams)](#how-it-works)
- [Quick start](#quick-start)
- [API reference](#api-reference)
- [Scripts](#scripts)
- [Project structure](#project-structure)
- [Testing](#testing)
- [Verification status](#verification-status)
- [Security](#security)
- [Configuration](#configuration)
- [Deployment](#deployment)
- [Future improvements](#future-improvements)
- [Further documentation](#further-documentation)

## Why I built this

I built SignalHunter around one sentence: _“build signal detection, lead scoring and routing, and alerts that tell the right rep which account to call today and why.”_ A single funding round is weak evidence. Funding plus hiring plus a visit to your pricing page is strong evidence, and the engine is built to tell the difference.

- **Event-driven design:** every input is an event, and every score can be rebuilt from stored events.
- **Idempotent intake:** the same event sent twice is stored once.
- **Honest scoring:** old signals decay, repeated weak signals saturate, and meaningful combinations get a bonus.
- **No alert fatigue:** an alert fingerprint of account, score band and signal set stops repeat notifications.
- **Measurable:** recorded outcomes let you see which signals actually lead to deals.

## Screenshots

These are real screenshots of the running API: Swagger UI (`/docs`) calling the endpoints against seeded demo data (Claude is not configured, so AI fields come from the built-in fallbacks).

| API overview (Swagger UI) | Event intake and rescoring |
| --- | --- |
| ![API overview (Swagger UI)](docs/screenshots/api-overview.webp) | ![Event intake and rescoring](docs/screenshots/event-intake.webp) |

| Account history: events and score changes | Alerts with signal explanations |
| --- | --- |
| ![Account history: events and score changes](docs/screenshots/account-history.webp) | ![Alerts with signal explanations](docs/screenshots/alerts.webp) |

| Daily opportunity report | Signal analytics and scoring performance |
| --- | --- |
| ![Daily opportunity report](docs/screenshots/daily-report.webp) | ![Signal analytics and scoring performance](docs/screenshots/analytics.webp) |

| Prometheus metrics | |
| --- | --- |
| ![Prometheus metrics](docs/screenshots/metrics.webp) | |

## Features

| Area | What it does |
| --- | --- |
| **Event intake** | `POST /webhooks/events` and `/webhooks/events/batch` with typed validation (7 event kinds) and optional HMAC signature verification |
| **De-duplication** | Content hash per event; web visits dedupe per visitor per hour |
| **Asynchronous processing** | `ASYNC_MODE=celery` makes the API return `202 queued` and a Celery worker (`acks_late`) process the event; `inline` (default) processes in the request |
| **Retries and dead-letter queue** | Failed processing is retried with exponential backoff, then stored in `dead_letters`. Malformed payloads go straight there. `/dead-letters` lists them; `/replay` and `/discard` resolve them |
| **Scoring** | Per-kind weights, exponential time decay (half-life per kind), cap per kind, combo bonuses |
| **History** | Every rescore is stored; `/accounts/{domain}/history` shows events and score changes |
| **AI interpretation** | Claude explains what happened, why it matters and the next action; template fallback offline |
| **Alerts** | Slack webhook, alert threshold, fingerprint suppression, `/alerts`; Slack outages never lose or crash an alert |
| **Kafka source** | `app/kafka_consumer.py` feeds the same pipeline (and dead-letter table) from a topic |
| **Reports and analytics** | `/reports/daily`, signal frequency, conversion rate and lift per signal, precision and recall of the score threshold |

## How it works

This section explains the system with diagrams. GitHub renders them automatically.

### 1. The big picture

```mermaid
flowchart LR
    W([Webhooks<br/>HMAC-signed]) --> V
    K([Kafka topic]) --> V
    V[Validate<br/>Pydantic] -->|malformed| DLQ[(Dead-letter table)]
    V --> M{ASYNC_MODE}
    M -- inline --> P
    M -- celery --> Q[[Celery + Redis]] --> P
    P[Process with retries<br/>backoff] -->|exhausted| DLQ
    P --> D{Duplicate?}
    D -- yes --> X([Ignore])
    D -- no --> E[(Event store)]
    E --> S[Rescore<br/>decay + combos]
    S --> H[(Score history)]
    S --> T{Threshold and<br/>not alerted?}
    T -- yes --> C[Claude explanation] --> SL[Slack alert]
    DLQ -. replay .-> P
```

Every event goes through the same path: validate, de-duplicate, store, rescore. An alert only fires when the score crosses the threshold and that exact situation has not been announced before.

### 2. How weak signals become a strong one

```mermaid
flowchart TB
    A[Funding $20M<br/>+30 x decay] --> SUM((Sum))
    B[Hiring 15 roles<br/>+18 x decay] --> SUM
    C[Pricing page visit<br/>+6, saturates] --> SUM
    SUM --> BONUS[Combo bonus<br/>funding + hiring: +12<br/>hiring + web visit: +8]
    BONUS --> CAP[Cap at 100]
    CAP --> SCORE[[Account score]]
```

## Quick start

Requires Python 3.12 or newer. No API keys are needed for the offline mode.

```bash
pip install -r requirements-dev.txt
pytest -q
uvicorn app.main:app --reload
curl -XPOST localhost:8000/webhooks/events -H 'content-type: application/json' \
  -d '{"domain":"acme.com","kind":"funding","payload":{"amount_usd":20000000}}'
curl localhost:8000/reports/daily
```

Interactive API docs are served at `http://localhost:8000/docs`. To require a key, start with `API_KEY=mysecret` and send `-H 'X-API-Key: mysecret'`.

## API reference

Interactive docs: `/docs` (Swagger UI) and `/openapi.json`. Send `X-API-Key` when `API_KEY` is set.

| Method | Endpoint | Purpose |
| --- | --- | --- |
| GET | `/health`, `/metrics` | Liveness and Prometheus metrics (public) |
| POST | `/webhooks/events` | Ingest one event (`202` in celery mode) |
| POST | `/webhooks/events/batch` | Ingest a list of events |
| GET | `/accounts` | Accounts ranked by score |
| GET | `/accounts/{domain}/history` | Events and score history |
| GET | `/alerts` | Alerts created |
| GET | `/reports/daily` | Daily opportunity report |
| POST | `/outcomes` | Record whether an account converted |
| GET | `/analytics` | Signal frequency, conversion lift, scoring precision and recall |
| GET | `/dead-letters` | Failed events (`?status=pending|replayed|discarded`) |
| POST | `/dead-letters/{id}/replay` | Re-process a dead-lettered event |
| POST | `/dead-letters/{id}/discard` | Mark a dead letter as discarded |

```bash
curl -XPOST localhost:8000/webhooks/events -H 'content-type: application/json' \
  -d '{"domain":"acme.com","kind":"funding","payload":{"amount_usd":20000000}}'
curl localhost:8000/reports/daily
curl localhost:8000/dead-letters
curl -XPOST localhost:8000/dead-letters/1/replay

# signed webhook (WEBHOOK_SECRET=topsecret)
BODY='{"domain":"acme.com","kind":"hiring","payload":{"roles":15}}'
SIG="sha256=$(printf '%s' "$BODY" | openssl dgst -sha256 -hmac topsecret | sed 's/^.* //')"
curl -XPOST localhost:8000/webhooks/events -H "X-Signature: $SIG" -H 'content-type: application/json' -d "$BODY"
```

## Scripts

| Command | Description |
| --- | --- |
| `pytest -q` | Run all tests (Postgres test skips unless `TEST_POSTGRES_URL` is set) |
| `uvicorn app.main:app --reload` | Start the API |
| `ASYNC_MODE=celery uvicorn app.main:app` | Queue events instead of processing inline |
| `celery -A app.tasks.celery worker` | Start the async worker |
| `python -m app.kafka_consumer` | Consume events from Kafka (`pip install -r requirements-kafka.txt`) |
| `docker compose up --build` | API, worker, Postgres, Redis, Prometheus, Grafana |

## Project structure

```text
app/main.py            # FastAPI routes, dead-letter endpoints, Prometheus metrics
app/events.py          # Event schema, normalisation and idempotent storage
app/scoring.py         # Decay, saturation and combo scoring
app/alerts.py          # Interpretation, Slack, alert suppression, daily report
app/analytics.py       # Signal frequency, lift and scoring performance
app/pipeline.py        # validate → store → rescore → alert, retries and dead-letter handling, replay
app/tasks.py           # Celery task (`acks_late`)
app/kafka_consumer.py  # Kafka source adapter
app/security.py        # API key and webhook signatures
app/models.py          # Accounts, events, score history, alerts, outcomes, dead letters
tests                  # Pytest suite (Postgres test in `tests/test_postgres.py`)
```

## Architecture

- `app/main.py`: FastAPI routes, dead-letter endpoints, Prometheus metrics
- `app/events.py`: Event schema, normalisation and idempotent storage
- `app/scoring.py`: Decay, saturation and combo scoring
- `app/alerts.py`: Interpretation, Slack, alert suppression, daily report
- `app/analytics.py`: Signal frequency, lift and scoring performance
- `app/pipeline.py`: validate → store → rescore → alert, retries and dead-letter handling, replay
- `app/tasks.py`: Celery task (`acks_late`)
- `app/kafka_consumer.py`: Kafka source adapter
- `app/security.py`: API key and webhook signatures
- `app/models.py`: Accounts, events, score history, alerts, outcomes, dead letters
- `tests`: Pytest suite (Postgres test in `tests/test_postgres.py`)

More detail, including the reasoning behind the main choices, is in [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) and [`docs/DECISIONS.md`](docs/DECISIONS.md).

## Testing

**18 automated tests**: 17 run in the main CI job, 1 needs PostgreSQL, each in its own CI job.

| Layer | What is checked |
| --- | --- |
| **Validation** | Domain cleaning, bad domain and bad event kind rejected |
| **Scoring** | Time decay, weak-signal combination, saturation of repeated signals |
| **Pipeline** | Duplicate events, alert suppression, same-hour web visit duplicates |
| **Retries** | Fails twice then succeeds on the third attempt, with no dead letter |
| **Dead-letter queue** | Exhausted retries store the payload and error, nothing half-written, replay fails then succeeds once, no double replay, malformed payloads are not retried, API replay and discard |
| **Async** | Celery mode returns 202 and does not process inline; the worker task processes the queued payload |
| **Signed webhooks** | Missing and wrong signatures rejected; signed webhook needs no API key; other routes still do |
| **Kafka adapter** | Fake consumer: valid messages processed, undecodable message dead-lettered |
| **Slack and Claude** (mock transport, fake client) | Alert posted to the webhook URL; a Slack outage is recorded as `sent=0`; Claude text is used for the alert |
| **History and analytics** | Score and event history, 404s, conversion by signal, daily report |
| **Authentication** | Off by default; 401 for a missing or wrong key; public paths stay public |
| **PostgreSQL** (CI job) | Full pipeline, unique dedupe key, JSON round trip on a real PostgreSQL |

```bash
pytest -q
```

Tests run offline against in-memory SQLite. Claude is replaced by a fake client and HubSpot, Slack and Gmail by mock HTTP transports; nothing in the suite calls a real external service.

## Verification status

What has been proven, and how. Anything marked "never run" works against fakes only.

| Area | Status |
| --- | --- |
| Scoring, dedupe, retries, dead-letter queue, signing | Tests pass locally and in CI |
| Celery worker | The task and the 202 path are tested without a broker; a real Redis broker has not been run in tests |
| Kafka | The consumer logic is tested with a fake consumer; it has never been run against a real broker |
| PostgreSQL | Tested in the CI `postgres` job; the schema also compiles against the PostgreSQL dialect locally |
| Slack and Claude | Tested with a mock HTTP call and a fake client; never called for real |

## Security

- Secrets come from environment variables; none are committed.
- **API key authentication:** set `API_KEY` and every route except `/health`, `/metrics` and the docs requires an `X-API-Key` header (constant-time comparison). Off by default. Use **Authorize** in Swagger UI.
- **Webhook signatures:** when `WEBHOOK_SECRET` is set, `/webhooks/*` requires `X-Signature: sha256=<HMAC-SHA256 of the raw body>` and then does not need the API key.
- All input is validated by Pydantic; unknown event kinds and malformed domains are rejected.
- **Not included yet:** a separate secret per event source and rate limiting.

## Configuration

All configuration is read from environment variables in `app/config.py`. Copy `.env.example` to `.env` to start.

| Variable | Default | Purpose |
| --- | --- | --- |
| `DATABASE_URL` | `sqlite:///./signalhunter.db` | Database connection |
| `API_KEY` | _(empty)_ | Empty = no authentication |
| `WEBHOOK_SECRET` | _(empty)_ | Enables HMAC signature checks on webhooks |
| `ASYNC_MODE` | `inline` | `inline` or `celery` |
| `MAX_ATTEMPTS` | `3` | Processing attempts before dead-lettering |
| `ANTHROPIC_API_KEY` | _(empty)_ | Empty = template explanations |
| `SLACK_WEBHOOK_URL` | _(empty)_ | Empty = alerts are stored but not posted |
| `KAFKA_BOOTSTRAP`, `KAFKA_TOPIC` | `localhost:9092`, `signals` | Kafka consumer |
| `REDIS_URL` | `redis://localhost:6379/0` | Celery broker |

## Deployment

- **Docker:** `docker build -t signalhunter .` builds the API image; `docker compose up --build` starts the full stack.
- **AWS:** the same image runs on ECS Fargate or App Runner. Use RDS PostgreSQL for `DATABASE_URL` and ElastiCache Redis for `REDIS_URL`, and run the worker as a second service from the same image.
- **Monitoring:** Prometheus scrapes `/metrics` (see `monitoring/prometheus.yml`); add it as a Grafana data source.
- **CI:** `.github/workflows/ci.yml` runs the tests and builds the Docker image.

## Extending the project

- **New signal type:** extend the event schema and normalisation in `app/events.py`, then give it weight in `app/scoring.py`.
- **New alert channel:** add it beside the Slack integration in `app/alerts.py`.
- **New event source:** write an adapter like `app/kafka_consumer.py` that feeds `app/pipeline.py`.

## Future improvements

1. **A separate webhook secret per source** and rate limiting.
2. **Per-rep routing** using account ownership from the CRM.
3. **Learned weights** fitted from recorded outcomes instead of hand-set ones.
4. **Scheduled daily digest** to Slack with Celery beat.
5. **Alembic migrations** and table partitioning for events.
6. **Run the Kafka consumer** against a real broker in CI.

## Further documentation

- [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md): layers, data flow and the main design choices
- [`docs/DECISIONS.md`](docs/DECISIONS.md): architecture decision records
- [`CONTRIBUTING.md`](CONTRIBUTING.md): workflow and pull request checklist
- [`CHANGELOG.md`](CHANGELOG.md)
