"""Capture the receiving party's actual pickup and display cutoff."""
from datetime import datetime, timedelta

from pydantic import BaseModel, Field, model_validator
from core.errors import DomainError
from domain import flower_inventory as flowers


class PromiseInput(BaseModel):
    code: flowers.Code
    recipient: flowers.Code
    display_space: flowers.Venue
    pickup_at: datetime
    display_until: datetime
    stem_limit: int = Field(default=500, ge=1, le=500, strict=True)
    # 接收方的束数上限（第二次赠送按“束”计数时使用；为空表示不限制束数）。
    bundle_limit: int | None = Field(default=None, ge=1, le=40, strict=True)

    @model_validator(mode="before")
    @classmethod
    def _accept_cap_aliases(cls, data):
        if not isinstance(data, dict):
            return data
        out = dict(data)
        if out.get("bundle_limit") is None:
            for alias in ("bundle_cap", "max_bundles", "bundle_max", "bundle_count_limit", "max_bundle_count"):
                if data.get(alias) is not None:
                    out["bundle_limit"] = data[alias]
                    break
        return out

    def add(self, conn):
        if not self.pickup_at.tzinfo or not self.display_until.tzinfo or not (
            timedelta(minutes=30) <= self.display_until - self.pickup_at <= timedelta(days=7)
        ):
            raise DomainError(422, "A receiving display needs an explicit pickup and a 30 minute to seven day commitment")
        return conn.execute(
            "INSERT INTO display_promises(code,recipient,display_space,pickup_at,display_until,stem_limit,bundle_limit) "
            "VALUES (%(code)s,%(recipient)s,%(display_space)s,%(pickup_at)s,%(display_until)s,%(stem_limit)s,%(bundle_limit)s) "
            "RETURNING *",
            self.model_dump(),
        ).fetchone()


def add(conn, data: PromiseInput):
    return data.add(conn)


def load(conn, code):
    row = conn.execute("SELECT * FROM display_promises WHERE code=%s", (code,)).fetchone()
    if row is None:
        raise DomainError(404, "Recipient's display commitment missing")
    return row
