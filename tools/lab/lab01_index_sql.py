# -*- coding: utf-8 -*-
"""索引失效 8 用例 + SQL 优化前后对比。
用法：python tools/lab/lab01_index_sql.py
输出：tools/lab/out/lab01.json，并把可读结果打印到终端。
所有 SQL 都在本机 gaokao_db 上真实执行，耗时取多次中位数。
"""
import json
import os
from getpass import getpass
import statistics
import sys
import time

import pymysql

sys.stdout.reconfigure(encoding="utf-8")

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "out")
os.makedirs(OUT, exist_ok=True)

DB = dict(host="127.0.0.1", port=3306, user="root",
          database="gaokao_db", charset="utf8mb4", autocommit=True)


def connect():
    return pymysql.connect(**DB, password=os.environ.get("GAOKAO_DB_PASSWORD") or getpass("MySQL 密码: "))


def explain(cur, sql):
    cur.execute("EXPLAIN FORMAT=TRADITIONAL " + sql)
    cols = [d[0].lower() for d in cur.description]
    rows = cur.fetchall()
    out = []
    for r in rows:
        d = {}
        for c, v in zip(cols, r):
            if v is None:
                d[c] = None
            else:
                d[c] = str(v)
        out.append(d)
    return out


def brief_explain(rows):
    """挑出讲解需要的列：分区、type、key、key_len、rows、Extra。"""
    return [{
        "table": r.get("table"),
        "partitions": r.get("partitions"),
        "type": r.get("type"),
        "key": r.get("key"),
        "key_len": r.get("key_len"),
        "ref": r.get("ref"),
        "rows": r.get("rows"),
        "filtered": r.get("filtered"),
        "extra": r.get("extra"),
    } for r in rows]


def timed(cur, sql, repeat=3):
    cur.execute(sql)
    cur.fetchall()
    ts = []
    for _ in range(repeat):
        t0 = time.perf_counter()
        cur.execute(sql)
        cur.fetchall()
        ts.append((time.perf_counter() - t0) * 1000)
    return round(statistics.median(ts), 1), round(min(ts), 1), round(max(ts), 1)


