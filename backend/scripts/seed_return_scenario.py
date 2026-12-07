"""Bootstrap the worked 2026-12-01 narrative for the early-return variant.

Builds the ORIGINAL chain from the README (LOT-SUN -> two sealed bundles ->
SHELTER-REC promise -> Weibull score -> admin reserve -> 14:12 scan pickup
against receipt RC-SHELTER-20261201) and then the new variant:

* the front hall ends early and returns the 10-stem bundle FL-10 to the
  collection desk under registration RET-SHELTER-EARLY-01, rechecked at
  16:30 as still displayable; FL-06 (6 stems) is kept until the original
  19:00 commitment;
* the returned bundle is transferred to the next family NEXT-NIGHT-COMMUNITY
  (promise PROMISE-NIGHT-01, pickup 18:30, display until 22:30, bundle cap 2)
  as regrant RG-NIGHT-01 with the per-bundle >= 0.75 probability gate.

Idempotent: fixed codes are reused; rerunning replays the ledger operations.

Run from backend/ with the service environment, e.g.:
    DATABASE_URL=... REDIS_URL=... PROJECT_ID=wangxu-0073 \\
    JWT_SECRET=... python -m scripts.seed_return_scenario
"""
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core.bootstrap import migrate
from core.db import transaction
from domain import (
    collection_desk, donation_selection, flower_inventory as flowers,
    recollection, recipient_promises,
)
from domain.flower_inventory import BundleInput
from domain.recipient_promises import PromiseInput
from scripts.seed_demo import demo

LOT = "LOT-SUN"
OPERATOR = "operator"
ADMIN = "admin"

BUNDLE_10 = "FL-10"
BUNDLE_06 = "FL-06"
ASSESSED_AT = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)

ORIGINAL_PROMISE = "PROMISE-SHELTER"
ORIGINAL_RECIPIENT = "SHELTER-REC"
ORIGINAL_OFFER = "OFFER-SHELTER-01"
RESERVE_SLIP = "SLIP-SHELTER-01"
ORIGINAL_RECEIPT = "RC-SHELTER-20261201"
PICKUP_AT = datetime(2026, 12, 1, 14, 12, tzinfo=timezone.utc)

RETURN_CODE = "RET-SHELTER-EARLY-01"
RETURN_RECEIVED_AT = datetime(2026, 12, 1, 16, 30, tzinfo=timezone.utc)

NEXT_PROMISE = "PROMISE-NIGHT-01"
NEXT_RECIPIENT = "NEXT-NIGHT-COMMUNITY"
NEXT_PICKUP = datetime(2026, 12, 1, 18, 30, tzinfo=timezone.utc)
NEXT_UNTIL = datetime(2026, 12, 1, 22, 30, tzinfo=timezone.utc)
REGRANT_CODE = "RG-NIGHT-01"


def _exists(conn, sql: str, params=()) -> bool:
    return conn.execute(sql, params).fetchone() is not None


