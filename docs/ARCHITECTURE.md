# Architecture

```mermaid
flowchart LR
    subgraph Phones
      S[Student PWA<br/>offline queue, lite mode]
      F[Feature phone<br/>SMS commands]
      G[Guard phone<br/>QR scanner]
      GU[Guardian<br/>SMS link, no login]
    end
    subgraph Staff
      W[Warden / HoD / clerk<br/>queues, bulk approve]
      A[Admin dashboard<br/>ageing, SLA, repeat issues]
    end

    N[Nginx<br/>TLS, rate limits, static files]
    API[FastAPI<br/>auth, access policy, engine]
    ENG[Workflow engine<br/>state machines, audit chain,<br/>idempotency, SLA clock]
    WK[Worker<br/>outbox delivery, retries,<br/>SLA sweeps, expiry]
    DB[(PostgreSQL)]
    FS[(Photo store)]
    SMS[SMS gateway]

    S --> N
    W --> N
    A --> N
    G --> N
    GU --> N
    F --> SMS
    SMS -->|signed webhook| N
    N --> API
    API --> ENG
    ENG --> DB
    API --> FS
    WK --> DB
    WK --> SMS
```

## The one idea

Gate passes, complaints and certificates are three **workflows** declared as data: states, allowed
moves, who may make each move, and the deadline for each state. One engine runs all three, so every
request gets the same guarantees without three copies of the code:

| Guarantee | How |
|---|---|
| Nobody skips a step | moves not in the table are refused (409) |
| Nobody acts outside their remit | each move names the roles allowed; object-level checks scope a warden to their own hostel |
| Double taps and flaky networks never duplicate | every POST carries an idempotency key; a replay returns the first result |
| History cannot be rewritten | each audit row stores the hash of the one before it; `verify` detects any edit |
| Slow requests surface by themselves | each state has a deadline; the worker escalates overdue requests up the chain |
| No update is lost silently | notifications go through an outbox: written in the same transaction as the change, delivered later, retried, and marked dead only after the retry budget is spent |

## Channels

* **App (PWA)**: works offline for reading; new requests made offline are queued on the phone and sent
  with the original idempotency key when the network returns. Lite mode removes shadows and animation
  for old phones.
* **SMS**: `STATUS`, `PASS 2`, `COMPLAIN electrical <text>`, `CANCEL 1234`. A number shared by several
  students is refused, because an SMS carries no password.
* **Gate QR**: the pass is a signed token (HMAC) with no personal data inside; the guard's scan
  verifies the signature, the validity window and the pass state, then moves the pass out or back.
* **Guardian link**: night-out passes ask the guardian by SMS; the link works once, expires, and the
  guardian can do nothing else with it.

## Data and privacy

Students' restricted fields (category, disciplinary notes) live in a separate table that only named
roles can read. Complaint photos are re-encoded on upload, which removes GPS and device metadata, and
are served only to people who can see the complaint. Certificates are verified publicly through a
signed code that reveals only validity, never the student's record.

## Where things are

| Path | What |
|---|---|
| `backend/app/workflows/` | the three workflow definitions |
| `backend/app/engine/` | state machine, audit chain, idempotency, SLA |
| `backend/app/services/` | one module per feature (complaints, gate pass, certificates, notices, SMS commands, insights, photos, PDF) |
| `backend/app/api/` | HTTP layer, thin |
| `backend/app/worker.py` | background delivery and sweeps |
| `frontend/src/` | the PWA |
| `nginx/` | production reverse proxy |
| `scripts/` | database setup, backup, restore, load test |
