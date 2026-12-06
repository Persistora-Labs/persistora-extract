"""Ground truth and scoring rules of the FATURA invoice benchmark (no dataset download needed)."""

import json

import pytest

from benchmarks import fatura
from benchmarks.fatura import (
    UNSCORABLE,
    Sample,
    aggregate,
    arithmetic,
    customer_truth,
    evidence_inside,
    ground_truth,
    outcome,
    parse_amount_truth,
    parse_date_truth,
    score_document,
    strip_label,
)


def _el(text, bbox=((10.0, 800.0), (200.0, 812.0))):
    return {"text": text, "bbox": [list(bbox[0]), list(bbox[1])]}


ANNOTATION = {
    "NUMBER": _el("INVOICE # INV/83-35/489"),
    "DATE": _el("Invoice Date: 23-Feb-2014"),
    "DUE_DATE": _el("Due Date : 16-Oct-2016"),
    "SELLER_NAME": _el("Barnes, Garcia and Martin"),
    "BUYER": _el("Bill to:Denise Perez\n16424 Timothy Mission\nMarkville, AK 58294 US"),
    "PO_NUMBER": _el("PO Number :01"),
    "SUB_TOTAL": _el("SUB_TOTAL : 725.30  EUR"),
    "TAX": _el("TAX:VAT (3.88%):  28.18 EUR"),
    "DISCOUNT": _el("DISCOUNT(1.85%): (-)  13.42"),
    "TOTAL": _el("TOTAL : 740.06 EUR", ((396.0, 54.4), (493.4, 66.4))),
    "TABLE": [[{"bbox": [[10.0, 328.9], [560.0, 220.9]]}]],
    "INVOICE_INFO": [],
}


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("TAX:VAT (3.88%):  28.18 EUR", 28.18),
        ("SUB_TOTAL : 1777.00  $", 1777.0),
        ("DISCOUNT(2.56%): (-)  14.8", 14.8),
        ("GST(18%) : 96.26", 96.26),
        ("BALANCE DUE : 677.33 USD", 677.33),
        ("TOTAL : ", None),
        (None, None),
    ],
)
def test_annotated_amounts_ignore_percentages(text, value):
    assert parse_amount_truth(text) == value


def test_labels_and_dates_are_removed_from_annotated_text():
    assert strip_label("Invoice number INV/83-35/489", ["invoice number"]) == "INV/83-35/489"
    assert strip_label("PO Number :35", ["po number"]) == "35"
    assert strip_label("Something else", ["po number"]) is None
    assert parse_date_truth("Date: 20-Mar-2008") == "2008-03-20"
    assert parse_date_truth("Due Date : 31-Feb-2020") is None  # not a calendar date
    assert customer_truth("BILL_TO:\nSarah Ross\n073 Ayers Street") == "Sarah Ross"
    assert customer_truth("Buyer :Andrew White\n187 Laurie Throughway") == "Andrew White"


def test_ground_truth_maps_fatura_classes_to_invoice_fields():
    truth, boxes, notes, extra = ground_truth(ANNOTATION)
    assert truth == {
        "invoice_number": "INV/83-35/489",
        "invoice_date": "2014-02-23",
        "due_date": "2016-10-16",
        "vendor_name": "Barnes, Garcia and Martin",
        "customer_name": "Denise Perez",
        "po_number": "01",
        "subtotal": 725.30,
        "tax": 28.18,
        "total_amount": 740.06,
        "currency": "EUR",
    }
    assert notes == []
    assert extra["arithmetic"] == "adds_up_with_discount"
    assert extra["due_before_issue"] is False
    # PDF points with the origin bottom-left become image pixels with the origin top-left.
    assert boxes["total_amount"] == [(396.0, 841 - 66.4, 493.4, 841 - 54.4)]


