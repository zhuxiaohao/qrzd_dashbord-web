-- ============================================================================
-- 19_own_magazine_daily.sql —— 公司自研杂志日宽表（建表 + 一次性历史回填）
-- 库: qrzd
-- 执行: 首次部署手动执行一次；之后由 20_refresh_own_magazine_daily.sql 每日刷新
-- 说明:
--   数据源必须是订单明细 qrzd_trade_detail（每行=订单内一个商品），
--   不可用 qrzd_item_pack_detail 按套餐展开，否则一个套餐含几十个商品会把订单和 GMV 重复放大。
--   口径: status=0 AND trade_status IN (2,3,4,5,9,14)；仅回填截至昨日，当日由接口实时查询。
-- 兼容: MySQL 5.6.16
-- ============================================================================

CREATE TABLE IF NOT EXISTS `qrzd_stats_own_magazine_daily` (
  `stat_date`  DATE           NOT NULL COMMENT '统计日期',
  `name`       VARCHAR(180)   NOT NULL COMMENT '订单明细中的商品名称（MySQL 5.6 索引长度限制）',
  `orders`     INT            NOT NULL DEFAULT 0 COMMENT '含该商品的明细行数',
  `quantity`   INT            NOT NULL DEFAULT 0 COMMENT '销售册数',
  `gmv`        DECIMAL(16,2)  NOT NULL DEFAULT 0.00 COMMENT '销售额 SUM(fee*quantity)',
  `updated_at` DATETIME       NOT NULL COMMENT '刷新时间',
  PRIMARY KEY (`stat_date`, `name`),
  KEY `idx_own_mag_name` (`name`, `stat_date`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='运营统计-自研杂志日宽表（订单明细口径）';

DELETE FROM qrzd_stats_own_magazine_daily;

INSERT INTO qrzd_stats_own_magazine_daily
  (stat_date, name, orders, quantity, gmv, updated_at)
SELECT
  DATE(d.created_at) AS stat_date,
  LEFT(d.name, 180) AS name,
  COUNT(*) AS orders,
  SUM(d.quantity) AS quantity,
  SUM(d.fee * d.quantity) AS gmv,
  NOW()
FROM qrzd_trade_detail d
WHERE d.status = 0
  AND d.trade_status IN (2, 3, 4, 5, 9, 14)
  AND d.created_at < CURDATE()
  AND (
    d.name LIKE '%漫画国学%' OR d.name LIKE '%漫话国学%'
    OR d.name LIKE '%喜欢写作文%'
    OR d.name LIKE '%幽默大师%'
    OR d.name LIKE '%看图说画%' OR d.name LIKE '%看图说话%'
    OR d.name LIKE '%奶龙来了%'
    OR d.name LIKE '%兴趣英语%'
  )
GROUP BY DATE(d.created_at), LEFT(d.name, 180);
