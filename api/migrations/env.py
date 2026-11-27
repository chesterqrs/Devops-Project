from alembic import context
from sqlalchemy import pool, text

from service.database import Base, make_engine

# Session-scoped lock serializes migrations across simultaneous rollouts.
LOCK_ID = 642340575284


def run_migrations():
    if context.is_offline_mode():
        context.configure(dialect_name="postgresql", target_metadata=Base.metadata)
        with context.begin_transaction():
            context.run_migrations()
        return

    engine = make_engine(poolclass=pool.NullPool)
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT pg_advisory_lock(:id)"), {"id": LOCK_ID})
            connection.commit()
            context.configure(connection=connection, target_metadata=Base.metadata)
            with context.begin_transaction():
                context.run_migrations()
    finally:
        engine.dispose()


run_migrations()
