-- Dashboard reconciliation for PostgreSQL
SELECT status, count(*) AS orders, sum(total)/100.0 AS order_value_usd
FROM orders GROUP BY status ORDER BY status;

SELECT name, available, threshold FROM product
WHERE available <= threshold ORDER BY available;

WITH days AS (
  SELECT (now() AT TIME ZONE 'UTC')::date - i AS day
  FROM generate_series(0, 13) AS s(i)
), daily AS (
  SELECT day, coalesce(sum(o.total), 0)/100.0 AS usd
  FROM days LEFT JOIN orders o ON o.placed = day AND o.status <> 'Cancelled'
  GROUP BY day
)
SELECT day, usd, sum(usd) OVER (ORDER BY day) AS running_usd
FROM daily ORDER BY day;
