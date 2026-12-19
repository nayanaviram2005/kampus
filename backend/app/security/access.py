# ruff: noqa: E501
"""The access policy of every endpoint, in one table, enforced for all of them by one dependency.

A route is listed here with who may call it:
  "public"         no sign-in (login, the QR verify page, signed webhooks, guardian links)
  "authenticated"  any signed-in person, even before the first password change
  a permission     one or more names from `rbac.PERMISSIONS`, joined with "|" (any of them)

A route that is missing from this table is refused (fail closed), and a test fails until it is
added, so a new endpoint can never ship without someone deciding who may use it. Endpoints that
both students and staff use are listed with every role that may reach them; what each person
then sees is narrowed by the object-level rules in the services (own record, own hostel, own
department...). Where "not found" is the right answer to an outsider (private reports), the route
is open to every signed-in person and the service answers 404.
"""

from fastapi import Depends, HTTPException, Request

from app.api.deps import bearer, get_session, resolve_principal
from app.security import rbac

PUBLIC, AUTHED = "public", "authenticated"

_P: dict[str, str] = {}


def _add(method: str, who: str, *paths: str) -> None:
    for path in paths:
        _P[f"{method} {path}"] = who


def _g(who: str, *paths: str) -> None:
    _add("GET", who, *paths)


def _p(who: str, *paths: str) -> None:
    _add("POST", who, *paths)


def _put(who: str, *paths: str) -> None:
    _add("PUT", who, *paths)


# ---- open
_g(PUBLIC, "/api/health", "/api/health/db", "/api/verify/{code}", "/api/guardian-consent/{token}",
   "/api/dev/sms", "/api/dev/students", "/api/openapi.json", "/api/docs", "/docs/oauth2-redirect")  # fmt: skip
_p(PUBLIC, "/api/auth/login", "/api/auth/activate", "/api/guardian-consent/{token}",
   "/api/dev/sms/gateway", "/api/dev/tick", "/api/sms/inbound", "/api/payments/webhook",
   "/api/dev/pay/{intent_id}")  # fmt: skip
_g(AUTHED, "/api/auth/me")
_p(AUTHED, "/api/auth/password", "/api/auth/logout")

# ---- everyone who is signed in (data filtered per person)
_g("self", "/api/students/{registration_no}", "/api/staff/{staff_code}", "/api/notifications",
   "/api/notices", "/api/notices/{notice_id}", "/api/me/summary", "/api/dues", "/api/me/permissions",
   "/api/help", "/api/transport", "/api/grievances", "/api/grievances/{reference}")  # fmt: skip
_p("self", "/api/notifications/{notification_id}/read", "/api/notifications/{notification_id}/acted",
   "/api/notices/{notice_id}/acknowledge", "/api/grievances/{reference}/actions")  # fmt: skip

# ---- complaints, gate, visitors, safety
C = "complaint.create|complaint.manage|complaint.work"
_p("complaint.create|complaint.manage", "/api/complaints")
# reads: open to every signed-in person; the service returns only what they may see (empty / 404)
_g(
    "self",
    "/api/complaints",
    "/api/complaints/{reference}",
    "/api/complaints/{reference}/photos/{photo_id}",
)
_p(C, "/api/complaints/{reference}/photos", "/api/complaints/{reference}/actions")
_g("complaint.manage", "/api/complaints/staff/technicians/{category}")
G = "gatepass.request|gatepass.decide"
_p(G, "/api/gatepasses", "/api/gatepasses/{reference}/actions")
_g("self", "/api/gatepasses", "/api/gatepasses/{reference}")
_p("gatepass.decide", "/api/gatepasses/bulk-approve")
_p("gatepass.scan", "/api/gate/scan")
_p("visitor.gate", "/api/visitors/gate")
_p("visitor.host", "/api/visitors")
_g("visitor.host|visitor.gate", "/api/visitors")
_p("sos.raise", "/api/sos")
_g("sos.raise|sos.respond", "/api/sos")
_p("sos.respond", "/api/sos/{alert_id}/actions")
_g("rollcall.take", "/api/rollcall", "/api/rollcall/{hostel_id}")
_p("rollcall.take", "/api/rollcall")

