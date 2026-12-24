-- ============================================================================
-- 05_refresh_today.sql —— 当日数据补刷（每 30 分钟执行）
-- 库: qrzd
-- 执行: Python APScheduler 每 30 分钟
-- 说明: 先删除当日旧统计数据，再重新聚合写入，保证口径最新、无脏数据
-- 兼容: MySQL 5.6.16
-- ============================================================================

SET @today_start    = CURDATE();                                        -- 今天 00:00:00
SET @tomorrow_start = DATE_ADD(@today_start, INTERVAL 1 DAY);           -- 明天 00:00:00
SET @stat_date      = @today_start;

-- ----------------------------------------------------------------------------
-- 1) 日宽表（渠道 1/2）
-- ----------------------------------------------------------------------------
DELETE FROM qrzd_stats_daily WHERE stat_date = @stat_date;

INSERT INTO qrzd_stats_daily
  (stat_date, channel, orders, active_users, gmv, refund_orders, refund_amount, updated_at)
SELECT
  @stat_date,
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
  AND created_at >= @today_start
  AND created_at <  @tomorrow_start
  AND payment_channel IS NOT NULL
GROUP BY payment_channel;

-- ----------------------------------------------------------------------------
-- 2) 日宽表（全渠道汇总 channel = 0）
-- ----------------------------------------------------------------------------
INSERT INTO qrzd_stats_daily
  (stat_date, channel, orders, active_users, gmv, refund_orders, refund_amount, updated_at)
SELECT
  @stat_date,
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
  AND created_at >= @today_start
  AND created_at <  @tomorrow_start;

-- ----------------------------------------------------------------------------
-- 3) 商户日宽表
-- ----------------------------------------------------------------------------
DELETE FROM qrzd_stats_merchant_daily WHERE stat_date = @stat_date;

INSERT INTO qrzd_stats_merchant_daily
  (stat_date, merchant_no, merchant_name, orders, gmv, updated_at)
SELECT
  @stat_date,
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
  AND t.created_at >= @today_start
  AND t.created_at <  @tomorrow_start
  AND t.merchant_no IS NOT NULL
  AND t.merchant_no <> ''
GROUP BY t.merchant_no, COALESCE(m.sub_mer_name, ll.merchant_name, t.merchant_no);

-- ----------------------------------------------------------------------------
-- 4) 套餐日宽表
-- ----------------------------------------------------------------------------
DELETE FROM qrzd_stats_pack_daily WHERE stat_date = @stat_date;

INSERT INTO qrzd_stats_pack_daily
  (stat_date, item_pack_id, title, orders, gmv, updated_at)
SELECT
  @stat_date,
  t.item_pack_id,
  p.title,
  COUNT(*),
  COALESCE(SUM(t.receipt), 0),
  NOW()
FROM qrzd_trade t
LEFT JOIN qrzd_item_pack p ON p.id = t.item_pack_id
WHERE t.status = 0
  AND t.trade_status IN (2, 3, 4, 5, 9, 14)
  AND t.created_at >= @today_start
  AND t.created_at <  @tomorrow_start
  AND t.item_pack_id IS NOT NULL
  AND t.item_pack_id > 0
GROUP BY t.item_pack_id, p.title;

-- ----------------------------------------------------------------------------
-- 5) 区域日宽表
-- ----------------------------------------------------------------------------
DELETE FROM qrzd_stats_region_daily WHERE stat_date = @stat_date;

INSERT INTO qrzd_stats_region_daily
  (stat_date, province_id, city_id, province_name, city_name, orders, gmv, updated_at)
SELECT
  @stat_date,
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
  AND t.created_at >= @today_start
  AND t.created_at <  @tomorrow_start
  AND t.province_id IS NOT NULL
GROUP BY IFNULL(t.province_id, 0), IFNULL(t.city_id, 0), p.name, c.name;

-- ----------------------------------------------------------------------------
-- 6) 小时宽表（当天 24 小时）
-- ----------------------------------------------------------------------------
DELETE FROM qrzd_stats_hourly WHERE stat_hour >= @today_start AND stat_hour < @tomorrow_start;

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
  AND created_at >= @today_start
  AND created_at <  @tomorrow_start
GROUP BY DATE_FORMAT(created_at, '%Y-%m-%d %H:00:00');

-- ----------------------------------------------------------------------------
-- 7) 用户首单（当天新增新用户，幂等 upsert）
-- ----------------------------------------------------------------------------
INSERT INTO qrzd_stats_user_first_order
  (uid, first_order_at, updated_at)
SELECT
  uid,
  MIN(created_at),
  NOW()
FROM qrzd_trade
WHERE status = 0
  AND trade_status IN (2, 3, 4, 5, 9, 14)
  AND created_at >= @today_start
  AND created_at <  @tomorrow_start
  AND uid IS NOT NULL
GROUP BY uid
ON DUPLICATE KEY UPDATE
  first_order_at = LEAST(qrzd_stats_user_first_order.first_order_at, VALUES(first_order_at)),
  updated_at     = VALUES(updated_at);