def test_ambiguous_annotations_are_excluded_not_guessed():
    ann = {
        "DATE": _el("Due Date : 16-Oct-2016"),  # mislabelled in the dataset
        "SUB_TOTAL": _el("SUB_TOTAL : 534.78  $"),
        "TOTAL": _el("TOTAL : 526.05 $"),
        "GST(5%)": _el("GST(5%) : 26.74"),
        "GST(12%)": _el("GST(12%) : 64.17"),
    }
    truth, _, notes, extra = ground_truth(ann)
    assert truth["invoice_date"] == UNSCORABLE
    assert truth["tax"] == UNSCORABLE  # several tax lines, one tax field
    assert truth["currency"] == UNSCORABLE  # "$" without an ISO code
    assert truth["invoice_number"] is None  # not printed on this layout
    assert len(notes) == 3
    assert extra["arithmetic"] == "does_not_add_up"


def test_single_gst_line_is_the_tax_and_differing_totals_both_count():
    ann = {
        "TOTAL": _el("TOTAL : 250.19 $"),
        "AMOUNT_DUE": _el("AMOUNT_DUE : 250.91 $"),
        "GST(7%)": _el("GST(7%) : 17.46"),
    }
    truth, boxes, _, _ = ground_truth(ann)
    assert truth["tax"] == 17.46
    assert boxes["tax"]
    assert truth["total_amount"] == {"any_of": [250.19, 250.91]}
    assert outcome(250.91, truth["total_amount"]) == "correct"
    assert outcome(250.0, truth["total_amount"]) == "wrong"


@pytest.mark.parametrize(
    ("pred", "truth", "expected"),
    [
        ("INV1", "inv1", "correct"),
        (12.0, 12.005, "correct"),
        (12.0, 12.5, "wrong"),
        (None, 12.5, "missing"),
        ("", "x", "missing"),
        ("x", None, "returned_not_annotated"),
        (None, None, "not_annotated"),
        ("USD", UNSCORABLE, "not_scored"),
    ],
)
def test_outcomes(pred, truth, expected):
    assert outcome(pred, truth) == expected


def test_arithmetic_uses_the_template_rule_then_the_discount():
    assert arithmetic({"subtotal": 100.0, "tax": 10.0, "total_amount": 110.0}, None) == "adds_up"
    assert arithmetic({"subtotal": 100.0, "tax": 10.0, "total_amount": 105.0}, 5.0) == "adds_up_with_discount"
    assert arithmetic({"subtotal": 100.0, "total_amount": 99.0}, None) == "does_not_add_up"
    assert arithmetic({"total_amount": 99.0}, None) == "not_applicable"


def test_evidence_must_lie_mostly_inside_the_annotated_element():
    element = [(396.0, 774.6, 493.4, 786.6)]  # "TOTAL : 653.95 $"
    assert evidence_inside([447.0, 771.0, 494.0, 788.0], element)  # the value, OCR box slightly taller
    assert not evidence_inside([447.0, 700.0, 494.0, 716.0], element)  # another line
    assert not evidence_inside([0.0, 0.0, 595.0, 841.0], element)  # the whole page
    assert not evidence_inside(None, element)


def _field(path, value, status="valid", level="high", signals=(), bbox=None):
    return {
        "path": path,
        "value": value,
        "validation": {"status": status},
        "quality": {"level": level, "signals": list(signals)},
        "evidence": {"page": 1, "bbox": bbox} if bbox else None,
    }


def _doc(total_pred, total_status, total_signals, rules, number="INV/83-35/489"):
    sample = Sample(name="Template1_Instance175", template=1, instance=175)
    sample.truth, sample.boxes, sample.exclusions, sample.extra = ground_truth(ANNOTATION)
    data = {"invoice_number": number, "total_amount": total_pred, "line_items": [{"description": "x"}]}
    result = {
        "data": data,
        "fields": [
            _field("invoice_number", number),
            _field(
                "total_amount", total_pred, total_status, signals=total_signals, bbox=[447, 776, 494, 788]
            ),
        ],
        "validation": {"rules": rules},
    }
    row = {"file": sample.name, "template": 1, "status": "ok", "latency_s": 1.0, "schema_valid": True}
    row.update(arithmetic="adds_up_with_discount", due_before_issue=False, discount=True)
    row.update(score_document(result, sample, size_ok=True))
    return row


