import os


class Settings:
    database_url: str = os.getenv("DATABASE_URL", "sqlite:///./signalhunter.db")
    api_key: str | None = os.getenv("API_KEY") or None  # set to require X-API-Key
    anthropic_api_key: str | None = os.getenv("ANTHROPIC_API_KEY")
    claude_model: str = os.getenv("CLAUDE_MODEL", "claude-sonnet-5-5")
    hubspot_token: str | None = os.getenv("HUBSPOT_TOKEN")
    hubspot_webhook_secret: str = os.getenv("HUBSPOT_WEBHOOK_SECRET", "")
    slack_webhook_url: str | None = os.getenv("SLACK_WEBHOOK_URL")
    webhook_secret: str | None = os.getenv("WEBHOOK_SECRET") or None  # HMAC-SHA256 of the raw body, header X-Signature
    async_mode: str = os.getenv("ASYNC_MODE", "inline")  # inline | celery
    max_attempts: int = int(os.getenv("MAX_ATTEMPTS", "3"))
    kafka_bootstrap: str = os.getenv("KAFKA_BOOTSTRAP", "localhost:9092")
    kafka_topic: str = os.getenv("KAFKA_TOPIC", "signals")
    redis_url: str = os.getenv("REDIS_URL", "redis://localhost:6379/0")


settings = Settings()
