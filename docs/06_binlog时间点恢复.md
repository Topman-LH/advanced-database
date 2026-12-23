# binlog 时间点恢复（PITR）演练

演练脚本：`tools/lab/lab02_pitr.py`　原始输出：`tools/lab/out/pitr.txt`
演练时间：2026-12-22 16:27:51 至 16:28:17（脚本耗时 26 秒）
环境：MySQL 8.0.29

| 实例 | 端口 | datadir | server_id | 角色 |
|---|---|---|---|---|
| 源实例 | 3308 | `_runtime/pitr_data` | 3 | binlog ROW + GTID，无库过滤，含 `gaokao_db` 全量副本；演练库 `pitr_demo` 建在这里 |
| 恢复目标 | 3309 | `_runtime/pitr_restore_data` | 4 | 专门用来导入备份、重放 binlog、做恢复校验 |

3306 应用主库和 3307 从库都不参与本次演练（3306 的 `my.ini` 带 `binlog-do-db=test`，`gaokao_db` 的 DML 不进 binlog，本来也不能当演练源）。

## 一、演练场景：误删一个方案的全部志愿明细

演练库 `pitr_demo` 不是自造的示例表，而是从同实例 `gaokao_db` 原样复制业务表的 DDL 和真实维表数据：

- 结构：`sys_user`、`dim_province`、`dim_subject`、`dim_batch`、`dim_school`、`dim_major`、`volunteer_plan`、`volunteer_item` 共 8 张表（`SHOW CREATE TABLE gaokao_db.x` 直接复制，去掉 `AUTO_INCREMENT` 计数）。
- 数据：`sys_user` 与 5 张维表用 `INSERT ... SELECT` 从 `gaokao_db` 搬真实数据（`dim_school` 3,251 所、`dim_major` 36,885 个），志愿方案与明细由脚本按真实字段造。

故事线：

1. 考生方案 A（`PL20261222PITR01`，2025 贵州物理类 580 分）有 30 条志愿明细，冲 10 / 稳 10 / 保 10。
2. 全量备份。
3. 备份之后考生提交了方案 A（`status` 1→2），又新建方案 B（`PL20261222PITR02`，20 条明细）。
4. 记切点 `t_cut`。
5. 有人误执行 `DELETE FROM volunteer_item WHERE plan_id = 方案A`，30 条明细整批没了。
6. 误删之后考生又新建了方案 C（`PL20261222PITR03`，15 条明细）。

恢复目标：回到误删前——方案 A 的 30 条要回来、方案 B 的 20 条要在，误删之后才产生的方案 C 一条都不能进来。

## 二、演练步骤与实测结果

### 1. 准备演练库

初始快照（方案数, 明细数, 参考分合计, 最大明细 id）= **1, 30, 17070.00, 30**。

### 2. 全量备份并记录位点

```bash
mysqldump -uroot -p123456 -h127.0.0.1 -P3308 --single-transaction --source-data=2 \
  --set-gtid-purged=OFF --databases pitr_demo --add-drop-database --default-character-set=utf8mb4 \
  > tools/lab/out/_pitr_work/pitr_full.sql
```

- 备份文件 **4,514,920 字节**
- 备份头原文：

```
-- CHANGE MASTER TO MASTER_LOG_FILE='pitr-bin.000001', MASTER_LOG_POS=435596061;
```

- 位点：**`pitr-bin.000001 @ 435596061`**

`--source-data=2` 把位点以注释形式写进备份头。MySQL 8.0.29 的 mysqldump 写出来的仍是 `CHANGE MASTER TO MASTER_LOG_FILE=…, MASTER_LOG_POS=…` 这句旧语法（`CHANGE REPLICATION SOURCE TO` 的等价旧写法），解析位点时按这句取即可。`--single-transaction` 保证 InnoDB 表的一致性快照，不锁表。

### 3. 备份后的正常业务（切点之前）

方案 A 提交（`status=2`），新建方案 B（id=2，20 条明细）。此时方案表 2 行、明细 50 行，分布 `(1,30) (2,20)`。

误删前快照（期望恢复到的状态）= **2, 50, 28450.00, 50**。

### 4. 记录恢复时间点

```
t_cut = 2026-12-22 16:28:00
```

写入完成后等了 2 秒才取 `t_cut`，因为 `mysqlbinlog --stop-datetime` 只精确到秒，切点和误删如果落在同一秒里，误删会被一起重放进来。

### 5. 模拟误操作

```sql
DELETE FROM volunteer_item WHERE plan_id = 1;   -- 方案 A 的 30 条志愿明细
```

误删后方案 A 明细 0 条，源库明细总数 20 条（只剩方案 B 的）。

### 6. 误删后继续写入

新建方案 C（id=3，15 条明细）。这 15 条和方案 C 的主表行都在 `t_cut` 之后，恢复后不应该存在。

### 7. 对照实验：不加时间点直接重放到最新

在 3309 上导入全量备份后，把 `--stop-datetime` 去掉，从备份位点一直重放到 binlog 末尾：

```bash
mysqlbinlog --start-position=435596061 --database=pitr_demo --skip-gtids \
  "D:\ClassE\gaokao-db-delivery\_runtime\pitr_data\pitr-bin.000001" \
  | mysql -uroot -p123456 -h127.0.0.1 -P3309 --default-character-set=utf8mb4
```

