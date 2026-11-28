"""Deterministic synthetic data for a supplier that sells on credit terms.

All companies are invented from random syllables. Nothing here comes from a
real dataset. The same seed always produces the same rows.

The raw (bronze) output is deliberately a little messy so the silver layer
has real work to do: duplicate rows, stray whitespace, mixed case country
codes, a few bad amounts and some payments that point at unknown invoices.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

SEGMENTS = ["Wholesale", "Retail", "Construction", "Hospitality", "Manufacturing"]
SEGMENT_RISK = {
    "Wholesale": 0.0,
    "Retail": 0.25,
    "Construction": 0.6,
    "Hospitality": 0.45,
    "Manufacturing": -0.2,
}
COUNTRIES = ["NL", "DE", "BE", "FR", "ES", "PL"]
COUNTRY_RISK = {"NL": -0.1, "DE": -0.2, "BE": 0.0, "FR": 0.1, "ES": 0.3, "PL": 0.2}
TERMS_DAYS = [30, 45, 60]

_PREFIX = [
    "Brel", "Calv", "Dorn", "Elst", "Fenn", "Grav", "Holm", "Ivar", "Jorv",
    "Kest", "Lunn", "Morr", "Nask", "Orvi", "Pell", "Quin", "Rask", "Sorr",
    "Tavn", "Ulme", "Vexl", "Wend", "Yarr", "Zell",
]
_SUFFIX = ["ane", "ito", "berg", "mark", "ford", "vale", "stad", "wick", "ora", "enco"]
_KIND = [
    "Supplies", "Trading", "Foods", "Builders", "Logistics",
    "Interiors", "Works", "Partners", "Goods", "Outfitters",
]

DEFAULT_START = "2025-01-01"
DEFAULT_AS_OF = "2026-09-30"


def _sigmoid(x: np.ndarray) -> np.ndarray:
    return 1.0 / (1.0 + np.exp(-x))


def _company_names(rng: np.random.Generator, n: int) -> list[str]:
    names: list[str] = []
    seen: set[str] = set()
    while len(names) < n:
        name = (
            f"{rng.choice(_PREFIX)}{rng.choice(_SUFFIX)} {rng.choice(_KIND)}"
        )
        if name in seen:
            continue
        seen.add(name)
        names.append(name)
    return names


def generate_all(
    seed: int = 42,
    n_customers: int = 300,
    start: str = DEFAULT_START,
    as_of: str = DEFAULT_AS_OF,
) -> dict[str, pd.DataFrame]:
    """Return raw customers, invoices, payments and credit_limits tables.

    Dates and amounts are written as strings, the way they'd arrive in a CSV
    export, so the silver layer has to parse and type them.
    """
    rng = np.random.default_rng(seed)
    start_ts = pd.Timestamp(start)
    as_of_ts = pd.Timestamp(as_of)

    # Customers, with a hidden risk score that drives payment behaviour.
    ids = [f"C{i:05d}" for i in range(1, n_customers + 1)]
    names = _company_names(rng, n_customers)
    segments = rng.choice(SEGMENTS, size=n_customers)
    countries = rng.choice(COUNTRIES, size=n_customers)
    onboard_offsets = rng.integers(0, 1270, size=n_customers)  # 2022 to mid 2025
    onboarded = pd.Timestamp("2022-01-01") + pd.to_timedelta(onboard_offsets, unit="D")
    size = np.exp(rng.normal(8.3, 0.8, size=n_customers))  # typical invoice value
    hidden_risk = rng.normal(0.0, 1.0, size=n_customers)
    monthly_orders = rng.uniform(0.6, 4.0, size=n_customers)

    customers = pd.DataFrame(
        {
            "customer_id": ids,
            "customer_name": names,
            "segment": segments,
            "country": countries,
            "onboarded_date": onboarded.strftime("%Y-%m-%d"),
        }
    )

    # Credit limits: one at onboarding, and for some customers a later review.
    limit_rows = []
    for i, cid in enumerate(ids):
        base = float(np.round(size[i] * monthly_orders[i] * rng.uniform(3.5, 6.0), -3)) or 1000.0
        limit_rows.append((cid, onboarded[i].strftime("%Y-%m-%d"), base))
        if rng.random() < 0.4:
            review_date = start_ts + pd.Timedelta(days=int(rng.integers(30, 600)))
            if review_date < as_of_ts:
                factor = 0.6 if hidden_risk[i] > 1.0 else rng.choice([0.8, 1.25, 1.5])
                new_limit = float(np.round(base * factor, -3)) or 1000.0
                limit_rows.append((cid, review_date.strftime("%Y-%m-%d"), new_limit))
    credit_limits = pd.DataFrame(
        limit_rows, columns=["customer_id", "effective_from", "credit_limit"]
    )
    credit_limits["credit_limit"] = credit_limits["credit_limit"].map(lambda v: f"{v:.2f}")

    # Invoices and the payments that settle them.
    inv_rows = []
    pay_rows = []
    inv_n = 0
    pay_n = 0
    for i, cid in enumerate(ids):
        first = max(start_ts, onboarded[i])
        span_days = (as_of_ts - first).days
        if span_days <= 0:
            continue
        n_inv = rng.poisson(monthly_orders[i] * span_days / 30.4)
        issue_offsets = np.sort(rng.integers(0, span_days + 1, size=n_inv))
        seg_risk = SEGMENT_RISK[segments[i]]
        ctry_risk = COUNTRY_RISK[countries[i]]
        terms_weights = [0.6, 0.25, 0.15] if seg_risk < 0.4 else [0.4, 0.3, 0.3]
        for off in issue_offsets:
            inv_n += 1
            invoice_id = f"INV{inv_n:07d}"
            issue = first + pd.Timedelta(days=int(off))
            terms = int(rng.choice(TERMS_DAYS, p=terms_weights))
            due = issue + pd.Timedelta(days=terms)
            amount = max(150.0, round(float(size[i] * rng.lognormal(0.0, 0.6)), 2))
            inv_rows.append(
                (invoice_id, cid, issue.strftime("%Y-%m-%d"), due.strftime("%Y-%m-%d"),
                 terms, f"{amount:.2f}", "EUR")
            )

            logit = (
                -1.4
                + 1.3 * hidden_risk[i]
                + seg_risk
                + ctry_risk
                + 0.35 * np.log(amount / size[i])
                + 0.01 * (terms - 30)
                + rng.normal(0.0, 0.5)
            )
            late = rng.random() < _sigmoid(logit)
            if late:
                if hidden_risk[i] > 1.0 and rng.random() < 0.12:
                    continue  # never paid
                days_late = 1 + int(rng.exponential(8 + 18 * max(hidden_risk[i], 0.0)))
                paid = due + pd.Timedelta(days=days_late)
            else:
                paid = due - pd.Timedelta(days=int(rng.integers(0, min(terms, 20))))
            if paid > as_of_ts:
                continue  # not paid yet as of the snapshot date

            if rng.random() < 0.15:
                first_part = round(amount * 0.6, 2)
                first_date = max(issue, paid - pd.Timedelta(days=int(rng.integers(5, 25))))
                parts = [(first_date, first_part), (paid, round(amount - first_part, 2))]
            else:
                parts = [(paid, amount)]
            for pay_date, pay_amount in parts:
                pay_n += 1
                pay_rows.append(
                    (f"PAY{pay_n:07d}", invoice_id, pay_date.strftime("%Y-%m-%d"),
                     f"{pay_amount:.2f}", str(rng.choice(["bank_transfer", "direct_debit"])))
                )

    invoices = pd.DataFrame(
        inv_rows,
        columns=["invoice_id", "customer_id", "issue_date", "due_date",
                 "terms_days", "amount", "currency"],
    )
    payments = pd.DataFrame(
        pay_rows, columns=["payment_id", "invoice_id", "payment_date", "amount", "method"]
    )

    customers, invoices, payments = _add_mess(rng, customers, invoices, payments)
    return {
        "customers": customers.reset_index(drop=True),
        "invoices": invoices.reset_index(drop=True),
        "payments": payments.reset_index(drop=True),
        "credit_limits": credit_limits.reset_index(drop=True),
    }


def _add_mess(rng, customers, invoices, payments):
    """Introduce the kind of problems real source extracts have."""
    customers = customers.copy()
    n = len(customers)
    messy = rng.random(n) < 0.06
    customers.loc[messy, "customer_name"] = (
        "  " + customers.loc[messy, "customer_name"].str.upper() + " "
    )
    lower = rng.random(n) < 0.05
    customers.loc[lower, "country"] = customers.loc[lower, "country"].str.lower()
    dup_customers = customers.sample(frac=0.02, random_state=int(rng.integers(1e9)))
    customers = pd.concat([customers, dup_customers], ignore_index=True)

    invoices = invoices.copy()
    bad = invoices.sample(frac=0.005, random_state=int(rng.integers(1e9))).index
    invoices.loc[bad, "amount"] = np.where(rng.random(len(bad)) < 0.5, "-1.00", "")
    dup_invoices = invoices.sample(frac=0.02, random_state=int(rng.integers(1e9)))
    invoices = pd.concat([invoices, dup_invoices], ignore_index=True)

    # Extra junk payment rows: unknown invoice references and zero amounts.
    extra = payments.sample(frac=0.015, random_state=int(rng.integers(1e9))).copy()
    k = len(extra)
    extra["payment_id"] = [f"PAY9{j:06d}" for j in range(k)]
    orphan = np.arange(k) % 3 != 0
    extra.loc[orphan, "invoice_id"] = [f"INV9{j:06d}" for j in range(int(orphan.sum()))]
    extra.loc[~orphan, "amount"] = "0.00"
    payments = pd.concat([payments, extra], ignore_index=True)
    return customers, invoices, payments
