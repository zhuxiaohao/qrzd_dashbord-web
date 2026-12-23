# -*- coding: utf-8 -*-
import sys
import time

import pymysql

from core_service import DB_CONFIG


def statements(path):
    raw = open(path, encoding="utf-8").read()
    lines = [ln for ln in raw.splitlines() if not ln.strip().startswith("--")]
    return [s.strip() for s in "\n".join(lines).split(";") if s.strip()]


def main(files):
    conn = pymysql.connect(**DB_CONFIG, connect_timeout=20)
    try:
        cur = conn.cursor()
        for f in files:
            stmts = statements(f)
            print(f"== {f}: {len(stmts)} statements")
            for i, st in enumerate(stmts):
                t0 = time.time()
                cur.execute(st)
                conn.commit()
                print(f"  [{i+1}/{len(stmts)}] {round(time.time()-t0,1)}s :: {' '.join(st.split())[:64]}")
    finally:
        conn.close()
    print("SQL DONE")


if __name__ == "__main__":
    main(sys.argv[1:])
