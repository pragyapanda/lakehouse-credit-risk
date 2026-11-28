import pandas as pd

from credit_risk import generate


def test_same_seed_same_data():
    a = generate.generate_all(seed=1, n_customers=20)
    b = generate.generate_all(seed=1, n_customers=20)
    for name in a:
        pd.testing.assert_frame_equal(a[name], b[name])


def test_different_seed_different_data():
    a = generate.generate_all(seed=1, n_customers=20)
    b = generate.generate_all(seed=2, n_customers=20)
    assert not a["invoices"].equals(b["invoices"])


def test_raw_tables_have_expected_columns(raw):
    assert list(raw["customers"].columns) == [
        "customer_id", "customer_name", "segment", "country", "onboarded_date"
    ]
    assert list(raw["invoices"].columns) == [
        "invoice_id", "customer_id", "issue_date", "due_date", "terms_days", "amount", "currency"
    ]
    assert list(raw["payments"].columns) == [
        "payment_id", "invoice_id", "payment_date", "amount", "method"
    ]
    assert list(raw["credit_limits"].columns) == ["customer_id", "effective_from", "credit_limit"]


def test_raw_data_contains_the_mess_silver_must_fix(raw):
    assert raw["invoices"]["invoice_id"].duplicated().any()
    assert (raw["payments"]["amount"] == "0.00").any()
    known = set(raw["invoices"]["invoice_id"])
    assert (~raw["payments"]["invoice_id"].isin(known)).any()


def test_every_invoice_belongs_to_a_customer(raw):
    assert raw["invoices"]["customer_id"].isin(raw["customers"]["customer_id"]).all()


def test_no_invoice_after_snapshot_date(raw):
    assert pd.to_datetime(raw["invoices"]["issue_date"]).max() <= pd.Timestamp(generate.DEFAULT_AS_OF)
