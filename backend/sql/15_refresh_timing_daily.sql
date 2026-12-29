-- ============================================================================
-- 15_refresh_timing_daily.sql —— 续订时效分布每日增量（重算近 6 个月及未来到期批次）
-- 库: qrzd
-- 执行: 每日 02:00（scheduler.py 在 04 + 11 之后执行）
-- 兼容: MySQL 5.6.16
-- ============================================================================

SET @today      = CURDATE();
SET @sub_cutoff = DATE_FORMAT(DATE_SUB(@today, INTERVAL 6 MONTH), '%Y-%m-01');
SET @sub_month  = DATE_FORMAT(DATE_SUB(@today, INTERVAL 6 MONTH), '%Y-%m');

DELETE FROM qrzd_stats_subscription_timing WHERE expire_month >= @sub_month;

INSERT INTO qrzd_stats_subscription_timing (expire_month, bucket, users, updated_at)
SELECT y.m, y.bucket, COUNT(*), NOW()
FROM (
  SELECT DATE_FORMAT(x.expire_end, '%Y-%m') AS m,
         CASE
           WHEN x.next_created <= x.expire_end THEN 0
           WHEN TIMESTAMPDIFF(DAY, x.expire_end, x.next_created) <= 30 THEN 1
           WHEN TIMESTAMPDIFF(DAY, x.expire_end, x.next_created) <= 60 THEN 2
           ELSE 3
         END AS bucket
  FROM (
    SELECT e.expire_end,
           (SELECT MIN(r.created_at)
              FROM qrzd_trade r
             WHERE r.uid = e.uid
               AND r.status = 0
               AND r.trade_status IN (2, 3, 4, 5, 9, 14)
               AND r.created_at > e.last_created
               AND r.created_at <= DATE_ADD(e.expire_end, INTERVAL 90 DAY)
           ) AS next_created
    FROM (
      SELECT uid,
             MAX(provide_end_time) AS expire_end,
             MAX(created_at)       AS last_created
      FROM qrzd_trade
      WHERE status = 0
        AND trade_status IN (2, 3, 4, 5, 9, 14)
        AND provide_end_time IS NOT NULL
        AND uid IS NOT NULL
        AND provide_end_time >= @sub_cutoff
      GROUP BY uid, DATE_FORMAT(provide_end_time, '%Y-%m')
    ) e
  ) x
  WHERE x.next_created IS NOT NULL
) y
GROUP BY y.m, y.bucket;
