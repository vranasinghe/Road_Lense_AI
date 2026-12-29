"""Run with: uv run alembic upgrade head. The address comes from ROADLENS_DATABASE_URL."""

from alembic import context

from app.core.config import get_settings
from app.models.tables import Base
from app.repositories.database import make_engine


def run(connection) -> None:  # type: ignore[no-untyped-def]
    context.configure(connection=connection, target_metadata=Base.metadata, compare_type=True)
    with context.begin_transaction():
        context.run_migrations()


if (given := context.config.attributes.get("connection")) is not None:  # from tests
    run(given)
else:
    url = get_settings().database_url
    if url is None:
        raise SystemExit("Set ROADLENS_DATABASE_URL first")
    engine = make_engine(url.get_secret_value())
    with engine.connect() as connection:
        run(connection)
    engine.dispose()
