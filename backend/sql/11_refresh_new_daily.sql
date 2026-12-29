-- ============================================================================
-- 11_refresh_new_daily.sql —— 新增统计表的每日增量（昨日 + 近月批次重算）
-- 库: qrzd
-- 执行: 每日 02:00（scheduler.py 在 04_refresh_daily.sql 之后执行）
-- 说明:
--   1) 订阅续订：重算 [当月-6个月, 未来] 的到期批次（续订窗口 90 天，近月与未来批次仍会变化）
--   2) 支付漏斗：重算昨日（渠道 1/2 + 全渠道 0）
--   3) 学校日宽表：重算昨日
-- 兼容: MySQL 5.6.16
-- ============================================================================

SET @today = CURDATE();
SET @sub_cutoff = DATE_FORMAT(DATE_SUB(@today, INTERVAL 6 MONTH), '%Y-%m-01');
SET @sub_month  = DATE_FORMAT(DATE_SUB(@today, INTERVAL 6 MONTH), '%Y-%m');
SET @day_start = DATE_SUB(@today, INTERVAL 1 DAY);
SET @day_end   = @today;

DELETE FROM qrzd_stats_subscription WHERE expire_month >= @sub_month;

SET SESSION group_concat_max_len = 65536;

INSERT INTO qrzd_stats_subscription
  (expire_month, school_id, grade_name, expired_users, renewed_users, updated_at)
SELECT
  e.expire_month,
  e.school_id,
  e.grade_name,
  COUNT(DISTINCT e.uid)   AS expired_users,
  COUNT(DISTINCT r.uid)   AS renewed_users,
  NOW()
FROM (
  SELECT
    uid,
    DATE_FORMAT(provide_end_time, '%Y-%m') AS expire_month,
    MAX(provide_end_time)                  AS expire_end,
    MAX(created_at)                        AS last_created,
    CAST(
      SUBSTRING_INDEX(
        GROUP_CONCAT(school_id ORDER BY created_at DESC, id DESC SEPARATOR ','),
        ',', 1
      ) AS UNSIGNED
    )                                      AS school_id,
    COALESCE(
      SUBSTRING_INDEX(
        GROUP_CONCAT(COALESCE(grade_name, '') ORDER BY created_at DESC, id DESC SEPARATOR '\x1f'),
        '\x1f', 1
      ),
      ''
    )                                      AS grade_name
  FROM qrzd_trade
  WHERE status = 0
    AND trade_status IN (2, 3, 4, 5, 9, 14)
    AND provide_end_time IS NOT NULL
    AND uid IS NOT NULL
    AND provide_end_time >= @sub_cutoff
  GROUP BY uid, DATE_FORMAT(provide_end_time, '%Y-%m')
) e
LEFT JOIN qrzd_trade r
  ON r.uid = e.uid
 AND r.status = 0
 AND r.trade_status IN (2, 3, 4, 5, 9, 14)
 AND r.created_at > e.last_created
 AND r.created_at <= DATE_ADD(e.expire_end, INTERVAL 90 DAY)
GROUP BY e.expire_month, e.school_id, e.grade_name;

DELETE FROM qrzd_stats_pay_funnel WHERE stat_date = @day_start;

INSERT INTO qrzd_stats_pay_funnel
  (stat_date, channel, orders_total, orders_paid, orders_unpaid, gmv_paid, avg_pay_minutes, updated_at)
SELECT
  @day_start,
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
  AND created_at >= @day_start
  AND created_at <  @day_end
  AND payment_channel IS NOT NULL
GROUP BY payment_channel;

INSERT INTO qrzd_stats_pay_funnel
  (stat_date, channel, orders_total, orders_paid, orders_unpaid, gmv_paid, avg_pay_minutes, updated_at)
SELECT
  @day_start,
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
  AND created_at >= @day_start
  AND created_at <  @day_end;

DELETE FROM qrzd_stats_school_daily WHERE stat_date = @day_start;

INSERT INTO qrzd_stats_school_daily
  (stat_date, school_id, orders, users, gmv, refund_orders, refund_amount, updated_at)
SELECT
  @day_start,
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
  AND created_at >= @day_start
  AND created_at <  @day_end
  AND school_id > 0
GROUP BY school_id;
