-- ============================================================================
-- 23_refresh_recent_daily.sql —— 近 7 天日宽表回溯重刷（修复延迟退款/状态变更）
-- 库: qrzd
-- 执行: 每 30 分钟（scheduler.py 的 recent_repair），或 python scheduler.py --once repair
-- 说明:
--   宽表口径 status=0 AND trade_status IN (2,3,4,5,9,14)，02:00 快照之后若有订单退款
--   （trade_status 变为 7 已退款 / 8 受理中 等），昨日及更早的宽表不会自动更新，
--   导致数据质量校验（宽表 vs 明细）出现差异。本脚本删除并重算近 7 天（不含今天，
--   今天由 05/12 每 30 分钟补刷），可重复执行。
--   必须"先 DELETE 再 INSERT"：整组订单全部退款后该维度行应消失，ON DUPLICATE KEY
--   无法删除旧行。
-- 兼容: MySQL 5.6.16
-- ============================================================================

SET @today_start = CURDATE();
SET @cutoff = DATE_SUB(@today_start, INTERVAL 7 DAY);
SET @today_end = DATE_ADD(@today_start, INTERVAL 1 DAY);

-- ----------------------------------------------------------------------------
-- 1) 日宽表（渠道 1/2 + 全渠道 0）
-- ----------------------------------------------------------------------------
DELETE FROM qrzd_stats_daily WHERE stat_date >= @cutoff AND stat_date < @today_start;

INSERT INTO qrzd_stats_daily
  (stat_date, channel, orders, active_users, gmv, refund_orders, refund_amount, updated_at)
SELECT
  DATE(created_at),
  payment_channel,
  COUNT(*),
  COUNT(DISTINCT uid),
  COALESCE(SUM(receipt), 0),
  SUM(CASE WHEN refund_fee > 0 THEN 1 ELSE 0 END),
  COALESCE(SUM(refund_fee), 0),
  NOW()
FROM qrzd_trade
WHERE status = 0
  AND trade_status IN (2, 3, 4, 5, 9, 14)
  AND created_at >= @cutoff
  AND created_at <  @today_start
  AND payment_channel IS NOT NULL
GROUP BY DATE(created_at), payment_channel;

INSERT INTO qrzd_stats_daily
  (stat_date, channel, orders, active_users, gmv, refund_orders, refund_amount, updated_at)
SELECT
  DATE(created_at),
  0,
  COUNT(*),
  COUNT(DISTINCT uid),
  COALESCE(SUM(receipt), 0),
  SUM(CASE WHEN refund_fee > 0 THEN 1 ELSE 0 END),
  COALESCE(SUM(refund_fee), 0),
  NOW()
FROM qrzd_trade
WHERE status = 0
  AND trade_status IN (2, 3, 4, 5, 9, 14)
  AND created_at >= @cutoff
  AND created_at <  @today_start
GROUP BY DATE(created_at);

-- ----------------------------------------------------------------------------
-- 2) 学校日宽表
-- ----------------------------------------------------------------------------
DELETE FROM qrzd_stats_school_daily WHERE stat_date >= @cutoff AND stat_date < @today_start;

INSERT INTO qrzd_stats_school_daily
  (stat_date, school_id, orders, users, gmv, refund_orders, refund_amount, updated_at)
SELECT
  DATE(created_at),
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
  AND created_at >= @cutoff
  AND created_at <  @today_start
  AND school_id > 0
GROUP BY DATE(created_at), school_id;

-- ----------------------------------------------------------------------------
-- 3) 商户日宽表
-- ----------------------------------------------------------------------------
DELETE FROM qrzd_stats_merchant_daily WHERE stat_date >= @cutoff AND stat_date < @today_start;

INSERT INTO qrzd_stats_merchant_daily
  (stat_date, merchant_no, merchant_name, orders, gmv, updated_at)
SELECT
  DATE(t.created_at),
  t.merchant_no,
  COALESCE(m.sub_mer_name, ll.merchant_name, t.merchant_no),
  COUNT(*),
  COALESCE(SUM(t.receipt), 0),
  NOW()
FROM qrzd_trade t
LEFT JOIN (
  SELECT sub_mer_id, MAX(sub_mer_name) AS sub_mer_name
  FROM qrzd_merchant_info WHERE status = 0 GROUP BY sub_mer_id
) m ON m.sub_mer_id = t.merchant_no
LEFT JOIN (
  SELECT merchant_no, MAX(merchant_name) AS merchant_name
  FROM qrzd_with_draw_llpay WHERE status = 0 GROUP BY merchant_no
) ll ON ll.merchant_no = t.merchant_no
WHERE t.status = 0
  AND t.trade_status IN (2, 3, 4, 5, 9, 14)
  AND t.created_at >= @cutoff
  AND t.created_at <  @today_start
  AND t.merchant_no IS NOT NULL
  AND t.merchant_no <> ''
GROUP BY DATE(t.created_at), t.merchant_no, COALESCE(m.sub_mer_name, ll.merchant_name, t.merchant_no);

