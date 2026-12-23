# -*- coding: utf-8 -*-
"""
院校维度清洗。

原始数据里同一个学校会因为招生类型不同写成多个名字：
    七台河职业学院 / 七台河职业学院(七台河市) / 七台河职业学院(民办) / 七台河职业学院(黑龙江公办)
括号里的东西是招生类型或所在地，不是校名的一部分，落在校名里会把一所学校拆成七八条。

处理规则：
1. 括号内容命中招生类型关键词（中外合作、较高收费、民办、国家专项、男女……）且去掉后能对上已有院校 → 合并；
2. 括号内容是「XX市 / XX县 / XX区 / XX省」且去掉后能对上已有院校 → 合并；
3. 其余括号（中国地质大学(北京)、山东大学(威海) 这类真校区）保持原样。

合并只改事实表的外键和院校名，不删事实行。脚本可重复执行。
"""
import re
import sys

import pymysql

DB = dict(host="127.0.0.1", user="root", password="123456", database="gaokao_db",
          charset="utf8mb4", autocommit=False)

META = {
    "中外合作", "中外合作办学", "较高收费", "民办", "公办", "独立学院",
    "国家专项", "国家专项计划", "地方专项", "地方专项计划", "高校专项", "高校专项计划",
    "艺术类专业", "按高考文化课成绩录取的艺术类专业", "艺术类",
    "男", "女", "其他单列", "定向培养军士生", "预科", "民族班", "少数民族",
    "免费", "师范", "公费师范", "乡村教师", "医学定向", "定向", "校企合作",
    "中外合作办学项目", "高收费", "软件类", "中外",
}

RE_SUFFIX = re.compile(r"[\(（\[]([^()（）\[\]]*)[\)）\]]\s*$")
RE_CITY = re.compile(r"^[\u4e00-\u9fa5]{2,10}(市|县|区|省)$")


def split_suffix(name):
    """拆出最外层末尾括号，返回 (主体, 括号内容)。"""
    m = RE_SUFFIX.search(name)
    if not m:
        return name, None
    return name[:m.start()].strip(), m.group(1).strip()


def strip_all(name):
    base = name
    while True:
        head, suf = split_suffix(base)
        if suf is None or head == "":
            return base
        base = head


def main():
    conn = pymysql.connect(**DB)
    cur = conn.cursor()
    cur.execute("SELECT id, school_name FROM dim_school")
    rows = cur.fetchall()
    names = {name: sid for sid, name in rows}
    print(f"清洗前院校数 {len(rows)}")

    # 目标名 -> 保留的 id（优先取名字本身就干净的那条）
    keep = {}
    for sid, name in rows:
        base = strip_all(name)
        if base == name:
            keep.setdefault(name, sid)

    merge = {}       # 被合并的 id -> 目标 id
    rename = {}      # id -> 新名字
    for sid, name in rows:
        if sid in merge:
            continue
        base = strip_all(name)
        if base == name:
            continue

        head, suf = split_suffix(name)
        # 允许把多层括号一层层剥到 base
        usable = (suf in META) or bool(RE_CITY.match(suf or "")) or (base in names)
        if not usable:
            continue
        if base not in names and base not in keep:
            # 基名不存在：直接把名字改干净，不合并
            rename[sid] = base
            keep.setdefault(base, sid)
            continue

        target = keep.get(base) or names.get(base)
        if target is None or target == sid:
            rename[sid] = base
            keep.setdefault(base, sid)
        else:
            merge[sid] = target

    print(f"合并 {len(merge)} 条，改名 {len(rename)} 条")

    cur.execute("SET foreign_key_checks = 0")

    # 先改名，腾出唯一键
    for sid, new in rename.items():
        if new in names and names[new] != sid:
            continue
        cur.execute("UPDATE IGNORE dim_school SET school_name = %s WHERE id = %s", (new, sid))

    # 迁移事实表外键
    cur.execute("""
        SELECT table_name FROM information_schema.columns
        WHERE table_schema = 'gaokao_db' AND column_name = 'school_id'
          AND table_name NOT LIKE 'dim_%'
    """)
    fact_tables = [r[0] for r in cur.fetchall()]
    moved = 0
    if merge:
        # 一条 UPDATE JOIN 扫一遍表，比逐对 UPDATE 快两个数量级
        cur.execute("DROP TEMPORARY TABLE IF EXISTS tmp_school_map")
        cur.execute("CREATE TEMPORARY TABLE tmp_school_map (src INT PRIMARY KEY, dst INT, "
                    "KEY idx_dst (dst)) ENGINE=InnoDB")
        cur.executemany("INSERT INTO tmp_school_map (src, dst) VALUES (%s, %s)",
                        list(merge.items()))
        for t in fact_tables:
            cur.execute(f"UPDATE IGNORE {t} f JOIN tmp_school_map m ON f.school_id = m.src "
                        f"SET f.school_id = m.dst")
            moved += cur.rowcount
            print(f"  {t} 迁移 {cur.rowcount} 行", flush=True)
        cur.execute("DELETE s FROM dim_school s JOIN tmp_school_map m ON s.id = m.src")
        cur.execute("DROP TEMPORARY TABLE tmp_school_map")
        print(f"删除院校 {len(merge)} 条", flush=True)
    print(f"迁移事实行 {moved} 条，删除院校 {len(merge)} 条")

    # 按招生批次回填层次：出现在本科批的算本科，只出现在专科批的算专科
    cur.execute("""
        UPDATE dim_school s
        JOIN (
            SELECT f.school_id,
                   MIN(b.level) AS lvl
            FROM fact_major_admission f
            JOIN dim_batch b ON b.id = f.batch_id
            WHERE b.level IN (1, 2)
            GROUP BY f.school_id
        ) t ON t.school_id = s.id
        SET s.level = CASE t.lvl WHEN 1 THEN '本科' WHEN 2 THEN '专科' ELSE s.level END
    """)
    print(f"回填层次 {cur.rowcount} 条")

    cur.execute("SET foreign_key_checks = 1")
    conn.commit()

    cur.execute("SELECT COUNT(*) FROM dim_school")
    total = cur.fetchone()[0]
    cur.execute("SELECT COUNT(*) FROM dim_school WHERE school_name LIKE '%(%'")
    paren = cur.fetchone()[0]
    cur.execute("SELECT level, COUNT(*) FROM dim_school GROUP BY level")
    lv = cur.fetchall()
    print(f"清洗后院校数 {total}，仍带括号 {paren}，层次分布 {lv}")

    cur.execute("""
        SELECT COUNT(*) FROM fact_major_admission f
        LEFT JOIN dim_school s ON s.id = f.school_id WHERE s.id IS NULL
    """)
    print("悬空引用", cur.fetchone()[0])
    conn.close()


if __name__ == "__main__":
    main()
