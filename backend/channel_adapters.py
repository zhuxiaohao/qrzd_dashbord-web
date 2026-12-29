# -*- coding: utf-8 -*-
"""
渠道适配器（ChannelAdapter）：把「农行 / 连连」两类渠道的差异收敛到数据定义，
把「税局报送表生成 / 商户明细导出 / 财务对账导出」的公共流程复用一次。

差异点（由具体 Adapter 提供）：
  - 身份信息：来源表与字段映射（qrzd_merchant_info vs qrzd_merchant_management JSON）
  - 收入信息：商户清单 + 收入统计 SQL（qrzd_trade 直连 vs 提款单关联）
  - 明细导出：商户清单 SQL、明细 SQL、月份归属时间列、文件名前缀、空数据模板

公共流程（本模块统一实现）：
  - 身份信息报送表 / 收入信息报送表的行构造与标准 CSV 输出
  - 按商户逐个导出明细 Excel、按月拆分 Sheet、月度汇总
  - 统一列宽自适应（复用 core_service.autofit_excel_writer）
"""
import json
import os
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP, InvalidOperation

import pandas as pd

import core_service as core

STATUS_OK_SQL = "status = 0 AND trade_status IN (2, 3, 4, 5, 9, 14)"


def _safe_json_loads(raw, label="", log=print):
    """安全解析 JSON 字段，防止单条脏数据中断全渠道报税。"""
    if not raw:
        return {}
    if isinstance(raw, dict):
        return raw
    try:
        val = json.loads(raw)
        return val if isinstance(val, dict) else {}
    except Exception as ex:
        if log:
            log(f"[WARN] JSON 解析失败({label}): {ex}")
        return {}


def _dec_sum(series):
    """Decimal 精确求和并四舍五入到分，过滤 NaN/Inf/非法字符串，避免浮点尾差。"""
    total = Decimal("0.00")
    for v in series:
        if v is None:
            continue
        try:
            if pd.isna(v):
                continue
        except (TypeError, ValueError):
            pass
        try:
            d = Decimal(str(v).strip())
        except (InvalidOperation, ValueError, TypeError):
            continue
        if not d.is_finite():
            continue
        total += d
    return total.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


# ==============================================================================
# 公共 Excel 写入：明细按月拆分 + 月度汇总
# ==============================================================================
def write_detail_sheets(writer, df, time_col, split_by_month=True, sheet_title="交易明细",
                        summary_total=False, summary_labels=None, extras=None):
    """把明细 DataFrame 写入 ExcelWriter：按月拆分（可选）+ 月度汇总，可附加额外 Sheet。

    :param summary_labels: {'month':'月份','orders':'订单笔数','amount':'订单总额','refund':'退款总额',
                            'merchant':'商户金额'|'商户总额','fee':'平台服务费'|'服务费总额'}
    :param extras: 可选回调 extras(writer)，在明细/汇总之后写入其他 Sheet（如退款明细/对账）
    """
    labels = {
        "month": "月份", "orders": "订单笔数", "amount": "订单总额",
        "refund": "退款总额", "merchant": "商户金额", "fee": "平台服务费",
    }
    labels.update(summary_labels or {})

    if split_by_month:
        df = df.copy()
        df["月份"] = pd.to_datetime(df[time_col], errors="coerce").dt.strftime("%Y年%m月").fillna("未知月份")
        months = sorted(str(x) for x in df["月份"].unique())
        summary_rows = []
        for month in months:
            m_df = df[df["月份"] == month].drop(columns=["月份"])
            m_df.to_excel(writer, sheet_name=f"{month}明细", index=False)
            summary_rows.append({
                labels["month"]: month,
                labels["orders"]: len(m_df),
                labels["amount"]: float(_dec_sum(m_df["订单金额"])),
                labels["refund"]: float(_dec_sum(m_df["退款金额"])),
                labels["merchant"]: float(_dec_sum(m_df["商户金额"])),
                labels["fee"]: float(_dec_sum(m_df["平台服务费"])),
            })
        sum_df = pd.DataFrame(summary_rows)
        if summary_total and not sum_df.empty:
            total_row = {labels["month"]: "总计"}
            col_map = {
                "amount": "订单金额",
                "refund": "退款金额",
                "merchant": "商户金额",
                "fee": "平台服务费",
            }
            for key in ("orders", "amount", "refund", "merchant", "fee"):
                if key == "orders":
                    total_row[labels[key]] = int(len(df))
                else:
                    total_row[labels[key]] = float(_dec_sum(df[col_map[key]]))
            sum_df = pd.concat([sum_df, pd.DataFrame([total_row])], ignore_index=True)
        sum_df.to_excel(writer, sheet_name="月度汇总", index=False)
    else:
        df.to_excel(writer, sheet_name=sheet_title, index=False)

    if extras is not None:
        extras(writer)