# ---------------------------------------------------------------
# A. 索引失效 8 个用例：失效写法 vs 改写
# ---------------------------------------------------------------
A_CASES = [
    {
        "no": 1, "name": "左模糊 LIKE '%xx'",
        "bad": "SELECT id, school_name FROM dim_school WHERE school_name LIKE '%大学'",
        "good": "SELECT id, school_name FROM dim_school WHERE MATCH(school_name) AGAINST('大学' IN NATURAL LANGUAGE MODE)",
        "why": "前导通配符位置不确定，B+ 树按前缀有序无法定位起点，只能把 uk_school_name 全索引扫一遍（type=index）。改写走 ngram 全文索引 idx_school_ft（type=fulltext）。",
    },
    {
        "no": 2, "name": "索引列被函数包裹",
        "bad": "SELECT COUNT(*) FROM dim_major WHERE LOWER(std_name) = '计算机科学与技术'",
        "good": "SELECT COUNT(*) FROM dim_major WHERE std_name = '计算机科学与技术'",
        "why": "函数作用在列上，优化器只能按 idx_major_std 逐行取值再算 LOWER，走 index 扫描加 Filter。改成对常量做处理、列保持原样，回到 ref 等值查找。",
    },
    {
        "no": 3, "name": "索引列参与表达式计算",
        "bad": "SELECT COUNT(*) FROM fact_major_admission WHERE province_id = 24 AND dt_year = 2025 AND subject_id = 1 AND min_rank + 0 < 20000",
        "good": "SELECT COUNT(*) FROM fact_major_admission WHERE province_id = 24 AND dt_year = 2025 AND subject_id = 1 AND min_rank < 20000",
        "why": "min_rank 加了 +0 后无法作为 idx_reco 第 4 列的边界，前三列等值只能走到 ref（key_len=10），4.3 万行全部作为回表后过滤；去掉运算后 key_len=15 走 range，扫描行数降到 3,447。",
    },
    {
        "no": 4, "name": "隐式类型转换",
        "bad": "SELECT COUNT(*) FROM dim_batch WHERE batch_code = 3",
        "good": "SELECT COUNT(*) FROM dim_batch WHERE batch_code = 'B003'",
        "why": "batch_code 是 varchar，给数字字面量时 MySQL 把列转成 double 再比较，uk_batch_code 无法做 const 定位，退化成全索引扫描；而且 'B001' 之类转成 0，结果集本身就不对。加引号后 type=const。",
    },
    {
        "no": 5, "name": "联合索引最左前缀断裂",
        "bad": "SELECT COUNT(*) FROM fact_major_admission WHERE dt_year = 2025 AND subject_id = 1",
        "good": "SELECT COUNT(*) FROM fact_major_admission WHERE province_id = 24 AND dt_year = 2025 AND subject_id = 1",
        "why": "idx_reco 顺序是 (province_id, dt_year, subject_id, min_rank)，跳过 province_id 后只能用 index skip scan 沿 dt_year 跳跃，代价 18.7 万行；补上 province_id 后前三列等值，探针直接落到省内该年该科类。",
    },
    {
        "no": 6, "name": "OR 一侧列没有索引",
        "bad": "SELECT COUNT(*) FROM dim_school WHERE province_id = 9 OR city = '贵阳'",
        "good": "SELECT COUNT(*) FROM dim_school WHERE province_id = 9 OR city = '贵阳'",
        "why": "city 原先没有索引，OR 要求两侧都能独立定位，只能全表扫描。给 dim_school 补 idx_city 后优化器改走 index_merge，分别用 idx_school_province 与 idx_city 取并集。这条的改写不在 SQL，在索引。",
        "need_city_index": True,
    },
    {
        "no": 7, "name": "!= / <> 否定条件",
        "bad": "SELECT COUNT(*) FROM fact_major_admission WHERE province_id <> 24",
        "good": "SELECT COUNT(*) FROM fact_major_admission WHERE province_id <> 24 AND dt_year = 2025 AND subject_id = 1",
        "why": "<> 依然能出 range，但范围横跨 30 个省、9 个分区，估算扫描 296.6 万行（全表 373 万），跟全扫没有区别；叠加上年份和科类后借助分区裁剪只落 p2025，估算 25.6 万行。否定条件不是语法错，是范围太大，要么换等值条件，要么补齐别的过滤列。",
    },
    {
        "no": 8, "name": "IS NULL 过滤",
        "bad": "SELECT COUNT(*) FROM fact_major_admission WHERE min_rank IS NULL",
        "good": "SELECT COUNT(*) FROM fact_major_admission WHERE province_id = 24 AND dt_year = 2025 AND subject_id = 1 AND min_rank IS NULL",
        "why": "min_rank 是 idx_reco 第 4 列，单独 IS NULL 只能走 index skip scan（估算 36.9 万行）；带上前三列等值后变 ref 定位。另外 min_rank 有 54.9% 为 NULL，这个查询本身过滤性很差，统计空值分布更适合走汇总表。",
    },
]

