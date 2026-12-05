from benchmarks.run import Tally, compare


def test_tally_metrics():
    t = Tally()
    t.add("A", "a")  # correct after normalisation, not exact
    t.add(None, "x")  # missing
    t.add("y", None)  # spurious (hallucination)
    t.add(2.0, 3.0)  # wrong
    t.add(None, None)  # correctly empty
    m = t.metrics()
    assert m["precision"] == round(1 / 3, 4)  # 1 correct of 3 returned
    assert m["recall"] == round(1 / 3, 4)  # 1 correct of 3 present
    assert m["missing_rate"] == round(1 / 3, 4)
    assert m["hallucination_rate"] == round(1 / 3, 4)
    assert m["wrong_value_rate"] == round(1 / 3, 4)
    assert m["exact_accuracy"] == 0.2 and m["normalized_accuracy"] == 0.4


def test_compare_tables_and_lists():
    truth = {
        "n": 1.0,
        "items": [{"d": "Chair", "q": 2}, {"d": "Desk", "q": 1}],
        "skills": ["Python", "SQL"],
    }
    pred = {"n": 1, "items": [{"d": "chair", "q": 2.0}], "skills": ["sql", "python", "Go"]}
    fields, cells, rows = compare(pred, truth)
    assert rows == {"truth_rows": 2, "pred_rows": 1, "rows_exact": 1, "tables": 1, "row_count_match": 0}
    assert cells.tp == 2 and cells.missing == 2
    assert fields.tp == 3 and fields.spurious == 1  # n + two skills; "Go" was not in the truth
