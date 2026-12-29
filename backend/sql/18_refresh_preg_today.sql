-- ============================================================================
-- 18_refresh_preg_today.sql —— 预聚合表当日补刷（当月 MAU）
-- 库: qrzd
-- 执行: 每 30 分钟（scheduler.py 在 05 + 12 之后执行）
-- 说明: 只重算当月 MAU（单条索引查询，~0.2s），保证「本月活跃用户」接近实时；
--       周留存与历史月份在每日 02:00（17_refresh_preg_daily.sql）刷新
-- 兼容: MySQL 5.6.16
-- ============================================================================

SET @today   = CURDATE();
SET @m_start = DATE_FORMAT(@today, '%Y-%m-01');
SET @m_end   = DATE_ADD(@today, INTERVAL 1 DAY);
SET @m_key   = DATE_FORMAT(@today, '%Y-%m');

DELETE FROM qrzd_stats_user_month WHERE period_month = @m_key;

INSERT INTO qrzd_stats_user_month (period_month, active_users, updated_at)
SELECT @m_key, COUNT(DISTINCT uid), NOW()
FROM qrzd_trade
WHERE status = 0
  AND trade_status IN (2, 3, 4, 5, 9, 14)
  AND uid IS NOT NULL
  AND created_at >= @m_start
  AND created_at <  @m_end;
