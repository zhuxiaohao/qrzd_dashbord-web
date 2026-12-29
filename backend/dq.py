# -*- coding: utf-8 -*-
"""
数据质量校验：宽表 vs 明细表 每日对账
  - 每日 02:00 的 daily refresh 之后自动执行（scheduler 调用 run_checks）
  - 校验项：日宽表订单数/GMV、学校日表订单数、支付漏斗下单总数/已支付
  - 结果写 qrzd_stats_dq_log，可通过 /api/dq/latest 查看
"""
import re
from datetime import date, datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP

import core_service

VALID = "status = 0 AND trade_status IN (2,3,4,5,9,14)"
_DAY_RE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")


def _parse_day(day):
    """严格校验 YYYY-MM-DD（拒绝脏后缀与非法日历日期），未传时默认昨日。"""
    if day is None:
        return date.today() - timedelta(days=1)
    if isinstance(day, datetime):
        return day.date()
    if isinstance(day, date):
        return day
    s = str(day).strip()
    if not _DAY_RE.match(s):
        raise ValueError("day 参数格式应为 YYYY-MM-DD")
    return date.fromisoformat(s)


def _first(rows):
    """聚合查询取值：空结果返回空字典，避免 rows[0] 越界抛 IndexError。"""
    return rows[0] if rows else {}


def _decimal_diff(wv, lv):
    """对账差值使用 Decimal 精确计算（四舍五入到分），杜绝二进制浮点舍入误差。"""
    w = Decimal(str(wv if wv is not None else 0))
    l = Decimal(str(lv if lv is not None else 0))
    return (w - l).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


class DqBusyError(RuntimeError):
    """数据质量校验正在执行（跨进程/线程锁竞争）。"""


def _conn():
    return core_service.get_db_connection(core_service.DB_CONFIG)


def _lock_conn():
    return core_service.get_db_connection(core_service.DB_CONFIG, pooled=False)


def _q(sql, args=None):
    conn = _conn()
    try:
        cur = conn.cursor()
        if args:
            cur.execute(sql, args)
        else:
            cur.execute(sql)
        return cur.fetchall()
    finally:
        conn.close()


