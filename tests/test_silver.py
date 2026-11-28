import pandas as pd

from credit_risk import silver


def test_clean_invoices_dedupes_and_rejects_bad_amounts(raw, clean):
    inv = clean["invoices"]
    assert inv["invoice_id"].is_unique
    assert (inv["amount"] > 0).all()
    _, rejected = silver.clean_invoices(raw["invoices"], clean["customers"]["customer_id"])
    assert set(rejected["reject_reason"]) <= {
        "amount_not_positive", "bad_dates", "due_before_issue", "unknown_customer"
    }
    assert len(rejected) > 0


def test_dedupe_keeps_latest_ingested_copy():
    raw = pd.DataFrame(
        {
            "customer_id": ["C1", "C1"],
            "customer_name": ["old name", "new name"],
            "segment": ["Retail", "Retail"],
            "country": ["nl", "NL"],
            "onboarded_date": ["2024-01-01", "2024-01-01"],
            "_ingested_at": ["2026-01-01", "2026-02-01"],
        }
    )
    valid, _ = silver.clean_customers(raw)
    assert valid["customer_name"].tolist() == ["New Name"]


def test_customer_names_and_countries_are_normalised(clean):
    c = clean["customers"]
    assert (c["customer_name"] == c["customer_name"].str.strip()).all()
    assert c["country"].str.isupper().all()
    assert c["customer_id"].is_unique


def test_payments_only_reference_known_invoices(clean):
    assert clean["payments"]["invoice_id"].isin(clean["invoices"]["invoice_id"]).all()
    assert (clean["payments"]["amount"] > 0).all()


def test_works_on_all_string_input_like_a_csv(raw, tmp_path):
    path = tmp_path / "invoices.csv"
    raw["invoices"].to_csv(path, index=False)
    as_strings = pd.read_csv(path, dtype=str, keep_default_na=False)
    customers, _ = silver.clean_customers(raw["customers"])
    valid, _ = silver.clean_invoices(as_strings, customers["customer_id"])
    assert valid["amount"].dtype.kind == "f"
    assert valid["issue_date"].dtype.kind == "M"


def _one_invoice(due="2026-03-31"):
    return pd.DataFrame(
        {
            "invoice_id": ["I1"],
            "customer_id": ["C1"],
            "issue_date": pd.to_datetime(["2026-03-01"]),
            "due_date": pd.to_datetime([due]),
            "terms_days": [30],
            "amount": [1000.0],
            "currency": ["EUR"],
        }
    )


def _payments(rows):
    return pd.DataFrame(
        {
            "payment_id": [f"P{i}" for i in range(len(rows))],
            "invoice_id": ["I1"] * len(rows),
            "payment_date": pd.to_datetime([d for d, _ in rows]),
            "amount": [a for _, a in rows],
            "method": ["bank_transfer"] * len(rows),
        }
    )


def test_partial_payments_settle_on_the_last_needed_payment():
    status = silver.invoice_status(
        _one_invoice(), _payments([("2026-03-20", 600.0), ("2026-04-10", 400.0)]), "2026-09-30"
    )
    row = status.iloc[0]
    assert row["settled_date"] == pd.Timestamp("2026-04-10")
    assert row["outcome"] == "late"
    assert row["days_late_at_settlement"] == 10
    assert row["outstanding_amount"] == 0


def test_paid_on_due_date_is_on_time():
    status = silver.invoice_status(_one_invoice(), _payments([("2026-03-31", 1000.0)]), "2026-09-30")
    assert status.iloc[0]["outcome"] == "on_time"


def test_unpaid_past_due_is_late_with_days_past_due():
    status = silver.invoice_status(_one_invoice(), _payments([("2026-03-15", 250.0)]), "2026-04-30")
    row = status.iloc[0]
    assert row["outcome"] == "late"
    assert row["days_past_due"] == 30
    assert row["outstanding_amount"] == 750.0


def test_unpaid_not_yet_due_is_not_due():
    status = silver.invoice_status(_one_invoice(), _payments([]), "2026-03-15")
    row = status.iloc[0]
    assert row["outcome"] == "not_due"
    assert row["days_past_due"] == 0


def test_payments_after_snapshot_are_ignored():
    status = silver.invoice_status(_one_invoice(), _payments([("2026-05-01", 1000.0)]), "2026-04-15")
    assert status.iloc[0]["outstanding_amount"] == 1000.0


def test_current_limit_is_latest_effective_on_snapshot():
    limits = pd.DataFrame(
        {
            "customer_id": ["C1", "C1", "C1"],
            "effective_from": pd.to_datetime(["2025-01-01", "2026-01-01", "2026-12-01"]),
            "credit_limit": [10000.0, 15000.0, 5000.0],
        }
    )
    now = silver.current_limits(limits, "2026-09-30")
    assert now["credit_limit"].tolist() == [15000.0]
