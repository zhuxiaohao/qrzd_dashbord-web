-- ============================================================================
-- 25_auth_revoked_jti.sql —— 登录 Token JTI 吊销黑名单持久化表（V2-BE-03）
-- 兼容: MySQL 5.6.16+
-- ============================================================================

CREATE TABLE IF NOT EXISTS `qrzd_revoked_jti` (
  `jti`        VARCHAR(64) NOT NULL PRIMARY KEY,
  `expires_at` BIGINT      NOT NULL,
  `revoked_at` TIMESTAMP   NOT NULL DEFAULT CURRENT_TIMESTAMP,
  KEY `idx_expires_at` (`expires_at`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='登录Token JTI吊销黑名单';
