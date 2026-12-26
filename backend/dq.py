# -*- coding: utf-8 -*-
"""
数据质量校验：宽表 vs 明细表 每日对账
  - 每日 02:00 的 daily refresh 之后自动执行（scheduler 调用 run_checks）
  - 校验项：日宽表订单数/GMV、学校日表订单数、支付漏斗下单总数/已支付
  - 结果写 qrzd_stats_dq_log，可通过 /api/dq/latest 查看
"""
from datetime import date, datetime, timedelta

import core_service

VALID = "status = 0 AND trade_status IN (2,3,4,5,9,14)"


def _conn():
    return core_service.get_db_connection(core_service.DB_CONFIG)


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
    """对指定数据日（默认昨天）做宽表 vs 明细校验并落库。"""
    d = day or (date.today() - timedelta(days=1))
    if isinstance(d, str):
        d = date.fromisoformat(d[:10])
    nxt = d + timedelta(days=1)
    ds, ns = d.isoformat(), nxt.isoformat()

    checks = []
    wide = _q("SELECT COALESCE(SUM(orders),0) o, COALESCE(SUM(gmv),0) g FROM qrzd_stats_daily WHERE channel=0 AND stat_date=%s", (d,))[0]
    live = _q(f"SELECT COUNT(*) o, COALESCE(SUM(receipt),0) g FROM qrzd_trade WHERE {VALID} AND created_at>=%s AND created_at<%s", (d.isoformat(), nxt.isoformat()))[0]
    checks.append(("日宽表-订单数", wide["o"], live["o"]))
    checks.append(("日宽表-GMV", wide["g"], live["g"]))

    sw = _q("SELECT COALESCE(SUM(orders),0) o FROM qrzd_stats_school_daily WHERE stat_date=%s", (d,))[0]
    sl = _q(f"SELECT COUNT(*) o FROM qrzd_trade WHERE {VALID} AND school_id>0 AND created_at>=%s AND created_at<%s", (d.isoformat(), nxt.isoformat()))[0]
    checks.append(("学校日表-订单数", sw["o"], sl["o"]))

    pw = _q("SELECT COALESCE(SUM(orders_total),0) o, COALESCE(SUM(orders_paid),0) p FROM qrzd_stats_pay_funnel WHERE channel=0 AND stat_date=%s", (d,))[0]
    pl = _q("SELECT COUNT(*) o, SUM(CASE WHEN pay_status=2 THEN 1 ELSE 0 END) p FROM qrzd_trade WHERE status=0 AND created_at>=%s AND created_at<%s", (d.isoformat(), nxt.isoformat()))[0]
    checks.append(("支付漏斗-下单总数", pw["o"], pl["o"]))
    checks.append(("支付漏斗-已支付", pw["p"], pl["p"]))

    # 通道加总守恒校验：channel=1 + channel=2 == channel=0
    ch_sum = _q("SELECT COALESCE(SUM(orders),0) o, COALESCE(SUM(gmv),0) g FROM qrzd_stats_daily WHERE channel IN (1,2) AND stat_date=%s", (d,))[0]
    checks.append(("渠道守恒-订单数", wide["o"], ch_sum["o"]))
    checks.append(("渠道守恒-GMV", wide["g"], ch_sum["g"]))

    conn = _conn()
    try:
        cur = conn.cursor()
        cur.execute("DELETE FROM qrzd_stats_dq_log WHERE check_date=%s", (d,))
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        res = []
        for name, wv, lv in checks:
            w, l = float(wv or 0), float(lv or 0)
            diff = round(w - l, 2)
            ok = abs(diff) <= 0.01 if "GMV" in name else diff == 0
            cur.execute(
                "INSERT INTO qrzd_stats_dq_log (check_date, check_name, wide_value, live_value, diff_value, ok, checked_at) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s)",
                (d.isoformat(), name, w, l, diff, 1 if ok else 0, now),
            )
            res.append({"check_name": name, "wide_value": w, "live_value": l, "diff_value": diff, "ok": bool(ok)})
        conn.commit()
    finally:
        conn.close()
    return {
        "check_date": d.isoformat(),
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
            "wide_value": float(r["wide_value"]),
            "live_value": float(r["live_value"]),
            "diff_value": float(r["diff_value"]),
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
