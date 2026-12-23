-- ============================================================================
-- 03_backfill_history.sql —— 历史数据全量回填（2023-03 至今）
-- 库: qrzd
-- 说明: 一次性回填宽表；可重复执行（ON DUPLICATE KEY UPDATE 幂等）
-- 注意: 全量扫描 qrzd_trade（约 310 万行），建议业务低峰执行
-- 兼容: MySQL 5.6.16
-- ============================================================================

-- ----------------------------------------------------------------------------
-- 1) 日宽表（渠道 1/2）
-- ----------------------------------------------------------------------------
INSERT INTO qrzd_stats_daily
  (stat_date, channel, orders, active_users, gmv, refund_orders, refund_amount, updated_at)
SELECT
  DATE(created_at)                        AS stat_date,
  payment_channel                         AS channel,
  COUNT(*)                                AS orders,
  COUNT(DISTINCT uid)                     AS active_users,
  COALESCE(SUM(receipt), 0)               AS gmv,
  SUM(CASE WHEN refund_fee > 0 THEN 1 ELSE 0 END) AS refund_orders,
  COALESCE(SUM(refund_fee), 0)            AS refund_amount,
  NOW()
FROM qrzd_trade
WHERE status = 0
  AND trade_status IN (2, 3, 4, 5, 9, 14)
  AND payment_channel IS NOT NULL
GROUP BY DATE(created_at), payment_channel
ON DUPLICATE KEY UPDATE
  orders        = VALUES(orders),
  active_users  = VALUES(active_users),
  gmv           = VALUES(gmv),
  refund_orders = VALUES(refund_orders),
  refund_amount = VALUES(refund_amount),
  updated_at    = VALUES(updated_at);

-- ----------------------------------------------------------------------------
-- 2) 日宽表（全渠道汇总 channel = 0）
--    说明: active_users 需去重，不能对渠道行求和，必须重新从原表统计
-- ----------------------------------------------------------------------------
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
GROUP BY DATE(created_at)
ON DUPLICATE KEY UPDATE
  orders        = VALUES(orders),
  active_users  = VALUES(active_users),
  gmv           = VALUES(gmv),
  refund_orders = VALUES(refund_orders),
  refund_amount = VALUES(refund_amount),
  updated_at    = VALUES(updated_at);

-- ----------------------------------------------------------------------------
-- 3) 商户日宽表
--    说明: 维度表先去重子查询，避免字段重复导致行放大
-- ----------------------------------------------------------------------------
INSERT INTO qrzd_stats_merchant_daily
  (stat_date, merchant_no, merchant_name, orders, gmv, updated_at)
SELECT
  DATE(t.created_at)                                             AS stat_date,
  t.merchant_no,
  COALESCE(m.sub_mer_name, ll.merchant_name, t.merchant_no)      AS merchant_name,
  COUNT(*)                                                       AS orders,
  COALESCE(SUM(t.receipt), 0)                                    AS gmv,
  NOW()
FROM qrzd_trade t
LEFT JOIN (
  SELECT sub_mer_id, MAX(sub_mer_name) AS sub_mer_name
  FROM qrzd_merchant_info
  WHERE status = 0
  GROUP BY sub_mer_id
) m ON m.sub_mer_id = t.merchant_no
LEFT JOIN (
  SELECT merchant_no, MAX(merchant_name) AS merchant_name
  FROM qrzd_with_draw_llpay
  WHERE status = 0
  GROUP BY merchant_no
) ll ON ll.merchant_no = t.merchant_no
WHERE t.status = 0
  AND t.trade_status IN (2, 3, 4, 5, 9, 14)
  AND t.merchant_no IS NOT NULL
  AND t.merchant_no <> ''
GROUP BY DATE(t.created_at), t.merchant_no, COALESCE(m.sub_mer_name, ll.merchant_name, t.merchant_no)
ON DUPLICATE KEY UPDATE
  merchant_name = VALUES(merchant_name),
  orders        = VALUES(orders),
  gmv           = VALUES(gmv),
  updated_at    = VALUES(updated_at);

