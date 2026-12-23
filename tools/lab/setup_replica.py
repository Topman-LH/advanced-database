# -*- coding: utf-8 -*-
"""
搭建 / 启动 3307 只读从库（GTID 自动定位复制，复制源为独立实例 3308）

为什么复制源是 3308 而不是 3306：3306 是 Windows 服务，安装默认 my.ini 带 binlog-do-db=test，
只记录 test 库的变更，改它要管理员权限重启服务；为不动生产主库，复制演示用同版本独立实例 3308
（datadir=_runtime/pitr_data，server_id=3，binlog ROW + GTID，含全量 gaokao_db 副本）做源。
生产环境按 _admin_fix.ps1 去掉 binlog-do-db=test 并开 GTID 后，3306 本身即可作为复制源。

用法：
  python tools/lab/setup_replica.py     # 3307 数据目录不存在则全新建（初始化 -> 导 3308 快照 -> 起复制 -> 设只读）
                                        # 已存在且 3307 没起，则只把 3307 拉起来并确保复制在跑
"""
import os, sys, time, subprocess, datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _mysql_inst import (MYSQL, MYSQLDUMP, PWD, RUNTIME,
                         SRC_PORT, SRC_DATA, REPL_PORT, REPL_DATA,
                         port_open, conn, q, ensure_instance)

SEED = os.path.join(RUNTIME, "replica_seed.sql")
BIZ_DB = "gaokao_db"
REPL_USER, REPL_PWD = "repl", "Repl@2026"


def log(s=""):
    print(s, flush=True)


