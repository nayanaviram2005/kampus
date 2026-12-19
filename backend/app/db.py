from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.config import settings

# pool_pre_ping drops dead connections after a database restart.
# The pool must be larger than the number of requests allowed to run at once (see
# ConcurrencyLimit in main.py), or requests holding a connection can wait for a thread that is
# itself waiting for a connection. 2 workers x 40 stays under PostgreSQL's default of 100.
engine = create_engine(
    settings.database_url,
    pool_pre_ping=True,
    pool_size=20,
    max_overflow=20,
    pool_timeout=10,
)
SessionLocal = sessionmaker(bind=engine, autoflush=False)