def build():
    migrate()
    demo()
    summary: dict = {}
    with transaction() as conn:
        # --- two individually inspected bundles from the 12:00 holding check ---
        for code, stems in ((BUNDLE_10, 10), (BUNDLE_06, 6)):
            if not _exists(conn, "SELECT 1 FROM flower_bundles WHERE code=%s", (code,)):
                flowers.inspect(
                    conn, LOT,
                    BundleInput(code=code, stems=stems, displayable=True, assessed_at=ASSESSED_AT),
                    OPERATOR,
                )

        # --- original front-hall commitment: 14:00 collect, 19:00 end ---
        if not _exists(conn, "SELECT 1 FROM display_promises WHERE code=%s", (ORIGINAL_PROMISE,)):
            recipient_promises.add(conn, PromiseInput(
                code=ORIGINAL_PROMISE, recipient=ORIGINAL_RECIPIENT,
                display_space="Community Front Hall",
                pickup_at=datetime(2026, 12, 1, 14, 0, tzinfo=timezone.utc),
                display_until=datetime(2026, 12, 1, 19, 0, tzinfo=timezone.utc),
                stem_limit=100,
            ))

        # --- exact-bundle offer + synchronous Weibull score (worker-equivalent) ---
        offer = conn.execute(
            "SELECT * FROM donation_offers WHERE code=%s", (ORIGINAL_OFFER,),
        ).fetchone()
        if offer is None:
            donation_selection.propose(conn, donation_selection.OfferInput(
                code=ORIGINAL_OFFER, lot=LOT, promise=ORIGINAL_PROMISE,
                bundles=[BUNDLE_10, BUNDLE_06],
            ))
            offer = conn.execute(
                "SELECT * FROM donation_offers WHERE code=%s", (ORIGINAL_OFFER,),
            ).fetchone()
        if not _exists(conn, "SELECT 1 FROM residual_display WHERE offer=%s", (ORIGINAL_OFFER,)):
            donation_selection.estimate(conn, ORIGINAL_OFFER)

        # --- admin reserve (probability >= .75) and 14:12 exact scan pickup ---
        if not _exists(conn, "SELECT 1 FROM recipient_pickups WHERE receipt=%s", (ORIGINAL_RECEIPT,)):
            scored = donation_selection.proposal(conn, ORIGINAL_OFFER, write=True, phase="scored")
            if not _exists(conn, "SELECT 1 FROM donation_reservations WHERE offer=%s", (ORIGINAL_OFFER,)):
                collection_desk.reserve(
                    conn, scored, collection_desk.ReserveInput(slip=RESERVE_SLIP), ADMIN,
                )
            reserved = donation_selection.proposal(conn, ORIGINAL_OFFER, write=True, phase="reserved")
            collection_desk.handoff(
                conn, reserved,
                collection_desk.PickupInput(
                    recipient=ORIGINAL_RECIPIENT, actual_pickup=PICKUP_AT,
                    receipt=ORIGINAL_RECEIPT, bundles=[BUNDLE_10, BUNDLE_06],
                ),
                OPERATOR,
            )

        # --- NEW VARIANT: early return of FL-10 with per-bundle recheck ---
        return_view = recollection.register_return(conn, recollection.ReturnInput(
            code=RETURN_CODE, receipt=ORIGINAL_RECEIPT, bundles=[BUNDLE_10],
            rechecked_at=RETURN_RECEIVED_AT, displayable=True,
            note="Front hall ended early; FL-10 still standing, returned to collection desk",
        ), OPERATOR)

        # --- next family promise tonight with a two-bundle cap ---
        if not _exists(conn, "SELECT 1 FROM display_promises WHERE code=%s", (NEXT_PROMISE,)):
            recipient_promises.add(conn, PromiseInput(
                code=NEXT_PROMISE, recipient=NEXT_RECIPIENT,
                display_space="Songtai Night Neighborhood Gathering",
                pickup_at=NEXT_PICKUP, display_until=NEXT_UNTIL,
                stem_limit=200, bundle_limit=2,
            ))

        # --- transfer the returned bundle; per-bundle probability gate ---
        regrant_view = recollection.create_regrant(conn, recollection.RegrantInput(
            code=REGRANT_CODE, registration=RETURN_CODE, promise=NEXT_PROMISE,
            bundles=[BUNDLE_10],
        ), OPERATOR)

        summary = {
            "return_order": RETURN_CODE,
            "return_query": f"GET /returns/{RETURN_CODE}",
            "regrant_code": REGRANT_CODE,
            "regrant_query": f"GET /regrants/{REGRANT_CODE}",
            "original_receipt": ORIGINAL_RECEIPT,
            "kept_bundles": return_view["kept_bundles"],
            "rechecks": [
                {"bundle": row["bundle"], "displayable": row["recheck_displayable"],
                 "rechecked_at": row["rechecked_at"].isoformat()}
                for row in return_view["rechecks"]
            ],
            "probabilities": regrant_view["probabilities"],
            "min_probability": regrant_view["min_probability"],
            "replayed_return": return_view["replayed"],
            "replayed_regrant": regrant_view["replayed"],
        }
    print(json.dumps(summary, ensure_ascii=False, indent=2, default=str))
    return summary


if __name__ == "__main__":
    build()
