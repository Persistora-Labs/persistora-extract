import pytest

from persistora_extract.errors import InvalidSchema
from persistora_extract.extraction.result import FieldResult, Quality
from persistora_extract.validation import apply_validation, check_user_schema, run_rules, validate_instance


def test_check_user_schema_accepts_valid():
    schema = {
        "type": "object",
        "properties": {
            "a": {"type": "string"},
            "b": {"type": "array", "items": {"type": "object", "properties": {"x": {"type": "number"}}}},
        },
    }
    assert check_user_schema(schema) is schema


@pytest.mark.parametrize(
    "schema",
    [
        [],
        {"type": "array"},
        {"type": "object", "properties": {}},
        {"type": "object", "properties": {"a": {"type": "strng"}}},
        {"type": "object", "properties": {"a": {"$ref": "https://evil.example/schema.json"}}},
        {"type": "object", "properties": {f"f{i}": {"type": "string"} for i in range(400)}},
    ],
)
def test_check_user_schema_rejects(schema):
    with pytest.raises(InvalidSchema):
        check_user_schema(schema)


def test_deeply_nested_schema_rejected():
    inner: dict = {"type": "string"}
    for _ in range(10):
        inner = {"type": "object", "properties": {"x": inner}}
    with pytest.raises(InvalidSchema):
        check_user_schema(inner)


def test_validate_instance_treats_null_as_absent():
    schema = {
        "type": "object",
        "required": ["a"],
        "properties": {"a": {"type": "string"}, "d": {"type": "string", "format": "date"}},
    }
    assert validate_instance(schema, {"a": "x", "d": None}) == []
    errs = validate_instance(schema, {"a": None, "d": "2024-13-45"})
    paths = {e["path"] for e in errs}
    assert "a" in paths and "d" in paths


RULES = [
    {
        "id": "sum",
        "type": "sum",
        "terms": [{"field": "subtotal"}, {"field": "tax", "optional": True}],
        "equals": "total",
        "tolerance": 0.02,
    },
    {
        "id": "items",
        "type": "array_sum",
        "array": "items",
        "item_field": "amount",
        "equals": "subtotal",
        "tolerance": 0.01,
    },
    {
        "id": "math",
        "type": "array_product",
        "array": "items",
        "factors": ["qty", "price"],
        "equals": "amount",
        "tolerance": 0.01,
    },
    {"id": "dates", "type": "date_order", "before": "issued", "after": "due"},
]


def test_rules_pass():
    data = {
        "subtotal": 30.0,
        "tax": 3.0,
        "total": 33.0,
        "issued": "2024-01-01",
        "due": "2024-02-01",
        "items": [{"qty": 1, "price": 10.0, "amount": 10.0}, {"qty": 2, "price": 10.0, "amount": 20.0}],
    }
    assert [r["status"] for r in run_rules(RULES, data)] == ["passed"] * 4


def test_rules_fail_and_never_modify_values():
    data = {
        "subtotal": 30.0,
        "tax": 3.0,
        "total": 40.0,
        "issued": "2024-03-01",
        "due": "2024-02-01",
        "items": [{"qty": 1, "price": 10.0, "amount": 11.0}],
    }
    before = repr(data)
    res = {r["id"]: r for r in run_rules(RULES, data)}
    assert res["sum"]["status"] == "failed" and res["sum"]["expected"] == 33.0
    assert res["items"]["status"] == "failed"
    assert res["math"]["status"] == "failed" and res["math"]["items"] == [0]
    assert res["dates"]["status"] == "failed"
    assert repr(data) == before


def test_rules_skip_when_inputs_missing():
    res = run_rules(RULES, {"subtotal": None, "items": None})
    assert all(r["status"] == "skipped" for r in res)


def test_optional_term_and_rounding_tolerance():
    rule = [
        {
            "id": "s",
            "type": "sum",
            "terms": [{"field": "a"}, {"field": "b", "optional": True}],
            "equals": "t",
            "tolerance": 0.02,
        }
    ]
    assert run_rules(rule, {"a": 10.0, "t": 10.01})[0]["status"] == "passed"


def test_apply_validation_marks_fields():
    fields = [
        FieldResult(path="total", value=40.0, status="extracted", quality=Quality(score=0.9)),
        FieldResult(path="subtotal", value=30.0, status="extracted", quality=Quality(score=0.9)),
        FieldResult(path="name", value=None, status="missing"),
    ]
    rules = [{"id": "sum", "status": "failed", "message": "x", "fields": ["subtotal", "total"]}]
    errors = [{"path": "name", "message": "'name' is a required property", "validator": "required"}]
    out = {f.path: f for f in apply_validation(fields, errors, rules)}
    assert out["total"].validation.status == "rule_failed"
    assert out["total"].quality.score < 0.9 and out["total"].value == 40.0
    assert out["name"].validation.status == "missing_required"
