# -*- coding: utf-8 -*-
"""
实验四 事务隔离级别与并发问题复现（真实执行，输出即证据）

覆盖：
  A 脏读：READ UNCOMMITTED 能看到未提交数据，REPEATABLE READ 看不到
  B 不可重复读：READ COMMITTED 同一事务两次读不一致，RR 两次读一致
  C 幻读：RR 快照读防幻读；当前读（FOR UPDATE）能看到新插入行
  D MVCC：同一事务快照读保持不变、当前读看到最新提交
  E 间隙锁：RR 下范围 FOR UPDATE 锁住间隙，另一事务插入落入间隙被阻塞至超时
  F 死锁：两事务交叉更新 1→2 / 2→1 触发 1213，InnoDB 自动回滚牺牲者
  G 死锁消除：按主键升序加锁不再死锁
  H 乐观锁：version 条件更新，并发下只有一个成功
"""
import datetime, os, threading, time, sys
import pymysql

_HERE = os.path.dirname(os.path.abspath(__file__))
_OUT_DIR = os.path.join(_HERE, "out")
os.makedirs(_OUT_DIR, exist_ok=True)
OUT = os.path.join(_OUT_DIR, "txn.txt")
CFG = dict(host="127.0.0.1", port=3306, user="root", password="123456", charset="utf8mb4", autocommit=False)
CFG_AUTO = dict(CFG, autocommit=True)

lines = []
def log(msg=""):
    s = str(msg)
    lines.append(s)
    print(s)

def conn(auto=False):
    c = pymysql.connect(**(CFG_AUTO if auto else CFG))
    c.select_db("lab_txn")
    return c

def q(c, sql, args=None):
    with c.cursor() as cur:
        cur.execute(sql, args)
        try:
            return cur.fetchall()
        except Exception:
            return None

def scalar(c, sql):
    r = q(c, sql)
    return r[0][0] if r else None

def setup():
    c = pymysql.connect(host="127.0.0.1", port=3306, user="root", password="123456", charset="utf8mb4", autocommit=True)
    q(c, "DROP DATABASE IF EXISTS lab_txn")
    q(c, "CREATE DATABASE lab_txn DEFAULT CHARSET utf8mb4")
    c.select_db("lab_txn")
    q(c, """CREATE TABLE account (
            id INT PRIMARY KEY, name VARCHAR(32), balance DECIMAL(10,2) NOT NULL,
            version INT NOT NULL DEFAULT 0) ENGINE=InnoDB""")
    q(c, "INSERT INTO account VALUES (1,'甲',1000,0),(2,'乙',1000,0),(3,'丙',1000,0)")
    q(c, """CREATE TABLE t_order (
            id INT PRIMARY KEY AUTO_INCREMENT, user_id INT NOT NULL, amount DECIMAL(10,2),
            KEY idx_user (user_id)) ENGINE=InnoDB""")
    q(c, "INSERT INTO t_order(user_id, amount) VALUES (10,100),(20,200),(30,300)")
    q(c, "CREATE TABLE dlock (id INT PRIMARY KEY, v INT NOT NULL) ENGINE=InnoDB")
    q(c, "INSERT INTO dlock VALUES (1,0),(2,0)")
    q(c, "ANALYZE TABLE account, t_order, dlock")
    c.close()

def sec(title):
    log("\n" + "=" * 76)
    log(title)
    log("=" * 76)

# ---------------- A 脏读 ----------------
def test_dirty():
    sec("A 脏读：READ UNCOMMITTED vs REPEATABLE READ（查的是 account 表新插入的一条）")
    s1 = conn(); s2rr = conn(); s2ru = conn()
    q(s1, "SET SESSION TRANSACTION ISOLATION LEVEL REPEATABLE READ")
    q(s1, "BEGIN")
    q(s1, "INSERT INTO account VALUES (90,'未提交',777.00,0)")
    log("  S1 RR 事务内 INSERT 一条未提交余额 777 的记录")
    v_rr = scalar(s2rr, "SELECT balance FROM account WHERE id=90")
    log("  S2(REPEATABLE READ) 查询 id=90 余额 -> %s（看不到，防脏读）" % v_rr)
    q(s2ru, "SET SESSION TRANSACTION ISOLATION LEVEL READ UNCOMMITTED")
    v_ru = scalar(s2ru, "SELECT balance FROM account WHERE id=90")
    log("  S2(READ UNCOMMITTED) 查询 id=90 余额 -> %s（看到未提交数据，就是脏读）" % v_ru)
    q(s1, "ROLLBACK")
    log("  S1 回滚后，READ UNCOMMITTED 会话再查 id=90 -> %s" % scalar(s2ru, "SELECT balance FROM account WHERE id=90"))
    s1.close(); s2rr.close(); s2ru.close()

