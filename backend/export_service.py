# -*- coding: utf-8 -*-
"""
运营数据中心 · 明细 Excel 导出（openpyxl 生成内存 xlsx）

topic (13): business / product / user / region / channel / subscription / pay /
            unpaid / school / unrenewed / silent_merchants / own_magazines / annual
（注：连字符与下划线等价，统一归一化为下划线键名，由 _EXPORT_TOPIC_PAGES 与 PT-R02 兼容保障）
"""
import io
import os
import threading
from datetime import date

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter

import core_service
import stats_service

_EXPORT_SEMAPHORE = threading.BoundedSemaphore(int(os.environ.get("QRZD_MAX_CONCURRENT_EXPORTS", "3")))


def _save(wb):
    bio = io.BytesIO()
    wb.save(bio)
    return bio.getvalue()


def _style_sheet(ws, headers, rows):
    ws.append([core_service.sanitize_spreadsheet_cell(h) for h in headers])
    for cell in ws[1]:
        cell.font = Font(bold=True)
        cell.fill = PatternFill("solid", fgColor="E2E8F0")
        cell.alignment = Alignment(vertical="center")
    for row in rows:
        ws.append([core_service.sanitize_spreadsheet_cell(v) for v in row])
    for i, h in enumerate(headers, 1):
        width = max(12, min(48, len(str(h)) * 2 + 4))
        ws.column_dimensions[get_column_letter(i)].width = width
    ws.freeze_panes = "A2"


def _today_str():
    return date.today().strftime("%Y%m%d")


def _build_business(days, start=None, end=None):
    d = stats_service.get_business_analytics(days, start=start, end=end)
    s = d["summary"]
    c = d["compare"]
    wb = Workbook()
    ws = wb.active
    ws.title = "汇总"
    rows = [
        ["统计天数", d["period"]["days"], "", ""],
        ["开始日期", d["period"]["start"], "", ""],
        ["结束日期", d["period"]["end"], "", ""],
        ["订单数", s["orders"], "环比(%)", c.get("orders")],
        ["GMV(元)", s["gmv"], "环比(%)", c.get("gmv")],
        ["下单用户数", s["users"], "环比(%)", c.get("users")],
        ["单均金额(元)", s["avg_order_value"], "环比(%)", c.get("avg_order_value")],
        ["人均订单数", s["orders_per_user"], "环比(%)", c.get("orders_per_user")],
        ["退款率(%)", s["refund_rate"], "环比(%)", c.get("refund_rate")],
        ["退款订单数", s["refund_orders"], "", ""],
        ["退款金额(元)", s["refund_amount"], "", ""],
    ]
    _style_sheet(ws, ["指标", "数值", "说明", "环比"], rows)

    ws2 = wb.create_sheet("订单趋势")
    _style_sheet(ws2, ["日期", "订单数", "下单用户数", "GMV(元)"],
                 [[r["label"], r["orders"], r["users"], r["gmv"]] for r in d["trend_daily"]])

    ws3 = wb.create_sheet("月度热力")
    _style_sheet(ws3, ["年份", "月份", "订单数", "GMV(元)"],
                 [[r["y"], r["m"], r["orders"], r["gmv"]] for r in d["monthly_heatmap"]])

    ws4 = wb.create_sheet("季度对比")
    _style_sheet(ws4, ["年份", "季度", "订单数", "GMV(元)"],
                 [[r["y"], f"Q{r['q']}", r["orders"], r["gmv"]] for r in d["quarterly"]])

    ws5 = wb.create_sheet("学期销量")
    _style_sheet(ws5, ["学期", "订单数", "GMV(元)"],
                 [[r["semester"], r["orders"], r["gmv"]] for r in d["semester"]])

    ws6 = wb.create_sheet("周内分布")
    _style_sheet(ws6, ["星期", "订单数", "GMV(元)"],
                 [[r["label"], r["orders"], r["gmv"]] for r in d["weekday"]])

    return _save(wb), f"经营分析_{_today_str()}.xlsx"


