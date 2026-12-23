-- ============================================================================
-- 06_stats_queries.sql —— 运营看板各主题查询 SQL（宽表为主）
-- 库: qrzd
-- 说明: 本文件是看板接口的参考查询，:name 为参数占位（由 Python pymysql 绑定）
--       所有查询统一口径 status=0 AND trade_status IN (2,3,4,5,9,14)
-- 兼容: MySQL 5.6.16
-- ============================================================================


-- ============================================================================
-- 一、运营概览
-- ============================================================================

-- 1.1 今日实时指标（不走宽表，直接查原表；范围限定今天，走联合索引）
SELECT
  COUNT(*)                        AS orders,
  COALESCE(SUM(receipt), 0)       AS gmv,
  COUNT(DISTINCT uid)             AS active_users
FROM qrzd_trade
WHERE status = 0
  AND trade_status IN (2, 3, 4, 5, 9, 14)
  AND created_at >= CURDATE()
  AND created_at <  DATE_ADD(CURDATE(), INTERVAL 1 DAY);

-- 1.2 本月指标（宽表累加：本月1日 ~ 昨天；今日部分用 1.1 实时补齐）
SELECT
  COALESCE(SUM(orders), 0)  AS orders,
  COALESCE(SUM(gmv), 0)     AS gmv
FROM qrzd_stats_daily
WHERE channel = 0
  AND stat_date >= DATE_FORMAT(CURDATE(), '%Y-%m-01')
  AND stat_date <  CURDATE();

-- 1.3 累计指标（宽表累加）
SELECT
  COALESCE(SUM(orders), 0)  AS total_orders,
  COALESCE(SUM(gmv), 0)     AS total_gmv
FROM qrzd_stats_daily
WHERE channel = 0;

-- 1.4 累计下单用户 / 本月活跃用户（去重，不能由宽表累加；低频实时 + 10min 缓存）
SELECT COUNT(DISTINCT uid) AS total_users
FROM qrzd_trade
WHERE status = 0 AND trade_status IN (2, 3, 4, 5, 9, 14) AND uid IS NOT NULL;

SELECT COUNT(DISTINCT uid) AS month_users
FROM qrzd_trade
WHERE status = 0 AND trade_status IN (2, 3, 4, 5, 9, 14)
  AND created_at >= DATE_FORMAT(CURDATE(), '%Y-%m-01')
  AND created_at <  DATE_ADD(CURDATE(), INTERVAL 1 DAY);

-- 1.5 退款指标（宽表累计）
SELECT COALESCE(SUM(refund_orders), 0) AS refund_orders,
       COALESCE(SUM(refund_amount), 0) AS refund_amount
FROM qrzd_stats_daily
WHERE channel = 0;


-- ============================================================================
-- 二、经营分析（趋势 / 高峰 / 学期）
-- ============================================================================

-- 2.1 订单趋势（按日，近 :days 天）
SELECT stat_date, orders, active_users, gmv
FROM qrzd_stats_daily
WHERE channel = 0
  AND stat_date >= DATE_SUB(CURDATE(), INTERVAL :days DAY)
ORDER BY stat_date;

-- 2.2 月度趋势（订单/GMV 可累加；月活跃用户不可 sum，见 2.3）
SELECT DATE_FORMAT(stat_date, '%Y-%m') AS label,
       SUM(orders)  AS orders,
       SUM(gmv)     AS gmv
FROM qrzd_stats_daily
WHERE channel = 0
GROUP BY DATE_FORMAT(stat_date, '%Y-%m')
ORDER BY label;

-- 2.3 按月的去重下单用户（必须查原表 COUNT DISTINCT，低频 + 缓存）
SELECT DATE_FORMAT(created_at, '%Y-%m') AS label,
       COUNT(DISTINCT uid)              AS users
FROM qrzd_trade
WHERE status = 0 AND trade_status IN (2, 3, 4, 5, 9, 14)
GROUP BY DATE_FORMAT(created_at, '%Y-%m')
ORDER BY label;

-- 2.4 月度热力图（年 × 月，找 5月/11月 高峰）
SELECT YEAR(stat_date)  AS y,
       MONTH(stat_date) AS m,
       SUM(orders)      AS orders,
       SUM(gmv)         AS gmv
FROM qrzd_stats_daily
WHERE channel = 0
GROUP BY YEAR(stat_date), MONTH(stat_date)
ORDER BY y, m;

-- 2.5 季度对比
SELECT YEAR(stat_date)  AS y,
       QUARTER(stat_date) AS q,
       SUM(orders)      AS orders,
       SUM(gmv)         AS gmv
FROM qrzd_stats_daily
WHERE channel = 0
GROUP BY YEAR(stat_date), QUARTER(stat_date)
ORDER BY y, q;

-- 2.6 学期销量（自然学期：春季 2-7月 / 秋季 8月-次年1月）
SELECT
  CASE
    WHEN MONTH(stat_date) BETWEEN 2 AND 7 THEN CONCAT(YEAR(stat_date), ' 春季')
    WHEN MONTH(stat_date) = 1             THEN CONCAT(YEAR(stat_date) - 1, ' 秋季')
    ELSE CONCAT(YEAR(stat_date), ' 秋季')
  END AS semester,
  SUM(orders) AS orders,
  SUM(gmv)    AS gmv
