# -*- coding: utf-8 -*-
"""
APScheduler 定时任务（P7：web 进程与调度进程剥离）

  - 每日 02:00    sql/04 + 11 + 15 → 昨日增量 + 17 预聚合 + RFM 快照 + 数据质量校验 dq.run_checks()
  - 每 30 分钟    sql/05 + 12 + 18 → 当日补刷（宽表/支付/学校/当月 MAU）
  - 每 30 分钟    sql/23 + 20 + 22 → 近 7 天回溯重刷（修复 02:00 快照后退款/状态变更造成的宽表滞后）
  - 每周一 08:00  生成经营周报（backend/reports/经营周报_YYYYMMDD.xlsx）
  - 每月 1 日 08:00 生成经营月报（backend/reports/经营月报_YYYYMM.xlsx）

运行模式：
  - 独立 Worker 进程：`python scheduler.py`（docker-compose 的 qrzd-worker 服务）。
    使用 BlockingScheduler 前台常驻；任务状态写入 qrzd_stats_job_state 表，web 端可读。
  - Web 进程：`server.py __main__` 仅在 `QRZD_RUN_SCHEDULER` 未显式为 0 时启动后台调度
    （默认 1，兼容本地单进程开发；docker-compose 中 web 服务设置 QRZD_RUN_SCHEDULER=0，
    由 worker 容器独占调度，避免双实例重复刷新）。
  - 手动触发：`python scheduler.py --once daily|today|repair|weekly|monthly|preg`

每次执行完清空 stats_service 进程缓存（worker 与 web 为不同进程时，web 靠短 TTL 自然过期）。
"""
import argparse
import os
import signal
import threading
import time
import traceback
from datetime import datetime

from apscheduler.schedulers.background import BackgroundScheduler

import core_service
import stats_service

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SQL_DIR = os.path.join(BASE_DIR, "sql")

JOB_STATE_TABLE = "qrzd_stats_job_state"

_scheduler = None
_lock = threading.Lock()
_refresh_lock = threading.Lock()
_report_lock = threading.Lock()
_status = {
    "started": False,
    "started_at": None,
    "last_daily": None,
    "last_today": None,
    "last_repair": None,
    "last_report": None,
}


def enabled_in_process():
    """web 进程是否应启动内嵌调度（QRZD_RUN_SCHEDULER=0 时交给独立 worker）。"""
    return os.environ.get("QRZD_RUN_SCHEDULER", "1").strip().lower() not in ("0", "false", "no", "off")


def _load_sql_statements(filename):
    path = os.path.join(SQL_DIR, filename)
    with open(path, encoding="utf-8") as f:
        raw = f.read()
    lines = [ln for ln in raw.splitlines() if not ln.strip().startswith("--")]
    text = "\n".join(lines)
    return [s.strip() for s in text.split(";") if s.strip()]


def _run_sql_file(filename):
    conn = core_service.get_db_connection(core_service.DB_CONFIG)
    try:
        stmts = _load_sql_statements(filename)
        cur = conn.cursor()
        for st in stmts:
            cur.execute(st)
        conn.commit()
        return len(stmts)
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass
        raise
    finally:
        conn.close()


def _persist_state(name, payload):
    """任务状态落库（P7：web 与 worker 分进程后仍可看到最近执行结果）。失败不影响主流程。"""
    try:
        conn = core_service.get_db_connection(core_service.DB_CONFIG)
        try:
            cur = conn.cursor()
            cur.execute(
                f"INSERT INTO {JOB_STATE_TABLE} "
                "(job_name, ok, run_time, duration, statements, detail, error, updated_at) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,NOW()) "
                "ON DUPLICATE KEY UPDATE ok=VALUES(ok), run_time=VALUES(run_time), "
                "duration=VALUES(duration), statements=VALUES(statements), "
                "detail=VALUES(detail), error=VALUES(error), updated_at=VALUES(updated_at)",
                (
                    name,
                    1 if payload.get("ok") else 0,
                    payload.get("time", ""),
                    int(payload.get("duration") or 0),
                    int(payload.get("statements") or 0),
                    str(payload.get("detail") or "")[:500],
                    str(payload.get("error") or "")[:500],
                ),
            )
            conn.commit()
        finally:
            conn.close()
    except Exception:
        traceback.print_exc()


