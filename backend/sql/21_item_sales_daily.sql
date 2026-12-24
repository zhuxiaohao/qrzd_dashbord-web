-- ============================================================================
-- 21_item_sales_daily.sql —— 商品销量日宽表（订单明细口径，建表 + 一次性历史回填）
-- 库: qrzd
-- 执行: 首次部署手动执行一次；之后由 22_refresh_item_sales_daily.sql 每日刷新
-- 说明:
--   数据源必须是订单明细 qrzd_trade_detail（每行=订单内一个商品），
--   不可用 qrzd_item_pack_detail 按套餐展开，否则一个套餐含几十个商品会把订单和 GMV 重复放大。
--   口径: status=0 AND trade_status IN (2,3,4,5,9,14)；仅回填截至昨日，当日由接口实时查询。
--   press 按商品名关联 qrzd_item（取 MAX），覆盖率 100%。
-- 兼容: MySQL 5.6.16（utf8mb4 name 用 VARCHAR(180) 避免 767 字节索引限制）
-- ============================================================================

CREATE TABLE IF NOT EXISTS `qrzd_stats_item_sales_daily` (
  `stat_date`  DATE           NOT NULL COMMENT '统计日期',
  `name`       VARCHAR(180)   NOT NULL COMMENT '订单明细中的商品名称',
  `press`      VARCHAR(180)   DEFAULT NULL COMMENT '出版社（按商品名关联，取 MAX）',
  `orders`     INT            NOT NULL DEFAULT 0 COMMENT '明细行数',
  `quantity`   INT            NOT NULL DEFAULT 0 COMMENT '销售册数',
  `gmv`        DECIMAL(16,2)  NOT NULL DEFAULT 0.00 COMMENT '销售额 SUM(fee*quantity)',
  `updated_at` DATETIME       NOT NULL COMMENT '刷新时间',
  PRIMARY KEY (`stat_date`, `name`),
  KEY `idx_item_sales_name` (`name`, `stat_date`),
  KEY `idx_item_sales_press` (`press`, `stat_date`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='运营统计-商品销量日宽表（订单明细口径）';

-- 出版社映射：按商品名聚合取 MAX(press)（P3-02：会话级 TEMPORARY TABLE）
DROP TEMPORARY TABLE IF EXISTS qrzd_tmp_item_press;
CREATE TEMPORARY TABLE qrzd_tmp_item_press (
  `name` VARCHAR(180) NOT NULL,
  `press` VARCHAR(180) DEFAULT NULL,
  PRIMARY KEY (`name`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
INSERT INTO qrzd_tmp_item_press (name, press)
SELECT LEFT(name, 180), MAX(LEFT(press, 180)) FROM qrzd_item
WHERE press IS NOT NULL AND press <> '' GROUP BY LEFT(name, 180);

DELETE FROM qrzd_stats_item_sales_daily;

INSERT INTO qrzd_stats_item_sales_daily
  (stat_date, name, press, orders, quantity, gmv, updated_at)
SELECT
  DATE(d.created_at) AS stat_date,
  LEFT(d.name, 180) AS name,
  p.press,
  COUNT(*) AS orders,
  SUM(d.quantity) AS quantity,
  SUM(d.fee * d.quantity) AS gmv,
  NOW()
FROM qrzd_trade_detail d
LEFT JOIN qrzd_tmp_item_press p ON p.name = LEFT(d.name, 180)
WHERE d.status = 0
  AND d.trade_status IN (2, 3, 4, 5, 9, 14)
  AND d.created_at < CURDATE()
GROUP BY DATE(d.created_at), LEFT(d.name, 180), p.press;

DROP TEMPORARY TABLE IF EXISTS qrzd_tmp_item_press;
