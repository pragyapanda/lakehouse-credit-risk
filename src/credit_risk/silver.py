"""Silver layer: clean, type, dedupe and join the raw tables.

Each clean_* function returns (valid_rows, rejected_rows). Rejected rows keep
a reject_reason so they can be written to a quarantine table instead of
silently disappearing.
"""

from __future__ import annotations

import pandas as pd

from credit_risk.generate import COUNTRIES, SEGMENTS


def _split(df: pd.DataFrame, rules: dict[str, pd.Series]) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Apply named boolean rules (True means the row passes).

    A row that fails several rules gets the first failing rule's name.
    """
    reason = pd.Series(None, index=df.index, dtype="object")
    for name, passes in rules.items():
        reason = reason.where(reason.notna() | passes.fillna(False), name)
    rejected = df[reason.notna()].assign(reject_reason=reason[reason.notna()])
    return df[reason.isna()].copy(), rejected


def _latest_first(df: pd.DataFrame) -> pd.DataFrame:
    """Sort so the most recently ingested copy of a row comes first."""
    if "_ingested_at" in df.columns:
        return df.sort_values("_ingested_at", ascending=False, kind="stable")
    return df


def clean_customers(raw: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    df = raw.copy()
    df["customer_name"] = df["customer_name"].astype(str).str.strip().str.title()
    df["country"] = df["country"].astype(str).str.strip().str.upper()
    df["onboarded_date"] = pd.to_datetime(df["onboarded_date"], errors="coerce")
    df = _latest_first(df).drop_duplicates("customer_id", keep="first")
    valid, rejected = _split(
        df,
        {
            "missing_customer_id": df["customer_id"].notna() & (df["customer_id"] != ""),
            "unknown_segment": df["segment"].isin(SEGMENTS),
            "unknown_country": df["country"].isin(COUNTRIES),
            "bad_onboarded_date": df["onboarded_date"].notna(),
        },
    )
    cols = ["customer_id", "customer_name", "segment", "country", "onboarded_date"]
    return valid[cols].sort_values("customer_id").reset_index(drop=True), rejected


def clean_invoices(
    raw: pd.DataFrame, customer_ids: pd.Series
) -> tuple[pd.DataFrame, pd.DataFrame]:
    df = raw.copy()
    df["issue_date"] = pd.to_datetime(df["issue_date"], errors="coerce")
    df["due_date"] = pd.to_datetime(df["due_date"], errors="coerce")
    df["amount"] = pd.to_numeric(df["amount"], errors="coerce")
    df["terms_days"] = pd.to_numeric(df["terms_days"], errors="coerce")
    df = _latest_first(df).drop_duplicates("invoice_id", keep="first")
    valid, rejected = _split(
        df,
        {
            "amount_not_positive": df["amount"] > 0,
            "bad_dates": df["issue_date"].notna() & df["due_date"].notna(),
            "due_before_issue": df["due_date"] >= df["issue_date"],
            "unknown_customer": df["customer_id"].isin(customer_ids),
        },
    )
    valid["terms_days"] = valid["terms_days"].astype(int)
    cols = ["invoice_id", "customer_id", "issue_date", "due_date", "terms_days", "amount", "currency"]
    return valid[cols].sort_values("invoice_id").reset_index(drop=True), rejected


def clean_payments(
    raw: pd.DataFrame, invoice_ids: pd.Series
) -> tuple[pd.DataFrame, pd.DataFrame]:
    df = raw.copy()
    df["payment_date"] = pd.to_datetime(df["payment_date"], errors="coerce")
    df["amount"] = pd.to_numeric(df["amount"], errors="coerce")
    df = _latest_first(df).drop_duplicates("payment_id", keep="first")
    valid, rejected = _split(
        df,
        {
            "amount_not_positive": df["amount"] > 0,
            "bad_payment_date": df["payment_date"].notna(),
            "unknown_invoice": df["invoice_id"].isin(invoice_ids),
        },
    )
    cols = ["payment_id", "invoice_id", "payment_date", "amount", "method"]
    return valid[cols].sort_values("payment_id").reset_index(drop=True), rejected


def clean_credit_limits(
    raw: pd.DataFrame, customer_ids: pd.Series
) -> tuple[pd.DataFrame, pd.DataFrame]:
    df = raw.copy()
    df["effective_from"] = pd.to_datetime(df["effective_from"], errors="coerce")
    df["credit_limit"] = pd.to_numeric(df["credit_limit"], errors="coerce")
    df = _latest_first(df).drop_duplicates(["customer_id", "effective_from"], keep="first")
    valid, rejected = _split(
        df,
        {
            "limit_not_positive": df["credit_limit"] > 0,
            "bad_effective_from": df["effective_from"].notna(),
            "unknown_customer": df["customer_id"].isin(customer_ids),
        },
    )
    cols = ["customer_id", "effective_from", "credit_limit"]
    return valid[cols].sort_values(cols[:2]).reset_index(drop=True), rejected


def current_limits(limits: pd.DataFrame, as_of: str | pd.Timestamp) -> pd.DataFrame:
    """The limit in force on as_of: the latest row with effective_from <= as_of."""
    as_of = pd.Timestamp(as_of)
    df = limits[limits["effective_from"] <= as_of]
    df = df.sort_values(["customer_id", "effective_from"]).groupby("customer_id").tail(1)
    return df[["customer_id", "credit_limit", "effective_from"]].reset_index(drop=True)


def invoice_status(
    invoices: pd.DataFrame, payments: pd.DataFrame, as_of: str | pd.Timestamp
) -> pd.DataFrame:
    """One row per invoice issued on or before as_of with its payment position.

    outcome is "on_time" or "late" once we know, and "not_due" for unpaid
    invoices whose due date hasn't passed yet. Lateness is known on the due
    date: if it isn't fully paid by then, it's late.
    """
    as_of = pd.Timestamp(as_of)
    inv = invoices[invoices["issue_date"] <= as_of].copy()
    pay = payments[payments["payment_date"] <= as_of].sort_values(["invoice_id", "payment_date"])
    pay = pay.merge(inv[["invoice_id", "amount"]].rename(columns={"amount": "invoice_amount"}), on="invoice_id")
    pay["cum_paid"] = pay.groupby("invoice_id")["amount"].cumsum()

    paid = pay.groupby("invoice_id")["amount"].sum().rename("paid_amount")
    settled = (
        pay[pay["cum_paid"] >= pay["invoice_amount"] - 0.005]
        .groupby("invoice_id")["payment_date"].min()
        .rename("settled_date")
    )
    inv = inv.merge(paid, on="invoice_id", how="left").merge(settled, on="invoice_id", how="left")
    inv["paid_amount"] = inv["paid_amount"].fillna(0.0).round(2)
    inv["outstanding_amount"] = (inv["amount"] - inv["paid_amount"]).clip(lower=0).round(2)
    is_open = inv["settled_date"].isna()
    inv.loc[~is_open, "outstanding_amount"] = 0.0

    inv["days_past_due"] = 0
    overdue = is_open & (inv["due_date"] < as_of)
    inv.loc[overdue, "days_past_due"] = (as_of - inv.loc[overdue, "due_date"]).dt.days
    inv["days_late_at_settlement"] = (inv["settled_date"] - inv["due_date"]).dt.days.clip(lower=0)

    inv["outcome"] = "not_due"
    inv.loc[~is_open & (inv["settled_date"] <= inv["due_date"]), "outcome"] = "on_time"
    inv.loc[~is_open & (inv["settled_date"] > inv["due_date"]), "outcome"] = "late"
    inv.loc[overdue, "outcome"] = "late"
    inv["is_open"] = is_open
    return inv.reset_index(drop=True)