-- ----------------------------------------------------------------------------
-- 4) 套餐日宽表
-- ----------------------------------------------------------------------------
INSERT INTO qrzd_stats_pack_daily
  (stat_date, item_pack_id, title, orders, gmv, updated_at)
SELECT
  DATE(t.created_at)      AS stat_date,
  t.item_pack_id,
  p.title,
  COUNT(*)                AS orders,
  COALESCE(SUM(t.receipt), 0) AS gmv,
  NOW()
FROM qrzd_trade t
LEFT JOIN qrzd_item_pack p ON p.id = t.item_pack_id
WHERE t.status = 0
  AND t.trade_status IN (2, 3, 4, 5, 9, 14)
  AND t.item_pack_id IS NOT NULL
  AND t.item_pack_id > 0
GROUP BY DATE(t.created_at), t.item_pack_id, p.title
ON DUPLICATE KEY UPDATE
  title      = VALUES(title),
  orders     = VALUES(orders),
  gmv        = VALUES(gmv),
  updated_at = VALUES(updated_at);

-- ----------------------------------------------------------------------------
-- 5) 区域日宽表（省 × 市）
-- ----------------------------------------------------------------------------
INSERT INTO qrzd_stats_region_daily
  (stat_date, province_id, city_id, province_name, city_name, orders, gmv, updated_at)
SELECT
  DATE(t.created_at)          AS stat_date,
  IFNULL(t.province_id, 0)    AS province_id,
  IFNULL(t.city_id, 0)        AS city_id,
  p.name                      AS province_name,
  c.name                      AS city_name,
  COUNT(*)                    AS orders,
  COALESCE(SUM(t.receipt), 0) AS gmv,
  NOW()
FROM qrzd_trade t
LEFT JOIN qrzd_province p ON p.id = t.province_id
LEFT JOIN qrzd_city c     ON c.id = t.city_id
WHERE t.status = 0
  AND t.trade_status IN (2, 3, 4, 5, 9, 14)
  AND t.province_id IS NOT NULL
GROUP BY DATE(t.created_at), IFNULL(t.province_id, 0), IFNULL(t.city_id, 0), p.name, c.name
ON DUPLICATE KEY UPDATE
  province_name = VALUES(province_name),
  city_name     = VALUES(city_name),
  orders        = VALUES(orders),
  gmv           = VALUES(gmv),
  updated_at    = VALUES(updated_at);

-- ----------------------------------------------------------------------------
-- 6) 小时宽表（全历史）
-- ----------------------------------------------------------------------------
INSERT INTO qrzd_stats_hourly
  (stat_hour, orders, users, updated_at)
SELECT
  DATE_FORMAT(created_at, '%Y-%m-%d %H:00:00') AS stat_hour,
  COUNT(*)                                     AS orders,
  COUNT(DISTINCT uid)                          AS users,
  NOW()
FROM qrzd_trade
WHERE status = 0
  AND trade_status IN (2, 3, 4, 5, 9, 14)
GROUP BY DATE_FORMAT(created_at, '%Y-%m-%d %H:00:00')
ON DUPLICATE KEY UPDATE
  orders     = VALUES(orders),
  users      = VALUES(users),
  updated_at = VALUES(updated_at);

-- ----------------------------------------------------------------------------
-- 7) 用户首单表（新客/老客判定）
-- ----------------------------------------------------------------------------
INSERT INTO qrzd_stats_user_first_order
  (uid, first_order_at, updated_at)
SELECT
  uid,
  MIN(created_at) AS first_order_at,
  NOW()
FROM qrzd_trade
WHERE status = 0
  AND trade_status IN (2, 3, 4, 5, 9, 14)
  AND uid IS NOT NULL
GROUP BY uid
ON DUPLICATE KEY UPDATE
  first_order_at = LEAST(qrzd_stats_user_first_order.first_order_at, VALUES(first_order_at)),
  updated_at     = VALUES(updated_at);
