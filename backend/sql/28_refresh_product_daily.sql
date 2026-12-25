-- ============================================================================
-- 28_refresh_product_daily.sql —— 商品退款/年级日宽表增量刷新（重算近 7 天）
-- 库: qrzd
-- 执行: 每日 02:00（run_daily_refresh）及每 30 分钟近 7 天回溯修复（run_recent_repair）
-- 兼容: MySQL 5.6.16
-- ============================================================================

SET @today = CURDATE();
SET @cutoff = DATE_SUB(@today, INTERVAL 7 DAY);

DELETE FROM qrzd_stats_item_refund_daily
WHERE stat_date >= @cutoff AND stat_date < @today;

INSERT INTO qrzd_stats_item_refund_daily
  (stat_date, name, refund_orders, refund_amount, updated_at)
SELECT
  DATE(d.created_at) AS stat_date,
  LEFT(d.name, 180) AS name,
  COUNT(DISTINCT d.id) AS refund_orders,
  COALESCE(SUM(COALESCE(d.fee, 0) * COALESCE(rd.trade_detail_refund_quantity, 0)), 0) AS refund_amount,
  NOW()
FROM qrzd_trade_refund_detail rd
JOIN qrzd_trade_detail d ON d.id = rd.tradedetailid
WHERE rd.status = 0
  AND d.status = 0
  AND d.trade_status IN (2, 3, 4, 5, 9, 14)
  AND d.created_at >= @cutoff
  AND d.created_at < @today
  AND d.name IS NOT NULL
  AND d.name <> ''
GROUP BY DATE(d.created_at), LEFT(d.name, 180);

DELETE FROM qrzd_stats_grade_daily
WHERE stat_date >= @cutoff AND stat_date < @today;

INSERT INTO qrzd_stats_grade_daily
  (stat_date, grade_name, orders, users, gmv, updated_at)
SELECT
  DATE(t.created_at) AS stat_date,
  LEFT(t.grade_name, 128) AS grade_name,
  COUNT(*) AS orders,
  COUNT(DISTINCT t.uid) AS users,
  COALESCE(SUM(t.receipt), 0) AS gmv,
  NOW()
FROM qrzd_trade t
WHERE t.status = 0
  AND t.trade_status IN (2, 3, 4, 5, 9, 14)
  AND t.created_at >= @cutoff
  AND t.created_at < @today
  AND t.grade_name IS NOT NULL
  AND t.grade_name <> ''
GROUP BY DATE(t.created_at), LEFT(t.grade_name, 128);
