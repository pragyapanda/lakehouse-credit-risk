# Genie setup

Genie lets someone in the credit team ask questions in plain English ("who's over their limit?") and get an answer written as SQL against the gold tables. This guide sets one up on top of this project.

When this was written (November 2026) the Databricks docs had started calling Genie spaces "Genie Agents" in the sidebar. The steps are the same either way.

## Before you start

Run the `credit_risk_pipeline` job once so the gold tables exist. On Free Edition you get one small SQL warehouse, which is enough.

## Steps

1. Open Genie in the sidebar and click **New**.
2. Add these tables (all in `workspace.credit_risk` unless you changed the job parameters):
   - `gold_customer_exposure`
   - `gold_aging`
   - `gold_dso`
   - `gold_review_cases`
   - `gold_late_payment_predictions`
   - `gold_customer_late_risk`
   - `silver_invoice_status` (only for invoice level questions)
3. Under **Configure**, then **Settings**, pick your SQL warehouse as the default warehouse.
4. Paste the instructions below into the **Instructions** panel.
5. Add the sample questions below under **Common questions**, and add the queries in `../sql/` as example SQL queries so Genie learns how the tables join.
6. Ask each sample question and check the SQL Genie writes against the expected table. Fix the instructions where it guesses wrong.

The notebooks already put a comment on every gold table explaining what it holds. Genie reads those comments, so keep them up to date if you change a table.

## Instructions to paste

```text
You answer questions for a credit team at a supplier that sells to business customers on credit terms. All amounts are in EUR. All data is synthetic.

Definitions:
- Exposure (open_exposure) is the unpaid amount on a customer's invoices. Use gold_customer_exposure.
- Utilisation is open_exposure divided by credit_limit. Over limit means utilisation above 1.
- Overdue means unpaid after the due date. Aging buckets are current, 1-30, 31-60, 61-90 and 90+ days past due. Always sort buckets by bucket_order, never alphabetically.
- DSO (days sales outstanding) per customer is in gold_dso. For the whole portfolio, compute sum(receivables) / sum(window_sales) * 90. Never average dso_days across customers.
- Late payment means paid after the due date. Predictions in gold_late_payment_predictions only cover open invoices that are not due yet. late_probability is between 0 and 1.
- Review cases in gold_review_cases are customers an analyst should look at. The reasons column lists every rule that fired.

Join tables on customer_id. Show customer_name rather than customer_id in answers. Round money to whole euros.
If a question asks about anything outside these tables (real companies, credit scores from bureaus, payment forecasts beyond the open invoices), say the data doesn't cover it.
```

## Sample questions and the table that should answer them

| # | Question | Expected table(s) |
| --- | --- | --- |
| 1 | What's our total exposure and how much of it is overdue? | `gold_customer_exposure` |
| 2 | Which customers are over their credit limit, and by how much? | `gold_customer_exposure` |
| 3 | How much money is more than 90 days past due? | `gold_aging` |
| 4 | Show outstanding amounts by aging bucket. | `gold_aging` |
| 5 | What's the portfolio DSO, and which 10 customers have the highest DSO? | `gold_dso` |
| 6 | Which customers should we review this week, and why? | `gold_review_cases` |
| 7 | Which open invoices are most likely to be paid late? | `gold_late_payment_predictions` |
| 8 | Which construction customers have the most money expected to come in late? | `gold_customer_late_risk` joined to `gold_customer_exposure` for segment |

Question 8 is the one to watch: Genie has to join two tables to filter by segment. If it gets it wrong, add `sql/04_top_risk_customers.sql` as an example query; it shows the join on `customer_id`.
