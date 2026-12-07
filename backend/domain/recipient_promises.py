"""Capture the receiving party's actual pickup and display cutoff."""
from datetime import datetime, timedelta
from pydantic import BaseModel, Field
from core.errors import DomainError
from domain import flower_inventory as flowers


class PromiseInput(BaseModel):
    code: flowers.Code
    recipient: flowers.Code
    display_space: flowers.Venue
    pickup_at: datetime
    display_until: datetime
    stem_limit: int = Field(ge=1, le=500, strict=True)


def add(conn, data):
    if not data.pickup_at.tzinfo or not data.display_until.tzinfo or not (
        timedelta(minutes=30) <= data.display_until-data.pickup_at <= timedelta(days=7)
    ):
        raise DomainError(422, "A receiving display needs an explicit pickup and a 30 minute to seven day commitment")
    return conn.execute(
        "INSERT INTO display_promises(code,recipient,display_space,pickup_at,display_until,stem_limit) "
        "VALUES (%(code)s,%(recipient)s,%(display_space)s,%(pickup_at)s,%(display_until)s,%(stem_limit)s) RETURNING *",
        data.model_dump(),
    ).fetchone()


def load(conn, code):
    row = conn.execute("SELECT * FROM display_promises WHERE code=%s", (code,)).fetchone()
    if row is None:
        raise DomainError(404, "Recipient's display commitment missing")
    return row
