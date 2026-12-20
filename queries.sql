-- name: q01_filter
SELECT subscriber_id, name, city, monthly_charges_inr
FROM subscribers
WHERE city IN ('Delhi', 'Pune') AND name LIKE 'A%' AND monthly_charges_inr BETWEEN 600 AND 900
ORDER BY monthly_charges_inr DESC, subscriber_id
LIMIT 10 OFFSET 5;

-- name: q02_plan_summary
SELECT p.plan_id, COUNT(*) AS subscribers, ROUND(AVG(s.monthly_charges_inr), 2) AS avg_charges_inr,
       ROUND(100.0 * SUM(s.churned) / COUNT(*), 2) AS churn_rate_pct
FROM plans AS p INNER JOIN subscribers AS s ON p.plan_id = s.plan_id
GROUP BY p.plan_id
ORDER BY p.plan_id;

-- name: q03_plan_leftjoin
SELECT p.plan_id, p.plan_name, COUNT(s.subscriber_id) AS subscribers
FROM plans AS p LEFT JOIN subscribers AS s ON p.plan_id = s.plan_id
GROUP BY p.plan_id, p.plan_name
ORDER BY p.plan_id;

-- name: q04_idle_agents
SELECT a.agent_id, a.agent_name
FROM agents AS a LEFT JOIN tickets AS t ON a.agent_id = t.agent_id
WHERE t.ticket_id IS NULL
ORDER BY a.agent_id;

-- name: q05_set_operations
WITH billing AS (SELECT DISTINCT subscriber_id FROM tickets WHERE category = 'billing'),
     router AS (SELECT DISTINCT subscriber_id FROM tickets WHERE category = 'router'),
     both_lists AS (SELECT * FROM billing UNION ALL SELECT * FROM router),
     either_set AS (SELECT * FROM billing UNION SELECT * FROM router),
     both_sets AS (SELECT * FROM billing INTERSECT SELECT * FROM router),
     billing_only AS (SELECT * FROM billing EXCEPT SELECT * FROM router)
SELECT (SELECT COUNT(*) FROM both_lists) AS n_union_all,
       (SELECT COUNT(*) FROM either_set) AS n_union,
       (SELECT COUNT(*) FROM both_sets) AS n_intersect,
       (SELECT COUNT(*) FROM billing_only) AS n_billing_only;

-- name: q06_slow_billing_subscribers
WITH closed_billing AS (
    SELECT subscriber_id, resolution_hours
    FROM tickets
    WHERE category = 'billing' AND resolution_hours IS NOT NULL
), billing_resolution AS (
    SELECT subscriber_id, COUNT(*) AS n_tickets, AVG(resolution_hours) AS mean_hours
    FROM closed_billing
    GROUP BY subscriber_id
)
SELECT subscriber_id, n_tickets, ROUND(mean_hours, 2) AS avg_hours
FROM billing_resolution
WHERE mean_hours > (SELECT AVG(resolution_hours) FROM closed_billing)
ORDER BY mean_hours DESC, subscriber_id
LIMIT 5;

-- name: q07_top_per_city
WITH ranked AS (
    SELECT city, subscriber_id, monthly_charges_inr,
           ROW_NUMBER() OVER (PARTITION BY city ORDER BY monthly_charges_inr DESC, subscriber_id) AS row_num,
           RANK() OVER (PARTITION BY city ORDER BY monthly_charges_inr DESC) AS rnk,
           DENSE_RANK() OVER (PARTITION BY city ORDER BY monthly_charges_inr DESC) AS dense_rnk,
           ROUND(AVG(monthly_charges_inr) OVER (PARTITION BY city), 2) AS city_avg_charges_inr
    FROM subscribers
)
SELECT * FROM ranked WHERE row_num <= 3 ORDER BY city, row_num;

-- name: q08_usage_trend
WITH history AS (
    SELECT subscriber_id, month, data_gb,
           LAG(data_gb) OVER (PARTITION BY subscriber_id ORDER BY month) AS previous_gb,
           AVG(data_gb) OVER (PARTITION BY subscriber_id ORDER BY month ROWS BETWEEN 2 PRECEDING AND CURRENT ROW) AS avg_gb
    FROM monthly_usage
)
SELECT subscriber_id, data_gb AS usage_oct_gb, previous_gb AS usage_sep_gb,
       ROUND(100.0 * (data_gb - previous_gb) / NULLIF(previous_gb, 0), 2) AS usage_change_pct,
       ROUND(avg_gb, 2) AS usage_3m_avg_gb
FROM history WHERE month = '2026-10'
ORDER BY subscriber_id;

-- name: q09_features
WITH high_priority AS (
    SELECT subscriber_id, COUNT(*) AS high_priority_tickets
    FROM tickets
    WHERE priority = 'High'
    GROUP BY subscriber_id
), ticket_summary AS (
    SELECT t.subscriber_id, COUNT(*) AS tickets_90d, ROUND(AVG(t.resolution_hours), 2) AS avg_resolution_hours,
           (SELECT h.high_priority_tickets FROM high_priority AS h WHERE h.subscriber_id = t.subscriber_id) AS high_priority_tickets
    FROM tickets AS t
    GROUP BY t.subscriber_id
), october AS (
    SELECT subscriber_id, ROUND(100.0 * (data_gb - previous_gb) / NULLIF(previous_gb, 0), 2) AS usage_change_pct,
           ROUND(avg_gb, 2) AS usage_3m_avg_gb
    FROM (
        SELECT subscriber_id, month, data_gb,
               LAG(data_gb) OVER (PARTITION BY subscriber_id ORDER BY month) AS previous_gb,
               AVG(data_gb) OVER (PARTITION BY subscriber_id ORDER BY month ROWS BETWEEN 2 PRECEDING AND CURRENT ROW) AS avg_gb
        FROM monthly_usage
    ) AS usage_windows
    WHERE month = '2026-10'
)
SELECT s.subscriber_id, p.line, s.contract, s.tenure_months, s.monthly_charges_inr,
       s.support_calls_30d, s.autopay, t.tickets_90d, t.avg_resolution_hours, t.high_priority_tickets,
       u.usage_change_pct, u.usage_3m_avg_gb, s.cancellation_reason, s.retention_offer_declined, s.churned
FROM subscribers AS s INNER JOIN plans AS p ON s.plan_id = p.plan_id
LEFT JOIN ticket_summary AS t ON s.subscriber_id = t.subscriber_id
LEFT JOIN october AS u ON s.subscriber_id = u.subscriber_id
ORDER BY s.subscriber_id;
