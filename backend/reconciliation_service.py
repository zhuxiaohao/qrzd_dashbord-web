# -*- coding: utf-8 -*-
"""
组织渠道资金对账中心（纯只读）核心服务。

口径约束（2026-12-30 确认）：
1. 纯只读查询上游表：qrzd_trade / qrzd_admin_group / qrzd_with_draw_abc / qrzd_with_draw_llpay；
   禁止任何写操作与 DDL。
2. 仅统计分账订单：qrzd_trade.is_new_divide IN (1, 2)，剔除旧版农行(0)及 qrzd_trade_divide
   （旧版农行(0)仅在单次聚合中汇总为只读参考字段 legacy_abc，不进入台账与余额核算）；
   qrzd_with_draw_abc 仅取 is_new_divide = 1。
3. 聚合主键为 (group_id, channel)，避免连连未提款订单 merchant_no 为空及跨通道商户号不一致。
4. 连连 draw_status = 3 实际打款额采用 IFNULL(draw_money, 0)（对齐上游 getDrawMoney()），
   申请额参考 IFNULL(reply_draw_money, IFNULL(draw_money, 0))；农行新版采用 draw_money。
   连连凑单尾差（实际打款与申请额之差）仅作参考展示，不触发差异预警。
5. 提款状态枚举对齐 WithDrawStatusAbcEnum：
   paid = (3,), processing/frozen = (1, 2, 7, 8, 9, 10), closed = (4, 5, 6)。
"""
import copy
import threading
import time
from collections import OrderedDict
from datetime import date, datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

import core_service
import stats_service

STATUS_SQL = "(2,3,4,5,9,14)"
PAID_DRAW_STATUS = (3,)
FROZEN_DRAW_STATUS = (1, 2, 7, 8, 9, 10)
CLOSED_DRAW_STATUS = (4, 5, 6)

ALLOWED_CHANNELS = {"all", "abc", "llpay"}
ALLOWED_LEDGER_STATUS = {"all", "balanced", "pending", "diff"}
ALLOWED_WD_STATUS = {"all", "paid", "processing", "closed"}
ALLOWED_SORT_BY = {
    "net_receivable",
    "guaranteed_receivable",
    "paid_amount",
    "frozen_amount",
    "available_balance",
    "payout_rate",
    "diff_amount",
    "order_count",
}
ALLOWED_SORT_DIR = {"asc", "desc"}
ALLOWED_GRANULARITIES = {"semester", "year"}
ALLOWED_PERIOD_SORT_BY = {
    "gross_gmv",
    "net_receivable",
    "paid_amount",
    "frozen_amount",
    "net_diff",
    "order_count",
    "payout_rate",
}

CHANNEL_LABELS = {
    "abc": "农行新版",
    "llpay": "连连支付",
}

DRAW_STATUS_LABELS = {
    1: "申请提款中",
    2: "提款受理中",
    3: "已提款",
    4: "已拒绝",
    5: "提款失败",
    6: "已取消",
    7: "提款复核中",
    8: "内部记账中",
    9: "可提现",
    10: "提现中",
}

SUMMARY_STATUS_LABELS = {
    "balanced": "账实平账",
    "pending": "提款在途",
    "diff": "差异预警",
}

WD_STATUS_LABELS = {
    "paid": "已打款",
    "processing": "在途冻结",
    "closed": "已拒绝/失败/取消",
}

_ZERO = Decimal("0.00")
_CENT = Decimal("0.01")
_DIFF_NEG_THRESHOLD = Decimal("-0.01")

# 有界短缓存 + Single-Flight，避免并发刷新反复全表扫描 qrzd_trade
_CACHE_TTL_SECONDS = 60
_CACHE_MAX_SIZE = 16
_CACHE = OrderedDict()
_CACHE_LOCK = threading.Lock()
_INFLIGHT = {}
_INFLIGHT_GUARD = threading.Lock()

EXPORT_WITHDRAWALS_MAX_ROWS = 10000


def _to_dec(val):
    if val is None or isinstance(val, bool):
        return _ZERO
    try:
        d = Decimal(str(val))
        if not d.is_finite():
            return _ZERO
        return d.quantize(_CENT, rounding=ROUND_HALF_UP)
    except (InvalidOperation, ValueError, TypeError):
        return _ZERO


def _to_float(dec_val):
    q = _to_dec(dec_val)
    return float(q if q != 0 else _ZERO)


def mask_bank_account(account):
    """脱敏银行卡号/对公账号：前4 **** **** 后4；长度<=8掩码为****。"""
    s = "".join(str(account or "").split())
    if not s:
        return ""
    if len(s) <= 8:
        return "****"
    return f"{s[:4]} **** **** {s[-4:]}"


def _classify_draw_status(raw_status):
    try:
        code = int(raw_status)
    except (TypeError, ValueError):
        return "closed", "未知状态"
    label = DRAW_STATUS_LABELS.get(code, f"状态{code}")
    if code in PAID_DRAW_STATUS:
        return "paid", label
    if code in FROZEN_DRAW_STATUS:
        return "processing", label
    return "closed", label


def _month_keys(count):
    today = date.today()
    y, m = today.year, today.month
    keys = []
    for _ in range(count):
        keys.append(f"{y:04d}-{m:02d}")
        m -= 1
        if m == 0:
            m = 12
            y -= 1
    keys.reverse()
    return keys


def _month_start_datetime(ym):
    return f"{ym}-01 00:00:00"


def _fmt_dt(val):
    if val is None:
        return ""
    if isinstance(val, datetime):
        return val.strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(val, date):
        return val.strftime("%Y-%m-%d 00:00:00")
    return str(val)[:19]


def clear_cache():
    with _CACHE_LOCK:
        _CACHE.clear()


def _cache_get(key):
    now = time.time()
    with _CACHE_LOCK:
        item = _CACHE.get(key)
        if not item:
            return None
        expire_ts, payload = item
        if expire_ts <= now:
            _CACHE.pop(key, None)
            return None
        _CACHE.move_to_end(key)
        return copy.deepcopy(payload)


def _cache_set(key, payload, ttl=_CACHE_TTL_SECONDS):
    if ttl <= 0:
        return
    with _CACHE_LOCK:
        if key in _CACHE:
            _CACHE.pop(key, None)
        _CACHE[key] = (time.time() + ttl, copy.deepcopy(payload))
        while len(_CACHE) > _CACHE_MAX_SIZE:
            _CACHE.popitem(last=False)


def _probe_recon_daily(cur):
    """探测对账订单日宽表是否可用；缺失(1146)或为空时回退实时 SQL。"""
    try:
        cur.execute("SELECT COUNT(*) AS row_cnt, MAX(updated_at) AS max_updated_at FROM qrzd_stats_recon_daily")
        rows = cur.fetchall() or []
        row = rows[0] if rows else {}
        if int(row.get("row_cnt") or 0) > 0:
            return True, _fmt_dt(row.get("max_updated_at"))
        return False, ""
    except Exception as ex:
        code = ex.args[0] if getattr(ex, "args", None) else None
        if code == 1146:
            return False, ""
        raise


