# Architecture decision records

## ADR 1: Claude with deterministic fallbacks

**Decision:** call Claude only when `ANTHROPIC_API_KEY` is set; otherwise use rule-based logic.
**Why:** tests are fast and repeatable, reviewers can run the project with no keys, and an API outage degrades quality instead of breaking the system.
**Trade-off:** two code paths per AI feature; the fallback is simpler than the model.

## ADR 2: SQLite by default, PostgreSQL in Docker

**Decision:** SQLAlchemy 2 with `DATABASE_URL`; SQLite locally and in tests, PostgreSQL in Compose and production.
**Why:** zero-setup development and tests.
**Trade-off:** schema is created with `create_all`; a production system should use Alembic migrations.

## ADR 3: Business logic in plain functions

**Decision:** FastAPI routes stay thin; logic takes a `Session` and returns plain data.
**Why:** it can be unit-tested directly and reused from Celery tasks, flows and scripts.

## ADR 4: Dead-letter table instead of dropping or blocking

**Decision:** events that fail after `MAX_ATTEMPTS` (or are malformed) are stored in `dead_letters` with payload, error and attempts; they can be replayed or discarded.
**Why:** a transient outage must not lose events, and one poison message must not block the stream.
**Trade-off:** someone has to look at the queue; replay is manual.

## ADR 5: One processing function for every source

**Decision:** the API, the Celery task and the Kafka consumer all call `process_with_dlq`.
**Why:** retries, de-duplication and dead-lettering behave identically however an event arrives.

## ADR 6: Signed webhooks bypass the API key

**Decision:** when `WEBHOOK_SECRET` is set, `/webhooks/*` is authenticated by an HMAC of the raw body instead of `X-API-Key`.
**Why:** external senders cannot be given our API key, but they can sign payloads.