def _build_product(days, start=None, end=None):
    d = stats_service.get_product_analytics(days, limit=500, start=start, end=end, max_limit=500)
    wb = Workbook()
    ws = wb.active
    ws.title = "套餐排行"
    _style_sheet(
        ws,
        ["排名", "套餐ID", "套餐名称", "订单数", "GMV(元)"],
        [[i + 1, r.get("item_pack_id", ""), r.get("title", ""), r.get("orders", 0), r.get("gmv", 0)]
         for i, r in enumerate(d["packs"])],
    )
    ws2 = wb.create_sheet("杂志排行")
    _style_sheet(
        ws2,
        ["排名", "杂志名称", "出版社", "销量(册)", "订单数", "GMV(元)"],
        [[i + 1, r.get("name", ""), r.get("press", ""), r.get("quantity", 0), r.get("orders", 0), r.get("gmv", 0)]
         for i, r in enumerate(d["magazines"])],
    )
    ws3 = wb.create_sheet("出版社排行")
    _style_sheet(
        ws3,
        ["排名", "出版社", "销量(册)", "订单数", "GMV(元)"],
        [[i + 1, r.get("press", ""), r.get("quantity", 0), r.get("orders", 0), r.get("gmv", 0)]
         for i, r in enumerate(d["publishers"])],
    )
    ws4 = wb.create_sheet("年级分布")
    _style_sheet(
        ws4,
        ["年级", "订单数", "下单用户数", "GMV(元)"],
        [[r.get("grade_name", ""), r.get("orders", 0), r.get("users", 0), r.get("gmv", 0)]
         for r in d["grades"]],
    )
    ws5 = wb.create_sheet("退款商品TOP")
    _style_sheet(
        ws5,
        ["排名", "商品名称", "退款订单数", "退款金额(元)"],
        [[i + 1, r.get("name", ""), r.get("refund_orders", 0), r.get("refund_amount", 0)]
         for i, r in enumerate(d["refund_top"])],
    )
    return _save(wb), f"商品分析_{_today_str()}.xlsx"


def _build_user(days, start=None, end=None):
    d = stats_service.get_user_analytics(days, start=start, end=end)
    s = d["summary"]
    c = d["compare"]
    wb = Workbook()
    ws = wb.active
    ws.title = "用户概览"
    rows = [
        ["历史累计总用户数", s.get("total_users", 0), "全历史首单去重", ""],
        ["下单用户数", s["period_users"], "环比(%)", c.get("period_users")],
        ["新订用户数", s["new_users"], "环比(%)", c.get("new_users")],
        ["历史用户数", s["old_users"], "环比(%)", c.get("old_users")],
        ["周期内多单用户数", s["repeat_users"], "", ""],
        ["周期内多单率(%)", s["repurchase_rate"], "环比(%)", c.get("repurchase_rate")],
        ["订单数", s["orders"], "", ""],
        ["GMV(元)", s["gmv"], "", ""],
        ["人均订单数", s["orders_per_user"], "", ""],
        ["单均金额(元)", s["avg_order_value"], "环比(%)", c.get("avg_order_value")],
    ]
    _style_sheet(ws, ["指标", "数值", "说明", "环比"], rows)

    ws2 = wb.create_sheet("新订用户趋势")
    _style_sheet(ws2, ["日期", "新订用户数"],
                 [[r["date"], r["new_users"]] for r in d["new_user_trend"]])

    ws3 = wb.create_sheet("跨学期留存率")
    _style_sheet(
        ws3,
        ["学期", "对比上学期", "上学期用户数", "本学期下单用户数", "上学期留存用户数", "跨学期留存率(%)", "状态"],
        [[r["semester"], r["prev_semester"], r["prev_users"], r["cur_users"],
          r["retained_users"], r["retention_rate"], "进行中" if r.get("ongoing") else "已结束"]
         for r in d.get("semester_retention") or []],
    )

    freq = stats_service.get_user_order_frequency(days, start=start, end=end, scope="period")
    ws4 = wb.create_sheet("下单次数分布")
    _style_sheet(
        ws4,
        ["下单次数", "用户数", "用户占比(%)", "订单数", "订单占比(%)", "GMV(元)", "GMV占比(%)", "人均消费(元)"],
        [[b["bucket"], b["users"], b["share_users"], b["orders"], b["share_orders"],
          b["gmv"], b["share_gmv"], b["avg_gmv_per_user"]]
         for b in freq.get("buckets") or []],
    )
    return _save(wb), f"订阅用户_{_today_str()}.xlsx"


