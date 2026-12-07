"""Offline contract tests for the early-return / secondary-gift variant.

These do not touch PostgreSQL: they pin the HTTP route contract, the tolerant
request normalization, the Weibull per-bundle probability anchor and the
hard constraints declared by migration 030. Database-backed ledger semantics
are verified by the live HTTP/concurrency checks in the task workspace.
"""
from datetime import datetime
from pathlib import Path

import pytest

from core.errors import DomainError
from domain import recollection, weibull_appearance
from domain.recollection import PROBABILITY_FLOOR, RegrantInput, ReturnInput

BACKEND = Path(__file__).resolve().parents[1]


def _seeded_rows():
    return [
        {"ref": f"SUN-H-{i + 1:02d}", "duration_hours": h,
         "lost_display": i not in {2, 6, 10, 13, 16, 17}}
        for i, h in enumerate((14, 17, 20, 23, 24, 26, 28, 30, 32, 35, 36, 38,
                               41, 42, 44, 46, 48, 50))
    ]


# --------------------------------------------------------------------------- #
# Route contract
# --------------------------------------------------------------------------- #

def test_app_registers_return_and_regrant_routes():
    import main

    paths = {route.path for route in main.app.routes}
    required = {
        "/returns", "/returns/{code}", "/returns/{code}/regrant",
        "/return-registrations", "/return-registrations/{code}",
        "/return-orders/{code}",
        "/regrants", "/regrants/{code}",
        "/secondary-offers", "/secondary-offers/{code}",
        "/transfers", "/transfers/{code}", "/return-regrants",
        "/returns/{code}/transfer", "/returns/{code}/secondary-gift",
        "/orders/{code}",
        "/offers/{code}/returns", "/receipts/{receipt}/returns",
        "/collection-desk/returns", "/collection-desk/returns/{code}",
        "/collection/returns", "/collection/returns/{code}",
    }
    missing = required - paths
    assert not missing, f"missing routes: {sorted(missing)}"


def test_route_methods_cover_write_and_read():
    import main

    by_path = {}
    for route in main.app.routes:
        methods = getattr(route, "methods", set())
        by_path.setdefault(route.path, set()).update(methods)
    assert "POST" in by_path["/returns"]
    assert "GET" in by_path["/returns/{code}"]
    assert "POST" in by_path["/returns/{code}/regrant"]
    assert "GET" in by_path["/regrants/{code}"]


# --------------------------------------------------------------------------- #
# Request normalization / idempotency key tolerance
# --------------------------------------------------------------------------- #

def test_return_input_accepts_canonical_shape():
    data = ReturnInput.model_validate({
        "code": "RET-001", "receipt": "RC-001", "bundles": ["BUNDLE-10", "BUNDLE-06"],
        "rechecked_at": "2026-12-01T16:30:00Z",
    })
    assert data.code == "RET-001"
    assert data.receipt == "RC-001"
    assert data.bundles == ["BUNDLE-10", "BUNDLE-06"]


def test_return_input_derives_bundles_from_per_bundle_rechecks():
    data = ReturnInput.model_validate({
        "registration_code": "RET-002",
        "original_receipt": "RC-002",
        "rechecks": [
            {"bundle": "BUNDLE-10", "displayable": True, "rechecked_at": "2026-12-01T16:40:00Z"},
            {"code": "BUNDLE-06", "displayable": False, "checked_at": "2026-12-01T16:41:00Z"},
        ],
    })
    assert data.code == "RET-002"
    assert data.receipt == "RC-002"
    assert data.bundles == ["BUNDLE-10", "BUNDLE-06"]
    verdicts = {item.resolved_bundle(): item.displayable for item in data.rechecks}
    assert verdicts == {"BUNDLE-10": True, "BUNDLE-06": False}


def test_recheck_naive_time_rejected():
    item = recollection.RecheckInput.model_validate({"bundle": "BUNDLE-10"})
    with pytest.raises(DomainError):
        item.when(datetime(2026, 12, 1, 16, 30))


def test_regrant_input_accepts_aliases_and_dict_items():
    data = RegrantInput.model_validate({
        "gift_code": "RG-001",
        "return_code": "RET-001",
        "promise_code": "PROMISE-NEXT",
        "bundle_codes": ["BUNDLE-10", {"bundle_code": "BUNDLE-06"}],
    })
    assert data.code == "RG-001"
    assert data.registration == "RET-001"
    assert data.promise == "PROMISE-NEXT"
    assert data.bundles == ["BUNDLE-10", "BUNDLE-06"]


def test_promise_input_accepts_bundle_cap_aliases_and_defaults_stem_limit():
    from domain.recipient_promises import PromiseInput

    data = PromiseInput.model_validate({
        "code": "PROMISE-NEXT", "recipient": "NEXT-FAMILY", "display_space": "Night hall",
        "pickup_at": "2026-12-01T18:30:00Z", "display_until": "2026-12-01T22:30:00Z",
        "bundle_cap": 2,
    })
    assert data.bundle_limit == 2
    assert data.stem_limit == 500


# --------------------------------------------------------------------------- #
# Probability anchor (same 18-sample seeded Weibull, 6 right-censored)
# --------------------------------------------------------------------------- #

def test_seeded_fit_matches_documented_curve_and_floor_gate():
    rows = _seeded_rows()
    shape, scale, chance, censored, digest = weibull_appearance.remaining(rows, 1.0, 8.0)
    assert censored == 6
    assert len(digest) == 64
    assert abs(shape - 3.0508) < 0.01
    assert abs(scale - 41.3008) < 0.1
    # Original SHELTER window 12:00 (t=1) -> 19:00 (t=8): ~0.9933.
    assert abs(chance - 0.99335) < 0.001
    # Next-family window 12:00 -> 22:30 (t=11.5): ~0.9800, above 0.75.
    second = weibull_appearance.conditional_probability(shape, scale, 1.0, 11.5)
    assert abs(second - 0.97998) < 0.001
    assert second >= PROBABILITY_FLOOR


def test_probability_decreases_with_longer_commitment_and_crosses_floor_far_out():
    rows = _seeded_rows()
    shape, scale, _p, _c, _d = weibull_appearance.fit_curve(rows)
    tonight = weibull_appearance.conditional_probability(shape, scale, 1.0, 11.5)
    far = weibull_appearance.conditional_probability(shape, scale, 1.0, 73.0)
    assert tonight > far
    assert tonight >= PROBABILITY_FLOOR > far


# --------------------------------------------------------------------------- #
# Migration hard constraints
# --------------------------------------------------------------------------- #

def test_migration_030_declares_ledger_constraints():
    sql = (BACKEND / "migrations" / "030_return_regrant.sql").read_text(encoding="utf-8")
    flat = " ".join(sql.split())
    assert "CREATE TABLE return_registrations" in flat
    assert "CREATE TABLE return_rechecks" in flat
    assert "bundle text PRIMARY KEY REFERENCES flower_bundles(code)" in flat
    assert "CREATE TABLE regrants" in flat
    assert "CREATE TABLE regrant_bundles" in flat
    assert "probability double precision NOT NULL CHECK (probability BETWEEN 0 AND 1)" in flat
    assert "bundle_limit integer CHECK (bundle_limit IS NULL OR bundle_limit > 0)" in flat
    # Original receipt and offer are referenced, never altered by this migration.
    assert "REFERENCES recipient_pickups(receipt)" in flat
    assert ("ALTER TABLE display_promises ADD COLUMN IF NOT EXISTS bundle_limit"
            in flat)
