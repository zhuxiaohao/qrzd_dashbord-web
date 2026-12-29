# -*- coding: utf-8 -*-
"""
报表订阅：周报 / 月报 自动生成（Excel 多 Sheet，存 backend/reports/）
  - 周报：上周一 ~ 上周日（或最近 7 天完整日），文件名 经营周报_YYYYMMDD.xlsx
  - 月报：上个自然月，文件名 经营月报_YYYYMM.xlsx
  - 由 scheduler 每周一 08:00 / 每月 1 日 08:00 自动生成；也可在工作台手动生成
  - 推送通道（邮件/企微）需另行配置，当前落盘到 backend/reports/ 供下载
"""
import os
import tempfile
import threading
from datetime import date, datetime, timedelta

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

import core_service
import stats_service

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
REPORT_DIR = os.path.join(BASE_DIR, "reports")
_REPORT_GEN_LOCK = threading.Lock()


class ReportBusyError(RuntimeError):
    """经营报表正在生成（锁竞争）。"""


def _sheet(ws, headers, rows):
    ws.append([core_service.sanitize_spreadsheet_cell(h) for h in headers])
    for cell in ws[1]:
        cell.font = Font(bold=True)
        cell.fill = PatternFill("solid", fgColor="E2E8F0")
        cell.alignment = Alignment(vertical="center")
    for row in rows:
        ws.append([core_service.sanitize_spreadsheet_cell(v) for v in row])
    for i, h in enumerate(headers, 1):
        ws.column_dimensions[get_column_letter(i)].width = max(12, min(48, len(str(h)) * 2 + 4))
    ws.freeze_panes = "A2"


def _period(kind):
    today = date.today()
    if kind == "monthly":
        first_this = today.replace(day=1)
        end = first_this - timedelta(days=1)
        start = end.replace(day=1)
        return "monthly", start, end
    end = today - timedelta(days=1)
    start = end - timedelta(days=6)
    return "weekly", start, end


def _lock_conn():
    return core_service.get_db_connection(core_service.DB_CONFIG, pooled=False)


def generate(kind="weekly"):
    norm_kind = ("weekly" if kind is None else str(kind)).strip().lower()
    if norm_kind not in ("weekly", "monthly"):
        raise ValueError("kind 仅支持 weekly / monthly")
    if not _REPORT_GEN_LOCK.acquire(timeout=1):
        raise ReportBusyError("当前正在生成报表，请稍后重试")
    lock_conn = None
    got_db_lock = False
    try:
        lock_conn = _lock_conn()
        with lock_conn.cursor() as lcur:
            lcur.execute("SELECT GET_LOCK('qrzd_report_gen', 0) AS lk")
            lrow = lcur.fetchone()
            got_db_lock = bool(lrow and (lrow.get("lk") == 1 if isinstance(lrow, dict) else lrow[0] == 1))
        if not got_db_lock:
            raise ReportBusyError("当前正在生成报表，请稍后重试")
        return _generate_locked(norm_kind)
    finally:
        if lock_conn is not None:
            if got_db_lock:
                try:
                    with lock_conn.cursor() as lcur:
                        lcur.execute("SELECT RELEASE_LOCK('qrzd_report_gen')")
                except Exception:
                    pass
            try:
                lock_conn.close()
            except Exception:
                pass
        _REPORT_GEN_LOCK.release()