def _sanitize_df_cells(df):
    """中和 DataFrame 表头与字符串列中的公式注入前缀（V2-BE-05）。"""
    out = df.copy()
    out.columns = [core.sanitize_spreadsheet_cell(c) for c in out.columns]
    for col in out.columns:
        if out[col].dtype == object:
            out[col] = out[col].map(core.sanitize_spreadsheet_cell)
    return out


def write_detail_excel(out_file, df, time_col, log=print, **kwargs):
    """写入单个明细 Excel 并统一做公式中和、列宽自适应与原子落盘；异常只记日志不抛出。"""
    tmp_file = f"{out_file}.part.xlsx"
    try:
        safe_df = _sanitize_df_cells(df)
        with pd.ExcelWriter(tmp_file, engine="openpyxl") as writer:
            write_detail_sheets(writer, safe_df, time_col, **kwargs)
            core.autofit_excel_writer(writer)
        os.replace(tmp_file, out_file)
        return True
    except Exception as ex:
        try:
            if os.path.exists(tmp_file):
                os.remove(tmp_file)
        except OSError:
            pass
        log(f"[WARN] 导出失败 {os.path.basename(out_file)}: {ex}")
        return False


# ==============================================================================
# 税局报送表公共行构造
# ==============================================================================
def build_identity_row(idx, name, merchant_id, tax_id, address, acc_no,
                       contact_name, contact_phone, start_op):
    """身份信息报送表标准行（列见 core.ID_HEADERS）。"""
    return {
        "序号": str(idx),
        "是否已取得登记证照*": "Y",
        "名称（姓名）": name,
        "统一社会信用代码（纳税人识别号）": tax_id,
        "专业服务机构标识": "00|否",
        "姓名": "",
        "证件类型": "",
        "证件号码": "",
        "国家或地区": "",
        "是否存在免于报送收入信息情形": "00|否",
        "免报类型": "",
        "地址": address,
        "店铺（用户）名称*": name,
        "店铺（用户）唯一标识码*": merchant_id,
        "网址链接": "",
        "结算（支付）账户信息": acc_no,
        "联系人姓名*": contact_name,
        "联系电话*": contact_phone,
        "经营开始时间*": start_op,
        "经营结束时间": "",
        "信息状态标识*": "01",
    }