# ---- certificates
CERT = "certificate.request|certificate.process|certificate.sign"
_p("certificate.request", "/api/certificates")
_g("self", "/api/certificates", "/api/certificates/{reference}", "/api/certificates/{reference}/document",
   "/api/certificates/{reference}/pdf")  # fmt: skip
_p(CERT, "/api/certificates/{reference}/actions")
_g("certificate.sign", "/api/certificates/to-sign")
_p("certificate.sign", "/api/certificates/sign-batch")

# ---- notices
_p("notice.publish", "/api/notices/preview", "/api/notices", "/api/notices/{notice_id}/publish",
   "/api/notices/{notice_id}/withdraw", "/api/notices/{notice_id}/remind")  # fmt: skip
_g("notice.publish", "/api/notices/sent")
_g("self", "/api/notices/{notice_id}/stats", "/api/notices/{notice_id}/unread")  # 404 unless yours

# ---- money
_g("fees.self", "/api/fees", "/api/fees/intents/{intent_id}", "/api/queue/mine")
_p(
    "fees.self",
    "/api/fees/pay",
    "/api/queue/tokens",
    "/api/queue/tokens/{token_id}/cancel",
    "/api/finance",
)
_g("fees.self|fees.counter", "/api/receipts/{receipt_no}/pdf")
_g("fees.self|finance.decide|fees.counter", "/api/finance", "/api/finance/{reference}")
_p("fees.self|finance.decide|fees.counter", "/api/finance/{reference}/actions")
_g(
    "fees.counter",
    "/api/queue/board",
    "/api/counter/student/{registration_no}",
    "/api/counter/daybook",
)
_p("fees.counter", "/api/queue/next", "/api/queue/tokens/{token_id}/finish", "/api/counter/payments",
   "/api/counter/scholarships", "/api/scholarships/{scholarship_id}/status")  # fmt: skip
_p("fees.reverse", "/api/counter/payments/{receipt_no}/reverse")

# ---- transport, residence
_p("transport.ride", "/api/transport/ride", "/api/transport/leave")
_p("transport.manage", "/api/transport/routes", "/api/transport/routes/{route_id}/delay")
_p("residence.change", "/api/students/{registration_no}/residence")

# ---- forum and private reports
F = "forum.post|forum.reply|forum.moderate"
_g(F, "/api/forum", "/api/forum/similar", "/api/forum/{post_id}")
_p("forum.post", "/api/forum", "/api/forum/{post_id}/vote", "/api/forum/{post_id}/resolve",
   "/api/forum/{post_id}/report")  # fmt: skip
_p("forum.post|forum.reply", "/api/forum/{post_id}/comments")
_p("forum.reply", "/api/forum/{post_id}/reply")
_g("forum.moderate", "/api/forum/reports")
_p("forum.moderate", "/api/forum/{post_id}/moderate")
_p("grievance.file", "/api/grievances")

# ---- privacy
_g("privacy.self", "/api/privacy", "/api/privacy/export")
_p("privacy.self", "/api/privacy/consent", "/api/privacy/request")
_g("access_log.view", "/api/access-log")

# ---- admin
_g("admin.roles", "/api/admin/rbac", "/api/admin/staff")
_p("admin.roles", "/api/admin/staff/{code}/roles", "/api/admin/staff/{code}/roles/{role_id}/revoke")
_g("dashboard.view", "/api/dashboard")

# ---- academics: attendance and marks
TEACH = "attendance.mark|marks.enter|academics.setup|attendance.view_all"
_g("academics.setup", "/api/academics/setup")
_p("academics.setup", "/api/academics/subjects", "/api/academics/teachings")
_g(TEACH, "/api/academics/teachings", "/api/academics/teachings/{teaching_id}/sheet",
   "/api/academics/teachings/{teaching_id}/log",
   "/api/academics/teachings/{teaching_id}/components", "/api/academics/components/{component_id}")  # fmt: skip
_p("attendance.mark|academics.setup", "/api/academics/teachings/{teaching_id}/attendance",
   "/api/academics/teachings/{teaching_id}/attendance/csv")  # fmt: skip