def _load_full_snapshot_uncached(trend_months):
    """查询全量累计分账订单与双渠道提款汇总（优先读日宽表，提款保持实时直查）。"""
    months = _month_keys(trend_months)
    month_start = _month_start_datetime(months[0])

    sql_orders_wide = """
        SELECT
            d.group_id,
            d.is_new_divide,
            MAX(g.name) AS group_name,
            SUM(d.order_count) AS order_count,
            SUM(d.gross_gmv) AS gross_gmv,
            SUM(d.refund_total) AS refund_total,
            SUM(d.platform_fee) AS platform_fee,
            SUM(d.net_receivable) AS net_receivable,
            SUM(d.guaranteed_receivable) AS guaranteed_receivable
        FROM qrzd_stats_recon_daily d
        LEFT JOIN qrzd_admin_group g ON g.id = d.group_id
        WHERE d.is_new_divide IN (0, 1, 2)
        GROUP BY d.group_id, d.is_new_divide
    """

    sql_orders = f"""
        SELECT
            t.group_id,
            t.is_new_divide,
            MAX(g.name) AS group_name,
            COUNT(*) AS order_count,
            SUM(IFNULL(t.receipt, 0)) AS gross_gmv,
            SUM(IFNULL(t.refund_fee, 0)) AS refund_total,
            SUM(ROUND((IFNULL(t.receipt, 0) - IFNULL(t.refund_fee, 0)) * 0.01, 2)) AS platform_fee,
            SUM((IFNULL(t.receipt, 0) - IFNULL(t.refund_fee, 0))
                - ROUND((IFNULL(t.receipt, 0) - IFNULL(t.refund_fee, 0)) * 0.01, 2)) AS net_receivable,
            SUM(CASE WHEN t.is_guarantee = 1
                THEN (IFNULL(t.receipt, 0) - IFNULL(t.refund_fee, 0))
                     - ROUND((IFNULL(t.receipt, 0) - IFNULL(t.refund_fee, 0)) * 0.01, 2)
                ELSE 0 END) AS guaranteed_receivable
        FROM qrzd_trade t
        LEFT JOIN qrzd_admin_group g ON g.id = t.group_id
        WHERE t.`status` = 0
          AND t.trade_status IN {STATUS_SQL}
          AND t.is_new_divide IN (0, 1, 2)
        GROUP BY t.group_id, t.is_new_divide
    """

    sql_wd_abc = """
        SELECT
            wd.group_id,
            MAX(g.name) AS group_name,
            MAX(wd.group_name) AS wd_group_name,
            COUNT(*) AS total_count,
            SUM(CASE WHEN wd.draw_status = 3 THEN IFNULL(wd.draw_money, 0) ELSE 0 END) AS paid_amount,
            SUM(CASE WHEN wd.draw_status IN (1, 2, 7, 8, 9, 10) THEN IFNULL(wd.draw_money, 0) ELSE 0 END) AS frozen_amount,
            SUM(CASE WHEN wd.draw_status IN (1, 2, 7, 8, 9, 10) THEN 1 ELSE 0 END) AS pending_count,
            SUM(CASE WHEN wd.draw_status = 3 THEN 1 ELSE 0 END) AS paid_count
        FROM qrzd_with_draw_abc wd
        LEFT JOIN qrzd_admin_group g ON g.id = wd.group_id
        WHERE wd.`status` = 0 AND wd.is_new_divide = 1
        GROUP BY wd.group_id
    """

    sql_wd_llpay = """
        SELECT
            wd.group_id,
            MAX(g.name) AS group_name,
            MAX(wd.group_name) AS wd_group_name,
            COUNT(*) AS total_count,
            SUM(CASE WHEN wd.draw_status = 3 THEN IFNULL(wd.draw_money, 0) ELSE 0 END) AS paid_amount,
            SUM(CASE WHEN wd.draw_status = 3 THEN IFNULL(wd.reply_draw_money, IFNULL(wd.draw_money, 0)) ELSE 0 END) AS applied_paid_amount,
            SUM(CASE WHEN wd.draw_status = 3 THEN ABS(IFNULL(wd.draw_money, 0) - IFNULL(wd.reply_draw_money, IFNULL(wd.draw_money, 0))) ELSE 0 END) AS reply_diff,
            SUM(CASE WHEN wd.draw_status = 3 THEN IFNULL(wd.fee_amount, 0) ELSE 0 END) AS llpay_fee_total,
            SUM(CASE WHEN wd.draw_status IN (1, 2, 7, 8, 9, 10) THEN IFNULL(wd.draw_money, 0) ELSE 0 END) AS frozen_amount,
            SUM(CASE WHEN wd.draw_status IN (1, 2, 7, 8, 9, 10) THEN 1 ELSE 0 END) AS pending_count,
            SUM(CASE WHEN wd.draw_status = 3 THEN 1 ELSE 0 END) AS paid_count
        FROM qrzd_with_draw_llpay wd
        LEFT JOIN qrzd_admin_group g ON g.id = wd.group_id
        WHERE wd.`status` = 0
        GROUP BY wd.group_id
    """

    sql_trend_orders_wide = """
        SELECT
            DATE_FORMAT(d.stat_date, '%%Y-%%m') AS ym,
            d.is_new_divide,
            SUM(IFNULL(d.net_receivable, 0)) AS net_receivable
        FROM qrzd_stats_recon_daily d
        WHERE d.is_new_divide IN (1, 2)
          AND d.stat_date >= %s
        GROUP BY DATE_FORMAT(d.stat_date, '%%Y-%%m'), d.is_new_divide
    """

    sql_trend_orders = f"""
        SELECT
            DATE_FORMAT(t.created_at, '%%Y-%%m') AS ym,
            t.is_new_divide,
            SUM((IFNULL(t.receipt, 0) - IFNULL(t.refund_fee, 0))
                - ROUND((IFNULL(t.receipt, 0) - IFNULL(t.refund_fee, 0)) * 0.01, 2)) AS net_receivable
        FROM qrzd_trade t
        WHERE t.`status` = 0
          AND t.trade_status IN {STATUS_SQL}
          AND t.is_new_divide IN (1, 2)
          AND t.created_at >= %s
        GROUP BY DATE_FORMAT(t.created_at, '%%Y-%%m'), t.is_new_divide
    """

    sql_trend_abc = """
        SELECT
            DATE_FORMAT(wd.created_at, '%%Y-%%m') AS ym,
            SUM(IFNULL(wd.draw_money, 0)) AS paid_amount
        FROM qrzd_with_draw_abc wd
        WHERE wd.`status` = 0
          AND wd.is_new_divide = 1
          AND wd.draw_status = 3
          AND wd.group_id IS NOT NULL
          AND wd.group_id > 0
          AND wd.created_at >= %s
        GROUP BY DATE_FORMAT(wd.created_at, '%%Y-%%m')
    """

    sql_trend_llpay = """
        SELECT
            DATE_FORMAT(wd.created_at, '%%Y-%%m') AS ym,
            SUM(IFNULL(wd.draw_money, 0)) AS paid_amount
        FROM qrzd_with_draw_llpay wd
        WHERE wd.`status` = 0
          AND wd.draw_status = 3
          AND wd.group_id IS NOT NULL
          AND wd.group_id > 0
          AND wd.created_at >= %s
        GROUP BY DATE_FORMAT(wd.created_at, '%%Y-%%m')
    """

    period_count_sem = None
    conn = core_service.get_db_connection(core_service.DB_CONFIG)
    try:
        with conn.cursor() as cur:
            use_wide, orders_updated_at = _probe_recon_daily(cur)
            cur.execute(sql_orders_wide if use_wide else sql_orders)
            order_rows = cur.fetchall() or []
            cur.execute(sql_wd_abc)
            wd_abc_rows = cur.fetchall() or []
            cur.execute(sql_wd_llpay)
            wd_llpay_rows = cur.fetchall() or []
            cur.execute(sql_trend_orders_wide if use_wide else sql_trend_orders, (month_start[:10] if use_wide else month_start,))
            trend_order_rows = cur.fetchall() or []
            cur.execute(sql_trend_abc, (month_start,))
            trend_abc_rows = cur.fetchall() or []
            cur.execute(sql_trend_llpay, (month_start,))
            trend_llpay_rows = cur.fetchall() or []
            if use_wide:
                d_expr = _period_sql_expr("d.stat_date", "semester")
                w_expr = _period_sql_expr("wd.created_at", "semester")
                pk_set = set()
                cur.execute(f"SELECT DISTINCT {d_expr} AS period_key, d.group_id, d.is_new_divide FROM qrzd_stats_recon_daily d WHERE d.is_new_divide IN (1, 2)")
                for r in (cur.fetchall() or []):
                    div = int(r.get("is_new_divide") or 0)
                    if div in (1, 2):
                        pk_set.add((str(r.get("period_key") or "未知时间"), int(r["group_id"]) if r.get("group_id") is not None else 0, "abc" if div == 1 else "llpay"))
                cur.execute(f"SELECT DISTINCT {w_expr} AS period_key, wd.group_id FROM qrzd_with_draw_abc wd WHERE wd.`status` = 0 AND wd.is_new_divide = 1 AND wd.group_id IS NOT NULL AND wd.group_id > 0")
                for r in (cur.fetchall() or []):
                    pk_set.add((str(r.get("period_key") or "未知时间"), int(r["group_id"]), "abc"))
                cur.execute(f"SELECT DISTINCT {w_expr} AS period_key, wd.group_id FROM qrzd_with_draw_llpay wd WHERE wd.`status` = 0 AND wd.group_id IS NOT NULL AND wd.group_id > 0")
                for r in (cur.fetchall() or []):
                    pk_set.add((str(r.get("period_key") or "未知时间"), int(r["group_id"]), "llpay"))
                period_count_sem = len(pk_set)
    finally:
        conn.close()

    buckets = {}

    def ensure_bucket(gid, ch):
        key = (gid, ch)
        if key not in buckets:
            buckets[key] = {
                "group_id": gid,
                "channel": ch,
                "channel_label": CHANNEL_LABELS[ch],
                "group_name": "",
                "wd_group_name": "",
                "order_count": 0,
                "gross_gmv": _ZERO,
                "refund_total": _ZERO,
                "platform_fee": _ZERO,
                "net_receivable": _ZERO,
                "guaranteed_receivable": _ZERO,
                "paid_amount": _ZERO,
                "applied_paid_amount": _ZERO,
                "frozen_amount": _ZERO,
                "pending_count": 0,
                "paid_count": 0,
                "reply_diff": _ZERO,
                "llpay_fee_total": _ZERO,
            }
        return buckets[key]

    legacy_abc = {
        "order_count": 0,
        "gross_gmv": _ZERO,
        "refund_total": _ZERO,
        "platform_fee": _ZERO,
        "net_receivable": _ZERO,
    }
    platform_fee_wd = {
        ch: {"receivable_fee": _ZERO, "paid_amount": _ZERO, "frozen_amount": _ZERO, "paid_count": 0, "pending_count": 0}
        for ch in ("abc", "llpay")
    }
    for r in order_rows:
        gid = int(r["group_id"]) if r.get("group_id") is not None else 0
        div = int(r.get("is_new_divide") or 0)
        if div == 0:
            legacy_abc["order_count"] += int(r.get("order_count") or 0)
            legacy_abc["gross_gmv"] += _to_dec(r.get("gross_gmv"))
            legacy_abc["refund_total"] += _to_dec(r.get("refund_total"))
            legacy_abc["platform_fee"] += _to_dec(r.get("platform_fee"))
            legacy_abc["net_receivable"] += _to_dec(r.get("net_receivable"))
            continue
        if div not in (1, 2):
            continue
        ch = "abc" if div == 1 else "llpay"
        platform_fee_wd[ch]["receivable_fee"] += _to_dec(r.get("platform_fee"))
        b = ensure_bucket(gid, ch)
        if r.get("group_name") and not b["group_name"]:
            b["group_name"] = str(r["group_name"]).strip()
        b["order_count"] += int(r.get("order_count") or 0)
        b["gross_gmv"] += _to_dec(r.get("gross_gmv"))
        b["refund_total"] += _to_dec(r.get("refund_total"))
        b["platform_fee"] += _to_dec(r.get("platform_fee"))
        b["net_receivable"] += _to_dec(r.get("net_receivable"))
        b["guaranteed_receivable"] += _to_dec(r.get("guaranteed_receivable"))

    for r in wd_abc_rows:
        gid = int(r["group_id"]) if r.get("group_id") is not None else 0
        if gid <= 0:
            pf = platform_fee_wd["abc"]
            pf["paid_amount"] += _to_dec(r.get("paid_amount"))
            pf["frozen_amount"] += _to_dec(r.get("frozen_amount"))
            pf["paid_count"] += int(r.get("paid_count") or 0)
            pf["pending_count"] += int(r.get("pending_count") or 0)
            continue
        b = ensure_bucket(gid, "abc")
        if r.get("group_name") and not b["group_name"]:
            b["group_name"] = str(r["group_name"]).strip()
        if r.get("wd_group_name") and not b["wd_group_name"]:
            b["wd_group_name"] = str(r["wd_group_name"]).strip()
        paid = _to_dec(r.get("paid_amount"))
        b["paid_amount"] += paid
        b["applied_paid_amount"] += paid
        b["frozen_amount"] += _to_dec(r.get("frozen_amount"))
        b["pending_count"] += int(r.get("pending_count") or 0)
        b["paid_count"] += int(r.get("paid_count") or 0)

    for r in wd_llpay_rows:
        gid = int(r["group_id"]) if r.get("group_id") is not None else 0
        if gid <= 0:
            pf = platform_fee_wd["llpay"]
            pf["paid_amount"] += _to_dec(r.get("paid_amount"))
            pf["frozen_amount"] += _to_dec(r.get("frozen_amount"))
            pf["paid_count"] += int(r.get("paid_count") or 0)
            pf["pending_count"] += int(r.get("pending_count") or 0)
            continue
        b = ensure_bucket(gid, "llpay")
        if r.get("group_name") and not b["group_name"]:
            b["group_name"] = str(r["group_name"]).strip()
        if r.get("wd_group_name") and not b["wd_group_name"]:
            b["wd_group_name"] = str(r["wd_group_name"]).strip()
        b["paid_amount"] += _to_dec(r.get("paid_amount"))
        b["applied_paid_amount"] += _to_dec(r.get("applied_paid_amount"))
        b["reply_diff"] += _to_dec(r.get("reply_diff"))
        b["llpay_fee_total"] += _to_dec(r.get("llpay_fee_total"))
        b["frozen_amount"] += _to_dec(r.get("frozen_amount"))
        b["pending_count"] += int(r.get("pending_count") or 0)
        b["paid_count"] += int(r.get("paid_count") or 0)

    items = []
    for b in buckets.values():
        gname = b["group_name"] or b["wd_group_name"] or f"组织#{b['group_id']}"
        net_rec = b["net_receivable"]
        paid = b["paid_amount"]
        frozen = b["frozen_amount"]
        available = (net_rec - paid - frozen).quantize(_CENT, rounding=ROUND_HALF_UP)
        reply_diff = b["reply_diff"].quantize(_CENT, rounding=ROUND_HALF_UP)
        reasons = []
        if available < _DIFF_NEG_THRESHOLD:
            reasons.append(f"账面余额为负（¥{_to_float(available):.2f}），可能存在超提或提款后退款")

        if reasons:
            st = "diff"
            diff_amt = available
        elif frozen > _ZERO:
            st = "pending"
            diff_amt = _ZERO
        else:
            st = "balanced"
            diff_amt = _ZERO

        if net_rec > _ZERO:
            payout_rate = float(((paid / net_rec) * Decimal("100")).quantize(_CENT, rounding=ROUND_HALF_UP))
        else:
            payout_rate = 0.0

        items.append({
            "group_id": b["group_id"],
            "group_name": gname,
            "channel": b["channel"],
            "channel_label": b["channel_label"],
            "order_count": b["order_count"],
            "gross_gmv": _to_float(b["gross_gmv"]),
            "refund_total": _to_float(b["refund_total"]),
            "platform_fee": _to_float(b["platform_fee"]),
            "net_receivable": _to_float(net_rec),
            "guaranteed_receivable": _to_float(b["guaranteed_receivable"]),
            "paid_amount": _to_float(paid),
            "applied_paid_amount": _to_float(b["applied_paid_amount"]),
            "frozen_amount": _to_float(frozen),
            "available_balance": _to_float(available),
            "pending_count": b["pending_count"],
            "paid_count": b["paid_count"],
            "reply_diff": _to_float(reply_diff),
            "llpay_fee_total": _to_float(b["llpay_fee_total"]),
            "diff_amount": _to_float(diff_amt),
            "diff_reason": "；".join(reasons),
            "payout_rate": payout_rate,
            "status": st,
            "status_label": SUMMARY_STATUS_LABELS[st],
        })

    trend_map = {
        "abc": {ym: {"net": _ZERO, "paid": _ZERO} for ym in months},
        "llpay": {ym: {"net": _ZERO, "paid": _ZERO} for ym in months},
    }
    for r in trend_order_rows:
        ym = str(r.get("ym") or "")
        div = int(r.get("is_new_divide") or 0)
        ch = "abc" if div == 1 else ("llpay" if div == 2 else "")
        if ch and ym in trend_map[ch]:
            trend_map[ch][ym]["net"] += _to_dec(r.get("net_receivable"))
    for r in trend_abc_rows:
        ym = str(r.get("ym") or "")
        if ym in trend_map["abc"]:
            trend_map["abc"][ym]["paid"] += _to_dec(r.get("paid_amount"))
    for r in trend_llpay_rows:
        ym = str(r.get("ym") or "")
        if ym in trend_map["llpay"]:
            trend_map["llpay"][ym]["paid"] += _to_dec(r.get("paid_amount"))

    trend_by_channel = {}
    for ch in ("abc", "llpay"):
        trend_by_channel[ch] = [
            {
                "month": ym,
                "net_receivable": _to_float(trend_map[ch][ym]["net"]),
                "paid_amount": _to_float(trend_map[ch][ym]["paid"]),
            }
            for ym in months
        ]

    wd_total_count = sum(int(r.get("total_count") or 0) for r in wd_abc_rows) + sum(int(r.get("total_count") or 0) for r in wd_llpay_rows)
    return {
        "items": items,
        "tab_counts": {
            "withdrawals": wd_total_count,
            "periods": period_count_sem,
        },
        "legacy_abc": {
            "order_count": legacy_abc["order_count"],
            "gross_gmv": _to_float(legacy_abc["gross_gmv"]),
            "refund_total": _to_float(legacy_abc["refund_total"]),
            "platform_fee": _to_float(legacy_abc["platform_fee"]),
            "net_receivable": _to_float(legacy_abc["net_receivable"]),
        },
        "platform_fee_by_channel": {
            c: {
                "receivable_fee": _to_float(v["receivable_fee"]),
                "paid_amount": _to_float(v["paid_amount"]),
                "frozen_amount": _to_float(v["frozen_amount"]),
                "paid_count": v["paid_count"],
                "pending_count": v["pending_count"],
            }
            for c, v in platform_fee_wd.items()
        },
        "months": months,
        "trend_by_channel": trend_by_channel,
        "data_source": "wide_table" if use_wide else "realtime",
        "orders_updated_at": orders_updated_at,
        "as_of": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }


