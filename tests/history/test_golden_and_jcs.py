"""H01-H03, H16 and 4DM-RECEIPT-V1 / JCS refusals."""

from __future__ import annotations

import pytest

from fourdmap.card import CardError, make_card, verify_card
from fourdmap.cross_lattice import GOLDEN_CROSS_H, golden_cross_point
from fourdmap.example import EXAMPLE_PIN
from fourdmap.jcs import jcs_dumps, parse_strict
from fourdmap.receipt import (
    GOLDEN_PAYLOAD,
    GOLDEN_PAYLOAD_HASH,
    GOLDEN_RECEIPT_H,
    golden_receipt,
    make_receipt,
    payload_hash,
    verify_receipt,
)


def test_h01_golden_receipt_vector() -> None:
    assert jcs_dumps(GOLDEN_PAYLOAD) == '{"event":"SYNTHETIC","unit":"count","value":"42"}'
    assert payload_hash(GOLDEN_PAYLOAD) == GOLDEN_PAYLOAD_HASH
    rec = golden_receipt()
    assert rec["h"] == GOLDEN_RECEIPT_H
    verify_receipt(rec)


def test_h01_cross_lattice_golden() -> None:
    point = golden_cross_point()
    assert point["h"] == GOLDEN_CROSS_H
    assert len(point["h"]) == 64


def test_h02_one_byte_mutation_fails_closed() -> None:
    rec = golden_receipt()
    mutated = dict(GOLDEN_PAYLOAD)
    mutated["value"] = "43"
    rec = dict(rec)
    rec["payload"] = mutated
    with pytest.raises(CardError) as err:
        verify_receipt(rec)
    assert err.value.code == "HASH_FAIL"


def test_h03_duplicate_key_and_nan_refuse() -> None:
    with pytest.raises(CardError):
        parse_strict('{"a":1,"a":2}')
    with pytest.raises(CardError):
        parse_strict('{"a":NaN}')
    with pytest.raises(CardError):
        jcs_dumps({"n": 1.5})


def test_h04_legacy_card_bytes_unchanged() -> None:
    verify_card(EXAMPLE_PIN)
    card = make_card(id="legacy-keep", t="2026-09-10T00:00:00Z", src="synthetic", note="keep")
    before = card["h"]
    verify_card(card)
    assert card["h"] == before


@pytest.mark.parametrize(
    "field,value",
    [
        ("prev", "1" + "0" * 63),
        ("recorded_at", "2026-12-23T00:00:01Z"),
        ("schema", "4dm.receipt.v0"),
        ("actor_ref", "fixturf"),
        ("policy_version", "2"),
    ],
)
def test_receipt_one_byte_core_mutation_refuses(field: str, value: str) -> None:
    rec = golden_receipt()
    rec[field] = value
    with pytest.raises(CardError):
        verify_receipt(rec)


def test_parent_mutation_refuses() -> None:
    rec = make_receipt(
        payload=GOLDEN_PAYLOAD,
        rail="evidence",
        kind="fixture",
        id="fixture-1",
        seq="1",
        recorded_at="2026-12-23T00:00:00Z",
        actor_ref="fixture",
        parents=["a" * 64],
    )
    rec["parents"] = ["b" * 64]
    with pytest.raises(CardError):
        verify_receipt(rec)