def build_income_row(idx, name, merchant_id, tax_id, inc, ref, comm, cnt):
    """收入信息报送表标准行（列见 core.INC_HEADERS）。"""
    return {
        "序号": str(idx),
        "是否已取得登记证照*": "Y",
        "名称（姓名）": name,
        "统一社会信用代码（纳税人识别号）": tax_id,
        "姓名": "",
        "证件类型": "",
        "证件号码": "",
        "国家或地区": "",
        "收入来源的互联网平台名称*": core.PLATFORM_NAME,
        "收入来源的店铺（用户）名称*": name,
        "收入来源的店铺（用户）唯一标识码*": merchant_id,
        "已取得登记证照的平台内经营者收入信息-销售货物取得的收入：收入总额（元）": core.format_number_val(inc),
        "已取得登记证照的平台内经营者收入信息-销售货物取得的收入：退款金额（元）": core.format_number_val(ref),
        "已取得登记证照的平台内经营者收入信息-销售无形资产取得的收入：收入总额（元）": "0",
        "已取得登记证照的平台内经营者收入信息-销售无形资产取得的收入：退款金额（元）": "0",
        "已取得登记证照的平台内经营者收入信息-销售服务取得的收入：收入总额（元）": "0",
        "已取得登记证照的平台内经营者收入信息-销售服务取得的收入：退款金额（元）": "0",
        "未取得登记证照的平台内的经营者和从业人员收入信息：收入总额（元）": "",
        "未取得登记证照的平台内的经营者和从业人员收入信息：退款金额（元）": "",
        "未取得登记证照的平台内的经营者和从业人员收入信息-其中：销售货物（元）": "",
        "未取得登记证照的平台内的经营者和从业人员收入信息-其中：运输服务（元）": "",
        "未取得登记证照的平台内的经营者和从业人员收入信息-其中：劳务报酬（元）": "",
        "未取得登记证照的平台内的经营者和从业人员收入信息-其中：稿酬（元）": "",
        "未取得登记证照的平台内的经营者和从业人员收入信息-其中：特许权使用费（元）": "",
        "从事其他网络交易活动取得的收入（净额）（元）*": "0",
        "支付给平台的佣金、服务费合计金额（元）*": core.format_number_val(comm),
        "交易（订单）数量（笔）*": str(cnt),
    }


# ==============================================================================
# 渠道适配器
# ==============================================================================
class ChannelAdapter:
    """渠道差异定义基类：子类覆盖 SQL 与字段映射。"""

    key = ""
    label = ""
    # 税表文件名
    identity_file = ""
    income_file_prefix = ""
    # 明细导出
    detail_sql = ""
    detail_merchants_sql = ""
    detail_time_col = "订单时间"
    detail_file_prefix = ""
    detail_title = ""
    detail_progress_word = "商户"
    detail_done_text = ""
    detail_empty_note = ""
    empty_columns = None          # 无数据时生成空白模板的列
    empty_sheet_title = "明细(无数据)"
    empty_summary = None          # 无数据时月度汇总的说明行构造
    filter_merchant_word = "商户"

    # ---- 税表：身份信息（返回统一 dict 列表）----
    def identity_rows(self, conn):
        raise NotImplementedError

    # ---- 税表：收入信息 ----
    def income_merchants(self, conn):
        raise NotImplementedError

    def income_summary(self, conn, q_start, q_end):
        raise NotImplementedError

    # ---- 明细导出 ----
    def merchants(self, conn, merchant_filter="", log=print):
        with conn.cursor() as cur:
            cur.execute(self.detail_merchants_sql)
            rows = cur.fetchall()
        if merchant_filter.strip():
            tokens = [t.strip() for t in merchant_filter.replace("，", ",").split(",") if t.strip()]
            rows = [m for m in rows
                    if m["merchant_id"] in tokens or any(t in (m.get("merchant_name") or "") for t in tokens)]
            log(f"按过滤条件筛选后商户数: {len(rows)} 个")
            if not rows:
                log(f"[WARN] 过滤条件「{merchant_filter}」在{self.label}渠道未匹配到任何商户")
        else:
            log(f"将处理全部{self.label}{self.filter_merchant_word}: {len(rows)} 个")
        return rows


