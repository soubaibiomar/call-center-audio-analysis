"""Pin the measured detection results so a change in either direction is noticed."""

from scripts.security_metrics import injection_metrics, pii_metrics


def test_structured_identifiers_are_found_without_false_alarms():
    result = pii_metrics()
    assert result["recall_structured"] == 1.0
    assert result["false_positives"] == []
    # Names and street addresses are not detected: a known gap, kept visible.
    assert result["per_type"]["NAME"]["found"] == 0
    assert result["per_type"]["ADDRESS"]["found"] == 0


def test_held_out_results_are_what_the_report_says():
    held = pii_metrics("held_out")
    assert (held["recall_all"], len(held["missed"])) == (0.75, 2)
    assert injection_metrics()["recall"] == 1.0
    assert injection_metrics("held_out")["detected"] == 0  # patterns do not generalise
