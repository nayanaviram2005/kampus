# ruff: noqa: E501
"""The working sections: hostel, venues, stores, health, alumni, feedback, parent view, my day."""

from datetime import date, datetime

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import client_key, get_session, settled_principal
from app.engine import requests as eng
from app.security.principal import Principal
from app.security.ratelimit import RateLimiter
from app.services import (
    activities,
    admissions,
    alumni,
    appraisal,
    convocation,
    counselling,
    delegation,
    directory,
    discipline,
    duplicates,
    electives,
    enquiries,
    feedback,
    health,
    hostel,
    hr,
    incidents,
    labs,
    maintenance,
    myday,
    offboarding,
    offers,
    overview,
    parent,
    payslips,
    placement_profile,
    placement_rounds,
    procurement,
    projects,
    reading,
    research,
    seating,
    servicebook,
    staffday,
    stores,
    substitution,
    support,
    syllabus,
    university,
    venues,
)

router = APIRouter(tags=["ops"])
_WHO, _DB = Depends(settled_principal), Depends(get_session, scope="function")


def _run(fn, *a, **kw):
    try:
        return fn(*a, **kw)
    except eng.EngineError as exc:
        code = 404 if str(exc) == "not found" else 403 if isinstance(exc, eng.NotAllowed) else 422
        raise HTTPException(code, str(exc)) from None


# ---------------------------------------------------------------- my day, reminders


