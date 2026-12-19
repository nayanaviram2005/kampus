# Adoption note

Software that nobody uses fixes nothing. This is how a college could roll KAMPUS out, who has to
do what, and what we expect to go wrong.

## Principle: replace the queue, not the people

The warden still approves. The clerk still issues. The change is that the request, the decision and
the record are in one place, so the student stops walking between three offices to learn "where is my
paper". Nobody's authority moves; their paperwork does.

## Rollout in four steps

| Weeks | Who | What | Done when |
|---|---|---|---|
| 0 | Registrar | Load students with `app.importer` from admission records; load staff, hostels, rooms | Count in the system matches the admission register |
| 1 | One hostel, its warden, 100 students | Hostel complaints only. The warden uses the queue; technicians get assignments | 80% of that hostel's complaints arrive through the app |
| 3 | Same hostel plus the gate | Gate passes with QR; guards use the scanner; paper register kept in parallel for two weeks | Paper register and system agree for 10 days |
| 6 | All hostels, clerk, HoDs | Certificates and notices; paper stops | Clerk's daily counter is empty at 5 pm |

Pilot one hostel first because a warden is a single accountable person with a short feedback loop.

## Who trains whom (30 minutes each, in person)

* **Wardens and clerks**: the queue, approve/reject with a note, bulk approve, filing on behalf of a student
  at their desk. They are the ones who decide whether this lives.
* **Guards**: one task only, scan the QR. Practise with a good pass, an expired one and a forged one
  and see the three different answers.
* **Students**: a two-minute demo in the hostel common room, a poster with the QR to open the app, and the
  SMS command card for feature phones.
* **Technicians**: how a job is assigned to them and how to mark it done with a note.

## People who will not use the app

| Group | How they are still covered |
|---|---|
| Feature-phone students | SMS commands (`STATUS`, `PASS 2`, `COMPLAIN ...`) recognised by their registered mobile |
| Students without data left | Lite mode, offline queue; SMS works with no data at all |
| Students who lose or break the phone | The warden files on their behalf at the desk; the audit trail records who filed it |
| Guardians with basic phones | The consent request is an SMS with a link that opens a one-tap page; the warden can decide when the guardian cannot be reached, and must say why |
| Staff who dislike screens | Warden may keep approving by walking the queue on a shared tablet; bulk approve clears a morning's passes in a tap |

## Risks and what we do

| Risk | Mitigation |
|---|---|
| Students never log in again after the first week | Notices and status changes arrive as SMS, so the app is where you go to act, not to check |
| Wardens approve everything blindly to clear the queue | The audit chain records every decision and who made it, so a pattern of blanket approvals can be found and discussed |
| Guard's phone dies at the gate | Guards fall back to the paper register for that shift; scans can be entered after, the pass stays valid |
| Wrong data loaded from old records | Import is check-first; the registrar reviews the skipped-row list; nothing is overwritten |
| SMS gateway outage | Messages wait in the outbox and retry; the dashboard shows queued and failed counts |
| Privacy concern from parents | Only validity of a certificate is public; photos strip location; the restricted student table is role-gated |

## Measuring whether it worked

Taken straight from the dashboard, compared with the month before the pilot:

* median hours from complaint to resolution, and the share past deadline
* share of gate passes decided within the same day
* certificate turnaround in days
* notices: delivered, read and acted-on percentages
* repeat issues: rooms with the same fault more than once in 90 days (falls if fixes are real)

## Cost

One small server (4 GB RAM is enough for this college's size, see `docs/LOAD_TEST.md`), a domain with a
certificate, and an SMS gateway account billed per message. No per-student licence.
