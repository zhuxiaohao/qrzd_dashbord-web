-- ============================================================================
-- 22_refresh_item_sales_daily.sql —— 商品销量日宽表每日刷新（重算近 7 天）
-- 库: qrzd
-- 执行: 每日 02:00（scheduler.py 在 04 + 11 + 15 之后执行）
-- 说明: 重算近 7 天以覆盖延迟状态变更；当日数据由统计接口实时查询 qrzd_trade_detail
-- 兼容: MySQL 5.6.16
-- ============================================================================

SET @today = CURDATE();
SET @cutoff = DATE_SUB(@today, INTERVAL 7 DAY);

DELETE FROM qrzd_stats_item_sales_daily WHERE stat_date >= @cutoff AND stat_date < @today;

INSERT INTO qrzd_stats_item_sales_daily
  (stat_date, name, press, orders, quantity, gmv, updated_at)
SELECT
  DATE(d.created_at) AS stat_date,
  LEFT(d.name, 180) AS name,
  p.press,
  COUNT(*) AS orders,
  SUM(d.quantity) AS quantity,
  SUM(d.fee * d.quantity) AS gmv,
  NOW()
FROM qrzd_trade_detail d
LEFT JOIN (
  SELECT LEFT(i.name, 180) AS name, MAX(LEFT(i.press, 180)) AS press
  FROM qrzd_item i
  WHERE i.press IS NOT NULL AND i.press <> ''
  GROUP BY LEFT(i.name, 180)
) p ON p.name = LEFT(d.name, 180)
WHERE d.status = 0
  AND d.trade_status IN (2, 3, 4, 5, 9, 14)
  AND d.created_at >= @cutoff
  AND d.created_at < @today
GROUP BY DATE(d.created_at), LEFT(d.name, 180), p.press;
