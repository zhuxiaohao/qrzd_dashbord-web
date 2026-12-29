-- ============================================================================
-- 17_refresh_preg_daily.sql —— 预聚合表每日刷新（MAU 当月/上月 + 周留存近 3 周）
-- 库: qrzd
-- 执行: 每日 02:00（scheduler.py 在 04 + 11 + 15 之后执行）
-- 说明:
--   1) MAU：重算「上月 + 当月」两个月（跨月边界仍会变化，历史月份不变）
--   2) 周留存：重算最近 3 周（本周 week_users 随当日变化；上周 retained 随本周增长变化）
-- 兼容: MySQL 5.6.16
-- ============================================================================

SET @today = CURDATE();
SET @m_cutoff = DATE_FORMAT(DATE_SUB(@today, INTERVAL 1 MONTH), '%Y-%m-01');

DELETE FROM qrzd_stats_user_month
WHERE period_month >= DATE_FORMAT(@m_cutoff, '%Y-%m');

INSERT INTO qrzd_stats_user_month (period_month, active_users, updated_at)
SELECT DATE_FORMAT(created_at, '%Y-%m') AS period_month,
       COUNT(DISTINCT uid)             AS active_users,
       NOW()
FROM qrzd_trade
WHERE status = 0
  AND trade_status IN (2, 3, 4, 5, 9, 14)
  AND uid IS NOT NULL
  AND created_at >= @m_cutoff
GROUP BY DATE_FORMAT(created_at, '%Y-%m');

SET @this_mon = DATE_SUB(@today, INTERVAL WEEKDAY(@today) DAY);
SET @w_cutoff = DATE_SUB(@this_mon, INTERVAL 2 WEEK);

DELETE FROM qrzd_stats_retention_weekly WHERE week_start >= @w_cutoff;

INSERT INTO qrzd_stats_retention_weekly
  (week_start, week_users, retained_users, updated_at)
SELECT
  w.week_start,
  w.week_users,
  COALESCE(r.retained, 0) AS retained_users,
  NOW()
FROM (
  SELECT DATE_SUB(DATE(created_at), INTERVAL WEEKDAY(created_at) DAY) AS week_start,
         COUNT(DISTINCT uid) AS week_users
  FROM qrzd_trade
  WHERE status = 0
    AND trade_status IN (2, 3, 4, 5, 9, 14)
    AND uid IS NOT NULL
    AND created_at >= @w_cutoff
  GROUP BY week_start
) w
LEFT JOIN (
  SELECT a.week_start AS week_start, COUNT(*) AS retained
  FROM (
    SELECT uid,
           DATE_SUB(DATE(created_at), INTERVAL WEEKDAY(created_at) DAY) AS week_start
    FROM qrzd_trade
    WHERE status = 0
      AND trade_status IN (2, 3, 4, 5, 9, 14)
      AND uid IS NOT NULL
      AND created_at >= @w_cutoff
    GROUP BY uid, week_start
  ) a
  JOIN (
    SELECT uid,
           DATE_SUB(DATE(created_at), INTERVAL WEEKDAY(created_at) DAY) AS week_start
    FROM qrzd_trade
    WHERE status = 0
      AND trade_status IN (2, 3, 4, 5, 9, 14)
      AND uid IS NOT NULL
      AND created_at >= DATE_ADD(@w_cutoff, INTERVAL 7 DAY)
    GROUP BY uid, week_start
  ) b
    ON b.uid = a.uid
   AND b.week_start = DATE_ADD(a.week_start, INTERVAL 7 DAY)
  GROUP BY a.week_start
) r ON r.week_start = w.week_start;