def main():
    log("=" * 78)
    log("搭建/启动 3307 只读从库（GTID 复制，源实例 %d）   开始时间 %s" % (SRC_PORT, datetime.datetime.now().strftime("%F %T")))
    log("=" * 78)

    # 0. 复制源 3308
    log("\n[0] 复制源实例 %d" % SRC_PORT)
    ensure_instance(SRC_PORT, SRC_DATA, 3, log_bin_name="pitr-bin")
    r = q(SRC_PORT, "SELECT @@gtid_mode, @@enforce_gtid_consistency, @@binlog_format, @@log_bin, @@server_id")
    gtid_mode, enforce, fmt, log_bin, server_id = [str(x) for x in r[0]]
    log("    gtid_mode=%s enforce_gtid_consistency=%s binlog_format=%s log_bin=%s server_id=%s"
        % (gtid_mode, enforce, fmt, log_bin, server_id))
    if gtid_mode.upper() != "ON":
        log("    复制源没开 GTID，无法做 GTID 自动定位复制")
        return 3
    r = q(SRC_PORT, "SELECT COUNT(*) FROM information_schema.tables WHERE table_schema='%s'" % BIZ_DB)
    if int(r[0][0]) == 0:
        log("    复制源 %d 上没有 %s 库，请先把主库数据导入 3308 再执行本脚本" % (SRC_PORT, BIZ_DB))
        return 4

    # 1. 复制账号
    log("\n[1] 复制源建复制账号 %s" % REPL_USER)
    q(SRC_PORT, "CREATE USER IF NOT EXISTS '%s'@'127.0.0.1' IDENTIFIED WITH caching_sha2_password BY '%s'" % (REPL_USER, REPL_PWD))
    q(SRC_PORT, "GRANT REPLICATION SLAVE, REPLICATION CLIENT ON *.* TO '%s'@'127.0.0.1'" % REPL_USER)
    log("    OK")

    initialized = os.path.isdir(os.path.join(REPL_DATA, "mysql"))

    # 2. 3307 实例
    log("\n[2] 从库实例 %d" % REPL_PORT)
    ensure_instance(REPL_PORT, REPL_DATA, 2, log_bin_name="replica-bin",
                    extra_args=["--relay-log=replica-relay", "--skip-replica-start"])

    if not initialized:
        log("\n[3] 首次初始化：导出源实例快照并导入 3307")
        log("  3.1 mysqldump 导出 %s 快照（--single-transaction --source-data=2 --set-gtid-purged=ON）" % BIZ_DB)
        cmd = ('"%s" -uroot -p%s -h127.0.0.1 -P%d --single-transaction --source-data=2 --set-gtid-purged=ON --routines --triggers --events '
               '--databases %s --default-character-set=utf8mb4 > "%s"') % (MYSQLDUMP, PWD, SRC_PORT, BIZ_DB, SEED)
        p = subprocess.run(cmd, shell=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        err = "\n".join(l for l in p.stderr.decode("utf-8", "replace").splitlines() if "Using a password" not in l and l.strip())
        if p.returncode != 0:
            log("    导出失败：" + err[:1000])
            return 5
        log("    快照文件 %s, %.1f MB" % (SEED, os.path.getsize(SEED) / 1024 / 1024))

        log("  3.2 导入快照到 3307（需要几分钟）")
        # 导入期临时调大缓冲池、放松刷盘，导完再恢复；--init-command 让导入会话不写 3307 自己的 binlog，
        # 这样从库 gtid_executed 只含快照的 gtid_purged（= 源 3308 当时的已执行集合），复制从下一条 GTID 续上。
        for sql in ("SET GLOBAL innodb_buffer_pool_size=2147483648",
                    "SET GLOBAL innodb_flush_log_at_trx_commit=2", "SET GLOBAL sync_binlog=0"):
            try:
                q(REPL_PORT, sql)
            except Exception as e:
                log("    跳过 %s (%s)" % (sql, e))
        t0 = time.time()
        with open(SEED, "rb") as fin:
            p = subprocess.run([MYSQL, "-uroot", "-p" + PWD, "-h127.0.0.1", "-P%d" % REPL_PORT, "--default-character-set=utf8mb4",
                                "--init-command=SET SESSION sql_log_bin=0"],
                               stdin=fin, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        err = "\n".join(l for l in p.stderr.decode("utf-8", "replace").splitlines() if "Using a password" not in l and l.strip())
        for sql in ("SET GLOBAL innodb_flush_log_at_trx_commit=1", "SET GLOBAL sync_binlog=1"):
            try:
                q(REPL_PORT, sql)
            except Exception as e:
                log("    恢复 %s 失败 (%s)" % (sql, e))
        if p.returncode != 0:
            log("    导入失败：" + err[:1000])
            return 6
        log("    导入完成，用时 %.0f 秒" % (time.time() - t0))
        r = q(REPL_PORT, "SELECT COUNT(*) FROM %s.fact_major_admission" % BIZ_DB)
        log("    从库 fact_major_admission 行数=%s（源库应为 3,731,854）" % r[0][0])

        log("  3.3 建立复制通道并启动复制")
        q(REPL_PORT, "STOP REPLICA")
        q(REPL_PORT, "CHANGE REPLICATION SOURCE TO SOURCE_HOST='127.0.0.1', SOURCE_PORT=%d, "
                     "SOURCE_USER='%s', SOURCE_PASSWORD='%s', SOURCE_AUTO_POSITION=1, GET_SOURCE_PUBLIC_KEY=1"
          % (SRC_PORT, REPL_USER, REPL_PWD))
        q(REPL_PORT, "START REPLICA")
        log("    START REPLICA OK")

        log("  3.4 持久化只读设置（重启后仍生效）")
        q(REPL_PORT, "SET PERSIST read_only=ON")
        q(REPL_PORT, "SET PERSIST super_read_only=ON")
        log("    read_only=ON, super_read_only=ON")
    else:
        log("\n[3] 3307 数据目录已存在：确保复制在跑、只读设置生效")
        try:
            q(REPL_PORT, "START REPLICA")
        except Exception as e:
            log("    START REPLICA 跳过：" + str(e))
        try:
            q(REPL_PORT, "SET GLOBAL read_only=ON")
            q(REPL_PORT, "SET GLOBAL super_read_only=ON")
        except Exception as e:
            log("    设置只读跳过：" + str(e))

    # 4. 校验状态
    log("\n[4] 校验复制状态")
    st = {}
    for _ in range(60):
        c = conn(REPL_PORT)
        try:
            with c.cursor() as cur:
                cur.execute("SHOW REPLICA STATUS")
                cols = [d[0] for d in cur.description]
                row = cur.fetchone()
        finally:
            c.close()
        st = dict(zip(cols, row)) if row else {}
        if st.get("Replica_IO_Running") == "Yes" and st.get("Replica_SQL_Running") == "Yes":
            break
        time.sleep(1)
    for k in ("Source_Host", "Source_Port", "Replica_IO_Running", "Replica_SQL_Running",
              "Seconds_Behind_Source", "Auto_Position", "Retrieved_Gtid_Set", "Executed_Gtid_Set"):
        log("%s = %s" % (k, st.get(k)))
    r = q(REPL_PORT, "SELECT @@read_only, @@super_read_only, @@server_id, @@gtid_mode")
    log("从库变量 read_only, super_read_only, server_id, gtid_mode = %s" % str(r[0]))
    ok = (st.get("Replica_IO_Running") == "Yes" and st.get("Replica_SQL_Running") == "Yes")
    log("\n结果: " + ("OK，从库复制正常" if ok else "复制线程未全部 Yes，请检查上面的输出"))
    log("完成时间 " + datetime.datetime.now().strftime("%F %T"))
    return 0 if ok else 7


if __name__ == "__main__":
    sys.exit(main())
