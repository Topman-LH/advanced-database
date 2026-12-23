# -*- coding: utf-8 -*-
"""
合并重复院校：报名系统导出的校名会带一堆后缀，
    "三峡大学科技学院校址:湖北省宜昌市"  和  "三峡大学科技学院"
    "哈尔滨工业大学1"                   和  "哈尔滨工业大学"
这些在 dim_school 里是两条记录，事实表各挂了一部分，院校数虚高、统计翻倍。

做法：认出「清洗后能与已有院校对上」的那些，把三张事实表的外键迁到正常那条，
再删掉重复行。只处理能一一对上的，对不上的原样保留。
"""
import re

import pymysql

DB = dict(host="127.0.0.1", user="root", password="123456", database="gaokao_db",
          charset="utf8mb4", autocommit=False)

RE_ADDR = re.compile(r"^(.*?)校址[:：]?.*$")
RE_TAIL_NUM = re.compile(r"^(.+?)\s*(\d{1,2})$")

# 引用 dim_school 的事实表
FACTS = ["fact_major_admission", "fact_enrollment_plan", "fact_school_admission"]


def base_name(name):
    """把脏后缀去掉，返回可能对应的正常校名。"""
    m = RE_ADDR.match(name)
    if m and m.group(1).strip():
        return m.group(1).strip()
    m = RE_TAIL_NUM.match(name)
    if m and len(m.group(1)) >= 4:
        return m.group(1).strip()
    return None


def main():
    conn = pymysql.connect(**DB)
    cur = conn.cursor()

    cur.execute("SELECT id, school_name FROM dim_school")
    rows = cur.fetchall()
    by_name = {name: sid for sid, name in rows}
    print("院校总数 %d" % len(rows))

    # 计划：脏 id -> 正常 id
    moves = []
    for sid, name in rows:
        base = base_name(name)
        if not base or base == name:
            continue
        target = by_name.get(base)
        if target and target != sid:
            moves.append((sid, target, name, base))

    print("可合并的重复院校 %d 条" % len(moves))
    if not moves:
        conn.close()
        return

    moved = 0
    # 一条 CASE 批量改，275 次单行 UPDATE 会把 400 万行的表扫上几百遍
    for i in range(0, len(moves), 60):
        chunk = moves[i:i + 60]
        ids = [m[0] for m in chunk]
        when = " ".join("WHEN %d THEN %d" % (sid, target) for sid, target, _, _ in chunk)
        in_list = ",".join(str(x) for x in ids)
        for table in FACTS:
            cur.execute("UPDATE %s SET school_id = CASE school_id %s END "
                        "WHERE school_id IN (%s)" % (table, when, in_list))
            moved += cur.rowcount
        print("  第 %d 批，累计迁移 %d 行" % (i // 60 + 1, moved), flush=True)

    cur.executemany("DELETE FROM dim_school WHERE id = %s", [(m[0],) for m in moves])
    conn.commit()
    print("迁移事实行 %d 条，删除重复院校 %d 条" % (moved, len(moves)))

    cur.execute("SELECT COUNT(*) FROM dim_school")
    print("合并后院校数 %d" % cur.fetchone()[0])

    # 外键残留检查
    for table in FACTS:
        cur.execute("SELECT COUNT(*) FROM %s f LEFT JOIN dim_school s ON s.id = f.school_id "
                    "WHERE s.id IS NULL" % table)
        print("  %-26s 悬空引用 %d" % (table, cur.fetchone()[0]))
    conn.close()


if __name__ == "__main__":
    main()
