# -*- coding: utf-8 -*-
"""
实验五 binlog 时间点恢复演练（业务表版：志愿方案 volunteer_plan / volunteer_item）

实例分工（全部为独立实例，不动 3306 应用主库）：
  3308 演练/复制源实例：datadir=_runtime/pitr_data，server_id=3，binlog ROW + GTID，含全量 gaokao_db 副本
  3309 PITR 恢复目标实例：datadir=_runtime/pitr_restore_data，server_id=4

故事：考生在 3308 的演练库 pitr_demo 里维护志愿方案——
  1. 从同实例 gaokao_db 复制业务表 DDL（sys_user / 维表 / volunteer_plan / volunteer_item）与真实维表数据
  2. 考生方案 A（PL20261222PITR01）有 30 条志愿明细（冲 10 / 稳 10 / 保 10）
  3. mysqldump 全量备份（--source-data=2，把 binlog 文件名与位点写进备份头）
  4. 备份后业务：方案 A 提交（status 1->2），新建方案 B（20 条明细）
  5. 记录切点 t_cut
  6. 模拟误删：DELETE FROM volunteer_item WHERE plan_id = 方案A（30 条明细全没了）
  7. 误删后正常业务：新建方案 C（15 条明细）
  8. 3309 恢复目标实例做两次恢复：
     a. 对照：导全备后不加时间点直接重放到最新 -> 方案 A 的 30 条仍为 0，且方案 C 的 15 条混进来
     b. 正式：导全备后从备份位点重放到 t_cut -> 方案 A 30 条找回、方案 B 20 条在、方案 C 0 条
"""
import io, os, re, sys, time, subprocess, datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _mysql_inst import (BIN, MYSQL, MYSQLDUMP, MYSQLBINLOG, PWD, RUNTIME,
                         SRC_PORT, SRC_DATA, TGT_PORT, TGT_DATA,
                         port_open, conn, q, ensure_instance)

_HERE = os.path.dirname(os.path.abspath(__file__))
OUT_DIR = os.path.join(_HERE, "out")
os.makedirs(OUT_DIR, exist_ok=True)
WORK = os.environ.get("PITR_WORK") or os.path.join(OUT_DIR, "_pitr_work")
os.makedirs(WORK, exist_ok=True)
OUT = os.path.join(OUT_DIR, "pitr.txt")

DB = "pitr_demo"
BIZ_DB = "gaokao_db"
TABLES = ["sys_user", "dim_province", "dim_subject", "dim_batch", "dim_school", "dim_major",
          "volunteer_plan", "volunteer_item"]
PLAN_A_NO = "PL20261222PITR01"
PLAN_B_NO = "PL20261222PITR02"
PLAN_C_NO = "PL20261222PITR03"

log_lines = []


def log(msg=""):
    line = str(msg)
    log_lines.append(line)
    print(line, flush=True)


def run(cmd):
    log("$ " + cmd)
    p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, shell=True)
    out = p.stdout.decode("utf-8", "replace")
    err = "\n".join(l for l in p.stderr.decode("utf-8", "replace").splitlines() if "Using a password" not in l and l.strip())
    if out.strip():
        log(out.strip()[:2500])
    if err.strip():
        log("[stderr] " + err.strip()[:1500])
    if p.returncode != 0:
        raise RuntimeError("command failed rc=%d: %s" % (p.returncode, cmd))
    return out


def create_business_tables():
    """从源实例的 gaokao_db 取业务表 DDL，原样复制到 pitr_demo（去掉 AUTO_INCREMENT 计数）"""
    c = conn(SRC_PORT, PWD, DB)
    try:
        with c.cursor() as cur:
            cur.execute("SET FOREIGN_KEY_CHECKS=0")
            for t in TABLES:
                cur.execute("SHOW CREATE TABLE `%s`.`%s`" % (BIZ_DB, t))
                ddl = re.sub(r"\s+AUTO_INCREMENT=\d+", "", cur.fetchone()[1])
                cur.execute("DROP TABLE IF EXISTS `%s`.`%s`" % (DB, t))
                cur.execute(ddl)
            cur.execute("SET FOREIGN_KEY_CHECKS=1")
    finally:
        c.close()