def test_wrong_total_that_passed_validation_is_counted_as_silent():
    passed = [{"id": "totals_reconcile", "status": "passed"}]
    failed = [{"id": "totals_reconcile", "status": "failed"}]
    docs = [
        _doc(740.06, "valid", ["rule_passed:totals_reconcile"], passed),  # correct, confirmed
        _doc(704.06, "valid", ["rule_passed:totals_reconcile"], passed),  # wrong, confirmed by a rule
        _doc(704.06, "valid", [], []),  # wrong, no rule could check it
        _doc(704.06, "rule_failed", ["rule_failed:totals_reconcile"], failed),  # wrong, flagged
        _doc(740.06, "rule_failed", ["rule_failed:totals_reconcile"], failed),  # correct, false alarm
    ]
    a = aggregate(docs)
    t = a["totals"]
    assert (t["annotated"], t["correct"], t["wrong"]) == (5, 2, 3)
    assert t["wrong_passed_validation"] == 2
    assert t["wrong_confirmed_by_a_passed_rule"] == 1
    assert t["wrong_flagged_by_a_failed_rule"] == 1
    assert t["correct_flagged_by_a_failed_rule"] == 1
    assert a["invoices"]["nothing_flagged"] == 3
    assert a["invoices"]["nothing_flagged_but_an_amount_wrong"] == 2
    assert a["per_field"]["total_amount"]["counts"]["correct"] == 2
    assert a["evidence"]["total_amount"]["checked"] == 5
    assert a["unscored_fields_returned"]["line_items"] == 5
    assert a["per_field"]["invoice_number"]["f1"] == 1.0


def test_missing_required_field_counts_as_flagged():
    docs = [_doc(704.06, "valid", [], [], number=None)]
    docs[0]["fields"]["invoice_number"][1] = "missing_required"
    a = aggregate(docs)
    assert a["invoices"]["nothing_flagged"] == 0
    assert a["per_field"]["invoice_number"]["counts"]["missing"] == 1


def test_layout_groups_split_templates_by_parity():
    assert fatura.layout_group(1) == "development"
    assert fatura.layout_group(2) == "heldout"
    assert fatura.layout_group(49) == "development"
    assert fatura.layout_group(50) == "heldout"


def test_review_flag_counts_as_flagged():
    assert fatura.is_flagged(["wrong", "valid", "low", True])
    assert fatura.is_flagged(["wrong", "rule_failed", "high", False])
    assert not fatura.is_flagged(["wrong", "valid", "low", False])
    assert not fatura.is_flagged(["wrong", "valid", "low"])  # runs recorded before the flag existed


def test_compare_reports_fixed_and_regressed_fields(tmp_path):
    def doc(name, template, vendor):
        fields = {f: ["not_annotated", None, None] for f in fatura.FIELDS}
        fields["vendor_name"] = [vendor, "valid", "low", False]
        return {"file": name, "template": template, "status": "ok", "fields": fields, "mismatches": []}

    for label, outcomes in (("base", ("wrong", "correct")), ("cand", ("correct", "wrong"))):
        d = tmp_path / label
        d.mkdir()
        rows = [doc("Template1_Instance150", 1, outcomes[0]), doc("Template2_Instance150", 2, outcomes[1])]
        (d / "documents.json").write_text(json.dumps(rows), encoding="utf-8")
    md = fatura.compare_runs(tmp_path / "base", tmp_path / "cand")
    assert "| vendor_name | 1 | 1 |" in md
    assert "## heldout layouts, 1 invoices" in md
