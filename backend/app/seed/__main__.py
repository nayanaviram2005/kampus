"""Usage: python -m app.seed [--reset] [--scale 1.0] [--seed 2026]"""

import argparse
import sys
import time

from sqlalchemy import func, select

from app.db import SessionLocal
from app.models import Student
from app.seed.academics_demo import seed_academic_demo
from app.seed.demo import DEMO_PASSWORD, seed_demo_accounts
from app.seed.generate import reset_database, seed_database
from app.seed.ops_demo import seed_ops_demo


def main() -> int:
    parser = argparse.ArgumentParser(description="Fill the database with synthetic campus data.")
    parser.add_argument("--reset", action="store_true", help="empty all tables first")
    parser.add_argument("--scale", type=float, default=1.0, help="1.0 is about 2,000 students")
    parser.add_argument("--seed", type=int, default=2026, help="same seed, same campus")
    args = parser.parse_args()

    with SessionLocal() as session:
        existing = session.scalar(select(func.count()).select_from(Student)) or 0
        if existing and not args.reset:
            print(f"Database already has {existing} students. Use --reset to replace them.")
            return 1
        started = time.perf_counter()
        if args.reset:
            reset_database(session)
        counts = seed_database(session, rng_seed=args.seed, scale=args.scale)
        demo = seed_demo_accounts(session)
        demo += seed_academic_demo(session, dict(demo))
        seed_ops_demo(session)
        session.commit()
    print(f"Seeded in {time.perf_counter() - started:.1f}s:")
    for name, n in counts.items():
        print(f"  {name:15} {n}")
    print(f"\nDemo logins (password: {DEMO_PASSWORD}):")
    for label, login_id in demo:
        print(f"  {label:24} {login_id}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
