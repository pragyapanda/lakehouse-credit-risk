# Databricks notebook source
# MAGIC %md
# MAGIC # 02b Quality gate
# MAGIC
# MAGIC Measures how much of each source table went to `silver_quarantine` and hands the job a decision.
# MAGIC
# MAGIC - The decision is published as a **task value** (`gate` = `pass` or `fail`).
# MAGIC - The next task in the job is a **condition task** that reads it and routes the run: `pass` continues to gold, `fail` goes to `quality_alert`.
# MAGIC
# MAGIC The rule itself lives in `src/credit_risk/quality.py` and is covered by local tests.

# COMMAND ----------

dbutils.widgets.text("catalog", "workspace")
dbutils.widgets.text("schema", "credit_risk")
dbutils.widgets.text("max_quarantine_rate", "0.05")

catalog = dbutils.widgets.get("catalog")
schema = dbutils.widgets.get("schema")
max_rate = float(dbutils.widgets.get("max_quarantine_rate"))
db = f"{catalog}.{schema}"

# COMMAND ----------

import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.getcwd(), "..", "src")))

from credit_risk import quality

# COMMAND ----------

tables = ["customers", "invoices", "payments", "credit_limits"]
quarantined = {
    row["source_table"]: row["rows"]
    for row in spark.sql(f"SELECT source_table, count(*) AS rows FROM {db}.silver_quarantine GROUP BY source_table").collect()
}
counts = {t: (spark.table(f"{db}.bronze_{t}").count(), int(quarantined.get(t, 0))) for t in tables}

results = quality.evaluate(counts, max_rate=max_rate)
gate = quality.decision(results)

for r in results:
    print(("PASS " if r.passed else "FAIL ") + r.reason)

# COMMAND ----------

# The condition task compares {{tasks.quality_gate.values.gate}} with "pass".
dbutils.jobs.taskValues.set(key="gate", value=gate)
dbutils.jobs.taskValues.set(key="summary", value=quality.summary(results))
dbutils.jobs.taskValues.set(key="max_rate", value=max_rate)
print(f"gate = {gate}")
