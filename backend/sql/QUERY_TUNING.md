# Query Tuning Checklist (10M+ rows)

## 1) Create indexes
- PostgreSQL: run `backend/sql/add_perf_indexes_postgres.sql`
- MySQL: run `backend/sql/add_perf_indexes_mysql.sql`

## 2) Verify plan uses indexes
### PostgreSQL examples
```sql
EXPLAIN (ANALYZE, BUFFERS)
SELECT api_path, AVG(response_time_ms), MAX(response_time_ms), COUNT(*)
FROM system_logs
WHERE created_at >= NOW() - INTERVAL '24 hours'
GROUP BY api_path
ORDER BY AVG(response_time_ms) DESC
LIMIT 5;
```

```sql
EXPLAIN (ANALYZE, BUFFERS)
SELECT u.id, u.username, SUM(o.amount)
FROM users u
JOIN orders o ON o.user_id = u.id
JOIN system_logs l ON l.trace_id = o.trace_id
WHERE l.response_time_ms > 1000
GROUP BY u.id, u.username
ORDER BY SUM(o.amount) DESC
LIMIT 5;
```

### MySQL examples
```sql
EXPLAIN ANALYZE
SELECT api_path, AVG(response_time_ms), MAX(response_time_ms), COUNT(*)
FROM system_logs
WHERE created_at >= NOW() - INTERVAL 24 HOUR
GROUP BY api_path
ORDER BY AVG(response_time_ms) DESC
LIMIT 5;
```

## 3) Scale-up recommendations
- Partition `orders` and `system_logs` by `created_at` (monthly partitions).
- Build hourly aggregate tables for dashboard cards and trends.
- Re-check plans after major data growth or workload changes.