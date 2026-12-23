-- ============================================================================
-- 09_pay_funnel.sql —— 支付转化漏斗表（建表 + 全量回填）
-- 库: qrzd
-- 口径（status = 0 全量订单，含未支付）:
--   下单总数   = COUNT(*)
--   已支付     = pay_status = 2
--   未支付     = pay_status = 1
--   已支付GMV  = SUM(receipt) WHERE pay_status = 2
--   平均支付耗时(分钟) = 已支付订单 下单到支付 秒数差的均值 / 60
--   channel: 0=全部渠道, 1=农行, 2=连连（同 qrzd_stats_daily）
-- 说明: 与有效交易口径(status=0 且 trade_status IN (2,3,4,5,9,14))不同，本表为下单口径
-- 兼容: MySQL 5.6.16
-- ============================================================================

CREATE TABLE IF NOT EXISTS `qrzd_stats_pay_funnel` (
  `stat_date`        DATE           NOT NULL COMMENT '统计日期',
  `channel`          TINYINT        NOT NULL DEFAULT 0 COMMENT '渠道: 0=全部,1=农行,2=连连',
  `orders_total`     INT            NOT NULL DEFAULT 0 COMMENT '下单总数',
  `orders_paid`      INT            NOT NULL DEFAULT 0 COMMENT '已支付订单数',
  `orders_unpaid`    INT            NOT NULL DEFAULT 0 COMMENT '未支付订单数',
  `gmv_paid`         DECIMAL(16,2)  NOT NULL DEFAULT 0.00 COMMENT '已支付GMV',
  `avg_pay_minutes`  DECIMAL(10,2)  DEFAULT NULL COMMENT '已支付订单平均下单-支付时长(分钟)',
  `updated_at`       DATETIME       NOT NULL COMMENT '刷新时间',
  PRIMARY KEY (`stat_date`, `channel`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='运营统计-支付转化漏斗(日期×渠道)';

DELETE FROM qrzd_stats_pay_funnel;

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
GROUP BY DATE(created_at);
