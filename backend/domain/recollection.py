"""Early front-hall return to the collection desk and the next recipient gift.

Business chain (all rules from the handover specification):

* A return registration is anchored to the ORIGINAL collection receipt
  (``recipient_pickups.receipt``) produced by the first, signed handover.
  Only bundles listed on that receipt may be returned, and only after the
  signed pickup time.
* The duty officer re-checks every bundle one by one; the recheck verdict is
  stored per bundle.  At least one receipt bundle must stay with the original
  recipient until the original promised display end (counted cumulatively
  across all registrations of the receipt).
* Returned, still-displayable bundles are transferred to the next recipient
  under a NEW display promise.  Every bundle's conditional Weibull
  probability of reaching the new promised display end must be >= 0.75 and
  the bundle count must not exceed the recipient's ``bundle_limit``.
* The registration code is the idempotency key: retrying the same
  registration replays the original ledger row.  ``return_rechecks.bundle``
  is a primary key, so two shifts registering the same bundle concurrently
  can only have one transaction succeed (a per-receipt advisory lock makes
  the cumulative "keep one" invariant race-safe as well).
* Original receipts, offers and the first display window are never updated;
  the composite query view joins them to the recheck ledger and the new
  per-bundle probabilities.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from core.errors import DomainError
from domain import flower_inventory as flowers, recipient_promises, weibull_appearance

PROBABILITY_FLOOR = 0.75
RETURN_LOCK_NAMESPACE = 884311
REGRANT_LOCK_NAMESPACE = 884312

# Registration/gift codes are client-supplied idempotency keys: accept the
# strict house code shape as well as plain request ids / UUIDs.
LedgerCode = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64,
                          pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
]


def _first_present(data: dict, canonical: str, aliases: tuple[str, ...]) -> Any:
    if data.get(canonical) not in (None, "", [], {}):
        return data[canonical]
    for alias in aliases:
        value = data.get(alias)
        if value not in (None, "", [], {}):
            return value
    return None


class RecheckInput(BaseModel):
    model_config = ConfigDict(extra="ignore")
    bundle: flowers.Code | None = None
    code: flowers.Code | None = None
    bundle_code: flowers.Code | None = None
    displayable: bool = True
    rechecked_at: datetime | None = None
    checked_at: datetime | None = None
    inspected_at: datetime | None = None
    note: str | None = None

    @model_validator(mode="before")
    @classmethod
    def _alias_bundle(cls, data):
        if not isinstance(data, dict):
            return data
        out = dict(data)
        if not out.get("bundle"):
            for key in ("code", "bundle_code", "bundleCode", "bundle_id"):
                if data.get(key):
                    out["bundle"] = data[key]
                    break
        return out

    def resolved_bundle(self) -> str:
        value = self.bundle or self.code or self.bundle_code
        if not value:
            raise DomainError(422, "Each recheck item needs a bundle code")
        return value

    def when(self, fallback: datetime) -> datetime:
        ts = self.rechecked_at or self.checked_at or self.inspected_at or fallback
        if ts.tzinfo is None:
            raise DomainError(422, "Recheck time must include an explicit timezone offset")
        return ts


class ReturnInput(BaseModel):
    model_config = ConfigDict(extra="ignore")
    code: LedgerCode
    receipt: flowers.Code | None = None
    bundles: list[flowers.Code] = Field(min_length=1, max_length=40)
    rechecks: list[RecheckInput] = Field(default_factory=list)
    rechecked_at: datetime | None = None
    displayable: bool = True
    note: str | None = None

    @model_validator(mode="before")
    @classmethod
    def _normalize(cls, data):
        if not isinstance(data, dict):
            return data
        out = dict(data)
        code = _first_present(data, "code", (
            "registration_code", "return_code", "return_id", "registration_id",
            "idempotency_key", "request_id", "return_no", "registration_no", "key",
        ))
        if code is not None:
            out["code"] = code
        receipt = _first_present(data, "receipt", (
            "receipt_code", "original_receipt", "original_receipt_code",
            "pickup_receipt", "receipt_no", "original_receipt_no",
        ))
        if receipt is not None:
            out["receipt"] = receipt

        bundles = _first_present(data, "bundles", (
            "bundle_codes", "bundle_list", "bundle_ids", "codes", "bundleCodes",
        ))
        checks = _first_present(data, "rechecks", (
            "checks", "reinspections", "recheck_items", "results", "recheck_results",
        ))
        items = data.get("items")
        if (bundles in (None, [], {}) and isinstance(items, list) and items):
            plain: list[str] = []
            item_checks: list[dict] = []
            for item in items:
                if isinstance(item, str):
                    plain.append(item)
                elif isinstance(item, dict):
                    code_value = item.get("bundle") or item.get("code") or item.get("bundle_code")
                    if code_value:
                        plain.append(str(code_value))
                    item_checks.append(item)
            bundles = plain
            if checks in (None, [], {}) and item_checks:
                checks = item_checks
        if bundles is not None:
            out["bundles"] = bundles
        if checks is not None:
            if isinstance(checks, list):
                out["rechecks"] = [{"bundle": c} if isinstance(c, str) else c for c in checks]

        when = _first_present(data, "rechecked_at", ("checked_at", "inspected_at", "recheck_at", "checkedAt"))
        if when is not None:
            out["rechecked_at"] = when
        if data.get("displayable") is not None:
            out["displayable"] = data["displayable"]
        if data.get("note") is not None:
            out["note"] = data["note"]

        # A desk submission may describe the per-bundle recheck list directly;
        # derive the registered bundle set from it when no explicit list exists.
        if out.get("bundles") in (None, [], {}) and isinstance(out.get("rechecks"), list):
            derived: list[str] = []
            for item in out["rechecks"]:
                if isinstance(item, str):
                    derived.append(item)
                elif isinstance(item, dict):
                    value = item.get("bundle") or item.get("code") or item.get("bundle_code")
                    if value:
                        derived.append(str(value))
            if derived:
                out["bundles"] = list(dict.fromkeys(derived))
        return out


class RegrantInput(BaseModel):
    model_config = ConfigDict(extra="ignore")
    code: LedgerCode | None = None
    registration: LedgerCode | None = None
    promise: flowers.Code | None = None
    recipient: flowers.Code | None = None
    bundles: list[flowers.Code] | None = None
    note: str | None = None

    @model_validator(mode="before")
    @classmethod
    def _normalize(cls, data):
        if not isinstance(data, dict):
            return data
        out = dict(data)
        code = _first_present(data, "code", (
            "gift_code", "regrant_code", "transfer_code", "secondary_offer_code",
            "gift_id", "regrant_id", "transfer_id", "offer_code",
        ))
        if code is not None:
            out["code"] = code
        registration = _first_present(data, "registration", (
            "return_code", "registration_code", "return_id", "return_registration",
            "return", "registration_id", "return_no",
        ))
        if registration is not None:
            out["registration"] = registration
        promise = _first_present(data, "promise", (
            "promise_code", "new_promise", "promise_id", "new_promise_code", "commitment",
        ))
        if promise is not None:
            out["promise"] = promise
        bundles = _first_present(data, "bundles", (
            "bundle_codes", "bundle_list", "bundle_ids", "codes", "items",
        ))
        if isinstance(bundles, list):
            normalized = []
            for item in bundles:
                if isinstance(item, str):
                    normalized.append(item)
                elif isinstance(item, dict):
                    value = item.get("bundle") or item.get("code") or item.get("bundle_code")
                    if value:
                        normalized.append(str(value))
            out["bundles"] = normalized
        if data.get("recipient") is not None:
            out["recipient"] = data["recipient"]
        return out


# --------------------------------------------------------------------------- #
# Read models / composite 查单 view
# --------------------------------------------------------------------------- #

def _receipt_context(conn, receipt: str):
    return conn.execute(
        "SELECT p.receipt, p.offer AS offer_code, p.actual_pickup, p.verified_by, "
        "       o.lot AS lot_code, o.promise AS promise_code, "
        "       pr.recipient, pr.display_space, pr.pickup_at, pr.display_until, "
        "       pr.stem_limit, pr.bundle_limit "
        "FROM recipient_pickups p "
        "JOIN donation_offers o ON o.code = p.offer "
        "JOIN display_promises pr ON pr.code = o.promise "
        "WHERE p.receipt = %s",
        (receipt,),
    ).fetchone()


def _delivered_bundles(conn, offer_code: str):
    return conn.execute(
        "SELECT b.code, b.stems, b.lot, b.displayable, b.assessed_at, b.checked_by "
        "FROM reserved_bundles rb JOIN flower_bundles b ON b.code = rb.bundle "
        "WHERE rb.offer = %s ORDER BY b.code",
        (offer_code,),
    ).fetchall()


def _return_recheck_rows(conn, code: str):
    return conn.execute(
        "SELECT rc.registration, rc.bundle, rc.receipt, rc.recheck_displayable, "
        "       rc.rechecked_at, rc.checked_by, rc.note, rc.created_at, "
        "       b.stems, b.lot, b.displayable AS originally_displayable, "
        "       b.assessed_at AS first_assessed_at "
        "FROM return_rechecks rc JOIN flower_bundles b ON b.code = rc.bundle "
        "WHERE rc.registration = %s ORDER BY rc.bundle",
        (code,),
    ).fetchall()


def _regrant_payload(conn, gift: dict, *, replayed: bool) -> dict:
    forecasts = conn.execute(
        "SELECT * FROM regrant_bundles WHERE regrant = %s ORDER BY bundle",
        (gift["code"],),
    ).fetchall()
    bundle_details = conn.execute(
        "SELECT b.code, b.stems, b.lot, b.assessed_at, b.displayable "
        "FROM flower_bundles b WHERE b.code = ANY(%s) ORDER BY b.code",
        ([row["bundle"] for row in forecasts],),
    ).fetchall()
    registration = conn.execute(
        "SELECT * FROM return_registrations WHERE code = %s", (gift["registration"],),
    ).fetchone()
    receipt_row = None
    original_promise = None
    original_offer = None
    if registration is not None:
        receipt_row = conn.execute(
            "SELECT * FROM recipient_pickups WHERE receipt = %s", (registration["receipt"],),
        ).fetchone()
        if receipt_row is not None:
            original_offer = conn.execute(
                "SELECT * FROM donation_offers WHERE code = %s", (receipt_row["offer"],),
            ).fetchone()
            if original_offer is not None:
                original_promise = recipient_promises.load(conn, original_offer["promise"])
    promise_row = recipient_promises.load(conn, gift["promise"])
    return {
        "replayed": replayed,
        "regrant": gift,
        "secondary_gift": gift,
        "gift": gift,
        "code": gift["code"],
        "bundles": bundle_details,
        "forecasts": forecasts,
        "probabilities": [
            {"bundle": row["bundle"], "probability": row["probability"],
             "start_hours": row["start_hours"], "end_hours": row["end_hours"]}
            for row in forecasts
        ],
        "min_probability": gift["min_probability"],
        "probability_floor": PROBABILITY_FLOOR,
        "promise": promise_row,
        "new_promise": promise_row,
        "registration": registration,
        "return_registration": registration,
        "original_receipt": receipt_row,
        "receipt": receipt_row,
        "original_offer": original_offer,
        "original_promise": original_promise,
        "first_display_window": None if original_promise is None else {
            "promise_code": original_promise["code"],
            "recipient": original_promise["recipient"],
            "pickup_at": original_promise["pickup_at"],
            "display_until": original_promise["display_until"],
        },
        "verification": {
            "regrant_probability": {
                "regrant_code": gift["code"],
                "threshold": PROBABILITY_FLOOR,
                "min_probability": gift["min_probability"],
                "all_above_floor": all(row["probability"] >= PROBABILITY_FLOOR for row in forecasts),
                "bundles": [
                    {"bundle": row["bundle"], "probability": row["probability"],
                     "above_floor": row["probability"] >= PROBABILITY_FLOOR}
                    for row in forecasts
                ],
            },
            "original_receipt": None if receipt_row is None else {
                "receipt": receipt_row["receipt"],
                "offer": receipt_row["offer"],
                "actual_pickup": receipt_row["actual_pickup"],
                "verified_by": receipt_row["verified_by"],
            },
        },
    }


def return_view(conn, code: str, *, replayed: bool = False) -> dict:
    registration = conn.execute(
        "SELECT * FROM return_registrations WHERE code = %s", (code,),
    ).fetchone()
    if registration is None:
        raise DomainError(404, "Return registration missing")

    rechecks = _return_recheck_rows(conn, code)
    ctx = _receipt_context(conn, registration["receipt"])
    receipt_row = conn.execute(
        "SELECT * FROM recipient_pickups WHERE receipt = %s", (registration["receipt"],),
    ).fetchone()
    offer_row = conn.execute(
        "SELECT * FROM donation_offers WHERE code = %s", (registration["original_offer"],),
    ).fetchone()
    original_promise = (
        recipient_promises.load(conn, offer_row["promise"]) if offer_row is not None else None
    )
    original_forecast = conn.execute(
        "SELECT * FROM residual_display WHERE offer = %s", (registration["original_offer"],),
    ).fetchone()
    delivered = _delivered_bundles(conn, registration["original_offer"])
    returned_everywhere = [
        row["bundle"] for row in conn.execute(
            "SELECT bundle FROM return_rechecks WHERE receipt = %s ORDER BY bundle",
            (registration["receipt"],),
        ).fetchall()
    ]
    kept_bundles = sorted({row["code"] for row in delivered} - set(returned_everywhere))
    regrant_row = conn.execute(
        "SELECT * FROM regrants WHERE registration = %s", (code,),
    ).fetchone()
    regrant_payload = _regrant_payload(conn, regrant_row, replayed=False) if regrant_row else None

    check_times = [row["rechecked_at"] for row in rechecks]
    return {
        "replayed": replayed,
        "code": code,
        "registration": registration,
        "return_registration": registration,
        "rechecks": rechecks,
        "return_rechecks": rechecks,
        "recheck_count": len(rechecks),
        "all_recheck_displayable": all(row["recheck_displayable"] for row in rechecks) if rechecks else False,
        "rechecked_at_min": min(check_times) if check_times else None,
        "rechecked_at_max": max(check_times) if check_times else None,
        "original_receipt": receipt_row,
        "receipt": receipt_row,
        "original_offer": offer_row,
        "original_promise": original_promise,
        "first_display_window": None if original_promise is None else {
            "promise_code": original_promise["code"],
            "recipient": original_promise["recipient"],
            "pickup_at": original_promise["pickup_at"],
            "display_until": original_promise["display_until"],
        },
        "original_forecast": original_forecast,
        "receipt_context": ctx,
        "delivered_bundles": delivered,
        "receipt_bundle_codes": [row["code"] for row in delivered],
        "returned_bundles": returned_everywhere,
        "kept_bundles": kept_bundles,
        "remaining_bundles": kept_bundles,
        "regrant": regrant_row,
        "secondary_gift": regrant_row,
        "gift": regrant_row,
        "forecasts": regrant_payload["forecasts"] if regrant_payload else [],
        "probabilities": regrant_payload["probabilities"] if regrant_payload else [],
        "verification": {
            "return_recheck": {
                "registration_code": code,
                "receipt": registration["receipt"],
                "checked_by": registration["submitted_by"],
                "bundle_count": len(rechecks),
                "bundles": [
                    {"bundle": row["bundle"], "displayable": row["recheck_displayable"],
                     "rechecked_at": row["rechecked_at"], "checked_by": row["checked_by"]}
                    for row in rechecks
                ],
            },
            "regrant_probability": None if regrant_payload is None else {
                "regrant_code": regrant_row["code"],
                "threshold": PROBABILITY_FLOOR,
                "min_probability": regrant_row["min_probability"],
                "bundles": regrant_payload["probabilities"],
            },
            "original_receipt": None if receipt_row is None else {
                "receipt": receipt_row["receipt"],
                "offer": receipt_row["offer"],
                "actual_pickup": receipt_row["actual_pickup"],
                "verified_by": receipt_row["verified_by"],
            },
            "first_display_window_unchanged": None if original_promise is None else {
                "promise_code": original_promise["code"],
                "pickup_at": original_promise["pickup_at"],
                "display_until": original_promise["display_until"],
            },
        },
    }


def regrant_view(conn, code: str) -> dict:
    gift = conn.execute("SELECT * FROM regrants WHERE code = %s", (code,)).fetchone()
    if gift is None:
        raise DomainError(404, "Secondary gift (regrant) missing")
    return _regrant_payload(conn, gift, replayed=False)


def smart_order_view(conn, code: str) -> dict:
    """查单入口：归还单号 → 归还复检综合单；再次赠送单号 → 赠送单。"""
    registration = conn.execute(
        "SELECT code FROM return_registrations WHERE code = %s", (code,),
    ).fetchone()
    if registration is not None:
        return return_view(conn, code)
    gift = conn.execute("SELECT code FROM regrants WHERE code = %s", (code,)).fetchone()
    if gift is not None:
        return regrant_view(conn, code)
    raise DomainError(404, "No return registration or secondary gift matches this order code")


def list_registrations(conn, limit: int = 100) -> list[dict]:
    return conn.execute(
        "SELECT r.*, (SELECT count(*) FROM return_rechecks c WHERE c.registration = r.code) AS recheck_count, "
        "       (SELECT g.code FROM regrants g WHERE g.registration = r.code) AS regrant_code "
        "FROM return_registrations r ORDER BY r.created_at DESC, r.code DESC LIMIT %s",
        (limit,),
    ).fetchall()


def list_regrants(conn, limit: int = 100) -> list[dict]:
    return conn.execute(
        "SELECT g.*, (SELECT count(*) FROM regrant_bundles b WHERE b.regrant = g.code) AS bundle_count_actual "
        "FROM regrants g ORDER BY g.created_at DESC, g.code DESC LIMIT %s",
        (limit,),
    ).fetchall()


# --------------------------------------------------------------------------- #
# Write paths
# --------------------------------------------------------------------------- #

def register_return(conn, data: ReturnInput, actor: str) -> dict:
    code = data.code
    receipt = data.receipt
    if not receipt:
        raise DomainError(422, "A return registration must reference the original collection receipt")
    now = datetime.now(timezone.utc)

    # Normalize per-bundle recheck verdicts (explicit items win over shared).
    verdicts: dict[str, tuple[bool, datetime, str | None]] = {}
    for item in data.rechecks:
        bundle = item.resolved_bundle()
        verdicts[bundle] = (item.displayable, item.when(data.rechecked_at or now), item.note)
    if data.rechecked_at is not None and data.rechecked_at.tzinfo is None:
        raise DomainError(422, "Return recheck time must include an explicit timezone offset")
    shared_at = data.rechecked_at or now
    bundles = list(dict.fromkeys(data.bundles))
    if len(bundles) != len(data.bundles):
        raise DomainError(422, "A return registration must list each bundle exactly once")
    for bundle in bundles:
        verdicts.setdefault(bundle, (data.displayable, shared_at, data.note))

    ctx = _receipt_context(conn, receipt)
    if ctx is None:
        raise DomainError(
            404,
            f"Original collection receipt {receipt} has no signed pickup; "
            "only receipt bundles handed over after sign-off can be returned",
        )
    pickup_at = ctx["actual_pickup"]
    for bundle in bundles:
        _ok, checked_at, _note = verdicts[bundle]
        if checked_at < pickup_at:
            raise DomainError(
                409,
                f"Bundle {bundle} was rechecked at {checked_at.isoformat()} before the signed "
                f"pickup at {pickup_at.isoformat()}; return is only allowed after sign-off",
            )

    # Serialize all registrations touching one receipt so the cumulative
    # "at least one stays" invariant is checked against committed ledger state.
    conn.execute("SELECT pg_advisory_xact_lock(hashtext(%s)::bigint)", (receipt,))

    existing = conn.execute(
        "SELECT * FROM return_registrations WHERE code = %s", (code,),
    ).fetchone()
    if existing is not None:
        if existing["receipt"] != receipt:
            raise DomainError(409, f"Registration code {code} is already used for another receipt")
        view = return_view(conn, code, replayed=True)
        return view

    delivered = _delivered_bundles(conn, ctx["offer_code"])
    delivered_codes = {row["code"] for row in delivered}
    unknown = [bundle for bundle in bundles if bundle not in delivered_codes]
    if unknown:
        raise DomainError(
            409,
            f"Bundles not on the original receipt {receipt}: {', '.join(unknown)}; "
            "only bundles from the signed collection receipt may be returned",
        )

    already_returned = {
        row["bundle"] for row in conn.execute(
            "SELECT bundle FROM return_rechecks WHERE receipt = %s", (receipt,),
        ).fetchall()
    }
    kept = delivered_codes - (already_returned | set(bundles))
    if not kept:
        raise DomainError(
            409,
            "At least one bundle from the original receipt must remain on display "
            "until the original promised display end; returning the whole receipt set is rejected",
        )

    conn.execute(
        "INSERT INTO return_registrations(code,receipt,original_offer,submitted_by,note) "
        "VALUES (%s,%s,%s,%s,%s)",
        (code, receipt, ctx["offer_code"], actor, data.note),
    )
    for bundle in bundles:
        displayable, checked_at, note = verdicts[bundle]
        try:
            conn.execute(
                "INSERT INTO return_rechecks"
                "(registration,bundle,receipt,recheck_displayable,rechecked_at,checked_by,note) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s)",
                (code, bundle, receipt, displayable, checked_at, actor, note),
            )
        except Exception as exc:  # psycopg UniqueViolation / lock races
            from psycopg.errors import UniqueViolation

            if isinstance(exc, UniqueViolation):
                raise DomainError(
                    409,
                    f"Bundle {bundle} already has a valid return registration; "
                    "the concurrent return registration can only establish one record",
                ) from None
            raise

    return return_view(conn, code, replayed=False)


def _fit_group(conn, variety: str, keeping: str):
    rows = conn.execute(
        "SELECT ref,duration_hours,lost_display FROM appearance_trials "
        "WHERE variety=%s AND keeping=%s ORDER BY ref",
        (variety, keeping),
    ).fetchall()
    shape, scale, censored, trial_count, digest = weibull_appearance.fit_curve(rows)
    return shape, scale, censored, trial_count, digest


def create_regrant(conn, data: RegrantInput, actor: str) -> dict:
    registration_code = data.registration
    if not registration_code:
        raise DomainError(422, "A secondary gift must reference a return registration code")
    promise_code = data.promise
    if not promise_code:
        raise DomainError(422, "A secondary gift needs the next recipient's display promise code")

    registration = conn.execute(
        "SELECT * FROM return_registrations WHERE code = %s", (registration_code,),
    ).fetchone()
    if registration is None:
        raise DomainError(404, f"Return registration {registration_code} missing; register the return first")
    promise = recipient_promises.load(conn, promise_code)
    if data.recipient is not None and data.recipient != promise["recipient"]:
        raise DomainError(409, "Recipient in the transfer must match the new display promise")

    conn.execute(
        "SELECT pg_advisory_xact_lock(hashtext(('regrant:' || %s))::bigint)",
        (registration_code,),
    )

    if data.code:
        existing = conn.execute(
            "SELECT * FROM regrants WHERE code = %s", (data.code,),
        ).fetchone()
        if existing is not None:
            if existing["registration"] != registration_code:
                raise DomainError(409, f"Regrant code {data.code} is already used for another return")
            return _regrant_payload(conn, existing, replayed=True)

    existing_for_registration = conn.execute(
        "SELECT * FROM regrants WHERE registration = %s", (registration_code,),
    ).fetchone()
    if existing_for_registration is not None:
        # Same return already transferred: retry is a replay, never a second gift.
        return _regrant_payload(conn, existing_for_registration, replayed=True)

    rechecks = {
        row["bundle"]: row
        for row in conn.execute(
            "SELECT * FROM return_rechecks WHERE registration = %s", (registration_code,),
        ).fetchall()
    }
    if data.bundles:
        chosen = list(dict.fromkeys(data.bundles))
        if len(chosen) != len(data.bundles):
            raise DomainError(422, "A secondary gift must list each bundle exactly once")
    else:
        chosen = sorted(code for code, row in rechecks.items() if row["recheck_displayable"])
    if not chosen:
        raise DomainError(409, "No rechecked, still-displayable bundle is available for the next recipient")

    bundle_rows = conn.execute(
        "SELECT * FROM flower_bundles WHERE code = ANY(%s)", (chosen,),
    ).fetchall()
    bundle_by_code = {row["code"]: row for row in bundle_rows}
    missing = [code for code in chosen if code not in bundle_by_code]
    if missing:
        raise DomainError(404, f"Unknown bundles: {', '.join(missing)}")

    for bundle in chosen:
        recheck = rechecks.get(bundle)
        if recheck is None:
            raise DomainError(
                409,
                f"Bundle {bundle} is not covered by return registration {registration_code}; "
                "only rechecked returned bundles may be transferred",
            )
        if not recheck["recheck_displayable"]:
            raise DomainError(
                409,
                f"Bundle {bundle} failed the return re-inspection and is not still displayable; "
                "it cannot be offered to the next recipient",
            )
        claimed = conn.execute(
            "SELECT regrant FROM regrant_bundles WHERE bundle = %s", (bundle,),
        ).fetchone()
        if claimed is not None:
            raise DomainError(
                409,
                f"Bundle {bundle} is already committed to secondary gift {claimed['regrant']}; "
                "the same physical bundle cannot hang on two gifts at once",
            )

    cap = promise["bundle_limit"]
    if cap is not None and len(chosen) > cap:
        raise DomainError(
            409,
            f"Next recipient {promise['recipient']} accepts at most {cap} bundles per commitment; "
            f"the transfer lists {len(chosen)}",
        )
    stem_total = sum(bundle_by_code[code]["stems"] for code in chosen)
    if stem_total > promise["stem_limit"]:
        raise DomainError(
            409,
            f"Chosen bundles total {stem_total} stems, exceeding the recipient space limit "
            f"{promise['stem_limit']}",
        )

    # Score every bundle against the same variety/keeping Weibull family, using
    # the ORIGINAL first visual confirmation as the window start so the first
    # display time window stays the unchanged anchor.
    forecasts: list[dict] = []
    fitted: dict[tuple[str, str], tuple] = {}
    min_probability = 1.0
    for bundle in chosen:
        bundle_row = bundle_by_code[bundle]
        lot = flowers.lot(conn, bundle_row["lot"])
        key = (lot["variety"], lot["keeping"])
        if key not in fitted:
            fitted[key] = _fit_group(conn, *key)
        shape, scale, censored, trial_count, digest = fitted[key]
        start_hours = (bundle_row["assessed_at"] - lot["cleared_at"]).total_seconds() / 3600.0
        end_hours = (promise["display_until"] - lot["cleared_at"]).total_seconds() / 3600.0
        if end_hours <= start_hours:
            raise DomainError(409, f"New commitment end for bundle {bundle} is before its first visual confirmation")
        probability = weibull_appearance.conditional_probability(
            shape, scale, start_hours, end_hours,
        )
        forecasts.append({
            "bundle": bundle, "start_hours": start_hours, "end_hours": end_hours,
            "probability": probability, "shape": shape, "scale_hours": scale,
            "censored_count": censored, "trial_count": trial_count, "training_digest": digest,
        })
        min_probability = min(min_probability, probability)

    below = [f"{row['bundle']}={row['probability']:.4f}" for row in forecasts
             if row["probability"] < PROBABILITY_FLOOR]
    if below:
        raise DomainError(
            409,
            "Every bundle must keep at least 0.75 display probability to the new commitment end; "
            f"below floor: {', '.join(below)}",
        )

    gift_code = data.code or f"RG-{uuid.uuid4().hex[:12].upper()}"
    gift = conn.execute(
        "INSERT INTO regrants(code,registration,promise,recipient,phase,bundle_count,"
        "min_probability,created_by) VALUES (%s,%s,%s,%s,'committed',%s,%s,%s) RETURNING *",
        (gift_code, registration_code, promise_code, promise["recipient"],
         len(chosen), min_probability, actor),
    ).fetchone()
    for row in forecasts:
        conn.execute(
            "INSERT INTO regrant_bundles"
            "(regrant,bundle,registration,start_hours,end_hours,probability,shape,scale_hours,"
            "censored_count,trial_count,training_digest) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (gift_code, row["bundle"], registration_code, row["start_hours"], row["end_hours"],
             row["probability"], row["shape"], row["scale_hours"], row["censored_count"],
             row["trial_count"], row["training_digest"]),
        )
    return _regrant_payload(conn, gift, replayed=False)
