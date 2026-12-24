-- ============================================================================
-- 24_semester_retention.sql —— 学期跨期留存预聚合表（仅建表，数据由 Python 写入）
-- 库: qrzd
-- 说明:
--   1) 仅建表（IF NOT EXISTS），兼容 MySQL 5.6.16 + RDS ENFORCE_GTID_CONSISTENCY=1
--   2) 刷新逻辑位于 stats_service.write_semester_retention_snapshot()（单次扫描，无临时表）
--   3) 口径：春季 2-7 月 / 秋季 8-次年1 月；status=0 AND trade_status IN (2,3,4,5,9,14)
-- ============================================================================

CREATE TABLE IF NOT EXISTS `qrzd_stats_semester_retention` (
  `semester`       VARCHAR(16) NOT NULL COMMENT '学期，如 2026 秋季',
  `prev_semester`  VARCHAR(16) NOT NULL COMMENT '对比上学期，如 2026 春季',
  `sem_start`      DATE        NOT NULL COMMENT '学期开始日期',
  `sem_end`        DATE        NOT NULL COMMENT '学期结束日期(含)',
  `prev_users`     INT         NOT NULL DEFAULT 0 COMMENT '上学期下单去重用户数',
  `cur_users`      INT         NOT NULL DEFAULT 0 COMMENT '本学期下单去重用户数',
  `retained_users` INT         NOT NULL DEFAULT 0 COMMENT '两学期交集用户数',
  `updated_at`     DATETIME    NOT NULL COMMENT '刷新时间',
  PRIMARY KEY (`semester`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='运营统计-学期跨期留存预聚合(单次扫描物化)';