def _generate_locked(kind="weekly"):
    kind, start, end = _period(kind)
    span = (end - start).days + 1
    s, e = start.isoformat(), end.isoformat()

    biz = stats_service.get_business_analytics(span, start=s, end=e)
    pay = stats_service.get_pay_analytics(span, start=s, end=e)
    pack = stats_service.get_product_analytics(span, 10, start=s, end=e)
    sch = stats_service.get_school_analytics(span, start=s, end=e, limit=10)
    sub = stats_service.get_subscription_analytics(365)

    title = "经营月报" if kind == "monthly" else "经营周报"
    fname = f"{title}_{end.strftime('%Y%m%d') if kind == 'weekly' else end.strftime('%Y%m')}.xlsx"

    wb = Workbook()
    ws = wb.active
    ws.title = "概览"
    bs, bc = biz["summary"], biz.get("compare", {})
    _sheet(ws, ["指标", "本期", "环比(%)"], [
        ["统计区间", f"{s} ~ {e}", ""],
        ["订单数", bs["orders"], bc.get("orders")],
        ["GMV(元)", bs["gmv"], bc.get("gmv")],
        ["下单用户数", bs["users"], bc.get("users")],
        ["单均金额(元)", bs["avg_order_value"], bc.get("avg_order_value")],
        ["人均订单数", bs["orders_per_user"], bc.get("orders_per_user")],
        ["退款率(%)", bs["refund_rate"], bc.get("refund_rate")],
        ["支付转化率(%)", pay["summary"]["conv_rate"], ""],
        ["未支付订单数", pay["summary"]["orders_unpaid"], ""],
        ["已支付GMV(元)", pay["summary"]["gmv_paid"], ""],
        ["平均支付耗时(分钟)", pay["summary"]["avg_pay_minutes"] if pay["summary"]["avg_pay_minutes"] is not None else "—", ""],
        ["近1年续订率(%, 全部月份)", sub["summary"]["renewal_rate"], ""],
        ["近1年续订率(%, 观察期已满)", sub["summary"]["mature_renewal_rate"], ""],
    ])

    ws2 = wb.create_sheet("经营趋势")
    _sheet(ws2, ["日期", "订单数", "下单用户", "GMV"], [
        [r["label"], r["orders"], r["users"], r["gmv"]] for r in biz["trend_daily"]
    ])

    ws3 = wb.create_sheet("套餐TOP10")
    _sheet(ws3, ["排名", "套餐ID", "套餐名称", "订单数", "GMV"], [
        [i + 1, r["item_pack_id"], r["title"], r["orders"], r["gmv"]] for i, r in enumerate(pack["packs"])
    ])

    ws4 = wb.create_sheet("学校TOP10")
    _sheet(ws4, ["排名", "学校", "省", "市", "订单数", "GMV", "GMV占比(%)"], [
        [r["rank"], r["school_name"], r["province_name"], r["city_name"], r["orders"], r["gmv"], r["share_gmv"]]
        for r in sch["schools"]
    ])

    ws5 = wb.create_sheet("支付转化")
    _sheet(ws5, ["渠道", "下单总数", "已支付", "未支付", "支付转化率(%)", "已支付GMV"], [
        [c["name"], c["orders_total"], c["orders_paid"], c["orders_unpaid"], c["conv_rate"], c["gmv_paid"]]
        for c in pay["channels"]
    ])

    ws6 = wb.create_sheet("期满续订")
    _sheet(ws6, ["期满月", "学期", "期满用户数", "续订用户数", "续订率(%)", "观察期状态"], [
        [m["month"], m["term"], m["expired_users"], m["renewed_users"], m["renewal_rate"],
         "观察期已满" if m["mature"] else "观察期未满"] for m in sub["monthly"]
    ])
    ws6.append([])
    ws6.append([core_service.sanitize_spreadsheet_cell("续订时效分布（近1年）")])
    for t in sub.get("timing", []):
        ws6.append([core_service.sanitize_spreadsheet_cell(t["label"]), t["users"], f'{t["share"]}%'])

    os.makedirs(REPORT_DIR, exist_ok=True)
    path = os.path.join(REPORT_DIR, fname)
    tmp_path = None
    try:
        fd, tmp_path = tempfile.mkstemp(dir=REPORT_DIR, suffix=".part")
        os.close(fd)
        wb.save(tmp_path)
        try:
            # mkstemp 默认 0600；跨用户 / nginx 读取报表时需可读权限
            os.chmod(tmp_path, 0o644)
        except OSError:
            pass
        os.replace(tmp_path, path)
        tmp_path = None
    finally:
        if tmp_path:
            try:
                if os.path.exists(tmp_path):
                    os.remove(tmp_path)
            except OSError:
                pass
    return {
        "kind": kind,
        "file": fname,
        "size": os.path.getsize(path),
        "start": s,
        "end": e,
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }


def list_reports():
    if not os.path.isdir(REPORT_DIR):
        return []
    items = []
    for n in os.listdir(REPORT_DIR):
        if not n.lower().endswith(".xlsx"):
            continue
        p = os.path.join(REPORT_DIR, n)
        # 仅枚举真实文件，跳过同名目录 / 断链，避免 getmtime/getsize 抛 OSError
        if not os.path.isfile(p):
            continue
        items.append({
            "file": n,
            "kind": "monthly" if "月报" in n else "weekly",
            "size": os.path.getsize(p),
            "mtime": datetime.fromtimestamp(os.path.getmtime(p)).strftime("%Y-%m-%d %H:%M"),
        })
    items.sort(key=lambda x: x["mtime"], reverse=True)
    return items


def report_path(name):
    safe = os.path.basename(str(name or ""))
    if not safe.lower().endswith(".xlsx"):
        raise ValueError("非法文件名")
    base_real = os.path.realpath(REPORT_DIR)
    full_real = os.path.realpath(os.path.join(base_real, safe))
    try:
        common = os.path.commonpath([base_real, full_real])
    except ValueError:
        raise ValueError("非法路径")
    if common != base_real or full_real == base_real:
        raise ValueError("非法路径")
    if not os.path.isfile(full_real):
        raise ValueError("报表不存在")
    return full_real