class AbcAdapter(ChannelAdapter):
    key = "abc"
    label = "农行"
    identity_file = "农行-《平台内的经营者和从业人员身份信息报送表》导入模板.csv"
    income_file_prefix = "农行"
    detail_title = "农行订单明细对账表"
    detail_file_prefix = "农行-订单明细"
    detail_time_col = "订单时间"
    detail_progress_word = ""
    detail_done_text = "农行订单明细导出完成！"
    detail_merchants_sql = """
        SELECT DISTINCT sub_mer_id AS merchant_id, sub_mer_name AS merchant_name
        FROM qrzd_merchant_info
        WHERE `status` = 0 AND is_passed = 1
        ORDER BY sub_mer_id
    """
    detail_sql = f"""
        SELECT
            merchant_no AS `商户编号`,
            no AS `订单编号`,
            receipt AS `订单金额`,
            refund_fee AS `退款金额`,
            (receipt - IFNULL(refund_fee, 0)) - ROUND((receipt - IFNULL(refund_fee, 0)) * 0.01, 2) AS `商户金额`,
            ROUND((receipt - IFNULL(refund_fee, 0)) * 0.01, 2) AS `平台服务费`,
            created_at AS `订单时间`
        FROM qrzd_trade
        WHERE {STATUS_OK_SQL}
          AND merchant_no = %s
          AND created_at >= %s
          AND created_at < %s
        ORDER BY created_at ASC
    """
    batch_merchant_col = "merchant_no"
    batch_result_col = "商户编号"
    batch_detail_sql = f"""
        SELECT
            merchant_no AS `商户编号`,
            no AS `订单编号`,
            receipt AS `订单金额`,
            refund_fee AS `退款金额`,
            (receipt - IFNULL(refund_fee, 0)) - ROUND((receipt - IFNULL(refund_fee, 0)) * 0.01, 2) AS `商户金额`,
            ROUND((receipt - IFNULL(refund_fee, 0)) * 0.01, 2) AS `平台服务费`,
            created_at AS `订单时间`
        FROM qrzd_trade
        WHERE {STATUS_OK_SQL}
          AND merchant_no IN ({{placeholders}})
          AND created_at >= %s
          AND created_at < %s
        ORDER BY merchant_no ASC, created_at ASC
    """

    def identity_rows(self, conn, operation_times=None, log=print):
        operation_times = operation_times or {}
        sql = """
            SELECT * FROM qrzd_merchant_info
            WHERE `status` = 0 AND is_passed = 1 AND sub_mer_id IS NOT NULL AND sub_mer_id != ''
            ORDER BY sub_mer_id
        """
        with conn.cursor() as cur:
            cur.execute(sql)
            rows = cur.fetchall()
        log(f"查询到有效农行商户: {len(rows)} 个")
        out = []
        for item in rows:
            name = str(item.get("sub_mer_name", "") or "").strip()
            mid = str(item.get("sub_mer_id", "") or "").strip()
            tax_id = str(item.get("company_cert_no", "") or "").strip()
            start_op = operation_times.get(name, "")
            if not start_op and item.get("created_at"):
                start_op = str(item["created_at"])[:10]
            if isinstance(start_op, datetime):
                start_op = start_op.strftime("%Y-%m-%d")
            elif str(start_op).startswith("20"):
                start_op = str(start_op)[:10]
            out.append({
                "name": name, "merchant_id": mid, "tax_id": tax_id,
                "address": str(item.get("sub_mer_address", "") or ""),
                "acc_no": str(item.get("acc_no", "") or ""),
                "contact_name": str(item.get("legal_person_name", "") or name),
                "contact_phone": str(item.get("legal_person_phone", "") or ""),
                "start_op": start_op,
            })
        return out

    def income_merchants(self, conn):
        sql = """
            SELECT DISTINCT
                sub_mer_id AS merchant_no,
                sub_mer_name AS merchant_name,
                company_cert_no AS tax_id
            FROM qrzd_merchant_info
            WHERE `status` = 0 AND is_passed = 1 AND sub_mer_id IS NOT NULL AND sub_mer_id != ''
            ORDER BY sub_mer_id
        """
        with conn.cursor() as cur:
            cur.execute(sql)
            return cur.fetchall()

    def income_summary(self, conn, q_start, q_end):
        sql = f"""
            SELECT
                merchant_no,
                SUM(receipt) AS total_income,
                SUM(IFNULL(refund_fee, 0)) AS total_refund,
                SUM(ROUND((receipt - IFNULL(refund_fee, 0)) * 0.01, 2)) AS total_commission,
                COUNT(*) AS order_count
            FROM qrzd_trade
            WHERE `status` = 0
              AND trade_status IN (2, 3, 4, 5, 9, 14)
              AND created_at >= %s
              AND created_at < %s
            GROUP BY merchant_no
        """
        with conn.cursor() as cur:
            cur.execute(sql, (q_start, q_end))
            return {r["merchant_no"]: r for r in cur.fetchall()}


