-- ============================================================================
-- 13_platform_tables.sql —— 目标管理 / 操作审计 / 数据质量校验 三张平台表
-- 库: qrzd
-- 说明: 仅建表（IF NOT EXISTS），可重复执行；不修改任何业务表
-- 兼容: MySQL 5.6.16
-- ============================================================================

CREATE TABLE IF NOT EXISTS `qrzd_stats_target` (
  `period_month` VARCHAR(7)    NOT NULL COMMENT '目标月份 YYYY-MM',
  `metric`       VARCHAR(24)   NOT NULL COMMENT '指标: orders / gmv',
  `target_value` DECIMAL(18,2) NOT NULL DEFAULT 0 COMMENT '目标值',
  `updated_by`   VARCHAR(32)   NOT NULL DEFAULT '' COMMENT '最后修改人',
  `updated_at`   DATETIME      NOT NULL COMMENT '更新时间',
  PRIMARY KEY (`period_month`, `metric`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='运营目标-月度(订单数/销售额)';

CREATE TABLE IF NOT EXISTS `qrzd_audit_log` (
  `id`          BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  `created_at`  DATETIME     NOT NULL COMMENT '操作时间',
  `username`    VARCHAR(32)  NOT NULL DEFAULT '' COMMENT '操作账号',
  `role`        VARCHAR(16)  NOT NULL DEFAULT '' COMMENT '角色',
  `method`      VARCHAR(8)   NOT NULL DEFAULT '' COMMENT 'HTTP 方法',
  `path`        VARCHAR(255) NOT NULL DEFAULT '' COMMENT '接口路径',
  `query`       VARCHAR(500) NOT NULL DEFAULT '' COMMENT '查询串',
  `status_code` INT          NOT NULL DEFAULT 0 COMMENT '响应状态码',
  `ip`          VARCHAR(64)  NOT NULL DEFAULT '' COMMENT '来源 IP',
  PRIMARY KEY (`id`),
  KEY `idx_audit_time` (`created_at`),
  KEY `idx_audit_user` (`username`, `created_at`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='操作审计日志（导出/名单/目标/报表等敏感操作）';

CREATE TABLE IF NOT EXISTS `qrzd_stats_dq_log` (
  `check_date`  DATE           NOT NULL COMMENT '校验日期(数据日)',
  `check_name`  VARCHAR(64)    NOT NULL COMMENT '校验项',
  `wide_value`  DECIMAL(18,2)  NOT NULL DEFAULT 0 COMMENT '宽表值',
  `live_value`  DECIMAL(18,2)  NOT NULL DEFAULT 0 COMMENT '明细实时值',
  `diff_value`  DECIMAL(18,2)  NOT NULL DEFAULT 0 COMMENT '差值(宽表-明细)',
  `ok`          TINYINT(1)     NOT NULL DEFAULT 1 COMMENT '是否通过',
  `checked_at`  DATETIME       NOT NULL COMMENT '校验时间',
  PRIMARY KEY (`check_date`, `check_name`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='运营统计-数据质量校验日志';

CREATE TABLE IF NOT EXISTS `qrzd_stats_job_state` (
  `job_name`    VARCHAR(32)   NOT NULL COMMENT '任务名: last_daily / last_today / last_report',
  `ok`          TINYINT(1)    NOT NULL DEFAULT 1 COMMENT '是否成功',
  `run_time`    VARCHAR(32)   NOT NULL DEFAULT '' COMMENT '最近执行时间',
  `duration`    INT           NOT NULL DEFAULT 0 COMMENT '耗时(秒)',
  `statements`  INT           NOT NULL DEFAULT 0 COMMENT '执行 SQL 语句数',
  `detail`      VARCHAR(500)  NOT NULL DEFAULT '' COMMENT '成功详情',
  `error`       VARCHAR(500)  NOT NULL DEFAULT '' COMMENT '失败信息',
  `updated_at`  DATETIME      NOT NULL COMMENT '落库时间',
  PRIMARY KEY (`job_name`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='定时任务执行状态（worker 与 web 分进程共享）';
