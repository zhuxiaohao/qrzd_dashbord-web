-- ============================================================================
-- 20_refresh_own_magazine_daily.sql —— 自研杂志日宽表每日刷新（重算近 7 天）
-- 库: qrzd
-- 执行: 每日 02:00（scheduler.py 在 04 + 11 + 15 之后执行）
-- 说明: 重算近 7 天以覆盖延迟状态变更/退款；当日数据由统计接口实时查询 qrzd_trade_detail
-- 兼容: MySQL 5.6.16
-- ============================================================================

SET @today = CURDATE();
SET @cutoff = DATE_SUB(@today, INTERVAL 7 DAY);

DELETE FROM qrzd_stats_own_magazine_daily WHERE stat_date >= @cutoff AND stat_date < @today;

INSERT INTO qrzd_stats_own_magazine_daily
  (stat_date, name, orders, quantity, gmv, updated_at)
SELECT
  DATE(d.created_at) AS stat_date,
  LEFT(d.name, 180) AS name,
  COUNT(*) AS orders,
  SUM(d.quantity) AS quantity,
  SUM(d.fee * d.quantity) AS gmv,
  NOW()
FROM qrzd_trade_detail d
WHERE d.status = 0
  AND d.trade_status IN (2, 3, 4, 5, 9, 14)
  AND d.created_at >= @cutoff
  AND d.created_at < @today
  AND (
    d.name LIKE '%漫画国学%' OR d.name LIKE '%漫话国学%'
    OR d.name LIKE '%喜欢写作文%'
    OR d.name LIKE '%幽默大师%'
    OR d.name LIKE '%看图说画%' OR d.name LIKE '%看图说话%'
    OR d.name LIKE '%奶龙来了%'
    OR d.name LIKE '%兴趣英语%'
  )
GROUP BY DATE(d.created_at), LEFT(d.name, 180);
