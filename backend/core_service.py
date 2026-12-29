import os
import re
import csv
import glob
import copy
import math
import time
import queue
import threading
try:
    import pymysql
except ImportError:
    pymysql = None
import pandas as pd
import numpy as np
from decimal import Decimal, ROUND_HALF_UP, InvalidOperation
from datetime import datetime, timedelta
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, Alignment, PatternFill

# ==============================================================================
# 数据库配置（I-08：密码仅从环境变量读取，不再硬编码默认值）
#   QRZD_DB_HOST / QRZD_DB_PORT / QRZD_DB_USER / QRZD_DB_PASSWORD / QRZD_DB_NAME
#   本地开发可在 dashbord-web/.env 中配置（已被 .gitignore 忽略，不随仓库同步）
# ==============================================================================
from env_loader import load_dotenv_once

load_dotenv_once()

DB_CONFIG = {
    'host': os.environ.get('QRZD_DB_HOST', '').strip(),
    'port': int(os.environ.get('QRZD_DB_PORT', '3306')),
    'user': os.environ.get('QRZD_DB_USER', '').strip(),
    'password': os.environ.get('QRZD_DB_PASSWORD', ''),
    'database': os.environ.get('QRZD_DB_NAME', 'qrzd'),
    'charset': 'utf8mb4',
    'ssl_ca': os.environ.get('QRZD_DB_SSL_CA', '').strip(),
}
if not DB_CONFIG['password']:
    print('[WARN] core_service: 未配置环境变量 QRZD_DB_PASSWORD（数据库密码为空），'
          '请在 .env 或环境变量中注入 RDS 密码。')

# 自适应探测根目录（优先使用当前程序所在目录或其父级目录）
_curr_dir = os.path.dirname(os.path.abspath(__file__))
_parent_dir = os.path.dirname(_curr_dir)

if os.path.exists(os.path.join(_curr_dir, 'template')):
    BASE_DIR = _curr_dir
elif os.path.exists(os.path.join(_parent_dir, 'template')):
    BASE_DIR = _parent_dir
else:
    BASE_DIR = _curr_dir

TEMPLATE_DIR = os.path.join(BASE_DIR, 'template')
TAX_OUTPUT_DIR = os.path.join(BASE_DIR, '报税报表')
DETAIL_OUTPUT_DIR = os.path.join(BASE_DIR, 'output')


# 统一的标准平台信息与表头定义（P2-02：支持环境变量覆盖）
PLATFORM_COMPANY = os.environ.get('QRZD_PLATFORM_COMPANY', '').strip() or '杭州微校互联科技有限公司'
_PLATFORM_TAX_ID_ENV = os.environ.get('QRZD_PLATFORM_TAX_ID', '').strip()
PLATFORM_TAX_ID = _PLATFORM_TAX_ID_ENV or '913301063229117555'
PLATFORM_NAME = os.environ.get('QRZD_PLATFORM_NAME', '').strip() or '征订运营数据中心'
if (not _PLATFORM_TAX_ID_ENV) or _PLATFORM_TAX_ID_ENV in ('913301000000000000', 'change-me'):
    if os.environ.get('QRZD_STRICT_TAX_META', '0').strip() == '1':
        raise ValueError('QRZD_STRICT_TAX_META=1 但未配置有效的 QRZD_PLATFORM_TAX_ID')
    print('[WARN] core_service: 未配置环境变量 QRZD_PLATFORM_TAX_ID，当前使用内置值；请在 .env 中显式配置。', flush=True)

ID_META = [
    f"互联网平台企业名称*：,{PLATFORM_COMPANY}" + "," * 19,
    f"互联网平台企业统一社会信用代码（纳税人识别号）*：,{PLATFORM_TAX_ID}" + "," * 19,
    f"平台名称*：,{PLATFORM_NAME}" + "," * 19
]

INC_META = [
    f"互联网平台企业名称*：,{PLATFORM_COMPANY}" + "," * 25,
    f"互联网平台企业统一社会信用代码（纳税人识别号）*：,{PLATFORM_TAX_ID}" + "," * 25,
    f"平台名称*：,{PLATFORM_NAME}" + "," * 25
]

ID_HEADERS = [
    '序号', '是否已取得登记证照*', '名称（姓名）', '统一社会信用代码（纳税人识别号）',
    '专业服务机构标识', '姓名', '证件类型', '证件号码', '国家或地区',
    '是否存在免于报送收入信息情形', '免报类型', '地址', '店铺（用户）名称*',
    '店铺（用户）唯一标识码*', '网址链接', '结算（支付）账户信息',
    '联系人姓名*', '联系电话*', '经营开始时间*', '经营结束时间', '信息状态标识*'
]

INC_HEADERS = [
    '序号', '是否已取得登记证照*', '名称（姓名）', '统一社会信用代码（纳税人识别号）',
    '姓名', '证件类型', '证件号码', '国家或地区', '收入来源的互联网平台名称*',
    '收入来源的店铺（用户）名称*', '收入来源的店铺（用户）唯一标识码*',
    '已取得登记证照的平台内经营者收入信息-销售货物取得的收入：收入总额（元）',
    '已取得登记证照的平台内经营者收入信息-销售货物取得的收入：退款金额（元）',
    '已取得登记证照的平台内经营者收入信息-销售无形资产取得的收入：收入总额（元）',
    '已取得登记证照的平台内经营者收入信息-销售无形资产取得的收入：退款金额（元）',
    '已取得登记证照的平台内经营者收入信息-销售服务取得的收入：收入总额（元）',
    '已取得登记证照的平台内经营者收入信息-销售服务取得的收入：退款金额（元）',
    '未取得登记证照的平台内的经营者和从业人员收入信息：收入总额（元）',
    '未取得登记证照的平台内的经营者和从业人员收入信息：退款金额（元）',
    '未取得登记证照的平台内的经营者和从业人员收入信息-其中：销售货物（元）',
    '未取得登记证照的平台内的经营者和从业人员收入信息-其中：运输服务（元）',
    '未取得登记证照的平台内的经营者和从业人员收入信息-其中：劳务报酬（元）',
    '未取得登记证照的平台内的经营者和从业人员收入信息-其中：稿酬（元）',
    '未取得登记证照的平台内的经营者和从业人员收入信息-其中：特许权使用费（元）',
    '从事其他网络交易活动取得的收入（净额）（元）*',
    '支付给平台的佣金、服务费合计金额（元）*',
    '交易（订单）数量（笔）*'
]


# ==============================================================================
# 通用基础工具
# ==============================================================================

def format_number_val(val, default='0'):
    """格式化数值（使用 Decimal 避免浮点误差，过滤 NaN/Inf，去除末尾 .0）。"""
    if val is None:
        return default
    try:
        if pd.isna(val):
            return default
    except (TypeError, ValueError):
        pass
    s = str(val).strip()
    if s == '':
        return default
    try:
        d = Decimal(s)
        if not d.is_finite():
            return default
        q = d.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
        if q == q.to_integral_value():
            return str(int(q))
        return format(q.normalize(), 'f')
    except (InvalidOperation, ValueError, TypeError):
        if isinstance(val, float) and (math.isnan(val) or math.isinf(val)):
            return default
        return s


def split_amount_exact(receipt, refund=0):
    """资金守恒拆分：先算平台服务费(1% 四舍五入到分)，再以净额减服务费得商户金额。
    保证恒等式：merchant_amount + platform_fee == net。
    """
    r = Decimal(str(receipt or 0))
    rf = Decimal(str(refund or 0))
    if not r.is_finite():
        r = Decimal('0')
    if not rf.is_finite():
        rf = Decimal('0')
    net = (r - rf).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
    fee = (net * Decimal('0.01')).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
    merchant = net - fee
    return merchant, fee


