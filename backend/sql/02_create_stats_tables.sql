-- ============================================================================
-- 02_create_stats_tables.sql —— 运营统计宽表建表
-- 库: qrzd
-- 说明: 方案 C（混合）预聚合宽表，全部 IF NOT EXISTS，可重复执行
-- 兼容: MySQL 5.6.16（无 CTE/窗口函数）
-- ============================================================================

-- ----------------------------------------------------------------------------
-- 1) 核心日宽表：日期 × 渠道
--    channel: 0=全部渠道汇总, 1=农行, 2=连连
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS `qrzd_stats_daily` (
  `stat_date`     DATE           NOT NULL COMMENT '统计日期',
  `channel`       TINYINT        NOT NULL DEFAULT 0 COMMENT '渠道: 0=全部,1=农行,2=连连',
  `orders`        INT            NOT NULL DEFAULT 0 COMMENT '有效订单数',
  `active_users`  INT            NOT NULL DEFAULT 0 COMMENT '去重下单用户数(DAU)',
  `gmv`           DECIMAL(16,2)  NOT NULL DEFAULT 0.00 COMMENT '交易总额',
  `refund_orders` INT            NOT NULL DEFAULT 0 COMMENT '退款订单数',
  `refund_amount` DECIMAL(16,2)  NOT NULL DEFAULT 0.00 COMMENT '退款金额',
  `updated_at`    DATETIME       NOT NULL COMMENT '刷新时间',
  PRIMARY KEY (`stat_date`, `channel`),
  KEY `idx_stats_daily_updated` (`updated_at`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='运营统计-日宽表(日期×渠道)';

-- ----------------------------------------------------------------------------
-- 2) 商户日宽表：日期 × 商户
--    注意: merchant_no 源表为 varchar(255)，这里用 varchar(64) 以适配 5.6 索引长度
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS `qrzd_stats_merchant_daily` (
  `stat_date`     DATE          NOT NULL COMMENT '统计日期',
  `merchant_no`   VARCHAR(64)   NOT NULL COMMENT '商户号',
  `merchant_name` VARCHAR(255)  DEFAULT NULL COMMENT '商户名称（冗余）',
  `orders`        INT           NOT NULL DEFAULT 0 COMMENT '当日订单数',
  `gmv`           DECIMAL(16,2) NOT NULL DEFAULT 0.00 COMMENT '当日GMV',
  `updated_at`    DATETIME      NOT NULL COMMENT '刷新时间',
  PRIMARY KEY (`stat_date`, `merchant_no`),
  KEY `idx_stats_merchant_orders` (`merchant_no`, `stat_date`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='运营统计-商户日宽表';

-- ----------------------------------------------------------------------------
-- 3) 小时宽表：整点小时
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS `qrzd_stats_hourly` (
  `stat_hour`  DATETIME     NOT NULL COMMENT '整点小时(YYYY-MM-DD HH:00:00)',
  `orders`     INT          NOT NULL DEFAULT 0 COMMENT '该小时订单数',
  `users`      INT          NOT NULL DEFAULT 0 COMMENT '该小时去重下单用户数',
  `updated_at` DATETIME     NOT NULL COMMENT '刷新时间',
  PRIMARY KEY (`stat_hour`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='运营统计-小时宽表';

-- ----------------------------------------------------------------------------
-- 4) 套餐日宽表：日期 × 订阅套餐（商品分析）
--    source: qrzd_trade.item_pack_id -> qrzd_item_pack.title
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS `qrzd_stats_pack_daily` (
  `stat_date`    DATE           NOT NULL COMMENT '统计日期',
  `item_pack_id` BIGINT UNSIGNED NOT NULL COMMENT '套餐ID',
  `title`        VARCHAR(255)   DEFAULT NULL COMMENT '套餐名称（冗余）',
  `orders`       INT            NOT NULL DEFAULT 0 COMMENT '当日订单数',
  `gmv`          DECIMAL(16,2)  NOT NULL DEFAULT 0.00 COMMENT '当日GMV',
  `updated_at`   DATETIME       NOT NULL COMMENT '刷新时间',
  PRIMARY KEY (`stat_date`, `item_pack_id`),
  KEY `idx_stats_pack_item` (`item_pack_id`, `stat_date`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='运营统计-套餐日宽表';

-- ----------------------------------------------------------------------------
-- 5) 区域日宽表：日期 × 省份 × 城市（区域分析/地图热力）
--    province_id/city_id 源表为 int unsigned，缺失时以 0 占位
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS `qrzd_stats_region_daily` (
  `stat_date`     DATE          NOT NULL COMMENT '统计日期',
  `province_id`   INT UNSIGNED  NOT NULL DEFAULT 0 COMMENT '省份ID',
  `city_id`       INT UNSIGNED  NOT NULL DEFAULT 0 COMMENT '城市ID',
  `province_name` VARCHAR(64)   DEFAULT NULL COMMENT '省份名称（冗余，地图匹配用）',
  `city_name`     VARCHAR(64)   DEFAULT NULL COMMENT '城市名称（冗余）',
  `orders`        INT           NOT NULL DEFAULT 0 COMMENT '当日订单数',
  `gmv`           DECIMAL(16,2) NOT NULL DEFAULT 0.00 COMMENT '当日GMV',
  `updated_at`    DATETIME      NOT NULL COMMENT '刷新时间',
  PRIMARY KEY (`stat_date`, `province_id`, `city_id`),
  KEY `idx_stats_region_province` (`province_id`, `stat_date`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='运营统计-区域日宽表';

-- ----------------------------------------------------------------------------
-- 6) 用户首单表：支撑 新客/老客、复购 判定（B2 口径：按 uid 首次下单时间）
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS `qrzd_stats_user_first_order` (
  `uid`            INT UNSIGNED NOT NULL COMMENT '用户ID',
  `first_order_at` DATETIME     NOT NULL COMMENT '首次有效下单时间',
  `updated_at`     DATETIME     NOT NULL COMMENT '刷新时间',
  PRIMARY KEY (`uid`),
  KEY `idx_first_order_at` (`first_order_at`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='用户首次有效下单时间';
