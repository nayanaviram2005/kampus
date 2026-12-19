from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import get_session, settled_principal
from app.engine import requests as eng
from app.security.principal import Principal
from app.services import clubs as svc

router = APIRouter(tags=["clubs"])
_WHO, _DB = Depends(settled_principal), Depends(get_session, scope="function")


def _run(fn, *a, **kw):
    try:
        return fn(*a, **kw)
    except eng.EngineError as exc:
        code = 404 if str(exc) == "not found" else 403 if isinstance(exc, eng.NotAllowed) else 422
        raise HTTPException(code, str(exc)) from None


class ClubIn(BaseModel):
    name: str = Field(max_length=80)
    category: str = Field(default="general", max_length=30)
    description: str = Field(default="", max_length=1000)


class LeaderIn(BaseModel):
    registration_no: str = Field(max_length=20)
    on: bool = True


class FollowIn(BaseModel):
    on: bool = True


class FormIn(BaseModel):
    id: int | None = None
    name: str = Field(max_length=80)
    questions: list[dict] = Field(max_length=30)


class PostIn(BaseModel):
    kind: str = Field(max_length=12)
    title: str = Field(max_length=140)
    body: str = Field(max_length=4000)
    event_at: datetime | None = None
    deadline: datetime | None = None
    capacity: int | None = Field(default=None, ge=1, le=5000)
    form_id: int | None = None


class CloseIn(BaseModel):
    withdraw: bool = False


class SignupIn(BaseModel):
    answers: dict = Field(default_factory=dict)


class DecideIn(BaseModel):
    status: str = Field(max_length=12)
    note: str | None = Field(default=None, max_length=300)


@router.get("/api/clubs")
def clubs(who: Principal = _WHO, session: Session = _DB) -> list[dict]:
    return svc.list_clubs(session, who)


@router.post("/api/clubs")
def create(body: ClubIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    c = _run(svc.create_club, session, who, body.name, body.category, body.description)
    return {"id": c.id}


@router.get("/api/clubs/feed")
def feed(club_id: int | None = None, who: Principal = _WHO, session: Session = _DB) -> list[dict]:
    return svc.feed(session, who, club_id)


@router.get("/api/clubs/{club_id}/leaders")
def leaders(club_id: int, who: Principal = _WHO, session: Session = _DB) -> list[dict]:
    return svc.leaders(session, club_id)


@router.post("/api/clubs/{club_id}/leaders")
def set_leader(club_id: int, body: LeaderIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(svc.set_leader, session, who, club_id, body.registration_no, body.on)


@router.post("/api/clubs/{club_id}/follow")
def follow(club_id: int, body: FollowIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    _run(svc.follow, session, who, club_id, body.on)
    return {"following": body.on}


@router.get("/api/clubs/{club_id}/forms")
def forms(club_id: int, who: Principal = _WHO, session: Session = _DB) -> list[dict]:
    return _run(svc.forms, session, who, club_id)


@router.post("/api/clubs/{club_id}/forms")
def save_form(club_id: int, body: FormIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    f = _run(svc.save_form, session, who, club_id, body.id, body.name, body.questions)
    return {"id": f.id, "version": f.version}


@router.post("/api/clubs/{club_id}/posts")
def create_post(club_id: int, body: PostIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    p = _run(svc.create_post, session, who, club_id, **body.model_dump())
    return {"id": p.id}


@router.post("/api/clubs/posts/{post_id}/close")
def close_post(post_id: int, body: CloseIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    p = _run(svc.close_post, session, who, post_id, body.withdraw)
    return {"status": p.status}


@router.post("/api/clubs/posts/{post_id}/signup")
def sign_up(post_id: int, body: SignupIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    su = _run(svc.sign_up, session, who, post_id, body.answers)
    return {"status": su.status}


@router.post("/api/clubs/posts/{post_id}/withdraw")
def withdraw(post_id: int, who: Principal = _WHO, session: Session = _DB) -> dict:
    _run(svc.withdraw, session, who, post_id)
    return {"status": "withdrawn"}


@router.get("/api/clubs/posts/{post_id}/signups")
def signups(post_id: int, who: Principal = _WHO, session: Session = _DB) -> dict:
    return _run(svc.signups, session, who, post_id)


@router.get("/api/clubs/posts/{post_id}/signups.csv")
def signups_csv(post_id: int, who: Principal = _WHO, session: Session = _DB) -> Response:
    text = _run(svc.signups_csv, session, who, post_id)
    disposition = f'attachment; filename="signups-{post_id}.csv"'
    return Response(text, media_type="text/csv", headers={"Content-Disposition": disposition})


@router.post("/api/clubs/signups/{signup_id}/decide")
def decide(signup_id: int, body: DecideIn, who: Principal = _WHO, session: Session = _DB) -> dict:
    su = _run(svc.decide, session, who, signup_id, body.status, body.note)
    return {"status": su.status}