def _record(name, group="refresh"):
    def wrapper(fn):
        def inner():
            t0 = time.time()
            # DATA-08：拆分刷新锁与报表锁，避免周报/月报阻塞 30 分钟补刷
            proc_lock = _report_lock if group == "report" else _refresh_lock
            if not proc_lock.acquire(blocking=False):
                print(f"[INFO] scheduler: 跳过 {name}（同组任务正在运行）", flush=True)
                return
            lock_conn = None
            got_db_lock = False
            try:
                if name in ("last_daily", "last_today", "last_repair"):
                    for attempt in range(2):
                        try:
                            lock_conn = core_service.get_db_connection(core_service.DB_CONFIG, pooled=False)
                            with lock_conn.cursor() as cur:
                                cur.execute("SELECT GET_LOCK('qrzd_stats_refresh', 0) AS lk")
                                row = cur.fetchone()
                                got_db_lock = bool(row and row.get("lk") == 1)
                            break
                        except Exception as lerr:
                            if lock_conn is not None:
                                try:
                                    lock_conn.close()
                                except Exception:
                                    pass
                                lock_conn = None
                            if attempt == 0:
                                time.sleep(0.5)
                            else:
                                print(f"[ERROR] scheduler: GET_LOCK 异常，fail-closed 跳过 {name}: {lerr}", flush=True)
                                _status[name] = {
                                    "ok": False,
                                    "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                                    "duration": round(time.time() - t0, 1),
                                    "error": f"GET_LOCK 失败: {lerr}",
                                }
                                return
                    if not got_db_lock:
                        print(f"[INFO] scheduler: 跳过 {name}（其他实例持有 qrzd_stats_refresh 锁）", flush=True)
                        return
                n = fn()
                _status[name] = {
                    "ok": True,
                    "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                    "duration": round(time.time() - t0, 1),
                    "statements": n if isinstance(n, int) else None,
                    "detail": None if isinstance(n, int) else n,
                }
            except Exception as ex:
                _status[name] = {
                    "ok": False,
                    "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                    "duration": round(time.time() - t0, 1),
                    "error": str(ex),
                }
                traceback.print_exc()
            finally:
                if lock_conn is not None:
                    try:
                        if got_db_lock:
                            with lock_conn.cursor() as cur:
                                cur.execute("SELECT RELEASE_LOCK('qrzd_stats_refresh')")
                    except Exception:
                        pass
                    try:
                        lock_conn.close()
                    except Exception:
                        pass
                proc_lock.release()
                if name in _status and _status[name] is not None:
                    _persist_state(name, _status[name])
                stats_service.clear_cache()
        return inner
    return wrapper


@_record("last_daily")
def run_daily_refresh():
    """04 宽表 + 11 新增表 + 15 续订时效 + 17 预聚合(MAU/周留存) + 20 自研杂志日宽表 + RFM 快照；完成后跑数据质量校验"""
    n = (
        _run_sql_file("04_refresh_daily.sql")
        + _run_sql_file("11_refresh_new_daily.sql")
        + _run_sql_file("15_refresh_timing_daily.sql")
    )
    # 预聚合表（P2/P3）：MAU 上月+当月、周留存最近 3 周（表未建时跳过，不阻塞主流程）
    try:
        n += _run_sql_file("17_refresh_preg_daily.sql")
    except Exception:
        traceback.print_exc()
    # 自研杂志日宽表（订单明细口径）：重算近 3 天
    try:
        n += _run_sql_file("20_refresh_own_magazine_daily.sql")
    except Exception:
        traceback.print_exc()
    # 商品销量日宽表（订单明细口径）：重算近 3 天
    try:
        n += _run_sql_file("22_refresh_item_sales_daily.sql")
    except Exception:
        traceback.print_exc()
    # 学期跨期留存预聚合（毫秒级读路径，兼容 RDS GTID）
    try:
        stats_service.write_semester_retention_snapshot(8)
    except Exception:
        traceback.print_exc()
    # 常用周期（30/90/365 天）用户指标快照（确保用户分析页秒开）
    try:
        stats_service.write_user_period_snapshots()
    except Exception:
        traceback.print_exc()
    # RFM 每日快照（P4）：365 天窗口（表未建时跳过）
    try:
        stats_service.write_rfm_snapshot()
    except Exception:
        traceback.print_exc()
    try:
        import dq
        dq.run_checks()
    except Exception:
        traceback.print_exc()
    return n


