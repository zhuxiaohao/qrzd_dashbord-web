-- ============================================================================
-- 01_indexes.sql —— 运营统计查询联合索引
-- 库: qrzd   表: qrzd_trade
-- 说明: 统计口径 status=0 AND trade_status IN (2,3,4,5,9,14) + created_at 范围
-- 注意:
--   1. 执行前先 `SHOW INDEX FROM qrzd_trade;` 确认是否已有同名索引；
--   2. 索引增加写入开销，建议业务低峰执行；
--   3. 若线上对写入敏感，可先只执行第 1、2 条（收益最大），第 3 条酌情。
-- 兼容: MySQL 5.6.16
-- ============================================================================

-- 1) 核心统计索引：覆盖 status + trade_status + created_at
--    加速 overview / trend / channels / hourly 的按时间聚合
ALTER TABLE qrzd_trade
  ADD INDEX idx_stats_status_tradestat_created (status, trade_status, created_at);

-- 2) 商户排行索引：覆盖 status + trade_status + merchant_no
--    加速按商户聚合（top-merchants / 商户日宽表回填）
ALTER TABLE qrzd_trade
  ADD INDEX idx_stats_status_tradestat_merchant (status, trade_status, merchant_no);

-- 3) 用户去重辅助索引：覆盖 uid + status + created_at
--    加速 COUNT(DISTINCT uid) / 用户指标（可选，视 EXPLAIN 结果决定）
ALTER TABLE qrzd_trade
  ADD INDEX idx_stats_uid_status_created (uid, status, created_at);
