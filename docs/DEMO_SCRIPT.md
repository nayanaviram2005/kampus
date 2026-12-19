# Six-minute demo

Fresh start (2 minutes before going on): `python -m app.seed --reset`, `python -m app.seed.activity --n 220`,
start the API and the web app. Open three browser windows: a phone-sized one (student), a wide one
(admin), and `/sms`. Sign-ins are in the README (password `demo-pass-2026`).

The story: **Sourav, a hosteller, has a broken fan, needs a day-out, and needs a certificate. The
warden and admin see it all without a single paper.**

| Time | Say | Do |
|---|---|---|
| 0:00 | "Three offices, three queues, one student walking between them. We put them in one place." | Show the student home on the phone window: active requests, week strip, dues. |
| 0:40 | **Complaint.** "Sourav reports the fan with a photo." | Student `2301289003`: Complaints, New, electrical, text, add a photo. Submit. Point out the reference and the due time. |
| 1:15 | "His roommate reports it too and does not create a second ticket." | Sign in a second student of the same room, file the same fault: shows "2 students reported this". |
| 1:45 | **Warden.** "The warden sees it in her queue, assigns an electrician." | Warden `TAT-WRD-0002`: queue, open the complaint, assign technician. Switch to technician `TAT-TEC-0001`, start, resolve with a note. |
| 2:30 | **Gate pass.** "Day-out for the evening. It goes straight to the warden." | Student: Gate, New day-out. Warden: queue shows waiting passes, tick two, **Approve selected**. |
| 3:15 | "The pass is a signed QR with no personal data in it." | Student shows QR. Guard `TAT-GRD-0001`, Scan: paste the token (or use the camera). Green "out". Scan a tampered token: red, with the reason. |
| 4:00 | **SMS.** "Half our students have a basic phone or no data." | Open `/sms`, pick Sourav's phone, send `STATUS`, `PASS 2`, `COMPLAIN plumbing tap leaking in bathroom`. Turn the gateway **off**, file something, turn it **on**, Run delivery: the message arrives late, not never. |
| 4:45 | **Certificate.** "Verified without phoning the office." | Student requests a bonafide; clerk `TAT-CLK-0001` takes and issues; student Downloads PDF; scan its QR (or open /verify): valid. Revoke it as admin: same QR now says revoked. |
| 5:30 | **Admin.** "What the principal actually needs." | Admin `TAT-ADM-0001` dashboard: ageing, deadline breaches, workload per technician, the repeat-issue heatmap (rooms where the same fault keeps coming back), notice reach. |
| 5:50 | Close. | "One engine, three workflows, every action audited, works offline and by SMS. Rollout plan and numbers are in the repo." |

## Extra scenes (about 4 more minutes)
| Scene | What to show |
|---|---|
| Money | Accounts `TAT-ACC-0001`, **Counter**: find the student, take a cash payment, open the receipt PDF, scan its QR on `/verify`. Reverse it as admin (a second person, with a reason). Student sees the receipt and the queue token ahead count. |
| Principal | Student asks for a *Bonafide (Principal, on letterhead)*; clerk takes it and sends for signature; Principal `TAT-PRN-0001` opens **Sign certificates**, ticks, signs; the PDF has the letterhead and signature block. A clerk or admin cannot sign it. |
| Day scholar | Day scholar `2301289001` requests *Leave early*; the proctor or admin decides (not a hostel warden). Admin announces a bus delay: only riders get the message. |
| Forum | Post in the forum, vote from a second account, watch it become **Needs a reply** at the threshold; admin gives the official reply. Moderators see the name behind an anonymous post; students do not. |
| Private route | Student uses **Report privately**; log in as admin and warden: they cannot find it. Grievance officer `TAT-GRV-0001` can. |
| Safety | Student sends an SOS: guard and warden see it, one tap to acknowledge, student sees "someone is coming". Warden takes roll call: only absentees with no pass are flagged. |

## If something goes wrong
* Login says too many attempts: wait a minute (limit is 10 per minute per address).
* Camera blocked: use the pasted-token box on the scan page.
* No photo on hand: any image from the desktop works; location data is stripped on upload.
* Gate pass refused as "after curfew": the demo day-out must end before curfew; choose a short one in the morning.

## Rehearsal checklist
- [ ] Fresh seed and activity loaded; all three windows open and signed in.
- [ ] One pass already approved so the QR is ready.
- [ ] Gateway switch is **on**.
- [ ] Browser zoom 100%, notifications silenced.

## Sections and exam backs scene (about 3 minutes)
1. Student 2301289002: More > Sections > Examination > Back papers. Tick MA101 and PH101, register (Rs 400), Pay at Accounts, Pay now on the demo bank page, then Back to exams: both subjects show Confirmed.
2. Admin Office: lost ID card request (Rs 100 charge). Show the digital ID card (More > My ID card).
3. Exam cell (T181028901): the Examination desk shows windows; Fees shows the editable rate table.
4. HR officer (T110528901) can complete a staff leave request but not their own.

