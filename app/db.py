import os

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

DATABASE_URL = os.environ.get(
    "DATABASE_URL", "postgresql://businessmatch:businessmatch@localhost:5432/businessmatch"
)

engine = create_engine(DATABASE_URL, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False)


class Base(DeclarativeBase):
    pass


def get_db() -> Session:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


# Columns added to tables after they first shipped. create_all() creates
# missing tables but never adds columns to existing ones, so databases created
# earlier (local Compose, Neon) get these via ALTER TABLE. (table, column, DDL)
ADDED_COLUMNS = [
    ("companies", "services", "JSON NOT NULL DEFAULT '[]'"),
]


def ensure_schema(bind: Engine) -> None:
    """Create the pgvector extension (Postgres only) and every table, and add
    any column from ADDED_COLUMNS an older database lacks. Shared by the app
    startup and the pipeline CLIs so they agree on schema."""
    if bind.dialect.name == "postgresql":
        with bind.begin() as conn:
            conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
    Base.metadata.create_all(bind=bind)

    inspector = inspect(bind)
    with bind.begin() as conn:
        for table, column, ddl in ADDED_COLUMNS:
            existing = {c["name"] for c in inspector.get_columns(table)}
            if column not in existing:
                conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}"))
