# -*- coding: utf-8 -*-
"""
运营数据统计服务（方案 C：混合）

- 历史数据查统计宽表（qrzd_stats_daily / merchant_daily / hourly / pack_daily / region_daily）
- 今日数据实时查询 qrzd_trade（走联合索引，限定当天范围）
- 进程内 TTL 缓存（今日 30s / 历史 5~10min / MAU、用户去重 10min）
- 统一口径：status = 0 AND trade_status IN (2,3,4,5,9,14)
"""
import copy
import json
import math
import os
import re
import threading
import time
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta, datetime
from decimal import Decimal

import core_service

DB_CONFIG = core_service.DB_CONFIG

# 有效交易状态（与 core_service / sql 保持一致）
STATUS_SQL = "(2,3,4,5,9,14)"

# 缓存 TTL（秒）与容量上限
TTL_TODAY = 30       # 今日实时指标
TTL_HISTORY = 600    # 历史宽表
TTL_HEAVY = 600      # 需要去重的重查询（用户/留存等）
TTL_SCREEN = 60      # 大屏
CACHE_MAX_SIZE = 256

_cache_lock = threading.Lock()
_cache_store = OrderedDict()
_inflight_locks = {}
_job_probe_ts = 0.0
_job_probe_ver = None
_JOB_PROBE_INTERVAL = 30.0


def _maybe_invalidate_for_worker():
    """P1-05：每 30 秒探针检查 qrzd_stats_job_state.MAX(updated_at)，worker 刷新后自动清空 web 缓存。"""
    global _job_probe_ts, _job_probe_ver
    now = time.time()
    if now - _job_probe_ts < _JOB_PROBE_INTERVAL:
        return
    with _cache_lock:
        if now - _job_probe_ts < _JOB_PROBE_INTERVAL:
            return
        _job_probe_ts = now
    try:
        conn = _conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT MAX(updated_at) AS ver FROM qrzd_stats_job_state")
                row = cur.fetchone()
                ver = str(row.get("ver") or "") if row else ""
        finally:
            conn.close()
        if _job_probe_ver is not None and ver and ver != _job_probe_ver:
            clear_cache()
        if ver:
            _job_probe_ver = ver
    except Exception:
        pass


def clear_cache():
    """清空进程内缓存（定时刷新完成后调用）。"""
    with _cache_lock:
        _cache_store.clear()


def _cache(key, ttl, fn):
    """Single-Flight + 有界 LRU + TTL 缓存（DATA-09：引用计数释放 _inflight_locks 防泄漏）。

    ttl 可为数字或 callable(value)->数字（用于按结果动态决定缓存时长，例如降级快照短缓存）。
    """
    if os.environ.get("QRZD_RUN_SCHEDULER", "1").strip().lower() in ("0", "false", "no", "off"):
        _maybe_invalidate_for_worker()
    day_key = f"{date.today().isoformat()}:{key}"
    now = time.time()
    with _cache_lock:
        item = _cache_store.get(day_key)
        if item is not None and item[0] > now:
            _cache_store.move_to_end(day_key)
            return copy.deepcopy(item[1])
        entry = _inflight_locks.get(day_key)
        if entry is None:
            entry = [threading.Lock(), 0]
            _inflight_locks[day_key] = entry
        entry[1] += 1
        key_lock = entry[0]

    try:
        with key_lock:
            now = time.time()
            with _cache_lock:
                item = _cache_store.get(day_key)
                if item is not None and item[0] > now:
                    _cache_store.move_to_end(day_key)
                    return copy.deepcopy(item[1])
            val = fn()
            effective_ttl = ttl(val) if callable(ttl) else ttl
            with _cache_lock:
                _cache_store[day_key] = (time.time() + effective_ttl, copy.deepcopy(val))
                _cache_store.move_to_end(day_key)
                while len(_cache_store) > CACHE_MAX_SIZE:
                    _cache_store.popitem(last=False)
            return copy.deepcopy(val)
    finally:
        with _cache_lock:
            cur_entry = _inflight_locks.get(day_key)
            if cur_entry is entry:
                cur_entry[1] -= 1
                if cur_entry[1] <= 0:
                    _inflight_locks.pop(day_key, None)


def _conn():
    return core_service.get_db_connection(DB_CONFIG)


def _query(sql, args=None):
    conn = _conn()
    try:
        cur = conn.cursor()
        if args is None:
            cur.execute(sql)
        else:
            cur.execute(sql, args)
        return cur.fetchall()
    finally:
        conn.close()


def _one(sql, args=None):
    rows = _query(sql, args)
    return rows[0] if rows else {}


def _num(v, default=0):
    if v is None:
        return default
    if isinstance(v, Decimal):
        if v == v.to_integral_value():
            return int(v)
        return float(v)
    return v


# ==============================================================================
# 预聚合表（P2/P3/P4）：读优先，表缺失/为空/过期时自动回退实时查询
#   qrzd_user_month        月度活跃用户(MAU)      ← 16_preg_aggregate.sql / 17,18 刷新
#   qrzd_stats_retention_weekly 周留存物化         ← 16 / 17 刷新
#   qrzd_stats_rfm_snapshot RFM 每日快照           ← 每日 02:00 scheduler 写入
# ==============================================================================
PREG_USER_MONTH = "qrzd_stats_user_month"
PREG_RETENTION = "qrzd_stats_retention_weekly"
PREG_RFM = "qrzd_stats_rfm_snapshot"
RFM_DEFAULT_DAYS = 365
RFM_SNAPSHOT_MAX_AGE_DAYS = 7


def _active_users_by_month():
    """月度活跃用户映射 {YYYY-MM: users}：历史月读预聚合表，当月实时（约 0.1s，保证当日准确）。

    预聚合表缺失/为空时回退全量实时统计（原实现）。
    """
    def compute():
        cur_month = date.today().strftime("%Y-%m")
        try:
            rows = _query(f"SELECT period_month, active_users FROM {PREG_USER_MONTH}")
        except Exception:
            rows = []
        months = {r["period_month"]: _num(r["active_users"]) for r in rows}
        if not months:
            try:
                rows = _query(f"""
                    SELECT DATE_FORMAT(created_at, '%Y-%m') AS label, COUNT(DISTINCT uid) AS users
                    FROM qrzd_trade
                    WHERE status = 0 AND trade_status IN {STATUS_SQL}
                    GROUP BY DATE_FORMAT(created_at, '%Y-%m')
                    ORDER BY label
                """)
                months = {r["label"]: _num(r["users"]) for r in rows}
            except Exception:
                months = {}
        months[cur_month] = _month_users_live()
        return months

    return _cache("mau_map", lambda v: TTL_HEAVY if v else 0, compute)


def _month_users_live():
    """本月至今去重活跃用户（走联合索引，单条 ~0.1s）。"""
    return _cache("month_users", TTL_HEAVY, lambda: _num(_one(f"""
        SELECT COUNT(DISTINCT uid) AS c
        FROM qrzd_trade
        WHERE status = 0 AND trade_status IN {STATUS_SQL}
          AND created_at >= DATE_FORMAT(CURDATE(), '%Y-%m-01')
          AND created_at <  DATE_ADD(CURDATE(), INTERVAL 1 DAY)
    """).get("c")))


# ==============================================================================
# 今日实时（不走宽表）
# ==============================================================================
def _today_raw():
    return _cache("today_raw", TTL_TODAY, _today_raw_uncached)


def _today_raw_uncached():
    r = _one(f"""
        SELECT
            COUNT(*)                                                    AS orders,
            COALESCE(SUM(receipt), 0)                                   AS gmv,
            COUNT(DISTINCT uid)                                         AS active_users,
            COALESCE(SUM(CASE WHEN refund_fee > 0 THEN 1 ELSE 0 END), 0) AS refund_orders,
            COALESCE(SUM(refund_fee), 0)                                AS refund_amount
        FROM qrzd_trade
        WHERE status = 0
          AND trade_status IN {STATUS_SQL}
          AND created_at >= CURDATE()
          AND created_at <  DATE_ADD(CURDATE(), INTERVAL 1 DAY)
    """)
    return {
        "orders": _num(r.get("orders")),
        "gmv": _num(r.get("gmv")),
        "active_users": _num(r.get("active_users")),
        "refund_orders": _num(r.get("refund_orders")),
        "refund_amount": _num(r.get("refund_amount")),
    }


