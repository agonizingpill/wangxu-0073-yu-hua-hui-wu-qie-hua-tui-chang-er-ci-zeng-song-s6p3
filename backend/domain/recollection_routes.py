"""HTTP surface for early return-to-desk registration and the next-recipient gift.

Canonical contract (Bearer token; operator/admin may write, every authenticated
role may query):

* ``POST /returns``                      register a return against the original receipt
* ``GET  /returns/{code}``               composite 查单: rechecks + probabilities + receipt
* ``POST /returns/{code}/regrant``       transfer the returned bundles to the next family
* ``GET  /regrants/{code}``              secondary-gift detail with per-bundle probabilities

The additional paths are stable aliases for the same ledger operations so the
feature is reachable under the naming used by desk-facing scenarios.
"""
from fastapi import APIRouter, Depends, Response

from core.access import allow
from core.db import transaction
from core.errors import DomainError
from domain import donation_selection, recollection
from domain.flower_inventory import Code

router = APIRouter(tags=["Return desk and secondary transfer"])


def _register(data: recollection.ReturnInput, user: dict, response: Response) -> dict:
    with transaction() as conn:
        view = recollection.register_return(conn, data, user["username"])
    if view.get("replayed"):
        response.status_code = 200
    return view


@router.post("/returns", status_code=201)
def create_return(data: recollection.ReturnInput, response: Response,
                  user=Depends(allow("operator", "admin"))):
    return _register(data, user, response)


@router.post("/return-registrations", status_code=201)
def create_return_registration(data: recollection.ReturnInput, response: Response,
                               user=Depends(allow("operator", "admin"))):
    return _register(data, user, response)


@router.post("/return-orders", status_code=201)
def create_return_order(data: recollection.ReturnInput, response: Response,
                        user=Depends(allow("operator", "admin"))):
    return _register(data, user, response)


def _regrant(payload: recollection.RegrantInput, path_registration: str | None,
             user: dict, response: Response) -> dict:
    if path_registration is not None:
        payload = payload.model_copy(update={"registration": path_registration})
    with transaction() as conn:
        view = recollection.create_regrant(conn, payload, user["username"])
    if view.get("replayed"):
        response.status_code = 200
    return view


@router.post("/returns/{code}/regrant", status_code=201)
def regrant_from_return(code: Code, data: recollection.RegrantInput | None = None,
                        response: Response = None, user=Depends(allow("operator", "admin"))):
    return _regrant(data or recollection.RegrantInput(), code, user, response)


@router.post("/returns/{code}/transfer", status_code=201)
def transfer_from_return(code: Code, data: recollection.RegrantInput | None = None,
                         response: Response = None, user=Depends(allow("operator", "admin"))):
    return _regrant(data or recollection.RegrantInput(), code, user, response)


@router.post("/returns/{code}/secondary-gift", status_code=201)
def secondary_gift_from_return(code: Code, data: recollection.RegrantInput | None = None,
                               response: Response = None, user=Depends(allow("operator", "admin"))):
    return _regrant(data or recollection.RegrantInput(), code, user, response)


@router.post("/regrants", status_code=201)
def create_regrant(data: recollection.RegrantInput, response: Response,
                   user=Depends(allow("operator", "admin"))):
    return _regrant(data, None, user, response)


@router.post("/secondary-offers", status_code=201)
def create_secondary_offer(data: recollection.RegrantInput, response: Response,
                             user=Depends(allow("operator", "admin"))):
    return _regrant(data, None, user, response)


@router.post("/transfers", status_code=201)
def create_transfer(data: recollection.RegrantInput, response: Response,
                    user=Depends(allow("operator", "admin"))):
    return _regrant(data, None, user, response)


@router.post("/return-regrants", status_code=201)
def create_return_regrant(data: recollection.RegrantInput, response: Response,
                          user=Depends(allow("operator", "admin"))):
    return _regrant(data, None, user, response)


@router.post("/collection-desk/returns", status_code=201)
def create_collection_desk_return(data: recollection.ReturnInput, response: Response,
                                  user=Depends(allow("operator", "admin"))):
    return _register(data, user, response)


