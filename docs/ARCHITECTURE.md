# Architecture

## Overview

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

## Layers

- `app/main.py`: FastAPI routes and Prometheus metrics
- `app/events.py`: Event schema, normalisation and idempotent storage
- `app/scoring.py`: Decay, saturation and combo scoring
- `app/alerts.py`: Interpretation, Slack, alert suppression, daily report
- `app/analytics.py`: Signal frequency, lift and scoring performance
- `app/pipeline.py`: validate → store → rescore → alert
- `app/tasks.py`: Celery task with retry and backoff
- `app/models.py`: Accounts, events, score history, alerts, outcomes
- `tests`: Pytest suite

## Cross-cutting choices

- **Offline-first AI:** every Claude call has a deterministic fallback, so tests and demos need no network.
- **Thin API layer:** routes validate input and call plain functions that take a SQLAlchemy `Session`; the logic is testable without HTTP.
- **Dependency overrides in tests:** the database session (and external clients) are swapped through FastAPI dependencies.
- **Observability:** Prometheus counters at `/metrics`; state changes are stored as rows (history, audit or step tables) rather than only logged.
