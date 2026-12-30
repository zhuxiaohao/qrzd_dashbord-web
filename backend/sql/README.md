# SQL 宽表与刷新脚本清单（MySQL 5.6.16 + RDS GTID 兼容）

| 脚本 | 职责 | 执行方式 |
| :--- | :--- | :--- |
| `01_indexes.sql` | 核心联合索引（含支付漏斗、到期批次、单校档案、商品明细） | 首次上线低峰执行 |
| `02_create_stats_tables.sql` | 创建基础运营宽表 | 首次上线执行（DDL） |
| `03_backfill_history.sql` | 历史日宽表一次性回填 | 首次上线低峰执行 |
| `04_refresh_daily.sql` | 昨日日宽表增量刷新（先删后插） | `scheduler.py` 每日 `02:00` |
| `05_refresh_today.sql` | 当日日宽表补刷（固化会话变量） | `scheduler.py` 每小时 `:05/:35` |
| `06_stats_queries.sql` | 常用验证查询参考 | 人工排查 |
| `07_user_metrics.sql` | 用户指标宽表/索引说明 | 人工/初始化 |
| `08_subscription.sql` | 订阅续订宽表回填 | 首次上线执行 |
| `09_pay_funnel.sql` | 支付漏斗宽表回填 | 首次上线执行 |
| `10_school_daily.sql` | 学校日宽表回填 | 首次上线执行 |
| `11_refresh_new_daily.sql` | 订阅/漏斗/学校日增量刷新（先删后插） | `scheduler.py` 每日 `02:00` |
| `12_refresh_new_today.sql` | 支付漏斗/学校当日补刷（固化会话变量） | `scheduler.py` 每小时 `:05/:35` |
| `13_platform_tables.sql` | 平台工程表（审计/目标/DQ/调度状态） | 首次上线执行（DDL） |
| `14_subscription_timing.sql` | 续订时效分布回填 | 首次上线执行 |
| `15_refresh_timing_daily.sql` | 续订时效日刷新 | `scheduler.py` 每日 `02:00` |
| `16_preg_aggregate.sql` | MAU/周留存/RFM 预聚合建表回填（无临时表） | 首次上线执行（须 `--autocommit`） |
| `17_refresh_preg_daily.sql` | MAU/周留存日刷新 | `scheduler.py` 每日 `02:00` |
| `18_refresh_preg_today.sql` | 当月 MAU 当日补刷 | `scheduler.py` 每小时 `:05/:35` |
| `19_own_magazine_daily.sql` | 自研杂志日宽表建表回填（`LEFT(name,180)`） | 首次上线执行 |
| `20_refresh_own_magazine_daily.sql` | 自研杂志近 7 天回溯刷新 | `scheduler.py` 每日 `02:00` + `:10/:40` |
| `21_item_sales_daily.sql` | 商品销量日宽表建表回填（派生表 JOIN） | 首次上线执行 |
| `22_refresh_item_sales_daily.sql` | 商品销量近 7 天回溯刷新（派生表 JOIN） | `scheduler.py` 每日 `02:00` + `:10/:40` |
| `23_refresh_recent_daily.sql` | 近 7 天全维度回溯修复（含首单今日回补与支付漏斗） | `scheduler.py` 每小时 `:10/:40` |
| `24_semester_retention.sql` | 跨学期留存预聚合建表（数据由 Python 写入） | `scheduler.py` 每日 `02:00` |
| `25_auth_revoked_jti.sql` | 已吊销 Token JTI 持久化表（退出登录 / 刷新防重放） | 首次上线执行（DDL） |
| `26_followup_records.sql` | 运营异常跟进记录与流转留痕表 | 首次上线执行（DDL） |
| `27_product_perf_tables.sql` | 商品分析性能优化：退款索引 + 退款/年级日宽表 + 周期快照表与历史回填 | 首次上线执行（须 `--autocommit`），完成后运行 `python3 backend/scheduler.py --once product_snap` |
| `28_refresh_product_daily.sql` | 商品退款/年级日宽表近 7 天回溯刷新 | `scheduler.py` 每日 `02:00` + `:10/:40` |
| `29_user_order_freq_snapshot.sql` | 用户下单次数分布快照表（all 与 30/90/365 天，秒开） | 首次建表后运行 `python3 backend/scheduler.py --once user_freq`，并由 `scheduler.py` 每日 `02:00` + 零点缺失补刷 |
| `30_auth_users.sql` | 独立运营看板账号与菜单权限表（`TEXT` 存 JSON 权限列表，兼容 MySQL 5.6） | 首次上线执行（DDL） |
| `31_recon_daily.sql` | 资金对账中心订单日宽表建表与历史全量回填（MySQL 5.6 兼容） | 首次上线执行（DDL+回填） |
| `32_refresh_recon_full.sql` | 资金对账中心订单日宽表每日全量重刷（兜底跨月历史退款） | `scheduler.py` 每日 `02:00` |
| `33_refresh_recon_recent.sql` | 资金对账中心订单日宽表当日+近7天增量刷新 | `scheduler.py` 每小时 `:05/:35` |
