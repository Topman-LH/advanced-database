# -*- coding: utf-8 -*-
"""本地 MySQL 实验实例公共工具：定位 bin、拉起独立 mysqld 实例、统一 root 密码。

实例布局（都在交付目录同级的 _runtime 下，不进交付包）：
  3306 主库（Windows 服务 MySQL80，应用读写）—— 本工具不碰
  3308 演练/复制源实例（datadir=_runtime/pitr_data，server_id=3，binlog ROW + GTID，含全量 gaokao_db 副本）
  3309 PITR 恢复目标实例（datadir=_runtime/pitr_restore_data，server_id=4）
  3307 只读从库（datadir=_runtime/replica_data，server_id=2，从 3308 复制）
"""
import os, re, time, socket, subprocess
import pymysql

PWD = "123456"


def mysql_bin():
    env = os.environ.get("MYSQL_BIN")
    if env and os.path.isfile(os.path.join(env, "mysql.exe")):
        return env
    cand = []
    root = r"C:\Program Files\MySQL"
    if os.path.isdir(root):
        for name in os.listdir(root):
            b = os.path.join(root, name, "bin")
            if all(os.path.isfile(os.path.join(b, f)) for f in ("mysql.exe", "mysqldump.exe", "mysqlbinlog.exe", "mysqld.exe")):
                cand.append(([int(x) for x in re.findall(r"\d+", name)] or [0], b))
    if not cand:
        raise SystemExit("找不到 MySQL 客户端（mysql/mysqldump/mysqlbinlog/mysqld），请设置环境变量 MYSQL_BIN 指向 bin 目录")
    return sorted(cand)[-1][1]


BIN = mysql_bin()
MYSQL = os.path.join(BIN, "mysql.exe")
MYSQLDUMP = os.path.join(BIN, "mysqldump.exe")
MYSQLBINLOG = os.path.join(BIN, "mysqlbinlog.exe")
MYSQLD = os.path.join(BIN, "mysqld.exe")
BASEDIR = os.path.dirname(BIN)

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.path.dirname(os.path.dirname(HERE))
RUNTIME = os.environ.get("GAOKAO_RUNTIME") or os.path.join(os.path.dirname(PROJECT), "_runtime")

SRC_PORT = 3308
SRC_DATA = os.environ.get("PITR_DATA") or os.path.join(RUNTIME, "pitr_data")
TGT_PORT = 3309
TGT_DATA = os.environ.get("PITR_TGT_DATA") or os.path.join(RUNTIME, "pitr_restore_data")
REPL_PORT = 3307
REPL_DATA = os.environ.get("REPLICA_DATA") or os.path.join(RUNTIME, "replica_data")


def port_open(port):
    s = socket.socket()
    s.settimeout(0.5)
    try:
        return s.connect_ex(("127.0.0.1", port)) == 0
    finally:
        s.close()


def conn(port, pwd=PWD, db=None, autocommit=True):
    return pymysql.connect(host="127.0.0.1", port=port, user="root", password=pwd or "", database=db,
                           charset="utf8mb4", autocommit=autocommit)


def q(port, sql, pwd=PWD, db=None):
    c = conn(port, pwd, db)
    try:
        with c.cursor() as cur:
            cur.execute(sql)
            try:
                return cur.fetchall()
            except Exception:
                return None
    finally:
        c.close()


def ensure_instance(port, datadir, server_id, log_bin_name=None, extra_args=None, wait=120):
    """端口没监听就初始化（如需）并拉起一个独立 mysqld 实例；root 密码统一为 123456。"""
    if port_open(port):
        return False
    os.makedirs(datadir, exist_ok=True)
    if not os.path.isdir(os.path.join(datadir, "mysql")):
        print("    [%d] 数据目录为空，mysqld --initialize-insecure 初始化 %s" % (port, datadir), flush=True)
        p = subprocess.run([MYSQLD, "--no-defaults", "--basedir=" + BASEDIR, "--datadir=" + datadir,
                            "--initialize-insecure", "--console"],
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if p.returncode != 0:
            raise RuntimeError("[%d] 初始化失败: %s" % (port, p.stderr.decode("utf-8", "replace")[-800:]))
    args = [MYSQLD, "--no-defaults", "--basedir=" + BASEDIR, "--datadir=" + datadir,
            "--port=%d" % port, "--server-id=%d" % server_id,
            "--mysqlx=OFF", "--bind-address=127.0.0.1", "--console"]
    if log_bin_name:
        args += ["--log-bin=" + log_bin_name, "--gtid-mode=ON", "--enforce-gtid-consistency=ON"]
    if extra_args:
        args += list(extra_args)
    print("    [%d] 启动独立实例（datadir=%s）..." % (port, datadir), flush=True)
    logf = open(os.path.join(RUNTIME, "mysqld_%d.log" % port), "ab")
    flags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) | getattr(subprocess, "DETACHED_PROCESS", 0)
    subprocess.Popen(args, stdout=logf, stderr=logf, creationflags=flags)
    for _ in range(wait):
        if port_open(port):
            break
        time.sleep(1)
    else:
        raise RuntimeError("[%d] 实例 %d 秒内没有起来，见 %s" % (port, wait, os.path.join(RUNTIME, "mysqld_%d.log" % port)))
    # 首次初始化 root 无密码：设成 123456，并允许 127.0.0.1 TCP 登录
    try:
        c = pymysql.connect(host="127.0.0.1", port=port, user="root", password="", charset="utf8mb4", autocommit=True)
        with c.cursor() as cur:
            cur.execute("ALTER USER 'root'@'localhost' IDENTIFIED BY '%s'" % PWD)
            cur.execute("CREATE USER IF NOT EXISTS 'root'@'127.0.0.1' IDENTIFIED BY '%s'" % PWD)
            cur.execute("GRANT ALL PRIVILEGES ON *.* TO 'root'@'127.0.0.1' WITH GRANT OPTION")
            cur.execute("FLUSH PRIVILEGES")
        c.close()
    except Exception:
        pass
    return True
