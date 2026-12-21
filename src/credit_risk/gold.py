"""Gold layer: the business tables a credit team actually reads."""

from __future__ import annotations

import numpy as np
import pandas as pd

AGING_BUCKETS = ["current", "1-30", "31-60", "61-90", "90+"]

# Review rules. Kept as plain numbers so a credit manager can read and change them.
NEAR_LIMIT_UTILISATION = 0.9
SEVERE_OVERDUE_DAYS = 90
HIGH_DSO_DAYS = 75


def aging_bucket(days_past_due: pd.Series) -> pd.Series:
    """Map days past due to a standard aging bucket label."""
    bins = [-np.inf, 0, 30, 60, 90, np.inf]
    return pd.cut(days_past_due, bins=bins, labels=AGING_BUCKETS).astype(str)


def customer_exposure(
    customers: pd.DataFrame, limits_now: pd.DataFrame, status: pd.DataFrame
) -> pd.DataFrame:
    """Exposure against limit, one row per customer."""
    open_inv = status[status["outstanding_amount"] > 0]
    agg = open_inv.groupby("customer_id").agg(
        open_exposure=("outstanding_amount", "sum"),
        open_invoice_count=("invoice_id", "count"),
    )
    overdue = open_inv[open_inv["days_past_due"] > 0].groupby("customer_id")["outstanding_amount"].sum()
    severe = (
        open_inv[open_inv["days_past_due"] > SEVERE_OVERDUE_DAYS]
        .groupby("customer_id")["outstanding_amount"].sum()
    )
    out = (
        customers[["customer_id", "customer_name", "segment", "country"]]
        .merge(limits_now[["customer_id", "credit_limit"]], on="customer_id", how="left")
        .merge(agg, on="customer_id", how="left")
        .merge(overdue.rename("overdue_amount"), on="customer_id", how="left")
        .merge(severe.rename("overdue_90_plus_amount"), on="customer_id", how="left")
    )
    for col in ["open_exposure", "overdue_amount", "overdue_90_plus_amount"]:
        out[col] = out[col].fillna(0.0).round(2)
    out["open_invoice_count"] = out["open_invoice_count"].fillna(0).astype(int)
    out["utilisation"] = (out["open_exposure"] / out["credit_limit"]).round(4)
    out["headroom"] = (out["credit_limit"] - out["open_exposure"]).round(2)
    out["over_limit"] = out["open_exposure"] > out["credit_limit"]
    return out.sort_values("customer_id").reset_index(drop=True)


def aging(status: pd.DataFrame) -> pd.DataFrame:
    """Outstanding amount per customer and aging bucket (long format)."""
    open_inv = status[status["outstanding_amount"] > 0].copy()
    open_inv["aging_bucket"] = aging_bucket(open_inv["days_past_due"])
    out = (
        open_inv.groupby(["customer_id", "aging_bucket"])
        .agg(outstanding_amount=("outstanding_amount", "sum"), invoice_count=("invoice_id", "count"))
        .reset_index()
    )
    out["bucket_order"] = out["aging_bucket"].map({b: i for i, b in enumerate(AGING_BUCKETS)})
    out["outstanding_amount"] = out["outstanding_amount"].round(2)
    return out.sort_values(["customer_id", "bucket_order"]).reset_index(drop=True)


def days_sales_outstanding(
    status: pd.DataFrame, as_of: str | pd.Timestamp, window_days: int = 90
) -> pd.DataFrame:
    """DSO per customer: receivables / credit sales in the window * window days.

    receivables and window_sales are kept so a portfolio DSO can be computed
    as sum(receivables) / sum(window_sales) * window_days.
    """
    as_of = pd.Timestamp(as_of)
    start = as_of - pd.Timedelta(days=window_days)
    receivables = status.groupby("customer_id")["outstanding_amount"].sum()
    in_window = status[(status["issue_date"] > start) & (status["issue_date"] <= as_of)]
    sales = in_window.groupby("customer_id")["amount"].sum()
    out = pd.DataFrame({"receivables": receivables, "window_sales": sales}).fillna(0.0)
    out["dso_days"] = np.where(
        out["window_sales"] > 0, out["receivables"] / out["window_sales"] * window_days, np.nan
    )
    out["window_days"] = window_days
    out = out.round({"receivables": 2, "window_sales": 2, "dso_days": 1})
    return out.reset_index().rename(columns={"index": "customer_id"})


def review_cases(exposure: pd.DataFrame, dso: pd.DataFrame) -> pd.DataFrame:
    """Customers a credit analyst should look at, with plain reasons."""
    df = exposure.merge(dso[["customer_id", "dso_days"]], on="customer_id", how="left")
    checks = {
        "over_limit": df["over_limit"],
        "near_limit": ~df["over_limit"] & (df["utilisation"] >= NEAR_LIMIT_UTILISATION),
        "overdue_90_plus": df["overdue_90_plus_amount"] > 0,
        "high_dso": df["dso_days"] > HIGH_DSO_DAYS,
    }
    reasons = pd.Series([[] for _ in range(len(df))], index=df.index)
    for name, hit in checks.items():
        reasons = reasons.where(~hit.fillna(False), reasons.map(lambda r, n=name: r + [n]))
    df["reasons"] = reasons.map(", ".join)
    df["reason_count"] = reasons.map(len)
    df = df[df["reason_count"] > 0].copy()
    df["priority"] = np.where(
        checks["over_limit"][df.index] | checks["overdue_90_plus"][df.index], "high", "medium"
    )
    cols = [
        "customer_id", "customer_name", "segment", "country", "priority", "reasons",
        "reason_count", "open_exposure", "credit_limit", "utilisation",
        "overdue_amount", "overdue_90_plus_amount", "dso_days",
    ]
    return (
        df[cols]
        .sort_values(["priority", "open_exposure"], ascending=[True, False])
        .reset_index(drop=True)
    )


def country_summary(cases: pd.DataFrame, country: str) -> pd.DataFrame:
    """One row for one country: how many customers to review and how much money is at stake.

    The job runs this once per country with a for-each task, so each market's
    credit team gets its own line even when another country's run fails.
    """
    sub = cases[cases["country"] == country]
    return pd.DataFrame(
        [
            {
                "country": country,
                "customers_to_review": int(len(sub)),
                "high_priority": int((sub["priority"] == "high").sum()),
                "open_exposure_under_review": float(sub["open_exposure"].sum()),
            }
        ]
    )
