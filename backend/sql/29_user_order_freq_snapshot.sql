-- 用户分析：用户下单次数分布快照（毫秒级秒开；严格兼容 MySQL 5.6.16）
CREATE TABLE IF NOT EXISTS `qrzd_stats_user_freq_snapshot` (
  `scope_key`   VARCHAR(48)    NOT NULL COMMENT '范围键：all 或 p:YYYY-MM-DD:YYYY-MM-DD',
  `sort_order`  INT            NOT NULL COMMENT '档位排序 1-7',
  `bucket`      VARCHAR(24)    NOT NULL COMMENT '下单次数档位：1次/2次/3次/4次/5次/6-10次/10次以上',
  `users`       INT            NOT NULL DEFAULT 0 COMMENT '去重下单用户数',
  `orders`      INT            NOT NULL DEFAULT 0 COMMENT '订单数合计',
  `gmv`         DECIMAL(16, 2) NOT NULL DEFAULT 0.00 COMMENT '实收金额合计(receipt)',
  `total_users` INT            NOT NULL DEFAULT 0 COMMENT '全历史累计总用户数（首单表计数）',
  `updated_at`  DATETIME       NOT NULL COMMENT '快照写入时间',
  PRIMARY KEY (`scope_key`, `sort_order`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='运营统计-用户下单次数分布快照';
