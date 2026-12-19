# Everything the app does

Backend: FastAPI. Every list below is an endpoint family; the workflows (state machines) are in
`backend/app/workflows/`, services in `backend/app/services/`, tests in `backend/tests/`.

## Core workflows (shared engine: roles, deadlines, escalation, audit chain, idempotency, outbox)
| Workflow | States | Notes |
|---|---|---|
| Complaints | submitted, assigned, in_progress, resolved, closed (reopen) | photos, "me too" merge, technician by trade, categories incl. transport, classroom, library, canteen |
| Gate passes | awaiting_guardian, awaiting_warden, approved, out, returned | signed QR, guard scan, guardian SMS consent, bulk approve; day scholars: early_leave, late_stay |
| Certificates | submitted, in_review, awaiting_signature, issued | 10 types, signed QR, PDF, revoke, letters lapse; principal-signed on letterhead |
| Money requests | submitted, in_review, approved, settled | refund, concession, fine waiver, instalment, payment dispute |
| Private reports | submitted, in_review, resolved, dismissed | only grievance officer and Principal |

## Money (`/api/fees`, `/api/counter`, `/api/queue`)
Dues, online payment intents, signed webhook, counter payments, numbered receipts with PDF and QR,
reversal, day book, scholarship tracker with timeline, queue tokens with live position and
call-next, "no-dues" and "transfer" certificates blocked while dues remain.

## Principal (`/api/certificates/to-sign`, `/sign-batch`)
Queue of letters to sign, batch sign with per-letter result, letterhead PDF, validity and lapse.

## Day scholars and transport (`/api/transport`, gate pass campus types)
Routes, boarding stop, delay announcements to riders, admin/warden residence switch (frees the bed).

## Forum (`/api/forum`)
Scoped posts (college, hostel, branch, year), one vote each, similar-post suggestion, threshold
escalation with a 72 hour reply deadline, official reply, comments, reports, hide, merge, anonymity.

## Safety (`/api/sos`, `/api/rollcall`, `/api/visitors`, `/api/help`)
SOS with location, acknowledge and resolve; night roll call that flags only absentees without a
pass; visitor pre-registration and gate log (walk-ins notify the student); emergency numbers plus
your own proctor and warden.

## Privacy (`/api/privacy`, `/api/access-log`, `python -m app.retention`)
Consent per purpose, data export, correction and erasure requests, "who opened my record",
admin access report, retention purge.

## Cross-cutting
Office-day deadlines (Sundays and the `holiday` table do not count) for certificates and money
requests; SMS commands for basic phones; offline queue and lite mode in the web app; PWA;
English UI (Odia strings exist for the original screens, not yet reviewed); Nginx config;
backup and restore rehearsal scripts; load test.

## Academics: attendance and marks
* Subjects, and who teaches which section (set by the HoD or admin): `/staff/setup`.
* Faculty take attendance per class (everyone present unless marked A or L), or upload a CSV; a
  class already taken is corrected, not duplicated. Every class is logged with who logged it, when,
  the topic and how many were absent. Older than 14 days needs the HoD.
* Students see subject-wise attendance, days marked absent, and how many classes in a row they must
  attend to get back to 75%. Falling below 75% sends one notice a week.
* Marks: components (Internal 1, Mid-semester, Assignment, End-semester), entry by hand or CSV,
  `AB` for absent, publishing only when everyone has a mark, students told on publishing.
  Corrections after publishing need the HoD (or admin) and a reason, are audited, and tell the student.
  Semester marks are entered and published by the HoD only.

## Clubs, openings and auditions
* The admin creates clubs and appoints specific students as leaders for a club (`/staff/clubs`);
  taking the role away is immediate. Leaders see a console for their club only.
* Leaders post announcements, openings, auditions (date and time required) and events, with a
  deadline and capacity. Followers are notified.
* Each leader builds their own sign-up form (short answer, paragraph, number, yes/no, pick one, pick
  several; required or optional; reorderable). Editing a form keeps a version, and each sign-up
  stores a snapshot of the questions it answered.