def to_half_open_range(start_date, end_date):
    """将日期/时间字符串规范为半开区间 [start, end_exclusive)。
    若 end_date 为纯日期或以 23:59:59 结尾，自动推进至次日 00:00:00，避免毫秒级订单漏统计。
    """
    s_raw = str(start_date or '').strip()
    e_raw = str(end_date or '').strip()
    s_day = datetime.strptime(s_raw[:10], '%Y-%m-%d')
    e_day = datetime.strptime(e_raw[:10], '%Y-%m-%d')
    if s_day > e_day:
        s_day, e_day = e_day, s_day
        s_raw, e_raw = e_raw, s_raw
    s_out = s_day.strftime('%Y-%m-%d 00:00:00')
    if len(e_raw) <= 10 or e_raw[11:19] == '23:59:59':
        e_out = (e_day + timedelta(days=1)).strftime('%Y-%m-%d 00:00:00')
    else:
        e_out = datetime.strptime(e_raw[:19], '%Y-%m-%d %H:%M:%S').strftime('%Y-%m-%d %H:%M:%S')
    return s_out, e_out


def autofit_excel_writer(writer, min_width=14, max_width=60, padding=4, sample_rows=500):
    """
    自动自适应调整 ExcelWriter 中所有工作表的列宽（采样前 sample_rows 行并复用 Alignment 单例）。
    同时冻结首行，并设置内容垂直居中。
    """
    try:
        from openpyxl.styles import Alignment
        default_align = Alignment(vertical='center', wrap_text=False)
        wb = getattr(writer, 'book', writer)
        for ws in wb.worksheets:
            ws.freeze_panes = 'A2'
            ws.row_dimensions[1].height = 24

            for col in ws.columns:
                max_len = 0
                col_letter = col[0].column_letter
                for idx, cell in enumerate(col):
                    if cell.alignment and cell.alignment.horizontal:
                        cell.alignment = Alignment(
                            horizontal=cell.alignment.horizontal,
                            vertical='center',
                            wrap_text=False
                        )
                    else:
                        cell.alignment = default_align

                    if idx <= sample_rows:
                        val = cell.value
                        if val is not None:
                            for line in str(val).splitlines():
                                w = sum(2 if ord(c) > 127 else 1 for c in line)
                                if w > max_len:
                                    max_len = w

                ws.column_dimensions[col_letter].width = min(max(max_len + padding, min_width), max_width)
    except Exception as e:
        print(f"[WARN] 调整Excel列宽失败: {e}")


_FORMULA_PREFIXES = ('=', '+', '-', '@', '\t', '\r')


def sanitize_spreadsheet_cell(val):
    """BE-06：中和 CSV/Excel 公式注入前缀（剥离零宽/BOM/控制字符前导；保留数值类型不变）。"""
    if isinstance(val, str) and val:
        stripped = re.sub(r'^[\s\ufeff\u200b-\u200f\x00-\x1f]+', '', val)
        if val[0] in _FORMULA_PREFIXES or (stripped and stripped[0] in _FORMULA_PREFIXES):
            return "'" + val
    return val


def split_sql_statements(raw: str) -> list:
    """状态机切分 SQL 语句：安全处理单/双引号转义、反引号、行内 -- 与 /* */ 注释。"""
    stmts = []
    buf = []
    i = 0
    n = len(raw)
    in_quote = None
    while i < n:
        ch = raw[i]
        nxt = raw[i + 1] if i + 1 < n else ""
        if in_quote:
            buf.append(ch)
            if ch == "\\" and in_quote != "`" and i + 1 < n:
                buf.append(nxt)
                i += 2
                continue
            if ch == in_quote:
                if nxt == in_quote:
                    buf.append(nxt)
                    i += 2
                    continue
                in_quote = None
            i += 1
            continue
        if ch == "#" or (ch == "-" and nxt == "-" and (i + 2 >= n or raw[i + 2] in (" ", "\t", "\r", "\n"))):
            nl = raw.find("\n", i)
            if nl == -1:
                break
            buf.append("\n")
            i = nl + 1
            continue
        if ch == "/" and nxt == "*":
            end = raw.find("*/", i + 2)
            if end == -1:
                break
            buf.append(" ")
            i = end + 2
            continue
        if ch in ("'", '"', "`"):
            in_quote = ch
            buf.append(ch)
            i += 1
            continue
        if ch == ";":
            stmt = "".join(buf).strip()
            if stmt:
                stmts.append(stmt)
            buf = []
            i += 1
            continue
        buf.append(ch)
        i += 1
    tail = "".join(buf).strip()
    if tail:
        stmts.append(tail)
    return stmts


def safe_filename_segment(text, max_len=80):
    """BE-08：清洗商户名/商户号，消除路径穿越与非法字符。"""
    cleaned = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', '_', str(text or '').strip())
    cleaned = cleaned.replace('..', '_').strip(' ._')
    return (cleaned or 'unnamed')[:max_len]


# 轻量线程安全 MySQL 连接池（BE-13：BoundedSemaphore 限流 + 有界等待 + 空闲心跳）
_POOL_LOCK = threading.Lock()
_POOLS = {}
_POOL_SEMS = {}
_POOL_MAX_SIZE = int(os.environ.get('QRZD_DB_POOL_SIZE', '24'))
_POOL_ACQUIRE_TIMEOUT = float(os.environ.get('QRZD_DB_POOL_TIMEOUT', '10'))
_POOL_PING_IDLE_SECONDS = float(os.environ.get('QRZD_DB_PING_IDLE_SECONDS', '60'))


class _PooledConnection:
    """代理 pymysql 连接：close() 时归还连接池并释放信号量（记录空闲时间以跳过热连接 ping）。"""

    def __init__(self, pool_key, conn, sem=None):
        self._pool_key = pool_key
        self._conn = conn
        self._sem = sem
        self._closed = False

    def __getattr__(self, name):
        return getattr(self._conn, name)

    def close(self):
        if self._closed:
            return
        self._closed = True
        conn = self._conn
        sem = self._sem
        self._conn = None
        self._sem = None
        try:
            if conn is not None:
                try:
                    if not conn.open:
                        conn = None
                    else:
                        conn.rollback()
                except Exception:
                    try:
                        conn.close()
                    except Exception:
                        pass
                    conn = None
            if conn is not None:
                q = _POOLS.get(self._pool_key)
                if q is not None:
                    try:
                        q.put_nowait((conn, time.monotonic()))
                        conn = None
                    except queue.Full:
                        pass
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass
        finally:
            if sem is not None:
                try:
                    sem.release()
                except ValueError:
                    pass


def _pool_key(db_config):
    return (
        db_config.get('host', 'localhost'),
        int(db_config.get('port', 3306)),
        db_config.get('user', 'root'),
        db_config.get('database', 'qrzd'),
        db_config.get('charset', 'utf8mb4'),
        str(db_config.get('ssl_ca') or ''),
    )


def _require_pymysql():
    global pymysql
    if pymysql is None:
        import pymysql as _pm
        pymysql = _pm
    return pymysql


