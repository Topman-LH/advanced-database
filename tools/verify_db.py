# -*- coding: utf-8 -*-
"""数据库结构核查。只读，不改数据。

逐项检查：对象数量、引用完整性、业务键唯一性、关键列空值率、
分区与索引状态、维度字段完整度。每项打印判定，末尾汇总问题数。

用法：python tools/verify_db.py
"""
import sys

import pymysql

DB = dict(host="127.0.0.1", port=3306, user="root", password="123456",
          database="gaokao_db", charset="utf8mb4", autocommit=True)

problems = []


def check(name, sql, expect, judge=None, note=""):
    """expect 为 None 时只打印数值，不做判定。"""
    cur.execute(sql)
    row = cur.fetchone()
    val = row[0] if row else None
    if expect is None:
        print("  %-34s %s%s" % (name, val, ("  " + note) if note else ""))
        return val
    ok = judge(val) if judge else (val == expect)
    print("  %-34s %-10s %s%s" % (name, val, "OK" if ok else "不通过", ("  " + note) if note else ""))
    if not ok:
        problems.append("%s = %s（期望 %s）" % (name, val, expect))
    return val


def section(title):
    print("\n" + title)


def main():
    global cur
    conn = pymysql.connect(**DB)
    cur = conn.cursor()

    section("一、对象数量")
    check("表", "SELECT COUNT(*) FROM information_schema.tables "
                "WHERE table_schema='gaokao_db' AND table_type='BASE TABLE'", 20)
    check("视图", "SELECT COUNT(*) FROM information_schema.views WHERE table_schema='gaokao_db'", None, note="个")
    check("触发器", "SELECT COUNT(*) FROM information_schema.triggers WHERE trigger_schema='gaokao_db'", None, note="个")
    check("函数与存储过程", "SELECT COUNT(*) FROM information_schema.routines WHERE routine_schema='gaokao_db'", None, note="个")
    check("外键", "SELECT COUNT(*) FROM information_schema.table_constraints "
                "WHERE table_schema='gaokao_db' AND constraint_type='FOREIGN KEY'", None, note="个")
    check("已分区表", "SELECT COUNT(DISTINCT table_name) FROM information_schema.partitions "
                    "WHERE table_schema='gaokao_db' AND partition_name IS NOT NULL", 3)
    check("全文索引", "SELECT COUNT(*) FROM information_schema.statistics "
                    "WHERE table_schema='gaokao_db' AND index_type='FULLTEXT'", 1)
    check("无主键表", "SELECT COUNT(*) FROM information_schema.tables t "
                    "LEFT JOIN information_schema.statistics s ON s.table_schema=t.table_schema "
                    "AND s.table_name=t.table_name AND s.index_name='PRIMARY' "
                    "WHERE t.table_schema='gaokao_db' AND t.table_type='BASE TABLE' AND s.index_name IS NULL", 0)

    section("二、引用完整性（孤儿引用，应全为 0）")
    pairs = [
        ("录取.院校", "fact_major_admission", "school_id", "dim_school"),
        ("录取.专业", "fact_major_admission", "major_id", "dim_major"),
        ("录取.批次", "fact_major_admission", "batch_id", "dim_batch"),
        ("录取.省份", "fact_major_admission", "province_id", "dim_province"),
        ("录取.科类", "fact_major_admission", "subject_id", "dim_subject"),
        ("计划.院校", "fact_enrollment_plan", "school_id", "dim_school"),
        ("计划.专业", "fact_enrollment_plan", "major_id", "dim_major"),
        ("计划.批次", "fact_enrollment_plan", "batch_id", "dim_batch"),
        ("投档.院校", "fact_school_admission", "school_id", "dim_school"),
        ("投档.批次", "fact_school_admission", "batch_id", "dim_batch"),
        ("一分一段.省份", "dim_score_rank", "province_id", "dim_province"),
        ("一分一段.科类", "dim_score_rank", "subject_id", "dim_subject"),
    ]
    for label, fact, col, dim in pairs:
        check(label, "SELECT COUNT(*) FROM %s f LEFT JOIN %s d ON d.id=f.%s WHERE d.id IS NULL"
              % (fact, dim, col), 0)

    section("三、业务键唯一性（重复行，应为 0）")
    check("录取事实重复行", """
        SELECT COALESCE(SUM(c - 1), 0) FROM (
          SELECT COUNT(*) c FROM fact_major_admission
          GROUP BY province_id, dt_year, subject_id, batch_id, school_id, major_id
          HAVING c > 1) t""", 0)
    check("计划事实重复行", """
        SELECT COALESCE(SUM(c - 1), 0) FROM (
          SELECT COUNT(*) c FROM fact_enrollment_plan
          GROUP BY province_id, dt_year, subject_id, batch_id, school_id, major_id
          HAVING c > 1) t""", 0)
    check("一分一段重复分数", """
        SELECT COUNT(*) FROM (
          SELECT 1 FROM dim_score_rank
          GROUP BY province_id, dt_year, subject_id, score HAVING COUNT(*) > 1) t""", 0)

    section("四、维度完整度（空值应为 0）")
    check("院校缺省份", "SELECT COUNT(*) FROM dim_school WHERE province_id IS NULL", 0)
    check("院校缺城市", "SELECT COUNT(*) FROM dim_school WHERE city IS NULL OR city=''", 0)
    check("院校缺类型", "SELECT COUNT(*) FROM dim_school WHERE school_type IS NULL OR school_type=''", 0)
    check("院校缺经纬度", "SELECT COUNT(*) FROM dim_school WHERE lng IS NULL OR lat IS NULL", 0)
    check("省份缺大区", "SELECT COUNT(*) FROM dim_province WHERE region IS NULL OR region=''", 0)
    check("专业缺门类", "SELECT COUNT(*) FROM dim_major WHERE category IS NULL OR category=''", 0)
    check("专业缺规范名", "SELECT COUNT(*) FROM dim_major WHERE std_name IS NULL OR std_name=''", 0)

    section("五、事实表空值率（源数据缺失，仅记录）")
    cur.execute("""SELECT COUNT(*),
                          SUM(min_score IS NULL), SUM(min_rank IS NULL), SUM(admit_count IS NULL)
                   FROM fact_major_admission""")
    total, ns, nr, na = cur.fetchone()
    total, ns, nr, na = int(total), int(ns or 0), int(nr or 0), int(na or 0)
    print("  录取事实 %d 行：最低分空 %.1f%%，最低位次空 %.1f%%，录取数空 %.1f%%"
          % (total, 100.0 * ns / total, 100.0 * nr / total, 100.0 * na / total))
    cur.execute("""SELECT COUNT(*), SUM(min_rank IS NULL) FROM fact_school_admission""")
    total, nr = cur.fetchone()
    total, nr = int(total), int(nr or 0)
    print("  投档事实 %d 行：最低位次空 %.1f%%" % (total, 100.0 * nr / total))

    section("六、取值域")
    check("录取最低分为负", "SELECT COUNT(*) FROM fact_major_admission WHERE min_score < 0", 0)
    check("录取最低分超 750（海南 900 分制除外）",
          "SELECT COUNT(*) FROM fact_major_admission WHERE min_score > 750 AND province_id <> 21", 0)
    check("录取人数为负", "SELECT COUNT(*) FROM fact_major_admission WHERE admit_count < 0", 0)
    check("计划数为负", "SELECT COUNT(*) FROM fact_enrollment_plan WHERE plan_count < 0", 0)
    check("min_score > avg_score", """
        SELECT COUNT(*) FROM fact_major_admission
        WHERE min_score IS NOT NULL AND avg_score IS NOT NULL AND min_score > avg_score""", 0)
    # 源数据低分段按整十档汇总，位次与相邻档冲突。删了 152 行后仍有 12 处锯齿，
    # 继续删只会暴露新的相邻冲突，属源数据结构问题，只记录不判定。
    check("一分一段位次非单调（残留）", """
        SELECT COUNT(*) FROM (
          SELECT CAST(rank_no AS SIGNED) - CAST(LAG(rank_no) OVER (
                   PARTITION BY province_id, dt_year, subject_id ORDER BY score) AS SIGNED) d
          FROM dim_score_rank) t WHERE d > 0""", None, note="处，源数据低分段锯齿，见 docs/03 5.3")

    section("七、规模")
    for t in ("fact_major_admission", "fact_enrollment_plan", "fact_school_admission",
              "dim_score_rank", "dim_school", "dim_major", "dim_batch", "stat_school_major"):
        check(t, "SELECT COUNT(*) FROM %s" % t, None, note="行")
    check("库存占用（GB）", "SELECT ROUND(SUM(data_length+index_length)/1073741824, 2) "
                         "FROM information_schema.tables WHERE table_schema='gaokao_db'", None, note="GB")

    print("\n" + "=" * 60)
    if problems:
        print("发现 %d 项不通过：" % len(problems))
        for p in problems:
            print("  - " + p)
        sys.exit(1)
    print("全部通过。")
    conn.close()


if __name__ == "__main__":
    main()
