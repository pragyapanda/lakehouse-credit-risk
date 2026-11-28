# Databricks notebook source
# MAGIC %md
# MAGIC # 03 Gold: business tables
# MAGIC
# MAGIC The tables a credit team reads every week:
# MAGIC
# MAGIC | Table | Question it answers |
# MAGIC | --- | --- |
# MAGIC | `gold_customer_exposure` | How much does each customer owe us right now, and how close are they to their limit? |
# MAGIC | `gold_aging` | How old is the money we're owed? |
# MAGIC | `gold_dso` | How many days of sales are sitting unpaid, per customer? |
# MAGIC | `gold_review_cases` | Which customers should an analyst look at this week, and why? |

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

from credit_risk import gold, silver
from credit_risk.spark_io import read_table, write_table

# COMMAND ----------

customers = read_table(spark, f"{db}.silver_customers")
limits = read_table(spark, f"{db}.silver_credit_limits")
status = read_table(spark, f"{db}.silver_invoice_status")

limits_now = silver.current_limits(limits, as_of_date)
exposure = gold.customer_exposure(customers, limits_now, status)
aging = gold.aging(status).merge(customers[["customer_id", "customer_name"]], on="customer_id")
dso = gold.days_sales_outstanding(status, as_of_date).merge(
    customers[["customer_id", "customer_name"]], on="customer_id"
)
cases = gold.review_cases(exposure, dso)

for frame in (exposure, aging, dso, cases):
    frame["as_of_date"] = as_of_date

# COMMAND ----------

write_table(spark, exposure, f"{db}.gold_customer_exposure",
            "One row per customer: open exposure (unpaid invoice amounts) against the current credit limit. utilisation = open_exposure / credit_limit.")
write_table(spark, aging, f"{db}.gold_aging",
            "Unpaid amounts per customer split into aging buckets by days past due: current, 1-30, 31-60, 61-90, 90+. Sort by bucket_order.")
write_table(spark, dso, f"{db}.gold_dso",
            "Days sales outstanding per customer over a 90 day window. Portfolio DSO = sum(receivables) / sum(window_sales) * 90.")
write_table(spark, cases, f"{db}.gold_review_cases",
            "Customers an analyst should review, with reasons: over_limit, near_limit (90% or more used), overdue_90_plus, high_dso (over 75 days).")

# COMMAND ----------

display(spark.sql(f"""
  SELECT count(*) AS customers,
         round(sum(open_exposure)) AS total_exposure,
         round(sum(credit_limit)) AS total_limits,
         sum(CAST(over_limit AS INT)) AS customers_over_limit
  FROM {db}.gold_customer_exposure
"""))
display(spark.table(f"{db}.gold_review_cases").limit(20))