class LlpayAdapter(ChannelAdapter):
    key = "llpay"
    label = "连连"
    identity_file = "连连-《平台内的经营者和从业人员身份信息报送表》导入模板.csv"
    income_file_prefix = "连连"
    detail_title = "连连提款单明细对账表"
    detail_file_prefix = "连连-提款单明细"
    detail_time_col = "提款单时间"
    detail_progress_word = "连连商户"
    detail_done_text = "连连提款明细导出完成！"
    empty_columns = [
        "连连商户号", "提款单号", "订单编号", "订单金额", "退款金额",
        "商户金额", "平台服务费", "提款单时间", "订单时间",
    ]
    detail_merchants_sql = """
        SELECT DISTINCT merchant_no AS merchant_id, merchant_name
        FROM qrzd_with_draw_llpay
        WHERE `status` = 0 AND draw_status = 3
        ORDER BY merchant_no
    """
    detail_sql = f"""
        SELECT
            wd.merchant_no AS `连连商户号`,
            wd.no          AS `提款单号`,
            t.no           AS `订单编号`,
            t.receipt      AS `订单金额`,
            t.refund_fee   AS `退款金额`,
            (t.receipt - IFNULL(t.refund_fee, 0)) - ROUND((t.receipt - IFNULL(t.refund_fee, 0)) * 0.01, 2) AS `商户金额`,
            ROUND((t.receipt - IFNULL(t.refund_fee, 0)) * 0.01, 2) AS `平台服务费`,
            wd.created_at  AS `提款单时间`,
            t.created_at   AS `订单时间`
        FROM qrzd_with_draw_llpay wd
        INNER JOIN qrzd_with_draw_llpay_trade wdt
            ON wdt.with_draw_id = wd.id AND wdt.`status` = 0
        INNER JOIN qrzd_trade t
            ON t.id = wdt.trade_id AND t.`status` = 0 AND t.trade_status IN (2, 3, 4, 5, 9, 14)
        WHERE wd.`status` = 0
          AND wd.draw_status = 3
          AND wd.merchant_no = %s
          AND wd.created_at >= %s
          AND wd.created_at < %s
        ORDER BY wd.created_at ASC
    """

    batch_merchant_col = "wd.merchant_no"
    batch_result_col = "连连商户号"
    batch_detail_sql = f"""
        SELECT
            wd.merchant_no AS `连连商户号`,
            wd.no          AS `提款单号`,
            t.no           AS `订单编号`,
            t.receipt      AS `订单金额`,
            t.refund_fee   AS `退款金额`,
            (t.receipt - IFNULL(t.refund_fee, 0)) - ROUND((t.receipt - IFNULL(t.refund_fee, 0)) * 0.01, 2) AS `商户金额`,
            ROUND((t.receipt - IFNULL(t.refund_fee, 0)) * 0.01, 2) AS `平台服务费`,
            wd.created_at  AS `提款单时间`,
            t.created_at   AS `订单时间`
        FROM qrzd_with_draw_llpay wd
        INNER JOIN qrzd_with_draw_llpay_trade wdt
            ON wdt.with_draw_id = wd.id AND wdt.`status` = 0
        INNER JOIN qrzd_trade t
            ON t.id = wdt.trade_id AND t.`status` = 0 AND t.trade_status IN (2, 3, 4, 5, 9, 14)
        WHERE wd.`status` = 0
          AND wd.draw_status = 3
          AND wd.merchant_no IN ({{placeholders}})
          AND wd.created_at >= %s
          AND wd.created_at < %s
        ORDER BY wd.merchant_no ASC, wd.created_at ASC
    """

    MERCHANT_SQL = """
        SELECT user_id AS merchant_no, merchant_name, merchant_alias_name,
               basic_info, legalrept_info, contacts_info, linked_acct_info, created_at
        FROM qrzd_merchant_management
        WHERE `status` = 0 AND user_id IS NOT NULL AND user_id != '' AND id NOT IN (11, 12, 14)
        ORDER BY user_id
    """

    def identity_rows(self, conn, operation_times=None, log=print):
        with conn.cursor() as cur:
            cur.execute(self.MERCHANT_SQL)
            rows = cur.fetchall()
        log(f"查询到有效连连商户: {len(rows)} 个")
        out = []
        for r in rows:
            mid = str(r.get("merchant_no", "") or "").strip()
            name = str(r.get("merchant_name", "") or "").strip()
            basic = _safe_json_loads(r.get("basic_info"), f"{mid}.basic_info", log=log)
            legal = _safe_json_loads(r.get("legalrept_info"), f"{mid}.legalrept_info", log=log)
            contact = _safe_json_loads(r.get("contacts_info"), f"{mid}.contacts_info", log=log)
            acct = _safe_json_loads(r.get("linked_acct_info"), f"{mid}.linked_acct_info", log=log)
            tax_id = basic.get("uni_soc_cre_code") or basic.get("company_cert_no") or ""
            addr = basic.get("business_address") or basic.get("registered_address") or ""
            out.append({
                "name": name, "merchant_id": mid, "tax_id": str(tax_id).strip(),
                "address": str(addr).strip(),
                "acc_no": str(acct.get("linked_acct_no") or "").strip(),
                "contact_name": str(contact.get("contact_name") or legal.get("legal_person_name") or name).strip(),
                "contact_phone": str(contact.get("contact_mobile") or legal.get("legal_person_mobile") or "").strip(),
                "start_op": str(r["created_at"])[:10] if r.get("created_at") else "",
            })
        return out

    def income_merchants(self, conn):
        sql = """
            SELECT user_id AS merchant_no, merchant_name, basic_info
            FROM qrzd_merchant_management
            WHERE `status` = 0 AND user_id IS NOT NULL AND user_id != '' AND id NOT IN (11, 12, 14)
            ORDER BY user_id
        """
        with conn.cursor() as cur:
            cur.execute(sql)
            return cur.fetchall()

    def income_summary(self, conn, q_start, q_end):
        sql = f"""
            SELECT
                wd.merchant_no,
                SUM(t.receipt) AS total_income,
                SUM(IFNULL(t.refund_fee, 0)) AS total_refund,
                SUM(ROUND((t.receipt - IFNULL(t.refund_fee, 0)) * 0.01, 2)) AS total_commission,
                COUNT(*) AS order_count
            FROM qrzd_with_draw_llpay wd
            INNER JOIN qrzd_with_draw_llpay_trade wdt
                ON wdt.with_draw_id = wd.id AND wdt.`status` = 0
            INNER JOIN qrzd_trade t
                ON t.id = wdt.trade_id AND t.`status` = 0 AND t.trade_status IN (2, 3, 4, 5, 9, 14)
            WHERE wd.`status` = 0
              AND wd.draw_status = 3
              AND wd.created_at >= %s
              AND wd.created_at < %s
            GROUP BY wd.merchant_no
        """
        with conn.cursor() as cur:
            cur.execute(sql, (q_start, q_end))
            return {r["merchant_no"]: r for r in cur.fetchall()}


