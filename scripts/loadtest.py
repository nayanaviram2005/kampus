"""A small load test: many students and staff using the API at once.

    python scripts/loadtest.py --users 60 --seconds 30 [--base http://127.0.0.1:8000]

Needs the API running with the demo data (dev). Each virtual user signs in once with a demo
account, then loops over a realistic mix: open the home screen, list their requests, read
notices, now and then file a complaint or a gate pass; staff open the dashboard and queues.
Prints requests per second, latency percentiles and the error count, and exits non-zero if the
95th percentile is over the budget or any request failed with a server error.
"""

import argparse
import itertools
import random
import statistics
import sys
import threading
import time
import uuid
from datetime import UTC, datetime, timedelta

import httpx

PASSWORD = "demo-pass-2026"
STUDENTS = ["2301289003", "2301289001"]
STAFF = ["TAT-WRD-0002", "TAT-ADM-0001", "T151728903"]


def percentile(values: list[float], p: float) -> float:
    values = sorted(values)
    return values[min(len(values) - 1, int(len(values) * p))] if values else 0.0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8000")
    ap.add_argument("--users", type=int, default=60)
    ap.add_argument("--seconds", type=int, default=30)
    ap.add_argument("--p95-budget-ms", type=float, default=800)
    args = ap.parse_args()

    # Sign in once per account: a login is deliberately slow (password hashing).
    tokens: dict[str, str] = {}
    with httpx.Client(base_url=args.base, timeout=30) as c:
        for ident in STUDENTS + STAFF:
            r = c.post("/api/auth/login", json={"identifier": ident, "password": PASSWORD})
            if r.status_code != 200:
                print(f"cannot sign in {ident}: {r.status_code} {r.text}")
                return 2
            tokens[ident] = r.json()["token"]

    lat: dict[str, list[float]] = {}
    errors: list[str] = []
    lock = threading.Lock()
    stop = time.monotonic() + args.seconds
    counter = itertools.count()

    def record(name: str, ms: float, status: int) -> None:
        with lock:
            lat.setdefault(name, []).append(ms)
            # 4xx are answers (for example "already reported"); only 5xx and dropped calls fail.
            if status >= 500 or status == 0:
                errors.append(f"{name} -> {status}")

    def call(c: httpx.Client, name: str, method: str, url: str, token: str, **kw) -> None:
        t0 = time.perf_counter()
        try:
            headers = {"Authorization": f"Bearer {token}", **kw.pop("headers", {})}
            r = c.request(method, url, headers=headers, **kw)
            status = r.status_code
        except httpx.HTTPError:
            status = 0
        record(name, (time.perf_counter() - t0) * 1000, status)

    def student(i: int) -> None:
        tok = tokens[STUDENTS[i % len(STUDENTS)]]
        rng = random.Random(i)
        with httpx.Client(base_url=args.base, timeout=30) as c:
            while time.monotonic() < stop:
                call(c, "home", "GET", "/api/me/summary", tok)
                call(c, "my complaints", "GET", "/api/complaints", tok)
                call(c, "notices", "GET", "/api/notices", tok)
                if rng.random() < 0.15:
                    n = next(counter)
                    call(c, "file complaint", "POST", "/api/complaints", tok,
                         json={"category": "other",
                               "description": f"Load test {n}: the window latch is loose"},
                         )  # fmt: skip
                if rng.random() < 0.05:
                    start = datetime.now(UTC) + timedelta(days=30 + next(counter), minutes=5)
                    call(c, "request pass", "POST", "/api/gatepasses", tok,
                         json={"type": "day_out", "from_at": start.isoformat(),
                               "to_at": (start + timedelta(hours=3)).isoformat(),
                               "destination": "City", "reason": "Load test"},
                         headers={"Idempotency-Key": str(uuid.uuid4())})  # fmt: skip
                time.sleep(rng.uniform(0.2, 1.0))  # a person reads between taps

    def staff(i: int) -> None:
        tok = tokens[STAFF[i % len(STAFF)]]
        rng = random.Random(1000 + i)
        with httpx.Client(base_url=args.base, timeout=30) as c:
            while time.monotonic() < stop:
                call(c, "dashboard", "GET", "/api/dashboard", tok)
                call(c, "staff queue", "GET", "/api/complaints", tok)
                call(c, "gate queue", "GET", "/api/gatepasses", tok)
                time.sleep(rng.uniform(0.5, 2.0))

    n_staff = max(1, args.users // 10)
    threads = [threading.Thread(target=student, args=(i,)) for i in range(args.users - n_staff)]
    threads += [threading.Thread(target=staff, args=(i,)) for i in range(n_staff)]
    t0 = time.monotonic()
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    took = time.monotonic() - t0

    total = sum(len(v) for v in lat.values())
    everything = [x for v in lat.values() for x in v]
    print(f"{args.users} virtual users for {took:.0f}s: {total} requests, {total / took:.0f}/s")
    print(f"{'endpoint':<16}{'n':>7}{'median':>9}{'p95':>9}{'p99':>9}  (ms)")
    for name, v in sorted(lat.items()):
        print(f"{name:<16}{len(v):>7}{statistics.median(v):>9.0f}"
              f"{percentile(v, 0.95):>9.0f}{percentile(v, 0.99):>9.0f}")  # fmt: skip
    p95 = percentile(everything, 0.95)
    print(f"all: median {statistics.median(everything):.0f} ms, p95 {p95:.0f} ms, "
          f"p99 {percentile(everything, 0.99):.0f} ms, errors {len(errors)}")  # fmt: skip
    for e in errors[:5]:
        print("  error:", e)
    return 0 if not errors and p95 <= args.p95_budget_ms else 1


if __name__ == "__main__":
    sys.exit(main())
