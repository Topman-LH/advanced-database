# -*- coding: utf-8 -*-
"""
准备独立源实例 3308（演练/复制源）：确保实例在跑，且已有 gaokao_db 全量副本。

3308 参数：datadir=_runtime/pitr_data，port=3308，server_id=3，binlog ROW + GTID，无 binlog-do-db 过滤。
数据来源：从 3306 应用主库只读导出（mysqldump --single-transaction），流式导入 3308，不落临时文件。
只在 3308 没有 gaokao_db 时导入；已有则跳过。
"""
import os, sys, time, subprocess

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _mysql_inst import (MYSQLDUMP, MYSQL, PWD, SRC_PORT, SRC_DATA, ensure_instance, q)

BIZ_DB = "gaokao_db"


def main():
    print("=" * 78)
    print("准备独立源实例 %d（gaokao_db 全量副本）" % SRC_PORT)
    print("=" * 78)
    ensure_instance(SRC_PORT, SRC_DATA, 3, log_bin_name="pitr-bin")
    r = q(SRC_PORT, "SELECT COUNT(*) FROM information_schema.tables WHERE table_schema='%s'" % BIZ_DB)
    n = int(r[0][0])
    if n > 0:
        r = q(SRC_PORT, "SELECT COUNT(*) FROM %s.dim_school" % BIZ_DB)
        print("3308 已有 %s（%d 张表，dim_school=%s 行），跳过导入" % (BIZ_DB, n, r[0][0]))
        return 0
    print("3308 上没有 %s，开始从 3306 流式导出并导入（约几分钟）..." % BIZ_DB)
    t0 = time.time()
    dump_cmd = ('"%s" -uroot -p%s -h127.0.0.1 -P3306 --single-transaction --routines --triggers --events '
                '--set-gtid-purged=OFF --databases %s --default-character-set=utf8mb4') % (MYSQLDUMP, PWD, BIZ_DB)
    load_cmd = '"%s" -uroot -p%s -h127.0.0.1 -P%d --default-character-set=utf8mb4' % (MYSQL, PWD, SRC_PORT)
    p1 = subprocess.Popen(dump_cmd, shell=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    p2 = subprocess.Popen(load_cmd, shell=True, stdin=p1.stdout, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    p1.stdout.close()
    out2, err2 = p2.communicate()
    p1.wait()
    if p1.returncode != 0 or p2.returncode != 0:
        print("导入失败 dump rc=%s load rc=%s" % (p1.returncode, p2.returncode))
        print(p1.stderr.read().decode("utf-8", "replace")[-800:])
        print(err2.decode("utf-8", "replace")[-800:])
        return 1
    print("导入完成，用时 %.0f 秒" % (time.time() - t0))
    for t in ("fact_major_admission", "fact_enrollment_plan", "fact_school_admission", "dim_school"):
        r = q(SRC_PORT, "SELECT COUNT(*) FROM %s.%s" % (BIZ_DB, t))
        print("  %s = %s" % (t, r[0][0]))
    r = q(SRC_PORT, "SHOW MASTER STATUS")
    print("SHOW MASTER STATUS: file=%s pos=%s binlog_do_db=%s gtid_executed=%s" % (r[0][0], r[0][1], r[0][2], str(r[0][4])[:60]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
