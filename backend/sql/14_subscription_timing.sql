-- ============================================================================
-- 14_subscription_timing.sql —— 续订时效分布（建表 + 全量回填）
-- 库: qrzd
-- 口径（与 qrzd_stats_subscription 一致，uid 账号口径）:
--   取每个 (uid, 到期月) 批次，在其「最后下单之后、到期日+90天内」的下一笔有效订单时间，
--   按距到期日的天数分桶: 0=到期前(提前续订), 1=到期后1-30天, 2=31-60天, 3=61-90天
-- 兼容: MySQL 5.6.16
-- ============================================================================

CREATE TABLE IF NOT EXISTS `qrzd_stats_subscription_timing` (
  `expire_month` VARCHAR(7) NOT NULL COMMENT '到期月 YYYY-MM',
  `bucket`       TINYINT    NOT NULL COMMENT '0=到期前, 1=1-30天, 2=31-60天, 3=61-90天',
  `users`        INT        NOT NULL DEFAULT 0 COMMENT '续订账号数',
  `updated_at`   DATETIME   NOT NULL COMMENT '刷新时间',
  PRIMARY KEY (`expire_month`, `bucket`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='运营统计-续订时效分布(到期月×续订距到期天数)';

DELETE FROM qrzd_stats_subscription_timing;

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
      GROUP BY uid, DATE_FORMAT(provide_end_time, '%Y-%m')
    ) e
  ) x
  WHERE x.next_created IS NOT NULL
) y
GROUP BY y.m, y.bucket;