def _get_full_snapshot(trend_months=6):
    key = ("overview", int(trend_months))
    cached = _cache_get(key)
    if cached is not None:
        return cached
    with _INFLIGHT_GUARD:
        entry = _INFLIGHT.get(key)
        if entry is None:
            entry = [threading.Lock(), 0]
            _INFLIGHT[key] = entry
        entry[1] += 1
        lock = entry[0]
    try:
        with lock:
            cached = _cache_get(key)
            if cached is not None:
                return cached
            payload = _load_full_snapshot_uncached(trend_months)
            ttl = _CACHE_TTL_SECONDS if payload.get("items") else 0
            _cache_set(key, payload, ttl=ttl)
            return copy.deepcopy(payload)
    finally:
        with _INFLIGHT_GUARD:
            cur = _INFLIGHT.get(key)
            if cur is not None:
                cur[1] -= 1
                if cur[1] <= 0:
                    _INFLIGHT.pop(key, None)


def _validate_overview_params(channel, status, sort_by, sort_dir, trend_months):
    ch = str(channel or "all").strip().lower()
    st = str(status or "all").strip().lower()
    sb = str(sort_by or "available_balance").strip()
    sd = str(sort_dir or "desc").strip().lower()
    if ch not in ALLOWED_CHANNELS:
        raise ValueError(f"不支持的渠道筛选: {channel}")
    if st not in ALLOWED_LEDGER_STATUS:
        raise ValueError(f"不支持的对账状态筛选: {status}")
    if sb not in ALLOWED_SORT_BY:
        raise ValueError(f"不支持的排序字段: {sort_by}")
    if sd not in ALLOWED_SORT_DIR:
        raise ValueError(f"不支持的排序方向: {sort_dir}")
    tm = int(trend_months or 6)
    if tm < 1 or tm > 24:
        raise ValueError("trend_months 必须在 1 到 24 之间")
    return ch, st, sb, sd, tm


