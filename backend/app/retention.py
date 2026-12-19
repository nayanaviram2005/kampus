"""Run by a nightly job: `python -m app.retention`. Prints what it deleted."""

from app.db import SessionLocal
from app.services import privacy


def main() -> None:
    with SessionLocal() as session, session.begin():
        for name, n in privacy.purge(session).items():
            print(f"{name}: {n}")


if __name__ == "__main__":
    main()
