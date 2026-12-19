# Going live: one college, one installation

Everything below is a switch or a script already in the project. Tick each before real students sign in.

## 1. Lock the installation to one college
- Set `COLLEGE_CODE` (the 3 digits in the middle of a registration number, e.g. `289`). Other colleges'
  students can then neither be imported nor sign in. Run one installation per college.
- The super admin's **Colleges** page is a counts-only view across whatever the installation holds.

## 2. Staff two-factor
- Set `REQUIRE_STAFF_2FA=true`. Admin, super admin, tech admin, principal, vice principal, accounts, HR,
  exam cell, clerk and grievance staff can then do nothing until they enrol an authenticator app (Profile >
  Two-factor sign-in) and cannot turn it off.
- Each person gets 8 one-time recovery codes at enrolment. A lost phone is cleared by *another* admin
  (Profile > "Clear their two-factor"); it is recorded in the audit log.

## 3. Secrets
- Copy `.env.example` to `.env`; never commit it. Change `POSTGRES_PASSWORD`, set `SMS_WEBHOOK_SECRET`,
  and set `APP_ENV=prod`. Give the database user only the rights the app needs (`scripts/setup-db.ps1`).

## 4. HTTPS
- `nginx/campus.conf` already redirects HTTP to HTTPS, sets the security headers and the content-security
  policy. Put the certificate at `/etc/ssl/campus/fullchain.pem` and `privkey.pem` and reload nginx.

## 5. Backups (encrypted, off the machine)
- Set `BACKUP_PASSPHRASE` (12+ characters) and keep a copy somewhere other than this server.
- Nightly, from Task Scheduler: `.\scripts\backup-db.ps1 -Encrypt`. It dumps the database and the uploaded
  photos, zips them and encrypts them with AES-256-GCM into `backups\campus-<stamp>.enc`.
- Copy the `.enc` file off the machine. Open it with `.\scripts\backup-crypt.ps1 -Decrypt <file>.enc`,
  then restore with `.\scripts\restore-db.ps1`.
- **Do a restore drill once** on a spare machine before launch. A backup that has not been restored is a guess.

## 6. Load and failure
- Run `scripts\loadtest.py` as in `docs/LOAD_TEST.md` against fee-deadline-sized traffic.
- Keep a printed fallback for gate passes and fee counters for the first week.

## 7. Before day one
- Import students and staff (`docs/MIGRATION.md`), then run **Duplicate students** (Admin-Tech) and fix any group it lists.
- Set every department's budget (Stores > Vendors, tenders and budgets).
- Name who clears a lost phone, who reads the audit log, and who holds the backup passphrase.