# ---------------- B 不可重复读 ----------------
def test_non_repeatable():
    sec("B 不可重复读：READ COMMITTED 同一事务两次读不一样，RR 一致")
    for level in ("REPEATABLE READ", "READ COMMITTED"):
        s1 = conn(); s2 = conn()
        q(s2, "SET SESSION TRANSACTION ISOLATION LEVEL " + level)
        q(s2, "BEGIN")
        v1 = scalar(s2, "SELECT balance FROM account WHERE id=1")
        q(s1, "BEGIN"); q(s1, "UPDATE account SET balance = balance + 100 WHERE id=1"); q(s1, "COMMIT")
        actual = scalar(s1, "SELECT balance FROM account WHERE id=1")
        v2 = scalar(s2, "SELECT balance FROM account WHERE id=1")
        q(s2, "COMMIT")
        log("  [%s] S2 第一次读 id=1 -> %s；S1 改成 %s 并提交；S2 第二次读 -> %s  => %s" % (
            level, v1, actual, v2, "两次一致(可重复读)" if v1 == v2 else "两次不一致(不可重复读)"))
        s1.close(); s2.close()
    # 复位
    c = conn(auto=True); q(c, "UPDATE account SET balance=1000 WHERE id=1"); c.close()

# ---------------- C 幻读 ----------------
def test_phantom():
    sec("C 幻读：RR 快照读看不到新行，当前读(FOR UPDATE)能看到新插入行")
    s1 = conn(); s2 = conn()
    q(s2, "SET SESSION TRANSACTION ISOLATION LEVEL REPEATABLE READ")
    q(s2, "BEGIN")
    n1 = scalar(s2, "SELECT COUNT(*) FROM t_order WHERE user_id=25")
    log("  S2 RR 第一次查 user_id=25 的行数 -> %d" % n1)
    q(s1, "BEGIN"); q(s1, "INSERT INTO t_order(user_id, amount) VALUES (25, 250)"); q(s1, "COMMIT")
    n2 = scalar(s2, "SELECT COUNT(*) FROM t_order WHERE user_id=25")
    log("  S1 插入 user_id=25 并提交；S2 快照读再查 -> %d（快照读仍看不到，MVCC 挡住幻读）" % n2)
    n3 = scalar(s2, "SELECT COUNT(*) FROM t_order WHERE user_id=25 FOR UPDATE")
    log("  S2 当前读 FOR UPDATE 查 -> %d（当前读看最新版本，新行出现）" % n3)
    n4 = scalar(s2, "SELECT COUNT(*) FROM t_order WHERE user_id=25")
    log("  S2 再快照读 -> %d（同一事务快照读依旧不变）" % n4)
    q(s2, "ROLLBACK")
    c = conn(auto=True); q(c, "DELETE FROM t_order WHERE user_id=25"); c.close()
    s1.close(); s2.close()

# ---------------- D MVCC ----------------
def test_mvcc():
    sec("D MVCC：快照读 / 当前读 / ReadView 行为")
    s1 = conn(); s2 = conn()
    q(s2, "SET SESSION TRANSACTION ISOLATION LEVEL REPEATABLE READ")
    q(s2, "BEGIN")
    a = scalar(s2, "SELECT balance FROM account WHERE id=2")
    q(s1, "BEGIN"); q(s1, "UPDATE account SET balance = 1200 WHERE id=2"); q(s1, "COMMIT")
    b = scalar(s2, "SELECT balance FROM account WHERE id=2")
    c_ = scalar(s2, "SELECT balance FROM account WHERE id=2 FOR SHARE")
    log("  S2 事务开始后第一次快照读余额 -> %s" % a)
    log("  S1 把余额改成 1200 并提交（trx_id 变化）")
    log("  S2 第二次快照读 -> %s（ReadView 第一次 SELECT 时生成，之后未见的新版本不可见）" % b)
    log("  S2 当前读 FOR SHARE -> %s（当前读读最新已提交版本）" % c_)
    q(s2, "COMMIT")
    d = scalar(s2, "SELECT balance FROM account WHERE id=2") if False else None
    q(s2, "BEGIN")
    log("  S2 提交后新开事务再快照读 -> %s（新 ReadView 看到 1200）" % scalar(s2, "SELECT balance FROM account WHERE id=2"))
    q(s2, "ROLLBACK")
    c = conn(auto=True); q(c, "UPDATE account SET balance=1000 WHERE id=2"); c.close()
    s1.close(); s2.close()

