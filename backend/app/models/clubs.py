"""Clubs, the students who lead them, what they post, the sign-up forms and the sign-ups."""

from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, Stamped

POST_KINDS = ("announcement", "opening", "audition", "event")
SIGNUP_STATES = ("applied", "shortlisted", "selected", "rejected", "withdrawn")


class Club(Base, Stamped):
    __tablename__ = "club"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80), unique=True)
    category: Mapped[str] = mapped_column(String(30), default="general")
    description: Mapped[str] = mapped_column(Text, default="")
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class ClubLeader(Base):
    """A student the admin appointed. This row is what lets them post and see sign-ups."""

    __tablename__ = "club_leader"

    club_id: Mapped[int] = mapped_column(ForeignKey("club.id"), primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("student.id"), primary_key=True)
    assigned_by_staff_id: Mapped[int] = mapped_column(ForeignKey("staff.id"))
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ClubFollow(Base):
    __tablename__ = "club_follow"

    club_id: Mapped[int] = mapped_column(ForeignKey("club.id"), primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("student.id"), primary_key=True, index=True)


class ClubMember(Base):
    __tablename__ = "club_member"

    club_id: Mapped[int] = mapped_column(ForeignKey("club.id"), primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("student.id"), primary_key=True, index=True)
    joined_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ClubForm(Base, Stamped):
    """A question form a leader builds and can change. `version` goes up on every edit; a sign-up
    keeps a copy of the questions it answered, so editing never rewrites old answers."""

    __tablename__ = "club_form"
    __table_args__ = (UniqueConstraint("club_id", "name"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    club_id: Mapped[int] = mapped_column(ForeignKey("club.id"), index=True)
    name: Mapped[str] = mapped_column(String(80))
    questions: Mapped[list] = mapped_column(JSONB, default=list)
    version: Mapped[int] = mapped_column(Integer, default=1)


class ClubPost(Base, Stamped):
    __tablename__ = "club_post"
    __table_args__ = (
        CheckConstraint("kind IN ('announcement','opening','audition','event')", name="kind"),
        CheckConstraint("status IN ('published','closed','withdrawn')", name="status"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    club_id: Mapped[int] = mapped_column(ForeignKey("club.id"), index=True)
    kind: Mapped[str] = mapped_column(String(12))
    title: Mapped[str] = mapped_column(String(140))
    body: Mapped[str] = mapped_column(Text)
    event_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deadline: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    capacity: Mapped[int | None] = mapped_column(Integer)
    form_id: Mapped[int | None] = mapped_column(ForeignKey("club_form.id"))
    status: Mapped[str] = mapped_column(String(10), default="published")
    created_by_student_id: Mapped[int | None] = mapped_column(ForeignKey("student.id"))
    created_by_staff_id: Mapped[int | None] = mapped_column(ForeignKey("staff.id"))


class ClubSignup(Base, Stamped):
    __tablename__ = "club_signup"
    __table_args__ = (
        UniqueConstraint("post_id", "student_id"),
        CheckConstraint(
            "status IN ('applied','shortlisted','selected','rejected','withdrawn')", name="status"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    post_id: Mapped[int] = mapped_column(ForeignKey("club_post.id"), index=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("student.id"), index=True)
    answers: Mapped[dict] = mapped_column(JSONB, default=dict)
    form_snapshot: Mapped[list] = mapped_column(JSONB, default=list)
    status: Mapped[str] = mapped_column(String(12), default="applied")
    note: Mapped[str | None] = mapped_column(String(300))
