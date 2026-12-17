"""Use the application's connection at startup and DATABASE_URL for the CLI."""

import os
from pathlib import Path

from alembic import context
from dotenv import load_dotenv

from app.database import build_engine
from app.models import Base


def migrate(connection):
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()


connection = context.config.attributes.get("connection")
if connection is not None:
    migrate(connection)
else:
    load_dotenv(Path(__file__).resolve().parents[1] / ".env", interpolate=False)
    engine = build_engine(os.environ["DATABASE_URL"])
    try:
        with engine.begin() as connection:
            migrate(connection)
    finally:
        engine.dispose()
