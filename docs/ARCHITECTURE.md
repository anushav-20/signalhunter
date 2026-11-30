# Architecture

## Overview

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

## Layers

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

## Cross-cutting choices

- **Offline-first AI:** every Claude call has a deterministic fallback, so tests and demos need no network.
- **Thin API layer:** routes validate input and call plain functions that take a SQLAlchemy `Session`; the logic is testable without HTTP.
- **Injected clients:** the database session, Claude client and HTTP clients can be swapped in tests (FastAPI dependency overrides, `_client()` hooks, `httpx.MockTransport`).
- **Observability:** Prometheus counters at `/metrics`; state changes are stored as rows (history, audit, steps, lineage or dead letters) rather than only logged.
- **CI:** the main job runs the offline suite; a `postgres` job runs the PostgreSQL tests.
