"""Database fixtures. Each test gets its own throwaway schema, so tests never touch real data."""

import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

import app.models  # noqa: F401  (registers all tables)
from app.db import engine
from app.models.base import Base


def database_reachable() -> bool:
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except SQLAlchemyError:
        return False


@pytest.fixture
def db():
    if not database_reachable():
        pytest.skip("database not reachable")
    schema = f"t_{uuid.uuid4().hex[:10]}"
    conn = engine.connect()
    try:
        conn.execute(text(f'CREATE SCHEMA "{schema}"'))
        conn.execute(text(f'SET search_path TO "{schema}"'))
        Base.metadata.create_all(conn)
        conn.commit()
        session = Session(bind=conn, expire_on_commit=False)
        try:
            yield session
        finally:
            session.close()
            conn.rollback()
            conn.execute(text("RESET search_path"))
            conn.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
            conn.commit()
    finally:
        conn.close()
