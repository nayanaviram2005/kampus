# Load test

`scripts/loadtest.py` simulates students and staff using the API at once: home screen, request lists,
notices, and now and then filing a complaint or gate pass; staff open the dashboard and queues. Virtual
users pause 0.2 to 1 s between taps, which is much busier than a real person.

```powershell
python scripts\loadtest.py --users 100 --seconds 40
```

## Recorded result (6 December 2026)

Machine: the development laptop, one API process (no Nginx, no second worker), PostgreSQL 18 on the same machine,
database holding about 2,000 students and 300 requests.

| Virtual users | Requests | Per second | Median | p95 | p99 | Errors |
|---|---|---|---|---|---|---|
| 100 | 6,249 | 147 | 381 ms | 514 ms | 582 ms | 0 |
| 250 | 6,037 | 136 | 1,292 ms | 1,577 ms | 1,888 ms | 0 |

What it says:

* One process serves about **140 requests per second** and then queues; latency beyond that is waiting
  in line, not slower work. At 100 busy virtual users the 95th percentile is half a second.
* 100 virtual users at this pace is roughly 3 requests per second each, so one process comfortably
  covers **several hundred real students** online at the same moment. Two workers behind Nginx
  roughly double that.
* No request failed at 250 users; the system slows down instead of falling over.

## A bug the test found

The first 100-user run hung: every request timed out at 30 s. Cause: each request holds a database
connection until its transaction is committed, and the commit runs on a thread from the same pool of
threads that was by then entirely occupied by requests waiting for a connection. Fix: a concurrency
cap (`MAX_CONCURRENT_REQUESTS`, 30) sized below the connection pool (40) so the two can never wait on
each other; excess requests queue outside both pools for up to 15 s and then get a quick 503 with
`Retry-After`. Re-run after the fix: the numbers above.

## Before a real launch
* Repeat on the production server with Nginx in front (it adds the shared rate limits).
* Run the worker (`python -m app.worker`) alongside; this test does not exercise SMS delivery.
* Start 2 workers (`uvicorn --workers 2`): the pool and cap are per worker, 2 x 40 connections stays
  under PostgreSQL's default of 100.
