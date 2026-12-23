# 运营数据中心 · SQL 资产

本项目配套的全部统计 SQL 都放在本目录，**不随服务启动自动执行**，按需手动/脚本执行。
所有 SQL 均在 **`qrzd` 库** 执行（与业务表同库），逻辑代码在 Python 项目内，不改 Java 项目。

## 执行顺序

| 顺序 | 文件 | 用途 | 何时执行 |
|---|---|---|---|
| 01 | `01_indexes.sql` | 统计查询联合索引（`qrzd_trade`） | 上线前一次性执行（业务低峰） |
| 02 | `02_create_stats_tables.sql` | 建统计宽表（6 张） | 上线前一次性执行 |
| 03 | `03_backfill_history.sql` | 历史全量回填（2023-03 至今） | 上线前一次性执行（低峰） |
| 04 | `04_refresh_daily.sql` | 昨日增量刷新（定时 02:00） | 每日定时（APScheduler 调用） |
| 05 | `05_refresh_today.sql` | 当日数据补刷（定时每 30 分钟） | 高频定时（APScheduler 调用） |
| 06 | `06_stats_queries.sql` | 看板各主题查询 SQL | 接口查询（宽表为主） |
| 07 | `07_user_metrics.sql` | 用户指标（新老客/复购/留存） | 低频实时查询 + 10min 缓存 |
| 08 | `08_subscription.sql` | 订阅续订表：建表 + 全量回填（uid 口径） | 上线前一次性执行（已执行：85,274 行，29.1s） |
| 09 | `09_pay_funnel.sql` | 支付转化漏斗表：建表 + 全量回填 | 上线前一次性执行（已执行：2,689 行） |
| 10 | `10_school_daily.sql` | 学校日宽表：建表 + 全量回填 | 上线前一次性执行（已执行：302,850 行） |
| 11 | `11_refresh_new_daily.sql` | 新增表昨日增量（订阅近月批次重算 / 漏斗昨日 / 学校昨日） | 每日 02:00（APScheduler 在 04 之后执行） |
| 12 | `12_refresh_new_today.sql` | 新增表当日补刷（漏斗当日 / 学校当日） | 每 30 分钟（APScheduler 在 05 之后执行） |
| 13 | `13_platform_tables.sql` | 平台表：目标 `qrzd_stats_target` / 审计 `qrzd_audit_log` / 数据质量 `qrzd_stats_dq_log` | 上线前一次性执行（已执行） |
| 14 | `14_subscription_timing.sql` | 续订时效表：建表 + 全量回填（到期前/后 1-30/31-60/61-90 天四桶） | 上线前一次性执行（已执行，与订阅表核对一致） |
| 15 | `15_refresh_timing_daily.sql` | 续订时效昨日增量 | 每日 02:00（APScheduler 在 11 之后执行，之后自动跑数据质量校验） |
| 16 | `16_preg_aggregate.sql` | 预聚合表：建表 + 全量回填（MAU / 周留存 / RFM 快照） | 上线前一次性执行（已执行：33.8s，44 月 + 189 周） |
| 17 | `17_refresh_preg_daily.sql` | 预聚合每日刷新（MAU 上月+当月 / 周留存近 3 周） | 每日 02:00（APScheduler 在 15 之后执行，随后写 RFM 快照） |
| 18 | `18_refresh_preg_today.sql` | 当月 MAU 当日补刷（单条索引查询 ~0.2s） | 每 30 分钟（APScheduler 在 12 之后执行） |
| 23 | `23_refresh_recent_daily.sql` | 近 7 天日宽表回溯重刷（修复 02:00 快照后退款/状态变更导致的宽表滞后） | 每 30 分钟（APScheduler `recent_repair`，与 20/22 一起执行） |

## 统一口径

所有统计分组/聚合均使用同一有效交易条件：

```sql
status = 0 AND trade_status IN (2, 3, 4, 5, 9, 14)
```

## 兼容性

- 目标库：MySQL 5.6.16（不使用 CTE / 窗口函数）
- 字符集：utf8mb4
- 宽表主键：保证幂等（重复执行不产生重复数据）

## 数据表清单（02 文件创建）