_p("marks.enter|academics.setup", "/api/academics/teachings/{teaching_id}/components",
   "/api/academics/components/{component_id}/marks",
   "/api/academics/components/{component_id}/marks/csv")  # fmt: skip
_p("marks.enter|marks.publish", "/api/academics/components/{component_id}/publish")
_g("academics.self", "/api/me/attendance", "/api/me/marks")

# ---- clubs: staff run them through the admin, students lead them through ClubLeader (object-level)
_g("self", "/api/clubs", "/api/clubs/feed", "/api/clubs/{club_id}/leaders",
   "/api/clubs/{club_id}/forms", "/api/clubs/posts/{post_id}/signups",
   "/api/clubs/posts/{post_id}/signups.csv")  # fmt: skip
_p("club.manage", "/api/clubs", "/api/clubs/{club_id}/leaders")
_p("self", "/api/clubs/{club_id}/follow", "/api/clubs/{club_id}/forms",
   "/api/clubs/{club_id}/posts", "/api/clubs/posts/{post_id}/close",
   "/api/clubs/posts/{post_id}/signup", "/api/clubs/posts/{post_id}/withdraw",
   "/api/clubs/signups/{signup_id}/decide")  # fmt: skip

# ---- learning: timetable, class notices, assignments, exams, results, calendar
TEACH2 = "class.teach|academics.setup"
_g("learn.self|class.teach", "/api/timetable", "/api/class-notices")
_p(TEACH2, "/api/academics/teachings/{teaching_id}/timetable", "/api/academics/teachings/{teaching_id}/notices",
   "/api/academics/teachings/{teaching_id}/assignments", "/api/assignments/{assignment_id}/grade")  # fmt: skip
_g(
    "class.teach",
    "/api/academics/teachings/{teaching_id}/assignments",
    "/api/assignments/{assignment_id}/submissions",
)
_g(
    "learn.self",
    "/api/assignments",
    "/api/exams",
    "/api/exams/{exam_id}/hall-ticket",
    "/api/me/results",
    "/api/calendar",
)
_p("learn.self", "/api/assignments/{assignment_id}/submit", "/api/exams/{exam_id}/register")
_g("exam.verify", "/api/exams/verify/{code}")
_g("exam.manage", "/api/exam-admin", "/api/exam-admin/{exam_id}")
_p("exam.manage", "/api/exam-admin", "/api/exam-admin/{exam_id}/papers", "/api/exam-admin/{exam_id}/status",
   "/api/exam-admin/{exam_id}/override")  # fmt: skip

# ---- leave
_p("leave.request", "/api/leave")
_g("leave.request|leave.decide", "/api/leave", "/api/leave/{reference}")
_p("leave.request|leave.decide", "/api/leave/{reference}/actions")

# ---- mess
_g("mess.self|mess.manage", "/api/mess")
_g("mess.manage", "/api/mess/list", "/api/mess/feedback")
_p("mess.manage", "/api/mess/{mess_id}/menu", "/api/mess/rebates/{rebate_id}/decide")
_p("mess.self", "/api/mess/feedback", "/api/mess/rebates", "/api/mess/rebates/{rebate_id}/withdraw")
_g("mess.self|mess.manage", "/api/mess/rebates")

# ---- library
_g("self", "/api/library/books")
_g("library.self", "/api/library/mine")
_p("library.self", "/api/library/books/{book_id}/hold", "/api/library/loans/{loan_id}/renew")
_g("library.run", "/api/library/desk/{registration_no}")
_p("library.run", "/api/library/books", "/api/library/issue", "/api/library/loans/{loan_id}/return",
   "/api/library/loans/{loan_id}/fine-paid")  # fmt: skip

# ---- lost and found (anyone signed in; the service decides who may close or see a claimant)
_g("self", "/api/lost-found")
_p(
    "self",
    "/api/lost-found",
    "/api/lost-found/{item_id}/claim",
    "/api/lost-found/{item_id}/resolve",
)

