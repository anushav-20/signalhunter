"""Runs only when TEST_POSTGRES_URL points at a PostgreSQL server (CI starts one)."""
import os

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

URL = os.getenv("TEST_POSTGRES_URL")
pytestmark = pytest.mark.skipif(not URL, reason="TEST_POSTGRES_URL not set")


@pytest.fixture()
def pg():
    from app.db import Base, init_db
    eng = create_engine(URL)
    Base.metadata.drop_all(eng)
    init_db(eng)
    s = sessionmaker(bind=eng, expire_on_commit=False)()
    yield s
    s.close()
    Base.metadata.drop_all(eng)


def test_pipeline_on_postgres(pg):
    from app import pipeline
    from app.models import Alert, DeadLetter, Event, ScoreHistory
    ev = {"domain": "acme.com", "company_name": "Acme", "kind": "funding", "payload": {"amount_usd": 20_000_000}}
    assert pipeline.process_with_dlq(pg, ev)["status"] == "processed"
    assert pipeline.process_with_dlq(pg, ev)["status"] == "duplicate"  # unique dedupe key enforced
    pipeline.process_with_dlq(pg, {"domain": "acme.com", "kind": "hiring", "payload": {"roles": 15}})
    pipeline.process_with_dlq(pg, {"domain": "acme.com", "kind": "tech_posting", "payload": {"t": "x"}})
    assert pg.query(Event).count() == 3 and pg.query(ScoreHistory).count() == 3 and pg.query(Alert).count() >= 1
    assert pipeline.process_with_dlq(pg, {"domain": "bad", "kind": "x"})["status"] == "dead_lettered"
    assert pg.query(DeadLetter).one().payload["kind"] == "x"  # JSON round-trips on Postgres