# ---------------- E 间隙锁 ----------------
def test_gap():
    sec("E 间隙锁：RR 下 SELECT ... FOR UPDATE 范围锁住 (10,20) 间隙，插入落入间隙阻塞")
    s1 = conn(); s2 = conn()
    q(s1, "SET SESSION TRANSACTION ISOLATION LEVEL REPEATABLE READ")
    q(s2, "SET SESSION TRANSACTION ISOLATION LEVEL REPEATABLE READ")
    q(s1, "BEGIN")
    r = q(s1, "SELECT id, user_id FROM t_order WHERE user_id BETWEEN 10 AND 20 FOR UPDATE")
    log("  S1 RR BEGIN；锁定范围 user_id BETWEEN 10 AND 20 FOR UPDATE，命中行: %s" % [tuple(x) for x in r])
    q(s2, "SET SESSION innodb_lock_wait_timeout = 3")
    q(s2, "BEGIN")
    t0 = time.time()
    try:
        q(s2, "INSERT INTO t_order(user_id, amount) VALUES (15, 150)")
        log("  S2 插入 user_id=15 成功（没被锁，预期外）")
    except pymysql.MySQLError as e:
        log("  S2 插入 user_id=15 被阻塞 %.1fs 后报错: (%s) %s" % (time.time() - t0, e.args[0], e.args[1]))
    q(s2, "ROLLBACK")
    q(s2, "BEGIN")
    t1 = time.time()
    try:
        q(s2, "INSERT INTO t_order(user_id, amount) VALUES (40, 400)")
        dt = time.time() - t1
        log("  S2 插入 user_id=40（在锁范围外）直接成功，耗时 %.2fs" % dt)
    except pymysql.MySQLError as e:
        log("  S2 插入 user_id=40 竟然失败: %s" % str(e))
    q(s2, "ROLLBACK")
    q(s1, "ROLLBACK")
    q(s2, "BEGIN")
    q(s2, "INSERT INTO t_order(user_id, amount) VALUES (15, 150)")
    log("  S1 回滚释放锁后，S2 再插入 user_id=15 -> 成功")
    q(s2, "ROLLBACK")
    c = conn(auto=True); q(c, "DELETE FROM t_order WHERE user_id=15 OR user_id=40"); c.close()
    s1.close(); s2.close()

# ---------------- F 死锁 ----------------
def test_deadlock():
    sec("F 死锁复现：S1 先更新 id=1 再要 id=2，S2 先更新 id=2 再要 id=1")
    s1 = conn(); s2 = conn()
    q(s1, "BEGIN"); q(s1, "UPDATE dlock SET v=v+1 WHERE id=1")
    log("  S1 BEGIN; UPDATE dlock SET v=v+1 WHERE id=1（持有 id=1 行锁）")
    q(s2, "BEGIN"); q(s2, "UPDATE dlock SET v=v+1 WHERE id=2")
    log("  S2 BEGIN; UPDATE dlock SET v=v+1 WHERE id=2（持有 id=2 行锁）")
    res = {}
    def s1_second():
        try:
            q(s1, "UPDATE dlock SET v=v+1 WHERE id=2")
            res["s1"] = "成功"
        except pymysql.MySQLError as e:
            res["s1"] = "(%s) %s" % (e.args[0], e.args[1])
    t = threading.Thread(target=s1_second); t.start()
    time.sleep(0.5)
    log("  S1 请求 id=2 -> 阻塞等待；S2 此时请求 id=1 ...")
    t0 = time.time()
    try:
        q(s2, "UPDATE dlock SET v=v+1 WHERE id=1")
        log("  S2 更新 id=1 成功")
    except pymysql.MySQLError as e:
        res["s2"] = "(%s) %s" % (e.args[0], e.args[1])
        log("  S2 更新 id=1 报错: %s" % res["s2"])
    t.join(timeout=10)
    log("  S1 第二次更新结果: %s" % res.get("s1"))
    log("  耗时 %.2fs（InnoDB 死锁检测立即发现环路，不等锁超时）" % (time.time() - t0))
    try: q(s1, "ROLLBACK")
    except Exception: pass
    try: q(s2, "ROLLBACK")
    except Exception: pass
    s1.close(); s2.close()

    c = conn(auto=True)
    st = q(c, "SHOW ENGINE INNODB STATUS")
    txt = st[0][2] if st else ""
    i = txt.find("LATEST DETECTED DEADLOCK")
    if i >= 0:
        seg = txt[i:i + 1800]
        keep = []
        for l in seg.splitlines()[:34]:
            if l.strip():
                keep.append("    " + l)
        log("  SHOW ENGINE INNODB STATUS 最新死锁片段:")
        log("\n".join(keep))
    c.close()