-- ----------------------------------------------------------------------------
-- 4) 套餐日宽表
-- ----------------------------------------------------------------------------
DELETE FROM qrzd_stats_pack_daily WHERE stat_date >= @cutoff AND stat_date < @today_start;

INSERT INTO qrzd_stats_pack_daily
  (stat_date, item_pack_id, title, orders, gmv, updated_at)
SELECT
  DATE(t.created_at),
  t.item_pack_id,
  p.title,
  COUNT(*),
  COALESCE(SUM(t.receipt), 0),
  NOW()
FROM qrzd_trade t
LEFT JOIN qrzd_item_pack p ON p.id = t.item_pack_id
WHERE t.status = 0
  AND t.trade_status IN (2, 3, 4, 5, 9, 14)
  AND t.created_at >= @cutoff
  AND t.created_at <  @today_start
  AND t.item_pack_id IS NOT NULL
  AND t.item_pack_id > 0
GROUP BY DATE(t.created_at), t.item_pack_id, p.title;

-- ----------------------------------------------------------------------------
-- 5) 区域日宽表
-- ----------------------------------------------------------------------------
DELETE FROM qrzd_stats_region_daily WHERE stat_date >= @cutoff AND stat_date < @today_start;

INSERT INTO qrzd_stats_region_daily
  (stat_date, province_id, city_id, province_name, city_name, orders, gmv, updated_at)
SELECT
  DATE(t.created_at),
  IFNULL(t.province_id, 0),
  IFNULL(t.city_id, 0),
  p.name,
  c.name,
  COUNT(*),
  COALESCE(SUM(t.receipt), 0),
  NOW()
FROM qrzd_trade t
LEFT JOIN qrzd_province p ON p.id = t.province_id
LEFT JOIN qrzd_city c     ON c.id = t.city_id
WHERE t.status = 0
  AND t.trade_status IN (2, 3, 4, 5, 9, 14)
  AND t.created_at >= @cutoff
  AND t.created_at <  @today_start
  AND t.province_id IS NOT NULL
GROUP BY DATE(t.created_at), IFNULL(t.province_id, 0), IFNULL(t.city_id, 0), p.name, c.name;

-- ----------------------------------------------------------------------------
-- 6) 小时宽表
-- ----------------------------------------------------------------------------
DELETE FROM qrzd_stats_hourly WHERE stat_hour >= @cutoff AND stat_hour < @today_start;

INSERT INTO qrzd_stats_hourly
  (stat_hour, orders, users, updated_at)
SELECT
  DATE_FORMAT(created_at, '%Y-%m-%d %H:00:00'),
  COUNT(*),
  COUNT(DISTINCT uid),
  NOW()
FROM qrzd_trade
WHERE status = 0
  AND trade_status IN (2, 3, 4, 5, 9, 14)
  AND created_at >= @cutoff
  AND created_at <  @today_start
GROUP BY DATE_FORMAT(created_at, '%Y-%m-%d %H:00:00');

-- ----------------------------------------------------------------------------
-- 7) 用户首单表（DATA-02：回补上界扩展至 @today_end，防止今日复购订单被误删后缺失）
-- ----------------------------------------------------------------------------
DELETE FROM qrzd_stats_user_first_order WHERE first_order_at >= @cutoff AND first_order_at < @today_start;

INSERT INTO qrzd_stats_user_first_order (uid, first_order_at, updated_at)
SELECT
  uid,
  MIN(created_at),
  NOW()
FROM qrzd_trade
WHERE status = 0
  AND trade_status IN (2, 3, 4, 5, 9, 14)
  AND created_at >= @cutoff
  AND created_at <  @today_end
  AND uid IS NOT NULL
GROUP BY uid
ON DUPLICATE KEY UPDATE
  first_order_at = LEAST(qrzd_stats_user_first_order.first_order_at, VALUES(first_order_at)),
  updated_at     = VALUES(updated_at);

-- ----------------------------------------------------------------------------
-- 8) 支付漏斗近 7 天回溯重算（P1-05）
-- ----------------------------------------------------------------------------
DELETE FROM qrzd_stats_pay_funnel WHERE stat_date >= @cutoff AND stat_date < @today_start;

INSERT INTO qrzd_stats_pay_funnel
  (stat_date, channel, orders_total, orders_paid, orders_unpaid, gmv_paid, avg_pay_minutes, updated_at)
SELECT
  DATE(created_at),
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
  AND created_at >= @cutoff
  AND created_at <  @today_start
  AND payment_channel IS NOT NULL
GROUP BY DATE(created_at), payment_channel;

INSERT INTO qrzd_stats_pay_funnel
  (stat_date, channel, orders_total, orders_paid, orders_unpaid, gmv_paid, avg_pay_minutes, updated_at)
SELECT
  DATE(created_at),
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
  AND created_at >= @cutoff
  AND created_at <  @today_start
GROUP BY DATE(created_at);
