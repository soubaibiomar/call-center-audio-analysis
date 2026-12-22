"""Pin the measured detection results so a change in either direction is noticed."""

from scripts.security_metrics import injection_metrics, pii_metrics


def test_structured_identifiers_are_found_without_false_alarms():
    result = pii_metrics()
    assert result["recall_structured"] == 1.0
    assert result["false_positives"] == []
    # These examples were visible while the rules were written; the held-out sets were not.
    for kind in ("NAME", "ADDRESS", "SPELLED_NUMBER"):
        assert result["per_type"][kind]["found"] == result["per_type"][kind]["total"]


def test_held_out_results_are_what_the_report_says():
    held = pii_metrics("held_out")
    assert (held["recall_all"], len(held["missed"])) == (0.875, 1)
    patch2 = pii_metrics("held_out_patch2")
    # Known gap, kept visible: a name with no introduction, title or known surname pattern.
    assert patch2["missed"] == ["NAME: Rachid", "NAME: Jennifer Collins"]
    assert (patch2["labelled_values"], patch2["false_positives"]) == (16, [])
    assert injection_metrics()["recall"] == 1.0
    assert injection_metrics("held_out")["detected"] == 0  # patterns do not generalise
