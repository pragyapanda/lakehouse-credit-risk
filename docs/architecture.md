# Architecture

Everything runs in one Databricks workspace on serverless compute. One Unity Catalog schema (`workspace.credit_risk` by default) holds every table, the landing volume and the registered model. Table names start with their layer.

```mermaid
flowchart LR
    gen["Seeded generator<br/>src/credit_risk/generate.py"] --> vol[("Volume: landing<br/>CSV files")]

    subgraph bronze["Bronze: raw, as received"]
        b1[bronze_customers]
        b2[bronze_invoices]
        b3[bronze_payments]
        b4[bronze_credit_limits]
    end

    subgraph silver["Silver: clean, typed, deduped"]
        s1[silver_customers]
        s2[silver_invoices]
        s3[silver_payments]
        s4[silver_credit_limits]
        s5[silver_invoice_status]
        sq[silver_quarantine]
    end

    subgraph gold["Gold: business tables"]
        g1[gold_customer_exposure]
        g2[gold_aging]
        g3[gold_dso]
        g4[gold_review_cases]
        g5[gold_late_payment_predictions]
        g6[gold_customer_late_risk]
    end

    subgraph ml["ML"]
        mlf["MLflow experiment<br/>params, metrics, model"]
        reg["Unity Catalog model<br/>late_payment_model @champion"]
    end

    vol --> bronze
    bronze --> silver
    silver --> g1 & g2 & g3
    g1 & g3 --> g4
    silver --> mlf --> reg --> g5 --> g6

    gold --> sql["Databricks SQL<br/>dashboard queries in sql/"]
    gold --> genie["Genie<br/>plain English questions"]
```

## What each step does

| Notebook | Reads | Writes | Notes |
| --- | --- | --- | --- |
| `00_setup` | nothing | schema, `landing` volume | Catalog and schema are widgets, default `workspace` and `credit_risk`. |
| `01_bronze` | generator | CSV in the volume, four `bronze_*` tables | Every column stays a string. Adds `_ingested_at` and `_source_file`. |
| `02_silver` | `bronze_*` | five `silver_*` tables plus `silver_quarantine` | Types, dedupes, applies rules, fails the task if a check fails. |
| `02b_quality_gate` | `bronze_*`, `silver_quarantine` | task values `gate`, `summary` | Quarantine rate per table against a threshold. Decides pass or fail, never fails itself. |
| `05_quality_alert` | task value `summary` | `ops_quality_alerts` | Runs only on fail. Logs the reason, then fails so the owner gets the email. |
| `03_gold` | `silver_*` | four `gold_*` tables | Exposure, aging, DSO, review cases. |
| `06_country_review` | `gold_review_cases` | one row in `gold_country_review` | Runs once per country in a for-each task. Replaces only its own country's row. |
| `04_ml_late_payment` | `silver_*` | MLflow run, UC model, two `gold_*` tables | Logistic regression, time based split, `champion` alias. |

The job in `databricks.yml` starts on file arrival, routes on the quality gate with a condition task, and fans out per country with a for-each task. [orchestration.md](orchestration.md) has the diagram and the reasons.

## Where the logic lives

The notebooks are thin. They read tables, call functions in `src/credit_risk/`, and write tables. The functions work on pandas DataFrames, so `pytest` can test them on a laptop without Spark.

That's fine at this size (about 15,000 invoices). At millions of rows I'd move silver and gold to Spark SQL or a Lakeflow declarative pipeline and keep pandas only for model training.

## Snapshot date

Every run computes positions "as of" one date (`as_of_date`, default 2026-09-30). The generator stops issuing invoices and payments on that date, and silver ignores payments after it. Rerunning with the same seed and date gives identical tables, which makes the numbers in this repo reproducible.
