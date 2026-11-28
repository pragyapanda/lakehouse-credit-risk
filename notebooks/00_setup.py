# Databricks notebook source
# MAGIC %md
# MAGIC # 00 Setup
# MAGIC
# MAGIC Creates the Unity Catalog schema and a volume for raw landing files.
# MAGIC
# MAGIC On Databricks Free Edition the catalog `workspace` already exists, so this notebook only creates the schema inside it. Change the widgets to write somewhere else.

# COMMAND ----------

dbutils.widgets.text("catalog", "workspace")
dbutils.widgets.text("schema", "credit_risk")

catalog = dbutils.widgets.get("catalog")
schema = dbutils.widgets.get("schema")

import re

for name in (catalog, schema):
    if not re.fullmatch(r"[A-Za-z0-9_]+", name):
        raise ValueError(f"Use letters, numbers and underscores only: {name!r}")

# COMMAND ----------

spark.sql(f"CREATE SCHEMA IF NOT EXISTS {catalog}.{schema} COMMENT 'Synthetic B2B credit risk lakehouse: bronze, silver and gold tables plus the late payment model'")
spark.sql(f"CREATE VOLUME IF NOT EXISTS {catalog}.{schema}.landing COMMENT 'Raw CSV files as they arrive, before bronze'")

# COMMAND ----------

display(spark.sql(f"SHOW VOLUMES IN {catalog}.{schema}"))