def get_db_connection(db_config, pooled=True):
    """获取数据库连接（BE-13/DATA-06：连接池限流、可选 TLS、强制 +08:00 会话时区）。"""
    pm = _require_pymysql()
    conn_params = {
        'host': db_config.get('host', 'localhost'),
        'port': int(db_config.get('port', 3306)),
        'user': db_config.get('user', 'root'),
        'password': db_config.get('password', ''),
        'database': db_config.get('database', 'qrzd'),
        'charset': db_config.get('charset', 'utf8mb4'),
        'cursorclass': pm.cursors.DictCursor,
        'connect_timeout': 10,
        'read_timeout': 60,
        'write_timeout': 60,
        'init_command': "SET time_zone = '+08:00'",
    }
    ssl_ca = str(db_config.get('ssl_ca') or '').strip()
    if ssl_ca:
        conn_params['ssl'] = {'ca': ssl_ca}

    if not pooled:
        return pm.connect(**conn_params)

    key = _pool_key(db_config)
    with _POOL_LOCK:
        q = _POOLS.get(key)
        sem = _POOL_SEMS.get(key)
        if q is None:
            q = queue.Queue(maxsize=_POOL_MAX_SIZE)
            sem = threading.BoundedSemaphore(value=_POOL_MAX_SIZE)
            _POOLS[key] = q
            _POOL_SEMS[key] = sem

    if not sem.acquire(timeout=_POOL_ACQUIRE_TIMEOUT):
        raise RuntimeError(f"数据库连接池繁忙（等待超时 {_POOL_ACQUIRE_TIMEOUT:.0f}s，上限 {_POOL_MAX_SIZE}）")
    try:
        while True:
            try:
                item = q.get_nowait()
            except queue.Empty:
                raw = pm.connect(**conn_params)
                return _PooledConnection(key, raw, sem)
            raw, idle_since = item if isinstance(item, tuple) else (item, 0.0)
            if (time.monotonic() - idle_since) < _POOL_PING_IDLE_SECONDS and getattr(raw, "open", True):
                return _PooledConnection(key, raw, sem)
            try:
                raw.ping(reconnect=True)
                return _PooledConnection(key, raw, sem)
            except Exception:
                try:
                    raw.close()
                except Exception:
                    pass
    except Exception:
        sem.release()
        raise


def close_all_pools():
    """优雅停机时安全关闭所有连接池内的空闲连接并清空池字典。"""
    with _POOL_LOCK:
        pools = list(_POOLS.values())
        _POOLS.clear()
        _POOL_SEMS.clear()
    for q in pools:
        while True:
            try:
                item = q.get_nowait()
            except Exception:
                break
            raw = item[0] if isinstance(item, tuple) else item
            try:
                raw.close()
            except Exception:
                pass


def test_db_connection(db_config):
    """测试数据库连接（BE-13：异常路径保证归还/关闭连接）。"""
    conn = None
    try:
        conn = get_db_connection(db_config)
        with conn.cursor() as cur:
            cur.execute("SELECT 1 AS ok")
            cur.fetchone()
        return True, "数据库连接成功！"
    except Exception as e:
        return False, f"连接失败: {str(e)}"
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass


def save_standard_csv(meta_lines, df, headers, output_path, encoding='gbk', log=print):
    """保存符合国家税局标准规范的CSV文件（BE-06/BE-16：公式注入中和 + .part 原子写入）。"""
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    tmp_path = output_path + '.part'
    try:
        cols = [df[h].tolist() if h in df.columns else [''] * len(df) for h in headers]
        dropped_chars = 0
        with open(tmp_path, 'w', encoding=encoding, newline='', errors='ignore') as f:
            for line in meta_lines:
                f.write(line + '\n')
            writer = csv.writer(f, quoting=csv.QUOTE_MINIMAL)
            writer.writerow(headers)
            for row_tuple in zip(*cols):
                row_vals = []
                for val in row_tuple:
                    if val is None:
                        row_vals.append('')
                    elif isinstance(val, (int, float, Decimal)):
                        if isinstance(val, float) and math.isnan(val):
                            row_vals.append('')
                        else:
                            row_vals.append(val)
                    else:
                        sval = str(val).strip()
                        try:
                            sval.encode(encoding)
                        except UnicodeEncodeError:
                            dropped_chars += len(sval) - len(sval.encode(encoding, errors='ignore').decode(encoding, errors='ignore'))
                        row_vals.append(sanitize_spreadsheet_cell(sval))
                writer.writerow(row_vals)
        os.replace(tmp_path, output_path)
        if dropped_chars:
            log(f"[WARN] 报送表存在 {dropped_chars} 个非 {encoding.upper()} 字符已被忽略: {output_path}")
        log(f"[SUCCESS] 成功保存标准报送表: {output_path} (编码: {encoding})")
        return True
    except PermissionError:
        try:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)
        except Exception:
            pass
        log(f"[ERROR] 保存失败: 文件被其他程序（如 Excel）占用: {output_path}，请关闭后重试！")
        return False
    except Exception as e:
        try:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)
        except Exception:
            pass
        log(f"[ERROR] 保存标准CSV异常: {e}")
        return False

def get_month_range_str(start_date_str, end_date_str):
    """从时间提取月份范围（如 7-9月）"""
    try:
        s = datetime.strptime(start_date_str[:10], '%Y-%m-%d')
        e = datetime.strptime(end_date_str[:10], '%Y-%m-%d')
        if s.year == e.year:
            return f"{s.month}月" if s.month == e.month else f"{s.month}-{e.month}月"
        return f"{s.year}年{s.month}月-{e.year}年{e.month}月"
    except Exception:
        return ""


# ==============================================================================
# 业务板块一：税局涉税信息报送生成（细节收敛到 channel_adapters.ChannelAdapter）
# ==============================================================================

def _channel_adapters():
    import channel_adapters as ca
    return ca


def generate_abc_identity(start_date, end_date, db_config=DB_CONFIG, template_dir=TEMPLATE_DIR, output_dir=TAX_OUTPUT_DIR, log=print):
    """生成农行身份信息报送表"""
    ca = _channel_adapters()
    return ca.generate_identity(ca.ABC, start_date, end_date, db_config,
                                template_dir=template_dir, output_dir=output_dir, log=log)


def generate_abc_income(start_date, end_date, db_config=DB_CONFIG, template_dir=TEMPLATE_DIR, output_dir=TAX_OUTPUT_DIR, log=print):
    """生成农行收入信息报送表"""
    ca = _channel_adapters()
    return ca.generate_income(ca.ABC, start_date, end_date, db_config, output_dir=output_dir, log=log)


def generate_llpay_identity(start_date, end_date, db_config=DB_CONFIG, template_dir=TEMPLATE_DIR, output_dir=TAX_OUTPUT_DIR, log=print):
    """生成连连身份信息报送表"""
    ca = _channel_adapters()
    return ca.generate_identity(ca.LLPAY, start_date, end_date, db_config,
                                template_dir=template_dir, output_dir=output_dir, log=log)


def generate_llpay_income(start_date, end_date, db_config=DB_CONFIG, template_dir=TEMPLATE_DIR, output_dir=TAX_OUTPUT_DIR, log=print):
    """生成连连收入信息报送表"""
    ca = _channel_adapters()
    return ca.generate_income(ca.LLPAY, start_date, end_date, db_config, output_dir=output_dir, log=log)


INCOME_DECIMAL_COLS = [
    "已取得登记证照的平台内经营者收入信息-销售货物取得的收入：收入总额（元）",
    "已取得登记证照的平台内经营者收入信息-销售货物取得的收入：退款金额（元）",
    "已取得登记证照的平台内经营者收入信息-销售无形资产取得的收入：收入总额（元）",
    "已取得登记证照的平台内经营者收入信息-销售无形资产取得的收入：退款金额（元）",
    "已取得登记证照的平台内经营者收入信息-销售服务取得的收入：收入总额（元）",
    "已取得登记证照的平台内经营者收入信息-销售服务取得的收入：退款金额（元）",
    "从事其他网络交易活动取得的收入（净额）（元）*",
    "支付给平台的佣金、服务费合计金额（元）*",
]
INCOME_INT_COLS = [
    "交易（订单）数量（笔）*",
]


