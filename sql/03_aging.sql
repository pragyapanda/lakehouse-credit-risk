-- Aging: how old is the money we're owed? Bar chart with aging_bucket on the
-- axis (sorted by bucket_order) and outstanding_eur as the value.

SELECT
  aging_bucket,
  bucket_order,
  round(sum(outstanding_amount), 0) AS outstanding_eur,
  sum(invoice_count)                AS invoices,
  count(DISTINCT customer_id)       AS customers
FROM workspace.credit_risk.gold_aging
GROUP BY aging_bucket, bucket_order
ORDER BY bucket_order;
