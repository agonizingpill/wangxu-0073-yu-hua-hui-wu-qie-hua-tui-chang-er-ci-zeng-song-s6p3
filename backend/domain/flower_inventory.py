"""Preserve the de-rigging clearance and visual check of individually sealed bundles."""
from datetime import datetime
from typing import Annotated, Literal
from pydantic import BaseModel, Field, StringConstraints
from core.errors import DomainError

Code = Annotated[str, StringConstraints(pattern=r"^[A-Z0-9][A-Z0-9-]{2,35}$")]
Venue = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=120)]
Variety = Literal["gerbera", "carnation"]
Keeping = Literal["cool", "room"]


class LotInput(BaseModel):
    code: Code
    venue: Venue
    variety: Variety
    keeping: Keeping
    cleared_at: datetime


class BundleInput(BaseModel):
    code: Code
    stems: int = Field(ge=1, le=200, strict=True)
    displayable: bool
    assessed_at: datetime


def lot(conn, code):
    row = conn.execute("SELECT * FROM retired_arrangements WHERE code=%s", (code,)).fetchone()
    if row is None:
        raise DomainError(404, "Meeting floral lot not released for de-rigging")
    return row


def add(conn, data):
    if data.cleared_at.tzinfo is None:
        raise DomainError(422, "Retirement must have an explicit time offset")
    return conn.execute(
        "INSERT INTO retired_arrangements(code,venue,variety,keeping,cleared_at) "
        "VALUES (%(code)s,%(venue)s,%(variety)s,%(keeping)s,%(cleared_at)s) RETURNING *", data.model_dump(),
    ).fetchone()


def inspect(conn, code, data, actor):
    rec = lot(conn, code)
    if data.assessed_at.tzinfo is None or data.assessed_at < rec["cleared_at"]:
        raise DomainError(409, "Bundle inspection must follow the source venue's release")
    return conn.execute(
        "INSERT INTO flower_bundles(code,lot,stems,displayable,assessed_at,checked_by) "
        "VALUES (%s,%s,%s,%s,%s,%s) RETURNING *",
        (data.code, code, data.stems, data.displayable, data.assessed_at, actor),
    ).fetchone()
