"""Reserve each physical bundle once and witness the exact, on-time handover."""
from datetime import datetime, timedelta
from pydantic import BaseModel, Field
from core.errors import DomainError
from domain import donation_selection, flower_inventory as flowers, recipient_promises


class ReserveInput(BaseModel):
    slip: flowers.Code


class PickupInput(BaseModel):
    recipient: flowers.Code
    actual_pickup: datetime
    receipt: flowers.Code
    bundles: list[flowers.Code] = Field(min_length=1, max_length=40)


def reserve(conn, offer, data, actor):
    model = conn.execute("SELECT probability FROM residual_display WHERE offer=%s", (offer["code"],)).fetchone()
    if model["probability"] < .75:
        raise DomainError(409, "The confirmed display deadline exceeds the lot's appearance confidence")
    row = conn.execute(
        "INSERT INTO donation_reservations(offer,promise,slip,approved_by) VALUES (%s,%s,%s,%s) RETURNING *",
        (offer["code"],offer["promise"],data.slip,actor),
    ).fetchone()
    for bundle in donation_selection.subset(conn, offer["code"]):
        conn.execute("INSERT INTO reserved_bundles(bundle,offer) VALUES (%s,%s)", (bundle["code"],offer["code"]))
    conn.execute("UPDATE donation_offers SET phase='reserved' WHERE code=%s", (offer["code"],))
    return row


def handoff(conn, offer, data, actor):
    need = recipient_promises.load(conn, offer["promise"])
    if need["recipient"] != data.recipient:
        raise DomainError(409, "Pickup recipient must match the signed display commitment")
    inspected = donation_selection.subset(conn, offer["code"])
    expected = {b["code"] for b in inspected}
    if set(data.bundles) != expected or len(data.bundles) != len(expected):
        raise DomainError(409, "Witness the entire reserved bundle subset exactly once")
    actual = data.actual_pickup
    earliest = max(need["pickup_at"]-timedelta(minutes=15), max(b["assessed_at"] for b in inspected))
    latest = min(need["pickup_at"]+timedelta(minutes=30),need["display_until"])
    if actual.tzinfo is None or not earliest <= actual < latest:
        raise DomainError(409, "Pickup is outside the promised recipient display window")
    row = conn.execute(
        "INSERT INTO recipient_pickups(offer,actual_pickup,receipt,verified_by) VALUES (%s,%s,%s,%s) RETURNING *",
        (offer["code"],actual,data.receipt,actor),
    ).fetchone()
    conn.execute("UPDATE donation_offers SET phase='handed_over' WHERE code=%s", (offer["code"],))
    return row
