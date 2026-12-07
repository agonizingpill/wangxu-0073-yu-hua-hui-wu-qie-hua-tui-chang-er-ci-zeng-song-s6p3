"""Meeting de-rigging, recipient commitments and actual flower pickup."""
from fastapi import APIRouter, Depends
from core.access import allow
from core.db import transaction
from domain import collection_desk, donation_selection, flower_inventory as flowers, recipient_promises

router = APIRouter(tags=["Retired flowers and secondary giving"])


@router.post("/lots", status_code=201)
def retired(data: flowers.LotInput, _user=Depends(allow("admin","operator"))):
    with transaction() as conn:
        return flowers.add(conn,data)


@router.post("/lots/{code}/bundles", status_code=201)
def inspect(code: flowers.Code, data: flowers.BundleInput,user=Depends(allow("operator"))):
    with transaction() as conn:
        return flowers.inspect(conn,code,data,user["username"])


@router.get("/lots/{code}")
def history(code: flowers.Code, _user=Depends(allow())):
    with transaction() as conn:
        row = flowers.lot(conn,code)
        bundles = conn.execute("SELECT * FROM flower_bundles WHERE lot=%s ORDER BY code", (code,)).fetchall()
        return {"lot": row, "bundles": bundles}


@router.post("/promises", status_code=201)
def pledge(data: recipient_promises.PromiseInput, _user=Depends(allow("admin","operator"))):
    with transaction() as conn:
        return recipient_promises.add(conn,data)


@router.get("/promises/{code}")
def promise(code: flowers.Code, _user=Depends(allow())):
    with transaction() as conn:
        return recipient_promises.load(conn,code)


@router.post("/offers", status_code=202)
def submit(data: donation_selection.OfferInput, _user=Depends(allow("operator","admin"))):
    with transaction() as conn:
        return donation_selection.propose(conn,data)


@router.get("/offers/{code}")
def detail(code: flowers.Code, _user=Depends(allow())):
    with transaction() as conn:
        row = donation_selection.proposal(conn,code)
        scores = conn.execute("SELECT * FROM residual_display WHERE offer=%s", (code,)).fetchone()
        pickup = conn.execute("SELECT * FROM recipient_pickups WHERE offer=%s", (code,)).fetchone()
        return {"offer": row, "bundles": donation_selection.subset(conn,code), "forecast": scores, "pickup": pickup}


@router.post("/offers/{code}/reserve", status_code=201)
def reserve(code: flowers.Code, data: collection_desk.ReserveInput,user=Depends(allow("admin"))):
    with transaction() as conn:
        row = donation_selection.proposal(conn,code,write=True,phase="scored")
        return collection_desk.reserve(conn,row,data,user["username"])


@router.post("/offers/{code}/pickup", status_code=201)
def pickup(code: flowers.Code, data: collection_desk.PickupInput,user=Depends(allow("operator"))):
    with transaction() as conn:
        row = donation_selection.proposal(conn,code,write=True,phase="reserved")
        return collection_desk.handoff(conn,row,data,user["username"])
