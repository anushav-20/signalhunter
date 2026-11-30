# Changelog

## 0.1.0

- Initial release: event intake; de-duplication; scoring; history; ai interpretation, and more. See the README for the full feature list.

## 0.2.0

- Added screenshots of the running API.
- Added optional API-key authentication (`API_KEY`, `X-API-Key` header).

## 0.3.0

- Added dead-letter queue with replay and discard, a Celery async mode, signed webhooks and a Kafka consumer adapter.
- Added tests for retries, the dead-letter queue, Slack, the Claude path and PostgreSQL (CI job).
