# Security notes (block 13)

What is in place, where, and how it is checked.

| Area | Measure | Where / test |
|---|---|---|
| Passwords | scrypt hashes, minimum length, weak-password check; changing a password revokes every session | `security/passwords.py`, `services/auth.py` |
| Sign-in | generic failure message, constant work for unknown IDs, lockout after 5 failures, 10/min per address | `tests/test_auth_and_access.py` |
| Sessions | opaque random tokens; only a hash is stored; roles re-read on every request | `services/auth.py` |
| First-time student sign-up | needs registration number, date of birth and last 4 digits of the registered mobile; 5 tries/hour per student; one generic error; works once | `/api/auth/activate`, `tests/test_extras.py` |
| Access control | object-level checks: a request is invisible (404) to anyone not entitled; wardens scoped to their hostel | every `test_*` access test |
| QR codes | HMAC-signed, no personal data inside, server secret refused if left at the default outside dev | `tests/test_gatepass.py` |
| Public certificate check | rate limited, says only valid / revoked / not genuine | `tests/test_certificates.py` |
| SMS webhook | provider secret required outside dev; one reply per message id; ignore shared numbers | `tests/test_sms_proxy.py` |
| Photo upload | decoded and re-encoded (not trusted by name or type), 5 MB cap, 3 per complaint, decompression-bomb limit, EXIF/GPS removed, served only to people who can see the complaint | `services/photos.py`, `tests/test_extras.py` |
| Audit | hash-chained log, database trigger blocks edits and deletes, `verify_chain` detects tampering | `engine/audit.py` |
| Duplicates | idempotency keys on every POST | `engine/idempotency.py` |
| HTTP headers | `nosniff`, `X-Frame-Options: DENY`, referrer policy, permissions policy, `no-store` on API; HSTS and CSP at Nginx | `main.py`, `nginx/campus.conf` |
| CORS | off unless `CORS_ORIGINS` lists exact origins; never `*` | `main.py` |
| API docs | only exposed when `APP_ENV=dev` | `main.py` |
| Errors | unhandled errors are logged with a trace and answered with a plain 500, never details | `main.py` |
| Overload | concurrency cap and bounded pool; slow or failed requests logged | `main.py`, `db.py`, `docs/LOAD_TEST.md` |
| Dev helpers | `/api/dev/*` return 404 outside dev, and Nginx blocks the path as a second layer | `api/home.py`, `nginx/campus.conf` |
| Dependencies | `pip-audit`: no known vulnerabilities. `npm audit --omit=dev`: none after moving to react-router 7 (6.x had open-redirect and ReDoS advisories) | rerun before each release |
| Backups | `scripts/backup-db.ps1` (database and photos), `scripts/restore-db.ps1` rehearsal verified: students 1990 / requests 297 / audit 1096 identical after restore | |

## Known limits (honest list)
* Login and activation limiters are per process; Nginx supplies the shared limit.
* Student activation relies on date of birth, which is not secret to classmates; the mobile digits and the
  per-student attempt cap are what stop guessing. If the college prefers, replace with a one-time code by SMS.
* Photos are stored on local disk; with more than one server use shared storage.
* No malware scan on photos beyond re-encoding (which discards anything that is not pixels).

## Before go-live
1. Set strong `QR_SECRET`, `SMS_WEBHOOK_SECRET`, database password; `APP_ENV=production`.
2. TLS certificate in `nginx/campus.conf`; copy `campus-proxy.conf` to `/etc/nginx/`.
3. Schedule `backup-db.ps1` nightly and copy the folder off the machine.
4. Run `python -m app.worker` as a service.


## Money, privacy and private reports (added later)

* **Money.** Whole rupees only; receipts are never edited. A mistake is reversed by a different
  admin-level user, with a written reason, and the reversal is audited. A transaction reference is
  unique per payment mode, so the same UPI payment cannot be booked twice. Concessions and fine
  waivers are approved by the principal's office, never by the accounts clerk who collects the
  money. The payment webhook is signed (HMAC-SHA256) and a repeat is harmless; the stand-in bank
  page exists only in the dev environment.
* **Signing.** Letters on letterhead are signed only by the Principal or Vice Principal; an admin
  or clerk cannot sign in their place. Each letter in a batch is checked on its own (a student
  who still owes money is held back). Letters lapse; the verify page says so.
* **Private reports.** The grievance route is invisible to wardens, admins and clerks (404, not
  403). An anonymous report hides the student from the officer; the reply still reaches the student.
  Opening a named report is written to the audit chain.
