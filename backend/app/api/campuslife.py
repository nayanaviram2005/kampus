# ruff: noqa: E501
from datetime import date, datetime

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import get_session, settled_principal
from app.engine import requests as eng
from app.security.principal import Principal
from app.services import library as lib
from app.services import lostfound as lf
from app.services import mess as ms
from app.services import placement as pl

router = APIRouter(tags=["campus life"])
_WHO, _DB = Depends(settled_principal), Depends(get_session, scope="function")


def _run(fn, *a, **kw):
    try:
        return fn(*a, **kw)
    except eng.EngineError as exc:
        code = 404 if str(exc) == "not found" else 403 if isinstance(exc, eng.NotAllowed) else 422
        raise HTTPException(code, str(exc)) from None


class MenuIn(BaseModel):
    entries: list[dict] = Field(max_length=40)


class FeedbackIn(BaseModel):
    day: date
    meal: str = Field(max_length=10)
    rating: int = Field(ge=1, le=5)
    comment: str | None = Field(default=None, max_length=300)


class RebateIn(BaseModel):
    from_day: date
    to_day: date
    reason: str = Field(max_length=200)


class RebateDecisionIn(BaseModel):
    approve: bool
    note: str | None = Field(default=None, max_length=200)


class BookIn(BaseModel):
    title: str = Field(max_length=200)
    author: str = Field(max_length=120)
    copies: int = Field(default=1, ge=1, le=200)
    isbn: str | None = Field(default=None, max_length=20)
    shelf: str | None = Field(default=None, max_length=20)


class IssueIn(BaseModel):
    registration_no: str = Field(max_length=10)
    book_id: int


class HoldIn(BaseModel):
    on: bool = True


class LostIn(BaseModel):
    kind: str = Field(max_length=5)
    title: str = Field(max_length=100)
    description: str = Field(default="", max_length=500)
    place: str | None = Field(default=None, max_length=100)
    day: date
    holding: str | None = Field(default=None, max_length=100)


class ClaimIn(BaseModel):
    note: str = Field(max_length=300)


class ResolveIn(BaseModel):
    handed_over: bool = True


class OppIn(BaseModel):
    kind: str = Field(max_length=10)
    company: str = Field(max_length=100)
    title: str = Field(max_length=140)
    description: str = Field(default="", max_length=4000)
    branch_codes: list[str] = Field(default_factory=list, max_length=30)
    min_year: int = Field(default=1, ge=1, le=4)
    deadline: datetime | None = None
    apply_url: str | None = Field(default=None, max_length=300)


class ApplyIn(BaseModel):
    note: str = Field(default="", max_length=500)


class OppDecideIn(BaseModel):
    registration_no: str = Field(max_length=10)
    status: str = Field(max_length=12)