| 表 | 粒度 | 说明 |
|---|---|---|
| `qrzd_stats_daily` | 日期 × 渠道 | 核心日宽表（orders / active_users / gmv / refund） |
| `qrzd_stats_merchant_daily` | 日期 × 商户 | 商户日宽表（排行用） |
| `qrzd_stats_hourly` | 小时 | 当日/历史小时分布 |
| `qrzd_stats_pack_daily` | 日期 × 套餐 | 商品（套餐）分析 |
| `qrzd_stats_region_daily` | 日期 × 省 × 市 | 区域分析（地图热力/排行） |
| `qrzd_stats_user_first_order` | 用户 | 首单时间（新客/老客判定） |

## 扩展表（08 / 09 / 10 文件创建）

| 表 | 粒度 | 说明 |
|---|---|---|
| `qrzd_stats_subscription` | 到期月 × 学校 × 年级 | 订阅续订（账号 uid 口径）：到期账号数 / 续订账号数（续订 = 到期前最后下单之后、且不晚于到期日+90 天内又有有效订单） |
| `qrzd_stats_pay_funnel` | 日期 × 渠道 | 支付转化漏斗（下单口径，`status=0`）：下单总数 / 已支付 / 未支付 / 已支付GMV / 平均支付耗时（分钟） |
| `qrzd_stats_school_daily` | 日期 × 学校 | 学校日宽表（有效交易）：orders / users / gmv / refund_orders / refund_amount |

> 口径差异提示：
> - 支付漏斗是**下单口径**（含 `pay_status=1` 未支付订单），与「有效交易」口径不同，不能互相替代；
> - 续订表是**账号口径**（`uid`），实测 `child_id` 在 2025 年后基本每单唯一，不能当学生唯一标识；
> - 学校表只存 `school_id`，学校名称/省市区在查询时 join `qrzd_school`（`qrzd_trade.school_name` 为空）。

## 平台表（13 文件创建）

| 表 | 用途 | 写入方 |
|---|---|---|
| `qrzd_stats_target` | 月度目标（period_month × metric：orders/gmv） | `POST /api/targets`（运营/管理员，留审计） |
| `qrzd_audit_log` | 敏感操作审计：导出 / 名单查询 / 目标修改 / 报表生成 / 质量校验 | server.py 审计中间件自动写入 |
| `qrzd_stats_dq_log` | 数据质量对账结果（宽表 vs 明细 5 项） | dq.run_checks（每日 02:00 自动 + 手动） |

## 预聚合表（16 文件创建）

| 表 | 粒度 | 说明 | 刷新 |
|---|---|---|---|
| `qrzd_stats_user_month` | 月份 | 月度去重活跃用户（MAU）；`stats_service._active_users_by_month` 读历史月，当月仍实时（~0.1s 索引查询） | 17 每日重算上月+当月；18 每 30 分钟刷当月 |
| `qrzd_stats_retention_weekly` | 周（周一） | 周活跃 + 相邻两周留存（`retained_users = |本周 ∩ 下周|`） | 17 每日重算最近 3 周 |
| `qrzd_stats_rfm_snapshot` | 快照日 × 窗口 × 分层 | RFM 分层汇总（users/gmv + 总用户/GMV + R/F/M 四分位阈值） | 每日 02:00 `stats_service.write_rfm_snapshot()`（365 天窗口，~30s） |

> 读路径回退策略（`stats_service.py`）：
> - 周留存：`_retention_weekly_preagg` 需覆盖完整 `weeks+1` 周，否则回退 `_retention_live`（原容斥实现）
> - RFM：`_rfm_snapshot_read` 仅命中 365 天默认窗口且快照 ≤7 天，其他窗口/过期/表缺失回退 `_rfm_compute_live`
> - MAU：预聚合表缺失或异常时 `_active_users_by_month` 回退全量实时统计；当月始终实时（保证当日准确）

## 注意

- `01_indexes.sql` 建索引会增加写入开销，建议业务低峰执行；如线上敏感可先只执行前 2 条。
- `03_backfill_history.sql` 全量扫描 310 万订单，需在低峰执行。
- 宽表口径必须与业务报税/对账口径保持一致，修改口径需同时改 `stats_service.py` 与这里的 SQL。
- 执行前建议先备份/确认，`ON DUPLICATE KEY UPDATE` 可重复执行（幂等）。