def seed_business_data():
    """维表与账号直接复用 gaokao_db 的真实数据，再给考生造 3 个方案"""
    c = conn(SRC_PORT)
    try:
        with c.cursor() as cur:
            cur.execute("SET FOREIGN_KEY_CHECKS=0")
            for t in ["sys_user", "dim_province", "dim_subject", "dim_batch", "dim_school", "dim_major"]:
                cur.execute("INSERT INTO `%s`.`%s` SELECT * FROM `%s`.`%s`" % (DB, t, BIZ_DB, t))
            cur.execute("SET FOREIGN_KEY_CHECKS=1")

            cur.execute("SELECT id FROM `%s`.`sys_user` WHERE username='student' LIMIT 1" % DB)
            user_id = cur.fetchone()[0]
            cur.execute("SELECT id FROM `%s`.`dim_province` WHERE province_name='贵州' LIMIT 1" % DB)
            row = cur.fetchone()
            province_id = row[0] if row else 9
            cur.execute("SELECT id FROM `%s`.`dim_subject` LIMIT 1" % DB)
            subject_id = cur.fetchone()[0]
            cur.execute("SELECT id FROM `%s`.`dim_school` ORDER BY id LIMIT 30" % DB)
            schools = [r[0] for r in cur.fetchall()]
            cur.execute("SELECT id FROM `%s`.`dim_major` ORDER BY id LIMIT 30" % DB)
            majors = [r[0] for r in cur.fetchall()]

            cur.execute(
                "INSERT INTO `%s`.`volunteer_plan`(user_id, plan_no, title, exam_year, province_id, subject_id, score, rank_no, item_count, status) "
                "VALUES(%%s,%%s,%%s,2025,%%s,%%s,580.00,12000,30,1)" % DB,
                (user_id, PLAN_A_NO, "2025 贵州物理类 580 分方案", province_id, subject_id))
            plan_a = cur.lastrowid
            rows = []
            for i in range(1, 31):
                tier = "CHONG" if i <= 10 else ("WEN" if i <= 20 else "BAO")
                rows.append((plan_a, i, tier, schools[i - 1], majors[i - 1], 600 - i * 2, 8000 + i * 400, 25 + i))
            cur.executemany(
                "INSERT INTO `%s`.`volunteer_item`(plan_id, seq_no, tier, school_id, major_id, ref_min_score, ref_min_rank, probability) "
                "VALUES(%%s,%%s,%%s,%%s,%%s,%%s,%%s,%%s)" % DB, rows)
            return plan_a, user_id, province_id, subject_id, schools, majors
    finally:
        c.close()


def add_plan(plan_no, title, item_count, user_id, province_id, subject_id, schools, majors):
    c = conn(SRC_PORT)
    try:
        with c.cursor() as cur:
            cur.execute(
                "INSERT INTO `%s`.`volunteer_plan`(user_id, plan_no, title, exam_year, province_id, subject_id, score, rank_no, item_count, status) "
                "VALUES(%%s,%%s,%%s,2025,%%s,%%s,575.00,13500,%%s,1)" % DB,
                (user_id, plan_no, title, province_id, subject_id, item_count))
            pid = cur.lastrowid
            rows = []
            for i in range(1, item_count + 1):
                tier = "CHONG" if i <= item_count // 3 else ("WEN" if i <= item_count * 2 // 3 else "BAO")
                rows.append((pid, i, tier, schools[i - 1], majors[i - 1], 590 - i * 2, 9000 + i * 400, 30 + i))
            cur.executemany(
                "INSERT INTO `%s`.`volunteer_item`(plan_id, seq_no, tier, school_id, major_id, ref_min_score, ref_min_rank, probability) "
                "VALUES(%%s,%%s,%%s,%%s,%%s,%%s,%%s,%%s)" % DB, rows)
            return pid
    finally:
        c.close()


def snapshot(port):
    """统计方案与明细快照：(方案数, 明细数, 参考分合计, 最大明细id)"""
    r = q(port, "SELECT COUNT(*) FROM %s.volunteer_plan" % DB)
    plans = int(r[0][0])
    r = q(port, "SELECT COUNT(*), ROUND(SUM(ref_min_score),2), MAX(id) FROM %s.volunteer_item" % DB)
    items, s, mx = int(r[0][0]), str(r[0][1]), int(r[0][2])
    return plans, items, s, mx