Staff logins by section (password `demo-pass-2026`): exam cell T181028901, placement T201028901, tech admin T211128901, health T090928901, estates T110928901, stores T200920606, HR T110528901, student affairs T250528901, research T150628901, alumni T120628901.

## Working sections scene (about 4 minutes)
1. Student 2301289001: My day, then Hostel: ask to move to a free bed (room 299). Log in as admin (or the warden) and approve it; the student's room changes at once.
2. Health centre: book a slot, then the health centre login (T090928901) records the visit; the student sees only "rest advised".
3. Course feedback: rate four courses. Explain that the answers cannot be traced to the student and that results stay hidden until 5 students answer.
4. Share with a parent: create a link, open it in a private window, then close it and show it stops working.
5. Estates officer (T110928901) approves a hall booking and the clash check refuses an overlap. Stores officer (T200920606) issues stock and sees the low-stock warning.

## Student-life logins (password `demo-pass-2026`)
Student and club leader `2301289002`; faculty `T200128903` (timetable, assignments, attendance);
mess manager `TAT-MSM-0001`; librarian `TAT-CLK-0004`; admin `TAT-ADM-0001`. Try: faculty posts a
"class cancelled" notice, the student sees it in Timetable and Calendar; student asks medical leave,
proctor `T200128904` approves, attendance shows L.

## More working sections (about 4 minutes)
1. Faculty `T200128903`: Research, record a paper. Research cell `T150628901` verifies it (the faculty member cannot verify their own).
2. Placement officer `T201028901`: open a drive, add rounds, mark a student through each round; the student sees the rounds and a message at each step.
3. Student affairs `T250528901`: create an NSS programme, enrol a student, log hours; the student is told at the certificate target.
4. HR `T110528901`: Leave balance, Who is away, then Staff service books: add a promotion line for a staff member.
5. Exam cell: select two Grace marks requests and decline both at once with a reason; download the queue as CSV. The student sends a declined request again from the section page.
6. On the sign-in page: "Ask us a question" works without an account; the Admin Office answers it.
7. My profile: switch on larger text.

## Even more working sections (about 5 minutes)
1. Sign-in page, "Apply for admission": apply for CSE with a rank, note the reference. Admin `TAT-ADM-0001`: Admissions pipeline, move it to documents checked, then offered. The applicant's "Check my application" shows each step.
2. Student `2301289002`: Academics, Project or thesis: propose a project to faculty `T200128903`, who approves it, comments, and later gives marks after the student submits a report link.
3. Faculty `T200128903`: Lab slots, open a slot with 20 seats; the student takes a seat; after the start time the teacher marks attendance.
4. Security guard `TAT-GRD-0001`: Incident register, log a high-severity incident; the Principal's College overview shows it as waiting. A warden or admin closes it with a note.
5. Estates `T110928901`: Upkeep schedule, add "Fire extinguisher check" every 180 days, mark it done; the next due date moves forward.
6. Placement `T201028901`: mark a student selected, record the offer (package); the student accepts in "My job offers"; Offers and statistics shows placed, highest, average and median.
7. Welfare: record a support plan (scribe, extra time) with a private note; the exam cell sees only the codes on the seating plan; the student sees their own plan without the note.
8. Student affairs: when the hours target is reached, the student opens the NSS or NCC certificate and anyone can scan its code at `/verify/...`.
9. Alumni `T120628901`: open a Convocation; a passed-out student registers with a gown size and guests; download the CSV.
10. Lend my duties: a clerk lends a role to a colleague for a week; the colleague sees the new pages at once, and the loan ends by itself (or either side ends it).
11. Accounts: a student asks for 10 more days on a fee; accounts approves and the due date moves.
12. Academics: when a teacher is on approved leave, the HoD opens Substitute teachers and picks a free colleague for each class; the class timetable shows the cover.

## 13. Closing the loose ends (3 minutes)
1. **Discipline.** As the admin, record a warning for a student; sign in as that student, open *Discipline*, and appeal it. The admin who recorded it cannot decide the appeal; another officer can.
2. **Purchase order.** Stores > Vendors, tenders and budgets: set a department budget, add two vendors, open a tender, add two quotes, award the cheaper one. A purchase order appears. Mark it received, then show that the same person cannot pay it; accounts pays against a matching invoice.
3. **Two-factor.** Profile > Two-factor sign-in > Set up. Note the one-time recovery codes. Sign out; the login screen now asks for a code; a recovery code works once.
4. **Staff leaving.** Admin Office > Staff leaving: pick a colleague, see what needs handing over, name an heir; their sessions end at once.
5. **Bulk desk.** In any section queue tick several requests, write a message and Complete all.