def _to_dec(v) -> Decimal:
    s = str(v if v is not None else "").strip().replace(",", "")
    if not s or s.lower() == "nan":
        return Decimal("0")
    try:
        d = Decimal(s)
        return d if d.is_finite() else Decimal("0")
    except InvalidOperation:
        return Decimal("0")


def _to_int(v) -> int:
    return int(_to_dec(v).to_integral_value(rounding=ROUND_HALF_UP))


def _tax_merge_key(row) -> tuple:
    """跨渠道合并分组键：优先 (名称, 税号)，税号为空时按名称归并。"""
    name = str(row.get('名称（姓名）') or row.get('店铺（用户）名称*') or '').strip()
    tax_id = str(row.get('统一社会信用代码（纳税人识别号）') or '').strip()
    return (name, tax_id)


def merge_identity_df(df1, df2, headers, log=print):
    """合并身份表：按主体去重，并在存在多渠道不同店铺标识/结算账户时打印告警。"""
    df_comb = pd.concat([df1, df2], ignore_index=True)
    if df_comb.empty:
        return pd.DataFrame(columns=headers)
    with pd.option_context("future.no_silent_downcasting", True):
        df_comb = df_comb.replace(r'^\s*$', np.nan, regex=True).infer_objects(copy=False)
    key_col = '名称（姓名）' if '名称（姓名）' in df_comb.columns else (
        '店铺（用户）名称*' if '店铺（用户）名称*' in df_comb.columns else None
    )
    if key_col:
        tax_col = '统一社会信用代码（纳税人识别号）'
        df_comb['__merge_name'] = df_comb[key_col].fillna('').astype(str).str.strip()
        df_comb['__merge_tax'] = df_comb[tax_col].fillna('').astype(str).str.strip() if tax_col in df_comb.columns else ''
        for (nm, tx), grp in df_comb.groupby(['__merge_name', '__merge_tax'], sort=False, dropna=False):
            if len(grp) > 1:
                shop_ids = sorted({str(x).strip() for x in grp.get('店铺（用户）唯一标识码*', []) if pd.notna(x) and str(x).strip()})
                accts = sorted({str(x).strip() for x in grp.get('结算（支付）账户信息', []) if pd.notna(x) and str(x).strip()})
                if len(shop_ids) > 1 or len(accts) > 1:
                    log(f"[WARN] 身份表主体「{nm}」存在多渠道标识将被合并：店铺码={shop_ids}，结算账户={accts}")
        df_merged = df_comb.groupby(['__merge_name', '__merge_tax'], as_index=False, sort=False, dropna=False).first()
        df_merged = df_merged.drop(columns=['__merge_name', '__merge_tax'], errors='ignore')
    else:
        df_merged = df_comb.drop_duplicates()
    df_merged = df_merged.reindex(columns=headers)
    df_merged['序号'] = [str(i) for i in range(1, len(df_merged) + 1)]
    return df_merged


def merge_income_df(df1, df2, headers, log=print):
    """合并收入表（P0-01）：使用 Decimal 精确累加所有金额与订单笔数，并执行总额守恒强校验。"""
    df_comb = pd.concat([df1, df2], ignore_index=True)
    if df_comb.empty:
        return pd.DataFrame(columns=headers)

    # 合并前总额快照
    expect_dec = {}
    for col in INCOME_DECIMAL_COLS:
        s1 = sum((_to_dec(v) for v in df1[col]), Decimal("0")) if col in df1.columns else Decimal("0")
        s2 = sum((_to_dec(v) for v in df2[col]), Decimal("0")) if col in df2.columns else Decimal("0")
        expect_dec[col] = s1 + s2
    expect_int = {}
    for col in INCOME_INT_COLS:
        s1 = sum((_to_int(v) for v in df1[col]), 0) if col in df1.columns else 0
        s2 = sum((_to_int(v) for v in df2[col]), 0) if col in df2.columns else 0
        expect_int[col] = s1 + s2

    grouped = {}
    key_order = []
    # 当同一主体在另一渠道税号为空时，关联到已知税号分组键
    name_to_key = {}
    # 改用列字典拉取 + 索引迭代，避免 pandas iterrows() 的逐行 Series 构造成本（提速 10-40x）
    col_names = list(df_comb.columns)
    col_pos = {c: i for i, c in enumerate(col_names)}
    dec_cols = [c for c in INCOME_DECIMAL_COLS if c in col_pos]
    int_cols = [c for c in INCOME_INT_COLS if c in col_pos]
    hdr_in_df = [h for h in headers if h in col_pos]
    text_hdrs = [h for h in hdr_in_df if h not in INCOME_DECIMAL_COLS and h not in INCOME_INT_COLS and h != '序号']
    cols_data = [df_comb[c].tolist() for c in col_names]
    idx_name = col_pos.get('名称（姓名）')
    idx_shop = col_pos.get('店铺（用户）名称*')
    idx_tax = col_pos.get('统一社会信用代码（纳税人识别号）')

    def _clean_text(v):
        if v is None:
            return ''
        if isinstance(v, float) and math.isnan(v):
            return ''
        sval = str(v).strip()
        return '' if sval.lower() == 'nan' else sval

    # 预扫构建完整的 名称 -> (名称, 税号) 映射，避免空税号行在前时被拆分成两组
    for row_vals in zip(*cols_data):
        raw_name = (_clean_text(row_vals[idx_name]) if idx_name is not None else '') or (_clean_text(row_vals[idx_shop]) if idx_shop is not None else '')
        raw_tax = _clean_text(row_vals[idx_tax]) if idx_tax is not None else ''
        if raw_tax:
            name_to_key.setdefault(raw_name, (raw_name, raw_tax))

    for row_vals in zip(*cols_data):
        raw_name = (_clean_text(row_vals[idx_name]) if idx_name is not None else '') or (_clean_text(row_vals[idx_shop]) if idx_shop is not None else '')
        raw_tax = _clean_text(row_vals[idx_tax]) if idx_tax is not None else ''
        if raw_tax:
            key = (raw_name, raw_tax)
            name_to_key.setdefault(raw_name, key)
        else:
            key = name_to_key.get(raw_name, (raw_name, ''))
        if key not in grouped:
            base = {h: '' for h in headers}
            for h in hdr_in_df:
                sval = _clean_text(row_vals[col_pos[h]])
                if sval:
                    base[h] = sval
            for col in INCOME_DECIMAL_COLS:
                base[col] = Decimal("0")
            for col in INCOME_INT_COLS:
                base[col] = 0
            grouped[key] = base
            key_order.append(key)
        else:
            base = grouped[key]
            for h in text_hdrs:
                if not base.get(h):
                    sval = _clean_text(row_vals[col_pos[h]])
                    if sval:
                        base[h] = sval
        target = grouped[key]
        for col in dec_cols:
            target[col] += _to_dec(row_vals[col_pos[col]])
        for col in int_cols:
            target[col] += _to_int(row_vals[col_pos[col]])

    rows_out = []
    for idx, key in enumerate(key_order, 1):
        rec = dict(grouped[key])
        rec['序号'] = str(idx)
        for col in INCOME_DECIMAL_COLS:
            rec[col] = format_number_val(rec[col], '0')
        for col in INCOME_INT_COLS:
            rec[col] = str(int(rec[col]))
        rows_out.append(rec)

    df_merged = pd.DataFrame(rows_out).reindex(columns=headers)

    # 总额守恒强校验
    for col, expected in expect_dec.items():
        actual = sum((_to_dec(v) for v in df_merged[col]), Decimal("0")) if col in df_merged.columns else Decimal("0")
        if actual != expected:
            msg = f"[ERROR] 跨渠道收入表合并金额守恒校验失败: 列={col}, 期望={expected}, 实际={actual}"
            log(msg)
            raise ValueError(f"跨渠道收入表合并金额守恒校验失败: {col}")
    for col, expected in expect_int.items():
        actual = sum((_to_int(v) for v in df_merged[col]), 0) if col in df_merged.columns else 0
        if actual != expected:
            msg = f"[ERROR] 跨渠道收入表合并笔数守恒校验失败: 列={col}, 期望={expected}, 实际={actual}"
            log(msg)
            raise ValueError(f"跨渠道收入表合并笔数守恒校验失败: {col}")
    return df_merged


