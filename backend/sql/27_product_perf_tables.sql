-- ============================================================================
-- 27_product_perf_tables.sql —— 商品分析性能优化：索引 + 日宽表 + 周期快照表
-- 库: qrzd
-- 兼容: MySQL 5.6.16 (InnoDB / utf8mb4 / 索引前缀 <= 767B / 不使用 JSON 类型)
-- 说明:
--   1. 执行前先 `SHOW INDEX FROM qrzd_trade_refund_detail;` 确认无 idx_trd_status_tdid；
--   2. 历史回填仅覆盖 < CURDATE() 的完整自然日，当日数据由后端实时查询合并；
--   3. 退款口径与 stats_service._item_refund_raw 保持一致：
--      SUM(COALESCE(d.fee, 0) * COALESCE(rd.trade_detail_refund_quantity, 0))，
--      并限定 d.trade_status IN (2, 3, 4, 5, 9, 14)；
--   4. 年级 GMV 口径与 stats_service.get_product_analytics 保持一致：SUM(t.receipt)；
--   5. 执行完成后请运行 `python3 backend/scheduler.py --once product_snap` 生成初始快照。
-- ============================================================================

-- 1) 退款明细表联合索引：加速按 status + tradedetailid 回表关联 qrzd_trade_detail
ALTER TABLE qrzd_trade_refund_detail
  ADD INDEX idx_trd_status_tdid (status, tradedetailid);

-- 2) 退款商品日宽表（加速 refund_top 与抽屉退款排行）
CREATE TABLE IF NOT EXISTS qrzd_stats_item_refund_daily (
  stat_date     DATE           NOT NULL,
  name          VARCHAR(180)   NOT NULL,
  refund_orders INT            NOT NULL DEFAULT 0,
  refund_amount DECIMAL(14,2)  NOT NULL DEFAULT 0.00,
  updated_at    DATETIME       NOT NULL,
  PRIMARY KEY (stat_date, name),
  KEY idx_ird_date (stat_date)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='商品退款日宽表（按订单明细创建时间归属）';

-- 3) 年级分布日宽表（加速自定义区间 grades 统计）
CREATE TABLE IF NOT EXISTS qrzd_stats_grade_daily (
  stat_date     DATE           NOT NULL,
  grade_name    VARCHAR(128)   NOT NULL,
  orders        INT            NOT NULL DEFAULT 0,
  users         INT            NOT NULL DEFAULT 0 COMMENT '当日去重用户数',
  gmv           DECIMAL(14,2)  NOT NULL DEFAULT 0.00,
  updated_at    DATETIME       NOT NULL,
  PRIMARY KEY (stat_date, grade_name),
  KEY idx_gd_date (stat_date)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='年级分布日宽表';

-- 4) 商品分析周期快照表（覆盖 7/30/90/365 天默认预设，实现冷启动单行秒开）
CREATE TABLE IF NOT EXISTS qrzd_stats_product_snapshot (
  period_days   INT            NOT NULL COMMENT '统计天数（7/30/90/365）',
  limit_n       INT            NOT NULL DEFAULT 10 COMMENT '榜单条数上限',
  start_date    DATE           NOT NULL,
  end_date      DATE           NOT NULL,
  payload       MEDIUMTEXT     NOT NULL COMMENT 'JSON 序列化的 get_product_analytics 完整返回体',
  computed_at   DATETIME       NOT NULL,
  PRIMARY KEY (period_days, limit_n)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='商品分析预设周期预计算快照';

SET @today = CURDATE();

-- 5) 全量回填 qrzd_stats_item_refund_daily（历史完整日 < CURDATE()）
DELETE FROM qrzd_stats_item_refund_daily WHERE stat_date < @today;

INSERT INTO qrzd_stats_item_refund_daily
  (stat_date, name, refund_orders, refund_amount, updated_at)
SELECT
  DATE(d.created_at) AS stat_date,
  LEFT(d.name, 180) AS name,
  COUNT(DISTINCT d.id) AS refund_orders,
  COALESCE(SUM(COALESCE(d.fee, 0) * COALESCE(rd.trade_detail_refund_quantity, 0)), 0) AS refund_amount,
  NOW()
FROM qrzd_trade_refund_detail rd
JOIN qrzd_trade_detail d ON d.id = rd.tradedetailid
WHERE rd.status = 0
  AND d.status = 0
  AND d.trade_status IN (2, 3, 4, 5, 9, 14)
  AND d.created_at < @today
  AND d.name IS NOT NULL
  AND d.name <> ''
GROUP BY DATE(d.created_at), LEFT(d.name, 180);

-- 6) 全量回填 qrzd_stats_grade_daily（历史完整日 < CURDATE()）
DELETE FROM qrzd_stats_grade_daily WHERE stat_date < @today;

INSERT INTO qrzd_stats_grade_daily
  (stat_date, grade_name, orders, users, gmv, updated_at)
SELECT
  DATE(t.created_at) AS stat_date,
  LEFT(t.grade_name, 128) AS grade_name,
  COUNT(*) AS orders,
  COUNT(DISTINCT t.uid) AS users,
  COALESCE(SUM(t.receipt), 0) AS gmv,
  NOW()
FROM qrzd_trade t
WHERE t.status = 0
  AND t.trade_status IN (2, 3, 4, 5, 9, 14)
  AND t.created_at < @today
  AND t.grade_name IS NOT NULL
  AND t.grade_name <> ''
GROUP BY DATE(t.created_at), LEFT(t.grade_name, 128);
