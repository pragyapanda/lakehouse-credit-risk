# Databricks notebook source
# MAGIC %md
# MAGIC # 04 Late payment model
# MAGIC
# MAGIC Trains a logistic regression that predicts whether an invoice will be paid after its due date, using only facts known on the day it was issued. Then it:
# MAGIC
# MAGIC 1. Logs parameters, metrics and the model to MLflow.
# MAGIC 2. Registers the model in Unity Catalog as `<catalog>.<schema>.late_payment_model` and points the `champion` alias at the new version.
# MAGIC 3. Scores every open invoice that isn't due yet and writes `gold_late_payment_predictions` and `gold_customer_late_risk`.
# MAGIC
# MAGIC The training code lives in `src/credit_risk/model.py` and has local tests.

# COMMAND ----------

# MAGIC %pip install -q "mlflow>=3.1" "scikit-learn>=1.5"

# COMMAND ----------

dbutils.library.restartPython()

# COMMAND ----------

dbutils.widgets.text("catalog", "workspace")
dbutils.widgets.text("schema", "credit_risk")
dbutils.widgets.text("as_of_date", "2026-09-30")

catalog = dbutils.widgets.get("catalog")
schema = dbutils.widgets.get("schema")
as_of_date = dbutils.widgets.get("as_of_date")
db = f"{catalog}.{schema}"
model_name = f"{db}.late_payment_model"

# COMMAND ----------

import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.getcwd(), "..", "src")))

import mlflow
import pandas as pd
from mlflow import MlflowClient

from credit_risk import model
from credit_risk.spark_io import read_table, write_table

mlflow.set_registry_uri("databricks-uc")
user = spark.sql("SELECT current_user()").first()[0]
mlflow.set_experiment(f"/Users/{user}/credit_risk_late_payment")

# COMMAND ----------

customers = read_table(spark, f"{db}.silver_customers")
limits = read_table(spark, f"{db}.silver_credit_limits")
status = read_table(spark, f"{db}.silver_invoice_status")
features = model.build_features(status, customers, limits)

# Hold out the last six months: train on the past, test on what came after.
test_from = (pd.Timestamp(as_of_date) - pd.DateOffset(months=6)).strftime("%Y-%m-%d")
params = {"model": "logistic_regression", "C": 1.0, "test_from": test_from, "as_of_date": as_of_date,
          "features": ",".join(model.FEATURES)}

# COMMAND ----------

with mlflow.start_run(run_name="late_payment_logreg") as run:
    pipe, metrics = model.train_late_payment_model(features, test_from=test_from, c=params["C"])
    mlflow.log_params(params)
    mlflow.log_metrics(metrics)
    example = features[model.FEATURES].head(5)
    info = mlflow.sklearn.log_model(
        pipe,
        name="model",
        input_example=example,
        registered_model_name=model_name,
    )

print(metrics)

# COMMAND ----------

client = MlflowClient()
version = info.registered_model_version
client.set_registered_model_alias(model_name, "champion", version)
print(f"Registered {model_name} version {version} as @champion")

# COMMAND ----------

# Score with the registered champion, the same way a downstream job would.
champion = mlflow.sklearn.load_model(f"models:/{model_name}@champion")
predictions = model.score_open_invoices(champion, features)
predictions = predictions.merge(customers[["customer_id", "customer_name"]], on="customer_id")
predictions["model_version"] = str(version)
predictions["as_of_date"] = as_of_date

customer_risk = (
    predictions.groupby(["customer_id", "customer_name"])
    .agg(
        open_not_due_amount=("outstanding_amount", "sum"),
        expected_late_amount=("outstanding_amount", lambda s: (s * predictions.loc[s.index, "late_probability"]).sum()),
        max_late_probability=("late_probability", "max"),
        high_risk_invoices=("risk_band", lambda s: int((s == "high").sum())),
    )
    .round(2)
    .reset_index()
    .sort_values("expected_late_amount", ascending=False)
)
customer_risk["as_of_date"] = as_of_date

write_table(spark, predictions, f"{db}.gold_late_payment_predictions",
            "Late payment probability for each open invoice that is not due yet. risk_band: low under 0.3, medium 0.3 to 0.6, high above 0.6.")
write_table(spark, customer_risk, f"{db}.gold_customer_late_risk",
            "Per customer roll up of predictions. expected_late_amount = sum of outstanding amount times late probability.")

display(spark.table(f"{db}.gold_customer_late_risk").limit(20))