def _build_region(days, start=None, end=None):
    d = stats_service.get_region_analytics(days, start=start, end=end)
    wb = Workbook()
    ws = wb.active
    ws.title = "省份排行"
    _style_sheet(
        ws,
        ["排名", "省份ID", "省份", "订单数", "GMV(元)", "GMV占比(%)"],
        [[i + 1, r["province_id"], r["province_name"], r["orders"], r["gmv"], r["share"]]
         for i, r in enumerate(d["provinces"])],
    )
    ws2 = wb.create_sheet("城市排行")
    _style_sheet(
        ws2,
        ["排名", "城市ID", "城市", "所属省份", "订单数", "GMV(元)"],
        [[i + 1, r["city_id"], r["city_name"], r["province_name"], r["orders"], r["gmv"]]
         for i, r in enumerate(d["top_cities"])],
    )
    return _save(wb), f"区域分析_{_today_str()}.xlsx"


def _build_channel(days, start=None, end=None):
    d = stats_service.get_channel_analytics(days, start=start, end=end)
    wb = Workbook()
    ws = wb.active
    ws.title = "渠道对比"
    _style_sheet(
        ws,
        ["渠道", "订单数", "GMV(元)", "订单占比(%)", "GMV占比(%)", "单均金额(元)"],
        [[r["name"], r["orders"], r["gmv"], r["share_orders"], r["share_gmv"], r["aov"]] for r in d["channels"]],
    )
    rs = d["refund_summary"]
    ws2 = wb.create_sheet("退款汇总")
    _style_sheet(
        ws2,
        ["指标", "数值"],
        [["订单数", rs["orders"]], ["退款订单数", rs["refund_orders"]],
         ["退款金额(元)", rs["refund_amount"]], ["退款率(%)", rs["refund_rate"]]],
    )
    ws3 = wb.create_sheet("退款趋势")
    _style_sheet(
        ws3,
        ["日期", "订单数", "退款订单数", "退款金额(元)", "退款率(%)"],
        [[r["date"], r["orders"], r["refund_orders"], r["refund_amount"], r["refund_rate"]]
         for r in d["refund_trend"]],
    )
    return _save(wb), f"渠道与退款_{_today_str()}.xlsx"


def _build_subscription(days, start=None, end=None):
    d = stats_service.get_subscription_analytics(days, start=start, end=end)
    s = d["summary"]
    wb = Workbook()
    ws = wb.active
    ws.title = "续订汇总"
    rows = [
        ["统计区间", f'{d["period"]["start"]} ~ {d["period"]["end"]}'],
        ["续订观察期(期满后天数)", d["window_days"]],
        ["期满用户数(全部月份)", s["expired_users"]],
        ["续订用户数(全部月份)", s["renewed_users"]],
        ["续订率(%)(全部月份)", s["renewal_rate"]],
        ["观察期已满的期满用户数", s["mature_expired_users"]],
        ["观察期已满续订用户数", s["mature_renewed_users"]],
        ["观察期已满续订率(%)", s["mature_renewal_rate"]],
    ]
    _style_sheet(ws, ["指标", "数值"], rows)

    ws2 = wb.create_sheet("月度续订")
    _style_sheet(
        ws2,
        ["期满月", "学期", "期满用户数", "续订用户数", "续订率(%)", "观察期状态"],
        [[m["month"], m["term"], m["expired_users"], m["renewed_users"], m["renewal_rate"],
          "观察期已满" if m["mature"] else "观察期未满(会继续上升)"] for m in d["monthly"]],
    )

    ws3 = wb.create_sheet("年级续订")
    _style_sheet(
        ws3,
        ["年级", "期满用户数", "续订用户数", "续订率(%)"],
        [[g["grade_name"], g["expired_users"], g["renewed_users"], g["renewal_rate"]] for g in d["by_grade"]],
    )

    ws4 = wb.create_sheet("学校续订TOP")
    _style_sheet(
        ws4,
        ["排名", "学校", "省", "市", "期满用户数", "续订用户数", "续订率(%)"],
        [[i + 1, r["school_name"], r["province_name"], r["city_name"],
          r["expired_users"], r["renewed_users"], r["renewal_rate"]]
         for i, r in enumerate(d["by_school"])],
    )
    return _save(wb), f"期满续订_{_today_str()}.xlsx"


