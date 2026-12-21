# lakehouse-credit-risk

A small Databricks lakehouse for a supplier that sells to businesses on credit: how much each customer owes against their limit, how old that debt is, and which invoices are likely to be paid late.

## Start here

Picture a supplier of building materials or restaurant goods. Its customers are other businesses, and they don't pay on the spot. They get 30, 45 or 60 days to pay each invoice. The credit team has two jobs: decide how much a customer can owe at once (their credit limit), and spot early who's going to pay late so they can call before it becomes a write off.

A lakehouse is one place where raw files, cleaned tables, reports and machine learning models all live together, with the same access rules over all of them.

This repo shows that end to end on Databricks with invented data:

- 300 made up business customers, about 15,000 invoices and the payments against them, generated from a fixed seed so every run gives the same numbers
- a cleaning step that catches duplicates and bad rows and keeps them aside instead of losing them
- the tables a credit team reads every week: exposure against limit, aging, days sales outstanding and a review list with reasons
- a simple model that predicts which open invoices will be paid late, tracked and registered so you can see which version produced which prediction
- SQL for a dashboard and a guide for setting up Genie, so someone can ask "who's over their limit?" in plain English

## What's in it

The data moves through three layers. Each one is a set of Delta tables (Databricks' table format, which keeps history and handles updates safely).

| Layer | What it holds | In plain words |
| --- | --- | --- |
| Bronze | `bronze_customers`, `bronze_invoices`, `bronze_payments`, `bronze_credit_limits` | Exactly what arrived, every column as text, plus when and from which file. Nothing fixed yet. |
| Silver | `silver_customers`, `silver_invoices`, `silver_payments`, `silver_credit_limits`, `silver_invoice_status`, `silver_quarantine` | Cleaned and typed. Duplicates removed. Rows that break a rule go to quarantine with the reason. Invoices are matched to payments so you know what's still open. |
| Gold | `gold_customer_exposure`, `gold_aging`, `gold_dso`, `gold_review_cases`, `gold_late_payment_predictions`, `gold_customer_late_risk` | The answers. One table per question the credit team asks. |

MLflow keeps a record of every model training run: the settings, the scores and the model file itself. Unity Catalog is Databricks' catalog and permission layer. Here it holds the schema, the tables, the landing volume (a folder for raw files) and the registered model, so one set of permissions covers all of it.

| Folder | What's there |
| --- | --- |
| `notebooks/` | Databricks notebooks, in run order: `00_setup`, `01_bronze`, `02_silver`, `02b_quality_gate`, `03_gold`, then `06_country_review` (once per country) and `04_ml_late_payment`. `05_quality_alert` runs only when the quality gate fails. |
| `src/credit_risk/` | The actual logic as plain Python functions: data generator, cleaning rules, gold tables, model. The notebooks call these. |
| `tests/` | 37 pytest tests for that logic. They run on a laptop with no Databricks account. |
| `databricks.yml` | A Databricks Asset Bundle that deploys the notebooks as one Lakeflow Job: file arrival trigger, retries, a quality gate with an if/else condition task, a for-each task per country, failure and slow-run alerts, and `dev` and `prod` targets. See [docs/orchestration.md](docs/orchestration.md). |
| `scripts/validate_bundle.py` | Checks `databricks.yml` against the Databricks CLI's bundle schema without a workspace. CI runs it on every pull request. |
| `sql/` | Four queries for a dashboard: headline numbers, exposure against limit, aging, top risk customers. |
| `genie/` | How to set up a Genie space on the gold tables, with instructions to paste and eight sample questions. |
| `docs/architecture.md` | A diagram of how it fits together. |

## Run it

You need a Databricks Free Edition account (free, serverless only). Pick one of the two ways.

### Option A: deploy the bundle (recommended)

1. Install the [Databricks CLI](https://docs.databricks.com/aws/en/dev-tools/cli/install) (version 1.28 or later).
2. Log in: `databricks auth login --host https://<your-workspace-url>`. Note the profile name it saves.
3. Clone this repo and `cd` into it.
4. Deploy: `databricks bundle deploy -p <profile>`. This uploads the notebooks and `src/` and creates a job called `[dev <your name>] credit_risk_pipeline`.
5. Run it: `databricks bundle run credit_risk_pipeline -p <profile>`. It takes a few minutes. Every task runs on serverless compute.
6. Open **Catalog**, then `workspace`, then `credit_risk` to see the tables and the model.

### Option B: import by hand

1. In your workspace, open **Workspace**, then your home folder, and choose **Create**, then **Git folder**. Paste this repo's URL.
2. Open `notebooks/00_setup` and run it, then `01_bronze`, `02_silver`, `03_gold` and `04_ml_late_payment` in order. Attach each to **Serverless**.

The notebooks import from `../src`, so keep the folder layout as it is.

### Then

1. Open **SQL Editor**, paste each file from `sql/`, and add the results to a new dashboard.
2. Follow `genie/README.md` to set up Genie.

### Run the tests locally

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/pytest
```

## Product decisions

### Rules for the review list, a model only for the open invoices

The weekly review list comes from four readable rules: over limit, near limit, money more than 90 days overdue, and DSO over 75 days. The model only answers a narrower question: of the invoices that aren't due yet, which will be paid late? I rejected a single "risk score" that drives the review list, because an analyst has to explain to sales why a customer is on hold, and "the model said so" doesn't work for that.

### Logistic regression, not gradient boosting

It scores about 0.76 ROC AUC on held out months of this data. A boosted tree might add a few points, but logistic regression gives one weight per feature that a credit manager can read and challenge. Every feature is something known on the day the invoice was issued. A customer's late history only counts invoices whose due date had already passed, so the model can't see the future.

### Quarantine bad rows instead of dropping them

Silver writes rejected rows to `silver_quarantine` with a reason. I rejected silent filtering because a missing invoice is missing exposure, and the credit team would never know.

### Route a bad batch, don't just fail it

A quality gate measures how much of each source table was quarantined. If any table is above 5%, a condition task sends the run to an alert task that records the reason and emails the owner, and gold keeps last week's good numbers. I rejected a plain task failure because the owner then has to read logs to learn which table was bad. The full reasoning for the job's shape (trigger, retries, for-each, alerts, environments) is in [docs/orchestration.md](docs/orchestration.md).

### One schema with layer prefixes, not three schemas

Free Edition comes with a catalog called `workspace`, and Genie works best when the tables it needs sit together with clear names. I rejected separate bronze, silver and gold schemas: tidier on paper, more permission setup and more for a new reader to find.

## What's simulated

All of it. The customers, names, invoices, payments and credit limits are generated by `src/credit_risk/generate.py` from a random seed. Company names are random syllables stuck together. No real dataset is used, so there's nothing to license. The generator adds realistic mess on purpose (duplicate invoices, stray spaces and capitals in names, zero amount payments, payments pointing at invoices that don't exist) so the cleaning step has something to do. How late a customer pays is driven by a hidden risk score plus their sector and country, which is why the model can learn something. Real payment behaviour is messier.

**Honest status:** the 37 local tests pass. During the build, notebooks 02 to 04 were also run locally with Spark and MLflow replaced by stand ins to check the Python logic, and the four SQL queries were run against those results in DuckDB. `databricks.yml` passes the bundle schema check from Databricks CLI v1.28.0 (`scripts/validate_bundle.py`). But the notebooks were written for Databricks and haven't been run in a live workspace by this build, because that needs an account login it didn't have. Expect to fix small things on the first real run.

## What I'd do next

- Run it on Free Edition, fix whatever breaks, and add screenshots of the dashboard and a Genie conversation.
- Move silver and gold from pandas to Spark SQL or a Lakeflow declarative pipeline with built in expectations, so it scales past a laptop sized dataset.
- Switch the file arrival trigger to a table update trigger once bronze is a streaming table, so downstream jobs can chain on data rather than files.
- Make bronze incremental (append new files, merge into silver) instead of rebuilding from scratch each run.
- Check the model's calibration by risk band and track how predictions compare to what actually happened, month by month.
- Add a suggested limit change per customer, so the review list ends with a proposal and not just a flag.

## Built with Claude Code

This repo was drafted with [Claude Code](https://claude.com/claude-code).

## License

MIT, see [LICENSE](LICENSE). Every company and number in the data is invented.
