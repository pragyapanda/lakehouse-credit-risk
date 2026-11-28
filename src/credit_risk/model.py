"""Late payment model: features, training and scoring.

The question the model answers: for an invoice that isn't due yet, how
likely is it to be paid after its due date? Every feature is something the
supplier knew on the day the invoice was issued, so there's no peeking at
the future.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, brier_score_loss, precision_score, recall_score, roc_auc_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

CATEGORICAL = ["segment", "country"]
NUMERIC = [
    "log_amount",
    "terms_days",
    "amount_to_limit",
    "tenure_days",
    "prior_invoice_count",
    "prior_late_rate",
]
FEATURES = CATEGORICAL + NUMERIC


def _prior_history(status: pd.DataFrame) -> pd.DataFrame:
    """Count earlier invoices and how many were late, as known on issue date.

    An earlier invoice counts only if its due date is before this invoice's
    issue date, because that's when its on time or late outcome became known.
    """
    parts = []
    for _, g in status.groupby("customer_id", sort=False):
        by_due = g.sort_values("due_date")
        due = by_due["due_date"].to_numpy()
        late_cum = np.concatenate([[0], np.cumsum(by_due["outcome"].eq("late").to_numpy())])
        idx = np.searchsorted(due, g["issue_date"].to_numpy(), side="left")
        parts.append(
            pd.DataFrame(
                {"prior_invoice_count": idx, "prior_late_count": late_cum[idx]},
                index=g.index,
            )
        )
    hist = pd.concat(parts).reindex(status.index)
    hist["prior_late_rate"] = np.where(
        hist["prior_invoice_count"] > 0,
        hist["prior_late_count"] / hist["prior_invoice_count"].clip(lower=1),
        0.0,
    )
    return hist


def build_features(
    status: pd.DataFrame, customers: pd.DataFrame, limits: pd.DataFrame
) -> pd.DataFrame:
    """One row per invoice with model features plus label columns."""
    df = status.merge(
        customers[["customer_id", "segment", "country", "onboarded_date"]], on="customer_id", how="left"
    )
    # The credit limit in force on the issue date.
    lim = limits.sort_values("effective_from")[["customer_id", "effective_from", "credit_limit"]]
    df = pd.merge_asof(
        df.sort_values("issue_date"),
        lim,
        left_on="issue_date",
        right_on="effective_from",
        by="customer_id",
        direction="backward",
    ).sort_values("invoice_id").reset_index(drop=True)

    df["log_amount"] = np.log1p(df["amount"])
    df["amount_to_limit"] = (df["amount"] / df["credit_limit"]).fillna(1.0)
    df["tenure_days"] = (df["issue_date"] - df["onboarded_date"]).dt.days.clip(lower=0)
    df = df.join(_prior_history(df)[["prior_invoice_count", "prior_late_rate"]])
    df["label"] = df["outcome"].map({"late": 1, "on_time": 0})
    return df


def train_late_payment_model(
    features: pd.DataFrame, test_from: str | pd.Timestamp, c: float = 1.0
) -> tuple[Pipeline, dict]:
    """Train on invoices issued before test_from, evaluate on the rest.

    Only invoices with a known outcome are used. A time based split mirrors
    how the model would be used: trained on the past, scoring the future.
    """
    test_from = pd.Timestamp(test_from)
    known = features[features["label"].notna()]
    train = known[known["issue_date"] < test_from]
    test = known[known["issue_date"] >= test_from]

    pipe = Pipeline(
        [
            (
                "prep",
                ColumnTransformer(
                    [
                        ("cat", OneHotEncoder(handle_unknown="ignore"), CATEGORICAL),
                        ("num", StandardScaler(), NUMERIC),
                    ]
                ),
            ),
            ("clf", LogisticRegression(C=c, max_iter=1000)),
        ]
    )
    pipe.fit(train[FEATURES], train["label"].astype(int))

    y_test = test["label"].astype(int)
    p = pipe.predict_proba(test[FEATURES])[:, 1]
    pred = (p >= 0.5).astype(int)
    metrics = {
        "train_rows": float(len(train)),
        "test_rows": float(len(test)),
        "test_late_rate": float(y_test.mean()),
        "roc_auc": float(roc_auc_score(y_test, p)),
        "average_precision": float(average_precision_score(y_test, p)),
        "brier": float(brier_score_loss(y_test, p)),
        "precision_at_0_5": float(precision_score(y_test, pred, zero_division=0)),
        "recall_at_0_5": float(recall_score(y_test, pred, zero_division=0)),
    }
    return pipe, metrics


def score_open_invoices(pipe: Pipeline, features: pd.DataFrame) -> pd.DataFrame:
    """Late payment probability for open invoices that aren't due yet."""
    todo = features[(features["outcome"] == "not_due") & (features["outstanding_amount"] > 0)].copy()
    todo["late_probability"] = pipe.predict_proba(todo[FEATURES])[:, 1].round(4)
    todo["risk_band"] = pd.cut(
        todo["late_probability"], bins=[-0.01, 0.3, 0.6, 1.0], labels=["low", "medium", "high"]
    ).astype(str)
    cols = [
        "invoice_id", "customer_id", "issue_date", "due_date", "amount",
        "outstanding_amount", "late_probability", "risk_band",
    ]
    return todo[cols].sort_values("late_probability", ascending=False).reset_index(drop=True)