def _build_pay(days, start=None, end=None):
    d = stats_service.get_pay_analytics(days, start=start, end=end)
    s = d["summary"]
    wb = Workbook()
    ws = wb.active
    ws.title = "支付转化汇总"
    rows = [
        ["统计区间", f'{d["period"]["start"]} ~ {d["period"]["end"]}'],
        ["下单总数", s["orders_total"]],
        ["已支付", s["orders_paid"]],
        ["未支付", s["orders_unpaid"]],
        ["支付转化率(%)", s["conv_rate"]],
        ["已支付GMV(元)", s["gmv_paid"]],
        ["平均支付耗时(分钟)", s["avg_pay_minutes"] if s["avg_pay_minutes"] is not None else "—"],
    ]
    _style_sheet(ws, ["指标", "数值"], rows)

    ws2 = wb.create_sheet("分渠道对比")
    _style_sheet(
        ws2,
        ["渠道", "下单总数", "已支付", "未支付", "支付转化率(%)", "已支付GMV(元)", "下单占比(%)"],
        [[c["name"], c["orders_total"], c["orders_paid"], c["orders_unpaid"],
          c["conv_rate"], c["gmv_paid"], c["share_orders"]] for c in d["channels"]],
    )

    ws3 = wb.create_sheet("每日转化")
    _style_sheet(
        ws3,
        ["日期", "下单总数", "已支付", "未支付", "支付转化率(%)", "已支付GMV(元)"],
        [[t["date"], t["orders_total"], t["orders_paid"], t["orders_unpaid"], t["conv_rate"], t["gmv_paid"]]
         for t in d["trend"]],
    )
    return _save(wb), f"支付转化_{_today_str()}.xlsx"


def _build_unpaid(days, start=None, end=None):
    d = stats_service.get_unpaid_orders(days, start=start, end=end, limit=2000)
    wb = Workbook()
    ws = wb.active
    ws.title = "未支付订单名单"
    _style_sheet(
        ws,
        ["下单时间", "订单号", "金额(元)", "渠道", "学校", "年级", "套餐", "手机号(脱敏)"],
        [[r["created_at"], r["order_no"], r["amount"], r["channel"], r["school_name"],
          r["grade_name"], r["pack_title"], r["mobile"]] for r in d["rows"]],
    )
    return _save(wb), f"未支付订单名单_{_today_str()}.xlsx"


def _build_unrenewed(days, start=None, end=None, month=None):
    if not month:
        raise ValueError("unrenewed 导出需要 month 参数（YYYY-MM）")
    d = stats_service.get_unrenewed_accounts(month, limit=2000)
    wb = Workbook()
    ws = wb.active
    ws.title = "未续订用户名单"
    _style_sheet(
        ws,
        ["用户UID", "学校", "省", "市", "年级", "期满日", "手机号(脱敏)"],
        [[r["uid"], r["school_name"], r["province_name"], r["city_name"],
          r["grade_name"], r["expire_end"], r["mobile"]] for r in d["rows"]],
    )
    ws.append([])
    ws.append([core_service.sanitize_spreadsheet_cell(
        f'期满月份 {d["month"]}（续订观察期 {d["window_days"]} 天，'
        + ("观察期已满" if d["mature"] else "观察期未满，续订率还会上升")
        + "，手机号已脱敏，仅展示前 2000 条）"
    )])
    return _save(wb), f"未续订名单_{d['month']}.xlsx"


def _build_school(days, start=None, end=None):
    d = stats_service.get_school_analytics(days, start=start, end=end, limit=50)
    s = d["summary"]
    wb = Workbook()
    ws = wb.active
    ws.title = "学校汇总"
    rows = [
        ["统计区间", f'{d["period"]["start"]} ~ {d["period"]["end"]}'],
        ["有单学校数", s["schools_with_orders"]],
        ["历史覆盖学校总数", s["total_schools"]],
        ["学校覆盖率(%)", s["coverage_rate"]],
        ["订单数", s["orders"]],
        ["GMV(元)", s["gmv"]],
        ["校均GMV(元)", s["avg_gmv_per_school"]],
        ["退款订单数", s["refund_orders"]],
        ["退款率(%)", s["refund_rate"]],
    ]
    _style_sheet(ws, ["指标", "数值"], rows)

    ws2 = wb.create_sheet("学校排行TOP50")
    _style_sheet(
        ws2,
        ["排名", "学校ID", "学校", "省", "市", "订单数", "GMV(元)", "GMV占比(%)", "退款订单数", "退款率(%)"],
        [[r["rank"], r["school_id"], r["school_name"], r["province_name"], r["city_name"],
          r["orders"], r["gmv"], r["share_gmv"], r["refund_orders"], r["refund_rate"]]
         for r in d["schools"]],
    )
    return _save(wb), f"学校分析_{_today_str()}.xlsx"