FROM qrzd_stats_daily
WHERE channel = 0
GROUP BY semester
ORDER BY semester;

-- 2.7 小时分布（今日 24 小时）
SELECT HOUR(stat_hour) AS hour,
       SUM(orders)     AS orders,
       SUM(users)      AS users
FROM qrzd_stats_hourly
WHERE stat_hour >= CURDATE()
  AND stat_hour <  DATE_ADD(CURDATE(), INTERVAL 1 DAY)
GROUP BY HOUR(stat_hour)
ORDER BY hour;


-- ============================================================================
-- 三、商品分析
-- ============================================================================

-- 3.1 套餐销量排行（宽表）
SELECT item_pack_id, title,
       SUM(orders) AS orders,
       SUM(gmv)    AS gmv
FROM qrzd_stats_pack_daily
WHERE stat_date BETWEEN :start AND :end
GROUP BY item_pack_id, title
ORDER BY orders DESC
LIMIT :limit;

-- 3.2 具体杂志销量排行（需先去重：item_pack_detail 一对多，避免笛卡尔积）
--     注意: 较重，建议限定日期范围；数据量大时后续可加商品级宽表
SELECT i.id AS item_id, i.name, i.press,
       COUNT(*)               AS orders,
       COALESCE(SUM(t.receipt), 0) AS gmv
FROM qrzd_trade t
JOIN (SELECT DISTINCT pid, item_id FROM qrzd_item_pack_detail) d
  ON d.pid = t.item_pack_id
JOIN qrzd_item i ON i.id = d.item_id
WHERE t.status = 0
  AND t.trade_status IN (2, 3, 4, 5, 9, 14)
  AND t.created_at >= :start
  AND t.created_at <  :end
GROUP BY i.id, i.name, i.press
ORDER BY orders DESC
LIMIT :limit;

-- 3.3 出版社排行
SELECT i.press,
       COUNT(*)                    AS orders,
       COALESCE(SUM(t.receipt), 0) AS gmv
FROM qrzd_trade t
JOIN (SELECT DISTINCT pid, item_id FROM qrzd_item_pack_detail) d
  ON d.pid = t.item_pack_id
JOIN qrzd_item i ON i.id = d.item_id
WHERE t.status = 0
  AND t.trade_status IN (2, 3, 4, 5, 9, 14)
  AND t.created_at >= :start
  AND t.created_at <  :end
  AND i.press IS NOT NULL AND i.press <> ''
GROUP BY i.press
ORDER BY orders DESC
LIMIT :limit;

-- 3.4 年级分布
SELECT t.grade_name,
       COUNT(*)                    AS orders,
       COUNT(DISTINCT t.uid)       AS users,
       COALESCE(SUM(t.receipt), 0) AS gmv
FROM qrzd_trade t
WHERE t.status = 0
  AND t.trade_status IN (2, 3, 4, 5, 9, 14)
  AND t.created_at >= :start
  AND t.created_at <  :end
  AND t.grade_name IS NOT NULL AND t.grade_name <> ''
GROUP BY t.grade_name
ORDER BY orders DESC;

-- 3.5 退款商品 TOP（质量预警）
SELECT i.id AS item_id, i.name,
       COUNT(*)                         AS refund_orders,
       COALESCE(SUM(t.refund_fee), 0)   AS refund_amount
FROM qrzd_trade t
JOIN (SELECT DISTINCT pid, item_id FROM qrzd_item_pack_detail) d
  ON d.pid = t.item_pack_id
JOIN qrzd_item i ON i.id = d.item_id
WHERE t.status = 0
  AND t.trade_status IN (2, 3, 4, 5, 9, 14)
  AND t.refund_fee > 0
  AND t.created_at >= :start
  AND t.created_at <  :end
GROUP BY i.id, i.name
ORDER BY refund_amount DESC
LIMIT :limit;


-- ============================================================================
-- 四、渠道 / 区域
-- ============================================================================

-- 4.1 渠道占比（宽表 channel 1/2）
SELECT channel,
       SUM(orders) AS orders,
       SUM(gmv)    AS gmv
FROM qrzd_stats_daily
WHERE channel IN (1, 2)
  AND stat_date BETWEEN :start AND :end
GROUP BY channel;

-- 4.2 省份排行（区域分析）
SELECT province_id, province_name,
       SUM(orders) AS orders,
       SUM(gmv)    AS gmv
FROM qrzd_stats_region_daily
WHERE stat_date BETWEEN :start AND :end
GROUP BY province_id, province_name
ORDER BY gmv DESC;

-- 4.3 城市下钻（点击某省）
SELECT city_id, city_name,
       SUM(orders) AS orders,
       SUM(gmv)    AS gmv
FROM qrzd_stats_region_daily
WHERE stat_date BETWEEN :start AND :end
  AND province_id = :province_id
GROUP BY city_id, city_name
ORDER BY gmv DESC;

-- 4.4 商户交易排行（宽表）
SELECT merchant_no, merchant_name,
       SUM(orders) AS orders,
       SUM(gmv)    AS gmv
FROM qrzd_stats_merchant_daily
WHERE stat_date BETWEEN :start AND :end
GROUP BY merchant_no, merchant_name
ORDER BY gmv DESC
LIMIT :limit;