def merge_tax_reports(tax_output_dir=TAX_OUTPUT_DIR, log=print):
    """跨渠道合并身份表与收入表，生成最终符合税局规范的 CSV"""
    log(">> 开始合并农行与连连报送数据（去重与表头校准）...")

    def find_latest_file(pattern, fallback):
        matches = glob.glob(os.path.join(tax_output_dir, pattern))
        if matches:
            matches.sort(key=lambda x: os.path.getmtime(x), reverse=True)
            return matches[0]
        return os.path.join(tax_output_dir, fallback)

    def read_csv_data(filepath):
        if not os.path.exists(filepath):
            log(f"提示: 未找到合并源文件: {filepath}")
            return pd.DataFrame()
        last_err = None
        for enc in ['utf-8-sig', 'gbk', 'gb18030', 'utf-8']:
            try:
                return pd.read_csv(filepath, encoding=enc, skiprows=3, dtype=str)
            except Exception as ex:
                last_err = ex
                continue
        msg = f"[ERROR] 合并源文件编码解析失败: {os.path.basename(filepath)} ({last_err})"
        log(msg)
        raise RuntimeError(f"合并源文件编码解析失败: {os.path.basename(filepath)}")

    # 1. 合并身份表
    id_f1 = find_latest_file("农行*《平台内的经营者和从业人员身份信息报送表》导入模板.csv", "农行-《平台内的经营者和从业人员身份信息报送表》导入模板.csv")
    id_f2 = find_latest_file("连连*《平台内的经营者和从业人员身份信息报送表》导入模板.csv", "连连-《平台内的经营者和从业人员身份信息报送表》导入模板.csv")
    log(f"合并身份表源1: {os.path.basename(id_f1)}")
    log(f"合并身份表源2: {os.path.basename(id_f2)}")

    id_df = merge_identity_df(read_csv_data(id_f1), read_csv_data(id_f2), ID_HEADERS, log=log)
    if not id_df.empty:
        id_df['信息状态标识*'] = '01'
        if '专业服务机构标识' in id_df.columns:
            id_df['专业服务机构标识'] = id_df['专业服务机构标识'].fillna('00|否')
        if '是否已取得登记证照*' in id_df.columns:
            id_df['是否已取得登记证照*'] = id_df['是否已取得登记证照*'].fillna('Y')
        out_id = os.path.join(tax_output_dir, "《平台内的经营者和从业人员身份信息报送表》导入模板.csv")
        if not save_standard_csv(ID_META, id_df, ID_HEADERS, out_id, encoding='gbk', log=log):
            raise RuntimeError("保存合并身份信息报送表失败")

    # 2. 合并收入表（精确累加 + 守恒校验）
    inc_f1 = find_latest_file("农行*《平台内的经营者和从业人员收入信息报送表》导入模板.csv", "农行-《平台内的经营者和从业人员收入信息报送表》导入模板.csv")
    inc_f2 = find_latest_file("连连*《平台内的经营者和从业人员收入信息报送表》导入模板.csv", "连连-《平台内的经营者和从业人员收入信息报送表》导入模板.csv")
    log(f"合并收入表源1: {os.path.basename(inc_f1)}")
    log(f"合并收入表源2: {os.path.basename(inc_f2)}")

    inc_df = merge_income_df(read_csv_data(inc_f1), read_csv_data(inc_f2), INC_HEADERS, log=log)
    if not inc_df.empty:
        unlicensed_cols = [c for c in INC_HEADERS if '未取得登记证照' in c]
        for idx, row in inc_df.iterrows():
            is_licensed = str(row.get('是否已取得登记证照*', 'Y')).strip().upper() == 'Y'
            if is_licensed:
                for c in unlicensed_cols:
                    inc_df.at[idx, c] = ''
                for c in ['姓名', '证件类型', '证件号码', '国家或地区']:
                    inc_df.at[idx, c] = ''

        out_inc = os.path.join(tax_output_dir, "《平台内的经营者和从业人员收入信息报送表》导入模板.csv")
        if not save_standard_csv(INC_META, inc_df, INC_HEADERS, out_inc, encoding='gbk', log=log):
            raise RuntimeError("保存合并收入信息报送表失败")

    log("[SUCCESS] 报税报表合并全部完成！")
    return True


# ==============================================================================
# 业务板块二：商户对账单明细导出 (Excel)（细节收敛到 channel_adapters.ChannelAdapter）
# ==============================================================================

def export_abc_order_details(start_date, end_date, db_config=DB_CONFIG, output_dir=DETAIL_OUTPUT_DIR, split_by_month=True,
                             merchant_filter="", log=print, progress_callback=None):
    """导出农行订单交易明细"""
    ca = _channel_adapters()
    return ca.export_details(ca.ABC, start_date, end_date, db_config, output_dir=output_dir,
                             split_by_month=split_by_month, merchant_filter=merchant_filter,
                             log=log, progress_callback=progress_callback)


def export_llpay_withdraw_details(start_date, end_date, db_config=DB_CONFIG, output_dir=DETAIL_OUTPUT_DIR, split_by_month=True,
                                  merchant_filter="", log=print, progress_callback=None):
    """导出连连提款单及交易明细"""
    ca = _channel_adapters()
    return ca.export_details(ca.LLPAY, start_date, end_date, db_config, output_dir=output_dir,
                             split_by_month=split_by_month, merchant_filter=merchant_filter,
                             log=log, progress_callback=progress_callback)

# ==============================================================================
# 业务板块二补充：同一商户「农行 + 连连」双渠道 Excel 自动合并
# ==============================================================================

MERGED_SUBDIR = "双渠道合并对账单"  # 合并文件单独存放，避免与原始拆分文件混淆

# 文件名格式：农行-订单明细-{商户名}-{商户号}.xlsx / 连连-提款单明细-{商户名}-{商户号}.xlsx
# 商户名中可能自带 "-"，因此名称部分使用贪婪匹配，末尾一段才是商户号。
_DETAIL_FILE_PATTERN = re.compile(r'^(农行-订单明细|连连-提款单明细)-(.+)-([^-]+)\.xlsx$')


def _safe_sheet_title(title):
    """清理 Excel 工作表名称中的非法字符，并限制 31 字符长度。"""
    cleaned = re.sub(r'[\\/*?:\[\]]', ' ', str(title)).strip() or 'Sheet'
    return cleaned[:31]