_BUILDERS = {
    "business": _build_business,
    "product": _build_product,
    "user": _build_user,
    "region": _build_region,
    "channel": _build_channel,
    "subscription": _build_subscription,
    "pay": _build_pay,
    "unpaid": _build_unpaid,
    "school": _build_school,
    "unrenewed": _build_unrenewed,
}


class ExportBusyError(RuntimeError):
    """导出并发信号量超时（映射 HTTP 429）。"""


def build_export(topic, days=90, start=None, end=None, month=None, q="", channel="", level="", min_days=30, status="", group_id=None, granularity="semester", period="all"):
    norm_topic = str(topic or "").strip().lower().replace("-", "_")
    fn = _BUILDERS.get(norm_topic)
    if not fn:
        raise ValueError(f"不支持的导出主题: {topic}")
    days_i = int(days)
    if norm_topic != "unrenewed" and (start is not None or end is not None):
        stats_service.validate_date_range_params(start, end)
    if norm_topic == "unrenewed" and not (month and str(month).strip()):
        raise ValueError("month 参数不能为空")
    if not _EXPORT_SEMAPHORE.acquire(timeout=2):
        raise ExportBusyError("当前导出任务繁忙，请稍后重试")
    try:
        if norm_topic == "unrenewed":
            return fn(days_i, start=start, end=end, month=month)
        if norm_topic == "silent_merchants":
            return fn(days_i, start=start, end=end, q=q, channel=channel, level=level, min_days=min_days)
        if norm_topic == "reconciliation":
            return fn(channel=channel or "all", status=status or "all", q=q or "")
        if norm_topic == "reconciliation_withdrawals":
            return fn(group_id=group_id, channel=channel or "all", status=status or "all", q=q or "", start=start, end=end)
        if norm_topic == "reconciliation_periods":
            return fn(granularity=granularity or "semester", period=period or "all", channel=channel or "all", q=q or "")
        return fn(days_i, start=start, end=end)
    finally:
        _EXPORT_SEMAPHORE.release()


def _build_silent_merchants(days, start=None, end=None, q="", channel="", level="", min_days=30):
    """沉默商户导出：不走 200 行分页上限，支持透传筛选条件并保证明细与汇总一致。"""
    d = stats_service.get_silent_merchants_all(q=q, channel=channel, level=level, min_days=min_days)
    s = d["summary"]
    wb = Workbook()
    ws = wb.active
    ws.title = "沉默商户"
    headers = ["商户号", "商户名称", "渠道", "最后下单日期", "沉默天数", "风险等级",
               "近90天订单数", "近90天GMV(元)", "累计订单数", "累计GMV(元)"]
    rows = []
    for r in d["rows"]:
        rows.append([
            r["merchant_no"], r["name"], r["channel_label"], r["last_order_date"],
            r["silent_days"], r["level_label"], r["orders90"], r["gmv90"],
            r["orders_all"], r["gmv_all"],
        ])
    _style_sheet(ws, headers, rows)

    ws2 = wb.create_sheet("汇总")
    _style_sheet(ws2, ["指标", "数值"],
                 [["沉默商户总数", s["total"]], ["提醒(30-59天)", s["warn"]],
                  ["重点关注(60-89天)", s["high"]], ["高风险(>=90天)", s["danger"]],
                  ["最长沉默天数", s["max_days"]]])
    return _save(wb), f"沉默商户_{_today_str()}.xlsx"


_BUILDERS["silent_merchants"] = _build_silent_merchants


