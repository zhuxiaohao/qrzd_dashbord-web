-- ============================================================================
-- 26_followup_records.sql —— 运营异常名单跟进状态与流转留痕表
-- 库: qrzd
-- 兼容: MySQL 5.6.16 (UTF8MB4 索引列 <= 191)
-- ============================================================================

CREATE TABLE IF NOT EXISTS `qrzd_ops_followup` (
  `id`           BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  `entity_type`  VARCHAR(32)  NOT NULL COMMENT 'silent_merchant / unrenewed_user / unpaid_order / school',
  `entity_key`   VARCHAR(128) NOT NULL COMMENT '业务主键(商户号/订单号/学校ID/批次+脱敏标识)',
  `entity_name`  VARCHAR(191) NOT NULL DEFAULT '' COMMENT '展示名称快照',
  `status`       VARCHAR(24)  NOT NULL DEFAULT 'pending' COMMENT 'pending / following / recovered / churned',
  `assignee`     VARCHAR(64)  NOT NULL DEFAULT '' COMMENT '跟进负责人',
  `note`         VARCHAR(500) NOT NULL DEFAULT '' COMMENT '最新跟进备注',
  `updated_by`   VARCHAR(32)  NOT NULL DEFAULT '' COMMENT '最后操作账号',
  `updated_at`   DATETIME     NOT NULL COMMENT '最后更新时间',
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_followup_entity` (`entity_type`, `entity_key`),
  KEY `idx_followup_status` (`entity_type`, `status`, `updated_at`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='运营异常对象当前跟进状态';

CREATE TABLE IF NOT EXISTS `qrzd_ops_followup_log` (
  `id`           BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  `entity_type`  VARCHAR(32)  NOT NULL,
  `entity_key`   VARCHAR(128) NOT NULL,
  `from_status`  VARCHAR(24)  NOT NULL DEFAULT '',
  `to_status`    VARCHAR(24)  NOT NULL DEFAULT '',
  `assignee`     VARCHAR(64)  NOT NULL DEFAULT '',
  `note`         VARCHAR(500) NOT NULL DEFAULT '',
  `operator`     VARCHAR(32)  NOT NULL DEFAULT '',
  `created_at`   DATETIME     NOT NULL,
  PRIMARY KEY (`id`),
  KEY `idx_followup_log_entity` (`entity_type`, `entity_key`, `created_at`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='运营跟进操作流水日志';
