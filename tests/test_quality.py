import pytest

from credit_risk import quality


def test_rate_basic():
    assert quality.quarantine_rate(200, 10) == pytest.approx(0.05)


def test_rate_empty_batch_is_zero():
    assert quality.quarantine_rate(0, 0) == 0.0


@pytest.mark.parametrize("rows_in,rows_q", [(-1, 0), (10, -1), (5, 6)])
def test_rate_rejects_impossible_counts(rows_in, rows_q):
    with pytest.raises(ValueError):
        quality.quarantine_rate(rows_in, rows_q)


def test_gate_passes_at_the_limit():
    results = quality.evaluate({"invoices": (100, 5)}, max_rate=0.05)
    assert quality.decision(results) == "pass"


def test_gate_fails_if_any_table_is_over():
    results = quality.evaluate({"invoices": (100, 2), "payments": (100, 9)}, max_rate=0.05)
    assert quality.decision(results) == "fail"
    assert "payments" in quality.summary(results)
    assert "invoices" not in quality.summary(results)


def test_gate_with_no_tables_fails_closed():
    assert quality.decision([]) == "fail"


def test_bad_threshold():
    with pytest.raises(ValueError):
        quality.evaluate({"invoices": (10, 1)}, max_rate=1.5)


def test_generated_data_passes_default_gate(raw, clean):
    counts = {
        "invoices": (len(raw["invoices"]), len(raw["invoices"]) - len(clean["invoices"])),
        "payments": (len(raw["payments"]), len(raw["payments"]) - len(clean["payments"])),
    }
    assert quality.decision(quality.evaluate(counts)) == "pass"