def _build_own_magazines(days=90, start=None, end=None):
    """P2-01：自研杂志导出（系列汇总 / 每日趋势 / 商品明细 3 张 Sheet）。"""
    d = stats_service.get_own_magazines_analytics(days, start=start, end=end)
    wb = Workbook()
    ws = wb.active
    ws.title = "系列汇总"
    _style_sheet(
        ws,
        ["自研杂志系列", "销量(册)", "明细行数", "GMV(元)", "销量占比(%)", "GMV占比(%)", "商品名数"],
        [[r["label"], r["quantity"], r["orders"], r["gmv"],
          r["order_share"], r["gmv_share"], len(r.get("names") or [])]
         for r in d.get("items") or []],
    )

    ws2 = wb.create_sheet("每日趋势")
    _style_sheet(
        ws2,
        ["日期", "销量(册)", "明细行数", "GMV(元)"],
        [[r["date"], r["quantity"], r.get("orders", 0), r.get("gmv", 0)]
         for r in d.get("trend") or []],
    )

    ws3 = wb.create_sheet("商品明细")
    label_map = {it["key"]: it["label"] for it in (d.get("items") or [])}
    _style_sheet(
        ws3,
        ["系列", "订单明细商品名称", "销量(册)", "明细行数", "GMV(元)"],
        [[label_map.get(r["group"], r["group"]), r["name"], r["quantity"], r["orders"], r["gmv"]]
         for r in d.get("breakdown") or []],
    )
    return _save(wb), f"自研杂志_{_today_str()}.xlsx"


_BUILDERS["own_magazines"] = _build_own_magazines


def _build_annual(days=90, start=None, end=None):
    """年度对比导出：年度汇总（含同比）+ 月度明细（含同比/环比）。"""
    d = stats_service.get_annual_analytics()
    wb = Workbook()
    ws = wb.active
    ws.title = "年度汇总"
    headers = ["年份", "统计区间", "订单数", "GMV(元)", "单均金额(元)", "退款率(%)",
               "订单同比(%)", "GMV同比(%)", "同比口径", "备注"]
    rows = []
    for r in d["years"]:
        yoy = r.get("yoy") or {}
        rows.append([
            r["year"], r["period"], r["orders"], r["gmv"], r["avg_order_value"],
            r["refund_rate"], yoy.get("orders"), yoy.get("gmv"),
            r.get("yoy_label") or "", r.get("note") or "",
        ])
    _style_sheet(ws, headers, rows)

    ws2 = wb.create_sheet("月度明细")
    headers2 = ["年月", "订单数", "GMV(元)", "订单同比(%)", "GMV同比(%)", "订单环比(%)", "GMV环比(%)"]
    rows2 = []
    for item in d.get("monthly", []):
        y = item["year"]
        for m in item.get("months", []):
            if m.get("orders") is None:
                continue
            rows2.append([
                f"{y}-{m['m']:02d}", m.get("orders"), m.get("gmv"),
                m.get("orders_yoy"), m.get("gmv_yoy"),
                m.get("orders_mom"), m.get("gmv_mom"),
            ])
    _style_sheet(ws2, headers2, rows2)
    return _save(wb), f"年度对比_{_today_str()}.xlsx"


_BUILDERS["annual"] = _build_annual


def _build_reconciliation(channel="all", status="all", q=""):
    """组织渠道资金台账导出（全量累计分账口径，纯只读）。"""
    import reconciliation_service
    d = reconciliation_service.get_overview(channel=channel or "all", status=status or "all", q=q or "")
    k = d["kpi"]
    wb = Workbook()
    ws = wb.active
    ws.title = "组织渠道资金台账"
    headers = [
        "组织ID", "组织名称", "渠道", "订单笔数", "收款总额(元)", "退款总额(元)",
        "平台服务费(元)", "应结算净入账(元)", "已担保净入账(元)", "已提款总额(元)",
        "在途冻结金额(元)", "账面可提余额(元)", "提款完成率(%)", "差异金额(元)", "对账状态", "差异说明",
    ]
    rows = [
        [
            r["group_id"], r["group_name"], r["channel_label"], r["order_count"],
            r["gross_gmv"], r["refund_total"], r["platform_fee"], r["net_receivable"],
            r["guaranteed_receivable"], r["paid_amount"], r["frozen_amount"],
            r["available_balance"], r["payout_rate"], r["diff_amount"],
            r["status_label"], r["diff_reason"],
        ]
        for r in d["items"]
    ]
    _style_sheet(ws, headers, rows)

    ws2 = wb.create_sheet("资金汇总")
    _style_sheet(ws2, ["指标", "数值"], [
        ["口径说明", d["scope_label"]],
        ["统计时间", d["as_of"]],
        ["组织渠道数", d["total_rows"]],
        ["订单笔数", k["total_orders"]],
        ["累计应结算净入账(元)", k["total_receivable"]],
        ["其中已担保净入账(元)", k["total_guaranteed"]],
        ["累计已提款总额(元)", k["total_paid"]],
        ["提款完成率(%)", k["payout_rate"]],
        ["账面可提余额(元)", k["total_available"]],
        ["在途冻结金额(元)", k["total_frozen"]],
        ["在途笔数", k["frozen_count"]],
        ["差异预警数", k["diff_group_count"]],
        ["差异总额(元)", k["diff_total_amount"]],
    ])
    return _save(wb), f"资金对账台账_{_today_str()}.xlsx"


