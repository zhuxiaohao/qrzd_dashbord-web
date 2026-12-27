# -*- coding: utf-8 -*-
import argparse
import sys
import time

import pymysql

from core_service import DB_CONFIG, get_db_connection


def statements(path):
    raw = open(path, encoding="utf-8").read()
    lines = [ln for ln in raw.splitlines() if not ln.strip().startswith("--")]
    return [s.strip() for s in "\n".join(lines).split(";") if s.strip()]


def main(argv=None):
    ap = argparse.ArgumentParser(description="执行 SQL 宽表刷新脚本（单文件原子事务）")
    ap.add_argument("--autocommit", action="store_true", help="仅用于含 DDL 的建表脚本")
    ap.add_argument("files", nargs="+", help="SQL 文件路径")
    args = ap.parse_args(argv)

    conn = get_db_connection(DB_CONFIG, pooled=False)
    try:
        conn.autocommit(args.autocommit)
        cur = conn.cursor()
        for f in args.files:
            stmts = statements(f)
            print(f"== {f}: {len(stmts)} statements (autocommit={args.autocommit})")
            t_file = time.time()
            try:
                for i, st in enumerate(stmts):
                    t0 = time.time()
                    cur.execute(st)
                    print(f"  [{i+1}/{len(stmts)}] {round(time.time()-t0,1)}s :: {' '.join(st.split())[:64]}")
                if not args.autocommit:
                    conn.commit()
                print(f"  [OK] {f} committed in {round(time.time()-t_file,1)}s")
            except Exception as ex:
                if not args.autocommit:
                    try:
                        conn.rollback()
                    except Exception:
                        pass
                print(f"  [ERROR] {f} rolled back: {ex}", file=sys.stderr)
                sys.exit(1)
    finally:
        conn.close()
    print("SQL DONE")


if __name__ == "__main__":
    main()
