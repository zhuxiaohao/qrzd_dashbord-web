-- ============================================================================
-- 16_preg_aggregate.sql —— 预聚合表：月度活跃用户(MAU) / 周留存 / RFM 快照
-- 库: qrzd
-- 说明:
--   1) 仅建表（IF NOT EXISTS）+ 一次性全量回填，可重复执行（幂等）
--   2) 回填过程使用临时表 qrzd_tmp_user_month / qrzd_tmp_week_uid，结束即删除
--   3) 统一口径 status=0 AND trade_status IN (2,3,4,5,9,14) AND uid IS NOT NULL
-- 兼容: MySQL 5.6.16（不使用 CTE / 窗口函数）
-- 执行: 须通过 python3 _run_sql.py --autocommit 16_preg_aggregate.sql 执行（DDL 隐式提交）
-- ============================================================================

CREATE TABLE IF NOT EXISTS `qrzd_stats_user_month` (
  `period_month` VARCHAR(7)  NOT NULL COMMENT '月份 YYYY-MM',
  `active_users` INT         NOT NULL DEFAULT 0 COMMENT '当月去重活跃用户数(MAU)',
  `updated_at`   DATETIME    NOT NULL COMMENT '刷新时间',
  PRIMARY KEY (`period_month`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='运营统计-月度活跃用户预聚合(MAU)';

CREATE TABLE IF NOT EXISTS `qrzd_stats_retention_weekly` (
  `week_start`     DATE     NOT NULL COMMENT '本周周一',
  `week_users`     INT      NOT NULL DEFAULT 0 COMMENT '本周去重活跃用户数',
  `retained_users` INT      NOT NULL DEFAULT 0 COMMENT '下一周仍活跃(留存)用户数 = |本周 ∩ 下周|',
  `updated_at`     DATETIME NOT NULL COMMENT '刷新时间',
  PRIMARY KEY (`week_start`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='运营统计-周留存物化(相邻两周交集)';

CREATE TABLE IF NOT EXISTS `qrzd_stats_rfm_snapshot` (
  `snapshot_date` DATE          NOT NULL COMMENT '快照日期(数据日)',
  `window_days`   INT           NOT NULL COMMENT 'RFM 观察窗口天数',
  `segment`       VARCHAR(32)   NOT NULL COMMENT 'RFM 分层名称',
  `users`         INT           NOT NULL DEFAULT 0 COMMENT '分层用户数',
  `gmv`           DECIMAL(18,2) NOT NULL DEFAULT 0 COMMENT '分层 GMV',
  `users_total`   INT           NOT NULL DEFAULT 0 COMMENT '窗口内总用户数(各层冗余之和)',
  `gmv_total`     DECIMAL(18,2) NOT NULL DEFAULT 0 COMMENT '窗口内总 GMV(各层冗余之和)',
  `r25`           INT           NOT NULL DEFAULT 0 COMMENT 'R 25 分位(天)',
  `r50`           INT           NOT NULL DEFAULT 0 COMMENT 'R 50 分位(天)',
  `r75`           INT           NOT NULL DEFAULT 0 COMMENT 'R 75 分位(天)',
  `f25`           INT           NOT NULL DEFAULT 0 COMMENT 'F 25 分位(次)',
  `f50`           INT           NOT NULL DEFAULT 0 COMMENT 'F 50 分位(次)',
  `f75`           INT           NOT NULL DEFAULT 0 COMMENT 'F 75 分位(次)',
  `a25`           DECIMAL(18,2) NOT NULL DEFAULT 0 COMMENT 'M 25 分位(元)',
  `a50`           DECIMAL(18,2) NOT NULL DEFAULT 0 COMMENT 'M 50 分位(元)',
  `a75`           DECIMAL(18,2) NOT NULL DEFAULT 0 COMMENT 'M 75 分位(元)',
  `updated_at`    DATETIME      NOT NULL COMMENT '写入时间',
  PRIMARY KEY (`snapshot_date`, `window_days`, `segment`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='运营统计-RFM 分层每日快照(每日 02:00 写入)';

-- ----------------------------------------------------------------------------
-- 1) MAU 全量回填（按月去重）
-- ----------------------------------------------------------------------------
DROP TABLE IF EXISTS qrzd_tmp_user_month;
CREATE TABLE IF NOT EXISTS `qrzd_tmp_user_month` (
  `period_month` VARCHAR(7) NOT NULL,
  `uid`          BIGINT     NOT NULL,
  PRIMARY KEY (`period_month`, `uid`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='临时表:月度活跃用户(回填后删除)';

DELETE FROM qrzd_tmp_user_month;

INSERT IGNORE INTO qrzd_tmp_user_month (period_month, uid)
SELECT DISTINCT DATE_FORMAT(created_at, '%Y-%m') AS period_month, uid
FROM qrzd_trade
WHERE status = 0
  AND trade_status IN (2, 3, 4, 5, 9, 14)
  AND uid IS NOT NULL;

DELETE FROM qrzd_stats_user_month;

INSERT INTO qrzd_stats_user_month (period_month, active_users, updated_at)
SELECT period_month, COUNT(*), NOW()
FROM qrzd_tmp_user_month
GROUP BY period_month;

DROP TABLE IF EXISTS qrzd_tmp_user_month;

-- ----------------------------------------------------------------------------
-- 2) 周留存物化全量回填
--    week_users   = 本周去重活跃用户数
--    retained_users = |本周活跃 ∩ 下周活跃|  (相邻两周交集)
-- ----------------------------------------------------------------------------
DROP TABLE IF EXISTS qrzd_tmp_week_uid;
CREATE TABLE IF NOT EXISTS `qrzd_tmp_week_uid` (
  `week_start` DATE   NOT NULL,
  `uid`        BIGINT NOT NULL,
  PRIMARY KEY (`week_start`, `uid`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='临时表:周活跃用户(回填后删除)';

DELETE FROM qrzd_tmp_week_uid;

INSERT IGNORE INTO qrzd_tmp_week_uid (week_start, uid)
SELECT DISTINCT DATE_SUB(DATE(created_at), INTERVAL WEEKDAY(created_at) DAY) AS week_start, uid
FROM qrzd_trade
WHERE status = 0
  AND trade_status IN (2, 3, 4, 5, 9, 14)
  AND uid IS NOT NULL;

DELETE FROM qrzd_stats_retention_weekly;

INSERT INTO qrzd_stats_retention_weekly
  (week_start, week_users, retained_users, updated_at)
SELECT
  w.week_start,
  w.week_users,
  COALESCE(r.retained, 0) AS retained_users,
  NOW()
FROM (
  SELECT week_start, COUNT(*) AS week_users
  FROM qrzd_tmp_week_uid
  GROUP BY week_start
) w
LEFT JOIN (
  SELECT a.week_start AS week_start, COUNT(*) AS retained
  FROM qrzd_tmp_week_uid a
  JOIN qrzd_tmp_week_uid b
    ON b.uid = a.uid
   AND b.week_start = DATE_ADD(a.week_start, INTERVAL 7 DAY)
  GROUP BY a.week_start
) r ON r.week_start = w.week_start;

DROP TABLE IF EXISTS qrzd_tmp_week_uid;
