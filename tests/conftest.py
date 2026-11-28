import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from credit_risk import generate, silver  # noqa: E402

AS_OF = "2026-09-30"


@pytest.fixture(scope="session")
def raw():
    return generate.generate_all(seed=7, n_customers=60)


@pytest.fixture(scope="session")
def clean(raw):
    customers, _ = silver.clean_customers(raw["customers"])
    invoices, _ = silver.clean_invoices(raw["invoices"], customers["customer_id"])
    payments, _ = silver.clean_payments(raw["payments"], invoices["invoice_id"])
    limits, _ = silver.clean_credit_limits(raw["credit_limits"], customers["customer_id"])
    status = silver.invoice_status(invoices, payments, AS_OF)
    return {
        "customers": customers,
        "invoices": invoices,
        "payments": payments,
        "limits": limits,
        "status": status,
    }
