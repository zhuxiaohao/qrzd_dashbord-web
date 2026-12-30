-- ============================================================================
-- 32_refresh_recon_full.sql —— 资金对账中心订单日宽表每日全量重刷
-- 库: qrzd
-- 执行: 每日 02:00（run_daily_refresh），兜底修正历史跨月/跨年退款与状态变更
-- 注意: 必须在同一事务内执行 DELETE + INSERT，禁止使用会隐式提交的 TRUNCATE
-- 兼容: MySQL 5.6.16
-- ============================================================================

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