@router.get("/api/my-day")
def my_day(who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(myday.my_day, session, who)


class RemindIn(BaseModel):
    sms_also: bool


@router.get("/api/me/reminders")
def get_reminders(who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(myday.reminders, session, who)


@router.post("/api/me/reminders")
def set_reminders(body: RemindIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(myday.set_reminders, session, who, body.sms_also)


# ---------------------------------------------------------------- hostel


class ChangeIn(BaseModel):
    kind: str
    bed_id: int | None = None
    swap_with: str | None = None
    reason: str = Field(max_length=300)


class DecideIn(BaseModel):
    approve: bool
    note: str = Field("", max_length=300)


class ConsentIn(BaseModel):
    accept: bool


@router.get("/api/hostel/me")
def hostel_me(who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(hostel.my_room, session, who)


@router.get("/api/hostel/free-beds")
def hostel_free(who: Principal = _WHO, session: Session = _DB) -> dict:
    return {"items": _run(hostel.free_beds, session, who)}


@router.post("/api/hostel/changes", status_code=201)
def hostel_change(body: ChangeIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(hostel.request_change, session, who, kind=body.kind, bed_id=body.bed_id, swap_reg=body.swap_with, reason=body.reason)


@router.post("/api/hostel/changes/{rid}/cancel")
def hostel_cancel(rid: int, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(hostel.cancel, session, who, rid)


@router.post("/api/hostel/changes/{rid}/consent")
def hostel_consent(rid: int, body: ConsentIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(hostel.consent, session, who, rid, body.accept)


@router.get("/api/hostel/queue")
def hostel_queue(who: Principal = _WHO, session: Session = _DB) -> dict:
    return {"items": _run(hostel.queue, session, who), "occupancy": _run(hostel.occupancy, session, who)}


@router.post("/api/hostel/changes/{rid}/decide")
def hostel_decide(rid: int, body: DecideIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(hostel.decide, session, who, rid, body.approve, body.note)


# ---------------------------------------------------------------- venues


class VenueIn(BaseModel):
    name: str = Field(max_length=80)
    kind: str = "hall"
    capacity: int = Field(30, ge=1, le=5000)


class BookIn(BaseModel):
    venue_id: int
    starts_at: datetime
    ends_at: datetime
    purpose: str = Field(max_length=200)
    attendees: int = Field(1, ge=1)
    club_id: int | None = None


@router.get("/api/venues")
def venue_list(who: Principal = _WHO, session: Session = _DB) -> dict:
    return {"items": venues.venues(session)}


@router.post("/api/venues", status_code=201)
def venue_add(body: VenueIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(venues.add_venue, session, who, body.name, body.kind, body.capacity)


@router.get("/api/venues/{venue_id}/schedule")
def venue_schedule(venue_id: int, day: date | None = None, who: Principal = _WHO, session: Session = _DB) -> dict:
    return {"items": venues.schedule(session, venue_id, day or date.today())}


@router.post("/api/bookings", status_code=201)
def booking_make(body: BookIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(venues.book, session, who, venue_id=body.venue_id, starts_at=body.starts_at, ends_at=body.ends_at, purpose=body.purpose, attendees=body.attendees, club_id=body.club_id)


@router.get("/api/bookings")
def booking_mine(who: Principal = _WHO, session: Session = _DB) -> dict:
    return {"items": venues.mine(session, who)}


@router.post("/api/bookings/{bid}/cancel")
def booking_cancel(bid: int, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(venues.cancel, session, who, bid)


@router.get("/api/bookings/queue")
def booking_queue(who: Principal = _WHO, session: Session = _DB) -> dict:
    return {"items": _run(venues.queue, session, who)}


@router.post("/api/bookings/{bid}/decide")
def booking_decide(bid: int, body: DecideIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(venues.decide, session, who, bid, body.approve, body.note)


# ---------------------------------------------------------------- stores


class ItemIn(BaseModel):
    name: str = Field(max_length=100)
    unit: str = Field("pcs", max_length=12)
    quantity: int = Field(0, ge=0)
    reorder_level: int = Field(0, ge=0)
    location: str | None = Field(None, max_length=80)


class MoveIn(BaseModel):
    change: int
    reason: str = Field(max_length=160)
    for_staff: str | None = None


class AssetIn(BaseModel):
    status: str


@router.get("/api/stores/items")
def stock_items(low: bool = False, who: Principal = _WHO, session: Session = _DB) -> dict:
    return {"items": _run(stores.items, session, who, low)}


@router.post("/api/stores/items", status_code=201)
def stock_add(body: ItemIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(stores.add_item, session, who, body.name, body.unit, body.quantity, body.reorder_level, body.location)


@router.post("/api/stores/items/{item_id}/move")
def stock_move(item_id: int, body: MoveIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(stores.adjust, session, who, item_id, body.change, body.reason, body.for_staff)


@router.get("/api/stores/items/{item_id}/history")
def stock_history(item_id: int, who: Principal = _WHO, session: Session = _DB) -> dict:
    return {"items": _run(stores.history, session, who, item_id)}


@router.get("/api/stores/export.csv")
def stock_csv(who: Principal = _WHO, session: Session = _DB) -> Response:
    return Response(_run(stores.csv_export, session, who), media_type="text/csv", headers={"Content-Disposition": 'attachment; filename="stock.csv"'})


@router.get("/api/stores/assets")
def asset_list(status: str | None = None, who: Principal = _WHO, session: Session = _DB) -> dict:
    return {"items": _run(stores.assets, session, who, status)}


@router.post("/api/stores/assets/{tag}")
def asset_set(tag: str, body: AssetIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(stores.set_asset_status, session, who, tag, body.status)


# ---------------------------------------------------------------- health and counselling


class SlotsIn(BaseModel):
    kind: str
    day: date
    start_hour: int = Field(ge=6, le=21)
    end_hour: int = Field(ge=7, le=22)
    minutes: int = 15


class BookSlotIn(BaseModel):
    concern: str = Field("", max_length=300)


class RecordIn(BaseModel):
    outcome: str = "done"
    note: str = Field("", max_length=3000)
    rest_days: int = Field(0, ge=0, le=14)


@router.get("/api/health-centre/slots")
def health_slots(kind: str = "health", who: Principal = _WHO, session: Session = _DB) -> dict:
    if kind not in health.KINDS:
        raise HTTPException(422, "kind must be health or counselling")
    return {"items": health.open_slots(session, kind)}


@router.post("/api/health-centre/slots", status_code=201)
def health_add_slots(body: SlotsIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(health.add_slots, session, who, body.kind, body.day, body.start_hour, body.end_hour, body.minutes)


@router.post("/api/health-centre/slots/{slot_id}/book")
def health_book(slot_id: int, body: BookSlotIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(health.book, session, who, slot_id, body.concern)


@router.post("/api/health-centre/slots/{slot_id}/cancel")
def health_cancel(slot_id: int, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(health.cancel, session, who, slot_id)


@router.get("/api/health-centre/mine")
def health_mine(who: Principal = _WHO, session: Session = _DB) -> dict:
    return {"items": health.mine(session, who)}


@router.get("/api/health-centre/today")
def health_today(day: date | None = None, who: Principal = _WHO, session: Session = _DB) -> dict:
    return {"items": _run(health.today, session, who, day)}


@router.post("/api/health-centre/slots/{slot_id}/record")
def health_record(slot_id: int, body: RecordIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(health.record, session, who, slot_id, body.outcome, body.note, body.rest_days)


# ---------------------------------------------------------------- alumni


class AlumniIn(BaseModel):
    full_name: str = Field(max_length=120)
    grad_year: int
    branch_code: str = Field(max_length=10)
    company: str | None = Field(None, max_length=120)
    role: str | None = Field(None, max_length=120)
    city: str | None = Field(None, max_length=80)
    email: str | None = Field(None, max_length=160)
    mentor: bool = False
    topics: list[str] = []


@router.get("/api/alumni")
def alumni_search(q: str = "", branch: str = "", year: int | None = None, mentors: bool = False, who: Principal = _WHO, session: Session = _DB) -> dict:
    return {"items": alumni.search(session, who, q, branch, year, mentors)}


@router.post("/api/alumni", status_code=201)
def alumni_add(body: AlumniIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(alumni.add, session, who, **body.model_dump())


@router.get("/api/alumni/export.csv")
def alumni_csv(who: Principal = _WHO, session: Session = _DB) -> Response:
    return Response(_run(alumni.csv_export, session, who), media_type="text/csv", headers={"Content-Disposition": 'attachment; filename="alumni.csv"'})


# ---------------------------------------------------------------- course feedback


class RoundIn(BaseModel):
    section_id: int
    term: str = Field(max_length=10)
    closes_on: date


class AnswersIn(BaseModel):
    answers: list[dict]


@router.get("/api/feedback/mine")
def feedback_mine(who: Principal = _WHO, session: Session = _DB) -> dict:
    return {"items": _run(feedback.mine, session, who)}


@router.post("/api/feedback/{round_id}/submit", status_code=201)
def feedback_submit(round_id: int, body: AnswersIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(feedback.submit, session, who, round_id, body.answers)


@router.post("/api/feedback/rounds", status_code=201)
def feedback_open(body: RoundIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(feedback.open_round, session, who, body.section_id, body.term, body.closes_on)


@router.get("/api/feedback/rounds")
def feedback_rounds(who: Principal = _WHO, session: Session = _DB) -> dict:
    return {"items": feedback.rounds(session, who)}


@router.get("/api/feedback/rounds/{round_id}/results")
def feedback_results(round_id: int, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(feedback.results, session, who, round_id)


# ---------------------------------------------------------------- parent window


class ParentIn(BaseModel):
    label: str = Field("Parent", max_length=60)
    days: int = Field(30, ge=1, le=180)


@router.post("/api/parent-links", status_code=201)
def parent_create(body: ParentIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(parent.create, session, who, body.label, body.days)


@router.get("/api/parent-links")
def parent_list(who: Principal = _WHO, session: Session = _DB) -> dict:
    return {"items": parent.mine(session, who)}


@router.post("/api/parent-links/{pid}/revoke")
def parent_revoke(pid: int, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(parent.revoke, session, who, pid)


@router.get("/api/parent-view/{secret}")
def parent_view(secret: str, session: Session = _DB) -> dict:
    try:
        return parent.view(session, secret)
    except eng.EngineError:
        raise HTTPException(404, "this link is not valid any more") from None


# ---------------------------------------------------------------- seating and invigilation


class RoomsIn(BaseModel):
    rooms: list[dict]


class DutyIn(BaseModel):
    room: str = Field(max_length=40)
    staff_code: str = Field(max_length=20)


class AutoIn(BaseModel):
    per_room: int = Field(2, ge=1, le=4)


@router.post("/api/exam-cell/papers/{paper_id}/seating", status_code=201)
def seating_make(paper_id: int, body: RoomsIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(seating.generate, session, who, paper_id, body.rooms)


@router.get("/api/exam-cell/papers/{paper_id}/plan")
def seating_plan(paper_id: int, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(seating.plan, session, who, paper_id)


@router.post("/api/exam-cell/papers/{paper_id}/duties", status_code=201)
def duty_add(paper_id: int, body: DutyIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(seating.assign_duty, session, who, paper_id, body.room, body.staff_code)


@router.post("/api/exam-cell/papers/{paper_id}/duties/auto", status_code=201)
def duty_auto(paper_id: int, body: AutoIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(seating.auto_duties, session, who, paper_id, body.per_room)


@router.get("/api/me/seats")
def my_seats(who: Principal = _WHO, session: Session = _DB) -> dict:
    return {"items": _run(seating.my_seats, session, who)}


@router.get("/api/me/duties")
def my_duties(who: Principal = _WHO, session: Session = _DB) -> dict:
    return {"items": _run(seating.my_duties, session, who)}


# ---------------------------------------------------------------- electives


class ElectiveIn(BaseModel):
    subject_id: int
    term: str = Field(max_length=10)
    group_name: str = Field(max_length=60)
    seats: int = Field(ge=1, le=1000)
    closes_on: date


@router.get("/api/electives")
def elective_list(who: Principal = _WHO, session: Session = _DB) -> dict:
    return {"items": electives.listing(session, who)}


@router.post("/api/electives", status_code=201)
def elective_create(body: ElectiveIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(electives.create, session, who, body.subject_id, body.term, body.group_name, body.seats, body.closes_on)


@router.post("/api/electives/{oid}/enrol")
def elective_enrol(oid: int, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(electives.enrol, session, who, oid)


@router.post("/api/electives/{oid}/drop")
def elective_drop(oid: int, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(electives.drop, session, who, oid)


@router.get("/api/electives/{oid}/roster.csv")
def elective_roster(oid: int, who: Principal = _WHO, session: Session = _DB) -> Response:
    return Response(_run(electives.roster_csv, session, who, oid), media_type="text/csv", headers={"Content-Disposition": 'attachment; filename="elective.csv"'})


# ---------------------------------------------------------------- HR


@router.get("/api/me/leave-balance")
def my_leave_balance(year: int | None = None, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(hr.balance, session, who, None, year)


@router.get("/api/hr/balance/{staff_code}")
def staff_leave_balance(staff_code: str, year: int | None = None, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(hr.balance, session, who, staff_code, year)


@router.get("/api/hr/away")
def hr_away(day: date | None = None, who: Principal = _WHO, session: Session = _DB) -> dict:
    return {"items": _run(hr.away, session, who, day)}


# ---------------------------------------------------------------- research


class PubIn(BaseModel):
    kind: str
    title: str = Field(max_length=300)
    venue: str = Field(max_length=200)
    year: int
    link: str | None = Field(None, max_length=300)


class VerifyIn(BaseModel):
    verify: bool
    note: str = Field("", max_length=300)


@router.post("/api/research/publications", status_code=201)
def pub_add(body: PubIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(research.add, session, who, **body.model_dump())


@router.get("/api/research/mine")
def pub_mine(who: Principal = _WHO, session: Session = _DB) -> dict:
    return {"items": research.mine(session, who)}


@router.get("/api/research/publications")
def pub_list(status: str | None = None, year: int | None = None, who: Principal = _WHO, session: Session = _DB) -> dict:
    return {"items": _run(research.listing, session, who, status, year)}


@router.post("/api/research/publications/{pid}/decide")
def pub_decide(pid: int, body: VerifyIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(research.decide, session, who, pid, body.verify, body.note)


@router.get("/api/research/report.csv")
def pub_report(year: int | None = None, who: Principal = _WHO, session: Session = _DB) -> Response:
    return Response(_run(research.report_csv, session, who, year), media_type="text/csv", headers={"Content-Disposition": 'attachment; filename="research.csv"'})


# ---------------------------------------------------------------- placement rounds


class RoundIn(BaseModel):
    name: str = Field(max_length=60)
    day: date | None = None
    venue: str | None = Field(None, max_length=80)


class MarkIn(BaseModel):
    cleared: list[str] = []
    eliminated: list[str] = []


@router.get("/api/opportunities/{opp_id}/rounds")
def opp_rounds(opp_id: int, who: Principal = _WHO, session: Session = _DB) -> dict:
    return {"items": _run(placement_rounds.rounds, session, who, opp_id)}


@router.post("/api/opportunities/{opp_id}/rounds", status_code=201)
def opp_round_add(opp_id: int, body: RoundIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(placement_rounds.add_round, session, who, opp_id, body.name, body.day, body.venue)


@router.post("/api/opportunities/{opp_id}/rounds/{round_id}/results")
def opp_round_mark(opp_id: int, round_id: int, body: MarkIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(placement_rounds.mark, session, who, opp_id, round_id, body.cleared, body.eliminated)


# ---------------------------------------------------------------- activities (NSS, NCC, sports, cultural)


class ProgramIn(BaseModel):
    name: str = Field(max_length=80)
    kind: str
    description: str = Field("", max_length=1000)
    seats: int | None = Field(None, ge=1)
    hours_needed: int | None = Field(None, ge=1)


class HoursIn(BaseModel):
    registration_no: str
    day: date
    hours: int
    what: str = Field(max_length=160)


@router.get("/api/activities")
def act_list(who: Principal = _WHO, session: Session = _DB) -> dict:
    return {"items": activities.listing(session, who)}


@router.post("/api/activities", status_code=201)
def act_create(body: ProgramIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(activities.create, session, who, body.name, body.kind, body.description, body.seats, body.hours_needed)


@router.post("/api/activities/{pid}/enrol")
def act_enrol(pid: int, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(activities.enrol, session, who, pid)


@router.get("/api/activities/{pid}/certificate")
def activity_certificate(pid: int, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(activities.certificate, session, who, pid)


@router.post("/api/activities/{pid}/withdraw")
def act_withdraw(pid: int, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(activities.withdraw, session, who, pid)


@router.post("/api/activities/{pid}/hours", status_code=201)
def act_hours(pid: int, body: HoursIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(activities.log_hours, session, who, pid, body.registration_no, body.day, body.hours, body.what)


@router.get("/api/activities/{pid}/roster")
def act_roster(pid: int, who: Principal = _WHO, session: Session = _DB) -> dict:
    return {"items": _run(activities.roster, session, who, pid)}


# ---------------------------------------------------------------- syllabus and appraisal


class SyllabusIn(BaseModel):
    units: list[dict] = []
    outcomes: list[dict] = []


class AppraisalIn(BaseModel):
    year: int
    achievements: str = Field("", max_length=4000)
    goals: str = Field("", max_length=2000)
    submit: bool = False


class ReviewIn(BaseModel):
    rating: int
    remark: str = Field(max_length=500)


@router.get("/api/subjects/{sid}/syllabus")
def syl_get(sid: int, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(syllabus.get, session, who, sid)


@router.put("/api/subjects/{sid}/syllabus")
def syl_put(sid: int, body: SyllabusIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(syllabus.save, session, who, sid, body.units, body.outcomes)


@router.get("/api/appraisal/mine")
def appr_mine(year: int | None = None, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(appraisal.mine, session, who, year)


@router.put("/api/appraisal/mine")
def appr_save(body: AppraisalIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(appraisal.save, session, who, body.year, body.achievements, body.goals, body.submit)


@router.get("/api/appraisal/waiting")
def appr_waiting(who: Principal = _WHO, session: Session = _DB) -> dict:
    return {"items": _run(appraisal.waiting, session, who)}


@router.post("/api/appraisal/{aid}/review")
def appr_review(aid: int, body: ReviewIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(appraisal.review, session, who, aid, body.rating, body.remark)


class ServiceEntryIn(BaseModel):
    kind: str = Field(max_length=12)
    title: str = Field(max_length=140)
    on: date
    note: str | None = Field(default=None, max_length=400)


@router.get("/api/me/service-book")
def my_book(who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(servicebook.book, session, who)


@router.get("/api/hr/service-book/{staff_code}")
def staff_book(staff_code: str, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(servicebook.book, session, who, staff_code)


@router.post("/api/hr/service-book/{staff_code}", status_code=201)
def add_book_entry(staff_code: str, body: ServiceEntryIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(servicebook.add, session, who, staff_code, body.kind, body.title, body.on, body.note)


class ConvocationIn(BaseModel):
    title: str = Field(max_length=120)
    held_on: date
    closes: date
    venue: str = Field(max_length=120)
    max_guests: int = Field(default=2, ge=0, le=5)


class ConvocationRegIn(BaseModel):
    guests: int = Field(default=0, ge=0, le=5)
    gown_size: str | None = Field(default=None, max_length=3)


@router.get("/api/convocations")
def convocation_list(who: Principal = _WHO, session: Session = _DB) -> dict:
    return {"items": convocation.listing(session, who)}


@router.post("/api/convocations", status_code=201)
def convocation_create(body: ConvocationIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(convocation.create, session, who, body.title, body.held_on, body.closes, body.venue, body.max_guests)


@router.post("/api/convocations/{cid}/register")
def convocation_register(cid: int, body: ConvocationRegIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(convocation.register, session, who, cid, body.guests, body.gown_size)


@router.post("/api/convocations/{cid}/withdraw")
def convocation_withdraw(cid: int, who: Principal = _WHO, session: Session = _DB) -> dict:
    _run(convocation.withdraw, session, who, cid)
    return {"ok": True}


@router.get("/api/convocations/{cid}/report.csv")
def convocation_csv(cid: int, who: Principal = _WHO, session: Session = _DB) -> Response:
    return Response(_run(convocation.report_csv, session, who, cid), media_type="text/csv", headers={"Content-Disposition": 'attachment; filename="convocation.csv"'})


class PayslipIn(BaseModel):
    month: str = Field(max_length=7)
    gross: int = Field(ge=0, le=10_000_000)
    deductions: dict[str, int] = Field(default_factory=dict, max_length=10)


@router.get("/api/me/payslips")
def my_payslips(who: Principal = _WHO, session: Session = _DB) -> dict:
    return {"items": _run(payslips.mine, session, who)}


@router.post("/api/hr/payslips/{staff_code}", status_code=201)
def enter_payslip(staff_code: str, body: PayslipIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(payslips.enter, session, who, staff_code, body.month, body.gross, body.deductions)


@router.get("/api/hr/payslips.csv")
def payslip_csv(month: str, who: Principal = _WHO, session: Session = _DB) -> Response:
    return Response(_run(payslips.month_csv, session, who, month), media_type="text/csv", headers={"Content-Disposition": 'attachment; filename="payslips.csv"'})


class CounselIn(BaseModel):
    registration_no: str = Field(max_length=10)
    note: str = Field(max_length=1000)
    follow_up_on: date | None = None


@router.post("/api/counselling/notes", status_code=201)
def counsel_add(body: CounselIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(counselling.add, session, who, body.registration_no, body.note, body.follow_up_on)


@router.get("/api/counselling/due")
def counsel_due(who: Principal = _WHO, session: Session = _DB) -> dict:
    return {"items": _run(counselling.due, session, who)}


@router.get("/api/counselling/student/{registration_no}")
def counsel_history(registration_no: str, who: Principal = _WHO, session: Session = _DB) -> dict:
    return {"items": _run(counselling.history, session, who, registration_no)}


@router.post("/api/counselling/notes/{nid}/done")
def counsel_done(nid: int, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(counselling.finish, session, who, nid)


@router.get("/api/directory")
def staff_directory(q: str = "", department: str = "", who: Principal = _WHO, session: Session = _DB) -> dict:
    return {"items": directory.search(session, q, department), "departments": directory.departments(session)}


# ---------------------------------------------------------------- enquiries (public ask, Admin Office answers)

_ask_limiter = RateLimiter(8)
_status_limiter = RateLimiter(10)


class EnquiryIn(BaseModel):
    name: str = Field(max_length=80)
    contact: str = Field(max_length=120)
    topic: str
    message: str = Field(max_length=1000)


class AnswerIn(BaseModel):
    text: str = Field(max_length=1000)


@router.post("/api/enquiries", status_code=201)
def enquiry_ask(body: EnquiryIn, request: Request, session: Session = _DB) -> dict:
    if not _ask_limiter.allow(client_key(request)):
        raise HTTPException(429, "too many questions, try again in a minute")
    return _run(enquiries.ask, session, body.name, body.contact, body.topic, body.message)


@router.get("/api/enquiries/status")
def enquiry_status(reference: str, contact: str, request: Request, session: Session = _DB) -> dict:
    if not _status_limiter.allow(client_key(request)):
        raise HTTPException(429, "too many attempts, try again in a minute")
    return _run(enquiries.status, session, reference, contact)


@router.get("/api/enquiries")
def enquiry_list(status: str = "new", who: Principal = _WHO, session: Session = _DB) -> dict:
    return {"items": _run(enquiries.listing, session, who, status)}


@router.post("/api/enquiries/{eid}/answer")
def enquiry_answer(eid: int, body: AnswerIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(enquiries.answer, session, who, eid, body.text)


# ---------------------------------------------------------------- projects and theses


class ProjectIn(BaseModel):
    title: str = Field(max_length=140)
    abstract: str = Field(max_length=1200)
    guide_code: str = Field(max_length=20)


class ProjectDecideIn(BaseModel):
    approve: bool
    note: str | None = Field(default=None, max_length=400)


class ProjectLogIn(BaseModel):
    text: str = Field(max_length=600)


class ProjectSubmitIn(BaseModel):
    link: str = Field(max_length=300)


class ProjectEvalIn(BaseModel):
    marks: int = Field(ge=0, le=100)
    note: str | None = Field(default=None, max_length=400)


@router.get("/api/projects/guides")
def projects_guides(who: Principal = _WHO, session: Session = _DB) -> dict:
    return {"items": _run(projects.guides, session, who)}


@router.get("/api/projects/mine")
def projects_mine(who: Principal = _WHO, session: Session = _DB) -> dict:
    return {"items": _run(projects.mine, session, who)}


@router.get("/api/projects/guiding")
def projects_guiding(who: Principal = _WHO, session: Session = _DB) -> dict:
    return {"items": _run(projects.to_guide, session, who)}


@router.post("/api/projects", status_code=201)
def projects_propose(body: ProjectIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(projects.propose, session, who, body.title, body.abstract, body.guide_code)


@router.get("/api/projects/{pid}")
def projects_one(pid: int, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(projects.one, session, who, pid)


@router.post("/api/projects/{pid}/decide")
def projects_decide(pid: int, body: ProjectDecideIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(projects.decide, session, who, pid, body.approve, body.note)


@router.post("/api/projects/{pid}/log")
def projects_log(pid: int, body: ProjectLogIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(projects.log, session, who, pid, body.text)


@router.post("/api/projects/{pid}/submit")
def projects_submit(pid: int, body: ProjectSubmitIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(projects.submit, session, who, pid, body.link)


@router.post("/api/projects/{pid}/evaluate")
def projects_evaluate(pid: int, body: ProjectEvalIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(projects.evaluate, session, who, pid, body.marks, body.note)


@router.post("/api/projects/{pid}/withdraw")
def projects_withdraw(pid: int, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(projects.withdraw, session, who, pid)


# ---------------------------------------------------------------- accessibility support plans


class SupportIn(BaseModel):
    registration_no: str = Field(max_length=10)
    needs: list[str] = Field(max_length=10)
    valid_until: date
    private_note: str | None = Field(default=None, max_length=500)


@router.get("/api/support/mine")
def support_mine(who: Principal = _WHO, session: Session = _DB) -> dict:
    return {"plan": _run(support.mine, session, who), "options": support.NEEDS}


@router.get("/api/support/plans")
def support_plans(who: Principal = _WHO, session: Session = _DB) -> dict:
    return {"items": _run(support.listing, session, who), "options": support.NEEDS, "can_write": who.has_role(*support.WELFARE)}


@router.post("/api/support/plans", status_code=201)
def support_set(body: SupportIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(support.set_plan, session, who, body.registration_no, body.needs, body.valid_until, body.private_note)


@router.post("/api/support/plans/{registration_no}/end")
def support_end(registration_no: str, who: Principal = _WHO, session: Session = _DB) -> dict:
    _run(support.end_plan, session, who, registration_no)
    return {"ok": True}


# ---------------------------------------------------------------- lab slots


class LabSlotIn(BaseModel):
    lab: str = Field(max_length=80)
    title: str = Field(max_length=120)
    starts_at: datetime
    ends_at: datetime
    capacity: int = Field(ge=1, le=120)


class LabMarkIn(BaseModel):
    present: list[str] = Field(max_length=150)


@router.get("/api/labs/slots")
def lab_slots(who: Principal = _WHO, session: Session = _DB) -> dict:
    return {"items": labs.upcoming(session, who)}


@router.get("/api/labs/mine")
def lab_mine(who: Principal = _WHO, session: Session = _DB) -> dict:
    return {"items": _run(labs.mine, session, who)}


@router.post("/api/labs/slots", status_code=201)
def lab_create(body: LabSlotIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(labs.create, session, who, body.lab, body.title, body.starts_at, body.ends_at, body.capacity)


@router.post("/api/labs/slots/{sid}/signup")
def lab_signup(sid: int, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(labs.sign_up, session, who, sid)


@router.post("/api/labs/slots/{sid}/leave")
def lab_leave(sid: int, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(labs.leave, session, who, sid)


@router.get("/api/labs/slots/{sid}/roster")
def lab_roster(sid: int, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(labs.roster, session, who, sid)


@router.post("/api/labs/slots/{sid}/attendance")
def lab_attendance(sid: int, body: LabMarkIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(labs.mark, session, who, sid, body.present)


@router.post("/api/labs/slots/{sid}/cancel")
def lab_cancel(sid: int, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(labs.cancel, session, who, sid)


# ---------------------------------------------------------------- admissions pipeline

_apply_limiter = RateLimiter(6)
_app_status_limiter = RateLimiter(10)


class ApplyIn(BaseModel):
    name: str = Field(max_length=80)
    contact: str = Field(max_length=120)
    branch: str = Field(max_length=10)
    entrance_rank: int = Field(ge=1, le=2_000_000)
    category: str = Field(max_length=10)


class AppCheckIn(BaseModel):
    reference: str = Field(max_length=16)
    contact: str = Field(max_length=120)


class AdmissionMoveIn(BaseModel):
    to: str = Field(max_length=10)
    note: str | None = Field(default=None, max_length=300)


@router.get("/api/admissions/branches")
def admission_branches(session: Session = _DB) -> dict:
    return {"items": admissions.branches(session), "categories": list(admissions.CATEGORIES)}


@router.post("/api/admissions/apply", status_code=201)
def admission_apply(body: ApplyIn, request: Request, session: Session = _DB) -> dict:
    if not _apply_limiter.allow(client_key(request)):
        raise HTTPException(429, "too many applications, try again in a minute")
    return _run(admissions.apply, session, body.name, body.contact, body.branch, body.entrance_rank, body.category)


@router.get("/api/admissions/status")
def admission_status(reference: str, contact: str, request: Request, session: Session = _DB) -> dict:
    if not _app_status_limiter.allow(client_key(request)):
        raise HTTPException(429, "too many attempts, try again in a minute")
    return _run(admissions.status, session, reference, contact)


@router.post("/api/admissions/withdraw")
def admission_withdraw(body: AppCheckIn, request: Request, session: Session = _DB) -> dict:
    if not _app_status_limiter.allow(client_key(request)):
        raise HTTPException(429, "too many attempts, try again in a minute")
    return _run(admissions.withdraw, session, body.reference, body.contact)


@router.get("/api/admissions/pipeline")
def admission_pipeline(status: str | None = None, branch: str | None = None, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(admissions.pipeline, session, who, status, branch)


@router.post("/api/admissions/{aid}/move")
def admission_move(aid: int, body: AdmissionMoveIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(admissions.move, session, who, aid, body.to, body.note)


@router.get("/api/admissions/report.csv")
def admission_csv(who: Principal = _WHO, session: Session = _DB) -> Response:
    return Response(_run(admissions.report_csv, session, who), media_type="text/csv", headers={"Content-Disposition": 'attachment; filename="admissions.csv"'})


# ---------------------------------------------------------------- security incident register


class IncidentIn(BaseModel):
    kind: str = Field(max_length=10)
    severity: str = Field(max_length=6)
    place: str = Field(max_length=100)
    description: str = Field(max_length=800)
    occurred_at: datetime | None = None
    registration_no: str | None = Field(default=None, max_length=10)


class IncidentCloseIn(BaseModel):
    note: str = Field(max_length=400)


@router.get("/api/incidents")
def incident_list(status: str = "open", who: Principal = _WHO, session: Session = _DB) -> dict:
    return {"items": _run(incidents.listing, session, who, status), "kinds": list(incidents.KINDS)}


@router.post("/api/incidents", status_code=201)
def incident_log(body: IncidentIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(incidents.log, session, who, body.kind, body.severity, body.place, body.description, body.occurred_at, body.registration_no)


@router.post("/api/incidents/{iid}/close")
def incident_close(iid: int, body: IncidentCloseIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(incidents.close, session, who, iid, body.note)


@router.get("/api/incidents/report.csv")
def incident_csv(who: Principal = _WHO, session: Session = _DB) -> Response:
    return Response(_run(incidents.report_csv, session, who), media_type="text/csv", headers={"Content-Disposition": 'attachment; filename="incidents.csv"'})


# ---------------------------------------------------------------- preventive maintenance


class MaintIn(BaseModel):
    name: str = Field(max_length=100)
    location: str = Field(max_length=100)
    interval_days: int = Field(ge=7, le=730)
    first_due: date | None = None


class MaintDoneIn(BaseModel):
    done_on: date | None = None
    note: str | None = Field(default=None, max_length=300)


@router.get("/api/maintenance")
def maint_list(due_soon: bool = False, who: Principal = _WHO, session: Session = _DB) -> dict:
    return {"items": _run(maintenance.listing, session, who, due_soon)}


@router.post("/api/maintenance", status_code=201)
def maint_create(body: MaintIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(maintenance.create, session, who, body.name, body.location, body.interval_days, body.first_due)


@router.post("/api/maintenance/{tid}/done")
def maint_done(tid: int, body: MaintDoneIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(maintenance.done, session, who, tid, body.done_on, body.note)


@router.post("/api/maintenance/{tid}/retire")
def maint_retire(tid: int, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(maintenance.retire, session, who, tid)


@router.get("/api/maintenance/{tid}/history")
def maint_history(tid: int, who: Principal = _WHO, session: Session = _DB) -> dict:
    return {"items": _run(maintenance.history, session, who, tid)}


# ---------------------------------------------------------------- placement offers and statistics


class OfferIn(BaseModel):
    opportunity_id: int
    registration_no: str = Field(max_length=10)
    role: str = Field(max_length=100)
    ctc: int = Field(ge=100_000, le=100_000_000)


class OfferAnswerIn(BaseModel):
    accept: bool


@router.get("/api/offers/mine")
def offers_mine(who: Principal = _WHO, session: Session = _DB) -> dict:
    return {"items": _run(offers.mine, session, who)}


@router.post("/api/offers", status_code=201)
def offers_record(body: OfferIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(offers.record, session, who, body.opportunity_id, body.registration_no, body.role, body.ctc)


@router.post("/api/offers/{oid}/answer")
def offers_answer(oid: int, body: OfferAnswerIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(offers.answer, session, who, oid, body.accept)


@router.get("/api/offers/stats")
def offers_stats(who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(offers.stats, session, who)


@router.get("/api/offers/report.csv")
def offers_csv(who: Principal = _WHO, session: Session = _DB) -> Response:
    return Response(_run(offers.report_csv, session, who), media_type="text/csv", headers={"Content-Disposition": 'attachment; filename="offers.csv"'})


# ---------------------------------------------------------------- placement profile


class ProfileIn(BaseModel):
    skills: list[str] = Field(default_factory=list, max_length=12)
    summary: str | None = Field(default=None, max_length=500)
    resume_link: str | None = Field(default=None, max_length=300)
    github: str | None = Field(default=None, max_length=200)
    linkedin: str | None = Field(default=None, max_length=200)


@router.get("/api/placement/profile")
def placement_profile_mine(who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(placement_profile.mine, session, who)


@router.put("/api/placement/profile")
def placement_profile_save(body: ProfileIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(placement_profile.save, session, who, body.skills, body.summary, body.resume_link, body.github, body.linkedin)


# ---------------------------------------------------------------- principal's overview


@router.get("/api/overview")
def college_overview(who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(overview.snapshot, session, who)


# ---------------------------------------------------------------- substitute teachers


class CoverIn(BaseModel):
    teaching_id: int
    day: date
    period: int = Field(ge=1, le=10)
    substitute_code: str = Field(max_length=20)


@router.get("/api/cover/needed")
def cover_needed(day: date, who: Principal = _WHO, session: Session = _DB) -> dict:
    return {"items": _run(substitution.needing_cover, session, who, day)}


@router.get("/api/cover/free")
def cover_free(day: date, period: int, who: Principal = _WHO, session: Session = _DB) -> dict:
    return {"items": _run(substitution.free_teachers, session, who, day, period)}


@router.post("/api/cover", status_code=201)
def cover_assign(body: CoverIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(substitution.assign, session, who, body.teaching_id, body.day, body.period, body.substitute_code)


@router.post("/api/cover/{sid}/remove")
def cover_remove(sid: int, who: Principal = _WHO, session: Session = _DB) -> dict:
    _run(substitution.remove, session, who, sid)
    return {"ok": True}


# ---------------------------------------------------------------- lending a role (delegation)


class LendIn(BaseModel):
    role_id: int
    to_code: str = Field(max_length=20)
    starts_on: date | None = None
    ends_on: date
    on_behalf_of: str | None = Field(default=None, max_length=20)


@router.get("/api/delegations")
def delegations_mine(who: Principal = _WHO, session: Session = _DB) -> dict:
    return {**_run(delegation.mine, session, who), "lendable": _run(delegation.lendable, session, who)}


@router.get("/api/delegations/live")
def delegations_live(who: Principal = _WHO, session: Session = _DB) -> dict:
    return {"items": _run(delegation.all_live, session, who)}


@router.post("/api/delegations", status_code=201)
def delegations_lend(body: LendIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(delegation.lend, session, who, body.role_id, body.to_code, body.starts_on, body.ends_on, body.on_behalf_of)


@router.post("/api/delegations/{did}/revoke")
def delegations_revoke(did: int, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(delegation.revoke, session, who, did)


@router.get("/api/staff-today")
def staff_today(who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(staffday.today, session, who)


# ---------------------------------------------------------------- library reading-room seats


class RoomIn(BaseModel):
    name: str = Field(max_length=80)
    seats: int


class SeatIn(BaseModel):
    room_id: int
    starts_at: datetime
    hours: int = 2


@router.get("/api/reading/rooms")
def reading_rooms(who: Principal = _WHO, session: Session = _DB) -> dict:
    return {"items": _run(reading.rooms, session, who)}


@router.post("/api/reading/rooms", status_code=201)
def reading_add_room(body: RoomIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(reading.add_room, session, who, body.name, body.seats)


@router.get("/api/reading/mine")
def reading_mine(who: Principal = _WHO, session: Session = _DB) -> dict:
    return {"items": _run(reading.mine, session, who)}


@router.post("/api/reading/book", status_code=201)
def reading_book(body: SeatIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(reading.book, session, who, body.room_id, body.starts_at, body.hours)


@router.post("/api/reading/{bid}/cancel")
def reading_cancel(bid: int, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(reading.cancel, session, who, bid)


@router.get("/api/admin/duplicate-students")
def duplicate_students(who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(duplicates.find, session, who)


# ---------------------------------------------------------------- discipline and the local guardian


class DisciplineIn(BaseModel):
    registration_no: str = Field(max_length=20)
    kind: str = Field(max_length=12)
    reason: str = Field(max_length=400)
    fine_amount: int = 0
    until: date | None = None


class WhyIn(BaseModel):
    why: str = Field(max_length=400)


class DecideIn(BaseModel):
    outcome: str = Field(max_length=8)
    note: str = Field(max_length=400)


class LocalGuardianIn(BaseModel):
    full_name: str = Field(max_length=120)
    mobile: str = Field(max_length=20)
    relation: str = Field(max_length=30)
    address: str = Field(max_length=300)


@router.post("/api/discipline", status_code=201)
def discipline_record(body: DisciplineIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(discipline.record, session, who, body.registration_no, body.kind, body.reason, body.fine_amount, body.until)


@router.get("/api/discipline/mine")
def discipline_mine(who: Principal = _WHO, session: Session = _DB) -> dict:
    return {"items": _run(discipline.mine, session, who)}


@router.get("/api/discipline/appeals")
def discipline_appeals(who: Principal = _WHO, session: Session = _DB) -> dict:
    return {"items": _run(discipline.appeals, session, who)}


@router.get("/api/discipline/student/{reg}")
def discipline_of(reg: str, who: Principal = _WHO, session: Session = _DB) -> dict:
    return {"items": _run(discipline.of_student, session, who, reg)}


@router.post("/api/discipline/{did}/appeal")
def discipline_appeal(did: int, body: WhyIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(discipline.appeal, session, who, did, body.why)


@router.post("/api/discipline/{did}/decide")
def discipline_decide(did: int, body: DecideIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(discipline.decide, session, who, did, body.outcome, body.note)


@router.get("/api/me/local-guardian")
def local_guardian_get(who: Principal = _WHO, session: Session = _DB) -> dict:
    return {"guardian": _run(discipline.guardian_get, session, who)}


@router.put("/api/me/local-guardian")
def local_guardian_set(body: LocalGuardianIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    return {"guardian": _run(discipline.guardian_set, session, who, body.full_name, body.mobile, body.relation, body.address)}


@router.get("/api/students/{reg}/local-guardian")
def local_guardian_for(reg: str, who: Principal = _WHO, session: Session = _DB) -> dict:
    return {"guardian": _run(discipline.guardian_for, session, who, reg)}


# ---------------------------------------------------------------- vendors, tenders, budgets


class BudgetIn(BaseModel):
    department: str = Field(max_length=10)
    year: str = Field(max_length=7)
    amount: int


class VendorIn(BaseModel):
    name: str = Field(max_length=120)
    contact: str = Field(max_length=120)
    gstin: str | None = Field(default=None, max_length=15)


class TenderIn(BaseModel):
    title: str = Field(max_length=160)
    department: str = Field(max_length=10)
    estimate: int
    closes_on: date


class QuoteIn(BaseModel):
    vendor_id: int
    amount: int
    note: str | None = Field(default=None, max_length=200)


class AwardIn(BaseModel):
    quote_id: int
    note: str = Field(default="", max_length=300)


class SpendIn(BaseModel):
    department: str = Field(max_length=10)
    amount: int
    description: str = Field(max_length=200)
    vendor_id: int | None = None


@router.get("/api/procurement/budgets")
def procurement_budgets(who: Principal = _WHO, session: Session = _DB) -> dict:
    return {"items": _run(procurement.departments, session, who)}


@router.get("/api/procurement/budgets/{code}")
def procurement_budget_of(code: str, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(procurement.position, session, who, code)


@router.post("/api/procurement/budgets")
def procurement_set_budget(body: BudgetIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(procurement.set_budget, session, who, body.department, body.year, body.amount)


@router.get("/api/procurement/vendors")
def procurement_vendors(who: Principal = _WHO, session: Session = _DB) -> dict:
    return {"items": _run(procurement.vendors, session, who)}


@router.post("/api/procurement/vendors", status_code=201)
def procurement_add_vendor(body: VendorIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(procurement.add_vendor, session, who, body.name, body.contact, body.gstin)


@router.post("/api/procurement/vendors/{vid}/retire")
def procurement_retire_vendor(vid: int, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(procurement.retire_vendor, session, who, vid)


@router.get("/api/procurement/tenders")
def procurement_tenders(who: Principal = _WHO, session: Session = _DB) -> dict:
    return {"items": _run(procurement.tenders, session, who)}


@router.post("/api/procurement/tenders", status_code=201)
def procurement_open_tender(body: TenderIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(procurement.open_tender, session, who, body.title, body.department, body.estimate, body.closes_on)


@router.post("/api/procurement/tenders/{tid}/quotes", status_code=201)
def procurement_quote(tid: int, body: QuoteIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(procurement.quote, session, who, tid, body.vendor_id, body.amount, body.note)


@router.post("/api/procurement/tenders/{tid}/award")
def procurement_award(tid: int, body: AwardIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(procurement.award, session, who, tid, body.quote_id, body.note)


@router.post("/api/procurement/tenders/{tid}/cancel")
def procurement_cancel(tid: int, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(procurement.cancel_tender, session, who, tid)


@router.post("/api/procurement/spend", status_code=201)
def procurement_spend(body: SpendIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(procurement.spend, session, who, body.department, body.amount, body.description, body.vendor_id)


@router.get("/api/university/colleges")
def university_colleges(who: Principal = _WHO, session: Session = _DB) -> dict:
    return {"items": _run(university.colleges, session, who)}


class OffboardIn(BaseModel):
    handover_to: str = Field(max_length=20)
    last_day: date | None = None


@router.get("/api/hr/offboard/{code}")
def offboard_preview(code: str, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(offboarding.preview, session, who, code)


@router.post("/api/hr/offboard/{code}")
def offboard_do(code: str, body: OffboardIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(offboarding.offboard, session, who, code, body.handover_to, body.last_day)


class ReceiveIn(BaseModel):
    note: str = Field(max_length=300)


class PayIn(BaseModel):
    invoice_no: str = Field(max_length=40)
    invoice_amount: int
    reference: str = Field(max_length=60)


@router.get("/api/procurement/orders")
def procurement_orders(who: Principal = _WHO, session: Session = _DB) -> dict:
    return {"items": _run(procurement.orders, session, who)}


@router.post("/api/procurement/orders/{po_id}/receive")
def procurement_receive(po_id: int, body: ReceiveIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(procurement.receive, session, who, po_id, body.note)


@router.post("/api/procurement/orders/{po_id}/pay")
def procurement_pay(po_id: int, body: PayIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(procurement.pay, session, who, po_id, body.invoice_no, body.invoice_amount, body.reference)


@router.post("/api/procurement/orders/{po_id}/cancel")
def procurement_cancel_order(po_id: int, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(procurement.cancel_order, session, who, po_id)
