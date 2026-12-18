"""Engine and session factory (SQLAlchemy 2.0)."""
from contextlib import contextmanager
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from . import config

engine = create_engine(config.DATABASE_URL, pool_size=5, max_overflow=5, pool_pre_ping=True, future=True)


@event.listens_for(engine, "connect")
def _search_path(dbapi_conn, _):
    # objects are created in the careshield schema; "extensions" holds Supabase extensions
    with dbapi_conn.cursor() as cur:
        cur.execute("SET search_path TO careshield, public, extensions")


SessionLocal = sessionmaker(bind=engine, expire_on_commit=False, future=True)


@contextmanager
def session_scope():
    """One unit of work = one database transaction (commit on success, rollback on error)."""
    session = SessionLocal()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
