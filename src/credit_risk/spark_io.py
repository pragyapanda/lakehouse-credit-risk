"""Small helpers to move pandas frames in and out of Delta tables.

Only used inside Databricks notebooks. pyspark is imported lazily so the rest
of the package (and the tests) never need it.
"""

from __future__ import annotations

import pandas as pd

DATE_COLUMNS = {
    "onboarded_date", "issue_date", "due_date", "payment_date",
    "effective_from", "settled_date", "as_of_date",
}


def read_table(spark, full_name: str) -> pd.DataFrame:
    """Read a table into pandas with date columns as datetime64."""
    pdf = spark.table(full_name).toPandas()
    for col in DATE_COLUMNS & set(pdf.columns):
        pdf[col] = pd.to_datetime(pdf[col])
    return pdf


def write_table(spark, pdf: pd.DataFrame, full_name: str, comment: str | None = None) -> None:
    """Overwrite a managed Delta table from pandas, storing dates as DATE."""
    from pyspark.sql import functions as F

    sdf = spark.createDataFrame(pdf)
    for col in DATE_COLUMNS & set(pdf.columns):
        sdf = sdf.withColumn(col, F.to_date(col))
    (
        sdf.write.mode("overwrite")
        .option("overwriteSchema", "true")
        .saveAsTable(full_name)
    )
    if comment:
        escaped = comment.replace("'", "\\'")
        spark.sql(f"COMMENT ON TABLE {full_name} IS '{escaped}'")