* Students sign up, edit or withdraw; leaders shortlist, select or reject (students are told),
  and export sign-ups as CSV. Selected students become members.

## Student life (`/api/timetable`, `/api/leave`, `/api/exams`, `/api/mess`, `/api/library`, ...)
* Timetable: teachers tick periods for a class (clashes for the section or the teacher are refused)
  and send class notices: cancelled, moved, study material.
* Leave: medical, personal or duty; proctor, HoD or admin decides. Approved days show as L in
  attendance, including days already marked absent. Medical over 3 days needs a note.
* Exams: HoD/admin set schedules and papers; students register (withheld for low attendance or
  overdue fees, with a reasoned override); a signed hall ticket is checked by QR at the door; results
  appear only once the semester marks are published.
* Assignments: teachers set them, students submit text or a link (late rule), teachers grade.
* Mess: weekly menu, anonymous feedback, rebate for 3+ days away (Rs 100 a day) decided by the manager.
* Library: search, issue (3 books, 14 days), renew once, holds, Rs 2 a day fine, desk for the librarian.
* Lost and found: post lost/found, claim; claimant details only to the poster, guard, warden, admin.
* Placements: drives and internships by branch and year, apply, shortlist, applicants CSV.
* Calendar: one list of the next 30 days (holidays, cancellations, due dates, exams, club events,
  library dues, opportunity deadlines).

## Sections, charges and exam backs (`/api/sections`, `/api/charges`, `/api/exam-section`, `/api/exam-cell`)
- Every college office is a **section** (21 of them: Examination, Accounts, Admin Office, Placement, Admin-Tech, Academics, Hostel, Mess, Library, Transport, Student Affairs, Health, Security, Estates, Stores, HR, Welfare, Research, Alumni, Quality, Principal). The hub shows each person only the sections that apply to them; staff also see the sections they work in, with a queue.
- **One payment path.** A section raises a charge; the student pays it at Accounts (online, or in cash at the counter); the originating request then moves on and the student is sent back to the section. Reversing the payment un-does the effect.
- **Examination**: back-paper registration per subject code (Rs 200 each), recheck (Rs 500) and recheck plus photocopy (Rs 560), windows opened by the exam cell, result entry and copy-ready notice. Fees live in an editable rate table (by branch and admission year); the defaults are only a fallback.
- **Service desk**: small forms per request type (ID card, scholarship, migration certificate, bus pass, repairs, requisitions, leave...). Staff can also ask sections for things (leave, payslip query, requisition, hall booking). Nobody can decide their own request.
- **Quality of life**: digital ID card with a signed QR code and a staff checker, documents wallet (receipts, hall tickets, certificates), universal search, section notices, a friendlier mess screen for day scholars.
- 10 extra staff roles: exam_cell, placement, tech_admin, health, estates, stores, hr_officer, activities, research, alumni.

## Working sections (`/api/hostel`, `/api/bookings`, `/api/stores`, `/api/health-centre`, ...)
- **Hostel**: my room and roommates, free beds, room change or swap (the roommate must agree, then the warden decides; the move is one atomic change of bed records), warden desk with occupancy.
- **Venues**: halls, labs, grounds, vehicles. Booking requests are checked for clashes against approved bookings (re-checked under a lock at approval). Students book only through a club they lead; nobody approves their own booking.
- **Stores**: stock with a never-edited movement history, no negative stock, low-stock list, CSV, issue to a named staff member, asset status.
- **Health centre and counselling**: staff open slots (college time), students and staff book one at a time, the clinician's note is never returned to the patient, only "rest advised N days".
- **Alumni**: register kept by the alumni cell (CSV); students see only graduates who agreed to mentor, with no contact details.
- **Course feedback**: anonymous. Who answered is stored separately from what was answered; results show only once 5 answered; a teacher sees only their own courses.
- **Parent window**: a revocable, expiring read-only link (name, attendance, fee balance only). The secret is shown once and stored hashed.
- **Electives**: seats, one per group, add and drop until the closing date; roster CSV.
- **Seating and invigilation**: seat plan for every registered student, no room used by two papers at the same time, automatic fair invigilator roster with no double booking; the room and seat appear on the hall ticket.
- **My day** and **reminder preference** (an SMS copy for smartphone users, one helper `channels_for` decides the channels).
- Database sessions now commit before the response is sent (`scope="function"`), so a page that reloads right after a change sees it.