ABC = AbcAdapter()
LLPAY = LlpayAdapter()


# ==============================================================================
# 通用流程：税表生成
# ==============================================================================
def generate_identity(adapter, start_date, end_date, db_config,
                      template_dir=None, output_dir=None, log=print):
    """生成指定渠道的身份信息报送表 CSV。"""
    log(f">> 开始生成【{adapter.label}-身份信息报送表】...")
    operation_times = {}
    if adapter.key == "abc" and template_dir:
        op_time_path = os.path.join(template_dir, "店铺运营时间统一.xlsx")
        if os.path.exists(op_time_path):
            try:
                df_op = pd.read_excel(op_time_path)
                if len(df_op.columns) >= 2:
                    for _, r in df_op.iterrows():
                        name = str(r.iloc[0]).strip()
                        val = r.iloc[1]
                        if pd.notna(name) and pd.notna(val):
                            operation_times[name] = val
                log(f"已加载运营时间映射记录: {len(operation_times)} 条")
            except Exception as e:
                log(f"读取运营时间文件警告: {e}")

    conn = core.get_db_connection(db_config)
    try:
        items = adapter.identity_rows(conn, operation_times=operation_times, log=log)
        if not items:
            return None
        data_rows = [
            build_identity_row(
                idx, it["name"], it["merchant_id"], it["tax_id"], it["address"], it["acc_no"],
                it["contact_name"], it["contact_phone"], it["start_op"],
            )
            for idx, it in enumerate(items, 1)
        ]
        df_out = pd.DataFrame(data_rows).reindex(columns=core.ID_HEADERS)
        out_file = os.path.join(output_dir, adapter.identity_file)
        if not core.save_standard_csv(core.ID_META, df_out, core.ID_HEADERS, out_file, encoding="gbk", log=log):
            return False
        return out_file
    finally:
        conn.close()


