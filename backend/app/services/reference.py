"""Loads the editable reference tables from the database into the parsers' dataclasses."""

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import College as CollegeRow
from app.models import Discipline as DisciplineRow
from app.models import Programme as ProgrammeRow
from app.reference.tables import College, Discipline, Programme


@dataclass(frozen=True)
class ReferenceData:
    colleges: dict[str, College]
    programmes: dict[str, Programme]
    disciplines: dict[str, Discipline]


def load_reference(session: Session) -> ReferenceData:
    colleges = {
        r.code: College(
            r.code, r.name, r.city,
            frozenset(r.programmes_offered) if r.programmes_offered is not None else None,
            r.verified,
        )
        for r in session.scalars(select(CollegeRow))
    }  # fmt: skip
    programmes = {
        r.code: Programme(
            r.code, r.name, r.level, r.entry_type, r.total_years, r.entry_year, r.verified
        )
        for r in session.scalars(select(ProgrammeRow))
    }
    disciplines = {
        r.code: Discipline(r.code, r.name, r.kind, r.verified)
        for r in session.scalars(select(DisciplineRow))
    }
    return ReferenceData(colleges, programmes, disciplines)
