# Orders Data Cleaning Playbook

## 1) SQL cleaning (recommended)
- PostgreSQL: run `backend/sql/clean_orders_postgres.sql`
- MySQL 8+: run `backend/sql/clean_orders_mysql.sql`

Output tables:
- `orders_rejects`: rows with missing critical fields or invalid status
- `orders_clean`: deduplicated and valid rows (one row per `trace_id`)

## 2) API quality checks
- `GET /api/data-quality/orders-report`
- `GET /api/data-quality/orders-duplicates?limit=50`

## 3) Excel cleaning checklist (if doing manually)
1. Duplicate the source sheet as `orders_clean_work`.
2. Add helper column `is_completed`:
   - `=IF([@order_status]="completed",1,0)`
3. Filter blanks in key columns (`user_id`,`product_id`,`amount`,`status`,`created_at`) and move them to a separate sheet `orders_rejects`.
4. Sort by `trace_id` then `created_at` ascending.
5. Data -> Remove Duplicates, key: `trace_id`.
6. Validate with Pivot Table:
   - Rows: `region`
   - Values: `order_id` (Count), `is_completed` (Sum)
   - Conversion rate = `is_completed / order_id`