# ---- placements and internships
_g("learn.self|placement.manage", "/api/opportunities")
_p(
    "placement.manage",
    "/api/opportunities",
    "/api/opportunities/{opp_id}/close",
    "/api/opportunities/{opp_id}/decide",
)
_g(
    "placement.manage",
    "/api/opportunities/{opp_id}/applicants",
    "/api/opportunities/{opp_id}/applicants.csv",
)
_p("learn.self", "/api/opportunities/{opp_id}/apply", "/api/opportunities/{opp_id}/withdraw")

# ---- sections: the hub, the service desk, charges, Examination, rates, Admin-Tech
_g("self", "/api/sections", "/api/sections/{key}")
_g("section.work", "/api/sections/{key}/queue")
_p("service.request|section.work", "/api/service/{type_key}", "/api/service/{req_id}/cancel", "/api/service/{req_id}/reply")
_g("service.request|section.work", "/api/service")
_p("section.work", "/api/service/{req_id}/act", "/api/sections/{key}/bulk")
_p("service.request|section.work", "/api/service/{req_id}/reapply")
_g("section.work", "/api/sections/{key}/queue.csv")
_g("charges.self", "/api/charges", "/api/charges/{charge_id}")
_p("charges.self", "/api/charges/{charge_id}/pay")
_g("fees.counter", "/api/counter/charges/{registration_no}")
_p("fees.counter", "/api/counter/charges/pay")
_g("self", "/api/rates")
_p("rates.manage", "/api/rates")
_g("learn.self", "/api/exam-section", "/api/exam-section/recheck-subjects")
_p("learn.self", "/api/exam-section/backs", "/api/exam-section/backs/{reg_id}/cancel",
   "/api/exam-section/rechecks", "/api/exam-section/rechecks/{charge_id}/cancel")  # fmt: skip
_g("exam.cell", "/api/exam-cell/windows", "/api/exam-cell/backs/{window_id}", "/api/exam-cell/backs/{window_id}/csv",
   "/api/exam-cell/rechecks")  # fmt: skip
_p("exam.cell", "/api/exam-cell/windows", "/api/exam-cell/windows/{window_id}/close",
   "/api/exam-cell/backs/registrations/{reg_id}/result", "/api/exam-cell/backlogs",
   "/api/exam-cell/rechecks/{request_id}/result", "/api/exam-cell/rechecks/{request_id}/copy-ready")  # fmt: skip
_g("tech.admin", "/api/system")
_p("tech.admin", "/api/system/verify-audit")

# ---- quality of life: ID card, documents wallet, search, section notices
_g("self", "/api/me/id-card", "/api/me/wallet", "/api/search")
_g("section.work", "/api/id/verify/{code}")
_g("self", "/api/sections/{key}/notices")
_p("section.work", "/api/sections/{key}/notices")

