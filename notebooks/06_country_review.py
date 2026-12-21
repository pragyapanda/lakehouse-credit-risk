# Databricks notebook source
# MAGIC %md
# MAGIC # 06 Country review
# MAGIC
# MAGIC Runs once per country inside a **for-each task**. Each run writes one row for its country to `gold_country_review`, replacing only that country's row, so runs can go in parallel and a retry of one country never touches the others.

# COMMAND ----------

dbutils.widgets.text("catalog", "workspace")
dbutils.widgets.text("schema", "credit_risk")
dbutils.widgets.text("as_of_date", "2026-09-30")
dbutils.widgets.text("country", "NL")

catalog = dbutils.widgets.get("catalog")
schema = dbutils.widgets.get("schema")
as_of_date = dbutils.widgets.get("as_of_date")
country = dbutils.widgets.get("country").strip().upper()
db = f"{catalog}.{schema}"

# COMMAND ----------

import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.getcwd(), "..", "src")))

from credit_risk import gold
from credit_risk.spark_io import read_table

# COMMAND ----------

cases = read_table(spark, f"{db}.gold_review_cases")
row = gold.country_summary(cases, country)
row["as_of_date"] = as_of_date

spark.sql(
    f"""
    CREATE TABLE IF NOT EXISTS {db}.gold_country_review (
        country STRING, customers_to_review BIGINT, high_priority BIGINT,
        open_exposure_under_review DOUBLE, as_of_date STRING
    ) COMMENT 'One row per country: customers to review this week and the money at stake.'
    """
)
(
    spark.createDataFrame(row)
    .write.mode("overwrite")
    .option("replaceWhere", f"country = '{country}'")
    .saveAsTable(f"{db}.gold_country_review")
)
display(row)
