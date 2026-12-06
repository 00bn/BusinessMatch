from sqlalchemy import create_engine, inspect, text
from sqlalchemy.pool import StaticPool

from app import models  # noqa: F401  (registers tables on Base.metadata)
from app.db import ensure_schema


def test_ensure_schema_adds_services_to_a_companies_table_created_before_it_existed():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    with engine.begin() as conn:
        # The companies table as it was before the services column shipped.
        conn.execute(text(
            "CREATE TABLE companies (id CHAR(32) PRIMARY KEY, name VARCHAR NOT NULL, "
            "description TEXT NOT NULL, created_at DATETIME)"
        ))
        conn.execute(text("INSERT INTO companies (id, name, description) VALUES ('a1', 'Old Co', 'desc')"))

    ensure_schema(engine)
    ensure_schema(engine)  # running it again is a no-op

    assert "services" in {c["name"] for c in inspect(engine).get_columns("companies")}
    with engine.connect() as conn:
        assert conn.execute(text("SELECT services FROM companies")).scalar() == "[]"