def _copy_worksheet(src_ws, dst_ws):
    """把一个工作表连同常用格式复制到目标工作簿。"""
    for row in src_ws.iter_rows():
        for cell in row:
            new_cell = dst_ws.cell(row=cell.row, column=cell.column, value=cell.value)
            if cell.has_style:
                new_cell.font = copy.copy(cell.font)
                new_cell.fill = copy.copy(cell.fill)
                new_cell.border = copy.copy(cell.border)
                new_cell.alignment = copy.copy(cell.alignment)
                new_cell.number_format = cell.number_format
                new_cell.protection = copy.copy(cell.protection)

    for key, dim in src_ws.column_dimensions.items():
        dst_ws.column_dimensions[key].width = dim.width
        dst_ws.column_dimensions[key].hidden = dim.hidden
    for key, dim in src_ws.row_dimensions.items():
        if dim.height:
            dst_ws.row_dimensions[key].height = dim.height
    for merged_range in src_ws.merged_cells.ranges:
        dst_ws.merge_cells(str(merged_range))
    dst_ws.freeze_panes = src_ws.freeze_panes
    if src_ws.auto_filter.ref:
        dst_ws.auto_filter.ref = src_ws.auto_filter.ref
    dst_ws.sheet_view.showGridLines = src_ws.sheet_view.showGridLines


# 合并汇总时忽略的说明性字段（例如「本期间内暂无已成功的连连提款单数据」）
_SUMMARY_IGNORE_HEADERS = {'说明'}


def _extract_summary_rows(src_wb, channel_label):
    """读取源工作簿的「月度汇总」，转换成统一字段记录（不含说明列）。"""
    if '月度汇总' not in src_wb.sheetnames:
        return [], []
    ws = src_wb['月度汇总']
    rows = list(ws.iter_rows(values_only=True))
    if not rows:
        return [], []

    headers = [str(h).strip() if h is not None else '' for h in rows[0]
               if h is not None and str(h).strip() not in _SUMMARY_IGNORE_HEADERS]
    records = []
    for row in rows[1:]:
        if all(v is None or str(v).strip() == '' for v in row):
            continue
        record = {'渠道': channel_label}
        for idx, header in enumerate(rows[0]):
            header = str(header).strip() if header is not None else ''
            if header and header not in _SUMMARY_IGNORE_HEADERS:
                record[header] = row[idx] if idx < len(row) else None
        records.append(record)
    return headers, records


def merge_merchant_channel_excels(generated_files, output_dir=DETAIL_OUTPUT_DIR, log=print):
    """
    将本次导出中「同一商户」的农行订单明细与连连提款单明细合并为一个 Excel。

    :param generated_files: 本次两个渠道导出函数返回的文件路径列表
    :param output_dir: 原始拆分文件所在目录，合并文件存放于其下的「双渠道合并对账单」子目录
    :return: 合并生成的文件路径列表
    """
    groups = {}
    for file_path in generated_files or []:
        match = _DETAIL_FILE_PATTERN.match(os.path.basename(file_path))
        if not match:
            continue
        prefix, safe_name, merchant_id = match.groups()
        safe_name = safe_name.strip()
        if not safe_name:
            continue
        channel = 'abc' if prefix.startswith('农行') else 'llpay'
        groups.setdefault(safe_name, {'abc': None, 'llpay': None})[channel] = {
            'path': file_path,
            'merchant_id': merchant_id,
        }

    merged_dir = os.path.join(output_dir, MERGED_SUBDIR)
    os.makedirs(merged_dir, exist_ok=True)
    merged_files = []

    for safe_name, pair in groups.items():
        if not pair['abc'] or not pair['llpay']:
            log(f"  [-] 商户 {safe_name} 仅导出单渠道，跳过双渠道合并")
            continue

        out_file = os.path.join(merged_dir, f"双渠道明细对账-{safe_name}.xlsx")
        wb_abc = wb_ll = out_wb = None
        tmp_file = None
        try:
            wb_abc = load_workbook(pair['abc']['path'], data_only=False)
            wb_ll = load_workbook(pair['llpay']['path'], data_only=False)
            out_wb = Workbook()
            out_wb.remove(out_wb.active)

            # 1) 双渠道月度汇总：把两个渠道各自的「月度汇总」放进同一张表，并加渠道列
            abc_headers, abc_rows = _extract_summary_rows(wb_abc, '农行')
            ll_headers, ll_rows = _extract_summary_rows(wb_ll, '连连')
            all_headers = ['渠道']
            for header in abc_headers + ll_headers:
                if header and header not in all_headers:
                    all_headers.append(header)
            if abc_rows or ll_rows:
                summary_ws = out_wb.create_sheet("双渠道月度汇总")
                summary_ws.append(all_headers)
                for record in abc_rows + ll_rows:
                    summary_ws.append([record.get(h) for h in all_headers])
                for cell in summary_ws[1]:
                    cell.font = Font(bold=True)
                    cell.fill = PatternFill('solid', fgColor='DBEAFE')
                summary_ws.freeze_panes = 'A2'
                autofit_excel_writer(out_wb)

            # 2) 明细 Sheet：按渠道加前缀，避免两个渠道的同名 Sheet 冲突
            for channel, label, src_wb in (('abc', '农行', wb_abc), ('llpay', '连连', wb_ll)):
                for src_ws in src_wb.worksheets:
                    if src_ws.title == '月度汇总':
                        continue
                    dst_ws = out_wb.create_sheet(_safe_sheet_title(f"{label}-{src_ws.title}"))
                    _copy_worksheet(src_ws, dst_ws)

            if not out_wb.sheetnames:
                log(f"[WARN] 商户 {safe_name} 合并双渠道 Excel 无有效工作表，已跳过")
                continue

            tmp_file = f"{out_file}.part.xlsx"
            out_wb.save(tmp_file)
            os.replace(tmp_file, out_file)
            tmp_file = None
            merged_files.append(out_file)
            log(f"  [+] 商户 {safe_name} 双渠道对账表已合并: {os.path.basename(out_file)} "
                f"({len(out_wb.sheetnames)} 个工作表)")
        except Exception as ex:
            log(f"[WARN] 商户 {safe_name} 合并双渠道 Excel 失败: {ex}")
            if tmp_file and os.path.exists(tmp_file):
                try:
                    os.remove(tmp_file)
                except OSError:
                    pass
        finally:
            for wb in (wb_abc, wb_ll, out_wb):
                if wb is not None:
                    try:
                        wb.close()
                    except Exception:
                        pass

    if merged_files:
        log(f"[SUCCESS] 双渠道 Excel 自动合并完成！共生成 {len(merged_files)} 个合并文件，目录: {merged_dir}")
    return merged_files


def get_abc_merchants(db_config=DB_CONFIG):
    """获取所有有效农行商户列表"""
    conn = get_db_connection(db_config)
    try:
        sql = """
            SELECT DISTINCT sub_mer_id AS merchant_id, sub_mer_name AS merchant_name
            FROM qrzd_merchant_info 
            WHERE `status` = 0 AND is_passed = 1 AND sub_mer_id IS NOT NULL AND sub_mer_id != ''
            ORDER BY sub_mer_name ASC
        """
        with conn.cursor() as cur:
            cur.execute(sql)
            return cur.fetchall()
    except Exception as e:
        print(f"查询农行商户失败: {e}")
        return []
    finally:
        conn.close()


def get_llpay_merchants(db_config=DB_CONFIG):
    """获取所有有效连连商户列表"""
    conn = get_db_connection(db_config)
    try:
        sql = """
            SELECT DISTINCT merchant_no AS merchant_id, merchant_name
            FROM qrzd_with_draw_llpay
            WHERE `status` = 0 AND draw_status = 3 AND merchant_no IS NOT NULL AND merchant_no != ''
            ORDER BY merchant_name ASC
        """
        with conn.cursor() as cur:
            cur.execute(sql)
            return cur.fetchall()
    except Exception as e:
        print(f"查询连连商户失败: {e}")
        return []
    finally:
        conn.close()


# ==============================================================================
# 业务板块三：财务专属账单对账导出 (固定商户，农行+连连双渠道；个别商户仅连连)
# ==============================================================================

