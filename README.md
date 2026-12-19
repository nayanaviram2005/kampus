# KAMPUS

One place for everyday campus tasks: gate passes, hostel complaints, certificates and targeted notices,
with an administrator dashboard. Web app that works as a phone app (PWA).

## Stack
FastAPI and PostgreSQL on the backend, React with Vite and TypeScript on the frontend.
Development uses a native PostgreSQL install. Docker packaging comes later (block 13) and is optional.

## First-time setup (Windows, PowerShell)

1. Create the local config and set a password:
   ```powershell
   Copy-Item .env.example .env
   ```
   Edit `.env` and replace `change-me` (in both `POSTGRES_PASSWORD` and `DATABASE_URL`).
2. Create the database role and database. psql asks for the `postgres` superuser password:
   ```powershell
   .\scripts\setup-db.ps1
   ```
3. Backend:
   ```powershell
   cd backend
   python -m venv .venv
   .\.venv\Scripts\python -m pip install -r requirements-dev.txt
   ```
4. Create the tables and load the synthetic campus (about 2,000 students, 150 staff). This also
   prints demo logins, one per role (development only):
   ```powershell
   cd backend
   .\.venv\Scripts\python -m alembic upgrade head
   .\.venv\Scripts\python -m app.seed --reset
   ```
5. Frontend:
   ```powershell
   cd frontend
   npm install
   ```

## Run

```powershell
# terminal 1: API on http://127.0.0.1:8000
cd backend
.\.venv\Scripts\python -m uvicorn app.main:app --reload

# terminal 2: web app on http://localhost:5173
cd frontend
npm run dev
```

Checks: `http://127.0.0.1:8000/api/health` (server) and `/api/health/db` (database).

## Test and lint

```powershell
cd backend;  .\.venv\Scripts\python -m pytest -q;  .\.venv\Scripts\python -m ruff check .
cd frontend; npm run build
```

## What it does

| For | Features |
|---|---|
| Students | gate pass with signed QR, hostel complaints with photos, certificate requests with PDF and verification QR, targeted notices, dues, works offline and on old phones (lite mode), SMS commands for basic phones |
| Wardens | queue per hostel, approve or reject with a note, bulk approve, file on behalf of a student, assign technicians |
| Clerks, HoDs, accounts | certificate queues with issue, revoke and no-dues checks |
| Guards | scan the QR at the gate (camera or pasted token) |
| Admin | dashboard: ageing, deadline breaches, workload, repeat-issue heatmap, notice reach (delivered, read, acted on) |
| Day scholars | early-leave and late-stay passes decided by their proctor or HoD, campus and transport complaints, bus route with delay messages |
| Academics | subjects and teachers, attendance by class or CSV with a log and 75% warnings, internal and semester marks (enter, upload, publish, audited corrections) |
| Clubs | admin appoints student leaders; leaders post notices, openings and auditions with their own sign-up forms, shortlist and select, export CSV |
| Roles | role-based access on every endpoint from one policy table, admin role management with grant limits, all audited |
| Accounts | counter: take cash/UPI/DD/challan payments with numbered receipts, day book, reverse a receipt (second person, with a reason), scholarship tracker, queue tokens with a call-next board, online payment through a signed webhook |
| Principal | batch-sign letters on college letterhead (bonafide, study letter, conduct, internship NOC, transfer), letters lapse after 60 to 90 days, verifiable by QR |
| Everyone | student forum (scope, voting, anonymity, college must reply at a vote threshold, moderation), private grievance route read only by the grievance officer and Principal, SOS, hostel roll call, visitor log, consent and data export, "who opened my record" log, emergency contacts |

Full inventory with endpoints: [docs/FEATURES.md](docs/FEATURES.md).

First-time students set their own password at `/activate`. SMS and delivery can be tried at `/sms`
(development only). Demo logins are printed by `python -m app.seed`.

Sections, charges and exam backs: see `docs/FEATURES.md` ("Sections, charges and exam backs").

## Operate

```powershell
python -m app.worker                                       # notifications, SLA sweeps (keep running)
python -m app.seed.activity --n 220                        # demo complaint history (dev only)
python -m app.importer students file.csv [--commit]        # load a college's own students
.\scripts\backup-db.ps1                                  # database and photos
.\scripts\restore-db.ps1 -From backups\campus-...         # rehearse a restore (safe)
python scripts\loadtest.py --users 100 --seconds 40         # load test
```

## Layout
```
backend/    FastAPI app (app/), tests (tests/)
frontend/   React PWA (src/, public/)
db/         SQL used by scripts/setup-db.ps1
nginx/      production reverse proxy
scripts/    database setup, backup, restore, load test
docs/       ARCHITECTURE, ADOPTION, MIGRATION, DEMO_SCRIPT, LOAD_TEST, SECURITY,
            ID formats, CSV templates, research notes
```

## Security notes
See `docs/SECURITY.md`. In short: `.env` is git-ignored; passwords are scrypt-hashed; session tokens are
stored only as hashes; the audit log is hash-chained and append-only; object-level access checks hide
what you may not see; demo accounts and `/api/dev/*` exist only when `APP_ENV=dev`.
