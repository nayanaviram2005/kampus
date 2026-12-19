# Data migration checklist

Do these in order. Each step says how to know it worked.

## 1. Before loading anything
- [ ] Registrar names one person who owns the source data and signs off the import report.
- [ ] Take a backup of the empty database: `.\scripts\backup-db.ps1`.
- [ ] Collect: student list, hostel/block/room/bed list, current bed allotments, guardians, fee dues, staff list.
- [ ] Decide what is **not** moved: closed paper complaints and old passes stay on paper. Only live data moves.

## 2. Reference data
- [ ] Colleges, programmes, branches match the BPUT codes (`docs/ID_FORMATS.md`). Unknown codes are reported as warnings, not silently accepted.

## 3. Students
- [ ] Prepare `students.csv` from `docs/templates/students.csv`.
- [ ] Dry run: `python -m app.importer students file.csv`. Fix every line it lists.
- [ ] Spot-check 20 random rows against the paper record (name, date of birth, mobile).
- [ ] Load: `python -m app.importer students file.csv --commit`.
- [ ] Check: student count equals the register; run one SMS `STATUS` from a loaded student's phone in the simulator.

## 4. Mobile numbers (matter more than they look)
- [ ] No two students share a number, or SMS commands are refused for both. List duplicates and ask the students to update.
- [ ] Guardian numbers present for every hosteller, or night-outs fall to the warden's decision.

## 5. Hostel
- [ ] Hostels, blocks, rooms, beds loaded; every hosteller has exactly one open allotment.
- [ ] Each hostel has a warden role assigned; each trade has at least one technician.

## 6. Staff and logins
- [ ] Staff loaded with roles and scopes (a warden is scoped to a hostel, a HoD to a department).
- [ ] Accounts are created with a one-time password and `must_change = true`; staff change it at first sign-in.
- [ ] Students set their own first password at `/activate` with registration number, date of birth and the last 4 digits of the registered mobile (all three must match the loaded record, 5 tries per hour per student). A student whose mobile on record is wrong cannot activate: correct the record first.

## 7. Go-live rehearsal
- [ ] Fresh database, import, then the demo script (`docs/DEMO_SCRIPT.md`) end to end.
- [ ] Backup (`.\scripts\backup-db.ps1`), then rehearse the restore (`.\scripts\restore-db.ps1 -From backups\<folder>`) and compare the live and restored counts it prints.
- [ ] Load test result recorded (`docs/LOAD_TEST.md`).

## 8. After go-live
- [ ] Daily: backup copied off the machine.
- [ ] Weekly: audit chain verification, dead notifications reviewed.
- [ ] Each term: graduating batch marked, new batch imported, hostel allotments rolled over.