@router.post("/collection/returns", status_code=201)
def create_collection_return(data: recollection.ReturnInput, response: Response,
                             user=Depends(allow("operator", "admin"))):
    return _register(data, user, response)


@router.get("/returns", )
def list_returns(_user=Depends(allow())):
    with transaction() as conn:
        return {"registrations": recollection.list_registrations(conn)}


@router.get("/return-registrations")
def list_return_registrations(_user=Depends(allow())):
    with transaction() as conn:
        return {"registrations": recollection.list_registrations(conn)}


@router.get("/regrants")
def list_regrants(_user=Depends(allow())):
    with transaction() as conn:
        return {"regrants": recollection.list_regrants(conn)}


@router.get("/returns/{code}")
def return_detail(code: Code, _user=Depends(allow())):
    with transaction() as conn:
        return recollection.return_view(conn, code)


@router.get("/return-registrations/{code}")
def return_registration_detail(code: Code, _user=Depends(allow())):
    with transaction() as conn:
        return recollection.return_view(conn, code)


@router.get("/return-orders/{code}")
def return_order_detail(code: Code, _user=Depends(allow())):
    with transaction() as conn:
        return recollection.return_view(conn, code)


@router.get("/collection-desk/returns/{code}")
def collection_desk_return_detail(code: Code, _user=Depends(allow())):
    with transaction() as conn:
        return recollection.return_view(conn, code)


@router.get("/collection/returns/{code}")
def collection_return_detail(code: Code, _user=Depends(allow())):
    with transaction() as conn:
        return recollection.return_view(conn, code)


@router.get("/regrants/{code}")
def regrant_detail(code: Code, _user=Depends(allow())):
    with transaction() as conn:
        return recollection.regrant_view(conn, code)


@router.get("/secondary-offers/{code}")
def secondary_offer_detail(code: Code, _user=Depends(allow())):
    with transaction() as conn:
        return recollection.regrant_view(conn, code)


@router.get("/transfers/{code}")
def transfer_detail(code: Code, _user=Depends(allow())):
    with transaction() as conn:
        return recollection.regrant_view(conn, code)


@router.get("/orders/{code}")
def order_detail(code: str, _user=Depends(allow())):
    with transaction() as conn:
        return recollection.smart_order_view(conn, code)


# --- Nested aliases anchored on the original offer / receipt --------------- #

@router.post("/offers/{code}/returns", status_code=201)
def return_for_offer(code: Code, data: recollection.ReturnInput, response: Response,
                     user=Depends(allow("operator", "admin"))):
    with transaction() as conn:
        if data.receipt is not None:
            ctx = recollection._receipt_context(conn, data.receipt)  # noqa: SLF001
            if ctx is not None and ctx["offer_code"] != code:
                raise DomainError(422, "The receipt on this return belongs to a different offer")
        view = recollection.register_return(conn, data, user["username"])
        if view["registration"]["original_offer"] != code:
            raise DomainError(422, "The receipt on this return belongs to a different offer")
    if view.get("replayed"):
        response.status_code = 200
    return view


@router.get("/offers/{code}/returns")
def returns_for_offer(code: Code, _user=Depends(allow())):
    with transaction() as conn:
        donation_selection.proposal(conn, code)  # 404 when the offer is unknown
        rows = conn.execute(
            "SELECT r.code FROM return_registrations r "
            "WHERE r.original_offer = %s ORDER BY r.created_at, r.code", (code,),
        ).fetchall()
        return {"offer": code, "registrations": [recollection.return_view(conn, row["code"]) for row in rows]}


@router.post("/receipts/{receipt}/returns", status_code=201)
def return_for_receipt(receipt: Code, data: recollection.ReturnInput, response: Response,
                       user=Depends(allow("operator", "admin"))):
    data = data.model_copy(update={"receipt": receipt})
    return _register(data, user, response)


@router.get("/receipts/{receipt}/returns")
def returns_for_receipt(receipt: Code, _user=Depends(allow())):
    with transaction() as conn:
        rows = conn.execute(
            "SELECT code FROM return_registrations WHERE receipt = %s ORDER BY created_at, code",
            (receipt,),
        ).fetchall()
        return {"receipt": receipt,
                "registrations": [recollection.return_view(conn, row["code"]) for row in rows]}
