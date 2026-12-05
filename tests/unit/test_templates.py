"""Every built-in template: valid versioned schema, rules, synthetic samples and extraction."""

import json

import pytest
from jsonschema import Draft202012Validator

from persistora_extract.config import Settings
from persistora_extract.pipeline import ExtractionSpec, run_extraction
from persistora_extract.templates import get_template, list_templates
from tests.conftest import FIXTURES

TEMPLATES = [
    "invoice",
    "receipt",
    "purchase_order",
    "bank_statement",
    "resume",
    "contract",
    "utility_bill",
    "shipping_document",
    "insurance_document",
]
S = Settings(_env_file=None)


def test_all_templates_listed():
    names = {t["name"] for t in list_templates()}
    assert set(TEMPLATES) <= names
    for t in list_templates():
        assert t["version"].count(".") == 2


@pytest.mark.parametrize("name", TEMPLATES)
def test_template_schema_and_rules_are_valid(name):
    t = get_template(name)
    Draft202012Validator.check_schema(t["schema"])
    ids = [r["id"] for r in t["rules"]]
    assert len(ids) == len(set(ids))
    props = t["schema"]["properties"]
    for rule in t["rules"]:
        if rule["type"] == "array_product":
            # Row-level rule: factors and result are fields of each array item.
            items = props[rule["array"]]["items"]["properties"]
            for f in [*rule["factors"], rule["equals"]]:
                assert f in items, f"{name}:{rule['id']} references unknown item field {f}"
            continue
        if rule["type"] == "array_sum":
            assert rule["item_field"] in props[rule["array"]]["items"]["properties"]
        for key in ("equals", "before", "after", "array", "fallback_equals"):
            if key in rule:
                assert rule[key] in props, f"{name}:{rule['id']} references unknown field {rule[key]}"
        for term in rule.get("terms", []):
            assert term["field"] in props


@pytest.mark.parametrize("name", TEMPLATES)
@pytest.mark.parametrize("sample", [1, 2])
def test_template_sample_extracts_ground_truth(name, sample):
    pdf = (FIXTURES / "templates" / name / f"sample-{sample}.pdf").read_bytes()
    truth = json.loads((FIXTURES / "templates" / name / f"sample-{sample}.json").read_text())["truth"]
    result = run_extraction(pdf, "sample.pdf", ExtractionSpec.build(template=name), S)
    data = result["data"]
    mismatches = {k: (data.get(k), v) for k, v in truth.items() if data.get(k) != v}
    assert not mismatches, mismatches
    assert result["validation"]["schema_valid"], result["validation"]["errors"]
    assert all(r["status"] != "failed" for r in result["validation"]["rules"])
    assert result["classification"]["label"] == name
    for f in result["fields"]:
        if f["status"] == "extracted":
            assert f["evidence"]["page"] == 1
            assert f["evidence"]["bbox"] is not None  # native PDFs provide geometry
            assert 0 < f["quality"]["score"] <= 1


def test_unknown_template():
    from persistora_extract.errors import NotFound

    with pytest.raises(NotFound):
        get_template("passport")