def run_checks(day=None):
    """对指定数据日（默认昨天）做宽表 vs 明细校验并落库（分布式锁 + 单连接 + 合并扫描 + 批量写入）。"""
    d = _parse_day(day)
    nxt = d + timedelta(days=1)
    ds, ns = d.isoformat(), nxt.isoformat()

    lock_conn = _lock_conn()
    got_lock = False
    checks = []
    try:
        with lock_conn.cursor() as lcur:
            lcur.execute("SELECT GET_LOCK('qrzd_dq_run', 0) AS lk")
            lrow_lk = lcur.fetchone()
            got_lock = bool(lrow_lk and (lrow_lk.get("lk") == 1 if isinstance(lrow_lk, dict) else lrow_lk[0] == 1))
        if not got_lock:
            raise DqBusyError("数据质量校验正在执行，请稍后重试")

        conn = _conn()
        try:
            cur = conn.cursor()
            cur.execute(
                "SELECT "
                "COALESCE(SUM(CASE WHEN channel=0 THEN orders ELSE 0 END), 0) AS o0, "
                "COALESCE(SUM(CASE WHEN channel=0 THEN gmv ELSE 0 END), 0) AS g0, "
                "COALESCE(SUM(CASE WHEN channel IN (1,2) THEN orders ELSE 0 END), 0) AS oc, "
                "COALESCE(SUM(CASE WHEN channel IN (1,2) THEN gmv ELSE 0 END), 0) AS gc "
                "FROM qrzd_stats_daily WHERE stat_date=%s",
                (d,),
            )
            wrow = _first(cur.fetchall())
            cur.execute(
                "SELECT "
                f"COALESCE(SUM(CASE WHEN {VALID} THEN 1 ELSE 0 END), 0) AS o, "
                f"COALESCE(SUM(CASE WHEN {VALID} THEN receipt ELSE 0 END), 0) AS g, "
                f"COALESCE(SUM(CASE WHEN {VALID} AND school_id>0 THEN 1 ELSE 0 END), 0) AS so, "
                "COUNT(*) AS po, "
                "COALESCE(SUM(CASE WHEN pay_status=2 THEN 1 ELSE 0 END), 0) AS pp "
                "FROM qrzd_trade WHERE status=0 AND created_at>=%s AND created_at<%s",
                (ds, ns),
            )
            lrow = _first(cur.fetchall())
            cur.execute("SELECT COALESCE(SUM(orders),0) AS o FROM qrzd_stats_school_daily WHERE stat_date=%s", (d,))
            sw = _first(cur.fetchall())
            cur.execute("SELECT COALESCE(SUM(orders_total),0) AS o, COALESCE(SUM(orders_paid),0) AS p FROM qrzd_stats_pay_funnel WHERE channel=0 AND stat_date=%s", (d,))
            pw = _first(cur.fetchall())

            checks.append(("日宽表-订单数", wrow.get("o0", 0), lrow.get("o", 0)))
            checks.append(("日宽表-GMV", wrow.get("g0", 0), lrow.get("g", 0)))
            checks.append(("学校日表-订单数", sw.get("o", 0), lrow.get("so", 0)))
            checks.append(("支付漏斗-下单总数", pw.get("o", 0), lrow.get("po", 0)))
            checks.append(("支付漏斗-已支付", pw.get("p", 0), lrow.get("pp", 0)))
            checks.append(("渠道守恒-订单数", wrow.get("o0", 0), wrow.get("oc", 0)))
            checks.append(("渠道守恒-GMV", wrow.get("g0", 0), wrow.get("gc", 0)))

            cur.execute("DELETE FROM qrzd_stats_dq_log WHERE check_date=%s", (d,))
            now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            res = []
            insert_rows = []
            for name, wv, lv in checks:
                w_dec = Decimal(str(wv if wv is not None else 0))
                l_dec = Decimal(str(lv if lv is not None else 0))
                diff = _decimal_diff(wv, lv)
                ok = abs(diff) <= Decimal("0.01") if "GMV" in name else diff == 0
                insert_rows.append((ds, name, w_dec, l_dec, diff, 1 if ok else 0, now))
                res.append({"check_name": name, "wide_value": float(w_dec), "live_value": float(l_dec), "diff_value": float(diff), "ok": bool(ok)})
            cur.executemany(
                "INSERT INTO qrzd_stats_dq_log (check_date, check_name, wide_value, live_value, diff_value, ok, checked_at) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s)",
                insert_rows,
            )
            conn.commit()
        except Exception:
            try:
                conn.rollback()
            except Exception:
                pass
            raise
        finally:
            conn.close()
    finally:
        if got_lock:
            try:
                with lock_conn.cursor() as lcur:
                    lcur.execute("SELECT RELEASE_LOCK('qrzd_dq_run')")
            except Exception:
                pass
        try:
            lock_conn.close()
        except Exception:
            pass
    return {
        "check_date": ds,
        "checked": len(res),
        "passed": sum(1 for x in res if x["ok"]),
        "checks": res,
    }


def latest():
    rows = _q(
        "SELECT check_date, check_name, wide_value, live_value, diff_value, ok, checked_at "
        "FROM qrzd_stats_dq_log WHERE check_date = (SELECT MAX(check_date) FROM qrzd_stats_dq_log) ORDER BY check_name"
    )
    out = []
    for r in rows:
        out.append({
            "check_name": r["check_name"],
            "wide_value": float(r["wide_value"] if r["wide_value"] is not None else 0),
            "live_value": float(r["live_value"] if r["live_value"] is not None else 0),
            "diff_value": float(r["diff_value"] if r["diff_value"] is not None else 0),
            "ok": bool(r["ok"]),
            "checked_at": r["checked_at"].strftime("%Y-%m-%d %H:%M:%S") if hasattr(r["checked_at"], "strftime") else str(r["checked_at"]),
        })
    return {
        "check_date": str(rows[0]["check_date"]) if rows else None,
        "checked": len(out),
        "passed": sum(1 for x in out if x["ok"]),
        "all_ok": all(x["ok"] for x in out) if out else None,
        "checks": out,
    }
