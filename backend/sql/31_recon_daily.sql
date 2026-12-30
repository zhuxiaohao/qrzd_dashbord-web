-- ============================================================================
-- 31_recon_daily.sql —— 资金对账中心订单日宽表建表与历史全量回填
-- 库: qrzd
-- 兼容性: MySQL 5.6.16 + 阿里云 RDS GTID（无 JSON/CTE/窗口函数/TEMPORARY TABLE）
-- 说明:
--   1. 单张宽表同时支撑「组织渠道资金台账」「月度入账趋势」「学期/年度结算」「已剔除旧版农行参考卡」。
--   2. is_new_divide: 0=旧版农行(仅参考), 1=农行新版分账, 2=连连分账。
--   3. 零日期或早于 2020-01-01 的异常时间统一归入哨兵日期 1970-01-01（查询层映射为“未知时间”）。
--   4. 提款表（约 1,144 行，直查约 15ms）保持实时直查，确保打款/冻结状态 0 延迟。
--   5. 刷新策略: 每 30 分钟运行 33_refresh_recon_recent.sql；每日 02:00 运行 32_refresh_recon_full.sql。
-- ============================================================================

CREATE TABLE IF NOT EXISTS `qrzd_stats_recon_daily` (
  `stat_date`             DATE           NOT NULL COMMENT '订单日期（异常零日期记为1970-01-01）',
  `group_id`              INT            NOT NULL DEFAULT 0 COMMENT '组织ID（NULL归为0）',
  `is_new_divide`         TINYINT        NOT NULL DEFAULT 0 COMMENT '分账类型: 0=旧版农行,1=农行新版,2=连连',
  `order_count`           INT            NOT NULL DEFAULT 0 COMMENT '有效订单笔数',
  `gross_gmv`             DECIMAL(16,2)  NOT NULL DEFAULT 0.00 COMMENT '订单收款总额(GMV)',
  `refund_total`          DECIMAL(16,2)  NOT NULL DEFAULT 0.00 COMMENT '退款总额',
  `platform_fee`          DECIMAL(16,2)  NOT NULL DEFAULT 0.00 COMMENT '平台服务费(1%逐笔四舍五入)',
  `net_receivable`        DECIMAL(16,2)  NOT NULL DEFAULT 0.00 COMMENT '应结算净入账',
  `guaranteed_receivable` DECIMAL(16,2)  NOT NULL DEFAULT 0.00 COMMENT '其中已担保净入账',
  `updated_at`            DATETIME       NOT NULL COMMENT '宽表刷新时间',
  PRIMARY KEY (`stat_date`, `group_id`, `is_new_divide`),
  KEY `idx_recon_daily_div_date` (`is_new_divide`, `stat_date`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='资金对账中心-订单日宽表(日期×组织×分账类型)';

SET @recon_now = NOW();

DELETE FROM `qrzd_stats_recon_daily`;

INSERT INTO `qrzd_stats_recon_daily`
  (`stat_date`, `group_id`, `is_new_divide`, `order_count`, `gross_gmv`, `refund_total`,
   `platform_fee`, `net_receivable`, `guaranteed_receivable`, `updated_at`)
SELECT
  CASE
    WHEN t.created_at IS NULL OR t.created_at < '2020-01-01' THEN '1970-01-01'
    ELSE DATE(t.created_at)
  END AS stat_date,
  IFNULL(t.group_id, 0) AS group_id,
  IFNULL(t.is_new_divide, 0) AS is_new_divide,
  COUNT(*) AS order_count,
  SUM(IFNULL(t.receipt, 0)) AS gross_gmv,
  SUM(IFNULL(t.refund_fee, 0)) AS refund_total,
  SUM(ROUND((IFNULL(t.receipt, 0) - IFNULL(t.refund_fee, 0)) * 0.01, 2)) AS platform_fee,
  SUM((IFNULL(t.receipt, 0) - IFNULL(t.refund_fee, 0))
      - ROUND((IFNULL(t.receipt, 0) - IFNULL(t.refund_fee, 0)) * 0.01, 2)) AS net_receivable,
  SUM(CASE WHEN t.is_guarantee = 1
      THEN (IFNULL(t.receipt, 0) - IFNULL(t.refund_fee, 0))
           - ROUND((IFNULL(t.receipt, 0) - IFNULL(t.refund_fee, 0)) * 0.01, 2)
      ELSE 0 END) AS guaranteed_receivable,
  @recon_now
FROM `qrzd_trade` t
WHERE t.`status` = 0
  AND t.trade_status IN (2, 3, 4, 5, 9, 14)
  AND t.is_new_divide IN (0, 1, 2)
GROUP BY
  CASE
    WHEN t.created_at IS NULL OR t.created_at < '2020-01-01' THEN '1970-01-01'
    ELSE DATE(t.created_at)
  END,
  IFNULL(t.group_id, 0),
  IFNULL(t.is_new_divide, 0);
