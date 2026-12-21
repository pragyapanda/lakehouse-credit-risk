import pandas as pd

from credit_risk import gold, silver

AS_OF = "2026-09-30"


def test_aging_bucket_boundaries():
    days = pd.Series([0, 1, 30, 31, 60, 61, 90, 91, 400])
    assert gold.aging_bucket(days).tolist() == [
        "current", "1-30", "1-30", "31-60", "31-60", "61-90", "61-90", "90+", "90+"
    ]


def _status():
    return pd.DataFrame(
        {
            "invoice_id": ["I1", "I2", "I3", "I4"],
            "customer_id": ["C1", "C1", "C1", "C2"],
            "issue_date": pd.to_datetime(["2026-08-01", "2026-05-01", "2026-09-15", "2026-01-01"]),
            "amount": [1000.0, 2000.0, 500.0, 300.0],
            "outstanding_amount": [1000.0, 2000.0, 0.0, 300.0],
            "days_past_due": [0, 120, 0, 200],
        }
    )


def _customers():
    return pd.DataFrame(
        {
            "customer_id": ["C1", "C2"],
            "customer_name": ["Alpha", "Beta"],
            "segment": ["Retail", "Wholesale"],
            "country": ["NL", "DE"],
        }
    )


def _limits():
    return pd.DataFrame({"customer_id": ["C1", "C2"], "credit_limit": [2500.0, 10000.0]})


def test_customer_exposure_against_limit():
    ex = gold.customer_exposure(_customers(), _limits(), _status()).set_index("customer_id")
    assert ex.loc["C1", "open_exposure"] == 3000.0
    assert ex.loc["C1", "overdue_amount"] == 2000.0
    assert ex.loc["C1", "overdue_90_plus_amount"] == 2000.0
    assert ex.loc["C1", "utilisation"] == 1.2
    assert ex.loc["C1", "headroom"] == -500.0
    assert bool(ex.loc["C1", "over_limit"])
    assert not bool(ex.loc["C2", "over_limit"])
    assert ex.loc["C1", "open_invoice_count"] == 2


def test_aging_sums_outstanding_per_bucket():
    ag = gold.aging(_status())
    c1 = ag[ag["customer_id"] == "C1"].set_index("aging_bucket")["outstanding_amount"].to_dict()
    assert c1 == {"current": 1000.0, "90+": 2000.0}


def test_dso_formula():
    dso = gold.days_sales_outstanding(_status(), AS_OF, window_days=90).set_index("customer_id")
    # C1: receivables 3000, sales in last 90 days = I1 + I3 = 1500 -> 3000 / 1500 * 90
    assert dso.loc["C1", "dso_days"] == 180.0
    # C2 has no sales in the window, so DSO is undefined rather than infinite.
    assert pd.isna(dso.loc["C2", "dso_days"])


def test_review_cases_flag_reasons_and_priority():
    ex = gold.customer_exposure(_customers(), _limits(), _status())
    dso = gold.days_sales_outstanding(_status(), AS_OF)
    cases = gold.review_cases(ex, dso)
    c1 = cases.set_index("customer_id").loc["C1"]
    assert c1["reasons"] == "over_limit, overdue_90_plus, high_dso"
    assert c1["priority"] == "high"


def test_gold_on_generated_data_is_consistent(clean):
    now = silver.current_limits(clean["limits"], AS_OF)
    ex = gold.customer_exposure(clean["customers"], now, clean["status"])
    ag = gold.aging(clean["status"])
    assert abs(ex["open_exposure"].sum() - ag["outstanding_amount"].sum()) < 0.05
    assert len(ex) == len(clean["customers"])
    assert set(ag["aging_bucket"]) <= set(gold.AGING_BUCKETS)


def test_country_summary_counts_one_country(clean):
    from credit_risk import gold, silver

    limits_now = silver.current_limits(clean["limits"], "2026-09-30")
    exposure = gold.customer_exposure(clean["customers"], limits_now, clean["status"])
    dso = gold.days_sales_outstanding(clean["status"], "2026-09-30")
    cases = gold.review_cases(exposure, dso)
    rows = [gold.country_summary(cases, c) for c in sorted(cases["country"].unique())]
    assert sum(int(r["customers_to_review"].iloc[0]) for r in rows) == len(cases)
    empty = gold.country_summary(cases, "XX")
    assert int(empty["customers_to_review"].iloc[0]) == 0
