import pandas as pd

from credit_risk import generate, model, silver


def test_prior_history_only_uses_invoices_due_before_issue():
    status = pd.DataFrame(
        {
            "invoice_id": ["I1", "I2", "I3"],
            "customer_id": ["C1"] * 3,
            "issue_date": pd.to_datetime(["2026-01-01", "2026-01-20", "2026-03-01"]),
            "due_date": pd.to_datetime(["2026-01-31", "2026-02-19", "2026-03-31"]),
            "outcome": ["late", "on_time", "not_due"],
        }
    )
    hist = model._prior_history(status)
    # I2 is issued before I1 is due, so I1's outcome wasn't known yet.
    assert hist["prior_invoice_count"].tolist() == [0, 0, 2]
    assert hist["prior_late_rate"].tolist() == [0.0, 0.0, 0.5]


def test_features_have_no_missing_values(clean):
    f = model.build_features(clean["status"], clean["customers"], clean["limits"])
    assert not f[model.FEATURES].isna().any().any()
    assert set(f["label"].dropna().unique()) <= {0, 1}


def test_model_beats_chance_on_held_out_months():
    raw = generate.generate_all(seed=11, n_customers=200)
    customers, _ = silver.clean_customers(raw["customers"])
    invoices, _ = silver.clean_invoices(raw["invoices"], customers["customer_id"])
    payments, _ = silver.clean_payments(raw["payments"], invoices["invoice_id"])
    limits, _ = silver.clean_credit_limits(raw["credit_limits"], customers["customer_id"])
    status = silver.invoice_status(invoices, payments, "2026-09-30")
    f = model.build_features(status, customers, limits)

    pipe, metrics = model.train_late_payment_model(f, test_from="2026-04-01")
    assert metrics["test_rows"] > 500
    assert metrics["roc_auc"] > 0.65

    scored = model.score_open_invoices(pipe, f)
    assert len(scored) > 0
    assert scored["late_probability"].between(0, 1).all()
    assert set(scored["risk_band"]) <= {"low", "medium", "high"}