结果明细分布 `(2,20) (3,15)`：**方案 A 仍是 0 条**（DELETE 也被重放了），**方案 C 的 15 条混了进来**。说明 `mysqlbinlog` 只是按顺序回放事件，不会判断哪条是误操作，必须用时间点或位点卡住边界。

### 8. 正式恢复：导全备 + 重放到 t_cut

先清掉 3309 上的 `pitr_demo`，重新导入全量备份（此时明细数 = 30，只有方案 A），再从备份位点重放到切点：

```bash
mysqlbinlog --start-position=435596061 --stop-datetime="2026-12-22 16:28:00" \
  --database=pitr_demo --skip-gtids \
  "D:\ClassE\gaokao-db-delivery\_runtime\pitr_data\pitr-bin.000001" \
  | mysql -uroot -p123456 -h127.0.0.1 -P3309 --default-character-set=utf8mb4
```

几个参数的作用：

| 参数 | 作用 |
|---|---|
| `--start-position=435596061` | 从备份头记录的位点开始读，避免把备份里已有的数据再执行一遍 |
| `--stop-datetime="2026-12-22 16:28:00"` | 只重放到 `t_cut`，误删和之后的方案 C 都不执行 |
| `--database=pitr_demo` | 只保留该库的事件（3308 的 binlog 里还有 `gaokao_db` 的导入数据，靠它过滤掉） |
| `--skip-gtids` | 重放时跳过 GTID 赋值，避免已执行过的事务被当成重复事务跳过 |

### 9. 校验

| 指标 | 误删前 | 恢复后 | 一致 |
|---|---|---|---|
| 方案数 | 2 | 2 | 是 |
| 明细数 | 50 | 50 | 是 |
| 参考分合计 | 28,450.00 | 28,450.00 | 是 |
| 最大明细 id | 50 | 50 | 是 |
| 方案 A 明细（被误删的 30 条） | 30 | **30 / 30 找回** | 是 |
| 方案 B 明细 | 20 | 20 | 是 |
| 方案 C 明细（切点之后） | 15 | **0** | 未混入 |
| 方案 C 主表行（切点之后） | 1 | **0** | 未混入 |

恢复后方案表 `(PL20261222PITR01, 2, 30) (PL20261222PITR02, 1, 20)`——方案 A 的提交（`status=2`）也一起重放回来了。

抽样核对方案 A 的第 1 / 10 / 20 / 30 条志愿：

```
seq_no=1   tier=CHONG  school_id=1    major_id=1   ref_min_score=598.00 probability=26.00
seq_no=10  tier=CHONG  school_id=35   major_id=10  ref_min_score=580.00 probability=35.00
seq_no=20  tier=WEN    school_id=107  major_id=20  ref_min_score=560.00 probability=45.00
seq_no=30  tier=BAO    school_id=165  major_id=30  ref_min_score=540.00 probability=55.00
```

恢复库校验和：`pitr_demo.volunteer_item` = 248118579，`pitr_demo.volunteer_plan` = 1091849200。

## 三、时间线

```
16:27:51  演练开始：3308 建 pitr_demo（业务表 DDL + 真实维表数据），方案 A 30 条
   |      mysqldump 全备 4,514,920 字节，位点 pitr-bin.000001 @ 435596061
   |      方案 A 提交(status=2)，新建方案 B（20 条）→ 2 方案 / 50 明细 / 28,450.00
   |      --- t_cut = 16:28:00（恢复停在这里）---
   |      DELETE 方案 A 全部明细（30 条）→ 方案 A 0 条
   |      新建方案 C（15 条）
   |      3309 对照：不加 --stop-datetime 重放到最新 → A 0 条、C 15 条混入
   |      3309 正式：导全备 + 重放到 t_cut → 2 方案 / 50 明细，A 30/30、B 20、C 0
16:28:17  演练结束
```

## 四、迁移到真实库时的注意点

1. 备份要带 `--source-data=2` 或手工记下 `SHOW BINARY LOG STATUS` 的 File 和 Position，否则没有起点。
2. binlog 不能提前清理。本次 `pitr-bin.000001` 在 `_runtime/pitr_data/`，如果执行过 `PURGE BINARY LOGS` 而备份所需位点已被清掉，就无法重放。
3. 时间点与位点二选一即可，位点更精确、不受时区影响。`--stop-datetime` 按会话时区解释，跨时区要留意。
4. 重放前一定要先把目标实例上同名库清掉再导全备，否则备份里的 `DROP TABLE` / 残留数据会干扰结果。
5. 生产上恢复后要检查 GTID 集合再决定是否重新接复制；本演练的目标实例 3309 是独立实例，恢复完不复用。

## 五、复现

```bash
C:/Users/罗佳昊/.workbuddy/binaries/python/versions/3.13.12/python.exe tools/lab/lab02_pitr.py
```

脚本会自动确保 3308 / 3309 在跑（数据目录为空时 `mysqld --initialize-insecure` 初始化），然后执行上述 1–9 步，并把完整输出写到 `tools/lab/out/pitr.txt`。演练只动 3308 / 3309 两个独立实例，不碰 3306 主库和 3307 从库。
