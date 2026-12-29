-- ============================================================================
-- 12_refresh_new_today.sql —— 新增统计表的当日补刷（每 30 分钟）
-- 库: qrzd
-- 执行: scheduler.py 在 05_refresh_today.sql 之后执行
-- 说明:
--   1) 支付漏斗：删当日重写（渠道 1/2 + 全渠道 0）
--   2) 学校日宽表：删当日重写
--   3) 订阅续订不在本文件：按日重算（见 11_refresh_new_daily.sql），避免 30 分钟一次的重查询
-- 兼容: MySQL 5.6.16
-- ============================================================================

SET @today          = CURDATE();
SET @today_start    = @today;
SET @tomorrow_start = DATE_ADD(@today, INTERVAL 1 DAY);
SET @stat_date      = @today_start;

DELETE FROM qrzd_stats_pay_funnel WHERE stat_date = @stat_date;

INSERT INTO qrzd_stats_pay_funnel
  (stat_date, channel, orders_total, orders_paid, orders_unpaid, gmv_paid, avg_pay_minutes, updated_at)
SELECT
  @stat_date,
  payment_channel,
  COUNT(*),
  SUM(CASE WHEN pay_status = 2 THEN 1 ELSE 0 END),
  SUM(CASE WHEN pay_status = 1 THEN 1 ELSE 0 END),
  COALESCE(SUM(CASE WHEN pay_status = 2 THEN receipt ELSE 0 END), 0),
  ROUND(AVG(CASE WHEN pay_status = 2 AND paytime IS NOT NULL AND paytime >= created_at
                 THEN TIMESTAMPDIFF(SECOND, created_at, paytime) END) / 60, 2),
  NOW()
FROM qrzd_trade
WHERE status = 0
  AND created_at >= @today_start
  AND created_at <  @tomorrow_start
  AND payment_channel IS NOT NULL
GROUP BY payment_channel;

INSERT INTO qrzd_stats_pay_funnel
  (stat_date, channel, orders_total, orders_paid, orders_unpaid, gmv_paid, avg_pay_minutes, updated_at)
SELECT
  @stat_date,
  0,
  COUNT(*),
  SUM(CASE WHEN pay_status = 2 THEN 1 ELSE 0 END),
  SUM(CASE WHEN pay_status = 1 THEN 1 ELSE 0 END),
  COALESCE(SUM(CASE WHEN pay_status = 2 THEN receipt ELSE 0 END), 0),
  ROUND(AVG(CASE WHEN pay_status = 2 AND paytime IS NOT NULL AND paytime >= created_at
                 THEN TIMESTAMPDIFF(SECOND, created_at, paytime) END) / 60, 2),
  NOW()
FROM qrzd_trade
WHERE status = 0
  AND created_at >= @today_start
  AND created_at <  @tomorrow_start;

DELETE FROM qrzd_stats_school_daily WHERE stat_date = @stat_date;

INSERT INTO qrzd_stats_school_daily
  (stat_date, school_id, orders, users, gmv, refund_orders, refund_amount, updated_at)
SELECT
  @stat_date,
  school_id,
  COUNT(*),
  COUNT(DISTINCT uid),
  COALESCE(SUM(receipt), 0),
  SUM(CASE WHEN refund_fee > 0 THEN 1 ELSE 0 END),
  COALESCE(SUM(refund_fee), 0),
  NOW()
FROM qrzd_trade
WHERE status = 0
  AND trade_status IN (2, 3, 4, 5, 9, 14)
  AND created_at >= @today_start
  AND created_at <  @tomorrow_start
  AND school_id > 0
GROUP BY school_id;
