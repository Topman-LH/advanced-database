# -*- coding: utf-8 -*-
"""主从复制链路探测：复制源 3308 写 -> 从库 3307 读 -> 从库写应被 1290 拦截"""
import os, sys, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _mysql_inst import SRC_PORT, REPL_PORT, conn

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "out")
os.makedirs(OUT, exist_ok=True)
lines = []


def log(s=""):
    print(s)
    lines.append(str(s))


def main():
    log("===== %s 主从链路实测（源实例 %d -> 从库 %d）=====" % (time.strftime("%Y-%m-%d %H:%M:%S"), SRC_PORT, REPL_PORT))
    m, r = conn(SRC_PORT), conn(REPL_PORT)
    mc, rc = m.cursor(), r.cursor()
    mc.execute("CREATE DATABASE IF NOT EXISTS lab_repl")
    mc.execute("CREATE TABLE IF NOT EXISTS lab_repl.sync_probe (id INT PRIMARY KEY, note VARCHAR(64), ts DATETIME)")
    mc.execute("REPLACE INTO lab_repl.sync_probe VALUES (1, %s, NOW())", ("written-on-source-" + time.strftime("%H%M%S"),))
    mc.execute("SELECT id, note, ts FROM lab_repl.sync_probe")
    log("--- 复制源 %d: 写入测试表 lab_repl.sync_probe ---" % SRC_PORT)
    for row in mc.fetchall():
        log("%s\t%s\t%s" % row)
    time.sleep(2)
    rc.execute("SELECT id, note, ts FROM lab_repl.sync_probe")
    log("--- 等待 2s 后从库 %d 读取 ---" % REPL_PORT)
    for row in rc.fetchall():
        log("%s\t%s\t%s" % row)
    mc.execute("SELECT COUNT(*) FROM gaokao_db.dim_school")
    src_cnt = mc.fetchone()[0]
    rc.execute("SELECT COUNT(*) FROM gaokao_db.dim_school")
    rep_cnt = rc.fetchone()[0]
    log("--- 业务数据核对: gaokao_db.dim_school 源库 %s 行 / 从库 %s 行 ---" % (src_cnt, rep_cnt))
    log("--- 从库 SHOW REPLICA STATUS 关键列 ---")
    rc.execute("SHOW REPLICA STATUS")
    cols = [d[0] for d in rc.description]
    st = dict(zip(cols, rc.fetchone()))
    for k in ("Source_Host", "Source_Port", "Replica_IO_Running", "Replica_SQL_Running",
              "Seconds_Behind_Source", "Auto_Position", "Retrieved_Gtid_Set", "Executed_Gtid_Set"):
        log("%s = %s" % (k, st.get(k)))
    log("--- 从库写拦截测试 ---")
    try:
        rc.execute("INSERT INTO lab_repl.sync_probe VALUES (2, 'written-on-replica', NOW())")
        log("意外：从库写入成功")
    except Exception as e:
        log("ERROR %s" % str(e))
    rc.execute("SELECT @@read_only, @@super_read_only, @@server_id")
    log("--- 从库 read_only, super_read_only, server_id ---")
    log("\t".join(str(x) for x in rc.fetchone()))
    m.close()
    r.close()
    with open(os.path.join(OUT, "repl_probe.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


if __name__ == "__main__":
    main()