# ==============================================================================
# 一、运营概览
# ==============================================================================
def get_overview():
    """核心运营指标：今日 / 本月 / 累计 + 活跃用户 + 商户数 + 退款"""
    today = _today_raw()

    def hist():
        daily = _one("""
            SELECT COALESCE(SUM(orders), 0)        AS orders,
                   COALESCE(SUM(gmv), 0)           AS gmv,
                   COALESCE(SUM(refund_orders), 0) AS refund_orders,
                   COALESCE(SUM(refund_amount), 0) AS refund_amount
            FROM qrzd_stats_daily
            WHERE channel = 0 AND stat_date < CURDATE()
        """)
        month = _one("""
            SELECT COALESCE(SUM(orders), 0) AS orders,
                   COALESCE(SUM(gmv), 0)    AS gmv
            FROM qrzd_stats_daily
            WHERE channel = 0
              AND stat_date >= DATE_FORMAT(CURDATE(), '%Y-%m-01')
              AND stat_date <  CURDATE()
        """)
        users = _one("SELECT COUNT(*) AS c FROM qrzd_stats_user_first_order")
        # 商户数按渠道分别统计（同一商户名称可能在农行、连连各有一条，不能按名称去重）
        abc_cnt = _one(
            "SELECT COUNT(DISTINCT sub_mer_id) AS c FROM qrzd_merchant_info "
            "WHERE status = 0 AND is_passed = 1 AND sub_mer_id IS NOT NULL AND sub_mer_id != ''"
        )
        ll_cnt = _one(
            "SELECT COUNT(DISTINCT merchant_no) AS c FROM qrzd_with_draw_llpay "
            "WHERE status = 0 AND draw_status = 3 AND merchant_no IS NOT NULL AND merchant_no != ''"
        )
        abc_n = _num(abc_cnt.get("c"))
        ll_n = _num(ll_cnt.get("c"))
        return {
            "orders": _num(daily.get("orders")),
            "gmv": _num(daily.get("gmv")),
            "refund_orders": _num(daily.get("refund_orders")),
            "refund_amount": _num(daily.get("refund_amount")),
            "month_orders": _num(month.get("orders")),
            "month_gmv": _num(month.get("gmv")),
            "users": _num(users.get("c")),
            "merchants": abc_n + ll_n,
            "merchants_abc": abc_n,
            "merchants_llpay": ll_n,
        }

    h = _cache("overview_hist", TTL_HISTORY, hist)
    month_users = _month_users_live()

    return {
        "today": {
            "orders": today["orders"],
            "gmv": today["gmv"],
            "active_users": today["active_users"],
        },
        "month": {
            "orders": h["month_orders"] + today["orders"],
            "gmv": round(h["month_gmv"] + today["gmv"], 2),
            "active_users": month_users,
        },
        "total": {
            "orders": h["orders"] + today["orders"],
            "gmv": round(h["gmv"] + today["gmv"], 2),
            "users": h["users"],
            "merchants": h["merchants"],
            "merchants_abc": h.get("merchants_abc", 0),
            "merchants_llpay": h.get("merchants_llpay", 0),
        },
        "refund": {
            "orders": h["refund_orders"] + today["refund_orders"],
            "amount": round(h["refund_amount"] + today["refund_amount"], 2),
        },
        "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }


# ==============================================================================
# 二、订单趋势 / 渠道 / 商户排行 / 小时分布
# ==============================================================================
def get_trend(days=30, unit="day"):
    days = max(1, min(int(days), 1095))
    if unit == "month":
        return _cache("trend_month", TTL_HEAVY, _trend_month)
    return _trend_day(days)


def _trend_day(days):
    days = max(1, min(int(days), 1095))
    hist_days = max(0, days - 1)

    def hist():
        if hist_days == 0:
            return []
        rows = _query("""
            SELECT stat_date AS label, orders, active_users AS users, gmv
            FROM qrzd_stats_daily
            WHERE channel = 0
              AND stat_date >= DATE_SUB(CURDATE(), INTERVAL %s DAY)
              AND stat_date <  CURDATE()
            ORDER BY stat_date
        """, (hist_days,))
        return [{
            "label": r["label"].strftime("%Y-%m-%d") if hasattr(r["label"], "strftime") else str(r["label"]),
            "orders": _num(r["orders"]),
            "users": _num(r["users"]),
            "gmv": _num(r["gmv"]),
        } for r in rows]

    out = list(_cache(f"trend_day:{days}", TTL_HISTORY, hist))
    t = _today_raw()
    today_label = date.today().strftime("%Y-%m-%d")
    today_row = {
        "label": today_label,
        "orders": t["orders"],
        "users": t["active_users"],
        "gmv": t["gmv"],
    }
    if out and out[-1]["label"] == today_label:
        out[-1] = today_row
    else:
        out.append(today_row)
    return out


def _trend_daily_rows(start, hist_end):
    rows = _query("""
        SELECT stat_date AS label, orders, active_users AS users, gmv
        FROM qrzd_stats_daily
        WHERE channel = 0 AND stat_date BETWEEN %s AND %s
        ORDER BY stat_date
    """, (start, hist_end))
    return [{
        "label": r["label"].strftime("%Y-%m-%d") if hasattr(r["label"], "strftime") else str(r["label"]),
        "orders": _num(r["orders"]),
        "users": _num(r["users"]),
        "gmv": _num(r["gmv"]),
    } for r in rows]


def _trend_range(start, end):
    today = date.today()
    hist_end = min(end, today - timedelta(days=1))
    if hist_end >= start:
        out = list(_cache(f"trend_range:{start}:{hist_end}", TTL_HISTORY,
                          lambda: _trend_daily_rows(start, hist_end)))
    else:
        out = []
    if start <= today <= end:
        t = _today_raw()
        today_label = today.strftime("%Y-%m-%d")
        today_row = {
            "label": today_label,
            "orders": t["orders"],
            "users": t["active_users"],
            "gmv": t["gmv"],
        }
        if out and out[-1]["label"] == today_label:
            out[-1] = today_row
        else:
            out.append(today_row)
    return out


def _trend_month():
    hist_orders = _query("""
        SELECT DATE_FORMAT(stat_date, '%Y-%m') AS label, SUM(orders) orders, SUM(gmv) gmv
        FROM qrzd_stats_daily
        WHERE channel = 0
        GROUP BY DATE_FORMAT(stat_date, '%Y-%m')
        ORDER BY label
    """)
    umap = _active_users_by_month()
    out = []
    for r in hist_orders:
        out.append({
            "label": r["label"],
            "orders": _num(r["orders"]),
            "gmv": _num(r["gmv"]),
            "users": umap.get(r["label"], 0),
        })
    return out


def get_channel_distribution():
    hist = _cache("channels_hist", TTL_HISTORY, lambda: _query("""
        SELECT channel, SUM(orders) AS orders, SUM(gmv) AS gmv
        FROM qrzd_stats_daily
        WHERE channel IN (1, 2) AND stat_date < CURDATE()
        GROUP BY channel
    """))
    t = _cache("today_channel", TTL_TODAY, lambda: _query(f"""
        SELECT payment_channel AS channel, COUNT(*) AS orders, COALESCE(SUM(receipt), 0) AS gmv
        FROM qrzd_trade
        WHERE status = 0 AND trade_status IN {STATUS_SQL}
          AND created_at >= CURDATE()
          AND created_at <  DATE_ADD(CURDATE(), INTERVAL 1 DAY)
        GROUP BY payment_channel
    """))
    acc = {}
    for r in hist:
        acc[r["channel"]] = {"orders": _num(r["orders"]), "gmv": _num(r["gmv"])}
    for r in t:
        c = r["channel"]
        if c not in acc:
            acc[c] = {"orders": 0, "gmv": 0}
        acc[c]["orders"] += _num(r["orders"])
        acc[c]["gmv"] += _num(r["gmv"])
    names = {1: "农行支付", 2: "连连支付"}
    out = [{
        "channel": c,
        "name": names.get(c, f"渠道{c}"),
        "orders": v["orders"],
        "gmv": round(v["gmv"], 2),
    } for c, v in acc.items()]
    out.sort(key=lambda x: x["orders"], reverse=True)
    return out


# 渠道名称（与 qrzd_stats_daily.channel / 导出模块保持一致）
CHANNEL_NAMES = {"abc": "农行", "llpay": "连连"}


def _merchant_channel_map():
    """商户号 -> 渠道（abc / llpay）映射。
    同一商户名称可能同时存在于农行与连连，只按名称无法区分，必须用商户号判定渠道。
    """
    def build():
        mapping = {}
        try:
            for row in core_service.get_abc_merchants() or []:
                mid = row.get("merchant_id")
                if mid:
                    mapping[str(mid)] = "abc"
        except Exception:
            pass
        try:
            for row in core_service.get_llpay_merchants() or []:
                mid = row.get("merchant_id")
                if mid and str(mid) not in mapping:
                    mapping[str(mid)] = "llpay"
        except Exception:
            pass
        return mapping

    return _cache("merchant_channel_map", lambda v: TTL_HEAVY if v else 0, build)


def merchant_channel(merchant_no):
    return _merchant_channel_map().get(str(merchant_no or ""), "")


def merchant_display_name(name, merchant_no):
    """商户展示名：名称（渠道），无渠道信息时退回名称或商户号。"""
    base = name or merchant_no
    ch = merchant_channel(merchant_no)
    if ch:
        return f"{base}（{CHANNEL_NAMES.get(ch, ch)}）"
    return base


def get_top_merchants(limit=10):
    limit = max(1, min(int(limit), 50))

    def compute():
        rows = _query("""
            SELECT merchant_no,
                   COALESCE(MAX(merchant_name), merchant_no) AS merchant_name,
                   SUM(orders) AS orders,
                   SUM(gmv) AS gmv
            FROM qrzd_stats_merchant_daily
            GROUP BY merchant_no
            ORDER BY gmv DESC
            LIMIT %s
        """, (limit,))
        out = []
        for r in rows:
            ch = merchant_channel(r["merchant_no"])
            raw_name = r["merchant_name"] or r["merchant_no"]
            out.append({
                "merchant_no": r["merchant_no"],
                "name": raw_name,
                "channel": ch,
                "channel_label": CHANNEL_NAMES.get(ch, ""),
                "display_name": merchant_display_name(raw_name, r["merchant_no"]),
                "orders": _num(r["orders"]),
                "gmv": _num(r["gmv"]),
            })
        return out

    return _cache(f"top_merchants:{limit}", TTL_HISTORY, compute)


def get_hourly_distribution():
    def compute():
        rows = _query(f"""
            SELECT HOUR(created_at) AS hour, COUNT(*) AS orders, COUNT(DISTINCT uid) AS users
            FROM qrzd_trade
            WHERE status = 0 AND trade_status IN {STATUS_SQL}
              AND created_at >= CURDATE()
              AND created_at <  DATE_ADD(CURDATE(), INTERVAL 1 DAY)
            GROUP BY HOUR(created_at)
        """)
        data = {int(r["hour"]): (_num(r["orders"]), _num(r["users"])) for r in rows}
        return [{"hour": h, "orders": data.get(h, (0, 0))[0], "users": data.get(h, (0, 0))[1]} for h in range(24)]

    return _cache("hourly_today", TTL_TODAY, compute)


# ==============================================================================
# 三、公共区间汇总工具
# ==============================================================================
def _range_from_days(days):
    days = max(1, min(int(days), 1095))
    end = date.today()
    start = end - timedelta(days=days - 1)
    return start, end


def _resolve_range(days, start=None, end=None):
    """优先使用显式 start/end（严格 YYYY-MM-DD），否则按 days 取近 N 天（含今日）。

    显式传入非空的 start/end 时严格校验格式与日历合法性，非法直接抛 ValueError
    （由路由映射为 HTTP 400），避免静默忽略错误入参或截断脏后缀。
    """
    has_start = bool(start is not None and str(start).strip())
    has_end = bool(end is not None and str(end).strip())
    s = _parse_strict_date_param(start, "start") if has_start else None
    e = _parse_strict_date_param(end, "end") if has_end else None
    if s and e:
        if s > e:
            s, e = e, s
        # 限制最大跨度 1095 天（3 年）
        if (e - s).days > 1095:
            s = e - timedelta(days=1095)
        return s, e
    return _range_from_days(days)


_DATE_PARAM_RE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")


def _parse_strict_date_param(val, name="date"):
    """严格校验 YYYY-MM-DD 日期参数，非法抛 ValueError。"""
    s = str(val).strip()
    if not _DATE_PARAM_RE.match(s):
        raise ValueError(f"{name} 参数格式应为 YYYY-MM-DD")
    try:
        return date.fromisoformat(s)
    except ValueError:
        raise ValueError(f"{name} 参数格式应为 YYYY-MM-DD")


def validate_date_range_params(start=None, end=None):
    """仅校验显式传入的 start/end 是否合法（供路由先做 400 判定，不触发数据查询）。"""
    has_start = bool(start and str(start).strip())
    has_end = bool(end and str(end).strip())
    if has_start != has_end:
        raise ValueError("start 与 end 须同时提供")
    if has_start:
        s_day = _parse_strict_date_param(start, "start")
        e_day = _parse_strict_date_param(end, "end")
        if s_day > e_day:
            raise ValueError("start 不能晚于 end")
        if (e_day - s_day).days > 1095:
            raise ValueError("查询跨度不能超过 1095 天")


def _wide_sum(start, end):
    """宽表 channel=0 区间汇总（用于历史日期）"""
    r = _one("""
        SELECT COALESCE(SUM(orders), 0)        AS orders,
               COALESCE(SUM(gmv), 0)           AS gmv,
               COALESCE(SUM(refund_orders), 0) AS refund_orders,
               COALESCE(SUM(refund_amount), 0) AS refund_amount
        FROM qrzd_stats_daily
        WHERE channel = 0 AND stat_date BETWEEN %s AND %s
    """, (start, end))
    return {k: _num(r.get(k)) for k in ("orders", "gmv", "refund_orders", "refund_amount")}


def _range_users(start, end):
    def compute():
        snap = _user_period_snapshot_read(start, end)
        if snap is not None:
            return snap["period_users"]
        r = _one(f"""
            SELECT COUNT(DISTINCT uid) AS c
            FROM qrzd_trade
            WHERE status = 0 AND trade_status IN {STATUS_SQL}
              AND created_at >= %s
              AND created_at <  %s
        """, (start.strftime("%Y-%m-%d"), (end + timedelta(days=1)).strftime("%Y-%m-%d")))
        return _num(r.get("c"))

    return _cache(f"range_users:{start}:{end}", TTL_HEAVY, compute)


def _summary(start, end):
    today = date.today()
    hist_end = min(end, today - timedelta(days=1))
    if hist_end >= start:
        hist = _wide_sum(start, hist_end)
    else:
        hist = {"orders": 0, "gmv": 0, "refund_orders": 0, "refund_amount": 0}
    tp = {"orders": 0, "gmv": 0, "refund_orders": 0, "refund_amount": 0}
    if start <= today <= end:
        t = _today_raw()
        tp = {k: t[k] for k in ("orders", "gmv", "refund_orders", "refund_amount")}
    orders = hist["orders"] + tp["orders"]
    gmv = round(hist["gmv"] + tp["gmv"], 2)
    ro = hist["refund_orders"] + tp["refund_orders"]
    ra = round(hist["refund_amount"] + tp["refund_amount"], 2)
    users = _range_users(start, end)
    return {
        "orders": orders,
        "gmv": gmv,
        "users": users,
        "refund_orders": ro,
        "refund_amount": ra,
        "refund_rate": round(ro / orders * 100, 2) if orders else 0,
        "orders_per_user": round(orders / users, 2) if users else 0,
        "avg_order_value": round(gmv / orders, 2) if orders else 0,
    }


def _growth(cur, prev, key):
    c = cur.get(key) or 0
    p = prev.get(key) or 0
    if not p:
        return None
    return round((c - p) / p * 100, 1)


# ==============================================================================
# 四、经营分析
# ==============================================================================
def _business_wide_bundle():
    """单次扫描 qrzd_stats_daily(channel=0) 内存同时聚合月热力/季度/学期/星期 4 维（宽表扫 4 次 -> 1 次）。"""
    def compute():
        rows = _query("""
            SELECT stat_date, orders, gmv
            FROM qrzd_stats_daily
            WHERE channel = 0
            ORDER BY stat_date
        """)
        hm, qtr, sem, wk = {}, {}, {}, {}
        for r in rows:
            sd = r.get("stat_date")
            if isinstance(sd, datetime):
                sd = sd.date()
            elif not isinstance(sd, date):
                sd = date.fromisoformat(str(sd)[:10])
            orders = _num(r.get("orders"))
            gmv = _num(r.get("gmv"))
            y, m = sd.year, sd.month
            hm_k = (y, m)
            hm_e = hm.get(hm_k)
            if hm_e is None:
                hm[hm_k] = [orders, gmv]
            else:
                hm_e[0] += orders
                hm_e[1] += gmv

            q = (m - 1) // 3 + 1
            q_k = (y, q)
            q_e = qtr.get(q_k)
            if q_e is None:
                qtr[q_k] = [orders, gmv]
            else:
                q_e[0] += orders
                q_e[1] += gmv

            if 2 <= m <= 7:
                sem_k = f"{y} 春季"
            elif m == 1:
                sem_k = f"{y - 1} 秋季"
            else:
                sem_k = f"{y} 秋季"
            s_e = sem.get(sem_k)
            if s_e is None:
                sem[sem_k] = [orders, gmv]
            else:
                s_e[0] += orders
                s_e[1] += gmv

            # 对齐 MySQL DAYOFWEEK(): 周日=1, 周一=2, ..., 周六=7
            dow = ((sd.weekday() + 1) % 7) + 1
            w_e = wk.get(dow)
            if w_e is None:
                wk[dow] = [orders, gmv]
            else:
                w_e[0] += orders
                w_e[1] += gmv

        names = {1: "周日", 2: "周一", 3: "周二", 4: "周三", 5: "周四", 6: "周五", 7: "周六"}
        return {
            "monthly_heatmap": [{"y": y, "m": m, "orders": v[0], "gmv": v[1]} for (y, m), v in sorted(hm.items())],
            "quarterly": [{"y": y, "q": q, "orders": v[0], "gmv": v[1]} for (y, q), v in sorted(qtr.items())],
            "semester": [{"semester": k, "orders": v[0], "gmv": v[1]} for k, v in sorted(sem.items())],
            "weekday": [
                {"weekday": dow, "label": names[dow], "orders": wk.get(dow, [0, 0])[0], "gmv": wk.get(dow, [0, 0])[1]}
                for dow in (2, 3, 4, 5, 6, 7, 1)
            ],
        }

    return _cache("business_wide_bundle", TTL_HISTORY, compute)


def _monthly_heatmap():
    return _business_wide_bundle()["monthly_heatmap"]


def _quarterly():
    return _business_wide_bundle()["quarterly"]


def _semester():
    return _business_wide_bundle()["semester"]


def _weekday():
    return _business_wide_bundle()["weekday"]


def _hourly_business(days=90):
    days = max(1, min(int(days), 90))
    rows = _query("""
        SELECT HOUR(stat_hour) AS h, COALESCE(SUM(orders), 0) AS orders
        FROM qrzd_stats_hourly
        WHERE stat_hour >= DATE_SUB(CURDATE(), INTERVAL %s DAY)
        GROUP BY HOUR(stat_hour)
        ORDER BY h
    """, (days,))
    data = {int(r["h"]): _num(r["orders"]) for r in rows}
    return [{"hour": h, "orders": data.get(h, 0)} for h in range(24)]


def get_business_analytics(days=180, start=None, end=None):
    days = max(1, min(int(days), 1095))
    start, end = _resolve_range(days, start, end)
    span = (end - start).days + 1
    prev_start = start - timedelta(days=span)
    prev_end = start - timedelta(days=1)

    cur = _summary(start, end)
    prev = _summary(prev_start, prev_end)
    compare = {k: _growth(cur, prev, k) for k in
               ("orders", "gmv", "users", "avg_order_value", "orders_per_user", "refund_rate")}

    return {
        "period": {"days": span, "start": start.isoformat(), "end": end.isoformat()},
        "summary": cur,
        "prev_summary": prev,
        "compare": compare,
        "trend_daily": _trend_range(start, end),
        "monthly_heatmap": _cache("monthly_heatmap", TTL_HISTORY, _monthly_heatmap),
        "quarterly": _cache("quarterly", TTL_HISTORY, _quarterly),
        "semester": _cache("semester", TTL_HISTORY, _semester),
        "weekday": _cache("weekday", TTL_HISTORY, _weekday),
        "hourly": _cache("hourly_business", TTL_HISTORY, lambda: _hourly_business(90)),
        "data_as_of": (date.today() - timedelta(days=1)).isoformat(),
        "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }


# ==============================================================================
# 四-2、年度对比（历年订单/GMV + 同比 + 月度环比）
#   数据口径：qrzd_stats_daily channel=0（全渠道，2023-03 起回填），今日用实时值补当前月
# ==============================================================================
def _annual_month_map():
    """按月（年,月）聚合历史宽表订单/GMV/退款（不含今日，今日由调用方并入）。"""
    rows = _query("""
        SELECT YEAR(stat_date) AS y, MONTH(stat_date) AS m,
               COALESCE(SUM(orders), 0)         AS orders,
               COALESCE(SUM(gmv), 0)            AS gmv,
               COALESCE(SUM(refund_orders), 0)  AS refund_orders,
               COALESCE(SUM(refund_amount), 0)  AS refund_amount
        FROM qrzd_stats_daily
        WHERE channel = 0 AND stat_date < CURDATE()
        GROUP BY YEAR(stat_date), MONTH(stat_date)
        ORDER BY y, m
    """)
    out = {}
    for r in rows:
        out[(int(r["y"]), int(r["m"]))] = {
            "orders": int(_num(r.get("orders"))),
            "gmv": round(float(_num(r.get("gmv"))), 2),
            "refund_orders": int(_num(r.get("refund_orders"))),
            "refund_amount": round(float(_num(r.get("refund_amount"))), 2),
        }
    return out


def _pct_change(cur, prev):
    """增长率（%）：上期为 0/缺失时返回 None，避免除零与无穷。"""
    if not prev:
        return None
    return round((cur - prev) / prev * 100, 1)


def _avg_order_value(gmv, orders):
    return round(gmv / orders, 2) if orders else 0


def get_annual_analytics():
    """历年对比：每年订单/GMV/单均金额/退款率 + 同比（当年为同期、往年比全年）
    + 各年逐月 GMV/订单 + 当月环比/同比。"""
    today = date.today()
    ty, tm, td = today.year, today.month, today.day

    month_map = _cache("annual_month_map", TTL_HISTORY, _annual_month_map)

    # 今日实时并入当前月（宽表今日行由 30 分钟补刷，不用以避免与实时口径重复）
    t = _today_raw()
    cur_month = month_map.setdefault((ty, tm), {"orders": 0, "gmv": 0.0, "refund_orders": 0, "refund_amount": 0.0})
    cur_month["orders"] += int(t["orders"])
    cur_month["gmv"] = round(cur_month["gmv"] + float(t["gmv"]), 2)
    cur_month["refund_orders"] += int(t["refund_orders"])
    cur_month["refund_amount"] = round(cur_month["refund_amount"] + float(t["refund_amount"]), 2)

    years = sorted({y for (y, _m) in month_map})

    # 各年起步月份（用于识别回填不完整的年份，如 2023 从 3 月开始）
    const_start = {}
    for y in years:
        ms = [m for (yy, m) in month_map if yy == y]
        const_start[y] = min(ms) if ms else 1

    # 年度合计
    totals = {}
    for y in years:
        agg = {"orders": 0, "gmv": 0.0, "refund_orders": 0, "refund_amount": 0.0}
        for m in range(1, 13):
            v = month_map.get((y, m))
            if v:
                agg["orders"] += v["orders"]
                agg["gmv"] += v["gmv"]
                agg["refund_orders"] += v["refund_orders"]
                agg["refund_amount"] += v["refund_amount"]
        agg["gmv"] = round(agg["gmv"], 2)
        agg["avg_order_value"] = _avg_order_value(agg["gmv"], agg["orders"])
        agg["refund_rate"] = round(agg["refund_orders"] / agg["orders"] * 100, 2) if agg["orders"] else 0
        totals[y] = agg

    year_rows = []
    for i, y in enumerate(years):
        agg = totals[y]
        is_cur = (y == ty)
        sm = const_start.get(y, 1)
        period_start = date(y, sm, 1)
        period_end = today if is_cur else date(y, 12, 31)

        # 同比基数：当年 = 上年同期（1-1 ~ 同月同日）；往年 = 上年全年
        base = None
        base_label = "无上年数据"
        if is_cur:
            prev_y = y - 1
            try:
                base_end = date(prev_y, tm, td)
            except ValueError:  # 2-29 -> 2-28
                base_end = date(prev_y, 2, 28)
            if prev_y in totals:
                b = _wide_sum(date(prev_y, 1, 1), base_end)
                base = {
                    "orders": int(b["orders"]),
                    "gmv": round(float(b["gmv"]), 2),
                }
                base["avg_order_value"] = _avg_order_value(base["gmv"], base["orders"])
                base_label = f"vs {prev_y}年同期（至{base_end.strftime('%m-%d')}）"
        else:
            prev_y = y - 1
            if prev_y in totals:
                b = totals[prev_y]
                base = {
                    "orders": b["orders"],
                    "gmv": b["gmv"],
                    "avg_order_value": b["avg_order_value"],
                }
                b_sm = const_start.get(prev_y, 1)
                suffix = "全年" if b_sm == 1 else f"全年（数据自{b_sm}月起）"
                base_label = f"vs {prev_y}年{suffix}"

        if base:
            yoy = {
                "orders": _pct_change(agg["orders"], base["orders"]),
                "gmv": _pct_change(agg["gmv"], base["gmv"]),
                "avg_order_value": _pct_change(agg["avg_order_value"], base["avg_order_value"]),
            }
        else:
            yoy = {"orders": None, "gmv": None, "avg_order_value": None}

        note = ""
        if is_cur:
            note = f"截至 {today.strftime('%m-%d')}，同比按上年同期"
        if sm > 1:
            note = (note + "；" if note else "") + f"数据自 {sm} 月起（回填不完整）"
        if i == 0 and base is None:
            note = (note + "；" if note else "") + "无上年可比数据"

        year_rows.append({
            "year": y,
            "orders": agg["orders"],
            "gmv": agg["gmv"],
            "avg_order_value": agg["avg_order_value"],
            "refund_rate": agg["refund_rate"],
            "complete": not is_cur,
            "period": f"{period_start.isoformat()} ~ {period_end.isoformat()}",
            "yoy": yoy,
            "yoy_base": base,
            "yoy_label": base_label,
            "note": note,
        })

    # 月度序列（1-12月；回填之前或未来月份为 null，方便前端画断线）
    first_year = years[0] if years else ty
    first_start = const_start.get(first_year, 1)

    def _month_has_data(y, m):
        if y < first_year or y > ty:
            return False
        if y == first_year and m < first_start:
            return False
        if y == ty and m > tm:
            return False
        return True

    monthly = []
    for y in years:
        ms = []
        for m in range(1, 13):
            if not _month_has_data(y, m):
                ms.append({
                    "m": m, "orders": None, "gmv": None,
                    "orders_yoy": None, "gmv_yoy": None,
                    "orders_mom": None, "gmv_mom": None,
                })
                continue
            v = month_map.get((y, m)) or {"orders": 0, "gmv": 0.0}
            if _month_has_data(y - 1, m):
                base_m = month_map.get((y - 1, m)) or {"orders": 0, "gmv": 0.0}
                yoy_o = _pct_change(v["orders"], base_m["orders"])
                yoy_g = _pct_change(v["gmv"], base_m["gmv"])
            else:
                yoy_o = yoy_g = None
            pm_y, pm_m = (y, m - 1) if m > 1 else (y - 1, 12)
            if _month_has_data(pm_y, pm_m):
                prev_m = month_map.get((pm_y, pm_m)) or {"orders": 0, "gmv": 0.0}
                mom_o = _pct_change(v["orders"], prev_m["orders"])
                mom_g = _pct_change(v["gmv"], prev_m["gmv"])
            else:
                mom_o = mom_g = None
            ms.append({
                "m": m,
                "orders": v["orders"],
                "gmv": round(float(v["gmv"]), 2),
                "orders_yoy": yoy_o,
                "gmv_yoy": yoy_g,
                "orders_mom": mom_o,
                "gmv_mom": mom_g,
            })
        monthly.append({"year": y, "months": ms})

    cur_row = next((r for r in year_rows if r["year"] == ty), None)
    latest = month_map.get((ty, tm)) or {"orders": 0, "gmv": 0.0}
    prev_m_key = (ty, tm - 1) if tm > 1 else (ty - 1, 12)
    prev_m = month_map.get(prev_m_key)
    prev_y_m = month_map.get((ty - 1, tm))
    latest_month = {
        "year": ty,
        "month": tm,
        "orders": int(latest["orders"]),
        "gmv": round(float(latest["gmv"]), 2),
        "orders_mom": _pct_change(latest["orders"], prev_m["orders"]) if prev_m else None,
        "gmv_mom": _pct_change(latest["gmv"], prev_m["gmv"]) if prev_m else None,
        "orders_yoy": _pct_change(latest["orders"], prev_y_m["orders"]) if prev_y_m else None,
        "gmv_yoy": _pct_change(latest["gmv"], prev_y_m["gmv"]) if prev_y_m else None,
    }

    return {
        "as_of": today.isoformat(),
        "data_start": f"{first_year}-{first_start:02d}",
        "years": year_rows,
        "monthly": monthly,
        "ytd": {
            "year": ty,
            "orders": cur_row["orders"] if cur_row else 0,
            "gmv": cur_row["gmv"] if cur_row else 0,
            "avg_order_value": cur_row["avg_order_value"] if cur_row else 0,
            "refund_rate": cur_row["refund_rate"] if cur_row else 0,
            "yoy": cur_row["yoy"] if cur_row else {"orders": None, "gmv": None, "avg_order_value": None},
            "yoy_label": cur_row["yoy_label"] if cur_row else "",
        },
        "latest_month": latest_month,
        "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }


# ==============================================================================
# 五、商品分析
# ==============================================================================
def _pack_ranking(start, end, limit=10):
    rows = _query("""
        SELECT item_pack_id,
               COALESCE(MAX(title), CONCAT('套餐#', item_pack_id)) AS title,
               SUM(orders) AS orders,
               SUM(gmv) AS gmv
        FROM qrzd_stats_pack_daily
        WHERE stat_date BETWEEN %s AND %s
        GROUP BY item_pack_id
        ORDER BY orders DESC
        LIMIT %s
    """, (start, end, limit))
    return [{
        "item_pack_id": r["item_pack_id"],
        "title": r["title"],
        "orders": _num(r["orders"]),
        "gmv": _num(r["gmv"]),
    } for r in rows]


ITEM_SALES_DAILY_TABLE = "qrzd_stats_item_sales_daily"
ITEM_REFUND_DAILY_TABLE = "qrzd_stats_item_refund_daily"
GRADE_DAILY_TABLE = "qrzd_stats_grade_daily"
PRODUCT_SNAPSHOT_TABLE = "qrzd_stats_product_snapshot"
PRODUCT_SNAPSHOT_PRESETS = (7, 30, 90, 365)
PRODUCT_SNAPSHOT_MAX_AGE_SEC = 3600
TTL_PRESS_MAP = 3600


def _item_press_map():
    """缓存 LEFT(name, 180) -> MAX(LEFT(press, 180)) 映射，避免当日实时查询反复全表扫描 qrzd_item。"""
    def _load():
        rows = _query("""
            SELECT LEFT(name, 180) AS name, MAX(LEFT(press, 180)) AS press
            FROM qrzd_item
            WHERE press IS NOT NULL AND press <> ''
            GROUP BY LEFT(name, 180)
        """)
        return {r["name"]: r["press"] for r in rows if r.get("name")}

    return _cache("item_press_map", lambda v: TTL_PRESS_MAP if v else 0, _load)


def _item_sales_agg(start, end):
    """按 (name, press) 聚合商品销量：历史走日宽表 GROUP BY 下推 + 当日实时合并（无 qrzd_item 派生表 JOIN）。"""
    def _load():
        today = date.today()
        merged = {}
        hist_end = min(end, today - timedelta(days=1))

        if start <= hist_end:
            hist_rows = _query(f"""
                SELECT name, press,
                       COALESCE(SUM(orders), 0) AS orders,
                       COALESCE(SUM(quantity), 0) AS quantity,
                       COALESCE(SUM(gmv), 0) AS gmv
                FROM {ITEM_SALES_DAILY_TABLE}
                WHERE stat_date BETWEEN %s AND %s
                GROUP BY name, press
            """, (start, hist_end))
            for r in hist_rows:
                nm = r.get("name") or ""
                if not nm:
                    continue
                pr = r.get("press") or ""
                k = (nm, pr)
                cur = merged.get(k)
                if cur is None:
                    merged[k] = {
                        "name": nm,
                        "press": pr or None,
                        "orders": float(_num(r.get("orders"))),
                        "quantity": float(_num(r.get("quantity"))),
                        "gmv": float(_num(r.get("gmv"))),
                    }
                else:
                    cur["orders"] += float(_num(r.get("orders")))
                    cur["quantity"] += float(_num(r.get("quantity")))
                    cur["gmv"] += float(_num(r.get("gmv")))

        if end >= today and start <= today:
            press_map = _item_press_map()
            day_start = today.strftime("%Y-%m-%d 00:00:00")
            day_end = (today + timedelta(days=1)).strftime("%Y-%m-%d 00:00:00")
            live_rows = _query(f"""
                SELECT LEFT(d.name, 180) AS name,
                       COUNT(*) AS orders,
                       COALESCE(SUM(d.quantity), 0) AS quantity,
                       COALESCE(SUM(d.fee * d.quantity), 0) AS gmv
                FROM qrzd_trade_detail d
                WHERE d.status = 0
                  AND d.trade_status IN {STATUS_SQL}
                  AND d.created_at >= %s AND d.created_at < %s
                  AND d.name IS NOT NULL AND d.name <> ''
                GROUP BY LEFT(d.name, 180)
            """, (day_start, day_end))
            for r in live_rows:
                nm = r.get("name") or ""
                if not nm:
                    continue
                pr = press_map.get(nm) or ""
                k = (nm, pr)
                cur = merged.get(k)
                if cur is None:
                    merged[k] = {
                        "name": nm,
                        "press": pr or None,
                        "orders": float(_num(r.get("orders"))),
                        "quantity": float(_num(r.get("quantity"))),
                        "gmv": float(_num(r.get("gmv"))),
                    }
                else:
                    cur["orders"] += float(_num(r.get("orders")))
                    cur["quantity"] += float(_num(r.get("quantity")))
                    cur["gmv"] += float(_num(r.get("gmv")))

        return list(merged.values())

    return _cache(f"item_sales_agg:{start}:{end}", TTL_HEAVY, _load)


def _item_refund_raw(start, end):
    """订单明细口径的退款商品原始数据（DATA-03：补 d.status=0 并用 COUNT(DISTINCT d.id) 防膨胀）。"""
    s_dt = start.strftime("%Y-%m-%d 00:00:00")
    e_dt = (end + timedelta(days=1)).strftime("%Y-%m-%d 00:00:00")
    rows = _query(f"""
        SELECT LEFT(d.name, 180) AS name,
               COUNT(DISTINCT d.id) AS refund_orders,
               SUM(COALESCE(d.fee, 0) * COALESCE(rd.trade_detail_refund_quantity, 0)) AS refund_amount
        FROM qrzd_trade_refund_detail rd
        JOIN qrzd_trade_detail d ON d.id = rd.tradedetailid
        WHERE rd.status = 0
          AND d.status = 0
          AND d.trade_status IN {STATUS_SQL}
          AND d.created_at >= %s AND d.created_at < %s
          AND d.name IS NOT NULL AND d.name <> ''
        GROUP BY LEFT(d.name, 180)
        ORDER BY refund_amount DESC
    """, (s_dt, e_dt))
    return rows


def _item_refund_agg(start, end):
    """商品退款聚合：优先读 qrzd_stats_item_refund_daily（历史）+ 今日实时；宽表未建时自动降级原 SQL。"""
    def _load():
        today = date.today()
        hist_end = min(end, today - timedelta(days=1))
        agg = {}
        try:
            if start <= hist_end:
                hist_rows = _query(f"""
                    SELECT name,
                           COALESCE(SUM(refund_orders), 0) AS refund_orders,
                           COALESCE(SUM(refund_amount), 0) AS refund_amount
                    FROM {ITEM_REFUND_DAILY_TABLE}
                    WHERE stat_date BETWEEN %s AND %s
                    GROUP BY name
                """, (start, hist_end))
                for r in hist_rows:
                    nm = r.get("name") or ""
                    if not nm:
                        continue
                    agg[nm] = {
                        "name": nm,
                        "refund_orders": int(_num(r.get("refund_orders"))),
                        "refund_amount": float(_num(r.get("refund_amount"))),
                    }
            if end >= today and start <= today:
                day_start = today.strftime("%Y-%m-%d 00:00:00")
                day_end = (today + timedelta(days=1)).strftime("%Y-%m-%d 00:00:00")
                live_rows = _query(f"""
                    SELECT LEFT(d.name, 180) AS name,
                           COUNT(DISTINCT d.id) AS refund_orders,
                           COALESCE(SUM(COALESCE(d.fee, 0) * COALESCE(rd.trade_detail_refund_quantity, 0)), 0) AS refund_amount
                    FROM qrzd_trade_refund_detail rd
                    JOIN qrzd_trade_detail d ON d.id = rd.tradedetailid
                    WHERE rd.status = 0
                      AND d.status = 0
                      AND d.trade_status IN {STATUS_SQL}
                      AND d.created_at >= %s AND d.created_at < %s
                      AND d.name IS NOT NULL AND d.name <> ''
                    GROUP BY LEFT(d.name, 180)
                """, (day_start, day_end))
                for r in live_rows:
                    nm = r.get("name") or ""
                    if not nm:
                        continue
                    cur = agg.get(nm)
                    if cur is None:
                        agg[nm] = {
                            "name": nm,
                            "refund_orders": int(_num(r.get("refund_orders"))),
                            "refund_amount": float(_num(r.get("refund_amount"))),
                        }
                    else:
                        cur["refund_orders"] += int(_num(r.get("refund_orders")))
                        cur["refund_amount"] += float(_num(r.get("refund_amount")))
        except Exception:
            rows = _item_refund_raw(start, end)
            return sorted(
                [{
                    "name": r["name"],
                    "refund_orders": int(_num(r.get("refund_orders"))),
                    "refund_amount": round(float(_num(r.get("refund_amount"))), 2),
                } for r in rows if r.get("name")],
                key=lambda x: x["refund_amount"],
                reverse=True,
            )

        out = [{
            "name": v["name"],
            "refund_orders": v["refund_orders"],
            "refund_amount": round(v["refund_amount"], 2),
        } for v in agg.values()]
        out.sort(key=lambda x: x["refund_amount"], reverse=True)
        return out

    return _cache(f"item_refund_agg:{start}:{end}", TTL_HEAVY, _load)


def _grade_agg(start, end, exact_users=False):
    """年级分布聚合：快照模式计算精确跨日去重 users；实时自定义区间优先走日宽表（未建时自动降级）。"""
    def _fallback_live():
        s_dt = start.strftime("%Y-%m-%d 00:00:00")
        e_dt = (end + timedelta(days=1)).strftime("%Y-%m-%d 00:00:00")
        rows = _query(f"""
            SELECT t.grade_name,
                   COUNT(*) AS orders,
                   COUNT(DISTINCT t.uid) AS users,
                   COALESCE(SUM(t.receipt), 0) AS gmv
            FROM qrzd_trade t
            WHERE t.status = 0
              AND t.trade_status IN {STATUS_SQL}
              AND t.created_at >= %s
              AND t.created_at <  %s
              AND t.grade_name IS NOT NULL AND t.grade_name <> ''
            GROUP BY t.grade_name
            ORDER BY orders DESC
        """, (s_dt, e_dt))
        return [{
            "grade_name": r["grade_name"],
            "orders": _num(r["orders"]),
            "users": _num(r["users"]),
            "gmv": round(float(_num(r["gmv"])), 2),
        } for r in rows]

    if exact_users:
        return _fallback_live()

    today = date.today()
    hist_end = min(end, today - timedelta(days=1))
    agg = {}
    try:
        if start <= hist_end:
            for r in _query(f"""
                SELECT grade_name,
                       COALESCE(SUM(orders), 0) AS orders,
                       COALESCE(SUM(users), 0) AS users,
                       COALESCE(SUM(gmv), 0) AS gmv
                FROM {GRADE_DAILY_TABLE}
                WHERE stat_date BETWEEN %s AND %s
                GROUP BY grade_name
            """, (start, hist_end)):
                gn = r.get("grade_name") or ""
                if gn:
                    agg[gn] = {
                        "grade_name": gn,
                        "orders": int(_num(r.get("orders"))),
                        "users": int(_num(r.get("users"))),
                        "gmv": float(_num(r.get("gmv"))),
                    }
        if end >= today and start <= today:
            day_start = today.strftime("%Y-%m-%d 00:00:00")
            day_end = (today + timedelta(days=1)).strftime("%Y-%m-%d 00:00:00")
            for r in _query(f"""
                SELECT LEFT(t.grade_name, 128) AS grade_name,
                       COUNT(*) AS orders,
                       COUNT(DISTINCT t.uid) AS users,
                       COALESCE(SUM(t.receipt), 0) AS gmv
                FROM qrzd_trade t
                WHERE t.status = 0
                  AND t.trade_status IN {STATUS_SQL}
                  AND t.created_at >= %s
                  AND t.created_at <  %s
                  AND t.grade_name IS NOT NULL AND t.grade_name <> ''
                GROUP BY LEFT(t.grade_name, 128)
            """, (day_start, day_end)):
                gn = r.get("grade_name") or ""
                if not gn:
                    continue
                cur = agg.get(gn)
                if cur is None:
                    agg[gn] = {
                        "grade_name": gn,
                        "orders": int(_num(r.get("orders"))),
                        "users": int(_num(r.get("users"))),
                        "gmv": float(_num(r.get("gmv"))),
                    }
                else:
                    cur["orders"] += int(_num(r.get("orders")))
                    cur["users"] += int(_num(r.get("users")))
                    cur["gmv"] += float(_num(r.get("gmv")))
    except Exception:
        return _fallback_live()

    out = [{
        "grade_name": v["grade_name"],
        "orders": v["orders"],
        "users": v["users"],
        "gmv": round(v["gmv"], 2),
    } for v in agg.values()]
    out.sort(key=lambda x: x["orders"], reverse=True)
    return out


def _product_snapshot_read(days, limit, start, end):
    """读取预设周期的商品分析快照；不存在、日期不匹配或过期时返回 None。"""
    if days not in PRODUCT_SNAPSHOT_PRESETS:
        return None
    try:
        rows = _query(f"""
            SELECT start_date, end_date, payload, computed_at
            FROM {PRODUCT_SNAPSHOT_TABLE}
            WHERE period_days = %s AND limit_n = %s
            LIMIT 1
        """, (int(days), int(limit)))
        if not rows:
            return None
        r = rows[0]
        if str(r.get("start_date")) != start.isoformat() or str(r.get("end_date")) != end.isoformat():
            return None
        comp = r.get("computed_at")
        if comp is not None and (datetime.now() - comp).total_seconds() > PRODUCT_SNAPSHOT_MAX_AGE_SEC:
            return None
        data = json.loads(r["payload"])
        # 旧快照（发布前无出版社字段）自动失效回源，避免继续返回空出版社
        if isinstance(data, dict):
            mags = data.get("magazines")
            if isinstance(mags, list) and mags:
                first = mags[0]
                if not isinstance(first, dict) or "press" not in first:
                    return None
        return data
    except Exception:
        return None


def _compute_product_analytics_live(start, end, span, limit, exact_grade_users=False):
    """并发计算商品分析 5 组数据（自定义区间或快照回填复用），严守现有返回字段与排序契约。"""
    def _build_magazines_and_publishers():
        mag_agg = {}
        pub_agg = {}
        for r in _item_sales_agg(start, end):
            nm = r["name"]
            m = mag_agg.setdefault(nm, {"orders": 0.0, "quantity": 0.0, "gmv": 0.0, "press": ""})
            m["orders"] += float(_num(r["orders"]))
            m["quantity"] += float(_num(r["quantity"]))
            m["gmv"] += float(_num(r["gmv"]))
            pr = r.get("press")
            if pr and not m["press"]:
                m["press"] = str(pr)
            if pr:
                p = pub_agg.setdefault(pr, {"orders": 0.0, "quantity": 0.0, "gmv": 0.0})
                p["orders"] += float(_num(r["orders"]))
                p["quantity"] += float(_num(r["quantity"]))
                p["gmv"] += float(_num(r["gmv"]))
        mags = [{
            "name": name,
            "press": v["press"],
            "orders": round(v["orders"]),
            "quantity": round(v["quantity"]),
            "gmv": round(v["gmv"], 2),
        } for name, v in sorted(mag_agg.items(), key=lambda kv: -kv[1]["quantity"])[:limit]]
        pubs = [{
            "press": press,
            "orders": round(v["orders"]),
            "quantity": round(v["quantity"]),
            "gmv": round(v["gmv"], 2),
        } for press, v in sorted(pub_agg.items(), key=lambda kv: -kv[1]["quantity"])[:limit]]
        return mags, pubs, len(pub_agg)

    with ThreadPoolExecutor(max_workers=4) as pool:
        f_packs = pool.submit(_pack_ranking, start, end, limit)
        f_sales = pool.submit(_build_magazines_and_publishers)
        f_grades = pool.submit(_grade_agg, start, end, exact_grade_users)
        f_refund = pool.submit(lambda: _item_refund_agg(start, end)[:limit])
        packs = f_packs.result()
        magazines, publishers, total_publishers = f_sales.result()
        grades = f_grades.result()
        refund_top = f_refund.result()

    return {
        "period": {"days": span, "start": start.isoformat(), "end": end.isoformat()},
        "packs": packs,
        "magazines": magazines,
        "publishers": publishers,
        "total_publishers": total_publishers,
        "grades": grades,
        "refund_top": refund_top,
        "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }


def write_product_period_snapshots(presets=PRODUCT_SNAPSHOT_PRESETS, limit=10, exact_grade_users=True):
    """预计算并写入 7/30/90/365 天商品分析快照，供前端首次打开单行主键秒开（先算后写，避免外层连接占用连接池）。"""
    computed = []
    for d in presets:
        start, end = _resolve_range(d, None, None)
        span = (end - start).days + 1
        data = _compute_product_analytics_live(start, end, span, limit, exact_grade_users=exact_grade_users)
        computed.append((int(d), int(limit), start, end, json.dumps(data, ensure_ascii=False)))

    conn = _conn()
    try:
        cur = conn.cursor()
        for d_val, lim_val, start, end, payload_str in computed:
            cur.execute(f"""
                INSERT INTO {PRODUCT_SNAPSHOT_TABLE}
                  (period_days, limit_n, start_date, end_date, payload, computed_at)
                VALUES (%s, %s, %s, %s, %s, NOW())
                ON DUPLICATE KEY UPDATE
                  start_date = VALUES(start_date),
                  end_date = VALUES(end_date),
                  payload = VALUES(payload),
                  computed_at = NOW()
            """, (d_val, lim_val, start, end, payload_str))
        conn.commit()
    finally:
        conn.close()
    return len(computed)


def get_product_analytics(days=90, limit=10, start=None, end=None, max_limit=50):
    """商品分析：预设周期优先命中内存缓存 -> 快照表单行直读（秒开）-> 并发回源兜底。"""
    days = max(1, min(int(days), 1095))
    cap = max(1, int(max_limit or 50))
    limit = max(1, min(int(limit), cap))
    start_d, end_d = _resolve_range(days, start, end)
    span = (end_d - start_d).days + 1
    is_preset = (start is None and end is None and span in PRODUCT_SNAPSHOT_PRESETS and limit <= 10)

    def _load():
        if is_preset:
            snap = _product_snapshot_read(span, limit, start_d, end_d)
            if snap is not None:
                return snap
        return _compute_product_analytics_live(start_d, end_d, span, limit, exact_grade_users=False)

    ttl = TTL_TODAY if end_d >= date.today() else TTL_HEAVY
    res = _cache(f"product_analytics_v2:{'preset' if is_preset else 'live'}:{start_d}:{end_d}:{limit}", ttl, _load)
    if isinstance(res, dict):
        res.setdefault("data_as_of", (date.today() - timedelta(days=1)).isoformat())
    return res


# ==============================================================================
# 六、用户分析
# ==============================================================================
USER_PERIOD_SNAPSHOT_TABLE = "qrzd_stats_user_period_snapshot"
USER_PERIOD_PRESETS = (30, 90, 365)


def _user_period_metrics_live(start, end):
    """DATA-04：单次 LEFT JOIN qrzd_stats_user_first_order 实时区分新订与历史用户，消除刷新延迟错位。"""
    sdt = start.strftime("%Y-%m-%d 00:00:00")
    edt = (end + timedelta(days=1)).strftime("%Y-%m-%d 00:00:00")
    rp = _one(f"""
        SELECT COUNT(*) AS users,
               SUM(CASE WHEN first_at IS NULL OR first_at >= %s THEN 1 ELSE 0 END) AS new_users,
               SUM(CASE WHEN cnt >= 2 THEN 1 ELSE 0 END) AS repeat_users
        FROM (
            SELECT t.uid, COUNT(*) AS cnt, MAX(f.first_order_at) AS first_at
            FROM qrzd_trade t
            LEFT JOIN qrzd_stats_user_first_order f ON f.uid = t.uid
            WHERE t.status = 0
              AND t.trade_status IN {STATUS_SQL}
              AND t.created_at >= %s
              AND t.created_at <  %s
              AND t.uid IS NOT NULL
            GROUP BY t.uid
        ) x
    """, (sdt, sdt, edt))
    period_users = int(_num(rp.get("users")))
    new_users = int(_num(rp.get("new_users")))
    return {
        "period_users": period_users,
        "new_users": new_users,
        "old_users": max(0, period_users - new_users),
        "repeat_users": int(_num(rp.get("repeat_users"))),
    }


def _user_period_snapshot_read(start, end):
    """优先从快照表读取（毫秒级，容许 2 天内快照）。"""
    try:
        rows = _query(f"""
            SELECT period_users, new_users, old_users, repeat_users
            FROM {USER_PERIOD_SNAPSHOT_TABLE}
            WHERE start_date = %s AND end_date = %s
            LIMIT 1
        """, (start.isoformat(), end.isoformat()))
        if not rows:
            return None
        r = rows[0]
        return {
            "period_users": int(_num(r.get("period_users"))),
            "new_users": int(_num(r.get("new_users"))),
            "old_users": int(_num(r.get("old_users"))),
            "repeat_users": int(_num(r.get("repeat_users"))),
        }
    except Exception:
        return None


def write_user_period_snapshots(presets=USER_PERIOD_PRESETS):
    """写入常用周期（30/90/365 天，含当期与上期）的用户指标快照，供秒开读取。"""
    today = date.today()
    targets = []
    seen = set()
    for d in presets:
        s, e = _resolve_range(d, None, None)
        span = (e - s).days + 1
        for pair in ((s, e), (s - timedelta(days=span), s - timedelta(days=1))):
            if pair not in seen:
                seen.add(pair)
                targets.append(pair)

    # 1) 短连接建表后立即归还，避免持有连接期间再取第二条连接导致连接池自锁
    ddl_conn = _conn()
    try:
        cur = ddl_conn.cursor()
        cur.execute(f"""
            CREATE TABLE IF NOT EXISTS `{USER_PERIOD_SNAPSHOT_TABLE}` (
              `start_date`   DATE     NOT NULL COMMENT '区间开始日期',
              `end_date`     DATE     NOT NULL COMMENT '区间结束日期',
              `period_users` INT      NOT NULL DEFAULT 0 COMMENT '去重下单用户数',
              `new_users`    INT      NOT NULL DEFAULT 0 COMMENT '新订用户数',
              `old_users`    INT      NOT NULL DEFAULT 0 COMMENT '历史用户数',
              `repeat_users` INT      NOT NULL DEFAULT 0 COMMENT '周期内多单用户数',
              `updated_at`   DATETIME NOT NULL COMMENT '写入时间',
              PRIMARY KEY (`start_date`, `end_date`)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='运营统计-常用周期用户指标快照'
        """)
        ddl_conn.commit()
        cur.close()
    finally:
        ddl_conn.close()

    # 2) 无连接状态下计算全部目标区间
    computed = []
    for s, e in targets:
        computed.append((s, e, _user_period_metrics_live(s, e)))

    # 3) 单连接批量 upsert 提交
    conn = _conn()
    try:
        cur = conn.cursor()
        for s, e, m in computed:
            cur.execute(f"""
                INSERT INTO {USER_PERIOD_SNAPSHOT_TABLE}
                  (start_date, end_date, period_users, new_users, old_users, repeat_users, updated_at)
                VALUES (%s,%s,%s,%s,%s,%s,NOW())
                ON DUPLICATE KEY UPDATE
                  period_users = VALUES(period_users),
                  new_users    = VALUES(new_users),
                  old_users    = VALUES(old_users),
                  repeat_users = VALUES(repeat_users),
                  updated_at   = VALUES(updated_at)
            """, (s.isoformat(), e.isoformat(), m["period_users"], m["new_users"], m["old_users"], m["repeat_users"]))
        conn.commit()
    finally:
        conn.close()
    clear_cache()
    return len(targets)


def _user_period_metrics(start, end):
    def compute():
        snap = _user_period_snapshot_read(start, end)
        if snap is not None:
            return snap
        return _user_period_metrics_live(start, end)

    return _cache(f"user_metrics:{start}:{end}", TTL_HEAVY, compute)


def _retention_weekly_preagg(base_mon, weeks):
    """读周留存物化表（P3）。返回 (by_week, ok)：
    by_week = {week_start(YYYY-MM-DD): {"week_users": n, "retained_users": m}}。
    覆盖不足（少任意一周 / 缺最早一周）时返回 ok=False，由调用方回退实时计算。
    """
    try:
        rows = _query(f"""
            SELECT week_start, week_users, retained_users
            FROM {PREG_RETENTION}
            WHERE week_start >= %s AND week_start <= %s
        """, (base_mon.strftime("%Y-%m-%d"),
              (base_mon + timedelta(weeks=weeks)).strftime("%Y-%m-%d")))
    except Exception:
        return {}, False
    by_week = {}
    for r in rows:
        ws = r["week_start"]
        ws = ws.strftime("%Y-%m-%d") if hasattr(ws, "strftime") else str(ws)
        by_week[ws] = {
            "week_users": _num(r["week_users"]),
            "retained_users": _num(r["retained_users"]),
        }
    # 必须有完整的 weeks+1 周（含最新一周）才认为可用
    need = [(base_mon + timedelta(weeks=i)).strftime("%Y-%m-%d") for i in range(weeks + 1)]
    if not all(w in by_week for w in need):
        return {}, False
    return by_week, True


def _retention_live(base_mon, weeks):
    """实时计算周留存：单次扫描 qrzd_trade 按 (week_start, uid) 去重并在内存求交（9 次扫表 -> 1 次）。"""
    today = date.today()
    this_mon = today - timedelta(days=today.weekday())
    base_s = base_mon.strftime("%Y-%m-%d")
    end_s = (this_mon + timedelta(weeks=1)).strftime("%Y-%m-%d")

    rows = _query(f"""
        SELECT DATE_SUB(DATE(created_at), INTERVAL WEEKDAY(created_at) DAY) AS wk,
               uid
        FROM qrzd_trade
        WHERE status = 0
          AND trade_status IN {STATUS_SQL}
          AND created_at >= %s AND created_at < %s
          AND uid IS NOT NULL
        GROUP BY wk, uid
    """, (base_s, end_s))
    week_sets = {}
    for r in rows:
        wk = r.get("wk")
        if hasattr(wk, "strftime"):
            wk = wk.strftime("%Y-%m-%d")
        else:
            wk = str(wk or "")[:10]
        uid = r.get("uid")
        if wk and uid is not None:
            week_sets.setdefault(wk, set()).add(uid)

    out = []
    for i in range(weeks):
        w1 = base_mon + timedelta(weeks=i)
        w2 = base_mon + timedelta(weeks=i + 1)
        w1_s, w2_s = w1.strftime("%Y-%m-%d"), w2.strftime("%Y-%m-%d")
        s1 = week_sets.get(w1_s, set())
        a = len(s1)
        has_next = w2_s in week_sets
        if has_next and a:
            retained = len(s1 & week_sets[w2_s])
            rate = round(retained / a * 100, 2)
        else:
            retained = 0
            rate = None
        out.append({
            "week_start": w1_s,
            "week_users": a,
            "retained_users": retained,
            "retention_rate": rate,
        })
    return out


def _retention(weeks=8):
    weeks = max(1, min(int(weeks), 12))

    def compute():
        today = date.today()
        this_mon = today - timedelta(days=today.weekday())
        base_mon = this_mon - timedelta(weeks=weeks)

        by_week, ok = _retention_weekly_preagg(base_mon, weeks)
        if not ok:
            return _retention_live(base_mon, weeks)

        # 最新一周（本周）的 retained_users 需与「下周」比较，尚无下周数据 => 0 / rate None，
        # 与实时实现一致；其余行直接取物化值。
        out = []
        for i in range(weeks):
            w1 = base_mon + timedelta(weeks=i)
            w1_s = w1.strftime("%Y-%m-%d")
            a = by_week[w1_s]["week_users"]
            has_next = (w1 + timedelta(weeks=1)).strftime("%Y-%m-%d") in by_week
            if has_next and a:
                retained = by_week[w1_s]["retained_users"]
                rate = round(retained / a * 100, 2)
            else:
                retained = 0
                rate = None
            out.append({
                "week_start": w1_s,
                "week_users": a,
                "retained_users": retained,
                "retention_rate": rate,
            })
        return out

    return _cache(f"retention:{weeks}", TTL_HEAVY, compute)


def _semester_bounds(today=None, count=6):
    """生成最近 count 个自然学期区间（按时间升序）：春季 2-7 月 / 秋季 8-次年1 月。"""
    t = today or date.today()
    if 2 <= t.month <= 7:
        cur_y, cur_half = t.year, 0  # 0=春季, 1=秋季
    elif t.month == 1:
        cur_y, cur_half = t.year - 1, 1
    else:
        cur_y, cur_half = t.year, 1

    items = []
    y, h = cur_y, cur_half
    for i in range(max(1, int(count))):
        if h == 0:
            s = date(y, 2, 1)
            e = date(y, 8, 1)
            label = f"{y} 春季"
            y_prev, h_prev = y - 1, 1
        else:
            s = date(y, 8, 1)
            e = date(y + 1, 2, 1)
            label = f"{y} 秋季"
            y_prev, h_prev = y, 0
        items.append({
            "semester": label,
            "start": s,
            "end": e,
            "ongoing": (i == 0),
        })
        y, h = y_prev, h_prev
    items.reverse()
    return items


def _semester_retention_preagg(count=6):
    """优先读取预聚合表 qrzd_stats_semester_retention（毫秒级）。返回 (list, ok)。"""
    try:
        rows = _query("""
            SELECT semester, prev_semester, sem_start, sem_end,
                   prev_users, cur_users, retained_users
            FROM qrzd_stats_semester_retention
            ORDER BY sem_start DESC
            LIMIT %s
        """, (count,))
        if not rows:
            return [], False
        rows = list(reversed(rows))
        cur_sem_label = _semester_bounds(date.today(), count=1)[0]["semester"]
        out = []
        for r in rows:
            prev_u = int(_num(r.get("prev_users")))
            cur_u = int(_num(r.get("cur_users")))
            retained = int(_num(r.get("retained_users")))
            rate = round(retained / prev_u * 100, 2) if prev_u > 0 else 0
            out.append({
                "semester": r["semester"],
                "prev_semester": r["prev_semester"],
                "start": str(r["sem_start"]),
                "end": str(r["sem_end"]),
                "ongoing": (r["semester"] == cur_sem_label),
                "prev_users": prev_u,
                "cur_users": cur_u,
                "retained_users": retained,
                "other_users": max(0, cur_u - retained),
                "retention_rate": rate,
            })
        return out, True
    except Exception:
        return [], False


def write_semester_retention_snapshot(count=8):
    """计算并写入跨学期留存预聚合表（兼容 MySQL 5.6 + RDS GTID，无临时表，单次扫描）。"""
    sems = _semester_bounds(date.today(), count=max(2, int(count)))
    s_dt = sems[0]["start"].strftime("%Y-%m-%d 00:00:00")
    e_dt = sems[-1]["end"].strftime("%Y-%m-%d 00:00:00")
    rows = _query(f"""
        SELECT DISTINCT
          CASE
            WHEN MONTH(created_at) BETWEEN 2 AND 7 THEN CONCAT(YEAR(created_at), ' 春季')
            WHEN MONTH(created_at) = 1             THEN CONCAT(YEAR(created_at) - 1, ' 秋季')
            ELSE CONCAT(YEAR(created_at), ' 秋季')
          END AS sem,
          uid
        FROM qrzd_trade
        WHERE status = 0
          AND trade_status IN {STATUS_SQL}
          AND created_at >= %s AND created_at < %s
          AND uid IS NOT NULL
    """, (s_dt, e_dt))
    by_sem = {}
    for r in rows:
        by_sem.setdefault(r["sem"], set()).add(r["uid"])

    to_write = []
    for idx in range(1, len(sems)):
        prev_sem = sems[idx - 1]
        cur_sem = sems[idx]
        prev_set = by_sem.get(prev_sem["semester"], set())
        cur_set = by_sem.get(cur_sem["semester"], set())
        prev_u = len(prev_set)
        cur_u = len(cur_set)
        retained = len(prev_set & cur_set) if (prev_u and cur_u) else 0
        to_write.append((
            cur_sem["semester"],
            prev_sem["semester"],
            cur_sem["start"].isoformat(),
            (cur_sem["end"] - timedelta(days=1)).isoformat(),
            prev_u,
            cur_u,
            retained,
        ))

    conn = _conn()
    try:
        cur = conn.cursor()
        cur.execute("""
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
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='运营统计-跨学期留存预聚合(单次扫描物化)'
        """)
        for rec in to_write:
            cur.execute("""
                INSERT INTO qrzd_stats_semester_retention
                  (semester, prev_semester, sem_start, sem_end, prev_users, cur_users, retained_users, updated_at)
                VALUES (%s,%s,%s,%s,%s,%s,%s,NOW())
                ON DUPLICATE KEY UPDATE
                  prev_semester  = VALUES(prev_semester),
                  sem_start      = VALUES(sem_start),
                  sem_end        = VALUES(sem_end),
                  prev_users     = VALUES(prev_users),
                  cur_users      = VALUES(cur_users),
                  retained_users = VALUES(retained_users),
                  updated_at     = VALUES(updated_at)
            """, rec)
        conn.commit()
    finally:
        conn.close()
    clear_cache()
    return len(to_write)


def _semester_retention(count=6):
    """跨学期留存（方案 A）：优先读预聚合表（毫秒级），表缺失时单次扫描回退。"""
    count = max(2, min(int(count or 6), 10))

    def compute():
        pre, ok = _semester_retention_preagg(count)
        if ok:
            return pre
        # 回退：单次扫描 qrzd_trade 拉取每学期去重用户集合并计算交集（避免 13 次全表扫）
        sems = _semester_bounds(date.today(), count=count + 1)
        s_dt = sems[0]["start"].strftime("%Y-%m-%d 00:00:00")
        e_dt = sems[-1]["end"].strftime("%Y-%m-%d 00:00:00")
        rows = _query(f"""
            SELECT DISTINCT
              CASE
                WHEN MONTH(created_at) BETWEEN 2 AND 7 THEN CONCAT(YEAR(created_at), ' 春季')
                WHEN MONTH(created_at) = 1             THEN CONCAT(YEAR(created_at) - 1, ' 秋季')
                ELSE CONCAT(YEAR(created_at), ' 秋季')
              END AS sem,
              uid
            FROM qrzd_trade
            WHERE status = 0
              AND trade_status IN {STATUS_SQL}
              AND created_at >= %s AND created_at < %s
              AND uid IS NOT NULL
        """, (s_dt, e_dt))
        by_sem = {}
        for r in rows:
            by_sem.setdefault(r["sem"], set()).add(r["uid"])
        out = []
        for idx in range(1, len(sems)):
            prev_sem = sems[idx - 1]
            cur_sem = sems[idx]
            prev_set = by_sem.get(prev_sem["semester"], set())
            cur_set = by_sem.get(cur_sem["semester"], set())
            prev_u = len(prev_set)
            cur_u = len(cur_set)
            retained = len(prev_set & cur_set) if (prev_u and cur_u) else 0
            rate = round(retained / prev_u * 100, 2) if prev_u > 0 else 0
            out.append({
                "semester": cur_sem["semester"],
                "prev_semester": prev_sem["semester"],
                "start": cur_sem["start"].isoformat(),
                "end": (cur_sem["end"] - timedelta(days=1)).isoformat(),
                "ongoing": cur_sem["ongoing"],
                "prev_users": prev_u,
                "cur_users": cur_u,
                "retained_users": retained,
                "other_users": max(0, cur_u - retained),
                "retention_rate": rate,
            })
        return out

    return _cache(f"semester_retention:{count}", TTL_HEAVY, compute)


def get_user_analytics(days=90, weeks=8, start=None, end=None):
    days = max(1, min(int(days), 1095))
    weeks = max(1, min(int(weeks), 12))
    start, end = _resolve_range(days, start, end)
    span = (end - start).days + 1
    prev_start = start - timedelta(days=span)
    prev_end = start - timedelta(days=1)

    cur_u = _user_period_metrics(start, end)
    prev_u = _user_period_metrics(prev_start, prev_end)
    summ = _summary(start, end)
    prev_summ = _summary(prev_start, prev_end)
    total_users = _total_users_all()

    def rate(u):
        return round(u["repeat_users"] / u["period_users"] * 100, 2) if u["period_users"] else 0

    summary = {
        "total_users": total_users,
        "period_users": cur_u["period_users"],
        "new_users": cur_u["new_users"],
        "old_users": cur_u["old_users"],
        "repeat_users": cur_u["repeat_users"],
        "repurchase_rate": rate(cur_u),
        "orders": summ["orders"],
        "gmv": summ["gmv"],
        "orders_per_user": summ["orders_per_user"],
        "avg_order_value": summ["avg_order_value"],
    }
    compare = {
        "period_users": _growth(cur_u, prev_u, "period_users"),
        "new_users": _growth(cur_u, prev_u, "new_users"),
        "old_users": _growth(cur_u, prev_u, "old_users"),
        "repurchase_rate": _growth(
            {"v": rate(cur_u)}, {"v": rate(prev_u)}, "v"
        ),
        "avg_order_value": _growth(summ, prev_summ, "avg_order_value"),
    }

    def new_user_trend():
        s_dt = start.strftime("%Y-%m-%d 00:00:00")
        e_dt = (end + timedelta(days=1)).strftime("%Y-%m-%d 00:00:00")
        rows = _query("""
            SELECT DATE(first_order_at) AS d, COUNT(*) AS c
            FROM qrzd_stats_user_first_order
            WHERE first_order_at >= %s AND first_order_at < %s
            GROUP BY DATE(first_order_at)
            ORDER BY d
        """, (s_dt, e_dt))
        return [{
            "date": r["d"].strftime("%Y-%m-%d") if hasattr(r["d"], "strftime") else str(r["d"]),
            "new_users": _num(r["c"]),
        } for r in rows]

    return {
        "period": {"days": span, "start": start.isoformat(), "end": end.isoformat()},
        "summary": summary,
        "compare": compare,
        "new_user_trend": _cache(f"new_user_trend:{start}:{end}", TTL_HISTORY, new_user_trend),
        "retention": _retention(weeks),
        "semester_retention": _semester_retention(6),
        "data_as_of": (date.today() - timedelta(days=1)).isoformat(),
        "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }


USER_FREQ_SNAPSHOT_TABLE = "qrzd_stats_user_freq_snapshot"
USER_FREQ_PRESETS = (30, 90, 365)
USER_FREQ_BUCKETS = (
    (1, "1次"),
    (2, "2次"),
    (3, "3次"),
    (4, "4次"),
    (5, "5次"),
    (6, "6-10次"),
    (7, "10次以上"),
)


def _total_users_all():
    """历史累计去重下单总用户数（首单表计数，毫秒级）。"""
    def compute():
        row = _one("SELECT COUNT(*) AS c FROM qrzd_stats_user_first_order")
        return int(_num(row.get("c")))
    return _cache("total_users_all", TTL_HEAVY, compute)


def _user_freq_scope_key(scope, start, end):
    if scope == "all":
        return "all"
    return f"p:{start.isoformat()}:{end.isoformat()}"


def _format_user_order_frequency(rows, total_users_all, scope, start, end, updated_at, source):
    by_order = {}
    for r in rows or []:
        so = int(_num(r.get("sort_order")))
        by_order[so] = {
            "users": int(_num(r.get("users"))),
            "orders": int(_num(r.get("orders"))),
            "gmv": float(r.get("gmv") or 0),
        }
    total_bucket_users = sum(v["users"] for v in by_order.values())
    total_orders = sum(v["orders"] for v in by_order.values())
    total_gmv = sum(v["gmv"] for v in by_order.values())
    repeat_users = sum(v["users"] for k, v in by_order.items() if k >= 2)
    buckets = []
    for so, label in USER_FREQ_BUCKETS:
        item = by_order.get(so, {"users": 0, "orders": 0, "gmv": 0.0})
        u = item["users"]
        o = item["orders"]
        g = round(item["gmv"], 2)
        buckets.append({
            "sort_order": so,
            "bucket": label,
            "users": u,
            "share_users": round(u / total_bucket_users * 100, 2) if total_bucket_users else 0,
            "orders": o,
            "share_orders": round(o / total_orders * 100, 2) if total_orders else 0,
            "gmv": g,
            "share_gmv": round(g / total_gmv * 100, 2) if total_gmv else 0,
            "avg_gmv_per_user": round(g / u, 2) if u else 0,
        })
    period_info = (
        {"days": None, "start": None, "end": None}
        if scope == "all"
        else {"days": (end - start).days + 1, "start": start.isoformat(), "end": end.isoformat()}
    )
    return {
        "scope": scope,
        "period": period_info,
        "total_users": int(total_users_all or 0),
        "active_users": total_bucket_users,
        "repeat_users": repeat_users,
        "repeat_rate": round(repeat_users / total_bucket_users * 100, 2) if total_bucket_users else 0,
        "total_orders": total_orders,
        "total_gmv": round(total_gmv, 2),
        "buckets": buckets,
        "updated_at": updated_at,
        "source": source,
    }


def _user_order_frequency_live(scope, start, end):
    """实时聚合用户下单次数分布（兼容 MySQL 5.6.16，使用实收 receipt 口径）。"""
    params = []
    date_where = ""
    if scope != "all":
        sdt = start.strftime("%Y-%m-%d 00:00:00")
        edt = (end + timedelta(days=1)).strftime("%Y-%m-%d 00:00:00")
        date_where = "created_at >= %s AND created_at < %s AND "
        params.extend([sdt, edt])
    rows = _query(f"""
        SELECT
          CASE
            WHEN cnt = 1 THEN 1
            WHEN cnt = 2 THEN 2
            WHEN cnt = 3 THEN 3
            WHEN cnt = 4 THEN 4
            WHEN cnt = 5 THEN 5
            WHEN cnt BETWEEN 6 AND 10 THEN 6
            ELSE 7
          END AS sort_order,
          CASE
            WHEN cnt = 1 THEN '1次'
            WHEN cnt = 2 THEN '2次'
            WHEN cnt = 3 THEN '3次'
            WHEN cnt = 4 THEN '4次'
            WHEN cnt = 5 THEN '5次'
            WHEN cnt BETWEEN 6 AND 10 THEN '6-10次'
            ELSE '10次以上'
          END AS bucket,
          COUNT(*) AS users,
          COALESCE(SUM(cnt), 0) AS orders,
          COALESCE(SUM(gmv), 0) AS gmv
        FROM (
          SELECT uid, COUNT(*) AS cnt, COALESCE(SUM(receipt), 0) AS gmv
          FROM qrzd_trade
          WHERE {date_where}status = 0 AND trade_status IN {STATUS_SQL} AND uid IS NOT NULL
          GROUP BY uid
        ) x
        GROUP BY sort_order, bucket
        ORDER BY sort_order
    """, tuple(params))
    total_users_all = _total_users_all()
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    return _format_user_order_frequency(rows, total_users_all, scope, start, end, now_str, "live")


def _user_order_frequency_snapshot_read(scope, start, end):
    """从快照表毫秒级读取用户下单次数分布（今日预设缺失时短暂回退昨日快照避免零点风暴）。"""
    key = _user_freq_scope_key(scope, start, end)
    try:
        rows = _query(f"""
            SELECT sort_order, bucket, users, orders, gmv, total_users, updated_at
            FROM {USER_FREQ_SNAPSHOT_TABLE}
            WHERE scope_key = %s
            ORDER BY sort_order
        """, (key,))
        is_stale = False
        if not rows and scope == "period" and start and end and end == date.today():
            y_key = _user_freq_scope_key("period", start - timedelta(days=1), end - timedelta(days=1))
            rows = _query(f"""
                SELECT sort_order, bucket, users, orders, gmv, total_users, updated_at
                FROM {USER_FREQ_SNAPSHOT_TABLE}
                WHERE scope_key = %s
                ORDER BY sort_order
            """, (y_key,))
            is_stale = bool(rows)
        if not rows:
            return None
        first = rows[0]
        upd = first.get("updated_at")
        upd_str = upd.strftime("%Y-%m-%d %H:%M:%S") if hasattr(upd, "strftime") else str(upd or "")
        total_users_all = int(_num(first.get("total_users"))) or _total_users_all()
        res = _format_user_order_frequency(rows, total_users_all, scope, start, end, upd_str, "snapshot")
        if is_stale:
            res["stale"] = True
            # 透出真实快照区间（昨日），避免前端误以为是今日数据
            res["snapshot_start"] = (start - timedelta(days=1)).isoformat()
            res["snapshot_end"] = (end - timedelta(days=1)).isoformat()
        return res
    except Exception as ex:
        msg = str(ex).lower()
        print(f"[WARN] stats_service: 读取用户频次快照失败 ({key}): {ex}", flush=True)
        if "timeout" in msg or "timed out" in msg or "lost connection" in msg:
            raise
        return None


def ensure_user_freq_snapshots_today(presets=USER_FREQ_PRESETS):
    """若当日任一预设快照缺失则自动补写，消除 00:00-02:00 零点空窗。"""
    expected = ["all"]
    for d in presets:
        s, e = _resolve_range(d, None, None)
        expected.append(_user_freq_scope_key("period", s, e))
    placeholders = ",".join(["%s"] * len(expected))
    try:
        rows = _query(
            f"SELECT DISTINCT scope_key FROM {USER_FREQ_SNAPSHOT_TABLE} WHERE scope_key IN ({placeholders})",
            tuple(expected),
        )
        found = {r.get("scope_key") for r in (rows or [])}
        if all(k in found for k in expected):
            return 0
    except Exception:
        pass
    return write_user_freq_snapshots(presets=presets)


def _is_missing_table_error(ex):
    """判断异常是否为 MySQL 1146 缺表：优先看 DBAPI errno（args[0]），再兼容 message。"""
    args = getattr(ex, "args", ()) or ()
    if args and args[0] == 1146:
        return True
    return "doesn't exist" in str(ex).lower()


def write_user_freq_snapshots(presets=USER_FREQ_PRESETS):
    """写入全历史及常用周期（30/90/365 天）的用户下单次数分布快照（先DDL归还 -> 无连接计算 -> 单事务批量写入）。"""
    targets = [("all", None, None)]
    seen = {"all"}
    for d in presets:
        s, e = _resolve_range(d, None, None)
        sk = _user_freq_scope_key("period", s, e)
        if sk not in seen:
            seen.add(sk)
            targets.append(("period", s, e))

    # 仅在表不存在时建表（MySQL 5.6 频繁 DDL 会触发元数据锁，避免每次定时任务都跑 CREATE TABLE）
    try:
        _query(f"SELECT 1 FROM {USER_FREQ_SNAPSHOT_TABLE} LIMIT 1")
    except Exception as ex:
        if not _is_missing_table_error(ex):
            raise
        ddl_conn = _conn()
        try:
            with ddl_conn.cursor() as cur:
                cur.execute(f"""
                    CREATE TABLE IF NOT EXISTS `{USER_FREQ_SNAPSHOT_TABLE}` (
                      `scope_key`   VARCHAR(48)    NOT NULL COMMENT '范围键：all 或 p:YYYY-MM-DD:YYYY-MM-DD',
                      `sort_order`  INT            NOT NULL COMMENT '档位排序 1-7',
                      `bucket`      VARCHAR(24)    NOT NULL COMMENT '下单次数档位：1次/2次/3次/4次/5次/6-10次/10次以上',
                      `users`       INT            NOT NULL DEFAULT 0 COMMENT '去重下单用户数',
                      `orders`      INT            NOT NULL DEFAULT 0 COMMENT '订单数合计',
                      `gmv`         DECIMAL(16, 2) NOT NULL DEFAULT 0.00 COMMENT '实收金额合计(receipt)',
                      `total_users` INT            NOT NULL DEFAULT 0 COMMENT '全历史累计总用户数（首单表计数）',
                      `updated_at`  DATETIME       NOT NULL COMMENT '快照写入时间',
                      PRIMARY KEY (`scope_key`, `sort_order`)
                    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='运营统计-用户下单次数分布快照'
                """)
            ddl_conn.commit()
        finally:
            ddl_conn.close()

    computed = []
    for scope, s, e in targets:
        res = _user_order_frequency_live(scope, s, e)
        sk = _user_freq_scope_key(scope, s, e)
        computed.append((sk, res))

    conn = _conn()
    try:
        with conn.cursor() as cur:
            for sk, res in computed:
                cur.execute(f"DELETE FROM {USER_FREQ_SNAPSHOT_TABLE} WHERE scope_key = %s", (sk,))
                for b in res["buckets"]:
                    cur.execute(f"""
                        INSERT INTO {USER_FREQ_SNAPSHOT_TABLE}
                          (scope_key, sort_order, bucket, users, orders, gmv, total_users, updated_at)
                        VALUES (%s, %s, %s, %s, %s, %s, %s, NOW())
                    """, (sk, b["sort_order"], b["bucket"], b["users"], b["orders"], b["gmv"], res["total_users"]))
        conn.commit()
    finally:
        conn.close()
    clear_cache()
    return len(computed)


def get_user_order_frequency(days=365, start=None, end=None, scope="period"):
    """获取用户下单次数分布（优先读快照表实现秒开，未命中回退实时聚合）。"""
    norm_scope = "all" if str(scope or "").strip().lower() == "all" else "period"
    if norm_scope == "all":
        s, e = None, None
        cache_key = "user_freq:all"
    else:
        days = max(1, min(int(days), 1095))
        s, e = _resolve_range(days, start, end)
        cache_key = f"user_freq:p:{s}:{e}"

    def compute():
        snap = _user_order_frequency_snapshot_read(norm_scope, s, e)
        if snap is not None:
            return snap
        return _user_order_frequency_live(norm_scope, s, e)

    def ttl_of(res):
        return 60 if isinstance(res, dict) and res.get("stale") else TTL_HEAVY

    return _cache(cache_key, ttl_of, compute)


# ==============================================================================
# 七、区域分析
# ==============================================================================
def _province_ranking(start, end):
    rows = _query("""
        SELECT province_id,
               COALESCE(MAX(province_name), '') AS province_name,
               SUM(orders) AS orders,
               SUM(gmv) AS gmv
        FROM qrzd_stats_region_daily
        WHERE stat_date BETWEEN %s AND %s
          AND province_id <> 0
        GROUP BY province_id
        ORDER BY gmv DESC
    """, (start, end))
    total = sum(float(r["gmv"] or 0) for r in rows) or 1
    return [{
        "province_id": r["province_id"],
        "province_name": r["province_name"] or "",
        "orders": _num(r["orders"]),
        "gmv": _num(r["gmv"]),
        "share": round(float(r["gmv"] or 0) / total * 100, 1),
    } for r in rows]


def get_region_analytics(days=90, start=None, end=None):
    days = max(1, min(int(days), 1095))
    start, end = _resolve_range(days, start, end)
    span = (end - start).days + 1

    def top_cities():
        rows = _query("""
            SELECT city_id,
                   COALESCE(MAX(city_name), '') AS city_name,
                   COALESCE(MAX(province_name), '') AS province_name,
                   SUM(orders) AS orders,
                   SUM(gmv) AS gmv
            FROM qrzd_stats_region_daily
            WHERE stat_date BETWEEN %s AND %s
              AND city_id <> 0
            GROUP BY city_id
            ORDER BY gmv DESC
            LIMIT 15
        """, (start, end))
        return [{
            "city_id": r["city_id"], "city_name": r["city_name"] or "",
            "province_name": r["province_name"] or "",
            "orders": _num(r["orders"]), "gmv": _num(r["gmv"])
        } for r in rows]

    ttl = TTL_TODAY if end >= date.today() else TTL_HISTORY
    provinces = _cache(f"province_rank:{start}:{end}", ttl, lambda: _province_ranking(start, end))
    return {
        "period": {"days": span, "start": start.isoformat(), "end": end.isoformat()},
        "provinces": provinces,
        "top_cities": _cache(f"top_cities:{start}:{end}", ttl, top_cities),
        "province_count": len(provinces),
        "data_as_of": (date.today() - timedelta(days=1)).isoformat(),
        "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }


def get_region_cities(province_id, days=90, start=None, end=None):
    days = max(1, min(int(days), 1095))
    start, end = _resolve_range(days, start, end)

    def compute():
        rows = _query("""
            SELECT city_id,
                   COALESCE(MAX(city_name), '') AS city_name,
                   SUM(orders) AS orders,
                   SUM(gmv) AS gmv
            FROM qrzd_stats_region_daily
            WHERE stat_date BETWEEN %s AND %s
              AND province_id = %s
              AND city_id <> 0
            GROUP BY city_id
            ORDER BY gmv DESC
        """, (start, end, int(province_id)))
        return [{
            "city_id": r["city_id"], "city_name": r["city_name"] or "",
            "orders": _num(r["orders"]), "gmv": _num(r["gmv"])
        } for r in rows]

    ttl = TTL_TODAY if end >= date.today() else TTL_HISTORY
    return _cache(f"province_cities:{province_id}:{start}:{end}", ttl, compute)


# ==============================================================================
# 八、渠道与质量
# ==============================================================================
def get_channel_analytics(days=90, start=None, end=None):
    days = max(1, min(int(days), 1095))
    start, end = _resolve_range(days, start, end)
    span = (end - start).days + 1

    def channels():
        rows = _query("""
            SELECT channel, SUM(orders) AS orders, SUM(gmv) AS gmv
            FROM qrzd_stats_daily
            WHERE channel IN (1, 2) AND stat_date BETWEEN %s AND %s
            GROUP BY channel
        """, (start, end))
        names = {1: "农行支付", 2: "连连支付"}
        total_orders = sum(float(r["orders"] or 0) for r in rows)
        total_gmv = sum(float(r["gmv"] or 0) for r in rows)
        out = [{
            "channel": r["channel"],
            "name": names.get(r["channel"], f"渠道{r['channel']}"),
            "orders": _num(r["orders"]),
            "gmv": _num(r["gmv"]),
            "share_orders": round(float(r["orders"] or 0) / total_orders * 100, 1) if total_orders > 0 else 0.0,
            "share_gmv": round(float(r["gmv"] or 0) / total_gmv * 100, 1) if total_gmv > 0 else 0.0,
            "aov": round(float(r["gmv"] or 0) / float(r["orders"] or 0), 2) if float(r["orders"] or 0) > 0 else 0.0,
        } for r in rows]
        out.sort(key=lambda x: x["orders"], reverse=True)
        return out

    def refund_trend():
        rows = _query("""
            SELECT stat_date,
                   SUM(orders) AS orders,
                   SUM(refund_orders) AS refund_orders,
                   SUM(refund_amount) AS refund_amount
            FROM qrzd_stats_daily
            WHERE channel = 0 AND stat_date BETWEEN %s AND %s
            GROUP BY stat_date
            ORDER BY stat_date
        """, (start, end))
        return [{
            "date": r["stat_date"].strftime("%Y-%m-%d") if hasattr(r["stat_date"], "strftime") else str(r["stat_date"]),
            "orders": _num(r["orders"]),
            "refund_orders": _num(r["refund_orders"]),
            "refund_amount": _num(r["refund_amount"]),
            "refund_rate": round(float(r["refund_orders"] or 0) / float(r["orders"] or 0) * 100, 2) if float(r["orders"] or 0) > 0 else 0.0,
        } for r in rows]

    def refund_summary():
        r = _one("""
            SELECT COALESCE(SUM(orders), 0) AS orders,
                   COALESCE(SUM(refund_orders), 0) AS refund_orders,
                   COALESCE(SUM(refund_amount), 0) AS refund_amount
            FROM qrzd_stats_daily
            WHERE channel = 0 AND stat_date BETWEEN %s AND %s
        """, (start, end))
        orders = _num(r.get("orders"))
        ro = _num(r.get("refund_orders"))
        return {
            "orders": orders,
            "refund_orders": ro,
            "refund_amount": _num(r.get("refund_amount")),
            "refund_rate": round(ro / orders * 100, 2) if orders else 0,
        }

    ttl = TTL_TODAY if end >= date.today() else TTL_HISTORY
    return {
        "period": {"days": span, "start": start.isoformat(), "end": end.isoformat()},
        "channels": _cache(f"channel_compare:{start}:{end}", ttl, channels),
        "refund_trend": _cache(f"refund_trend:{start}:{end}", ttl, refund_trend),
        "refund_summary": _cache(f"refund_summary:{start}:{end}", ttl, refund_summary),
        "data_as_of": (date.today() - timedelta(days=1)).isoformat(),
        "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }


# ==============================================================================
# 九、深色运营大屏（综合数据）
# ==============================================================================
def get_screen_data():
    def build():
        today = date.today()
        start90 = today - timedelta(days=89)
        return {
            "overview": get_overview(),
            "trend": get_trend(30, "day"),
            "channels": get_channel_distribution(),
            "heatmap": _cache("monthly_heatmap", TTL_HISTORY, _monthly_heatmap),
            "top_merchants": get_top_merchants(6),
            "top_packs": _cache(f"packs:{start90}:{today}:6", TTL_SCREEN, lambda: _pack_ranking(start90, today, 6)),
            "provinces": _cache(f"screen_province_rank:{start90}:{today}", TTL_SCREEN, lambda: _province_ranking(start90, today))[:8],
            "hourly": get_hourly_distribution(),
            "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }

    return _cache("screen_data", TTL_SCREEN, build)


# ==============================================================================
# 六、订阅期满续订（账号 uid 口径）
#   - 到期批次 = 有效订单中存在 provide_end_time 的账号，按 到期月 归批
#   - 续订     = 该账号在本批最后下单之后、且不晚于 到期日 + 90 天内又有有效订单
#   - 说明: child_id 在 2025 年后基本每单唯一，不作为续订标识，统一用 uid
# ==============================================================================
SUB_RENEW_WINDOW_DAYS = 90
_CHANNEL_NAMES = {1: "农行支付", 2: "连连支付"}


def _month_end(m_str):
    y, m = int(m_str[:4]), int(m_str[5:7])
    nxt = date(y + 1, 1, 1) if m == 12 else date(y, m + 1, 1)
    return nxt - timedelta(days=1)


def _sub_mature(m_str):
    """到期后 90 天续订窗口是否已走完（走完的批次续订率才最终确定）"""
    return date.today() > _month_end(m_str) + timedelta(days=SUB_RENEW_WINDOW_DAYS)


def _term_of_month(m_str):
    y, m = int(m_str[:4]), int(m_str[5:7])
    if 2 <= m <= 7:
        return f"{y}年春季学期"
    if m == 1:
        return f"{y - 1}年秋季学期"
    return f"{y}年秋季学期"


def _rate(a, b):
    return round(a / b * 100, 2) if b else 0


def _mask_mobile(v):
    """手机号脱敏（幂等，防止明文 11 位连续数字泄漏）。"""
    s = str(v or "").strip()
    if not s or "****" in s:
        return s if s else "****"
    if len(s) < 7:
        return "****"
    masked = re.sub(r'\d{11,}', lambda m: m.group(0)[:3] + '****' + m.group(0)[-4:], s)
    if masked != s:
        return masked
    return s[:3] + "****" + s[-4:]


def get_subscription_analytics(days=365, start=None, end=None):
    """订阅续订分析：按到期月 / 年级 / 学校聚合。"""
    days = max(1, min(int(days), 1095))
    start, end = _resolve_range(days, start, end)
    s_m, e_m = start.strftime("%Y-%m"), end.strftime("%Y-%m")

    def compute():
        rows = _query("""
            SELECT expire_month,
                   COALESCE(SUM(expired_users), 0) AS expired_users,
                   COALESCE(SUM(renewed_users), 0) AS renewed_users
            FROM qrzd_stats_subscription
            WHERE expire_month >= %s AND expire_month <= %s
            GROUP BY expire_month
            ORDER BY expire_month
        """, (s_m, e_m))
        monthly = []
        for r in rows:
            ex, rn = _num(r["expired_users"]), _num(r["renewed_users"])
            monthly.append({
                "month": r["expire_month"],
                "term": _term_of_month(r["expire_month"]),
                "expired_users": ex,
                "renewed_users": rn,
                "renewal_rate": _rate(rn, ex),
                "mature": _sub_mature(r["expire_month"]),
            })

        mature = [m for m in monthly if m["mature"]]
        total_ex = sum(m["expired_users"] for m in monthly)
        total_rn = sum(m["renewed_users"] for m in monthly)
        mat_ex = sum(m["expired_users"] for m in mature)
        mat_rn = sum(m["renewed_users"] for m in mature)

        g_rows = _query("""
            SELECT grade_name,
                   COALESCE(SUM(expired_users), 0) AS expired_users,
                   COALESCE(SUM(renewed_users), 0) AS renewed_users
            FROM qrzd_stats_subscription
            WHERE expire_month >= %s AND expire_month <= %s
            GROUP BY grade_name
            ORDER BY expired_users DESC
            LIMIT 15
        """, (s_m, e_m))
        by_grade = [{
            "grade_name": r["grade_name"] or "未填写",
            "expired_users": _num(r["expired_users"]),
            "renewed_users": _num(r["renewed_users"]),
            "renewal_rate": _rate(_num(r["renewed_users"]), _num(r["expired_users"])),
        } for r in g_rows if _num(r["expired_users"]) > 0]

        sc_rows = _query("""
            SELECT d.school_id,
                   s.name AS school_name, s.province_name, s.city_name,
                   SUM(d.expired_users) AS expired_users,
                   SUM(d.renewed_users) AS renewed_users
            FROM qrzd_stats_subscription d
            LEFT JOIN qrzd_school s ON s.id = d.school_id
            WHERE d.expire_month >= %s AND d.expire_month <= %s
            GROUP BY d.school_id, s.name, s.province_name, s.city_name
            ORDER BY expired_users DESC
            LIMIT 15
        """, (s_m, e_m))
        by_school = [{
            "school_id": r["school_id"],
            "school_name": r["school_name"] or (f"学校#{r['school_id']}" if r.get("school_id") else "未知学校"),
            "province_name": r["province_name"] or "",
            "city_name": r["city_name"] or "",
            "expired_users": _num(r["expired_users"]),
            "renewed_users": _num(r["renewed_users"]),
            "renewal_rate": _rate(_num(r["renewed_users"]), _num(r["expired_users"])),
        } for r in sc_rows if _num(r["expired_users"]) > 0]

        tm_rows = _query("""
            SELECT bucket, COALESCE(SUM(users), 0) AS users
            FROM qrzd_stats_subscription_timing
            WHERE expire_month >= %s AND expire_month <= %s
            GROUP BY bucket
        """, (s_m, e_m))
        tmap = {0: "期满前（提前续订）", 1: "期满后1-30天", 2: "期满后31-60天", 3: "期满后61-90天"}
        tm_total = sum(_num(r["users"]) for r in tm_rows)
        timing = sorted([{
            "bucket": r["bucket"],
            "label": tmap.get(r["bucket"], f"分桶{r['bucket']}"),
            "users": _num(r["users"]),
            "share": _rate(_num(r["users"]), tm_total),
        } for r in tm_rows], key=lambda x: (x["bucket"] is None, x["bucket"] if x["bucket"] is not None else 0))

        return {
            "period": {"days": (end - start).days + 1, "start": start.isoformat(), "end": end.isoformat()},
            "window_days": SUB_RENEW_WINDOW_DAYS,
            "summary": {
                "expired_users": total_ex,
                "renewed_users": total_rn,
                "renewal_rate": _rate(total_rn, total_ex),
                "mature_expired_users": mat_ex,
                "mature_renewed_users": mat_rn,
                "mature_renewal_rate": _rate(mat_rn, mat_ex),
                "mature_month_count": len(mature),
                "immature_month_count": len(monthly) - len(mature),
            },
            "monthly": monthly,
            "by_grade": by_grade,
            "by_school": by_school,
            "timing": timing,
            "data_as_of": (date.today() - timedelta(days=1)).isoformat(),
            "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }

    ttl = TTL_TODAY if end >= date.today() else TTL_HISTORY
    return _cache(f"sub_ana:{start}:{end}", ttl, compute)


def get_unrenewed_accounts(month, limit=200):
    """某到期批次（YYYY-MM）中未续订的账号名单（手机号脱敏，取前 limit 条）。"""
    m_str = _parse_month_param(month)
    m0 = date.fromisoformat(m_str + "-01")
    limit = max(1, min(int(limit), 5000))
    nxt = date(m0.year + 1, 1, 1) if m0.month == 12 else date(m0.year, m0.month + 1, 1)

    def compute():
        rows = _query(f"""
            SELECT e.uid, e.school_id, e.grade_name, e.expire_end,
                   e.mobile, s.name AS school_name, s.province_name, s.city_name
            FROM (
              SELECT uid,
                     MAX(provide_end_time)         AS expire_end,
                     MAX(created_at)               AS last_created,
                     MAX(school_id)                AS school_id,
                     COALESCE(MAX(grade_name), '') AS grade_name,
                     COALESCE(NULLIF(MAX(child_mobile), ''), MAX(consignee_mobile)) AS mobile
              FROM qrzd_trade
              WHERE status = 0
                AND trade_status IN {STATUS_SQL}
                AND provide_end_time IS NOT NULL
                AND uid IS NOT NULL
                AND provide_end_time >= %s
                AND provide_end_time <  %s
              GROUP BY uid
            ) e
            LEFT JOIN qrzd_school s ON s.id = e.school_id
            WHERE NOT EXISTS (
              SELECT 1 FROM qrzd_trade r
              WHERE r.uid = e.uid
                AND r.status = 0
                AND r.trade_status IN {STATUS_SQL}
                AND r.created_at > e.last_created
                AND r.created_at <= DATE_ADD(e.expire_end, INTERVAL {SUB_RENEW_WINDOW_DAYS} DAY)
            )
            ORDER BY e.expire_end ASC, e.uid ASC
            LIMIT %s
        """, (m0.isoformat(), nxt.isoformat(), limit))
        out = []
        for r in rows:
            out.append({
                "uid": r["uid"],
                "school_id": r["school_id"],
                "school_name": r["school_name"] or (f"学校#{r['school_id']}" if r.get("school_id") else "未知学校"),
                "province_name": r["province_name"] or "",
                "city_name": r["city_name"] or "",
                "grade_name": r["grade_name"] or "",
                "expire_end": r["expire_end"].strftime("%Y-%m-%d") if hasattr(r["expire_end"], "strftime") else str(r["expire_end"])[:10],
                "mobile": _mask_mobile(r["mobile"]),
            })
        return {
            "month": m_str,
            "mature": _sub_mature(m_str),
            "window_days": SUB_RENEW_WINDOW_DAYS,
            "limit": limit,
            "count": len(out),
            "rows": out,
        }

    return _cache(f"unrenewed:{m_str}:{limit}", TTL_HEAVY, compute)


# ==============================================================================
# 七、支付转化漏斗（下单口径）
# ==============================================================================
def get_pay_analytics(days=90, start=None, end=None):
    """支付转化：KPI / 日趋势 / 分渠道（宽表 qrzd_stats_pay_funnel）。"""
    days = max(1, min(int(days), 1095))
    start, end = _resolve_range(days, start, end)

    def compute():
        t_rows = _query("""
            SELECT stat_date, orders_total, orders_paid, orders_unpaid, gmv_paid, avg_pay_minutes
            FROM qrzd_stats_pay_funnel
            WHERE channel = 0 AND stat_date BETWEEN %s AND %s
            ORDER BY stat_date
        """, (start, end))
        trend = []
        for r in t_rows:
            tot, paid, unpaid = _num(r["orders_total"]), _num(r["orders_paid"]), _num(r["orders_unpaid"])
            trend.append({
                "date": r["stat_date"].strftime("%Y-%m-%d") if hasattr(r["stat_date"], "strftime") else str(r["stat_date"]),
                "orders_total": tot,
                "orders_paid": paid,
                "orders_unpaid": unpaid,
                "conv_rate": _rate(paid, tot),
                "gmv_paid": _num(r["gmv_paid"]),
            })
        tot = sum(x["orders_total"] for x in trend)
        paid = sum(x["orders_paid"] for x in trend)
        unpaid = sum(x["orders_unpaid"] for x in trend)
        gmv = sum(x["gmv_paid"] for x in trend)
        wsum, wcnt = 0.0, 0
        for r in t_rows:
            m, p = r.get("avg_pay_minutes"), _num(r["orders_paid"])
            if m is not None and p:
                wsum += float(m) * p
                wcnt += p
        avg_min = round(wsum / wcnt, 2) if wcnt else None

        c_rows = _query("""
            SELECT channel,
                   COALESCE(SUM(orders_total), 0)  AS orders_total,
                   COALESCE(SUM(orders_paid), 0)   AS orders_paid,
                   COALESCE(SUM(orders_unpaid), 0) AS orders_unpaid,
                   COALESCE(SUM(gmv_paid), 0)      AS gmv_paid
            FROM qrzd_stats_pay_funnel
            WHERE channel IN (1, 2) AND stat_date BETWEEN %s AND %s
            GROUP BY channel
        """, (start, end))
        channels = []
        for r in c_rows:
            c_tot, c_paid, c_unpaid = _num(r["orders_total"]), _num(r["orders_paid"]), _num(r["orders_unpaid"])
            channels.append({
                "channel": r["channel"],
                "name": _CHANNEL_NAMES.get(r["channel"], f"渠道{r['channel']}"),
                "orders_total": c_tot,
                "orders_paid": c_paid,
                "orders_unpaid": c_unpaid,
                "conv_rate": _rate(c_paid, c_tot),
                "gmv_paid": _num(r["gmv_paid"]),
                "share_orders": _rate(c_tot, tot),
            })
        channels.sort(key=lambda x: x["orders_total"], reverse=True)

        return {
            "period": {"days": (end - start).days + 1, "start": start.isoformat(), "end": end.isoformat()},
            "summary": {
                "orders_total": tot,
                "orders_paid": paid,
                "orders_unpaid": unpaid,
                "conv_rate": _rate(paid, tot),
                "gmv_paid": round(gmv, 2),
                "avg_pay_minutes": avg_min,
            },
            "channels": channels,
            "trend": trend,
            "data_as_of": (date.today() - timedelta(days=1)).isoformat(),
            "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }

    ttl = TTL_TODAY if end >= date.today() else TTL_HISTORY
    return _cache(f"pay_ana:{start}:{end}", ttl, compute)


def get_unpaid_orders(days=90, start=None, end=None, limit=30):
    """未支付订单名单（手机号脱敏），按时间倒序，取前 limit 条。"""
    days = max(1, min(int(days), 1095))
    start, end = _resolve_range(days, start, end)
    limit = max(1, min(int(limit), 5000))

    def compute():
        s_dt = start.strftime("%Y-%m-%d 00:00:00")
        e_dt = (end + timedelta(days=1)).strftime("%Y-%m-%d 00:00:00")
        rows = _query("""
            SELECT t.no, t.created_at, t.total_fee, t.payment_channel, t.grade_name,
                   t.school_id, s.name AS school_name, p.title AS pack_title,
                   t.child_mobile, t.consignee_mobile
            FROM qrzd_trade t
            LEFT JOIN qrzd_school s ON s.id = t.school_id
            LEFT JOIN qrzd_item_pack p ON p.id = t.item_pack_id
            WHERE t.status = 0
              AND t.pay_status = 1
              AND t.created_at >= %s
              AND t.created_at <  %s
            ORDER BY t.created_at DESC
            LIMIT %s
        """, (s_dt, e_dt, limit))
        out = []
        for r in rows:
            out.append({
                "order_no": r["no"],
                "created_at": r["created_at"].strftime("%Y-%m-%d %H:%M:%S") if hasattr(r["created_at"], "strftime") else str(r["created_at"]),
                "amount": _num(r["total_fee"]),
                "channel": _CHANNEL_NAMES.get(r["payment_channel"], "—"),
                "school_name": r["school_name"] or "",
                "grade_name": r["grade_name"] or "",
                "pack_title": r["pack_title"] or "",
                "mobile": _mask_mobile(r["child_mobile"] or r["consignee_mobile"]),
            })
        return {"limit": limit, "count": len(out), "rows": out}

    ttl = TTL_TODAY if end >= date.today() else TTL_HISTORY
    return _cache(f"unpaid:{start}:{end}:{limit}", ttl, compute)


# ==============================================================================
# 八、学校维度（学校日宽表 + qrzd_school）
# ==============================================================================
def get_school_analytics(days=90, start=None, end=None, limit=20):
    days = max(1, min(int(days), 1095))
    start, end = _resolve_range(days, start, end)
    limit = max(1, min(int(limit), 50))

    def compute():
        tot = _one("""
            SELECT COUNT(DISTINCT d.school_id)        AS schools_with_orders,
                   COALESCE(SUM(d.orders), 0)         AS orders,
                   COALESCE(SUM(d.gmv), 0)            AS gmv,
                   COALESCE(SUM(d.refund_orders), 0)  AS refund_orders,
                   COALESCE(SUM(d.refund_amount), 0)  AS refund_amount
            FROM qrzd_stats_school_daily d
            WHERE d.stat_date BETWEEN %s AND %s
        """, (start, end))
        total_schools = _num(_cache("school_total", TTL_HISTORY, lambda: _one(
            "SELECT COUNT(DISTINCT school_id) AS c FROM qrzd_stats_school_daily").get("c")))

        raw = _query("""
            SELECT d.school_id, s.name AS school_name,
                   s.province_name, s.city_name, s.promotion_type,
                   SUM(d.orders)         AS orders,
                   SUM(d.gmv)            AS gmv,
                   SUM(d.refund_orders)  AS refund_orders,
                   SUM(d.refund_amount)  AS refund_amount
            FROM qrzd_stats_school_daily d
            LEFT JOIN qrzd_school s ON s.id = d.school_id
            WHERE d.stat_date BETWEEN %s AND %s
            GROUP BY d.school_id, s.name, s.province_name, s.city_name, s.promotion_type
            ORDER BY gmv DESC
            LIMIT %s
        """, (start, end, limit))
        total_gmv = _num(tot.get("gmv"))
        schools = []
        for i, r in enumerate(raw):
            g = _num(r["gmv"])
            o = _num(r["orders"])
            schools.append({
                "rank": i + 1,
                "school_id": r["school_id"],
                "school_name": r["school_name"] or (f"学校#{r['school_id']}" if r.get("school_id") else "未知学校"),
                "province_name": r["province_name"] or "",
                "city_name": r["city_name"] or "",
                "orders": o,
                "gmv": round(g, 2),
                "share_gmv": _rate(g, total_gmv),
                "refund_orders": _num(r["refund_orders"]),
                "refund_rate": _rate(_num(r["refund_orders"]), o),
            })
        schools_total_n = _num(tot.get("schools_with_orders"))
        orders = _num(tot.get("orders"))
        return {
            "period": {"days": (end - start).days + 1, "start": start.isoformat(), "end": end.isoformat()},
            "summary": {
                "schools_with_orders": schools_total_n,
                "total_schools": total_schools,
                "coverage_rate": _rate(schools_total_n, total_schools),
                "orders": orders,
                "gmv": round(total_gmv, 2),
                "avg_gmv_per_school": round(total_gmv / schools_total_n, 2) if schools_total_n else 0,
                "refund_orders": _num(tot.get("refund_orders")),
                "refund_rate": _rate(_num(tot.get("refund_orders")), orders),
            },
            "schools": schools,
            "data_as_of": (date.today() - timedelta(days=1)).isoformat(),
            "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }

    ttl = TTL_TODAY if end >= date.today() else TTL_HISTORY
    return _cache(f"school_ana:{start}:{end}:{limit}", ttl, compute)


class SchoolNotFoundError(LookupError):
    """单校档案查询目标不存在（与参数非法 ValueError 区分，路由映射 404）。"""


def get_school_detail(school_id, days=90, start=None, end=None):
    """单校档案：汇总 + 日趋势 + 年级结构。"""
    days = max(1, min(int(days), 1095))
    start, end = _resolve_range(days, start, end)
    school_id = int(school_id)

    def compute():
        info = _one("""
            SELECT id, name, name_short, province_name, city_name, region_name,
                   promotion_type, promotion_space
            FROM qrzd_school WHERE id = %s
        """, (school_id,))
        if not info:
            raise SchoolNotFoundError(f"学校不存在: {school_id}")
        tot = _one("""
            SELECT COALESCE(SUM(orders), 0)        AS orders,
                   COALESCE(SUM(gmv), 0)           AS gmv,
                   COALESCE(SUM(refund_orders), 0) AS refund_orders
            FROM qrzd_stats_school_daily
            WHERE school_id = %s AND stat_date BETWEEN %s AND %s
        """, (school_id, start, end))
        t_rows = _query("""
            SELECT stat_date, orders, gmv
            FROM qrzd_stats_school_daily
            WHERE school_id = %s AND stat_date BETWEEN %s AND %s
            ORDER BY stat_date
        """, (school_id, start, end))
        trend = [{
            "date": r["stat_date"].strftime("%Y-%m-%d") if hasattr(r["stat_date"], "strftime") else str(r["stat_date"]),
            "orders": _num(r["orders"]),
            "gmv": _num(r["gmv"]),
        } for r in t_rows]

        s_dt = start.strftime("%Y-%m-%d 00:00:00")
        e_dt = (end + timedelta(days=1)).strftime("%Y-%m-%d 00:00:00")
        acc = _one(f"""
            SELECT COUNT(DISTINCT uid) AS accounts
            FROM qrzd_trade
            WHERE school_id = %s AND status = 0
              AND trade_status IN {STATUS_SQL}
              AND created_at >= %s AND created_at < %s
        """, (school_id, s_dt, e_dt))
        g_rows = _query(f"""
            SELECT COALESCE(grade_name, '') AS grade_name,
                   COUNT(*)                 AS orders,
                   COALESCE(SUM(receipt), 0) AS gmv,
                   COUNT(DISTINCT uid)      AS accounts
            FROM qrzd_trade
            WHERE school_id = %s AND status = 0
              AND trade_status IN {STATUS_SQL}
              AND created_at >= %s AND created_at < %s
            GROUP BY COALESCE(grade_name, '')
            ORDER BY orders DESC
            LIMIT 12
        """, (school_id, s_dt, e_dt))
        grades = [{
            "grade_name": r["grade_name"] or "未填写",
            "orders": _num(r["orders"]),
            "gmv": round(_num(r["gmv"]), 2),
            "accounts": _num(r["accounts"]),
        } for r in g_rows]

        orders = _num(tot.get("orders"))
        gmv = _num(tot.get("gmv"))
        return {
            "school": {
                "school_id": school_id,
                "school_name": info.get("name") or f"学校#{school_id}",
                "province_name": info.get("province_name") or "",
                "city_name": info.get("city_name") or "",
                "region_name": info.get("region_name") or "",
                "promotion_type": info.get("promotion_type") or "",
            },
            "period": {"days": (end - start).days + 1, "start": start.isoformat(), "end": end.isoformat()},
            "summary": {
                "orders": orders,
                "gmv": round(gmv, 2),
                "accounts": _num(acc.get("accounts")),
                "refund_orders": _num(tot.get("refund_orders")),
                "refund_rate": _rate(_num(tot.get("refund_orders")), orders),
                "aov": round(gmv / orders, 2) if orders else 0,
            },
            "trend": trend,
            "grades": grades,
            "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }

    return _cache(f"school_detail:{school_id}:{start}:{end}", TTL_TODAY if end >= date.today() else TTL_HISTORY, compute)


# ==============================================================================
# 九、销量预测 / 目标管理 / 预警中心 / RFM 分层（P1 / P2）
# ==============================================================================
def get_forecast(months=3):
    """未来 N 个月销量预测：季节性同比外推（去年同期 × 近 3 个完整月同比增长）。"""
    months = max(1, min(int(months), 6))

    def compute():
        rows = _query("""
            SELECT DATE_FORMAT(stat_date, '%Y-%m') AS m,
                   SUM(orders) AS orders,
                   SUM(gmv)    AS gmv
            FROM qrzd_stats_daily
            WHERE channel = 0
            GROUP BY DATE_FORMAT(stat_date, '%Y-%m')
            ORDER BY m
        """)
        hist = [{"month": r["m"], "orders": _num(r["orders"]), "gmv": float(_num(r["gmv"]))} for r in rows]
        today = date.today()
        cur_m = today.strftime("%Y-%m")
        full = [h for h in hist if h["month"] < cur_m]
        by_month = {h["month"]: h for h in full}

        def prev_year_month(m_str):
            return f"{int(m_str[:4]) - 1:04d}-{m_str[5:7]}"

        factor_o, factor_g = 1.0, 1.0
        if len(full) >= 3:
            last3 = full[-3:]
            prev = [by_month.get(prev_year_month(x["month"])) for x in last3]
            if all(prev):
                po = sum(x["orders"] for x in prev)
                pg = sum(x["gmv"] for x in prev)
                if po and po >= 10:
                    factor_o = max(0.2, min(5.0, sum(x["orders"] for x in last3) / po))
                if pg and pg >= 100:
                    factor_g = max(0.2, min(5.0, sum(x["gmv"] for x in last3) / pg))

        forecasts = []
        y, m = today.year, today.month
        for _ in range(months):
            m += 1
            if m > 12:
                m = 1
                y += 1
            fm = f"{y:04d}-{m:02d}"
            base = by_month.get(prev_year_month(fm))
            if base:
                fo = int(round(base["orders"] * factor_o))
                fg = round(base["gmv"] * factor_g, 2)
                basis = f"去年同期({prev_year_month(fm)}) × 同比系数(订单 {factor_o:.2f} / GMV {factor_g:.2f})"
            else:
                r3 = full[-3:] if full else []
                fo = int(round(sum(x["orders"] for x in r3) / len(r3))) if r3 else 0
                fg = round(sum(x["gmv"] for x in r3) / len(r3), 2) if r3 else 0
                basis = "无去年同期数据，按近3个月均值估算"
            forecasts.append({
                "month": fm,
                "orders": fo,
                "gmv": round(fg, 2),
                "base_month": prev_year_month(fm) if base else None,
                "base_orders": base["orders"] if base else None,
                "basis": basis,
            })

        return {
            "method": "季节性同比外推：去年同期值 × 近 3 个完整月同比",
            "yoy_orders_pct": round((factor_o - 1) * 100, 1),
            "yoy_gmv_pct": round((factor_g - 1) * 100, 1),
            "history": full[-6:],
            "forecast": forecasts,
            "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }

    return _cache(f"forecast:{months}:{date.today()}", TTL_HISTORY, compute)


_MONTH_RE = re.compile(r"^[0-9]{4}-(0[1-9]|1[0-2])$")
# 目标值上限：与 MySQL DECIMAL 精度匹配，避免超限值落库溢出
TARGET_VALUE_LIMITS = {"orders": 10 ** 9, "gmv": 10 ** 12}


def _parse_month_param(m):
    """严格校验 YYYY-MM（拒绝尾部脏字符与非法月份），返回规范化月份字符串。"""
    s = str(m or "").strip()
    if not _MONTH_RE.match(s):
        raise ValueError("month 参数格式应为 YYYY-MM")
    try:
        date.fromisoformat(s + "-01")
    except ValueError:
        raise ValueError("month 参数格式应为 YYYY-MM")
    return s


def _validate_target_value(metric, v):
    """目标值校验：拒绝 bool、非有限浮点（NaN/inf）、非正数、小数订单数与超限值。"""
    if isinstance(v, bool):
        raise ValueError("目标值不能为布尔值")
    try:
        fv = float(v)
    except (TypeError, ValueError):
        raise ValueError("目标值必须为数字")
    if not math.isfinite(fv):
        raise ValueError("目标值必须为有限数字")
    if fv <= 0:
        raise ValueError("目标值必须大于 0")
    if metric == "orders" and not fv.is_integer():
        raise ValueError("订单数目标值必须为整数")
    limit = TARGET_VALUE_LIMITS.get(metric, 10 ** 12)
    if fv > limit:
        raise ValueError(f"目标值超出上限（{metric} <= {limit}）")
    return fv


def _target_month_range(month=None):
    today = date.today()
    if month is not None:
        m_str = _parse_month_param(month)
        m0 = date.fromisoformat(m_str + "-01")
    else:
        m0 = today.replace(day=1)
    m_str = m0.strftime("%Y-%m")
    nxt = date(m0.year + 1, 1, 1) if m0.month == 12 else date(m0.year, m0.month + 1, 1)
    return today, m0, nxt, m_str


def get_target_progress(month=None):
    """目标完成情况：本月实际（至今日）vs 目标，含时间进度、缺口、线性预测。"""
    today, m0, nxt, m_str = _target_month_range(month)
    days_in_month = (nxt - m0).days
    is_current = (m_str == today.strftime("%Y-%m"))
    is_future = today < m0
    if is_future:
        end = m0 - timedelta(days=1)
        elapsed = 0
    else:
        end = min(today, nxt - timedelta(days=1))
        elapsed = (end - m0).days + 1

    def compute():
        trows = _query(
            "SELECT metric, target_value, updated_by, updated_at FROM qrzd_stats_target WHERE period_month = %s",
            (m_str,),
        )
        tmap = {r["metric"]: r for r in trows}
        act = {"orders": 0.0, "gmv": 0.0} if is_future else _summary(m0, end)

        def item(metric, actual, label):
            t = tmap.get(metric)
            tv = float(t["target_value"]) if t else 0.0
            comp = round(actual / tv * 100, 2) if tv else None
            gap = round(tv - actual, 2) if tv else None
            projected = round(actual / elapsed * days_in_month, 2) if elapsed > 0 else None
            ua = ""
            if t and t.get("updated_at"):
                ua = t["updated_at"].strftime("%Y-%m-%d %H:%M") if hasattr(t["updated_at"], "strftime") else str(t["updated_at"])
            return {
                "key": metric,
                "label": label,
                "actual": round(actual, 2),
                "target": round(tv, 2),
                "has_target": bool(t),
                "completion": comp,
                "gap": gap,
                "projected": projected,
                "updated_by": t["updated_by"] if t else "",
                "updated_at": ua,
            }

        return {
            "month": m_str,
            "is_current": is_current,
            "is_future": is_future,
            "days_in_month": days_in_month,
            "elapsed_days": elapsed,
            "time_progress": round(elapsed / days_in_month * 100, 2) if days_in_month else 0.0,
            "orders": item("orders", act["orders"], "订单数"),
            "gmv": item("gmv", act["gmv"], "GMV"),
            "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }

    return _cache(f"target:{m_str}:{end}", 120, compute)


def save_target(month, orders=None, gmv=None, username=""):
    """设置/更新某月目标（orders / gmv 至少一个）。"""
    _today, _m0, _nxt, m_str = _target_month_range(month)
    vals = []
    if orders is not None:
        vals.append(("orders", _validate_target_value("orders", orders)))
    if gmv is not None:
        vals.append(("gmv", _validate_target_value("gmv", gmv)))
    if not vals:
        raise ValueError("至少提供一个目标值（orders 或 gmv）")

    conn = _conn()
    try:
        cur = conn.cursor()
        for metric, v in vals:
            cur.execute(
                "INSERT INTO qrzd_stats_target (period_month, metric, target_value, updated_by, updated_at) "
                "VALUES (%s, %s, %s, %s, NOW()) "
                "ON DUPLICATE KEY UPDATE target_value = VALUES(target_value), "
                "updated_by = VALUES(updated_by), updated_at = NOW()",
                (m_str, metric, v, username or ""),
            )
        conn.commit()
    finally:
        conn.close()
    clear_cache()
    return get_target_progress(m_str)


def get_alerts():
    """预警中心：基于宽表 + 订阅 + 目标的规则预警（无需人工配置，10 分钟缓存）。"""

    def build():
        today = date.today()
        y = today - timedelta(days=1)
        alerts = []

        # 1) 昨日 GMV 异动：对比前 7 日均值
        rows = _query(
            "SELECT stat_date, orders, gmv FROM qrzd_stats_daily WHERE channel = 0 AND stat_date BETWEEN %s AND %s ORDER BY stat_date",
            (y - timedelta(days=7), y),
        )
        def _as_date(v):
            if isinstance(v, datetime):
                return v.date()
            if isinstance(v, date):
                return v
            return date.fromisoformat(str(v)[:10])

        yrow = next((r for r in rows if r.get("stat_date") and _as_date(r["stat_date"]) == y), None)
        prev = [r for r in rows if r.get("stat_date") and _as_date(r["stat_date"]) < y]
        if yrow and len(prev) >= 3:
            avg = sum(float(_num(r["gmv"])) for r in prev) / len(prev)
            if avg > 0:
                diff = (float(_num(yrow["gmv"])) - avg) / avg * 100
                if diff <= -30:
                    alerts.append({
                        "level": "danger", "category": "销售",
                        "title": f"昨日 GMV 较前7日均值下降 {abs(round(diff, 1))}%",
                        "detail": f"昨日 GMV ¥{int(_num(yrow['gmv'])):,}，前7日均值 ¥{int(avg):,}",
                        "link": "/business",
                    })
                elif diff >= 80:
                    alerts.append({
                        "level": "info", "category": "销售",
                        "title": f"昨日 GMV 较前7日均值增长 {round(diff, 1)}%",
                        "detail": f"昨日 GMV ¥{int(_num(yrow['gmv'])):,}，前7日均值 ¥{int(avg):,}",
                        "link": "/business",
                    })

        # 2) 支付转化率：近 7 日 vs 前 30 日
        r7 = _one(
            "SELECT SUM(orders_total) t, SUM(orders_paid) p FROM qrzd_stats_pay_funnel WHERE channel = 0 AND stat_date BETWEEN %s AND %s",
            (y - timedelta(days=6), y),
        )
        r30 = _one(
            "SELECT SUM(orders_total) t, SUM(orders_paid) p FROM qrzd_stats_pay_funnel WHERE channel = 0 AND stat_date BETWEEN %s AND %s",
            (y - timedelta(days=36), y - timedelta(days=7)),
        )
        t7, t30 = float(_num(r7.get("t"))), float(_num(r30.get("t")))
        if t7 and t30:
            c7 = float(_num(r7.get("p"))) / t7 * 100
            c30 = float(_num(r30.get("p"))) / t30 * 100
            if c7 < c30 - 1.5:
                alerts.append({
                    "level": "warn", "category": "支付",
                    "title": f"近7日支付转化率 {c7:.2f}%，低于前30日 {c30:.2f}%",
                    "detail": f"近7日下单 {int(t7):,} 单，未支付 {int(t7 - _num(r7.get('p'))):,} 单",
                    "link": "/pay",
                })

        # 3) 退款率异常：近 7 日 vs 前 90 日
        rr7 = _one(
            "SELECT SUM(orders) o, SUM(refund_orders) ro FROM qrzd_stats_daily WHERE channel = 0 AND stat_date BETWEEN %s AND %s",
            (y - timedelta(days=6), y),
        )
        rr90 = _one(
            "SELECT SUM(orders) o, SUM(refund_orders) ro FROM qrzd_stats_daily WHERE channel = 0 AND stat_date BETWEEN %s AND %s",
            (y - timedelta(days=96), y - timedelta(days=7)),
        )
        o7, o90 = float(_num(rr7.get("o"))), float(_num(rr90.get("o")))
        if o7 and o90:
            rate7 = float(_num(rr7.get("ro"))) / o7 * 100
            rate90 = float(_num(rr90.get("ro"))) / o90 * 100
            if rate7 > max(0.5, rate90 * 1.5):
                alerts.append({
                    "level": "warn", "category": "退款",
                    "title": f"近7日退款率 {rate7:.2f}%，明显高于前90日 {rate90:.2f}%",
                    "detail": f"近7日退款 {int(_num(rr7.get('ro'))):,} 单",
                    "link": "/channel",
                })

        # 4) 沉默商户：近 90 天 TOP20 商户中，近 30 天无订单
        top = _query(
            "SELECT merchant_no, MAX(merchant_name) AS name, SUM(gmv) AS gmv FROM qrzd_stats_merchant_daily "
            "WHERE stat_date BETWEEN %s AND %s GROUP BY merchant_no ORDER BY gmv DESC LIMIT 20",
            (today - timedelta(days=90), today - timedelta(days=31)),
        )
        active = {
            r["merchant_no"] for r in _query(
                "SELECT DISTINCT merchant_no FROM qrzd_stats_merchant_daily WHERE stat_date BETWEEN %s AND %s",
                (today - timedelta(days=30), y),
            )
        }
        silent = [r for r in top if r["merchant_no"] not in active]
        if silent:
            def _short_label(r):
                # 优先截断商户名、保留末尾「（渠道）」后缀，避免同名商户无法区分
                ch = merchant_channel(r["merchant_no"])
                base = (r["name"] or r["merchant_no"])
                if ch:
                    short = base[:12] + "…" if len(base) > 12 else base
                    return f"{short}（{CHANNEL_NAMES.get(ch, ch)}）"
                return base[:14]

            names = "、".join(_short_label(r) for r in silent[:3])
            alerts.append({
                "level": "warn", "category": "商户",
                "title": f"{len(silent)} 家近90天TOP商户近30天无订单",
                "detail": "含：" + names + (" 等" if len(silent) > 3 else ""),
                "link": "/silent_merchants",
            })

        # 5) 续订率低位：最近一个已成熟批次
        mrows = _query(
            "SELECT expire_month, SUM(expired_users) AS ex, SUM(renewed_users) AS rn "
            "FROM qrzd_stats_subscription GROUP BY expire_month ORDER BY expire_month DESC LIMIT 18"
        )
        lm = next((r for r in mrows if _num(r["ex"]) >= 1000 and _sub_mature(r["expire_month"])), None)
        if lm:
            rate = float(_num(lm["rn"])) / float(_num(lm["ex"])) * 100
            if rate < 25:
                alerts.append({
                    "level": "warn", "category": "续订",
                    "title": f"{lm['expire_month']} 期满月份续订率 {rate:.2f}% 偏低",
                    "detail": f"期满 {int(_num(lm['ex'])):,} 人，续订 {int(_num(lm['rn'])):,} 人（历史水平约 30%）",
                    "link": "/subscription",
                })

        # 6) 目标进度落后
        tg = get_target_progress()
        if tg.get("is_current") and tg["gmv"].get("has_target") and tg["gmv"].get("completion") is not None:
            comp, tp = tg["gmv"]["completion"], tg["time_progress"]
            if comp + 12 < tp:
                alerts.append({
                    "level": "warn", "category": "目标",
                    "title": f"本月 GMV 目标完成 {comp:.1f}%，落后时间进度 {tp:.1f}%",
                    "detail": f"已完成 ¥{int(tg['gmv']['actual']):,} / 目标 ¥{int(tg['gmv']['target']):,}，按当前节奏预计 ¥{int(tg['gmv'].get('projected') or 0):,}",
                    "link": "/targets",
                })

        return {"alerts": alerts, "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")}

    return _cache("alerts", 600, build)


def _rfm_segment_names():
    return {
        (True, True, True): "重要价值客户",
        (True, False, True): "重要发展客户",
        (False, True, True): "重要保持客户",
        (False, False, True): "重要挽留客户",
        (True, True, False): "一般价值客户",
        (True, False, False): "一般发展客户",
        (False, True, False): "一般保持客户",
        (False, False, False): "一般挽留客户",
    }


def _rfm_snapshot_read(days):
    """读 RFM 每日快照（P4）。返回快照 dict 或 None（快照缺失/窗口不匹配/过期）。"""
    try:
        row = _one(f"""
            SELECT MAX(snapshot_date) AS d
            FROM {PREG_RFM}
            WHERE window_days = %s
        """, (days,))
    except Exception:
        return None
    if not row or not row.get("d"):
        return None
    snap_date = row["d"]
    if isinstance(snap_date, datetime):
        snap_date = snap_date.date()
    if (date.today() - snap_date).days > RFM_SNAPSHOT_MAX_AGE_DAYS:
        return None
    rows = _query(f"""
        SELECT segment, users, gmv, users_total, gmv_total,
               r25, r50, r75, f25, f50, f75, a25, a50, a75, updated_at
        FROM {PREG_RFM}
        WHERE snapshot_date = %s AND window_days = %s
        ORDER BY gmv DESC
    """, (snap_date, days))
    if not rows:
        return None
    first = rows[0]
    total_users = _num(first.get("users_total"))
    total_gmv = _num(first.get("gmv_total"))
    total_amt = float(total_gmv or 0)
    segments = []
    for r in rows:
        users = _num(r.get("users"))
        gmv = float(_num(r.get("gmv")) or 0)
        segments.append({
            "segment": r["segment"],
            "users": users,
            "gmv": round(gmv, 2),
            "share_users": round(users / total_users * 100, 2) if total_users else 0,
            "share_gmv": round(gmv / total_amt * 100, 2) if total_amt else 0,
            "avg_amount": round(gmv / users, 2) if users else 0,
        })
    segments.sort(key=lambda x: x["gmv"], reverse=True)
    upd = first.get("updated_at")
    return {
        "days": days,
        "users": total_users,
        "total_gmv": round(total_amt, 2),
        "thresholds": {
            "recency_days": [_num(first.get("r25")), _num(first.get("r50")), _num(first.get("r75"))],
            "freq": [_num(first.get("f25")), _num(first.get("f50")), _num(first.get("f75"))],
            "amount": [round(float(_num(first.get("a25")) or 0)),
                       round(float(_num(first.get("a50")) or 0)),
                       round(float(_num(first.get("a75")) or 0))],
        },
        "segments": segments,
        "updated_at": upd.strftime("%Y-%m-%d %H:%M:%S") if hasattr(upd, "strftime") else str(upd or ""),
        "source": "snapshot",
    }


def _rfm_compute_live(days):
    """实时计算 RFM（原实现，流式拉全量 uid 到 Python 排序取四分位）。"""
    today = date.today()
    start = today - timedelta(days=days - 1)
    nxt_dt = (today + timedelta(days=1)).strftime("%Y-%m-%d 00:00:00")
    import pymysql as _pm
    conn = _conn()
    recs = []
    try:
        cur = conn.cursor(_pm.cursors.SSDictCursor)
        cur.execute(
            f"SELECT uid, MAX(created_at) AS last_at, COUNT(*) AS freq, COALESCE(SUM(receipt), 0) AS amount "
            f"FROM qrzd_trade WHERE status = 0 AND trade_status IN {STATUS_SQL} AND uid IS NOT NULL "
            f"AND created_at >= %s AND created_at < %s "
            f"GROUP BY uid",
            (start.strftime("%Y-%m-%d 00:00:00"), nxt_dt),
        )
        for row in cur:
            la = row["last_at"]
            la_date = la.date() if hasattr(la, "date") else date.fromisoformat(str(la)[:10])
            r_days = max(0, (today - la_date).days)
            recs.append((r_days, int(row["freq"]), float(row["amount"] or 0)))
        cur.close()
    finally:
        conn.close()
    st = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    if not recs:
        return {
            "days": days, "users": 0, "total_gmv": 0, "segments": [],
            "thresholds": {"recency_days": [0, 0, 0], "freq": [0, 0, 0], "amount": [0, 0, 0]},
            "updated_at": st, "source": "live",
        }

    r_vals = sorted(x[0] for x in recs)
    f_vals = sorted(x[1] for x in recs)
    a_vals = sorted(x[2] for x in recs)

    def q(arr, p):
        return arr[min(len(arr) - 1, int(len(arr) * p))]

    r25, r50, r75 = q(r_vals, .25), q(r_vals, .5), q(r_vals, .75)
    f25, f50, f75 = q(f_vals, .25), q(f_vals, .5), q(f_vals, .75)
    a25, a50, a75 = q(a_vals, .25), q(a_vals, .5), q(a_vals, .75)

    names = _rfm_segment_names()
    seg = {}
    total_amt = 0.0
    for r_days, f, a in recs:
        r_sc = 4 if r_days <= r25 else 3 if r_days <= r50 else 2 if r_days <= r75 else 1
        f_sc = 4 if f >= f75 else 3 if f >= f50 else 2 if f >= f25 else 1
        a_sc = 4 if a >= a75 else 3 if a >= a50 else 2 if a >= a25 else 1
        nm = names[(r_sc >= 3, f_sc >= 3, a_sc >= 3)]
        d = seg.setdefault(nm, {"segment": nm, "users": 0, "gmv": 0.0})
        d["users"] += 1
        d["gmv"] += a
        total_amt += a

    total_users = len(recs)
    segments = []
    for d in seg.values():
        d["gmv"] = round(d["gmv"], 2)
        d["share_users"] = round(d["users"] / total_users * 100, 2)
        d["share_gmv"] = round(d["gmv"] / total_amt * 100, 2) if total_amt else 0
        d["avg_amount"] = round(d["gmv"] / d["users"], 2) if d["users"] else 0
        segments.append(d)
    segments.sort(key=lambda x: x["gmv"], reverse=True)
    return {
        "days": days,
        "users": total_users,
        "total_gmv": round(total_amt, 2),
        "thresholds": {
            "recency_days": [r25, r50, r75],
            "freq": [f25, f50, f75],
            "amount": [round(a25), round(a50), round(a75)],
        },
        "segments": segments,
        "updated_at": st,
        "source": "live",
    }


def get_rfm_analysis(days=RFM_DEFAULT_DAYS):
    """RFM 分层（近 N 天的下单账号：R=最近一次下单距今天数, F=下单次数, M=金额）。

    P4：默认窗口(365) 优先读每日 02:00 写入的快照 qrzd_stats_rfm_snapshot；
    其他窗口或快照缺失/过期时回退实时计算。
    """
    days = max(30, min(int(days), 1095))

    def compute():
        if days == RFM_DEFAULT_DAYS:
            snap = _rfm_snapshot_read(days)
            if snap is not None:
                return snap
        return _rfm_compute_live(days)

    return _cache(f"rfm:{days}", lambda v: TTL_HEAVY if (v and v.get("users")) else 0, compute)


def write_rfm_snapshot(days_list=(RFM_DEFAULT_DAYS,)):
    """计算指定窗口 RFM 并写入 qrzd_stats_rfm_snapshot（每日 02:00 调度调用）。

    默认只写前端使用的 365 天窗口（单窗口约 30s；更长窗口全量流式会超出 60s
    读超时，故其余窗口仍按需实时计算）。写入：每窗口每分层一行，冗余总用户数、
    总 GMV 与 R/F/M 四分位阈值。
    """
    today_s = date.today().strftime("%Y-%m-%d")
    written = 0
    for days in days_list:
        data = _rfm_compute_live(days)
        th = data.get("thresholds") or {}
        rec = th.get("recency_days") or [0, 0, 0]
        fr = th.get("freq") or [0, 0, 0]
        am = th.get("amount") or [0, 0, 0]
        conn = _conn()
        try:
            cur = conn.cursor()
            cur.execute(
                f"DELETE FROM {PREG_RFM} WHERE snapshot_date = %s AND window_days = %s",
                (today_s, days),
            )
            for s in data.get("segments") or []:
                cur.execute(
                    f"INSERT INTO {PREG_RFM} "
                    "(snapshot_date, window_days, segment, users, gmv, users_total, gmv_total, "
                    " r25, r50, r75, f25, f50, f75, a25, a50, a75, updated_at) "
                    "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,NOW())",
                    (
                        today_s, days, s["segment"], s["users"], s["gmv"],
                        data["users"], data["total_gmv"],
                        int(rec[0]), int(rec[1]), int(rec[2]),
                        int(fr[0]), int(fr[1]), int(fr[2]),
                        float(am[0]), float(am[1]), float(am[2]),
                    ),
                )
            conn.commit()
            written += len(data.get("segments") or [])
        finally:
            conn.close()
    clear_cache()
    return written


# ==============================================================================
# 九、统一「查看更多」分页查询接口
# ==============================================================================
def _paginate_list(rows, page=1, page_size=20):
    page = max(1, int(page or 1))
    page_size = max(1, min(int(page_size or 20), 200))
    total = len(rows)
    start_idx = (page - 1) * page_size
    return {
        "rows": rows[start_idx:start_idx + page_size],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


def get_merchants_page(page=1, page_size=20, q="", channel=""):
    """全量商户交易排行（支持名称/商户号搜索、渠道筛选、分页）。"""
    def load_all():
        rows = _query("""
            SELECT merchant_no,
                   COALESCE(MAX(merchant_name), merchant_no) AS merchant_name,
                   SUM(orders) AS orders,
                   SUM(gmv) AS gmv
            FROM qrzd_stats_merchant_daily
            GROUP BY merchant_no
            ORDER BY gmv DESC
        """)
        out = []
        for idx, r in enumerate(rows, 1):
            ch = merchant_channel(r["merchant_no"])
            raw_name = r["merchant_name"] or r["merchant_no"]
            out.append({
                "rank": idx,
                "merchant_no": r["merchant_no"],
                "name": raw_name,
                "channel": ch,
                "channel_label": CHANNEL_NAMES.get(ch, "—"),
                "orders": _num(r["orders"]),
                "gmv": round(float(_num(r["gmv"])), 2),
            })
        return out

    rows = _cache("all_merchants_rank", TTL_HISTORY, load_all)
    ch_f = (channel or "").strip().lower()
    if ch_f:
        if ch_f not in ("abc", "llpay"):
            raise ValueError(f"不支持的渠道筛选值: {channel}")
        rows = [r for r in rows if r["channel"] == ch_f]
    kw = (q or "").strip().lower()
    if kw:
        rows = [r for r in rows if kw in str(r["name"]).lower() or kw in str(r["merchant_no"]).lower()]
    return _paginate_list(rows, page, page_size)


def get_schools_page(days=90, start=None, end=None, page=1, page_size=20, q=""):
    """全量学校排行（支持学校/省/市搜索、分页）。"""
    days = max(1, min(int(days), 1095))
    start, end = _resolve_range(days, start, end)

    def load_all():
        tot = _one("""
            SELECT COALESCE(SUM(gmv), 0) AS gmv
            FROM qrzd_stats_school_daily
            WHERE stat_date BETWEEN %s AND %s
        """, (start, end))
        total_gmv = _num(tot.get("gmv"))
        raw = _query("""
            SELECT d.school_id, s.name AS school_name,
                   s.province_name, s.city_name,
                   SUM(d.orders) AS orders,
                   SUM(d.gmv) AS gmv,
                   SUM(d.refund_orders) AS refund_orders
            FROM qrzd_stats_school_daily d
            LEFT JOIN qrzd_school s ON s.id = d.school_id
            WHERE d.stat_date BETWEEN %s AND %s
            GROUP BY d.school_id, s.name, s.province_name, s.city_name
            ORDER BY gmv DESC
        """, (start, end))
        out = []
        for idx, r in enumerate(raw, 1):
            g = _num(r["gmv"])
            o = _num(r["orders"])
            ro = _num(r["refund_orders"])
            out.append({
                "rank": idx,
                "school_id": r["school_id"],
                "school_name": r["school_name"] or (f"学校#{r['school_id']}" if r.get("school_id") else "未知学校"),
                "province_name": r["province_name"] or "",
                "city_name": r["city_name"] or "",
                "orders": o,
                "gmv": round(float(g), 2),
                "share_gmv": _rate(g, total_gmv),
                "refund_rate": _rate(ro, o),
            })
        return out

    rows = _cache(f"all_schools_rank:{start}:{end}", TTL_HISTORY, load_all)
    kw = (q or "").strip().lower()
    if kw:
        rows = [
            r for r in rows
            if kw in r["school_name"].lower()
            or kw in r["province_name"].lower()
            or kw in r["city_name"].lower()
        ]
    return _paginate_list(rows, page, page_size)


def get_product_rank_page(dim="pack", days=90, start=None, end=None, page=1, page_size=20, q=""):
    """商品维度全量排行分页（dim: pack | magazine | publisher | refund）。"""
    dim = (dim or "pack").lower()
    if dim not in ("pack", "magazine", "publisher", "refund"):
        raise ValueError("dim 仅支持 pack / magazine / publisher / refund")
    days = max(1, min(int(days), 1095))
    start, end = _resolve_range(days, start, end)

    def load_all():
        if dim == "pack":
            raw = _query("""
                SELECT item_pack_id,
                       COALESCE(MAX(title), CONCAT('套餐#', item_pack_id)) AS name,
                       SUM(orders) AS orders, SUM(gmv) AS gmv
                FROM qrzd_stats_pack_daily
                WHERE stat_date BETWEEN %s AND %s
                GROUP BY item_pack_id ORDER BY orders DESC
            """, (start, end))
            return [{
                "rank": i + 1, "name": r["name"],
                "orders": _num(r["orders"]), "gmv": round(float(_num(r["gmv"])), 2),
            } for i, r in enumerate(raw)]
        if dim == "magazine":
            acc = {}
            for r in _item_sales_agg(start, end):
                name = r["name"]
                slot = acc.setdefault(name, {"orders": 0.0, "quantity": 0.0, "gmv": 0.0, "press": r["press"] or ""})
                slot["orders"] += float(_num(r["orders"]))
                slot["quantity"] += float(_num(r["quantity"]))
                slot["gmv"] += float(_num(r["gmv"]))
            rows = sorted(acc.items(), key=lambda kv: -kv[1]["quantity"])
            return [{
                "rank": i + 1, "name": name, "press": v["press"],
                "orders": round(v["orders"]), "quantity": round(v["quantity"]),
                "gmv": round(v["gmv"], 2),
            } for i, (name, v) in enumerate(rows)]
        if dim == "publisher":
            acc = {}
            for r in _item_sales_agg(start, end):
                press = r["press"]
                if not press:
                    continue
                slot = acc.setdefault(press, {"orders": 0.0, "quantity": 0.0, "gmv": 0.0})
                slot["orders"] += float(_num(r["orders"]))
                slot["quantity"] += float(_num(r["quantity"]))
                slot["gmv"] += float(_num(r["gmv"]))
            rows = sorted(acc.items(), key=lambda kv: -kv[1]["quantity"])
            return [{
                "rank": i + 1, "name": press,
                "orders": round(v["orders"]), "quantity": round(v["quantity"]),
                "gmv": round(v["gmv"], 2),
            } for i, (press, v) in enumerate(rows)]
        rows = _item_refund_agg(start, end)
        return [{
            "rank": i + 1, "name": r["name"],
            "refund_orders": _num(r["refund_orders"]),
            "refund_amount": round(float(_num(r["refund_amount"])), 2),
        } for i, r in enumerate(rows)]

    rows = _cache(f"product_rank_all:{dim}:{start}:{end}", TTL_HEAVY, load_all)
    kw = (q or "").strip().lower()
    if kw:
        rows = [
            r for r in rows
            if kw in str(r.get("name", "")).lower() or kw in str(r.get("press", "")).lower()
        ]
    return _paginate_list(rows, page, page_size)


# ==============================================================================
# 公司自研杂志专项统计（按商品名归类，互斥匹配，顺序即优先级）
# 说明：库内同一杂志名下会有大量期号/版本 item，且「看图说话」实际库名为「看图说画」，
#       故按名称归类而非 item_id；顺序保证「兴趣英语基础版/提升版」不被「兴趣英语」重复计入。
# ==============================================================================
# 注意：订单明细里「漫画国学」实际写作「漫话国学」，两者都归入用户口径的「漫画国学」。
OWN_MAGAZINE_GROUPS = [
    ("manhua_guoxue", "漫画国学", lambda n: "漫画国学" in n or "漫话国学" in n),
    ("xihuan_xiezuowen", "喜欢写作文", lambda n: "喜欢写作文" in n),
    ("youmo_dashi", "幽默大师", lambda n: "幽默大师" in n),
    ("kantu_shuohua", "看图说话", lambda n: "看图说画" in n or "看图说话" in n),
    ("nailong_lailai", "奶龙来了", lambda n: "奶龙来了" in n),
    ("xingqu_basic", "兴趣英语基础版", lambda n: "兴趣英语" in n and ("基础版" in n or "1-3" in n)),
    ("xingqu_advanced", "兴趣英语提升版", lambda n: "兴趣英语" in n and ("提升版" in n or "4-6" in n)),
    ("xingqu_yingyu", "兴趣英语", lambda n: "兴趣英语" in n),
]
OWN_MAGAZINE_LIKE = (
    "%漫画国学%", "%漫话国学%", "%喜欢写作文%", "%幽默大师%",
    "%看图说画%", "%看图说话%", "%奶龙来了%", "%兴趣英语%",
)
OWN_MAGAZINE_DAILY_TABLE = "qrzd_stats_own_magazine_daily"


def _own_magazine_group(name):
    n = str(name or "").strip()
    for key, label, match in OWN_MAGAZINE_GROUPS:
        if match(n):
            return key, label
    return None, None


def get_own_magazines_analytics(days=90, start=None, end=None):
    """公司自研 8 个杂志系列的真实销量 / GMV / 占比 / 每日趋势 / 商品名明细。

    数据源：订单明细 qrzd_trade_detail（每行=订单内一个商品），口径与全站一致
    （status=0 AND trade_status IN (2,3,4,5,9,14)）。历史读预聚合日宽表
    qrzd_stats_own_magazine_daily（19/20 号 SQL 维护），当日实时读明细表。
    严禁使用 qrzd_item_pack_detail 按套餐展开，否则一个套餐含几十个商品会把订单和
    GMV 重复放大几十倍。
    """
    days = max(1, min(int(days), 1095))
    s, e = _resolve_range(days, start, end)
    cache_key = f"own_magazines:v2:{s}:{e}"
    today = date.today()

    def load():
        raw = []
        # 历史（截至昨日）走预聚合日宽表
        hist_end = min(e, today - timedelta(days=1))
        if s <= hist_end:
            raw.extend(_query(f"""
                SELECT stat_date, name, orders, quantity, gmv
                FROM {OWN_MAGAZINE_DAILY_TABLE}
                WHERE stat_date BETWEEN %s AND %s
            """, (s, hist_end)))
        # 当日走订单明细实时查询（当天数据量小，保证不延迟；纯未来区间不混入当日数据）
        if s <= today <= e:
            day_start = today.strftime("%Y-%m-%d 00:00:00")
            day_end = (today + timedelta(days=1)).strftime("%Y-%m-%d 00:00:00")
            like_sql = " OR ".join(["d.name LIKE %s"] * len(OWN_MAGAZINE_LIKE))
            raw.extend(_query(f"""
                SELECT DATE(d.created_at) AS stat_date, d.name,
                       COUNT(*) AS orders,
                       SUM(d.quantity) AS quantity,
                       SUM(d.fee * d.quantity) AS gmv
                FROM qrzd_trade_detail d
                WHERE d.status = 0
                  AND d.trade_status IN {STATUS_SQL}
                  AND d.created_at >= %s
                  AND d.created_at <  %s
                  AND ({like_sql})
                GROUP BY DATE(d.created_at), d.name
            """, (day_start, day_end, *OWN_MAGAZINE_LIKE)))

        groups = {
            key: {"key": key, "label": label, "orders": 0.0, "quantity": 0.0, "gmv": 0.0, "names": set()}
            for key, label, _ in OWN_MAGAZINE_GROUPS
        }
        daily = {}
        breakdown = {}

        for r in raw:
            gk, _gl = _own_magazine_group(r["name"])
            if not gk:
                continue
            orders = float(_num(r["orders"]))
            quantity = float(_num(r["quantity"]))
            gmv = float(_num(r["gmv"]))
            name = str(r["name"] or "").strip()
            day = str(r["stat_date"])[:10]

            groups[gk]["orders"] += orders
            groups[gk]["quantity"] += quantity
            groups[gk]["gmv"] += gmv
            groups[gk]["names"].add(name)

            d_slot = daily.setdefault(day, {"orders": 0.0, "quantity": 0.0, "gmv": 0.0})
            d_slot["orders"] += orders
            d_slot["quantity"] += quantity
            d_slot["gmv"] += gmv

            b_slot = breakdown.setdefault(name, {
                "name": name, "group": gk, "orders": 0.0, "quantity": 0.0, "gmv": 0.0
            })
            b_slot["orders"] += orders
            b_slot["quantity"] += quantity
            b_slot["gmv"] += gmv

        total_orders = sum(g["orders"] for g in groups.values())
        total_qty = sum(g["quantity"] for g in groups.values())
        total_gmv = sum(g["gmv"] for g in groups.values())

        items = []
        for g in groups.values():
            g["orders"] = round(g["orders"])
            g["quantity"] = round(g["quantity"])
            g["gmv"] = round(g["gmv"], 2)
            g["order_share"] = round(g["orders"] / total_orders * 100, 2) if total_orders else 0.0
            g["gmv_share"] = round(g["gmv"] / total_gmv * 100, 2) if total_gmv else 0.0
            g["names"] = sorted(g["names"])
            items.append(g)
        items.sort(key=lambda x: -x["quantity"])

        trend = []
        cur = s
        while cur <= e:
            slot = daily.get(str(cur), {"orders": 0.0, "quantity": 0.0, "gmv": 0.0})
            trend.append({
                "date": str(cur),
                "orders": round(slot["orders"]),
                "quantity": round(slot["quantity"]),
                "gmv": round(slot["gmv"], 2),
            })
            cur += timedelta(days=1)

        names = sorted(breakdown.values(), key=lambda x: -x["quantity"])
        for b in names:
            b["orders"] = round(b["orders"])
            b["quantity"] = round(b["quantity"])
            b["gmv"] = round(b["gmv"], 2)

        return {
            "period": {"start": str(s), "end": str(e), "days": (e - s).days + 1},
            "range": {"start": str(s), "end": str(e), "days": (e - s).days + 1},
            "total": {
                "orders": round(total_orders),
                "quantity": round(total_qty),
                "gmv": round(total_gmv, 2),
                "group_count": len(items),
                "name_count": len(names),
            },
            "items": items,
            "trend": trend,
            "breakdown": names,
            # 当日实时明细混入后数据已含今天，口径日期需标为今天；历史区间保持 T-1
            "data_as_of": (today if s <= today <= e else today - timedelta(days=1)).isoformat(),
            "note": "口径：订单明细（每个商品单独计销量/GMV），与全站有效交易状态一致；库内「漫话国学」归入漫画国学、「看图说画」归入看图说话（含注音版与组合包）。",
        }

    return _cache(cache_key, TTL_TODAY, load)


def get_region_page(level="province", province_id=None, days=90, start=None, end=None, page=1, page_size=20, q=""):
    """区域全量排行分页（province | city）。"""
    if level not in ("province", "city"):
        raise ValueError("level 仅支持 province 或 city")
    days = max(1, min(int(days), 1095))
    start, end = _resolve_range(days, start, end)

    def load_all():
        if level == "province":
            rows = _province_ranking(start, end)
            return [{"rank": i + 1, **r} for i, r in enumerate(rows)]
        if province_id:
            raw = _query("""
                SELECT city_id, COALESCE(MAX(city_name), '') AS city_name,
                       COALESCE(MAX(province_name), '') AS province_name,
                       SUM(orders) AS orders, SUM(gmv) AS gmv
                FROM qrzd_stats_region_daily
                WHERE stat_date BETWEEN %s AND %s AND province_id = %s AND city_id <> 0
                GROUP BY city_id ORDER BY gmv DESC
            """, (start, end, int(province_id)))
        else:
            raw = _query("""
                SELECT city_id, COALESCE(MAX(city_name), '') AS city_name,
                       COALESCE(MAX(province_name), '') AS province_name,
                       SUM(orders) AS orders, SUM(gmv) AS gmv
                FROM qrzd_stats_region_daily
                WHERE stat_date BETWEEN %s AND %s AND city_id <> 0
                GROUP BY city_id ORDER BY gmv DESC
            """, (start, end))
        return [{
            "rank": i + 1,
            "city_id": r["city_id"],
            "city_name": r["city_name"] or "",
            "province_name": r["province_name"] or "",
            "orders": _num(r["orders"]),
            "gmv": round(float(_num(r["gmv"])), 2),
        } for i, r in enumerate(raw)]

    rows = _cache(f"region_all:{level}:{province_id or 0}:{start}:{end}", TTL_HISTORY, load_all)
    kw = (q or "").strip().lower()
    if kw:
        rows = [
            r for r in rows
            if kw in str(r.get("province_name", "")).lower() or kw in str(r.get("city_name", "")).lower()
        ]
    return _paginate_list(rows, page, page_size)


def get_subscription_schools_page(days=365, start=None, end=None, page=1, page_size=20, q=""):
    """订阅到期账号学校全量排行（支持搜索与分页）。"""
    days = max(1, min(int(days), 1095))
    start, end = _resolve_range(days, start, end)
    s_m, e_m = start.strftime("%Y-%m"), end.strftime("%Y-%m")

    def load_all():
        raw = _query("""
            SELECT sub.school_id, s.name AS school_name, s.province_name, s.city_name,
                   SUM(sub.expired_users) AS expired_users,
                   SUM(sub.renewed_users) AS renewed_users
            FROM qrzd_stats_subscription sub
            LEFT JOIN qrzd_school s ON s.id = sub.school_id
            WHERE sub.expire_month BETWEEN %s AND %s
            GROUP BY sub.school_id, s.name, s.province_name, s.city_name
            ORDER BY expired_users DESC
        """, (s_m, e_m))
        out = []
        for idx, r in enumerate(raw, 1):
            ex = _num(r["expired_users"])
            rn = _num(r["renewed_users"])
            out.append({
                "rank": idx,
                "school_id": r["school_id"],
                "school_name": r["school_name"] or (f"学校#{r['school_id']}" if r.get("school_id") else "未知学校"),
                "province_name": r["province_name"] or "",
                "city_name": r["city_name"] or "",
                "expired_users": ex,
                "renewed_users": rn,
                "renewal_rate": _rate(rn, ex),
            })
        return out

    rows = _cache(f"sub_schools_all:{s_m}:{e_m}", TTL_HISTORY, load_all)
    kw = (q or "").strip().lower()
    if kw:
        rows = [
            r for r in rows
            if kw in r["school_name"].lower() or kw in r["province_name"].lower() or kw in r["city_name"].lower()
        ]
    return _paginate_list(rows, page, page_size)


def get_unpaid_orders_page(days=90, start=None, end=None, page=1, page_size=20, q=""):
    """未支付订单名单分页查询（手机号脱敏，支持订单号/学校搜索）。"""
    days = max(1, min(int(days), 1095))
    start, end = _resolve_range(days, start, end)
    page = max(1, int(page or 1))
    page_size = max(1, min(int(page_size or 20), 200))
    offset = (page - 1) * page_size
    s_dt = start.strftime("%Y-%m-%d 00:00:00")
    e_dt = (end + timedelta(days=1)).strftime("%Y-%m-%d 00:00:00")
    kw = (q or "").strip()

    where_kw = ""
    params = [s_dt, e_dt]
    if kw:
        escaped = _escape_like(kw)
        where_kw = " AND (t.no LIKE %s ESCAPE '\\\\' OR s.name LIKE %s ESCAPE '\\\\' OR p.title LIKE %s ESCAPE '\\\\')"
        params.extend([f"{escaped}%", f"%{escaped}%", f"%{escaped}%"])

    total_row = _one(f"""
        SELECT COUNT(*) AS c
        FROM qrzd_trade t
        LEFT JOIN qrzd_school s ON s.id = t.school_id
        LEFT JOIN qrzd_item_pack p ON p.id = t.item_pack_id
        WHERE t.status = 0 AND t.pay_status = 1
          AND t.created_at >= %s AND t.created_at < %s {where_kw}
    """, tuple(params))
    rows = _query(f"""
        SELECT t.no, t.created_at, t.total_fee, t.payment_channel, t.grade_name,
               s.name AS school_name, p.title AS pack_title,
               t.child_mobile, t.consignee_mobile
        FROM qrzd_trade t
        LEFT JOIN qrzd_school s ON s.id = t.school_id
        LEFT JOIN qrzd_item_pack p ON p.id = t.item_pack_id
        WHERE t.status = 0 AND t.pay_status = 1
          AND t.created_at >= %s AND t.created_at < %s {where_kw}
        ORDER BY t.created_at DESC
        LIMIT %s OFFSET %s
    """, tuple(params + [page_size, offset]))
    out = [{
        "order_no": r["no"],
        "created_at": r["created_at"].strftime("%Y-%m-%d %H:%M:%S") if hasattr(r["created_at"], "strftime") else str(r["created_at"]),
        "amount": _num(r["total_fee"]),
        "channel": _CHANNEL_NAMES.get(r["payment_channel"], "—"),
        "school_name": r["school_name"] or "",
        "grade_name": r["grade_name"] or "",
        "pack_title": r["pack_title"] or "",
        "mobile": _mask_mobile(r["child_mobile"] or r["consignee_mobile"]),
    } for r in rows]
    return {"rows": out, "total": _num(total_row.get("c")), "page": page, "page_size": page_size}


def _escape_like(val):
    """转义 SQL LIKE 通配符，防止用户输入 % / _ 破坏筛选语义。"""
    return str(val or "").replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def get_unrenewed_accounts_page(month, page=1, page_size=20, q=""):
    """到期未续订名单分页查询（按月缓存基础集合减少翻页重扫，并兜底收货手机号）。"""
    m_str = _parse_month_param(month)
    m0 = date.fromisoformat(m_str + "-01")
    page = max(1, int(page or 1))
    page_size = max(1, min(int(page_size or 20), 200))
    nxt = date(m0.year + 1, 1, 1) if m0.month == 12 else date(m0.year, m0.month + 1, 1)
    kw = (q or "").strip()

    def _load_month_base():
        rows = _query(f"""
            SELECT e.uid, e.school_id, e.grade_name, e.expire_end, e.mobile,
                   s.name AS school_name, s.province_name, s.city_name
            FROM (
              SELECT uid,
                     MAX(provide_end_time)         AS expire_end,
                     MAX(created_at)               AS last_created,
                     MAX(school_id)                AS school_id,
                     COALESCE(MAX(grade_name), '') AS grade_name,
                     COALESCE(NULLIF(MAX(child_mobile), ''), MAX(consignee_mobile)) AS mobile
              FROM qrzd_trade
              WHERE status = 0
                AND trade_status IN {STATUS_SQL}
                AND provide_end_time IS NOT NULL
                AND uid IS NOT NULL
                AND provide_end_time >= %s
                AND provide_end_time <  %s
              GROUP BY uid
            ) e
            LEFT JOIN qrzd_school s ON s.id = e.school_id
            WHERE NOT EXISTS (
              SELECT 1 FROM qrzd_trade r
              WHERE r.uid = e.uid
                AND r.status = 0
                AND r.trade_status IN {STATUS_SQL}
                AND r.created_at > e.last_created
                AND r.created_at <= DATE_ADD(e.expire_end, INTERVAL {SUB_RENEW_WINDOW_DAYS} DAY)
            )
            ORDER BY e.expire_end ASC, e.uid ASC
        """, (m0.isoformat(), nxt.isoformat()))
        return [{
            "uid": r["uid"],
            "school_id": r["school_id"],
            "school_name": r["school_name"] or (f"学校#{r['school_id']}" if r.get("school_id") else "未知学校"),
            "province_name": r["province_name"] or "",
            "city_name": r["city_name"] or "",
            "grade_name": r["grade_name"] or "",
            "expire_end": r["expire_end"].strftime("%Y-%m-%d") if hasattr(r["expire_end"], "strftime") else str(r["expire_end"])[:10],
            "mobile": _mask_mobile(r["mobile"]),
        } for r in (rows or [])]

    all_rows = _cache(f"unrenewed_month_all:{m_str}", 120, _load_month_base)
    if kw:
        kl = kw.lower()
        filtered = [
            r for r in all_rows
            if kl in r["school_name"].lower() or kl in r["grade_name"].lower() or kl in str(r["uid"])
        ]
    else:
        filtered = all_rows
    offset = (page - 1) * page_size
    return {
        "month": m_str,
        "rows": filtered[offset:offset + page_size],
        "total": len(filtered),
        "page": page,
        "page_size": page_size,
    }



# ==============================================================================
# 沉默商户监控（独立模块）
# 商户长期无订单可能被渠道暂停交易，按最后有订单日期分级：
#   30~59 天 = 提醒(warn)，60~89 天 = 重点关注(high)，>=90 天 = 高风险(danger)
# 数据源：qrzd_stats_merchant_daily（按 merchant_no 聚合的每日订单），渠道复用 _merchant_channel_map。
# ==============================================================================
SILENT_LEVELS = [
    (30, 60, "warn", "提醒"),
    (60, 90, "high", "重点关注"),
    (90, 10000, "danger", "高风险"),
]


def _silent_level(days):
    for lo, hi, key, label in SILENT_LEVELS:
        if lo <= days < hi:
            return key, label
    return ("", "") if days < 30 else ("danger", "高风险")


def _load_silent_merchants_filtered(q="", channel="", level="", min_days=30):
    """加载并过滤全部沉默商户（不走 200 行分页上限，供列表与导出复用）。"""
    min_days = max(1, min(int(min_days), 3650))

    def load_all():
        today = date.today()
        # 近 90 天窗口（含当日共 90 天：today - 89 ~ today）
        cutoff90 = today - timedelta(days=89)
        rows = _query("""
            SELECT merchant_no,
                   COALESCE(MAX(merchant_name), merchant_no) AS name,
                   MAX(stat_date) AS last_date,
                   SUM(CASE WHEN stat_date >= %s THEN orders ELSE 0 END) AS orders90,
                   SUM(CASE WHEN stat_date >= %s THEN gmv ELSE 0 END) AS gmv90,
                   SUM(orders) AS orders_all,
                   SUM(gmv) AS gmv_all
            FROM qrzd_stats_merchant_daily
            GROUP BY merchant_no
        """, (cutoff90, cutoff90))
        out = []
        for r in rows:
            last = r["last_date"]
            if not last:
                continue
            if isinstance(last, datetime):
                last = last.date()
            elif isinstance(last, str):
                try:
                    last = date.fromisoformat(last[:10])
                except ValueError:
                    continue
            days = (today - last).days
            if days < min_days:
                continue
            lv, lv_label = _silent_level(days)
            ch = merchant_channel(r["merchant_no"])
            out.append({
                "merchant_no": r["merchant_no"],
                "name": r["name"] or r["merchant_no"],
                "channel": ch,
                "channel_label": CHANNEL_NAMES.get(ch, "—"),
                "last_order_date": str(last),
                "silent_days": days,
                "level": lv,
                "level_label": lv_label,
                "orders90": _num(r["orders90"]),
                "gmv90": round(float(_num(r["gmv90"])), 2),
                "orders_all": _num(r["orders_all"]),
                "gmv_all": round(float(_num(r["gmv_all"])), 2),
            })
        out.sort(key=lambda x: (-x["silent_days"], -x["gmv90"]))
        return out

    rows = _cache(f"silent_merchants:{date.today()}:{min_days}", TTL_HISTORY, load_all)
    ch_f = (channel or "").strip().lower()
    if ch_f:
        if ch_f not in ("abc", "llpay"):
            raise ValueError(f"不支持的渠道筛选值: {channel}")
        rows = [r for r in rows if r["channel"] == ch_f]
    lv_f = (level or "").strip().lower()
    if lv_f:
        if lv_f not in ("warn", "high", "danger"):
            raise ValueError(f"不支持的沉默等级筛选值: {level}")
        rows = [r for r in rows if r["level"] == lv_f]
    kw = (q or "").strip().lower()
    if kw:
        rows = [r for r in rows if kw in str(r["name"]).lower() or kw in str(r["merchant_no"]).lower()]

    summary = {
        "total": len(rows),
        "warn": sum(1 for r in rows if r["level"] == "warn"),
        "high": sum(1 for r in rows if r["level"] == "high"),
        "danger": sum(1 for r in rows if r["level"] == "danger"),
        "max_days": max((r["silent_days"] for r in rows), default=0),
    }
    return rows, summary


def get_silent_merchants_all(q="", channel="", level="", min_days=30):
    """沉默商户全量导出查询（绕过 _paginate_list 的 200 行硬限制）。"""
    rows, summary = _load_silent_merchants_filtered(q=q, channel=channel, level=level, min_days=min_days)
    return {"rows": rows, "total": len(rows), "summary": summary}


def get_silent_merchants(page=1, page_size=20, q="", channel="", level="", min_days=30):
    """沉默商户列表：按最后有订单日期算沉默天数，支持分级/渠道/名称筛选与分页。"""
    rows, summary = _load_silent_merchants_filtered(q=q, channel=channel, level=level, min_days=min_days)
    paged = _paginate_list(rows, page, page_size)
    paged["summary"] = summary
    return paged
