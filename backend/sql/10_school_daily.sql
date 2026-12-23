-- ============================================================================
-- 10_school_daily.sql —— 学校日宽表（建表 + 全量回填）
-- 库: qrzd
-- 口径: 与 qrzd_stats_daily 一致（status=0 AND trade_status IN (2,3,4,5,9,14)）
--       school_id 来自 qrzd_trade.school_id；名称/省市区在查询时 join qrzd_school
-- 说明: qrzd_trade.school_name 为空，不要直接取；本表只存 school_id 与聚合指标
-- 兼容: MySQL 5.6.16
-- ============================================================================

CREATE TABLE IF NOT EXISTS `qrzd_stats_school_daily` (
  `stat_date`      DATE           NOT NULL COMMENT '统计日期',
  `school_id`      INT UNSIGNED   NOT NULL COMMENT '学校ID',
  `orders`         INT            NOT NULL DEFAULT 0 COMMENT '有效订单数',
  `users`          INT            NOT NULL DEFAULT 0 COMMENT '当日去重下单账号数',
  `gmv`            DECIMAL(16,2)  NOT NULL DEFAULT 0.00 COMMENT '当日GMV',
  `refund_orders`  INT            NOT NULL DEFAULT 0 COMMENT '退款订单数',
  `refund_amount`  DECIMAL(16,2)  NOT NULL DEFAULT 0.00 COMMENT '退款金额',
  `updated_at`     DATETIME       NOT NULL COMMENT '刷新时间',
  PRIMARY KEY (`stat_date`, `school_id`),
  KEY `idx_stats_school_date` (`school_id`, `stat_date`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='运营统计-学校日宽表';

DELETE FROM qrzd_stats_school_daily;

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
  AND school_id > 0
GROUP BY DATE(created_at), school_id;
