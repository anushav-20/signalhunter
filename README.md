# SignalHunter — Real-Time Buying Intent Detection Engine

[![CI](https://github.com/anushav-20/signalhunter/actions/workflows/ci.yml/badge.svg)](https://github.com/anushav-20/signalhunter/actions/workflows/ci.yml)
![Tests](https://img.shields.io/badge/tests-8%20passing-brightgreen)
![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.11x-009688?logo=fastapi&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16-4169E1?logo=postgresql&logoColor=white)
![Claude](https://img.shields.io/badge/Claude-API-D97757)

**🔗 Live demo:** none. This is a backend service. Clone it and run `pytest -q`, or start the API and open `/docs` for the interactive Swagger UI.

SignalHunter watches business signals and tells sales reps when a company looks ready to buy. It has four parts:

1. **Event intake:** webhooks for funding, hiring, expansion, tech job postings, web visits, product usage and CRM activity.
2. **Signal processing:** validation, de-duplication and a full event history.
3. **Scoring and interpretation:** time-decayed weighted scores, weak signals combined into strong ones, and Claude explanations.
4. **Alerts and analytics:** one Slack alert per real change, a daily report and conversion analysis per signal.

> **Stack:** Python 3.12 · FastAPI · Pydantic · SQLAlchemy 2 · PostgreSQL · Celery + Redis · Claude API · Slack webhooks · Kafka (optional source) · Prometheus + Grafana · Docker · Pytest · GitHub Actions

**Two ways to run it:**

| Mode | What runs | Use it for |
| --- | --- | --- |
| **Inline mode** (default) | Events are processed inside the request | Reviewers and tests: no broker needed |
| **Worker mode** | Events go through Celery (`process_event_task`) with retry and backoff | The real architecture under load |

---

## Contents

- [Why I built this](#why-i-built-this)
- [Screenshots](#screenshots)
- [Features](#features)
- [How it works (diagrams)](#how-it-works)
- [Quick start](#quick-start)
- [Scripts](#scripts)
- [Project structure](#project-structure)
- [Testing](#testing)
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
| **Event intake** | `POST /webhooks/events` and `/webhooks/events/batch` with typed validation (7 event kinds) |
| **De-duplication** | Content hash per event; web visits dedupe per visitor per hour |
| **Scoring** | Per-kind weights, exponential time decay (half-life per kind), cap per kind, combo bonuses |
| **History** | Every rescore is stored; `/accounts/{domain}/history` shows events and score changes |
| **AI interpretation** | Claude explains what happened, why it matters and the next action; template fallback offline |
| **Alerts** | Slack webhook, alert threshold, fingerprint suppression, `/alerts` |
| **Reports** | `/reports/daily` ranks accounts by current score |
| **Analytics** | Signal frequency, conversion rate and lift per signal, precision/recall of the score threshold |

## How it works

This section explains the system with diagrams. GitHub renders them automatically.

### 1. The big picture

```mermaid
flowchart LR
    W([Webhooks<br/>funding · hiring · visits · CRM]) --> V[Validate<br/>Pydantic]
    V --> D{Duplicate?}
    D -- yes --> X([Ignore])
    D -- no --> E[(Event store)]
    E --> S[Rescore account<br/>decay + combos]
    S --> H[(Score history)]
    S --> T{Above<br/>threshold?}
    T -- no --> Z([Wait])
    T -- yes --> F{Already<br/>alerted?}
    F -- yes --> Z
    F -- no --> C[Claude<br/>interpretation]
    C --> SL[Slack alert]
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

## Scripts

| Command | Description |
| --- | --- |
| `pytest -q` | Run all tests |
| `uvicorn app.main:app --reload` | Start the API |
| `celery -A app.tasks.celery worker` | Start the async worker |
| `docker compose up --build` | API, worker, Postgres, Redis, Prometheus, Grafana |

## Project structure

```text
app/main.py       # FastAPI routes and Prometheus metrics
app/events.py     # Event schema, normalisation and idempotent storage
app/scoring.py    # Decay, saturation and combo scoring
app/alerts.py     # Interpretation, Slack, alert suppression, daily report
app/analytics.py  # Signal frequency, lift and scoring performance
app/pipeline.py   # validate → store → rescore → alert
app/tasks.py      # Celery task with retry and backoff
app/models.py     # Accounts, events, score history, alerts, outcomes
tests             # Pytest suite
```

## Testing

**8 automated tests** run in CI on every push and pull request.

| Layer | Examples |
| --- | --- |
| **Validation** | Domain cleaning, bad domain and bad event kind rejected |
| **Scoring** | Time decay, weak-signal combination, saturation of repeated signals |
| **Pipeline** | Duplicate events, alert suppression, same-hour web visit duplicates |
| **History and analytics** | Score and event history, 404 for unknown accounts, conversion by signal, daily report |
| **Authentication** | Off by default; 401 for a missing or wrong key; `/health`, `/metrics` and docs stay public |

```bash
pytest -q
```

Tests run fully offline against in-memory SQLite. External services (Claude, HubSpot, Slack) are replaced by fakes or by the built-in fallbacks.

## Security

- Secrets come from environment variables; none are committed.
- All input is validated by Pydantic; unknown event kinds and malformed domains are rejected.
- Slack failures are swallowed and recorded (`sent=0`) so they never lose an alert.
- **API key authentication:** set `API_KEY` and every route except `/health`, `/metrics` and the docs requires an `X-API-Key` header (constant-time comparison). It is off by default for local development. In Swagger UI use the **Authorize** button.
- **Not included yet:** per-source webhook signatures and rate limiting.

## Configuration

All configuration is read from environment variables in `app/config.py`. Copy `.env.example` to `.env` to start.

| Variable | Default | Purpose |
| --- | --- | --- |
| `DATABASE_URL` | `sqlite:///./signalhunter.db` | Database connection |
| `API_KEY` | _(empty)_ | Empty = no authentication; set to require the `X-API-Key` header |
| `ANTHROPIC_API_KEY` | _(empty)_ | Empty = template explanations |
| `SLACK_WEBHOOK_URL` | _(empty)_ | Empty = alerts are stored but not posted |
| `REDIS_URL` | `redis://localhost:6379/0` | Celery broker |

## Deployment

- **Docker:** `docker build -t signalhunter .` builds the API image; `docker compose up --build` starts the full stack.
- **AWS:** the same image runs on ECS Fargate or App Runner. Use RDS PostgreSQL for `DATABASE_URL` and ElastiCache Redis for `REDIS_URL`, and run the worker as a second service from the same image.
- **Monitoring:** Prometheus scrapes `/metrics` (see `monitoring/prometheus.yml`); add it as a Grafana data source.
- **CI:** `.github/workflows/ci.yml` runs the tests and builds the Docker image.

## Future improvements

1. **Webhook signatures** and a separate API key per event source.
2. **Kafka consumer** that calls `process_event` for high-volume streams.
3. **Per-rep routing** using account ownership from the CRM.
4. **Learned weights** fitted from recorded outcomes instead of hand-set ones.
5. **Scheduled daily digest** to Slack with Celery beat.
6. **Alembic migrations** and table partitioning for events.

## Further documentation

- [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md): layers, data flow and the main design choices
- [`docs/DECISIONS.md`](docs/DECISIONS.md): architecture decision records
- [`CONTRIBUTING.md`](CONTRIBUTING.md): workflow and pull request checklist
- [`CHANGELOG.md`](CHANGELOG.md)