def import_dump(dump_path):
    q(TGT_PORT, "DROP DATABASE IF EXISTS %s" % DB)
    with open(dump_path, "rb") as fin:
        p = subprocess.run([MYSQL, "-uroot", "-p" + PWD, "-h127.0.0.1", "-P%d" % TGT_PORT,
                            "--default-character-set=utf8mb4"],
                           stdin=fin, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    err = "\n".join(l for l in p.stderr.decode("utf-8", "replace").splitlines() if "Using a password" not in l and l.strip())
    if p.returncode != 0:
        raise RuntimeError("导入备份失败: " + err[:800])


def replay(binlog_full, log_pos, stop_datetime=None):
    stop = ' --stop-datetime="%s"' % stop_datetime if stop_datetime else ""
    cmd = ('"%s" --start-position=%d%s --database=%s --skip-gtids "%s" | "%s" -uroot -p%s -h127.0.0.1 -P%d --default-character-set=utf8mb4'
           ) % (MYSQLBINLOG, log_pos, stop, DB, binlog_full, MYSQL, PWD, TGT_PORT)
    log("    $ " + cmd)
    p = subprocess.run(cmd, shell=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    err = "\n".join(l for l in p.stderr.decode("utf-8", "replace").splitlines()
                    if "Using a password" not in l and l.strip())
    if err:
        log("    [stderr] " + err[:1200])
    if p.returncode != 0:
        raise RuntimeError("binlog 重放失败 rc=%d" % p.returncode)


def main():
    log("=" * 78)
    log("实验五  binlog 时间点恢复(PITR)演练 · 业务表版（志愿方案/明细）   开始时间 " + datetime.datetime.now().strftime("%F %T"))
    log("=" * 78)

    # ---------- 0. 实例准备 ----------
    log("\n[0] 实例准备：源实例 %d（binlog ROW + GTID）、恢复目标实例 %d" % (SRC_PORT, TGT_PORT))
    ensure_instance(SRC_PORT, SRC_DATA, 3, log_bin_name="pitr-bin")
    ensure_instance(TGT_PORT, TGT_DATA, 4)
    r = q(SRC_PORT, "SELECT VERSION(), @@gtid_mode, @@log_bin, @@binlog_format, @@server_id")
    log("    源实例 %d: version=%s gtid_mode=%s log_bin=%s binlog_format=%s server_id=%s" % ((SRC_PORT,) + tuple(str(x) for x in r[0])))
    r = q(TGT_PORT, "SELECT VERSION(), @@port, @@server_id")
    log("    目标实例 %d: version=%s port=%s server_id=%s" % ((TGT_PORT,) + tuple(str(x) for x in r[0])))

    # ---------- 1. 准备演练库（业务表结构 + 真实维表数据） ----------
    log("\n[1] 源实例 %d 准备演练库 pitr_demo（复制 gaokao_db 的志愿业务表结构与维表数据）" % SRC_PORT)
    q(SRC_PORT, "DROP DATABASE IF EXISTS %s" % DB)
    q(SRC_PORT, "CREATE DATABASE %s DEFAULT CHARSET utf8mb4 COLLATE utf8mb4_0900_ai_ci" % DB)
    create_business_tables()
    plan_a, user_id, province_id, subject_id, schools, majors = seed_business_data()
    r = q(SRC_PORT, "SELECT plan_no, title, status, item_count, score, rank_no FROM %s.volunteer_plan" % DB)
    log("    考生方案: " + str(r))
    r = q(SRC_PORT, "SELECT tier, COUNT(*) FROM %s.volunteer_item GROUP BY tier ORDER BY FIELD(tier,'CHONG','WEN','BAO')" % DB)
    log("    方案 A 明细（冲/稳/保）: " + str(r))
    log("    初始快照: " + str(snapshot(SRC_PORT)))

    # ---------- 2. 全量备份 ----------
    log("\n[2] mysqldump 全量备份(--single-transaction --source-data=2)")
    dump_path = os.path.join(WORK, "pitr_full.sql")
    cmd = ('"%s" -uroot -p%s -h127.0.0.1 -P%d --single-transaction --source-data=2 --set-gtid-purged=OFF '
           '--databases %s --add-drop-database --default-character-set=utf8mb4 > "%s"') % (MYSQLDUMP, PWD, SRC_PORT, DB, dump_path)
    run(cmd)
    dump_size = os.path.getsize(dump_path)
    head = io.open(dump_path, encoding="utf-8", errors="replace").read(4000)
    m = re.search(r"SOURCE_LOG_FILE='([^']+)',\s*SOURCE_LOG_POS=(\d+)", head)
    if not m:
        m = re.search(r"MASTER_LOG_FILE='([^']+)',\s*MASTER_LOG_POS=(\d+)", head)
    if not m:
        raise RuntimeError("备份头没找到 binlog 位点")
    log_file, log_pos = m.group(1), int(m.group(2))
    log("    备份文件 %s, %s 字节" % (dump_path, "{:,}".format(dump_size)))
    log("    备份头记录的位点: %s @ %d" % (log_file, log_pos))
    log("    备份头原文: " + [l for l in head.splitlines() if "CHANGE REPLICATION SOURCE" in l or "CHANGE MASTER" in l][0])

    # ---------- 3. 备份后的正常业务（切点之前） ----------
    log("\n[3] 备份后继续业务: 方案 A 提交(status 1->2)，新建方案 B（20 条明细）")
    q(SRC_PORT, "UPDATE %s.volunteer_plan SET status=2 WHERE id=%d" % (DB, plan_a))
    plan_b = add_plan(PLAN_B_NO, "2025 贵州物理类 575 分方案", 20, user_id, province_id, subject_id, schools, majors)
    log("    方案 B id=%d" % plan_b)
    r = q(SRC_PORT, "SELECT id, plan_no, status, item_count FROM %s.volunteer_plan ORDER BY id" % DB)
    log("    方案表: " + str(r))
    r = q(SRC_PORT, "SELECT plan_id, COUNT(*) FROM %s.volunteer_item GROUP BY plan_id ORDER BY plan_id" % DB)
    log("    明细分布(plan_id, 条数): " + str(r))
    expect_plans, expect_items, expect_sum, expect_max = snapshot(SRC_PORT)
    log("    误删前快照(期望恢复到的状态): 方案数=%d 明细数=%d 参考分合计=%s 最大明细id=%d"
        % (expect_plans, expect_items, expect_sum, expect_max))

    # ---------- 4. 切点 ----------
    time.sleep(2)
    t_cut = datetime.datetime.now().replace(microsecond=0)
    log("\n[4] 记录时间点 t_cut = " + t_cut.strftime("%F %T") + "  (恢复将停在这一刻，此时业务已写完、误删尚未发生)")
    time.sleep(2)

    # ---------- 5. 误删 ----------
    log("\n[5] 模拟误操作: DELETE FROM volunteer_item WHERE plan_id=%d（方案 A 的 30 条志愿明细被整批删掉）" % plan_a)
    q(SRC_PORT, "DELETE FROM %s.volunteer_item WHERE plan_id=%d" % (DB, plan_a))
    r = q(SRC_PORT, "SELECT COUNT(*) FROM %s.volunteer_item WHERE plan_id=%d" % (DB, plan_a))
    log("    误删后方案 A 剩余明细: %d 条" % int(r[0][0]))
    r = q(SRC_PORT, "SELECT COUNT(*) FROM %s.volunteer_item" % DB)
    log("    此时源库明细总数=%d (应为 20)" % int(r[0][0]))

    # ---------- 6. 误删后还有正常业务 ----------
    log("\n[6] 误删后继续正常业务: 新建方案 C（15 条明细，切点之后，不应进入恢复结果）")
    plan_c = add_plan(PLAN_C_NO, "2025 贵州物理类 570 分方案", 15, user_id, province_id, subject_id, schools, majors)
    log("    方案 C id=%d" % plan_c)

    # 取 binlog 文件真实路径
    r = q(SRC_PORT, "SELECT @@log_bin_basename")
    binlog_base = r[0][0]
    binlog_full = os.path.join(os.path.dirname(binlog_base), log_file)
    log("    源实例 binlog 文件: " + binlog_full + " (存在=%s)" % os.path.exists(binlog_full))
    if not os.path.exists(binlog_full):
        raise RuntimeError("找不到 binlog 文件: " + binlog_full)

    # ---------- 7. 对照实验：不带时间点直接重放到最新 ----------
    log("\n[7] 对照实验: 导入全备后不加 --stop-datetime，直接重放到最新，会发生什么")
    import_dump(dump_path)
    replay(binlog_full, log_pos, stop_datetime=None)
    r = q(TGT_PORT, "SELECT plan_id, COUNT(*) FROM %s.volunteer_item GROUP BY plan_id ORDER BY plan_id" % DB)
    log("    重放到最新后的明细分布(plan_id, 条数): " + str(r))
    r = q(TGT_PORT, "SELECT COUNT(*) FROM %s.volunteer_item WHERE plan_id=%d" % (DB, plan_a))
    log("    方案 A 明细行数=%d（误删也被重放进来，仍为 0，没救回来）" % int(r[0][0]))
    r = q(TGT_PORT, "SELECT COUNT(*) FROM %s.volunteer_item WHERE plan_id=%d" % (DB, plan_c))
    log("    方案 C 明细行数=%d（切点之后的写入也混进来了）" % int(r[0][0]))
    log("    结论: 必须用 --stop-datetime 停在误删之前，不能直接重放到最新。")

    # ---------- 8. 正式恢复：导全备 + 重放到 t_cut ----------
    log("\n[8] 正式恢复: 重新导入全备 -> mysqlbinlog 从备份位点重放到 t_cut")
    log("  8.1 清掉目标实例上的 pitr_demo，重新导入全量备份")
    import_dump(dump_path)
    r = q(TGT_PORT, "SELECT COUNT(*) FROM %s.volunteer_item" % DB)
    log("    导入备份后(恢复到备份时刻): 明细数=%s（备份时只有方案 A 的 30 条）" % r[0][0])

    log("  8.2 mysqlbinlog 从备份位点重放到 t_cut")
    replay(binlog_full, log_pos, stop_datetime=t_cut.strftime("%Y-%m-%d %H:%M:%S"))

    # ---------- 9. 校验 ----------
    log("\n[9] 校验恢复结果")
    got_plans, got_items, got_sum, got_max = snapshot(TGT_PORT)
    log("    恢复后: 方案数=%d 明细数=%d 参考分合计=%s 最大明细id=%d" % (got_plans, got_items, got_sum, got_max))
    log("    误删前: 方案数=%d 明细数=%d 参考分合计=%s 最大明细id=%d" % (expect_plans, expect_items, expect_sum, expect_max))
    ok_snap = (got_plans == expect_plans and got_items == expect_items and got_sum == expect_sum and got_max == expect_max)
    log("    与误删前快照一致: %s" % ("是" if ok_snap else "否"))

    r = q(TGT_PORT, "SELECT COUNT(*) FROM %s.volunteer_item WHERE plan_id=%d" % (DB, plan_a))
    got_a = int(r[0][0])
    log("    被误删的方案 A 明细已找回: %d / 30" % got_a)
    r = q(TGT_PORT, "SELECT COUNT(*) FROM %s.volunteer_item WHERE plan_id=%d" % (DB, plan_b))
    got_b = int(r[0][0])
    log("    方案 B 明细行数(应为 20): %d" % got_b)
    r = q(TGT_PORT, "SELECT COUNT(*) FROM %s.volunteer_item WHERE plan_id=%d" % (DB, plan_c))
    got_c = int(r[0][0])
    log("    切点之后的方案 C 明细行数(应为 0): %d" % got_c)
    r = q(TGT_PORT, "SELECT COUNT(*) FROM %s.volunteer_plan WHERE plan_no='%s'" % (DB, PLAN_C_NO))
    got_c_plan = int(r[0][0])
    log("    切点之后的方案 C 主表行数(应为 0): %d" % got_c_plan)

    r = q(TGT_PORT, "SELECT plan_no, status, item_count FROM %s.volunteer_plan ORDER BY id" % DB)
    log("    恢复后方案表: " + str(r))
    r = q(TGT_PORT, "SELECT plan_id, COUNT(*) FROM %s.volunteer_item GROUP BY plan_id ORDER BY plan_id" % DB)
    log("    恢复后明细分布(plan_id, 条数): " + str(r))

    r = q(TGT_PORT, "SELECT seq_no, tier, school_id, major_id, ref_min_score, probability FROM %s.volunteer_item WHERE plan_id=%d AND seq_no IN (1,10,20,30) ORDER BY seq_no" % (DB, plan_a))
    log("    抽样核对方案 A 的第 1/10/20/30 条志愿:")
    for row in r:
        log("      seq_no=%s tier=%s school_id=%s major_id=%s ref_min_score=%s probability=%s" % tuple(row))
    r = q(TGT_PORT, "CHECKSUM TABLE %s.volunteer_item, %s.volunteer_plan" % (DB, DB))
    log("    恢复库表校验和: " + str(r))

    ok = ok_snap and got_a == 30 and got_b == 20 and got_c == 0 and got_c_plan == 0
    log("\n" + "=" * 78)
    if ok:
        log("演练结论: 恢复后的方案数/明细数/参考分合计/最大 id 与误删前完全一致，方案 A 被误删的 30 条志愿明细全部找回（30/30），方案 B 的 20 条保留，切点之后的方案 C 15 条 0 混入。")
    else:
        log("演练结论: 校验未通过，需要排查。")
    log("输出文件: " + OUT)
    log("完成时间 " + datetime.datetime.now().strftime("%F %T"))
    log("=" * 78)

    with io.open(OUT, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(log_lines) + "\n")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
