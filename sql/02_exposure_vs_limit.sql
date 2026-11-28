-- Exposure against limit, the 25 largest exposures. Bar chart: customer_name
-- on the axis, open_exposure and credit_limit as two series.

SELECT
  customer_name,
  segment,
  country,
  open_exposure,
  credit_limit,
  utilisation,
  headroom,
  over_limit
FROM workspace.credit_risk.gold_customer_exposure
ORDER BY open_exposure DESC
LIMIT 25;
