-- 30_auth_users.sql
-- 独立账号与菜单权限表（兼容 MySQL 5.6.16：不使用 JSON 类型，索引列 <= 767B）

CREATE TABLE IF NOT EXISTS `qrzd_stats_dashboard_user` (
  `id`               BIGINT(20) UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '主键ID',
  `username`         VARCHAR(64)         NOT NULL COMMENT '登录账号（唯一，字母/数字/._-）',
  `display_name`     VARCHAR(64)         NOT NULL DEFAULT '' COMMENT '显示姓名',
  `password_salt`    VARCHAR(64)         NOT NULL COMMENT 'PBKDF2 十六进制随机盐（16B -> 32 hex）',
  `password_hash`    VARCHAR(128)        NOT NULL COMMENT 'PBKDF2-SHA256 哈希（32B -> 64 hex）',
  `is_superadmin`    TINYINT(1)          NOT NULL DEFAULT 0 COMMENT '是否超级管理员（1=拥有全部菜单与用户管理权限）',
  `status`           TINYINT(1)          NOT NULL DEFAULT 1 COMMENT '账号状态（1=启用，0=禁用）',
  `menu_permissions` TEXT                NULL COMMENT '菜单权限键 JSON 数组，如 ["dashboard","business"]',
  `remark`           VARCHAR(255)        NOT NULL DEFAULT '' COMMENT '备注/部门说明',
  `last_login_at`    DATETIME            NULL DEFAULT NULL COMMENT '最近登录时间',
  `created_by`       VARCHAR(64)         NOT NULL DEFAULT '' COMMENT '创建人账号',
  `updated_by`       VARCHAR(64)         NOT NULL DEFAULT '' COMMENT '最后修改人账号',
  `created_at`       DATETIME            NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `updated_at`       DATETIME            NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_qrzd_stats_dashboard_user_username` (`username`),
  KEY `idx_qrzd_stats_dashboard_user_status` (`status`, `is_superadmin`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='运营看板独立用户与菜单权限表';