FINANCE_FIXED_MERCHANTS = [
    {
        'merchant_name': '杭州贝乐文化传播有限公司',
        'abc_id': '1039919240AEHCM',
        'llpay_id': 'weixiao_8',
    },
    {
        'merchant_name': '杭州经纬图书有限公司',
        'abc_id': '1039919240AEHCR',
        'llpay_id': 'weixiao_10',
    },
    {
        'merchant_name': '湖州微笑教育科技有限公司',
        'abc_id': '1039919240AHIY4',
        'llpay_id': 'weixiao_17',
    },
    {
        # 仅连连渠道，无农行商户号：abc_id 留空，导出时自动跳过农行步骤
        'merchant_name': '浙江博学好少年教育科技发展有限公司',
        'abc_id': None,
        'llpay_id': 'weixiao_55',
    },
]

def export_finance_fixed_merchants(start_date, end_date, db_config=DB_CONFIG, output_dir=DETAIL_OUTPUT_DIR,
                                   split_by_month=True, selected_merchant_name=None,
                                   log=print, progress_callback=None):
    """
    财务专属对账账单导出：固定商户，农行订单与连连提款双渠道全覆盖导出；
    未配置农行商户号的商户（如仅连连渠道）自动跳过农行步骤，只导出连连。
    若某渠道某商户在时间段内无数据，则自动创建带有商户信息说明的【空文件夹】与留痕文件，方便财务完整归档。
    """
    log(">> 开始导出【财务专属账单对账表 (双渠道)】...")
    os.makedirs(output_dir, exist_ok=True)
    conn = get_db_connection(db_config)
    try:
        # 确定需要处理的商户清单
        if selected_merchant_name and selected_merchant_name.strip() and "全部" not in selected_merchant_name:
            sel_clean = selected_merchant_name.strip()
            targets = [m for m in FINANCE_FIXED_MERCHANTS if m['merchant_name'] == sel_clean]
        else:
            targets = list(FINANCE_FIXED_MERCHANTS)

        log(f"待处理财务指定商户: {len(targets)} 家（{', '.join([m['merchant_name'] for m in targets])}）")

        sql_abc_trade = """
            SELECT 
                merchant_no AS `商户编号`,
                no AS `订单编号`,
                receipt AS `订单金额`,
                refund_fee AS `退款金额`,
                CAST((receipt - IFNULL(refund_fee, 0)) - ROUND((receipt - IFNULL(refund_fee, 0)) * 0.01, 2) AS DECIMAL(18,2)) AS `商户金额`,
                CAST(ROUND((receipt - IFNULL(refund_fee, 0)) * 0.01, 2) AS DECIMAL(18,2)) AS `平台服务费`,
                created_at AS `订单时间`
            FROM qrzd_trade
            WHERE `status` = 0
              AND trade_status IN (2, 3, 4, 5, 9, 14)
              AND merchant_no = %s
              AND created_at >= %s
              AND created_at < %s
            ORDER BY created_at ASC
        """

        sql_llpay_detail = """
            SELECT
                wd.merchant_no AS `连连商户号`,
                wd.no          AS `提款单号`,
                t.no           AS `订单编号`,
                t.receipt      AS `订单金额`,
                t.refund_fee   AS `退款金额`,
                CAST((t.receipt - IFNULL(t.refund_fee, 0)) - ROUND((t.receipt - IFNULL(t.refund_fee, 0)) * 0.01, 2) AS DECIMAL(18,2)) AS `商户金额`,
                CAST(ROUND((t.receipt - IFNULL(t.refund_fee, 0)) * 0.01, 2) AS DECIMAL(18,2)) AS `平台服务费`,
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

        # 退款单单独展示：全额退款(trade_status=7) + 部分退款(refund_fee>0)
        # 注意：主明细表过滤掉了 trade_status=7 的订单，这里不限状态，专门把退款订单列出来
        sql_llpay_refunds = """
            SELECT
                wd.no AS `提款单号`,
                t.no  AS `订单编号`,
                CASE WHEN t.trade_status = 7 THEN '全额退款' ELSE '部分退款' END AS `退款类型`,
                t.trade_status AS `订单状态`,
                t.receipt AS `订单金额`,
                IFNULL(t.refund_fee, 0) AS `退款金额`,
                CAST((t.receipt - IFNULL(t.refund_fee, 0)) - ROUND((t.receipt - IFNULL(t.refund_fee, 0)) * 0.01, 2) AS DECIMAL(18,2)) AS `退款后商户金额`,
                CASE WHEN t.trade_status IN (2, 3, 4, 5, 9, 14) THEN '是' ELSE '否' END AS `是否计入报表明细`,
                wd.created_at AS `提款单时间`,
                t.created_at  AS `订单时间`,
                t.updated_at  AS `订单更新时间`
            FROM qrzd_with_draw_llpay wd
            INNER JOIN qrzd_with_draw_llpay_trade wdt
                ON wdt.with_draw_id = wd.id AND wdt.`status` = 0
            INNER JOIN qrzd_trade t
                ON t.id = wdt.trade_id AND t.`status` = 0
            WHERE wd.`status` = 0
              AND wd.draw_status = 3
              AND wd.merchant_no = %s
              AND wd.created_at >= %s
              AND wd.created_at < %s
              AND (t.trade_status = 7 OR IFNULL(t.refund_fee, 0) > 0)
            ORDER BY wd.created_at ASC, t.created_at ASC
        """

        # 提款单抬头金额，用于逐笔与报表商户金额对账
        sql_llpay_draws = """
            SELECT no AS `提款单号`,
                   draw_money AS `提款单金额`,
                   reply_draw_money AS `实际打款金额`,
                   created_at AS `提款单时间`
            FROM qrzd_with_draw_llpay
            WHERE `status` = 0 AND draw_status = 3
              AND merchant_no = %s
              AND created_at >= %s
              AND created_at < %s
            ORDER BY created_at ASC
        """

        # 按实际存在的渠道计算步骤数（仅连连商户不占用农行步骤）
        total_steps = len(targets) + sum(1 for m in targets if m.get('abc_id'))
        step_cur = 0
        success_files = 0
        failed_files = 0
        empty_dirs = 0

        def _apply_exact_split(frame):
            splits = [split_amount_exact(r, rf) for r, rf in zip(frame['订单金额'], frame['退款金额'])]
            frame['商户金额'] = [float(m_amt) for m_amt, _fee in splits]
            frame['平台服务费'] = [float(fee) for _m_amt, fee in splits]
            return frame

        for m in targets:
            m_name = m['merchant_name']
            abc_id = m['abc_id']
            llpay_id = m['llpay_id']
            safe_name = safe_filename_segment(m_name)

            # ==========================
            # 1. 农行渠道导出（无农行商户号的商户直接跳过）
            # ==========================
            if abc_id:
                step_cur += 1
                if progress_callback:
                    progress_callback(step_cur, total_steps, f"正在处理 [农行] {m_name}")
                log(f"[{step_cur}/{total_steps}] 正在提取 [农行] 商户数据: {m_name} ({abc_id})...")

                with conn.cursor() as cur:
                    cur.execute(sql_abc_trade, (abc_id, *to_half_open_range(start_date, end_date)))
                    abc_trades = cur.fetchall()

                if not abc_trades:
                    # 农行无数据：按要求生成空文件夹
                    empty_folder_name = f"农行-财务对账单-{safe_name}-{abc_id}(无数据)"
                    empty_folder_path = os.path.join(output_dir, empty_folder_name)
                    os.makedirs(empty_folder_path, exist_ok=True)
                    empty_dirs += 1
                    # 放入一个说明文本
                    readme_path = os.path.join(empty_folder_path, "对账说明.txt")
                    with open(readme_path, "w", encoding="utf-8") as rf:
                        rf.write(f"商户名称: {m_name}\n渠道: 农行通道\n商户号: {abc_id}\n周期: {start_date} ~ {end_date}\n对账结果: 本期间内该商户在农行渠道暂无交易订单流水。\n")
                    log(f"  [-] [农行] {m_name} 暂无数据，已按要求创建空文件夹: {empty_folder_name}")
                else:
                    out_file = os.path.join(output_dir, f"农行-财务对账单-{safe_name}-{abc_id}.xlsx")
                    df = _apply_exact_split(pd.DataFrame(abc_trades))
                    ca = _channel_adapters()
                    if ca.write_detail_excel(out_file, df, '订单时间', log=log,
                                             split_by_month=split_by_month, sheet_title="订单明细",
                                             summary_total=True):
                        success_files += 1
                        log(f"  [+] [农行] {m_name} 导出完成: {os.path.basename(out_file)} (共 {len(df)} 笔流水)")
                    else:
                        failed_files += 1
                        log(f"  [!] [农行] 导出商户 {m_name} 失败")
            else:
                log(f"  [=] [农行] {m_name} 未配置农行商户号，跳过农行渠道（仅连连）")

            # ==========================
            # 2. 连连渠道导出
            # ==========================
            step_cur += 1
            if progress_callback:
                progress_callback(step_cur, total_steps, f"正在处理 [连连] {m_name}")
            log(f"[{step_cur}/{total_steps}] 正在提取 [连连] 商户数据: {m_name} ({llpay_id})...")

            with conn.cursor() as cur:
                cur.execute(sql_llpay_detail, (llpay_id, *to_half_open_range(start_date, end_date)))
                ll_trades = cur.fetchall()

            if not ll_trades:
                # 连连无数据：按要求生成空文件夹
                empty_folder_name = f"连连-财务对账单-{safe_name}-{llpay_id}(无数据)"
                empty_folder_path = os.path.join(output_dir, empty_folder_name)
                os.makedirs(empty_folder_path, exist_ok=True)
                empty_dirs += 1
                readme_path = os.path.join(empty_folder_path, "对账说明.txt")
                with open(readme_path, "w", encoding="utf-8") as rf:
                    rf.write(f"商户名称: {m_name}\n渠道: 连连支付通道\n商户号: {llpay_id}\n周期: {start_date} ~ {end_date}\n对账结果: 本期间内该商户在连连渠道暂无已成功提款对账明细。\n")
                log(f"  [-] [连连] {m_name} 暂无数据，已按要求创建空文件夹: {empty_folder_name}")
            else:
                out_file = os.path.join(output_dir, f"连连-财务对账单-{safe_name}-{llpay_id}.xlsx")
                df_ll = _apply_exact_split(pd.DataFrame(ll_trades))
                ca = _channel_adapters()

                def _llpay_extras(writer, _conn=conn, _df=df_ll, _id=llpay_id, _name=m_name):
                    """退款单单独展示 + 提款金额逐笔对账（作为明细/汇总之后的附表）。"""
                    try:
                        with _conn.cursor() as cur:
                            q_range = to_half_open_range(start_date, end_date)
                            cur.execute(sql_llpay_refunds, (_id, *q_range))
                            refund_rows = cur.fetchall()
                            cur.execute(sql_llpay_draws, (_id, *q_range))
                            draw_rows = cur.fetchall()

                        if refund_rows:
                            df_ref = pd.DataFrame(refund_rows)
                            if '退款后商户金额' in df_ref.columns:
                                df_ref['退款后商户金额'] = [float(split_amount_exact(r, rf)[0]) for r, rf in zip(df_ref['订单金额'], df_ref['退款金额'])]
                            ca._sanitize_df_cells(df_ref).to_excel(writer, sheet_name="退款明细", index=False)
                        else:
                            ca._sanitize_df_cells(pd.DataFrame([{'说明': '本期间内该商户提款单关联订单无退款记录'}])).to_excel(
                                writer, sheet_name="退款明细", index=False)

                        if draw_rows:
                            df_draw = pd.DataFrame(draw_rows)
                            merchant_by_bill = {k: ca._dec_sum(g['商户金额']) for k, g in _df.groupby('提款单号')}
                            full_refund_by_bill = {}
                            if refund_rows:
                                df_full = pd.DataFrame(refund_rows)
                                df_full = df_full[df_full['退款类型'] == '全额退款']
                                if not df_full.empty:
                                    full_refund_by_bill = {k: ca._dec_sum(g['订单金额']) for k, g in df_full.groupby('提款单号')}

                            recon_rows = []
                            def _q2(v):
                                return _to_dec(v).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
                            for _, r in df_draw.iterrows():
                                bill = r['提款单号']
                                draw_d = _q2(r['提款单金额'])
                                reply_d = _q2(r['实际打款金额'])
                                report_d = _q2(merchant_by_bill.get(bill, 0))
                                full_refund_d = _q2(full_refund_by_bill.get(bill, 0))
                                diff_d = (draw_d - report_d).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
                                # 提款单金额按 99% 折算后的净额，与当前报表净额的差额，
                                # 扣掉全额退款订单金额后，剩余即为提款后新增的退款（推算值）
                                after_refund_d = ((diff_d / Decimal('0.99')) - full_refund_d).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP) if draw_d else Decimal('0.00')
                                pay_diff_d = (draw_d - reply_d).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
                                recon_rows.append({
                                    '提款单号': bill,
                                    '提款单时间': r['提款单时间'],
                                    '提款单金额': float(draw_d),
                                    '实际打款金额': float(reply_d),
                                    '报表商户金额': float(report_d),
                                    '金额差额': float(diff_d),
                                    '全额退款订单金额(未计入报表)': float(full_refund_d),
                                    '提款后新增退款(推算)': float(after_refund_d),
                                    '打款差额(提款单-实际打款)': float(pay_diff_d),
                                })

                            num_cols = ['提款单金额', '实际打款金额', '报表商户金额', '金额差额',
                                        '全额退款订单金额(未计入报表)', '提款后新增退款(推算)',
                                        '打款差额(提款单-实际打款)']
                            total_row = {'提款单号': '总计', '提款单时间': ''}
                            total_row.update({
                                c: float(sum((_to_dec(x[c]) for x in recon_rows), Decimal('0.00')).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP))
                                for c in num_cols
                            })
                            ca._sanitize_df_cells(pd.DataFrame(recon_rows + [total_row])).to_excel(writer, sheet_name="提款金额对账", index=False)
                    except Exception as ex:
                        log(f"    [!] [连连] {_name} 生成退款明细/对账附表失败: {ex}")
                        raise

                if ca.write_detail_excel(out_file, df_ll, '提款单时间', log=log,
                                         split_by_month=split_by_month, sheet_title="提款明细",
                                         summary_total=True, extras=_llpay_extras):
                    success_files += 1
                    log(f"  [+] [连连] {m_name} 导出完成: {os.path.basename(out_file)} (共 {len(df_ll)} 笔流水)")
                else:
                    failed_files += 1
                    log(f"  [!] [连连] 导出商户 {m_name} 失败")

        if failed_files > 0:
            log(f"[WARN] 财务双渠道对账导出存在 {failed_files} 个失败文件（已生成 {success_files} 个，无数据归档 {empty_dirs} 个）")
            return False
        log(f"[SUCCESS] 财务双渠道对账导出完成！共生成 {success_files} 个对账表，创建 {empty_dirs} 个无数据归档文件夹。")
        return True
    finally:
        conn.close()



