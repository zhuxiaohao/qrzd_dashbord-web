-- ============================================================================
-- 07_user_metrics.sql —— 用户指标（新老客 / 复购 / 留存 / 客单）
-- 库: qrzd
-- 说明: 用户指标无法由日宽表简单累加（需按 uid 去重），采用低频实时 + 10min 缓存
--       统一口径 status=0 AND trade_status IN (2,3,4,5,9,14)
-- 参数: :start / :end 为时间范围；:week_start 为某周周一 00:00:00
-- 兼容: MySQL 5.6.16
-- ============================================================================

-- ----------------------------------------------------------------------------
-- 1) 新客 / 老客（口径 B2：按 uid 首次下单时间）
--    first_order_at 在所选区间内首次出现 => 新客；早于区间开始 => 老客
-- ----------------------------------------------------------------------------
SELECT
  COUNT(DISTINCT t.uid)                                                   AS period_users,
  COUNT(DISTINCT CASE WHEN f.first_order_at >= :start THEN t.uid END)     AS new_users,
  COUNT(DISTINCT CASE WHEN f.first_order_at <  :start THEN t.uid END)     AS old_users
FROM qrzd_trade t
JOIN qrzd_stats_user_first_order f ON f.uid = t.uid
WHERE t.status = 0
  AND t.trade_status IN (2, 3, 4, 5, 9, 14)
  AND t.created_at >= :start
  AND t.created_at <  :end
  AND t.uid IS NOT NULL;

-- ----------------------------------------------------------------------------
-- 2) 复购率（口径 B3：下单≥2次的用户数 / 下单用户数）
-- ----------------------------------------------------------------------------
SELECT
  COUNT(*)                                                       AS users,
  SUM(CASE WHEN cnt >= 2 THEN 1 ELSE 0 END)                      AS repeat_users,
  ROUND(SUM(CASE WHEN cnt >= 2 THEN 1 ELSE 0 END) / COUNT(*) * 100, 2) AS repurchase_rate
FROM (
  SELECT uid, COUNT(*) AS cnt
  FROM qrzd_trade
  WHERE status = 0
    AND trade_status IN (2, 3, 4, 5, 9, 14)
    AND created_at >= :start
    AND created_at <  :end
    AND uid IS NOT NULL
  GROUP BY uid
) x;

-- ----------------------------------------------------------------------------
-- 3) 周留存（口径 B4：本周下单用户，下周是否再下单）
--    示例：:week_start = 某周周一 00:00:00
-- ----------------------------------------------------------------------------
SELECT
  COUNT(DISTINCT a.uid)                                          AS week_users,
  COUNT(DISTINCT b.uid)                                          AS retained_users,
  ROUND(COUNT(DISTINCT b.uid) / COUNT(DISTINCT a.uid) * 100, 2)  AS retention_rate
FROM (
  SELECT DISTINCT uid
  FROM qrzd_trade
  WHERE status = 0
    AND trade_status IN (2, 3, 4, 5, 9, 14)
    AND created_at >= :week_start
    AND created_at <  DATE_ADD(:week_start, INTERVAL 7 DAY)
    AND uid IS NOT NULL
) a
LEFT JOIN (
  SELECT DISTINCT uid
  FROM qrzd_trade
  WHERE status = 0
    AND trade_status IN (2, 3, 4, 5, 9, 14)
    AND created_at >= DATE_ADD(:week_start, INTERVAL 7 DAY)
    AND created_at <  DATE_ADD(:week_start, INTERVAL 14 DAY)
    AND uid IS NOT NULL
) b ON b.uid = a.uid;

-- ----------------------------------------------------------------------------
-- 4) 人均订单数 / 客单价（口径 B5：客单价 = GMV / 订单数）
-- ----------------------------------------------------------------------------
SELECT
  COUNT(*)                          AS orders,
  COUNT(DISTINCT uid)               AS users,
  ROUND(COUNT(*) / COUNT(DISTINCT uid), 2)   AS orders_per_user,
  ROUND(COALESCE(SUM(receipt), 0) / COUNT(*), 2) AS avg_order_value
FROM qrzd_trade
WHERE status = 0
  AND trade_status IN (2, 3, 4, 5, 9, 14)
  AND created_at >= :start
  AND created_at <  :end
  AND uid IS NOT NULL;

-- ----------------------------------------------------------------------------
-- 5) 每日新增/活跃用户（用于用户增长曲线，可按天查）
-- ----------------------------------------------------------------------------
SELECT
  DATE(f.first_order_at)                 AS first_order_date,
  COUNT(*)                               AS new_users
FROM qrzd_stats_user_first_order f
WHERE f.first_order_at >= :start
  AND f.first_order_at <  :end
GROUP BY DATE(f.first_order_at)
ORDER BY first_order_date;
