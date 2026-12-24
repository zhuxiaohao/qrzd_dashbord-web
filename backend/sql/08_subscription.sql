-- ============================================================================
-- 08_subscription.sql —— 订阅到期续订表（建表 + 全量回填）
-- 库: qrzd
-- 口径（账号 uid 维度）:
--   到期批次 = 有效订单中存在 provide_end_time 的账号(uid)，按 到期月(YYYY-MM) 归批；
--              同一账号同一到期月取最晚一笔（到期日/下单时间/学校/年级均取该批最大值）
--   续订     = 该账号在本批订单最后下单时间之后、且不晚于 到期日 + 90 天 内，还有其它有效订单
--   有效交易 = status = 0 AND trade_status IN (2,3,4,5,9,14)
-- 说明: child_id 在 2025 年后基本每单唯一，不可作为学生复购/续订标识，故采用 uid 口径
-- 兼容: MySQL 5.6.16（无 CTE/窗口函数）
-- ============================================================================

CREATE TABLE IF NOT EXISTS `qrzd_stats_subscription` (
  `expire_month`    VARCHAR(7)    NOT NULL COMMENT '到期月 YYYY-MM',
  `school_id`       INT UNSIGNED  NOT NULL DEFAULT 0 COMMENT '学校ID（账号该批订单所在学校）',
  `grade_name`      VARCHAR(32)   NOT NULL DEFAULT '' COMMENT '年级（账号该批订单年级）',
  `expired_users`   INT           NOT NULL DEFAULT 0 COMMENT '到期账号数',
  `renewed_users`   INT           NOT NULL DEFAULT 0 COMMENT '续订账号数（到期后90天内再下单）',
  `updated_at`      DATETIME      NOT NULL COMMENT '刷新时间',
  PRIMARY KEY (`expire_month`, `school_id`, `grade_name`),
  KEY `idx_stats_sub_school` (`school_id`, `expire_month`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='运营统计-订阅到期续订(到期月×学校×年级,账号口径)';

DELETE FROM qrzd_stats_subscription;

SET SESSION group_concat_max_len = 65536;

INSERT INTO qrzd_stats_subscription
  (expire_month, school_id, grade_name, expired_users, renewed_users, updated_at)
SELECT
  e.expire_month,
  e.school_id,
  e.grade_name,
  COUNT(DISTINCT e.uid)   AS expired_users,
  COUNT(DISTINCT r.uid)   AS renewed_users,
  NOW()
FROM (
  SELECT
    uid,
    DATE_FORMAT(provide_end_time, '%Y-%m') AS expire_month,
    MAX(provide_end_time)                  AS expire_end,
    MAX(created_at)                        AS last_created,
    CAST(
      SUBSTRING_INDEX(
        GROUP_CONCAT(school_id ORDER BY created_at DESC, id DESC SEPARATOR ','),
        ',', 1
      ) AS UNSIGNED
    )                                      AS school_id,
    COALESCE(
      SUBSTRING_INDEX(
        GROUP_CONCAT(COALESCE(grade_name, '') ORDER BY created_at DESC, id DESC SEPARATOR '\x1f'),
        '\x1f', 1
      ),
      ''
    )                                      AS grade_name
  FROM qrzd_trade
  WHERE status = 0
    AND trade_status IN (2, 3, 4, 5, 9, 14)
    AND provide_end_time IS NOT NULL
    AND uid IS NOT NULL
  GROUP BY uid, DATE_FORMAT(provide_end_time, '%Y-%m')
) e
LEFT JOIN qrzd_trade r
  ON r.uid = e.uid
 AND r.status = 0
 AND r.trade_status IN (2, 3, 4, 5, 9, 14)
 AND r.created_at > e.last_created
 AND r.created_at <= DATE_ADD(e.expire_end, INTERVAL 90 DAY)
GROUP BY e.expire_month, e.school_id, e.grade_name;
