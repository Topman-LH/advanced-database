# -*- coding: utf-8 -*-
"""导出 gaokao_db 的库表元数据到 tools/lab/out/schema_meta.json（供文档与自检使用）"""
import json, os, sys
import pymysql

HOST, PORT, USER, PWD, DB = "127.0.0.1", 3306, "root", "123456", "gaokao_db"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "lab", "out", "schema_meta.json")


def main():
    conn = pymysql.connect(host=HOST, port=PORT, user=USER, password=PWD, database=DB, charset="utf8mb4")
    cur = conn.cursor()

    cur.execute("""
        SELECT TABLE_NAME, TABLE_TYPE, TABLE_COMMENT, ENGINE, TABLE_COLLATION
        FROM information_schema.TABLES WHERE TABLE_SCHEMA=%s ORDER BY TABLE_TYPE, TABLE_NAME
    """, (DB,))
    tables = []
    for name, ttype, comment, engine, coll in cur.fetchall():
        if ttype != "BASE TABLE":
            cur.execute("SELECT VIEW_DEFINITION FROM information_schema.VIEWS WHERE TABLE_SCHEMA=%s AND TABLE_NAME=%s", (DB, name))
            vd = cur.fetchone()[0]
            tables.append({"name": name, "type": "VIEW", "comment": comment, "definition": vd})
            continue

        cur.execute("SELECT COUNT(*) FROM `%s`" % name)
        cnt = cur.fetchone()[0]
        cur.execute("""
            SELECT COLUMN_NAME, COLUMN_TYPE, IS_NULLABLE, COLUMN_KEY, COLUMN_DEFAULT, EXTRA, COLUMN_COMMENT, ORDINAL_POSITION
            FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=%s AND TABLE_NAME=%s ORDER BY ORDINAL_POSITION
        """, (DB, name))
        cols = []
        for c in cur.fetchall():
            cols.append({
                "name": c[0], "type": c[1], "nullable": c[2] == "YES", "key": c[3],
                "default": c[4], "extra": c[5], "comment": c[6], "pos": c[7],
            })

        cur.execute("""
            SELECT INDEX_NAME, NON_UNIQUE, SEQ_IN_INDEX, COLUMN_NAME, CARDINALITY
            FROM information_schema.STATISTICS WHERE TABLE_SCHEMA=%s AND TABLE_NAME=%s
            ORDER BY INDEX_NAME, SEQ_IN_INDEX
        """, (DB, name))
        idx = {}
        for i in cur.fetchall():
            idx.setdefault(i[0], {"unique": i[1] == 0, "cols": [], "card": i[4]})["cols"].append(i[3])
        indexes = [{"name": k, "unique": v["unique"], "cols": v["cols"], "cardinality": v["card"]} for k, v in idx.items()]

        cur.execute("""
            SELECT CONSTRAINT_NAME, COLUMN_NAME, REFERENCED_TABLE_NAME, REFERENCED_COLUMN_NAME
            FROM information_schema.KEY_COLUMN_USAGE
            WHERE TABLE_SCHEMA=%s AND TABLE_NAME=%s AND REFERENCED_TABLE_NAME IS NOT NULL
            ORDER BY CONSTRAINT_NAME, ORDINAL_POSITION
        """, (DB, name))
        fk = {}
        for r in cur.fetchall():
            fk.setdefault(r[0], {"col": r[1], "refTable": r[2], "refCol": r[3]})["constraint"] = r[0]
        cur.execute("""
            SELECT CONSTRAINT_NAME, DELETE_RULE, UPDATE_RULE
            FROM information_schema.REFERENTIAL_CONSTRAINTS WHERE CONSTRAINT_SCHEMA=%s AND TABLE_NAME=%s
        """, (DB, name))
        rules = {r[0]: {"delete": r[1], "update": r[2]} for r in cur.fetchall()}
        fks = []
        for k, v in fk.items():
            v.update(rules.get(k, {}))
            fks.append(v)

        cur.execute("""
            SELECT cc.CONSTRAINT_NAME, cc.CHECK_CLAUSE
            FROM information_schema.TABLE_CONSTRAINTS tc
            JOIN information_schema.CHECK_CONSTRAINTS cc
              ON cc.CONSTRAINT_SCHEMA = tc.CONSTRAINT_SCHEMA AND cc.CONSTRAINT_NAME = tc.CONSTRAINT_NAME
            WHERE tc.TABLE_SCHEMA=%s AND tc.TABLE_NAME=%s AND tc.CONSTRAINT_TYPE='CHECK'
        """, (DB, name))
        checks = [{"name": r[0], "clause": r[1]} for r in cur.fetchall()]

        cur.execute("""
            SELECT PARTITION_NAME, PARTITION_DESCRIPTION FROM information_schema.PARTITIONS
            WHERE TABLE_SCHEMA=%s AND TABLE_NAME=%s AND PARTITION_NAME IS NOT NULL ORDER BY PARTITION_ORDINAL_POSITION
        """, (DB, name))
        parts = [{"name": r[0], "desc": r[1]} for r in cur.fetchall()]

        cur.execute("""
            SELECT ROUND((DATA_LENGTH+INDEX_LENGTH)/1048576,1) FROM information_schema.TABLES
            WHERE TABLE_SCHEMA=%s AND TABLE_NAME=%s
        """, (DB, name))
        mb = float(cur.fetchone()[0] or 0)

        tables.append({
            "name": name, "type": "BASE TABLE", "comment": comment, "rows": cnt, "mb": mb,
            "columns": cols, "indexes": indexes, "fks": fks, "checks": checks,
            "partitions": parts, "collation": coll,
        })

    cur.execute("SELECT TRIGGER_NAME, EVENT_OBJECT_TABLE, ACTION_TIMING, EVENT_MANIPULATION, ACTION_STATEMENT FROM information_schema.TRIGGERS WHERE TRIGGER_SCHEMA=%s ORDER BY EVENT_OBJECT_TABLE, ACTION_TIMING, EVENT_MANIPULATION", (DB,))
    triggers = [{"name": r[0], "table": r[1], "timing": r[2], "event": r[3], "stmt": r[4]} for r in cur.fetchall()]
    cur.execute("SELECT ROUTINE_NAME, ROUTINE_TYPE, DATA_TYPE, ROUTINE_COMMENT FROM information_schema.ROUTINES WHERE ROUTINE_SCHEMA=%s ORDER BY ROUTINE_TYPE, ROUTINE_NAME", (DB,))
    routines = [{"name": r[0], "type": r[1], "returnType": r[2], "comment": r[3]} for r in cur.fetchall()]

    cur.execute("SELECT COUNT(*) FROM information_schema.TABLE_CONSTRAINTS WHERE TABLE_SCHEMA=%s AND CONSTRAINT_TYPE='FOREIGN KEY'", (DB,))
    nfk = cur.fetchone()[0]
    cur.execute("""
        SELECT COUNT(*) FROM information_schema.TABLE_CONSTRAINTS
        WHERE TABLE_SCHEMA=%s AND CONSTRAINT_TYPE='CHECK'
    """, (DB,))
    ncheck = cur.fetchone()[0]

    cur.execute("SELECT COUNT(*) FROM information_schema.TABLES WHERE TABLE_SCHEMA=%s AND TABLE_TYPE='BASE TABLE'", (DB,))
    ntab = cur.fetchone()[0]
    cur.execute("SELECT COUNT(*) FROM information_schema.TABLES WHERE TABLE_SCHEMA=%s AND TABLE_TYPE='VIEW'", (DB,))
    nview = cur.fetchone()[0]
    cur.execute("SELECT ROUND(SUM(DATA_LENGTH+INDEX_LENGTH)/1048576,1) FROM information_schema.TABLES WHERE TABLE_SCHEMA=%s", (DB,))
    total_mb = float(cur.fetchone()[0])

    data = {
        "db": DB, "baseTables": ntab, "views": nview, "foreignKeys": nfk, "checks": ncheck,
        "triggers": triggers, "routines": routines, "totalMB": total_mb, "tables": tables,
    }
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    print("written", OUT)
    print("baseTables=%d views=%d fks=%d checks=%d triggers=%d routines=%d totalMB=%.1f" % (
        ntab, nview, nfk, ncheck, len(triggers), len(routines), total_mb))
    for t in tables:
        if t["type"] == "BASE TABLE":
            print("%-28s rows=%-9d %6.1fMB cols=%-2d pk/fk=%d checks=%d parts=%d | %s" % (
                t["name"], t["rows"], t["mb"], len(t["columns"]), len(t["fks"]), len(t["checks"]), len(t["partitions"]), t["comment"]))
        else:
            print("%-28s VIEW | %s" % (t["name"], t["comment"]))


if __name__ == "__main__":
    sys.exit(main())
