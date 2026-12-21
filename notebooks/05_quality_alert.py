# Databricks notebook source
# MAGIC %md
# MAGIC # 05 Quality alert
# MAGIC
# MAGIC Runs only when the quality gate says `fail`. It records the batch in `ops_quality_alerts` so the credit team can see why this week's numbers did not refresh, then fails on purpose so the job's failure notification reaches the data owner.
# MAGIC
# MAGIC Gold is not rebuilt, so dashboards keep showing the last good batch instead of a half-broken one.

# COMMAND ----------

dbutils.widgets.text("catalog", "workspace")
dbutils.widgets.text("schema", "credit_risk")
dbutils.widgets.text("as_of_date", "2026-09-30")
dbutils.widgets.text("summary", "")

catalog = dbutils.widgets.get("catalog")
schema = dbutils.widgets.get("schema")
as_of_date = dbutils.widgets.get("as_of_date")
summary = dbutils.widgets.get("summary")
db = f"{catalog}.{schema}"

# COMMAND ----------

spark.sql(
    f"""
    CREATE TABLE IF NOT EXISTS {db}.ops_quality_alerts (
        alerted_at TIMESTAMP, as_of_date STRING, summary STRING
    ) COMMENT 'Batches the quality gate stopped before gold, with the reason.'
    """
)
spark.sql(
    f"INSERT INTO {db}.ops_quality_alerts SELECT current_timestamp(), :as_of, :summary",
    args={"as_of": as_of_date, "summary": summary},
)

# COMMAND ----------

raise RuntimeError(f"Quality gate stopped the {as_of_date} batch before gold: {summary}")