@_record("last_today")
def run_today_refresh():
    """05 原有宽表 + 12 新增表（支付漏斗当日 / 学校日宽表当日）+ 18 当月 MAU 补刷"""
    n = _run_sql_file("05_refresh_today.sql") + _run_sql_file("12_refresh_new_today.sql")
    try:
        n += _run_sql_file("18_refresh_preg_today.sql")
    except Exception:
        traceback.print_exc()
    return n


@_record("last_repair")
def run_recent_repair():
    """近 7 天回溯重刷：修复 02:00 快照后完成的退款/状态变更（宽表少算/漏算），
    23 覆盖日宽表/学校/商户/套餐/区域/小时/首单，20/22 覆盖自研杂志与商品销量。"""
    n = _run_sql_file("23_refresh_recent_daily.sql")
    try:
        n += _run_sql_file("20_refresh_own_magazine_daily.sql")
    except Exception:
        traceback.print_exc()
    try:
        n += _run_sql_file("22_refresh_item_sales_daily.sql")
    except Exception:
        traceback.print_exc()
    return n


@_record("last_weekly_report", group="report")
def run_weekly_report():
    import report_service
    return report_service.generate("weekly")


@_record("last_monthly_report", group="report")
def run_monthly_report():
    import report_service
    return report_service.generate("monthly")


JOB_DEFS = (
    ("daily_refresh", run_daily_refresh, {"hour": 2, "minute": 0}),
    ("today_refresh", run_today_refresh, {"minute": "5,35"}),
    ("recent_repair", run_recent_repair, {"minute": "10,40"}),
    ("weekly_report", run_weekly_report, {"day_of_week": "mon", "hour": 8, "minute": 0}),
    ("monthly_report", run_monthly_report, {"day": "1", "hour": 8, "minute": 0}),
)


def _add_jobs(sched):
    for job_id, fn, kw in JOB_DEFS:
        sched.add_job(
            fn, "cron", id=job_id, max_instances=1, coalesce=True, replace_existing=True, **kw
        )


