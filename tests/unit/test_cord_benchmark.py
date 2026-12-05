"""Scoring rules of the CORD receipt benchmark (no dataset download needed)."""

import pytest

from benchmarks.cord import (
    align_rows,
    evidence_hit,
    ground_truth,
    parse_amount_truth,
    parse_count_truth,
    score_document,
)


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("60.000", 60000.0),
        ("Rp 60,000", 60000.0),
        ("1.250.000,00", 1250000.0),
        ("60,000.00", 60000.0),
        ("60000", 60000.0),
        ("-5.000", -5000.0),
        ("15.000 -", 15000.0),
        ("12.50", 12.5),
        ("Rp.", None),
        (None, None),
    ],
)
def test_annotated_amounts_use_indonesian_grouping(text, value):
    assert parse_amount_truth(text) == value


@pytest.mark.parametrize(
    ("text", "value"), [("2", 2.0), ("2x", 2.0), ("x 2", 2.0), ("1.00", 1.0), ("A", None)]
)
def test_annotated_counts(text, value):
    assert parse_count_truth(text) == value


def _word(text, x1, y1, x2, y2, key=0):
    quad = {"x1": x1, "y1": y1, "x2": x2, "y2": y1, "x3": x2, "y3": y2, "x4": x1, "y4": y2}
    return {"text": text, "quad": quad, "is_key": key}


GT = {
    "gt_parse": {
        "menu": [
            {"nm": "NASI GORENG", "cnt": "1", "price": "25.000"},
            {"nm": "ES TEH", "cnt": "2x", "price": "10.000"},
        ],
        "sub_total": {"subtotal_price": "35.000"},
        "total": {"total_price": "35.000", "cashprice": "50.000"},
    },
    "valid_line": [
        {
            "category": "total.total_price",
            "words": [_word("TOTAL", 10, 500, 80, 520, key=1), _word("35.000", 300, 500, 380, 520)],
        },
        {"category": "menu.price", "words": [_word("25.000", 300, 100, 380, 120)]},
    ],
    "meta": {"image_id": 7, "image_size": {"width": 400, "height": 800}},
}


def test_ground_truth_maps_labels_and_marks_unannotated_values_empty():
    truth, boxes, exclusions = ground_truth(GT)
    assert truth["total_amount"] == 35000.0 and truth["subtotal"] == 35000.0
    assert truth["tax"] is None  # CORD annotates no tax on this receipt: known empty
    assert truth["line_items"][1] == {"description": "ES TEH", "quantity": 2.0, "amount": 10000.0}
    assert boxes["total_amount"] == [(300.0, 500.0, 380.0, 520.0)]  # the key word "TOTAL" is excluded
    assert exclusions == []


def test_score_document_counts_spurious_and_ignores_unannotated_fields():
    truth, _, _ = ground_truth(GT)
    pred = {
        "total_amount": 35000.0,
        "subtotal": 35000.0,
        "tax": 3500.0,  # returned where none is annotated
        "merchant_name": "Warung",  # not annotated in CORD: not scored
        "line_items": [{"description": "Nasi Goreng", "quantity": 1, "amount": 25000}],
    }
    s = score_document(pred, truth)
    assert s["fields"]["tax"]["spurious"] == 1
    assert s["fields"]["total_amount"]["tp"] == 1
    assert s["fields"]["line_items.amount"]["missing"] == 1  # second annotated row not returned
    assert s["rows"] == {
        "truth_rows": 2,
        "pred_rows": 1,
        "rows_exact": 1,
        "rows_paired": 1,
        "pred_rows_matching_sub_items": 0,
    }
    assert s["unscored_returned"] == ["merchant_name"]  # which field, never the store name


def test_alignment_keeps_document_order_and_skips_unmatched_rows():
    truth = [
        {"description": "A", "amount": 1.0},
        {"description": "B", "amount": 2.0},
        {"description": "C", "amount": 3.0},
    ]
    pred = [
        {"description": "B", "amount": 2.0},
        {"description": "noise", "amount": 9.0},
        {"description": "C", "amount": 3.0},
    ]
    assert align_rows(truth, pred) == [(0, None), (1, 0), (None, 1), (2, 2)]


def test_evidence_must_cover_the_value_and_stay_line_sized():
    value = [(300.0, 500.0, 380.0, 520.0)]
    assert evidence_hit([10, 498, 390, 522], value)  # the whole line "TOTAL 35.000"
    assert not evidence_hit([0, 0, 400, 800], value)  # the whole page is not a location
    assert not evidence_hit([10, 498, 290, 522], value)  # only the label
    assert not evidence_hit(None, value)


def test_repeated_labels_accept_any_value_and_dashes_are_excluded():
    gt = {
        "gt_parse": {
            "menu": {
                "nm": "KOPI",
                "cnt": "1",
                "price": "20.000",
                "sub": {"nm": "Extra shot", "price": "5.000"},
            },
            "sub_total": {"subtotal_price": ["25.000", "22.500"], "tax_price": "-"},
            "total": {"total_price": "22.500"},
        },
        "valid_line": [],
    }
    truth, _, exclusions = ground_truth(gt)
    assert truth["subtotal"] == {"any_of": [25000.0, 22500.0]}
    assert len(exclusions) == 2  # two subtotals; tax "-" is not an amount
    pred = {
        "subtotal": 22500.0,
        "tax": 0.0,
        "total_amount": 22500.0,
        "line_items": [
            {"description": "KOPI", "quantity": 1, "amount": 20000},
            {"description": "Extra shot", "quantity": None, "amount": 5000},
        ],
    }
    s = score_document(pred, truth)
    assert s["fields"]["subtotal"]["tp"] == 1
    assert s["fields"]["tax"]["leaves"] == 0  # excluded, not counted either way
    assert s["rows"]["pred_rows_matching_sub_items"] == 1
    assert s["fields"]["line_items.amount"]["spurious"] == 0