* **Forum.** Anonymous means hidden from other students; moderators can still see the name so
  abuse can be dealt with. Scope is enforced on the server (you only see and vote in groups you
  belong to). Posting is rate limited; moderation always needs a reason and is audited.
* **Consent and access.** Consent is recorded per purpose with the notice version. SMS opt-out is
  honoured except for safety messages. Staff opening a student's fee record or profile is logged
  and shown to the student. `python -m app.retention` removes old messages, idempotency keys,
  visitor logs and access logs; receipts, certificates and the audit chain are kept.
* **SOS.** A second press does not page everyone again. Responders see the phone number and
  location; the student's own view never includes anyone else's data.

## Charges and sections (added later)
- A charge is paid only by the student it belongs to (`charges.self`), or at the counter by cashier roles. Rates change only with `rates.manage`, and every change is audited.
- Requests are scoped: a student sees only their own, staff see only the queue of sections they work in, and the person who raised a request can never decide it.
- ID card codes are signed (HMAC) and hold only the type and number; scanning is staff-only and audited.

## RBAC (route-level and object-level)
1. Route policy: `app/security/access.py` lists every endpoint with who may call it; the check runs
   before the handler and fails closed. `tests/test_rbac.py` fails if an endpoint has no policy or a
   policy points at a route that no longer exists.
2. Permission matrix: `app/security/rbac.py`, also served at `/api/me/permissions` so the app shows
   only what a person can use (hiding is a courtesy; the server decides).
3. Object rules inside services: a warden for her hostel, a HoD for his department, a faculty member
   for the classes assigned to them, a club leader for the clubs the admin appointed them to.
   Where "not found" is the right answer for an outsider (private reports, someone else's request)
   the route is open to every signed-in person and the service answers 404.
4. Role changes: the grant and revoke rules above; every change is in the audit chain.

## Working sections: rules enforced in code

- New permissions `hr.manage`, `research.manage`, `activities.manage`; `placement.manage` now includes the placement officer. Every new route is in the policy table.
- Nobody verifies their own publication or decides their own leave request.
- A staff member sees only their own leave balance; HR, the Principal and admins can see anyone's.
- Placement results can only move a student one round at a time; activity hours cannot be edited, only added.
- Public enquiry routes are the only new open routes: asking and checking are rate limited, and a status check needs the reference and the contact together, so one cannot be guessed from the other.
- Role lists are always re-read at sign-in (`populate_existing`); a stale in-memory role list was the cause of an intermittent test failure.

## Private records added later
- Counselling notes are readable only by the `grievance` (counsellor) role. The audit log records that a note was written or read, never its text; notifications carry no note text.
- Payslips: HR enters, the person reads their own, an admin corrects; nobody enters their own payslip. The staff directory exposes only the college email.
- Support plans: the private note is readable by welfare, the Principal and admins only; the exam cell and wardens receive codes (such as "scribe") and never the note. A student sees their own plan without the note.
- Projects: a project is visible only to its student, its guide, the HoD, the Principal and admins; only the named guide can approve, decline or grade.
- Incident register: staff only; a guard sees only the incidents they logged; closing needs a warden or leadership.
- Public admissions routes (apply, check, withdraw, list branches) are rate limited; checking or withdrawing needs the reference and the contact together.
- Volunteer certificate codes are signed (HMAC); a changed hour count or programme fails the check, and the public check shows only a masked registration number.
- The overview lists counts only, never names or details, and is limited to the Principal, vice principal and admins.
- Substitute cover is limited to the HoD of the teacher's department, the Principal and admins; a substitute cannot be the teacher being replaced, anyone on leave, or anyone with a class in that period.
- Delegation: only roles in a fixed allow-list can be lent; the loan copies the lender's own scope, is limited to 30 days, cannot be re-lent (lent roles are not role rows), is read fresh on every request, and shows in the audit log. A person still cannot approve their own request, whatever roles they hold.
- Two-factor: TOTP secrets are per account, a used code is never accepted twice, wrong codes count toward the lock-out, and with enforcement on, powerful roles are blocked from every route except the setup routes until they enrol. Discipline records are private to the student and the deciding roles; the recorder cannot decide the appeal; every look at a discipline record or a local guardian is audited. Procurement writes are role-limited (buyers gather quotes, accounts and leadership award) and budget-checked.
- Procurement separation of duties: the person who receives goods cannot pay for them; payment needs an invoice equal to the order. Offboarding closes sessions at once. Recovery codes are stored only as hashes and work once. A college lock refuses other colleges' students at sign-in, on tokens already issued, and at import.