def start():
    """在 web 进程内启动后台调度（QRZD_RUN_SCHEDULER=0 时不启动，返回 None）。"""
    global _scheduler
    if not enabled_in_process():
        print("[INFO] scheduler: QRZD_RUN_SCHEDULER=0，web 进程不启动调度（由独立 worker 负责）")
        return None
    with _lock:
        if _scheduler is not None:
            return _scheduler
        sched = BackgroundScheduler()
        _add_jobs(sched)
        sched.start()
        _scheduler = sched
        _status["started"] = True
        _status["started_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    return _scheduler


def _start_heartbeat(path="/tmp/qrzd-worker.heartbeat", interval=30):
    """写心跳文件供容器健康检查（worker 无 HTTP 端口）。异常不影响调度。"""
    def _loop():
        while True:
            try:
                with open(path, "w", encoding="utf-8") as fh:
                    fh.write(datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
            except Exception:
                pass
            time.sleep(interval)

    t = threading.Thread(target=_loop, name="worker-heartbeat", daemon=True)
    t.start()
    return t


def run_worker():
    """独立 Worker 进程入口（前台常驻，由 docker-compose 的 qrzd-worker 服务运行）。"""
    from apscheduler.schedulers.blocking import BlockingScheduler

    _start_heartbeat()
    sched = BlockingScheduler()
    _add_jobs(sched)
    _status["started"] = True
    _status["started_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    _status["mode"] = "worker"
    print(f"[scheduler] Worker 启动 pid={os.getpid()} 时区={sched.timezone}；"
          "每日 02:00 昨日增量 / 每 30 分钟当日补刷 + 近 7 天回溯修复 / 周一 08:00 周报 / 每月 1 日 08:00 月报")
    def _handle_sig(signum, _frame):
        print(f"[scheduler] 收到信号 {signum}，准备优雅退出...", flush=True)
        try:
            sched.shutdown(wait=True)
        except Exception:
            pass

    for sig in (signal.SIGTERM, signal.SIGINT):
        try:
            signal.signal(sig, _handle_sig)
        except Exception:
            pass

    try:
        sched.start()
    except (KeyboardInterrupt, SystemExit):
        print("[scheduler] Worker 退出")


def _load_persisted_state():
    """读 qrzd_stats_job_state（web 进程未内嵌调度时，用于展示 worker 的最近执行状态）。"""
    try:
        conn = core_service.get_db_connection(core_service.DB_CONFIG)
        try:
            cur = conn.cursor()
            cur.execute(
                f"SELECT job_name, ok, run_time, duration, statements, detail, error, updated_at "
                f"FROM {JOB_STATE_TABLE}"
            )
            rows = cur.fetchall()
        finally:
            conn.close()
    except Exception:
        return {}
    out = {}
    for r in rows:
        item = {
            "ok": bool(r["ok"]),
            "time": str(r["run_time"] or ""),
            "duration": r["duration"],
            "statements": r["statements"],
        }
        if r["detail"]:
            item["detail"] = r["detail"]
        if r["error"]:
            item["error"] = r["error"]
        item["persisted_at"] = str(r["updated_at"] or "")
        out[r["job_name"]] = item
    return out


def status():
    """调度状态：优先进程内，缺失时回退数据库持久化状态（worker 与 web 分离时）。"""
    jobs = []
    if _scheduler is not None:
        for j in _scheduler.get_jobs():
            nrt = getattr(j, "next_run_time", None)
            jobs.append({
                "id": j.id,
                "next_run_time": nrt.strftime("%Y-%m-%d %H:%M:%S") if nrt else None,
            })
    persisted = {} if _status["started"] else _load_persisted_state()
    return {
        "started": _status["started"],
        "started_at": _status["started_at"],
        "mode": _status.get("mode") or ("embedded" if _status["started"] else "web(no-scheduler)"),
        "jobs": jobs,
        "last_daily": _status["last_daily"] or persisted.get("last_daily"),
        "last_today": _status["last_today"] or persisted.get("last_today"),
        "last_repair": _status["last_repair"] or persisted.get("last_repair"),
        "last_report": _status.get("last_report") or persisted.get("last_report"),
    }


def main():
    ap = argparse.ArgumentParser(description="QRZD 定时任务 Worker / 手动触发")
    ap.add_argument("--once", choices=["daily", "today", "repair", "weekly", "monthly", "preg", "rfm"],
                    help="立即执行一次指定任务后退出")
    args = ap.parse_args()
    if args.once:
        fn = {
            "daily": run_daily_refresh,
            "today": run_today_refresh,
            "repair": run_recent_repair,
            "weekly": run_weekly_report,
            "monthly": run_monthly_report,
            "preg": lambda: _run_sql_file("17_refresh_preg_daily.sql"),
            "rfm": lambda: stats_service.write_rfm_snapshot(),
        }[args.once]
        fn()
        print(f"[done] {args.once}: {_status.get('last_daily') or _status.get('last_today') or _status.get('last_repair') or _status.get('last_report')}")
        return
    run_worker()


if __name__ == "__main__":
    main()
