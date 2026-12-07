"""Check a proposed subset against its physical venue lot and recipient commitment."""
from pydantic import BaseModel, Field
from core.errors import DomainError
from core.jobs import enqueue
from domain import flower_inventory as flowers, recipient_promises, weibull_appearance


class OfferInput(BaseModel):
    code: flowers.Code
    lot: flowers.Code
    promise: flowers.Code
    bundles: list[flowers.Code] = Field(min_length=1, max_length=40)


def proposal(conn, code, *, write=False, phase=None):
    row = conn.execute("SELECT * FROM donation_offers WHERE code=%s" + (" FOR UPDATE" if write else " FOR SHARE"),
                       (code,)).fetchone()
    if row is None:
        raise DomainError(404, "Flower donation offer missing")
    if phase is not None and row["phase"] != phase:
        raise DomainError(409, f"Donation offer needs phase {phase}")
    return row


def subset(conn, code):
    return conn.execute(
        "SELECT b.* FROM offered_bundles s JOIN flower_bundles b ON b.code=s.bundle "
        "WHERE s.offer=%s ORDER BY b.code", (code,),
    ).fetchall()


def propose(conn, data):
    flowers.lot(conn, data.lot)
    promise = recipient_promises.load(conn, data.promise)
    bundles = conn.execute("SELECT * FROM flower_bundles WHERE code=ANY(%s)", (data.bundles,)).fetchall()
    if len(bundles) != len(data.bundles) or any(b["lot"] != data.lot or not b["displayable"] for b in bundles):
        raise DomainError(409, "Choose a unique subset of inspected, displayable bundles from this source lot")
    if any(b["assessed_at"] > promise["pickup_at"] for b in bundles) or sum(b["stems"] for b in bundles) > promise["stem_limit"]:
        raise DomainError(409, "Chosen bundles must be checked before pickup and fit the space's stem limit")
    row = conn.execute(
        "INSERT INTO donation_offers(code,lot,promise) VALUES (%s,%s,%s) RETURNING *",
        (data.code, data.lot, data.promise),
    ).fetchone()
    for bundle in data.bundles:
        conn.execute("INSERT INTO offered_bundles(offer,bundle) VALUES (%s,%s)", (data.code,bundle))
    return {"offer": row, "job": enqueue(conn, "estimate_display_survival", {"code": data.code})}


def estimate(conn, code):
    chosen = proposal(conn, code, write=True, phase="queued")
    source = flowers.lot(conn, chosen["lot"])
    commitment = recipient_promises.load(conn, chosen["promise"])
    earliest = min(b["assessed_at"] for b in subset(conn, code))
    start = (earliest-source["cleared_at"]).total_seconds()/3600
    end = (commitment["display_until"]-source["cleared_at"]).total_seconds()/3600
    rows = conn.execute(
        "SELECT ref,duration_hours,lost_display FROM appearance_trials WHERE variety=%s AND keeping=%s ORDER BY ref",
        (source["variety"],source["keeping"]),
    ).fetchall()
    shape, scale, probability, censored, digest = weibull_appearance.remaining(rows,start,end)
    model = conn.execute(
        "INSERT INTO residual_display(offer,shape,scale_hours,probability,censored_count,trial_count,training_digest) "
        "VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING *",
        (code,shape,scale,probability,censored,len(rows),digest),
    ).fetchone()
    conn.execute("UPDATE donation_offers SET phase='scored' WHERE code=%s", (code,))
    return model