def generate_income(adapter, start_date, end_date, db_config, output_dir=None, log=print):
    """生成指定渠道的收入信息报送表 CSV。"""
    log(f">> 开始生成【{adapter.label}-收入信息报送表】...")
    conn = core.get_db_connection(db_config)
    try:
        merchants = adapter.income_merchants(conn)
        log(f"待统计{adapter.label}商户: {len(merchants)} 个")
        q_start, q_end = core.to_half_open_range(start_date, end_date)
        summary = adapter.income_summary(conn, q_start, q_end)
        log(f"统计到产生{adapter.label}交易的商户: {len(summary)} 个")

        data_rows = []
        for idx, m in enumerate(merchants, 1):
            m_no = m["merchant_no"]
            m_name = m["merchant_name"]
            if adapter.key == "abc":
                tax_id = m["tax_id"]
            else:
                basic = _safe_json_loads(m.get("basic_info"), f"{m_no}.basic_info", log=log)
                tax_id = basic.get("uni_soc_cre_code") or basic.get("company_cert_no") or ""
            t_data = summary.get(m_no, {})
            data_rows.append(build_income_row(
                idx, m_name, m_no, str(tax_id).strip(),
                Decimal(str(t_data.get("total_income") or 0)),
                Decimal(str(t_data.get("total_refund") or 0)),
                Decimal(str(t_data.get("total_commission") or 0)),
                int(t_data.get("order_count") or 0),
            ))

        df_out = pd.DataFrame(data_rows).reindex(columns=core.INC_HEADERS)
        m_str = core.get_month_range_str(start_date, end_date)
        if m_str:
            fn = f"{adapter.income_file_prefix}-{m_str}-《平台内的经营者和从业人员收入信息报送表》导入模板.csv"
        else:
            fn = f"{adapter.income_file_prefix}-《平台内的经营者和从业人员收入信息报送表》导入模板.csv"
        out_file = os.path.join(output_dir, fn)
        if not core.save_standard_csv(core.INC_META, df_out, core.INC_HEADERS, out_file, encoding="gbk", log=log):
            return False
        return out_file
    finally:
        conn.close()


