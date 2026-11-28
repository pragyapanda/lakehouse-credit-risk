# Databricks notebook source
# MAGIC %md
# MAGIC # 01 Bronze: land raw data
# MAGIC
# MAGIC Generates the synthetic source extracts (customers, invoices, payments, credit limits), drops them as CSV files in the `landing` volume, then loads each file into a bronze Delta table as is.
# MAGIC
# MAGIC Bronze keeps every column as a string, exactly as it arrived, plus two audit columns: when it was loaded and which file it came from. Nothing is cleaned here on purpose.

# COMMAND ----------

dbutils.widgets.text("catalog", "workspace")
dbutils.widgets.text("schema", "credit_risk")
dbutils.widgets.text("as_of_date", "2026-09-30")
dbutils.widgets.text("seed", "42")

catalog = dbutils.widgets.get("catalog")
schema = dbutils.widgets.get("schema")
as_of_date = dbutils.widgets.get("as_of_date")
seed = int(dbutils.widgets.get("seed"))

# COMMAND ----------

import os
import sys

# The notebook runs from its own folder, so ../src holds the shared Python logic.
sys.path.insert(0, os.path.abspath(os.path.join(os.getcwd(), "..", "src")))

from credit_risk.generate import generate_all

# COMMAND ----------

raw = generate_all(seed=seed, as_of=as_of_date)
for name, pdf in raw.items():
    print(f"{name}: {len(pdf):,} rows")

# COMMAND ----------

from pyspark.sql import functions as F

landing = f"/Volumes/{catalog}/{schema}/landing/as_of={as_of_date}"
os.makedirs(landing, exist_ok=True)

for name, pdf in raw.items():
    path = f"{landing}/{name}.csv"
    pdf.to_csv(path, index=False)

    bronze = (
        spark.read.option("header", "true")
        .option("inferSchema", "false")
        .csv(path)
        .withColumn("_ingested_at", F.current_timestamp())
        .withColumn("_source_file", F.col("_metadata.file_path"))
    )
    (
        bronze.write.mode("overwrite")
        .option("overwriteSchema", "true")
        .saveAsTable(f"{catalog}.{schema}.bronze_{name}")
    )
    print(f"bronze_{name}: {spark.table(f'{catalog}.{schema}.bronze_{name}').count():,} rows")