# ---------------------------------------------------------------
# B. 8 个 SQL 优化对比
# ---------------------------------------------------------------
B_CASES = [
    {
        "no": 1, "name": "深分页 LIMIT 40000, 20",
        "bad": "SELECT * FROM fact_major_admission WHERE province_id = 24 AND dt_year = 2025 AND subject_id = 1 ORDER BY min_rank LIMIT 40000, 20",
        "good": "SELECT f.* FROM fact_major_admission f JOIN (SELECT id FROM fact_major_admission WHERE province_id = 24 AND dt_year = 2025 AND subject_id = 1 ORDER BY min_rank LIMIT 40000, 20) t ON f.id = t.id ORDER BY f.min_rank",
        "why": "SELECT * 让前 4 万行都要回表取整行再丢掉；延迟关联先只在覆盖索引里拿到第 40001–40020 条的 id，再回表 20 次。",
    },
    {
        "no": 2, "name": "COUNT(*) / COUNT(1) / COUNT(列)",
        "bad": "SELECT COUNT(admit_count) FROM fact_major_admission",
        "good": "SELECT COUNT(*) FROM fact_major_admission",
        "why": "COUNT(列) 要判断值是否为 NULL，优化器只能选能用覆盖的索引逐行读 admit_count（且该列有 NULL）；COUNT(*) 只需最窄的二级索引计数，不取值。COUNT(1) 与 COUNT(*) 同价。",
    },
    {
        "no": 3, "name": "小表驱动大表与 JOIN 顺序",
        "bad": "SELECT s.school_name, COUNT(*) cnt FROM fact_major_admission f JOIN dim_school s ON s.id = f.school_id WHERE f.province_id = 24 AND f.dt_year = 2025 AND f.subject_id = 1 AND s.province_id = 9 GROUP BY s.school_name ORDER BY cnt DESC LIMIT 10",
        "good": "SELECT s.school_name, COUNT(*) cnt FROM dim_school s STRAIGHT_JOIN fact_major_admission f ON f.school_id = s.id AND f.province_id = 24 AND f.dt_year = 2025 AND f.subject_id = 1 WHERE s.province_id = 9 GROUP BY s.school_name ORDER BY cnt DESC LIMIT 10",
        "why": "先按 s.province_id=9 把院校缩到几十所，再拿每所院校 id 去探 idx_school(school_id) 或 idx_school_year；反过来让事实表先扫 4.3 万行再回表查院校，行数多了两个数量级。",
    },
    {
        "no": 4, "name": "IN 子查询改 EXISTS / 半连接",
        "bad": "SELECT COUNT(*) FROM dim_school s WHERE s.id IN (SELECT f.school_id FROM fact_major_admission f WHERE f.province_id = 24 AND f.dt_year = 2025 AND f.subject_id = 1 AND f.major_id IN (SELECT id FROM dim_major WHERE std_name = '计算机科学与技术'))",
        "good": "SELECT COUNT(*) FROM dim_school s WHERE EXISTS (SELECT 1 FROM fact_major_admission f WHERE f.school_id = s.id AND f.province_id = 24 AND f.dt_year = 2025 AND f.subject_id = 1 AND f.major_id IN (SELECT id FROM dim_major WHERE std_name = '计算机科学与技术'))",
        "why": "MySQL 8 会把 IN 子查询物化成临时表再做半连接，EXISTS 可走 FirstMatch 或按 school_id 直接探索引；看 EXPLAIN 的 Extra 与 rows 变化，数据量大时差在是否要把整张中间表落盘。",
    },
    {
        "no": 5, "name": "相关子查询改派生表 JOIN",
        "bad": "SELECT s.id, s.school_name, (SELECT MIN(f.min_rank) FROM fact_major_admission f WHERE f.school_id = s.id AND f.province_id = 24 AND f.subject_id = 1) rk FROM dim_school s WHERE s.province_id = 9 ORDER BY rk LIMIT 20",
        "good": "SELECT s.id, s.school_name, t.rk FROM dim_school s LEFT JOIN (SELECT school_id, MIN(min_rank) rk FROM fact_major_admission WHERE province_id = 24 AND subject_id = 1 GROUP BY school_id) t ON t.school_id = s.id WHERE s.province_id = 9 ORDER BY t.rk LIMIT 20",
        "why": "SELECT 列表里的相关子查询对每所院校执行一次；派生表先把全省 9 年数据按 school_id 聚合一次再等值 JOIN，循环次数从院校数降到 1。",
    },
    {
        "no": 6, "name": "消除 Using filesort",
        "bad": "SELECT school_id, major_id, min_score FROM fact_major_admission WHERE province_id = 24 AND dt_year = 2025 AND subject_id = 1 ORDER BY min_score DESC LIMIT 20",
        "good": "SELECT school_id, major_id, min_score FROM fact_major_admission WHERE province_id = 24 AND dt_year = 2025 AND subject_id = 1 ORDER BY min_rank LIMIT 20",
        "why": "idx_reco 前三列等值后第 4 列是 min_rank，天然有序；按 min_score 排不在索引顺序里，43,360 行要进 sort buffer 做 filesort。按位次排（业务上等价：位次越小分越高）则 Extra 里 filesort 消失。",
    },
    {
        "no": 7, "name": "消除 Using temporary（预聚合表）",
        "bad": "SELECT school_id, major_id, SUM(admit_count) cnt, MIN(min_rank) rk FROM fact_major_admission WHERE province_id = 24 GROUP BY school_id, major_id",
        "good": "SELECT school_id, major_id, admit_count cnt, min_rank rk FROM stat_school_major WHERE province_id = 24 AND dt_year = 2025",
        "why": "按 (school_id, major_id) 分组不在任何一个索引的有序前缀里，需要建临时表边聚合边输出；汇总表 stat_school_major 已经把四年数据按 (校, 专业, 省, 年) 预聚合，查询直接是索引扫描。统计口径不完全等价，演示的是\"把聚合前移到写入时\"的思路。",
    },
    {
        "no": 8, "name": "慢查询日志定位",
        "kind": "slowlog",
        "bad": None, "good": None,
        "why": "把 long_query_time 调到 1 秒，跑完上面这些 SQL 后看 slow log 的 Query_time / Rows_examined；再用 mysqldumpslow 按耗时排序，挑最慢的继续优化。",
    },
]