# ---- working sections
_g("student.life", "/api/my-day", "/api/me/reminders", "/api/hostel/me", "/api/hostel/free-beds", "/api/feedback/mine", "/api/parent-links")
_p("student.life", "/api/me/reminders", "/api/hostel/changes", "/api/hostel/changes/{rid}/cancel", "/api/hostel/changes/{rid}/consent", "/api/feedback/{round_id}/submit", "/api/parent-links", "/api/parent-links/{pid}/revoke")
_g("hostel.manage", "/api/hostel/queue")
_p("hostel.manage", "/api/hostel/changes/{rid}/decide")
_g("self", "/api/venues", "/api/venues/{venue_id}/schedule", "/api/bookings", "/api/alumni", "/api/health-centre/slots", "/api/health-centre/mine")
_p("self", "/api/bookings", "/api/bookings/{bid}/cancel", "/api/health-centre/slots/{slot_id}/book", "/api/health-centre/slots/{slot_id}/cancel")
_p("venue.manage", "/api/venues", "/api/bookings/{bid}/decide")
_g("venue.manage", "/api/bookings/queue")
_g("stores.manage", "/api/stores/items", "/api/stores/items/{item_id}/history", "/api/stores/export.csv", "/api/stores/assets")
_p("stores.manage", "/api/stores/items", "/api/stores/items/{item_id}/move", "/api/stores/assets/{tag}")
_g("health.care", "/api/health-centre/today")
_p("health.care", "/api/health-centre/slots", "/api/health-centre/slots/{slot_id}/record")
_p("alumni.manage", "/api/alumni", "/api/convocations")
_g("alumni.manage", "/api/convocations/{cid}/report.csv")
_g("self", "/api/convocations", "/api/directory")
_p("section.work", "/api/counselling/notes", "/api/counselling/notes/{nid}/done")
_g("section.work", "/api/counselling/due", "/api/counselling/student/{registration_no}")
_g("section.work", "/api/delegations", "/api/delegations/live")
_p("section.work", "/api/delegations", "/api/delegations/{did}/revoke")
_g("section.work", "/api/procurement/orders", "/api/procurement/budgets", "/api/procurement/budgets/{code}", "/api/procurement/vendors", "/api/procurement/tenders")
_p("section.work", "/api/procurement/orders/{po_id}/receive", "/api/procurement/orders/{po_id}/pay", "/api/procurement/orders/{po_id}/cancel", "/api/procurement/budgets", "/api/procurement/vendors", "/api/procurement/vendors/{vid}/retire", "/api/procurement/tenders", "/api/procurement/tenders/{tid}/quotes", "/api/procurement/tenders/{tid}/award", "/api/procurement/tenders/{tid}/cancel", "/api/procurement/spend")
_g("section.work", "/api/hr/offboard/{code}", "/api/university/colleges", "/api/admin/duplicate-students", "/api/discipline/appeals", "/api/discipline/student/{reg}", "/api/students/{reg}/local-guardian")
_p("section.work", "/api/discipline", "/api/discipline/{did}/decide")
_g("self", "/api/discipline/mine", "/api/me/local-guardian")
_put("self", "/api/me/local-guardian")
_p("self", "/api/discipline/{did}/appeal")
_p(AUTHED, "/api/auth/me/2fa/start", "/api/auth/me/2fa/confirm", "/api/auth/me/2fa/off", "/api/auth/me/2fa/recovery")
_p("section.work", "/api/auth/admin/staff/{code}/2fa-reset", "/api/hr/offboard/{code}")
_g(AUTHED, "/api/auth/me/2fa")
_g("self", "/api/staff-today", "/api/reading/rooms", "/api/reading/mine")
_p("self", "/api/reading/book", "/api/reading/{bid}/cancel")
_p("section.work", "/api/reading/rooms")
_g("section.work", "/api/overview", "/api/cover/needed", "/api/cover/free")
_p("section.work", "/api/cover", "/api/cover/{sid}/remove")
_g("self", "/api/offers/mine", "/api/placement/profile")
_put("self", "/api/placement/profile")
_p("self", "/api/offers/{oid}/answer")
_g("section.work", "/api/offers/stats", "/api/offers/report.csv")
_p("section.work", "/api/offers")
_g("section.work", "/api/maintenance", "/api/maintenance/{tid}/history")
_p("section.work", "/api/maintenance", "/api/maintenance/{tid}/done", "/api/maintenance/{tid}/retire")
_g("section.work", "/api/incidents", "/api/incidents/report.csv")
_p("section.work", "/api/incidents", "/api/incidents/{iid}/close")
_g("self", "/api/support/mine", "/api/labs/slots", "/api/labs/mine", "/api/labs/slots/{sid}/roster")
_p("self", "/api/labs/slots", "/api/labs/slots/{sid}/signup", "/api/labs/slots/{sid}/leave", "/api/labs/slots/{sid}/attendance", "/api/labs/slots/{sid}/cancel")
_g("section.work", "/api/support/plans")
_p("section.work", "/api/support/plans", "/api/support/plans/{registration_no}/end")
_g("self", "/api/projects/guides", "/api/projects/mine", "/api/projects/guiding", "/api/projects/{pid}")
_p("self", "/api/projects", "/api/projects/{pid}/decide", "/api/projects/{pid}/log", "/api/projects/{pid}/submit", "/api/projects/{pid}/evaluate", "/api/projects/{pid}/withdraw")
_p("self", "/api/convocations/{cid}/register", "/api/convocations/{cid}/withdraw")
_g("alumni.manage", "/api/alumni/export.csv")
_p("feedback.manage", "/api/feedback/rounds")
_g("feedback.view", "/api/feedback/rounds", "/api/feedback/rounds/{round_id}/results")
_p("exam.cell", "/api/exam-cell/papers/{paper_id}/seating", "/api/exam-cell/papers/{paper_id}/duties", "/api/exam-cell/papers/{paper_id}/duties/auto")
_g("exam.cell", "/api/exam-cell/papers/{paper_id}/plan")
_g("student.life", "/api/me/seats")
_g("section.work", "/api/me/duties")
_g("self", "/api/electives")
_p("electives.manage", "/api/electives")
_g("electives.manage", "/api/electives/{oid}/roster.csv")
_p("student.life", "/api/electives/{oid}/enrol", "/api/electives/{oid}/drop")
_g("section.work", "/api/me/leave-balance", "/api/research/mine")
_p("section.work", "/api/research/publications")
_g("hr.manage", "/api/hr/balance/{staff_code}", "/api/hr/away", "/api/hr/service-book/{staff_code}")
_p("hr.manage", "/api/hr/service-book/{staff_code}")
_g("section.work", "/api/me/service-book", "/api/me/payslips")
_p("hr.manage", "/api/hr/payslips/{staff_code}")
_g("hr.manage", "/api/hr/payslips.csv")
_g("research.manage", "/api/research/publications", "/api/research/report.csv")
_p("research.manage", "/api/research/publications/{pid}/decide")
_g("learn.self|placement.manage", "/api/opportunities/{opp_id}/rounds")
_p("placement.manage", "/api/opportunities/{opp_id}/rounds", "/api/opportunities/{opp_id}/rounds/{round_id}/results")
_g("self", "/api/activities")
_g("student.life", "/api/activities/{pid}/certificate")
_p("activities.manage", "/api/activities", "/api/activities/{pid}/hours")
_g("activities.manage", "/api/activities/{pid}/roster")
_p("student.life", "/api/activities/{pid}/enrol", "/api/activities/{pid}/withdraw")
_g("self", "/api/subjects/{sid}/syllabus")
_put("self", "/api/subjects/{sid}/syllabus")  # the service checks HoD, exam cell or admin
_g("section.work", "/api/appraisal/mine", "/api/appraisal/waiting")
_put("section.work", "/api/appraisal/mine")
_p("section.work", "/api/appraisal/{aid}/review")
_p(PUBLIC, "/api/enquiries", "/api/admissions/apply", "/api/admissions/withdraw")
_g(PUBLIC, "/api/admissions/branches", "/api/admissions/status")
_g("section.work", "/api/admissions/pipeline", "/api/admissions/report.csv")
_p("section.work", "/api/admissions/{aid}/move")
_g(PUBLIC, "/api/enquiries/status")
_g("section.work", "/api/enquiries")
_p("section.work", "/api/enquiries/{eid}/answer")
_g(PUBLIC, "/api/parent-view/{secret}")

POLICY = _P


def policy_for(method: str, path: str) -> str | None:
    return POLICY.get(f"{method} {path}")


_CREDS, _SESSION = Depends(bearer), Depends(get_session, scope="function")


def enforce(request: Request, creds=_CREDS, session=_SESSION) -> None:
    """Runs before every endpoint. Resolves who is calling once and checks their role."""
    route = request.scope.get("route")
    path = getattr(route, "path", None)
    if path is None:
        return  # no route matched: the router answers 404
    rule = policy_for(request.method, path)
    if rule is None:
        raise HTTPException(403, "no access policy is defined for this endpoint")
    if rule == PUBLIC:
        return
    who = resolve_principal(creds, session)
    request.state.principal = who
    if rule == AUTHED:
        return
    if who.must_change_password:
        raise HTTPException(403, "password change required")
    if who.must_enroll_2fa:
        raise HTTPException(403, "two-factor setup required")
    if not any(rbac.can(who, perm) for perm in rule.split("|")):
        raise HTTPException(403, "your role does not allow this")
