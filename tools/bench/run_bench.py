# -*- coding: utf-8 -*-
"""MySQL 侧 SQL 耗时基线。服务端往返计时，排除客户端连接开销。

用法：python tools/bench/run_bench.py [标签]
输出：每条 SQL 跑 3 次取中位数，末尾给出与上次记录的对比。
"""
import io
import json
import os
from getpass import getpass
import statistics
import sys
import time

import pymysql

DB = dict(host="127.0.0.1", port=3306, user="root",
          database="gaokao_db", charset="utf8mb4", autocommit=True)

# (名称, SQL, 说明)
CASES = [
    ("count_star", "SELECT COUNT(*) FROM fact_major_admission",
     "409 万行 COUNT(*)，走二级索引"),
    ("reco_range", "SELECT school_id, major_id, min_score, min_rank FROM fact_major_admission "
                   "WHERE province_id=24 AND dt_year=2025 AND subject_id=1 "
                   "AND min_rank BETWEEN 20000 AND 30000 ORDER BY min_rank LIMIT 30",
     "推荐主查询，idx_reco 范围扫描"),
    ("deep_page", "SELECT id, school_id FROM fact_major_admission "
                  "WHERE province_id=24 AND dt_year=2025 AND subject_id=1 ORDER BY id LIMIT 1000000, 20",
     "深度分页，LIMIT 1000000,20"),
    ("group_batch", "SELECT batch_id, COUNT(*) c FROM fact_major_admission "
                    "WHERE province_id=16 AND dt_year=2024 AND subject_id=1 GROUP BY batch_id ORDER BY c DESC",
     "按批次分组统计"),
    ("like_name", "SELECT id, school_name FROM dim_school WHERE school_name LIKE '%大学%' LIMIT 10",
     "校名中间模糊，无法走索引前缀"),
    ("detail_join", "SELECT f.school_id, f.major_id, f.min_score, m.major_name "
                    "FROM fact_major_admission f JOIN dim_major m ON m.id=f.major_id "
                    "WHERE f.province_id=24 AND f.dt_year=2025 AND f.subject_id=1 AND f.school_id=100 LIMIT 50",
     "院校详情：事实表回维表取专业名"),
    ("trend_school", "SELECT dt_year, MIN(min_score) FROM fact_major_admission "
                     "WHERE school_id=131 AND province_id=24 AND subject_id=1 GROUP BY dt_year",
     "单校历年趋势，idx_school_year"),
    ("order_by_score", "SELECT school_id, min_score, min_rank FROM fact_major_admission "
                       "WHERE province_id=24 AND dt_year=2025 AND subject_id=1 "
                       "ORDER BY min_score DESC LIMIT 20",
     "按分数排序取前 20"),
]

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "history.json")


def main():
    label = sys.argv[1] if len(sys.argv) > 1 else time.strftime("%m-%d %H:%M")
    conn = pymysql.connect(**DB, password=os.environ.get("GAOKAO_DB_PASSWORD") or getpass("MySQL 密码: "))
    cur = conn.cursor()

    # 预热：把主表索引页读进 buffer pool，避免把冷启动算进结果
    cur.execute("SELECT COUNT(*) FROM fact_major_admission")
    cur.fetchall()

    rows = []
    for name, sql, desc in CASES:
        samples = []
        for _ in range(3):
            t0 = time.perf_counter()
            cur.execute(sql)
            cur.fetchall()
            samples.append((time.perf_counter() - t0) * 1000)
        rows.append(dict(name=name, desc=desc, median=round(statistics.median(samples), 1),
                         samples=[round(x, 1) for x in samples]))
        print("%-16s %8.1f ms   %s" % (name, rows[-1]["median"], desc))

    meta = dict(label=label, buffer_pool_mb=cur.execute("SELECT 1") and 0, rows=rows)
    cur.execute("SELECT @@innodb_buffer_pool_size/1048576")
    meta["buffer_pool_mb"] = int(cur.fetchone()[0])

    history = []
    if os.path.exists(OUT):
        history = json.load(io.open(OUT, encoding="utf-8"))
    prev = history[-1] if history else None
    history.append(meta)
    io.open(OUT, "w", encoding="utf-8").write(json.dumps(history, ensure_ascii=False, indent=2))

    if prev:
        print("\n对比 %s（buffer pool %d MB）：" % (prev["label"], prev["buffer_pool_mb"]))
        pm = {r["name"]: r["median"] for r in prev["rows"]}
        for r in rows:
            old = pm.get(r["name"])
            if old:
                print("  %-16s %7.1f → %7.1f ms  %+.0f%%" % (r["name"], old, r["median"],
                                                              (r["median"] - old) / old * 100))
    conn.close()


if __name__ == "__main__":
    main()