# ==============================================================================
# 通用流程：商户明细导出
# ==============================================================================
def export_details(adapter, start_date, end_date, db_config, output_dir,
                   split_by_month=True, merchant_filter="", log=print, progress_callback=None):
    """按商户导出农行订单明细 / 连连提款单明细 Excel。"""
    log(f">> 开始导出【{adapter.detail_title}】...")
    os.makedirs(output_dir, exist_ok=True)
    conn = core.get_db_connection(db_config)
    try:
        merchants = adapter.merchants(conn, merchant_filter=merchant_filter, log=log)
        success_count = 0
        generated_files = []
        total = len(merchants)
        range_params = core.to_half_open_range(start_date, end_date)
        rows_by_mid = {}
        batch_sql_tpl = getattr(adapter, "batch_detail_sql", None)
        batch_col = getattr(adapter, "batch_result_col", None)
        use_batch = bool(batch_sql_tpl and batch_col and total > 1)
        BATCH_SIZE = 50
        if use_batch:
            mids = [m["merchant_id"] for m in merchants]
            with conn.cursor() as cur:
                for off in range(0, len(mids), BATCH_SIZE):
                    chunk = mids[off:off + BATCH_SIZE]
                    ph = ",".join(["%s"] * len(chunk))
                    sql = batch_sql_tpl.format(placeholders=ph)
                    cur.execute(sql, (*chunk, *range_params))
                    for r in cur.fetchall() or []:
                        mid_val = r.get(batch_col) if isinstance(r, dict) else r[0]
                        rows_by_mid.setdefault(str(mid_val), []).append(r)

        for idx, m in enumerate(merchants, 1):
            if progress_callback:
                word = adapter.detail_progress_word
                progress_callback(idx, total, f"处理{word} ({idx}/{total}): {m['merchant_name']}")
            m_id = m["merchant_id"]
            m_name = m["merchant_name"]
            if use_batch:
                rows = rows_by_mid.get(str(m_id), [])
            else:
                with conn.cursor() as cur:
                    cur.execute(adapter.detail_sql, (m_id, *range_params))
                    rows = cur.fetchall()

            safe_name = core.safe_filename_segment(m_name)
            safe_id = core.safe_filename_segment(m_id)
            out_dir_real = os.path.realpath(output_dir)
            out_file = os.path.realpath(os.path.join(out_dir_real, f"{adapter.detail_file_prefix}-{safe_name}-{safe_id}.xlsx"))
            if os.path.commonpath([out_dir_real, out_file]) != out_dir_real:
                raise ValueError(f"非法导出文件路径: {out_file}")

            if not rows:
                # 仅连连：无提款记录也生成标准表头的空白对账表，便于财务留档核对
                if adapter.empty_columns is None:
                    continue
                df_empty = pd.DataFrame(columns=adapter.empty_columns)
                tmp_file = f"{out_file}.part.xlsx"
                try:
                    summary_df = _sanitize_df_cells(pd.DataFrame([{
                        "说明": f"本期间内暂无已成功的{adapter.label}提款单数据",
                        "商户名称": m_name,
                        f"{adapter.label}商户号": m_id,
                        "提款笔数": 0,
                        "总提款金额": 0.00,
                    }]))
                    with pd.ExcelWriter(tmp_file, engine="openpyxl") as writer:
                        df_empty.to_excel(writer, sheet_name=adapter.empty_sheet_title, index=False)
                        summary_df.to_excel(writer, sheet_name="月度汇总", index=False)
                        core.autofit_excel_writer(writer)
                    os.replace(tmp_file, out_file)
                    generated_files.append(out_file)
                    success_count += 1
                    log(f"  [-] {adapter.detail_progress_word} {m_name} 无交易记录，"
                        f"已生成标准空白对账表: {os.path.basename(out_file)}")
                except Exception as ex:
                    try:
                        if os.path.exists(tmp_file):
                            os.remove(tmp_file)
                    except OSError:
                        pass
                    log(f"[WARN] 创建{adapter.detail_progress_word} {m_name} 空白对账表失败: {ex}")
                continue

            df = pd.DataFrame(rows)
            ok = write_detail_excel(
                out_file, df, adapter.detail_time_col,
                split_by_month=split_by_month,
                sheet_title=("交易明细" if adapter.key == "abc" else "提款明细"),
                summary_labels={"merchant": "商户总额", "fee": "服务费总额"},
                log=log,
            )
            if ok:
                generated_files.append(out_file)
                success_count += 1
            else:
                log(f"[WARN] 导出{adapter.detail_progress_word} {m_name} 失败")

        log(f"[SUCCESS] {adapter.detail_done_text}共生成 {success_count} 个商户对账文件。")
        return generated_files
    finally:
        conn.close()