def _build_reconciliation_withdrawals(group_id=None, channel="all", status="all", q="", start=None, end=None):
    """组织提款记录明细导出（农行新版 + 连连，账号已脱敏）。"""
    import reconciliation_service
    rows_raw, truncated = reconciliation_service.list_withdrawals_all(
        group_id=group_id, channel=channel or "all", status=status or "all", q=q or "", start=start, end=end,
    )
    wb = Workbook()
    ws = wb.active
    ws.title = "提款记录明细"
    headers = [
        "提款单号", "提款时间", "组织ID", "组织名称", "渠道", "商户号",
        "收款账号(脱敏)", "申请/订单额(元)", "实际打款额(元)", "手续费(元)",
        "银行流水号", "原始状态", "汇总状态", "拒绝/失败原因",
    ]
    rows = [
        [
            r["withdraw_no"], r["created_at"], r["group_id"], r["group_name"],
            r["channel_label"], r["merchant_no"], r["account_mask"],
            r["draw_money"], r["actual_amount"], r["fee_amount"],
            r["order_no"], r["raw_status_label"], r["status_label"], r["reason"],
        ]
        for r in rows_raw
    ]
    _style_sheet(ws, headers, rows)
    if truncated:
        ws2 = wb.create_sheet("说明")
        _style_sheet(ws2, ["提示"], [[f"导出数据超过上限 {reconciliation_service.EXPORT_WITHDRAWALS_MAX_ROWS} 条，请缩小时间或渠道范围后重试。"]])
    return _save(wb), f"提款记录明细_{_today_str()}.xlsx"


_BUILDERS["reconciliation"] = _build_reconciliation
_BUILDERS["reconciliation_withdrawals"] = _build_reconciliation_withdrawals


def _build_reconciliation_periods(granularity="semester", period="all", channel="all", q=""):
    """每学期 / 每年组织渠道结算汇总导出（纯只读分账口径）。"""
    import reconciliation_service
    d = reconciliation_service.get_period_settlement(
        granularity=granularity or "semester", period=period or "all", channel=channel or "all", q=q or "",
    )
    label = "学期" if d["granularity"] == "semester" else "年度"
    wb = Workbook()
    ws = wb.active
    ws.title = f"{label}汇总"
    _style_sheet(
        ws,
        ["周期", "组织渠道数", "订单笔数", "订单总金额GMV(元)", "退款总额(元)", "平台服务费(元)",
         "应结算净入账(元)", "当期已结算(元)", "在途冻结(元)", "当期净差额(元)", "当期结算率(%)"],
        [
            [
                r["period_label"], r["group_count"], r["order_count"], r["gross_gmv"],
                r["refund_total"], r["platform_fee"], r["net_receivable"],
                r["paid_amount"], r["frozen_amount"], r["net_diff"], r["payout_rate"],
            ]
            for r in d["period_totals"]
        ],
    )
    ws2 = wb.create_sheet("组织渠道周期明细")
    _style_sheet(
        ws2,
        ["周期", "组织ID", "组织名称", "渠道", "订单笔数", "订单总金额GMV(元)", "退款总额(元)",
         "平台服务费(元)", "应结算净入账(元)", "当期已结算(元)", "在途冻结(元)", "当期净差额(元)", "当期结算率(%)"],
        [
            [
                r["period_label"], r["group_id"], r["group_name"], r["channel_label"],
                r["order_count"], r["gross_gmv"], r["refund_total"], r["platform_fee"],
                r["net_receivable"], r["paid_amount"], r["frozen_amount"], r["net_diff"], r["payout_rate"],
            ]
            for r in d["items"]
        ],
    )
    return _save(wb), f"资金对账_{label}结算_{_today_str()}.xlsx"


_BUILDERS["reconciliation_periods"] = _build_reconciliation_periods
