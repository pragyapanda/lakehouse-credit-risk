-- Portfolio headline numbers for the dashboard's counter tiles.
-- Tables live in workspace.credit_risk by default. Change the prefix if you
-- used other catalog or schema values in the job.

SELECT
  e.as_of_date,
  count(*)                                              AS customers,
  round(sum(e.open_exposure), 0)                        AS total_exposure_eur,
  round(sum(e.credit_limit), 0)                         AS total_limits_eur,
  round(sum(e.open_exposure) / sum(e.credit_limit), 3)  AS portfolio_utilisation,
  round(sum(e.overdue_amount), 0)                       AS overdue_eur,
  sum(CAST(e.over_limit AS INT))                        AS customers_over_limit,
  round(sum(d.receivables) / sum(d.window_sales) * max(d.window_days), 1) AS portfolio_dso_days
FROM workspace.credit_risk.gold_customer_exposure AS e
JOIN workspace.credit_risk.gold_dso AS d USING (customer_id)
GROUP BY e.as_of_date;
