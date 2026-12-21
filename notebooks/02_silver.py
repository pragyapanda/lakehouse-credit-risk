# Databricks notebook source
# MAGIC %md
# MAGIC # 02 Silver: clean, type, dedupe, join
# MAGIC
# MAGIC Reads the bronze tables, fixes types, removes duplicate rows and splits out rows that fail simple quality rules into `silver_quarantine` with a reason. Then it joins invoices to payments to work out where every invoice stands on the snapshot date.
# MAGIC
# MAGIC The rules live in `src/credit_risk/silver.py` and are covered by local pytest tests.

# COMMAND ----------

dbutils.widgets.text("catalog", "workspace")
dbutils.widgets.text("schema", "credit_risk")
dbutils.widgets.text("as_of_date", "2026-09-30")

catalog = dbutils.widgets.get("catalog")
schema = dbutils.widgets.get("schema")
as_of_date = dbutils.widgets.get("as_of_date")
db = f"{catalog}.{schema}"

# COMMAND ----------

import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.getcwd(), "..", "src")))

import pandas as pd

from credit_risk import silver
from credit_risk.spark_io import write_table

# COMMAND ----------

bronze = {
    name: spark.table(f"{db}.bronze_{name}").drop("_source_file").toPandas()
    for name in ["customers", "invoices", "payments", "credit_limits"]
}

customers, rej_customers = silver.clean_customers(bronze["customers"])
invoices, rej_invoices = silver.clean_invoices(bronze["invoices"], customers["customer_id"])
payments, rej_payments = silver.clean_payments(bronze["payments"], invoices["invoice_id"])
limits, rej_limits = silver.clean_credit_limits(bronze["credit_limits"], customers["customer_id"])
status = silver.invoice_status(invoices, payments, as_of_date)

# COMMAND ----------

# MAGIC %md
# MAGIC ## Checks
# MAGIC
# MAGIC Hard expectations. If one fails the task fails. How much of the batch went to quarantine is judged by the next task, `quality_gate`, which routes the run instead of failing it.

# COMMAND ----------

checks = {
    "customer_id is unique": customers["customer_id"].is_unique,
    "invoice_id is unique": invoices["invoice_id"].is_unique,
    "payment_id is unique": payments["payment_id"].is_unique,
    "invoice amounts are positive": bool((invoices["amount"] > 0).all()),
    "every payment matches an invoice": bool(payments["invoice_id"].isin(invoices["invoice_id"]).all()),
    "every customer has a credit limit": bool(customers["customer_id"].isin(limits["customer_id"]).all()),
    "outstanding never exceeds invoice amount": bool((status["outstanding_amount"] <= status["amount"] + 0.01).all()),
}
for name, ok in checks.items():
    print(("PASS " if ok else "FAIL ") + name)
failed = [name for name, ok in checks.items() if not ok]
if failed:
    raise AssertionError(f"Silver checks failed: {failed}")

# COMMAND ----------

write_table(spark, customers, f"{db}.silver_customers", "Business customers, one row each, names and country codes cleaned.")
write_table(spark, invoices, f"{db}.silver_invoices", "Invoices with typed dates and amounts, duplicates removed.")
write_table(spark, payments, f"{db}.silver_payments", "Payments that match a known invoice and have a positive amount.")
write_table(spark, limits, f"{db}.silver_credit_limits", "Credit limit history: one row per customer per change, with the date it took effect.")
write_table(
    spark,
    status.drop(columns=["is_open"]),
    f"{db}.silver_invoice_status",
    f"Every invoice with paid and outstanding amounts as of {as_of_date}. outcome is on_time, late or not_due.",
)

# COMMAND ----------

quarantine = pd.concat(
    [
        pd.DataFrame(
            {
                "source_table": table,
                "reject_reason": rej["reject_reason"].astype(str),
                "record_json": rej.drop(columns=["reject_reason"]).astype(str).apply(lambda r: r.to_json(), axis=1),
            }
        )
        for table, rej in [
            ("customers", rej_customers),
            ("invoices", rej_invoices),
            ("payments", rej_payments),
            ("credit_limits", rej_limits),
        ]
        if len(rej)
    ],
    ignore_index=True,
)
write_table(spark, quarantine, f"{db}.silver_quarantine", "Rows that failed a silver quality rule, kept for review instead of dropped.")
display(spark.sql(f"SELECT source_table, reject_reason, count(*) AS rows FROM {db}.silver_quarantine GROUP BY ALL ORDER BY rows DESC"))