def main():
    cur = connect().cursor()
    result = {"generatedAt": time.strftime("%Y-%m-%d %H:%M:%S"), "a": [], "b": [], "slowlog": {}}

    # 为第 6 个用例准备 idx_city：先删掉再测失效，再建回来
    cur.execute("SELECT COUNT(*) FROM information_schema.statistics WHERE table_schema='gaokao_db' AND table_name='dim_school' AND index_name='idx_city'")
    had_city = cur.fetchone()[0] > 0
    if had_city:
        cur.execute("DROP INDEX idx_city ON dim_school")

    for c in A_CASES:
        bad_exp = brief_explain(explain(cur, c["bad"]))
        bad_ms, bad_min, bad_max = timed(cur, c["bad"], repeat=3)
        if c.get("need_city_index"):
            cur.execute("CREATE INDEX idx_city ON dim_school (city)")
        good_exp = brief_explain(explain(cur, c["good"]))
        good_ms, good_min, good_max = timed(cur, c["good"], repeat=3)
        cur.execute(c["bad"])
        bad_value_rows = cur.rowcount
        rec = dict(c)
        rec.pop("need_city_index", None)
        rec.update({
            "badExplain": bad_exp, "goodExplain": good_exp,
            "badMs": bad_ms, "badMin": bad_min, "badMax": bad_max,
            "goodMs": good_ms, "goodMin": good_min, "goodMax": good_max,
        })
        result["a"].append(rec)
        print("[A%d] %s" % (c["no"], c["name"]))
        print("    失效: type=%s key=%s rows=%s  %.1fms" % (bad_exp[0]["type"], bad_exp[0]["key"], bad_exp[0]["rows"], bad_ms))
        print("    改写: type=%s key=%s rows=%s  %.1fms" % (good_exp[0]["type"], good_exp[0]["key"], good_exp[0]["rows"], good_ms))

    # 确认 idx_city 最终存在
    cur.execute("SELECT COUNT(*) FROM information_schema.statistics WHERE table_schema='gaokao_db' AND table_name='dim_school' AND index_name='idx_city'")
    if cur.fetchone()[0] == 0:
        cur.execute("CREATE INDEX idx_city ON dim_school (city)")

    for c in B_CASES:
        rec = dict(c)
        if c.get("kind") != "slowlog":
            rec["badExplain"] = brief_explain(explain(cur, c["bad"]))
            rec["goodExplain"] = brief_explain(explain(cur, c["good"]))
            rec["badMs"], rec["badMin"], rec["badMax"] = timed(cur, c["bad"], repeat=3)
            rec["goodMs"], rec["goodMin"], rec["goodMax"] = timed(cur, c["good"], repeat=3)
            print("[B%d] %s  %.1fms -> %.1fms" % (c["no"], c["name"], rec["badMs"], rec["goodMs"]))
            for tag in ("bad", "good"):
                e = rec[tag + "Explain"][0]
                print("    %s: type=%s key=%s rows=%s extra=%s" % (tag, e["type"], e["key"], e["rows"], e["extra"]))
        result["b"].append(rec)

    # B8 慢查询日志现状
    cur.execute("SHOW VARIABLES LIKE 'slow_query_log'")
    sl_on = cur.fetchone()
    cur.execute("SHOW VARIABLES LIKE 'slow_query_log_file'")
    sl_file = cur.fetchone()
    cur.execute("SHOW VARIABLES LIKE 'long_query_time'")
    sl_time = cur.fetchone()
    cur.execute("SHOW GLOBAL STATUS LIKE 'Slow_queries'")
    sl_cnt = cur.fetchone()
    result["slowlog"] = {
        "slow_query_log": sl_on[1] if sl_on else None,
        "file": sl_file[1] if sl_file else None,
        "long_query_time": sl_time[1] if sl_time else None,
        "slow_queries": sl_cnt[1] if sl_cnt else None,
    }
    print("[B8] slow_query_log=%s long_query_time=%s Slow_queries=%s" % (
        result["slowlog"]["slow_query_log"], result["slowlog"]["long_query_time"], result["slowlog"]["slow_queries"]))

    # B2 附加：三种 count 分别计时
    counts = {}
    for expr in ("COUNT(*)", "COUNT(1)", "COUNT(admit_count)"):
        sql = "SELECT %s FROM fact_major_admission" % expr
        ms, lo, hi = timed(cur, sql, repeat=3)
        counts[expr] = {"ms": ms, "min": lo, "max": hi}
        print("    %s: %.1fms" % (expr, ms))
    result["countVariants"] = counts

    with open(os.path.join(OUT, "lab01.json"), "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=1)
    print("saved -> tools/lab/out/lab01.json")


if __name__ == "__main__":
    main()