# ---- mess
@router.get("/api/mess")
def mess_menu(mess_id: int | None = None, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(ms.menu, session, who, mess_id)


@router.get("/api/mess/list")
def mess_list(who: Principal = _WHO, session: Session = _DB) -> list[dict]:
    return ms.messes(session, who)


@router.post("/api/mess/{mess_id}/menu")
def mess_set_menu(
    mess_id: int, body: MenuIn, who: Principal = _WHO, session: Session = _DB
) -> dict:
    return {"saved": _run(ms.set_menu, session, who, mess_id, body.entries)}


@router.post("/api/mess/feedback")
def mess_feedback(body: FeedbackIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    return {"rating": _run(ms.give_feedback, session, who, **body.model_dump()).rating}


@router.get("/api/mess/feedback")
def mess_feedback_summary(
    mess_id: int | None = None, who: Principal = _WHO, session: Session = _DB
) -> dict:
    return _run(ms.feedback_summary, session, who, mess_id)


@router.get("/api/mess/rebates")
def rebates(who: Principal = _WHO, session: Session = _DB) -> list[dict]:
    return ms.rebates(session, who)


@router.post("/api/mess/rebates")
def ask_rebate(body: RebateIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    return {"id": _run(ms.ask_rebate, session, who, **body.model_dump()).id}


@router.post("/api/mess/rebates/{rebate_id}/decide")
def decide_rebate(
    rebate_id: int, body: RebateDecisionIn, who: Principal = _WHO, session: Session = _DB
) -> dict:
    return {
        "status": _run(ms.decide_rebate, session, who, rebate_id, body.approve, body.note).status
    }


@router.post("/api/mess/rebates/{rebate_id}/withdraw")
def withdraw_rebate(rebate_id: int, who: Principal = _WHO, session: Session = _DB) -> dict:
    _run(ms.withdraw_rebate, session, who, rebate_id)
    return {"status": "withdrawn"}


# ---- library
@router.get("/api/library/books")
def books(q: str = "", who: Principal = _WHO, session: Session = _DB) -> list[dict]:
    return lib.search(session, who, q)


@router.post("/api/library/books")
def add_book(body: BookIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    return {"id": _run(lib.add_book, session, who, **body.model_dump()).id}


@router.get("/api/library/mine")
def my_library(who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(lib.my_library, session, who)


@router.post("/api/library/books/{book_id}/hold")
def hold(book_id: int, body: HoldIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    _run(lib.hold, session, who, book_id, body.on)
    return {"held": body.on}


@router.post("/api/library/loans/{loan_id}/renew")
def renew(loan_id: int, who: Principal = _WHO, session: Session = _DB) -> dict:
    return {"due_on": _run(lib.renew, session, who, loan_id).due_on.isoformat()}


@router.get("/api/library/desk/{registration_no}")
def desk(registration_no: str, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(lib.desk, session, who, registration_no)


@router.post("/api/library/issue")
def issue(body: IssueIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    return {"due_on": _run(lib.issue, session, who, **body.model_dump()).due_on.isoformat()}


@router.post("/api/library/loans/{loan_id}/return")
def return_book(loan_id: int, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(lib.return_book, session, who, loan_id)


@router.post("/api/library/loans/{loan_id}/fine-paid")
def fine_paid(loan_id: int, who: Principal = _WHO, session: Session = _DB) -> dict:
    _run(lib.pay_fine, session, who, loan_id)
    return {"paid": True}


# ---- lost and found
@router.get("/api/lost-found")
def lost_found(
    kind: str | None = None,
    q: str = "",
    status: str = "open",
    who: Principal = _WHO,
    session: Session = _DB,
) -> list[dict]:
    return lf.listing(session, who, kind=kind, q=q, status=status)


@router.post("/api/lost-found")
def lf_post(body: LostIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    return {"id": _run(lf.post, session, who, **body.model_dump()).id}


@router.post("/api/lost-found/{item_id}/claim")
def lf_claim(item_id: int, body: ClaimIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    return {"status": _run(lf.claim, session, who, item_id, body.note).status}


@router.post("/api/lost-found/{item_id}/resolve")
def lf_resolve(
    item_id: int, body: ResolveIn, who: Principal = _WHO, session: Session = _DB
) -> dict:
    return {"status": _run(lf.resolve, session, who, item_id, handed_over=body.handed_over).status}


# ---- placements
@router.get("/api/opportunities")
def opportunities(who: Principal = _WHO, session: Session = _DB) -> list[dict]:
    return _run(pl.listing, session, who)


@router.post("/api/opportunities")
def opp_create(body: OppIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    return {"id": _run(pl.create, session, who, **body.model_dump()).id}


@router.post("/api/opportunities/{opp_id}/apply")
def opp_apply(opp_id: int, body: ApplyIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    return {"status": _run(pl.apply, session, who, opp_id, body.note).status}


@router.post("/api/opportunities/{opp_id}/withdraw")
def opp_withdraw(opp_id: int, who: Principal = _WHO, session: Session = _DB) -> dict:
    _run(pl.withdraw, session, who, opp_id)
    return {"status": "withdrawn"}


@router.post("/api/opportunities/{opp_id}/close")
def opp_close(opp_id: int, who: Principal = _WHO, session: Session = _DB) -> dict:
    _run(pl.close, session, who, opp_id)
    return {"status": "closed"}


@router.get("/api/opportunities/{opp_id}/applicants")
def opp_applicants(opp_id: int, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(pl.applicants, session, who, opp_id)


@router.get("/api/opportunities/{opp_id}/applicants.csv")
def opp_csv(opp_id: int, who: Principal = _WHO, session: Session = _DB) -> Response:
    text = _run(pl.applicants_csv, session, who, opp_id)
    return Response(
        text,
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="applicants-{opp_id}.csv"'},
    )


@router.post("/api/opportunities/{opp_id}/decide")
def opp_decide(
    opp_id: int, body: OppDecideIn, who: Principal = _WHO, session: Session = _DB
) -> dict:
    _run(pl.decide, session, who, opp_id, body.registration_no, body.status)
    return {"status": body.status}
