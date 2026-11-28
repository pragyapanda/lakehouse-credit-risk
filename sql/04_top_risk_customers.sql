-- Top risk customers: the review list from the rules, joined to the model's
-- view of invoices that aren't due yet. Table widget.

SELECT
  r.customer_name,
  r.priority,
  r.reasons,
  r.open_exposure,
  r.credit_limit,
  r.utilisation,
  r.overdue_90_plus_amount,
  r.dso_days,
  coalesce(l.expected_late_amount, 0) AS expected_late_amount,
  coalesce(l.high_risk_invoices, 0)   AS high_risk_invoices
FROM workspace.credit_risk.gold_review_cases AS r
LEFT JOIN workspace.credit_risk.gold_customer_late_risk AS l USING (customer_id)
ORDER BY
  CASE r.priority WHEN 'high' THEN 0 ELSE 1 END,
  r.open_exposure DESC
LIMIT 25;
