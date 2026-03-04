# E-Ops Dashboard

本项目是电商运维与全链路分析平台（FastAPI + SQLAlchemy + React）。

## SQL 性能瓶颈闭环
### 1) 瓶颈现象
- `orders`/`system_logs` 数据量增长后，`JOIN + GROUP BY + 时间窗口` 查询变慢。
- 典型慢查询：慢接口榜、异常监控、延迟分析（`orders` 与 `system_logs` 按 `trace_id` 关联）。

### 2) 解决方案
- 增加复合索引（而非只建单列索引）：
  - `orders(created_at, status)`
  - `orders(user_id, created_at)`
  - `orders(product_id, status)`
  - `orders(server_node, created_at)`
  - `system_logs(created_at, status_code)`
  - `system_logs(created_at, api_path, server_node)`
  - `system_logs(trace_id, response_time_ms)`
  - `system_logs(api_path, response_time_ms)`
- 查询改写：
  - Overview 的慢接口榜限制为最近 24 小时。
  - 机房热力图限制为最近 1 小时。
  - 避免无时间过滤的全表聚合。
- 数据治理配套：
  - 清洗脚本去重/剔除坏数据，保证统计稳定。

### 3) 落地文件
- 索引脚本：
  - `backend/sql/add_perf_indexes_postgres.sql`
  - `backend/sql/add_perf_indexes_mysql.sql`
- 执行计划检查：
  - `backend/sql/QUERY_TUNING.md`
- 初始化 DDL（含性能索引）：
  - `backend/sql/init_postgres_mysql.sql`
- 代码实现：
  - `backend/app/models.py`
  - `backend/app/main.py`

### 4) 如何验证
1. 执行索引脚本。  
2. 按 `QUERY_TUNING.md` 跑 `EXPLAIN ANALYZE`。  
3. 关注是否从 `Seq Scan` 变为 `Index Scan/Bitmap Index Scan`，以及总耗时下降。  
4. 在线观察 Dashboard 接口耗时与 500 错误率是否稳定。

## 快速运行
```bash
docker compose up --build
```

- Frontend: `http://localhost:5173`
- Backend: `http://localhost:8000`

## 本轮治理补充
- 日志接入改为持久化队列：`log_ingest_queue`，避免进程内队列导致的重启丢失。
- 高风险接口已加 `X-API-Key` 鉴权（开发默认 `eops-local-dev`，生产请用强随机值覆盖 `ADMIN_API_KEY`）。
- 前端已支持 `VITE_ADMIN_API_KEY` 自动携带鉴权头。
- 新增方言拆分初始化脚本：
  - PostgreSQL: `backend/sql/init_postgres.sql`
  - MySQL 8+: `backend/sql/init_mysql.sql`

## 自动化回归测试
覆盖范围：
- 鉴权：受保护接口必须携带 `X-API-Key`
- ingest 队列：入队 -> worker 落库 -> 队列归零
- 导出：异常导出与透视源导出返回合法 xlsx
- 告警：`/api/alerts/recent` 响应结构与配置字段

一键验证命令（Windows PowerShell）：
```powershell
cd backend; pip install -r requirements.txt; pip install -r requirements-dev.txt; pytest -q
```
