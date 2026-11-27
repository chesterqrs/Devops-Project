"""Database configuration shared by the API and Alembic."""

import os

from sqlalchemy import URL, Boolean, Identity, Integer, Text, create_engine, false
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class Task(Base):
    __tablename__ = "tasks"

    id: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    title: Mapped[str] = mapped_column(Text)
    completed: Mapped[bool] = mapped_column(Boolean, server_default=false())


def database_url() -> str | URL:
    if url := os.getenv("DATABASE_URL"):
        return url
    return URL.create(
        "postgresql+psycopg",
        username=os.getenv("POSTGRES_USER", "taskflow"),
        password=os.environ["POSTGRES_PASSWORD"],
        host=os.getenv("POSTGRES_HOST", "localhost"),
        port=int(os.getenv("POSTGRES_PORT", "5432")),
        database=os.getenv("POSTGRES_DB", "taskflow"),
        query={"sslmode": os.getenv("POSTGRES_SSLMODE", "prefer")},
    )


def make_engine(**kwargs):
    return create_engine(
        database_url(),
        pool_pre_ping=True,
        connect_args={"connect_timeout": 3},
        **kwargs,
    )