# ---------------- G 消除死锁 ----------------
def test_no_deadlock():
    sec("G 死锁消除：两事务按相同顺序（主键升序）加锁")
    s1 = conn(); s2 = conn()
    q(s1, "BEGIN"); q(s1, "UPDATE dlock SET v=v+1 WHERE id=1")
    q(s2, "BEGIN")
    res = {}
    def s2_second():
        t0 = time.time()
        try:
            q(s2, "UPDATE dlock SET v=v+1 WHERE id=1")
            res["s2"] = "成功，等待 %.2fs" % (time.time() - t0)
            q(s2, "UPDATE dlock SET v=v+1 WHERE id=2")
        except pymysql.MySQLError as e:
            res["s2"] = "(%s) %s" % (e.args[0], e.args[1])
    t = threading.Thread(target=s2_second); t.start()
    time.sleep(1.0)
    log("  S1 持有 id=1，S2 也先请求 id=1 -> 有序排队等待")
    q(s1, "UPDATE dlock SET v=v+1 WHERE id=2")
    q(s1, "COMMIT")
    t.join(timeout=10)
    log("  S1 继续更新 id=2 并提交；S2 结果: %s" % res.get("s2"))
    q(s2, "ROLLBACK")
    s1.close(); s2.close()

# ---------------- H 乐观锁 ----------------
def test_optimistic():
    sec("H 乐观锁：UPDATE ... WHERE id=1 AND version=0 并发只有一个成功")
    s1 = conn(); s2 = conn()
    q(s1, "BEGIN"); q(s2, "BEGIN")
    v = q(s1, "SELECT balance, version FROM account WHERE id=1")[0]
    log("  S1、S2 同时读到: balance=%s version=%s" % (v[0], v[1]))
    with s1.cursor() as cur:
        n1 = cur.execute("UPDATE account SET balance=balance-100, version=version+1 WHERE id=1 AND version=%s", (v[1],))
    q(s1, "COMMIT")
    with s2.cursor() as cur:
        n2 = cur.execute("UPDATE account SET balance=balance-200, version=version+1 WHERE id=1 AND version=%s", (v[1],))
    q(s2, "ROLLBACK")
    log("  S1 扣 100 并提交，affected_rows=%d" % n1)
    log("  S2 想按旧 version 扣 200，affected_rows=%d -> %s" % (n2, "更新失败，业务层应重读重试或提示冲突" if n2 == 0 else "竟然更新成功"))
    log("  最终余额: %s（只算了 S1 的 100）" % scalar(s1, "SELECT balance FROM account WHERE id=1"))
    s1.close(); s2.close()

def main():
    log("=" * 76)
    log("实验四 事务隔离级别与并发问题复现   开始 " + datetime.datetime.now().strftime("%F %T"))
    log("MySQL 默认隔离级别: " + scalar(pymysql.connect(**CFG_AUTO), "SELECT @@transaction_isolation"))
    log("=" * 76)
    setup()
    test_dirty()
    test_non_repeatable()
    test_phantom()
    test_mvcc()
    test_gap()
    test_deadlock()
    test_no_deadlock()
    test_optimistic()
    log("\n完成 " + datetime.datetime.now().strftime("%F %T"))
    with open(OUT, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")

if __name__ == "__main__":
    main()