def _slice_page(rows, page, page_size):
    total = len(rows)
    if page is None and page_size is None:
        return rows, total, 1, total
    ps = max(1, min(200, int(page_size or 20)))
    max_page = max(1, (total + ps - 1) // ps)
    p = max(1, min(int(page or 1), max_page))
    offset = (p - 1) * ps
    return rows[offset: offset + ps], total, p, ps


def get_overview(channel="all", status="all", q="", sort_by="available_balance", sort_dir="desc", trend_months=6, page=None, page_size=None):
    """获取组织渠道资金台账汇总（全量分账累计口径）。"""
    ch, st, sb, sd, tm = _validate_overview_params(channel, status, sort_by, sort_dir, trend_months)
    kw = str(q or "").strip().lower()
    snap = _get_full_snapshot(tm)

    rows = []
    for it in snap["items"]:
        if ch != "all" and it["channel"] != ch:
            continue
        if st != "all" and it["status"] != st:
            continue
        if kw:
            hay = f"{it['group_id']} {it['group_name']} {it['channel_label']}".lower()
            if kw not in hay:
                continue
        rows.append(it)

    reverse = sd == "desc"
    if sb == "diff_amount":
        rows.sort(key=lambda r: (abs(_to_dec(r["diff_amount"])), _to_dec(r["net_receivable"])), reverse=reverse)
    else:
        rows.sort(key=lambda r: (_to_dec(r.get(sb)), r["group_id"]), reverse=reverse)
    paged_rows, total_rows, cur_page, cur_page_size = _slice_page(rows, page, page_size)

    total_rec = sum((_to_dec(r["net_receivable"]) for r in rows), _ZERO)
    total_guaranteed = sum((_to_dec(r["guaranteed_receivable"]) for r in rows), _ZERO)
    total_paid = sum((_to_dec(r["paid_amount"]) for r in rows), _ZERO)
    total_frozen = sum((_to_dec(r["frozen_amount"]) for r in rows), _ZERO)
    total_available = sum((_to_dec(r["available_balance"]) for r in rows), _ZERO)
    total_orders = sum(int(r["order_count"] or 0) for r in rows)
    frozen_count = sum(int(r["pending_count"] or 0) for r in rows)
    groups_with_balance = sum(1 for r in rows if _to_dec(r["available_balance"]) > _ZERO)
    diff_rows = [r for r in rows if r["status"] == "diff"]
    diff_total = sum((abs(_to_dec(r["diff_amount"])) for r in diff_rows), _ZERO)
    payout_rate = float(((total_paid / total_rec) * Decimal("100")).quantize(_CENT, rounding=ROUND_HALF_UP)) if total_rec > _ZERO else 0.0

    org_agg = {}
    for r in rows:
        gid = r["group_id"]
        if gid not in org_agg:
            org_agg[gid] = {
                "group_id": gid,
                "group_name": r["group_name"],
                "abc_available": _ZERO,
                "llpay_available": _ZERO,
                "has_abc": False,
                "has_llpay": False,
                "total_available": _ZERO,
                "paid_amount": _ZERO,
                "frozen_amount": _ZERO,
                "net_receivable": _ZERO,
                "order_count": 0,
            }
        o = org_agg[gid]
        avail = _to_dec(r["available_balance"])
        if r["channel"] == "abc":
            o["abc_available"] += avail
            o["has_abc"] = True
        else:
            o["llpay_available"] += avail
            o["has_llpay"] = True
        o["total_available"] += avail
        o["paid_amount"] += _to_dec(r["paid_amount"])
        o["frozen_amount"] += _to_dec(r["frozen_amount"])
        o["net_receivable"] += _to_dec(r["net_receivable"])
        o["order_count"] += int(r["order_count"] or 0)
    org_list = sorted(org_agg.values(), key=lambda x: (x["total_available"], x["net_receivable"]), reverse=True)
    pos_org_total = sum((o["total_available"] for o in org_list if o["total_available"] > _ZERO), _ZERO)
    orgs_with_balance = sum(1 for o in org_list if o["total_available"] > _ZERO)
    unwithdrawn_by_org = [
        {
            "group_id": o["group_id"],
            "group_name": o["group_name"],
            "abc_available": _to_float(o["abc_available"]),
            "llpay_available": _to_float(o["llpay_available"]),
            "has_abc": o["has_abc"],
            "has_llpay": o["has_llpay"],
            "total_available": _to_float(o["total_available"]),
            "share_pct": float(((o["total_available"] / pos_org_total) * Decimal("100")).quantize(_CENT, rounding=ROUND_HALF_UP)) if (pos_org_total > _ZERO and o["total_available"] > _ZERO) else 0.0,
            "paid_amount": _to_float(o["paid_amount"]),
            "frozen_amount": _to_float(o["frozen_amount"]),
            "net_receivable": _to_float(o["net_receivable"]),
            "order_count": o["order_count"],
        }
        for o in org_list
    ]

    top_sorted = sorted(rows, key=lambda r: _to_dec(r["net_receivable"]), reverse=True)[:8]
    top_structure = [
        {
            "group_id": r["group_id"],
            "group_name": r["group_name"],
            "channel": r["channel"],
            "channel_label": r["channel_label"],
            "label": f"{r['group_name']} ({'农行' if r['channel'] == 'abc' else '连连'})",
            "paid_amount": r["paid_amount"],
            "available_balance": max(0.0, r["available_balance"]),
            "frozen_amount": r["frozen_amount"],
        }
        for r in top_sorted
    ]

    trend_by_ch = snap["trend_by_channel"]
    monthly_trend = []
    for i, ym in enumerate(snap["months"]):
        if ch == "abc":
            net_v = _to_dec(trend_by_ch["abc"][i]["net_receivable"])
            paid_v = _to_dec(trend_by_ch["abc"][i]["paid_amount"])
        elif ch == "llpay":
            net_v = _to_dec(trend_by_ch["llpay"][i]["net_receivable"])
            paid_v = _to_dec(trend_by_ch["llpay"][i]["paid_amount"])
        else:
            net_v = _to_dec(trend_by_ch["abc"][i]["net_receivable"]) + _to_dec(trend_by_ch["llpay"][i]["net_receivable"])
            paid_v = _to_dec(trend_by_ch["abc"][i]["paid_amount"]) + _to_dec(trend_by_ch["llpay"][i]["paid_amount"])
        monthly_trend.append({
            "month": ym,
            "net_receivable": _to_float(net_v),
            "paid_amount": _to_float(paid_v),
        })

    pf_by_ch = snap.get("platform_fee_by_channel") or {}
    pf_keys = ("abc", "llpay") if ch == "all" else (ch,)
    pf_rec = sum((_to_dec((pf_by_ch.get(k) or {}).get("receivable_fee")) for k in pf_keys), _ZERO)
    pf_paid = sum((_to_dec((pf_by_ch.get(k) or {}).get("paid_amount")) for k in pf_keys), _ZERO)
    pf_frozen = sum((_to_dec((pf_by_ch.get(k) or {}).get("frozen_amount")) for k in pf_keys), _ZERO)
    pf_paid_cnt = sum(int((pf_by_ch.get(k) or {}).get("paid_count") or 0) for k in pf_keys)
    pf_pend_cnt = sum(int((pf_by_ch.get(k) or {}).get("pending_count") or 0) for k in pf_keys)

    return {
        "as_of": snap["as_of"],
        "data_source": snap.get("data_source", "realtime"),
        "orders_updated_at": snap.get("orders_updated_at", ""),
        "scope_label": "全量累计（纯商户分账口径：农行新版 + 连连）",
        "filters": {"channel": ch, "status": st, "q": str(q or "").strip(), "sort_by": sb, "sort_dir": sd, "trend_months": tm},
        "kpi": {
            "total_receivable": _to_float(total_rec),
            "total_guaranteed": _to_float(total_guaranteed),
            "total_orders": total_orders,
            "total_paid": _to_float(total_paid),
            "payout_rate": payout_rate,
            "total_available": _to_float(total_available),
            "groups_with_balance": groups_with_balance,
            "orgs_with_balance": orgs_with_balance,
            "total_frozen": _to_float(total_frozen),
            "frozen_count": frozen_count,
            "diff_group_count": len(diff_rows),
            "diff_total_amount": _to_float(diff_total),
        },
        "legacy_abc": snap.get("legacy_abc") or {
            "order_count": 0,
            "gross_gmv": 0.0,
            "refund_total": 0.0,
            "platform_fee": 0.0,
            "net_receivable": 0.0,
        },
        "platform_fee_summary": {
            "receivable_fee": _to_float(pf_rec),
            "paid_amount": _to_float(pf_paid),
            "frozen_amount": _to_float(pf_frozen),
            "paid_count": pf_paid_cnt,
            "pending_count": pf_pend_cnt,
            "by_channel": pf_by_ch,
        },
        "charts": {
            "top_structure": top_structure,
            "monthly_trend": monthly_trend,
        },
        "items": paged_rows,
        "unwithdrawn_by_org": unwithdrawn_by_org,
        "tab_counts": snap.get("tab_counts") or {"withdrawals": 0, "periods": None},
        "total_rows": total_rows,
        "page": cur_page,
        "page_size": cur_page_size,
    }


def _query_channel_withdrawals(conn, channel, group_id=None, status="all", q="", q_range=None):
    if channel == "abc":
        sql = """
            SELECT
                wd.id,
                wd.no AS withdraw_no,
                wd.created_at,
                wd.updated_at,
                wd.group_id,
                COALESCE(NULLIF(g.name, ''), NULLIF(wd.group_name, ''), CONCAT('组织#', IFNULL(wd.group_id, 0))) AS group_name,
                wd.merchant_no,
                wd.account,
                wd.account_name,
                wd.bank_name,
                wd.draw_money,
                wd.draw_money AS actual_amount,
                0 AS fee_amount,
                0 AS is_transfer,
                wd.order_no,
                wd.draw_status,
                wd.refuse_reason,
                wd.fail_reason
            FROM qrzd_with_draw_abc wd
            LEFT JOIN qrzd_admin_group g ON g.id = wd.group_id
            WHERE wd.`status` = 0 AND wd.is_new_divide = 1
        """
    else:
        sql = """
            SELECT
                wd.id,
                wd.no AS withdraw_no,
                wd.created_at,
                wd.updated_at,
                wd.group_id,
                COALESCE(NULLIF(g.name, ''), NULLIF(wd.group_name, ''), CONCAT('组织#', IFNULL(wd.group_id, 0))) AS group_name,
                wd.merchant_no,
                wd.account,
                wd.account_name,
                wd.bank_name,
                IFNULL(wd.reply_draw_money, IFNULL(wd.draw_money, 0)) AS draw_money,
                IFNULL(wd.draw_money, 0) AS actual_amount,
                IFNULL(wd.fee_amount, 0) AS fee_amount,
                IFNULL(wd.is_transfer, 0) AS is_transfer,
                wd.order_no,
                wd.draw_status,
                wd.refuse_reason,
                wd.fail_reason
            FROM qrzd_with_draw_llpay wd
            LEFT JOIN qrzd_admin_group g ON g.id = wd.group_id
            WHERE wd.`status` = 0
        """

    params = []
    if group_id is not None:
        sql += " AND wd.group_id = %s"
        params.append(int(group_id))
    if status == "paid":
        sql += " AND wd.draw_status = 3"
    elif status == "processing":
        sql += " AND wd.draw_status IN (1, 2, 7, 8, 9, 10)"
    elif status == "closed":
        sql += " AND wd.draw_status IN (4, 5, 6)"
    if q_range is not None:
        sql += " AND wd.created_at >= %s AND wd.created_at < %s"
        params.extend(q_range)
    kw = str(q or "").strip()
    if kw:
        like = f"%{kw}%"
        sql += " AND (wd.no LIKE %s OR wd.merchant_no LIKE %s OR wd.order_no LIKE %s OR g.name LIKE %s OR wd.group_name LIKE %s)"
        params.extend([like, like, like, like, like])
    sql += " ORDER BY wd.created_at DESC, wd.id DESC"

    with conn.cursor() as cur:
        cur.execute(sql, tuple(params))
        raw_rows = cur.fetchall() or []

    out = []
    for r in raw_rows:
        st, raw_label = _classify_draw_status(r.get("draw_status"))
        draw_m = _to_dec(r.get("draw_money"))
        actual_m = _to_dec(r.get("actual_amount"))
        reply_diff = abs(draw_m - actual_m) if (channel == "llpay" and st == "paid") else _ZERO
        reason = str(r.get("refuse_reason") or "").strip() or str(r.get("fail_reason") or "").strip()
        gid = int(r["group_id"]) if r.get("group_id") is not None else 0
        out.append({
            "id": int(r.get("id") or 0),
            "source_key": f"{channel}-{int(r.get('id') or 0)}",
            "withdraw_no": str(r.get("withdraw_no") or "").strip(),
            "created_at": _fmt_dt(r.get("created_at")),
            "updated_at": _fmt_dt(r.get("updated_at")),
            "group_id": gid,
            "group_name": str(r.get("group_name") or f"组织#{gid}").strip(),
            "channel": channel,
            "channel_label": CHANNEL_LABELS[channel],
            "merchant_no": str(r.get("merchant_no") or "").strip(),
            "account_mask": mask_bank_account(r.get("account")),
            "account_name": str(r.get("account_name") or "").strip(),
            "bank_name": str(r.get("bank_name") or "").strip(),
            "draw_money": _to_float(draw_m),
            "actual_amount": _to_float(actual_m),
            "reply_diff": _to_float(reply_diff),
            "fee_amount": _to_float(r.get("fee_amount")),
            "is_transfer": int(r.get("is_transfer") or 0),
            "order_no": str(r.get("order_no") or "").strip(),
            "raw_status": int(r.get("draw_status") or 0),
            "raw_status_label": raw_label,
            "status": st,
            "status_label": WD_STATUS_LABELS.get(st, raw_label),
            "reason": reason,
        })
    return out


def list_withdrawals(group_id=None, channel="all", status="all", q="", start=None, end=None, page=1, page_size=50):
    """查询合并后的只读提款记录明细（农行新版 + 连连，Python 合并排序避免 collation 冲突）。"""
    ch = str(channel or "all").strip().lower()
    st = str(status or "all").strip().lower()
    if ch not in ALLOWED_CHANNELS:
        raise ValueError(f"不支持的渠道筛选: {channel}")
    if st not in ALLOWED_WD_STATUS:
        raise ValueError(f"不支持的提款状态筛选: {status}")
    q_range = None
    if start is not None or end is not None:
        stats_service.validate_date_range_params(start, end)
        q_range = core_service.to_half_open_range(start, end)
    p = max(1, int(page or 1))
    ps = max(1, min(200, int(page_size or 50)))

    conn = core_service.get_db_connection(core_service.DB_CONFIG)
    try:
        merged = []
        if ch in ("all", "abc"):
            merged.extend(_query_channel_withdrawals(conn, "abc", group_id=group_id, status=st, q=q, q_range=q_range))
        if ch in ("all", "llpay"):
            merged.extend(_query_channel_withdrawals(conn, "llpay", group_id=group_id, status=st, q=q, q_range=q_range))
    finally:
        conn.close()

    merged.sort(key=lambda r: (r["created_at"], r["id"]), reverse=True)
    total = len(merged)
    offset = (p - 1) * ps
    return {
        "items": merged[offset: offset + ps],
        "total": total,
        "page": p,
        "page_size": ps,
    }


def list_withdrawals_all(group_id=None, channel="all", status="all", q="", start=None, end=None, max_rows=EXPORT_WITHDRAWALS_MAX_ROWS):
    """导出专用：获取筛选后的全量提款记录明细（带安全上限）。"""
    ch = str(channel or "all").strip().lower()
    st = str(status or "all").strip().lower()
    if ch not in ALLOWED_CHANNELS:
        raise ValueError(f"不支持的渠道筛选: {channel}")
    if st not in ALLOWED_WD_STATUS:
        raise ValueError(f"不支持的提款状态筛选: {status}")
    q_range = None
    if start is not None or end is not None:
        stats_service.validate_date_range_params(start, end)
        q_range = core_service.to_half_open_range(start, end)

    conn = core_service.get_db_connection(core_service.DB_CONFIG)
    try:
        merged = []
        if ch in ("all", "abc"):
            merged.extend(_query_channel_withdrawals(conn, "abc", group_id=group_id, status=st, q=q, q_range=q_range))
        if ch in ("all", "llpay"):
            merged.extend(_query_channel_withdrawals(conn, "llpay", group_id=group_id, status=st, q=q, q_range=q_range))
    finally:
        conn.close()

    merged.sort(key=lambda r: (r["created_at"], r["id"]), reverse=True)
    return merged[:max_rows], len(merged) > max_rows


def get_group_channel_detail(group_id, channel, page=1, page_size=50):
    """查询指定 (group_id, channel) 的资金恒等式明细与提款流水。"""
    ch = str(channel or "").strip().lower()
    if ch not in ("abc", "llpay"):
        raise ValueError(f"明细查询 channel 仅支持 abc 或 llpay: {channel}")
    gid = int(group_id)
    snap = _get_full_snapshot(6)
    summary = next((it for it in snap["items"] if it["group_id"] == gid and it["channel"] == ch), None)
    if summary is None:
        summary = {
            "group_id": gid,
            "group_name": f"组织#{gid}",
            "channel": ch,
            "channel_label": CHANNEL_LABELS[ch],
            "order_count": 0,
            "gross_gmv": 0.0,
            "refund_total": 0.0,
            "platform_fee": 0.0,
            "net_receivable": 0.0,
            "guaranteed_receivable": 0.0,
            "paid_amount": 0.0,
            "applied_paid_amount": 0.0,
            "frozen_amount": 0.0,
            "available_balance": 0.0,
            "pending_count": 0,
            "paid_count": 0,
            "reply_diff": 0.0,
            "llpay_fee_total": 0.0,
            "diff_amount": 0.0,
            "diff_reason": "",
            "payout_rate": 0.0,
            "status": "balanced",
            "status_label": SUMMARY_STATUS_LABELS["balanced"],
        }
    withdrawals = list_withdrawals(group_id=gid, channel=ch, status="all", page=page, page_size=page_size)
    return {
        "as_of": snap["as_of"],
        "summary": summary,
        "withdrawals": withdrawals,
    }


def _period_sql_expr(col, granularity):
    if granularity == "year":
        return f"CASE WHEN {col} IS NULL OR {col} < '2020-01-01' THEN '未知时间' ELSE CAST(YEAR({col}) AS CHAR) END"
    return (
        f"CASE "
        f"WHEN {col} IS NULL OR {col} < '2020-01-01' THEN '未知时间' "
        f"WHEN MONTH({col}) BETWEEN 2 AND 7 THEN CONCAT(YEAR({col}), ' 春季') "
        f"WHEN MONTH({col}) = 1 THEN CONCAT(YEAR({col}) - 1, ' 秋季') "
        f"ELSE CONCAT(YEAR({col}), ' 秋季') "
        f"END"
    )


def _period_label(key, granularity):
    if key == "未知时间":
        return "未知时间"
    if granularity == "year":
        return f"{key}年"
    return key


def _period_sort_tuple(key, granularity):
    if key == "未知时间":
        return (0, 0)
    if granularity == "year":
        try:
            return (int(key), 0)
        except ValueError:
            return (0, 0)
    parts = str(key).split()
    if len(parts) == 2:
        try:
            yr = int(parts[0])
            half = 0 if parts[1] == "春季" else 1
            return (yr, half)
        except ValueError:
            return (0, 0)
    return (0, 0)


def _load_period_snapshot_uncached(granularity):
    """按学期或自然年只读聚合各组织渠道订单总额与同期提款结算额（优先读日宽表）。"""
    t_expr = _period_sql_expr("t.created_at", granularity)
    d_expr = _period_sql_expr("d.stat_date", granularity)
    w_expr = _period_sql_expr("wd.created_at", granularity)

    sql_orders_wide = f"""
        SELECT
            {d_expr} AS period_key,
            d.group_id,
            d.is_new_divide,
            MAX(g.name) AS group_name,
            SUM(d.order_count) AS order_count,
            SUM(d.gross_gmv) AS gross_gmv,
            SUM(d.refund_total) AS refund_total,
            SUM(d.platform_fee) AS platform_fee,
            SUM(d.net_receivable) AS net_receivable
        FROM qrzd_stats_recon_daily d
        LEFT JOIN qrzd_admin_group g ON g.id = d.group_id
        WHERE d.is_new_divide IN (1, 2)
        GROUP BY {d_expr}, d.group_id, d.is_new_divide
    """

    sql_orders = f"""
        SELECT
            {t_expr} AS period_key,
            t.group_id,
            t.is_new_divide,
            MAX(g.name) AS group_name,
            COUNT(*) AS order_count,
            SUM(IFNULL(t.receipt, 0)) AS gross_gmv,
            SUM(IFNULL(t.refund_fee, 0)) AS refund_total,
            SUM(ROUND((IFNULL(t.receipt, 0) - IFNULL(t.refund_fee, 0)) * 0.01, 2)) AS platform_fee,
            SUM((IFNULL(t.receipt, 0) - IFNULL(t.refund_fee, 0))
                - ROUND((IFNULL(t.receipt, 0) - IFNULL(t.refund_fee, 0)) * 0.01, 2)) AS net_receivable
        FROM qrzd_trade t
        LEFT JOIN qrzd_admin_group g ON g.id = t.group_id
        WHERE t.`status` = 0
          AND t.trade_status IN {STATUS_SQL}
          AND t.is_new_divide IN (1, 2)
        GROUP BY {t_expr}, t.group_id, t.is_new_divide
    """

    sql_wd_abc = f"""
        SELECT
            {w_expr} AS period_key,
            wd.group_id,
            MAX(g.name) AS group_name,
            MAX(wd.group_name) AS wd_group_name,
            SUM(CASE WHEN wd.draw_status = 3 THEN IFNULL(wd.draw_money, 0) ELSE 0 END) AS paid_amount,
            SUM(CASE WHEN wd.draw_status IN (1, 2, 7, 8, 9, 10) THEN IFNULL(wd.draw_money, 0) ELSE 0 END) AS frozen_amount,
            SUM(CASE WHEN wd.draw_status = 3 THEN 1 ELSE 0 END) AS paid_count,
            SUM(CASE WHEN wd.draw_status IN (1, 2, 7, 8, 9, 10) THEN 1 ELSE 0 END) AS pending_count
        FROM qrzd_with_draw_abc wd
        LEFT JOIN qrzd_admin_group g ON g.id = wd.group_id
        WHERE wd.`status` = 0 AND wd.is_new_divide = 1
        GROUP BY {w_expr}, wd.group_id
    """

    sql_wd_llpay = f"""
        SELECT
            {w_expr} AS period_key,
            wd.group_id,
            MAX(g.name) AS group_name,
            MAX(wd.group_name) AS wd_group_name,
            SUM(CASE WHEN wd.draw_status = 3 THEN IFNULL(wd.draw_money, 0) ELSE 0 END) AS paid_amount,
            SUM(CASE WHEN wd.draw_status IN (1, 2, 7, 8, 9, 10) THEN IFNULL(wd.draw_money, 0) ELSE 0 END) AS frozen_amount,
            SUM(CASE WHEN wd.draw_status = 3 THEN 1 ELSE 0 END) AS paid_count,
            SUM(CASE WHEN wd.draw_status IN (1, 2, 7, 8, 9, 10) THEN 1 ELSE 0 END) AS pending_count
        FROM qrzd_with_draw_llpay wd
        LEFT JOIN qrzd_admin_group g ON g.id = wd.group_id
        WHERE wd.`status` = 0
        GROUP BY {w_expr}, wd.group_id
    """

    conn = core_service.get_db_connection(core_service.DB_CONFIG)
    try:
        with conn.cursor() as cur:
            use_wide, orders_updated_at = _probe_recon_daily(cur)
            cur.execute(sql_orders_wide if use_wide else sql_orders)
            order_rows = cur.fetchall() or []
            cur.execute(sql_wd_abc)
            wd_abc_rows = cur.fetchall() or []
            cur.execute(sql_wd_llpay)
            wd_llpay_rows = cur.fetchall() or []
    finally:
        conn.close()

    buckets = {}

    def ensure_bucket(pkey, gid, ch):
        key = (pkey, gid, ch)
        if key not in buckets:
            buckets[key] = {
                "period_key": pkey,
                "period_label": _period_label(pkey, granularity),
                "group_id": gid,
                "channel": ch,
                "channel_label": CHANNEL_LABELS[ch],
                "group_name": "",
                "wd_group_name": "",
                "order_count": 0,
                "gross_gmv": _ZERO,
                "refund_total": _ZERO,
                "platform_fee": _ZERO,
                "net_receivable": _ZERO,
                "paid_amount": _ZERO,
                "frozen_amount": _ZERO,
                "paid_count": 0,
                "pending_count": 0,
            }
        return buckets[key]

    platform_by_period = {}

    def ensure_platform_bucket(pkey, ch):
        key = (pkey, ch)
        if key not in platform_by_period:
            platform_by_period[key] = {
                "period_key": pkey,
                "channel": ch,
                "receivable_fee": _ZERO,
                "paid_amount": _ZERO,
                "frozen_amount": _ZERO,
                "paid_count": 0,
                "pending_count": 0,
            }
        return platform_by_period[key]

    for r in order_rows:
        pkey = str(r.get("period_key") or "未知时间")
        gid = int(r["group_id"]) if r.get("group_id") is not None else 0
        div = int(r.get("is_new_divide") or 0)
        if div not in (1, 2):
            continue
        ch = "abc" if div == 1 else "llpay"
        ensure_platform_bucket(pkey, ch)["receivable_fee"] += _to_dec(r.get("platform_fee"))
        b = ensure_bucket(pkey, gid, ch)
        if r.get("group_name") and not b["group_name"]:
            b["group_name"] = str(r["group_name"]).strip()
        b["order_count"] += int(r.get("order_count") or 0)
        b["gross_gmv"] += _to_dec(r.get("gross_gmv"))
        b["refund_total"] += _to_dec(r.get("refund_total"))
        b["platform_fee"] += _to_dec(r.get("platform_fee"))
        b["net_receivable"] += _to_dec(r.get("net_receivable"))

    for ch, src_rows in (("abc", wd_abc_rows), ("llpay", wd_llpay_rows)):
        for r in src_rows:
            pkey = str(r.get("period_key") or "未知时间")
            gid = int(r["group_id"]) if r.get("group_id") is not None else 0
            if gid <= 0:
                pf = ensure_platform_bucket(pkey, ch)
                pf["paid_amount"] += _to_dec(r.get("paid_amount"))
                pf["frozen_amount"] += _to_dec(r.get("frozen_amount"))
                pf["paid_count"] += int(r.get("paid_count") or 0)
                pf["pending_count"] += int(r.get("pending_count") or 0)
                continue
            b = ensure_bucket(pkey, gid, ch)
            if r.get("group_name") and not b["group_name"]:
                b["group_name"] = str(r["group_name"]).strip()
            if r.get("wd_group_name") and not b["wd_group_name"]:
                b["wd_group_name"] = str(r["wd_group_name"]).strip()
            b["paid_amount"] += _to_dec(r.get("paid_amount"))
            b["frozen_amount"] += _to_dec(r.get("frozen_amount"))
            b["paid_count"] += int(r.get("paid_count") or 0)
            b["pending_count"] += int(r.get("pending_count") or 0)

    items = []
    for b in buckets.values():
        gname = b["group_name"] or b["wd_group_name"] or f"组织#{b['group_id']}"
        net_rec = b["net_receivable"]
        paid = b["paid_amount"]
        frozen = b["frozen_amount"]
        net_diff = (net_rec - paid - frozen).quantize(_CENT, rounding=ROUND_HALF_UP)
        payout_rate = float(((paid / net_rec) * Decimal("100")).quantize(_CENT, rounding=ROUND_HALF_UP)) if net_rec > _ZERO else 0.0
        items.append({
            "period_key": b["period_key"],
            "period_label": b["period_label"],
            "group_id": b["group_id"],
            "group_name": gname,
            "channel": b["channel"],
            "channel_label": b["channel_label"],
            "order_count": b["order_count"],
            "gross_gmv": _to_float(b["gross_gmv"]),
            "refund_total": _to_float(b["refund_total"]),
            "platform_fee": _to_float(b["platform_fee"]),
            "net_receivable": _to_float(net_rec),
            "paid_amount": _to_float(paid),
            "frozen_amount": _to_float(frozen),
            "net_diff": _to_float(net_diff),
            "payout_rate": payout_rate,
            "paid_count": b["paid_count"],
            "pending_count": b["pending_count"],
        })

    return {
        "granularity": granularity,
        "items": items,
        "platform_by_period": [
            {
                "period_key": v["period_key"],
                "channel": v["channel"],
                "receivable_fee": _to_float(v["receivable_fee"]),
                "paid_amount": _to_float(v["paid_amount"]),
                "frozen_amount": _to_float(v["frozen_amount"]),
                "paid_count": v["paid_count"],
                "pending_count": v["pending_count"],
            }
            for v in platform_by_period.values()
        ],
        "data_source": "wide_table" if use_wide else "realtime",
        "orders_updated_at": orders_updated_at,
        "as_of": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }


def _get_period_snapshot(granularity):
    key = ("periods", granularity)
    cached = _cache_get(key)
    if cached is not None:
        return cached
    with _INFLIGHT_GUARD:
        entry = _INFLIGHT.get(key)
        if entry is None:
            entry = [threading.Lock(), 0]
            _INFLIGHT[key] = entry
        entry[1] += 1
        lock = entry[0]
    try:
        with lock:
            cached = _cache_get(key)
            if cached is not None:
                return cached
            payload = _load_period_snapshot_uncached(granularity)
            ttl = _CACHE_TTL_SECONDS if payload.get("items") else 0
            _cache_set(key, payload, ttl=ttl)
            return copy.deepcopy(payload)
    finally:
        with _INFLIGHT_GUARD:
            cur = _INFLIGHT.get(key)
            if cur is not None:
                cur[1] -= 1
                if cur[1] <= 0:
                    _INFLIGHT.pop(key, None)


def get_period_settlement(granularity="semester", period="all", channel="all", q="", sort_by="gross_gmv", sort_dir="desc", page=None, page_size=None):
    """查询每学期 / 每年各组织渠道总金额与同期结算汇总（纯只读分账口径）。"""
    gran = str(granularity or "semester").strip().lower()
    ch = str(channel or "all").strip().lower()
    sb = str(sort_by or "gross_gmv").strip()
    sd = str(sort_dir or "desc").strip().lower()
    per = str(period or "all").strip()
    if gran not in ALLOWED_GRANULARITIES:
        raise ValueError(f"不支持的周期粒度: {granularity}")
    if ch not in ALLOWED_CHANNELS:
        raise ValueError(f"不支持的渠道筛选: {channel}")
    if sb not in ALLOWED_PERIOD_SORT_BY:
        raise ValueError(f"不支持的排序字段: {sort_by}")
    if sd not in ALLOWED_SORT_DIR:
        raise ValueError(f"不支持的排序方向: {sort_dir}")

    snap = _get_period_snapshot(gran)
    kw = str(q or "").strip().lower()

    ch_kw_rows = []
    for it in snap["items"]:
        if ch != "all" and it["channel"] != ch:
            continue
        if kw:
            hay = f"{it['group_id']} {it['group_name']} {it['channel_label']} {it['period_label']}".lower()
            if kw not in hay:
                continue
        ch_kw_rows.append(it)

    all_period_keys = sorted(
        {it["period_key"] for it in snap["items"]},
        key=lambda k: _period_sort_tuple(k, gran),
        reverse=True,
    )
    available_periods = [{"key": k, "label": _period_label(k, gran)} for k in all_period_keys]

    period_agg = {}
    for it in ch_kw_rows:
        pk = it["period_key"]
        if pk not in period_agg:
            period_agg[pk] = {
                "period_key": pk,
                "period_label": it["period_label"],
                "group_set": set(),
                "order_count": 0,
                "gross_gmv": _ZERO,
                "refund_total": _ZERO,
                "platform_fee": _ZERO,
                "net_receivable": _ZERO,
                "paid_amount": _ZERO,
                "frozen_amount": _ZERO,
                "paid_count": 0,
                "pending_count": 0,
            }
        agg = period_agg[pk]
        agg["group_set"].add((it["group_id"], it["channel"]))
        agg["order_count"] += int(it["order_count"] or 0)
        agg["gross_gmv"] += _to_dec(it["gross_gmv"])
        agg["refund_total"] += _to_dec(it["refund_total"])
        agg["platform_fee"] += _to_dec(it["platform_fee"])
        agg["net_receivable"] += _to_dec(it["net_receivable"])
        agg["paid_amount"] += _to_dec(it["paid_amount"])
        agg["frozen_amount"] += _to_dec(it["frozen_amount"])
        agg["paid_count"] += int(it["paid_count"] or 0)
        agg["pending_count"] += int(it["pending_count"] or 0)

    period_totals = []
    for pk in sorted(period_agg.keys(), key=lambda k: _period_sort_tuple(k, gran), reverse=True):
        agg = period_agg[pk]
        net_rec = agg["net_receivable"]
        paid = agg["paid_amount"]
        frozen = agg["frozen_amount"]
        net_diff = (net_rec - paid - frozen).quantize(_CENT, rounding=ROUND_HALF_UP)
        pr = float(((paid / net_rec) * Decimal("100")).quantize(_CENT, rounding=ROUND_HALF_UP)) if net_rec > _ZERO else 0.0
        period_totals.append({
            "period_key": pk,
            "period_label": agg["period_label"],
            "group_count": len(agg["group_set"]),
            "order_count": agg["order_count"],
            "gross_gmv": _to_float(agg["gross_gmv"]),
            "refund_total": _to_float(agg["refund_total"]),
            "platform_fee": _to_float(agg["platform_fee"]),
            "net_receivable": _to_float(net_rec),
            "paid_amount": _to_float(paid),
            "frozen_amount": _to_float(frozen),
            "net_diff": _to_float(net_diff),
            "payout_rate": pr,
            "paid_count": agg["paid_count"],
            "pending_count": agg["pending_count"],
        })

    rows = [it for it in ch_kw_rows if per == "all" or it["period_key"] == per]
    reverse = sd == "desc"
    rows.sort(
        key=lambda r: (_period_sort_tuple(r["period_key"], gran), _to_dec(r.get(sb)), r["group_id"])
        if per == "all"
        else (_to_dec(r.get(sb)), r["group_id"]),
        reverse=reverse,
    )
    paged_rows, total_rows, cur_page, cur_page_size = _slice_page(rows, page, page_size)

    k_gmv = sum((_to_dec(r["gross_gmv"]) for r in rows), _ZERO)
    k_net = sum((_to_dec(r["net_receivable"]) for r in rows), _ZERO)
    k_paid = sum((_to_dec(r["paid_amount"]) for r in rows), _ZERO)
    k_frozen = sum((_to_dec(r["frozen_amount"]) for r in rows), _ZERO)
    k_diff = (k_net - k_paid - k_frozen).quantize(_CENT, rounding=ROUND_HALF_UP)
    k_orders = sum(int(r["order_count"] or 0) for r in rows)
    k_rate = float(((k_paid / k_net) * Decimal("100")).quantize(_CENT, rounding=ROUND_HALF_UP)) if k_net > _ZERO else 0.0

    pf_rows = [
        v for v in (snap.get("platform_by_period") or [])
        if (ch == "all" or v["channel"] == ch) and (per == "all" or v["period_key"] == per)
    ]
    pf_rec = sum((_to_dec(v["receivable_fee"]) for v in pf_rows), _ZERO)
    pf_paid = sum((_to_dec(v["paid_amount"]) for v in pf_rows), _ZERO)
    pf_frozen = sum((_to_dec(v["frozen_amount"]) for v in pf_rows), _ZERO)
    pf_paid_cnt = sum(int(v["paid_count"] or 0) for v in pf_rows)
    pf_pend_cnt = sum(int(v["pending_count"] or 0) for v in pf_rows)

    return {
        "as_of": snap["as_of"],
        "data_source": snap.get("data_source", "realtime"),
        "orders_updated_at": snap.get("orders_updated_at", ""),
        "granularity": gran,
        "scope_label": "按发生时间对照（纯商户口径，已拆出平台 1% 服务费提款）：订单按订单创建时间归属学期/年份，已结算按提款单创建时间归属",
        "available_periods": available_periods,
        "period_totals": period_totals,
        "platform_summary": {
            "receivable_fee": _to_float(pf_rec),
            "paid_amount": _to_float(pf_paid),
            "frozen_amount": _to_float(pf_frozen),
            "paid_count": pf_paid_cnt,
            "pending_count": pf_pend_cnt,
        },
        "kpi": {
            "gross_gmv": _to_float(k_gmv),
            "net_receivable": _to_float(k_net),
            "paid_amount": _to_float(k_paid),
            "frozen_amount": _to_float(k_frozen),
            "net_diff": _to_float(k_diff),
            "order_count": k_orders,
            "payout_rate": k_rate,
        },
        "items": paged_rows,
        "total_rows": total_rows,
        "page": cur_page,
        "page_size": cur_page_size,
    }