## Roles and access (RBAC)
Every endpoint is listed in one table (`app/security/access.py`) with the permission it needs and
is checked by one app-wide dependency before the handler runs. An unlisted endpoint is refused, and a
test fails until it is listed. Permissions come from one matrix (`app/security/rbac.py`); object
rules (own record, own hostel, own department, own club) are still enforced inside the services.
The admin screen `/staff/roles` hands out and removes roles within the limits: an admin gives
day-to-day roles, only a super admin creates admins, principals and grievance officers, nobody
changes their own roles, the last super admin cannot be removed, all of it audited.

## Not built (needs a real integration or decision)
Real SMS provider and real payment gateway (simulators only); the college's own letterhead image
and signature scan; Odia review for the new screens; push notifications; a fee schedule import
from the college's finance system.

## More working sections

- **Seating and duties (Examination):** seat plans by room, room and seat on the hall ticket, fair invigilator rosters with no double booking, "My invigilation duties" for staff.
- **Electives:** limited seats, one per group, add or drop until the closing date, roster CSV for HoDs.
- **HR:** leave requests are checked against the yearly quota and against overlapping days; "My leave balance" counts waiting requests; HR sees who is away on any day.
- **Research:** staff record publications and patents; the research cell verifies or rejects (with a reason, never your own record); a verified-only CSV feeds annual and accreditation reports.
- **Placement rounds:** a drive can have ordered rounds; students see where they stand, staff record who cleared. Nobody skips a round, clearing the last round selects, elimination rejects, each step sends a message. The placement officer can now post drives for every branch.
- **NSS, NCC, sports, cultural:** programmes with seats and a target of hours; students enrol and withdraw; staff log hours (1 to 12 a day, never in the future, append-only); the student is told when the certificate hours are reached.
- **Syllabus and course outcomes:** per subject, edited only by that branch's HoD, the exam cell or an admin; students of the branch read it from their attendance and marks pages.
- **Staff appraisal:** a yearly self-appraisal (draft, submit, then locked); a HoD (own department), HR or the Principal rates it 1 to 5 with a remark; nobody reviews their own; verified publications are counted automatically.
- **Public enquiries:** anyone can ask the college a question from the sign-in page (rate limited, no account); the Admin Office answers; the asker checks the reply with the reference plus the contact they gave.
- **Service desk extras:** a declined or cancelled request can be sent again with the same answers; a section can select several requests and complete, start or decline them together (each is checked on its own and a decline needs a reason); the queue downloads as a CSV; half-filled forms are kept on the device as drafts. Grace-marks requests must be 1 to 5 marks short, for a subject in the student's results, and the exam cell must say how many marks were awarded.
- **Service book:** a dated, append-only record per staff member (joining, promotion, posting, training, award, increment). Staff read their own; HR, the Principal and admins read anyone's and add lines; no future dates, nothing is edited or removed.
- **Display settings:** larger text, stronger outlines and no animation, saved on the device (My profile).
- **Convocation:** the alumni cell opens a ceremony with a closing date and a guest limit; students who have passed out, or are in the last year, register with guests and a gown size, change or withdraw until it closes; a CSV goes to the organisers.
- **Practice slots on grounds:** a student can hold up to three upcoming slots of up to 2 hours on a ground, confirmed at once if free (clashes are refused); halls and labs still go through a club and the estates office.
- **Who to ask:** a staff directory (name, post, department, college email) for everyone signed in; no personal numbers or birth dates.
- **Payslips:** HR enters each month's gross and deductions (one per person per month; only an admin corrects one; nobody enters their own); staff see only their own; HR downloads a month as CSV. No money moves in the app.
- **Counselling follow-ups:** notes and follow-up dates readable only by the counsellor role (not the Principal or admins); every read is logged without the text; the student is told a follow-up is set, never the note.
