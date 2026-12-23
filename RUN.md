# 运行说明（Windows）

这套系统的主体是「一份 MySQL 库 + 一个 Spring Boot 程序」。数据库已经导出为 `gaokao_db.sql`（含表结构、全部数据、视图、触发器、函数、存储过程、知识库表与数据），导入即可运行；源码与实验脚本在各自目录，按需使用。

## 一、需要什么

| 软件 | 版本 | 是否必需 | 说明 |
|---|---|---|---|
| JDK | 8 或更高 | 必需 | jar 用 1.8 编译，17 也可运行 |
| MySQL | 8.0 或更高（本项目用 8.0.29） | 必需 | 3306 端口，库名 `gaokao_db`，账号 `root` 密码 `123456` |
| Redis | 5 以上（交付包 `tools/redis` 已带 5.0.14.1 绿色版） | 建议启用 | 6379；不装也能跑，缓存异常自动回落 MySQL |
| 浏览器 | Chrome / Edge | 必需 | 前端原生 JS + ECharts |
| Python 3 | 3.8+，带 `pymysql` | 可选 | 只有复跑 `tools/lab/*.py` 实验脚本时才需要 |

交付包内容：

```
gaokao-db-delivery/
├── README.md                     项目说明、业务闭环、接口、已知边界
├── RUN.md                        本文件
├── gaokao_db.sql                 全量导出（约 650 MB，含结构、数据、对象、知识库）
├── gaokao-db-1.0.0.jar           可直接运行的 Spring Boot 程序
├── backend/                      源码（src + pom.xml）
├── sql/                          01–15 建表、导入、去重、对象、字典、业务账号、AI 表、验收 SQL
├── etl/                          清洗入库与知识库构建脚本
├── tools/                        核查、截图、基准脚本；tools/lab/ 实验脚本与 out/ 原始输出；tools/redis/ 绿色版 Redis
└── docs/                         01–14 文档、ER 图、架构图
```

## 二、导入数据库（约 5–10 分钟）

把 `gaokao_db.sql` 放在任意目录，命令行执行：

```bat
mysql -uroot -p123456 --default-character-set=utf8mb4 < gaokao_db.sql
```

脚本内含 `DROP DATABASE IF EXISTS gaokao_db`、`CREATE DATABASE`、`USE`，同名旧库会被覆盖。导入前若担心包大小或超时，先在 MySQL 里执行：

```sql
SET GLOBAL max_allowed_packet = 268435456;
SET GLOBAL net_read_timeout = 600;
```

导入后自查（也可直接执行 `sql\15_acceptance_queries.sql`）：

```bat
mysql -uroot -p123456 -e "SELECT COUNT(*) FROM gaokao_db.fact_major_admission; SELECT COUNT(*) FROM gaokao_db.fact_enrollment_plan; SELECT COUNT(*) FROM gaokao_db.sys_user; SELECT COUNT(*) FROM gaokao_db.kb_chunk"
```

| 表 | 行数 |
|---|---|
| `fact_major_admission` | 3,731,854 |
| `fact_enrollment_plan` | 4,888,317 |
| `fact_school_admission` | 706,722 |
| `dim_school` | 3,251 |
| `dim_major` | 36,885 |
| `dim_score_rank` | 147,340 |
| `dim_batch` | 358 |
| `stat_school_major` | 100,181 |
| `kb_document` / `kb_chunk` | 194 / 269 |
| `sys_user` | 4（种子账号） |

对不上就是导入中断，重新导一遍。若导入的 SQL 是旧版或不含业务账号，可手工补：

```bat
mysql -uroot -p123456 gaokao_db < sql\13_business_setup.sql
mysql -uroot -p123456 gaokao_db < sql\14_ai_kb.sql
python tools\build_kb.py
```

`13_business_setup.sql` 可重复执行（存储过程判重后加 CHECK），包含 4 个种子账号与 16 个 CHECK 约束；`14_ai_kb.sql` 建 `kb_document`、`kb_chunk` 并扩展 `ai_record`。演示数据（学生方案、审计日志、AI 记录）已随 `gaokao_db.sql` 导出。

**AI 加分项加固（16 号脚本）**：当前交付的 `gaokao_db.sql`（2026-12 修补版）已经内含 `ai_record` 的 `basis / model / trace_json` 三列、550 条带依据与轨迹的 AI 记录，以及末尾的 `ai_reader` 只读账号创建语句，**正常新环境导入后不需要再跑 16 号**。16 号脚本保留为可重复执行的补丁，用于旧版导出包或已有库：

```bat
mysql -uroot -p123456 --default-character-set=utf8mb4 < sql\16_ai_upgrade.sql
```

判断方法：`SHOW COLUMNS FROM ai_record LIKE 'basis';` 有结果且 `SELECT COUNT(*) FROM mysql.user WHERE user='ai_reader';` 为 2 即已就绪。若两者缺失，NL2SQL 会报 `Access denied for user 'ai_reader'`，`ai_record` 写依据/模型/轨迹也会静默失败（接口本身仍可用）。

## 三、启动程序

```bat
java -jar gaokao-db-1.0.0.jar
```

看到 `Started GaokaoApplication in x seconds` 即成功，浏览器打开 <http://localhost:8080/>。

默认连 `127.0.0.1:3306`、`root` / `123456`、`gaokao_db`。密码不同时启动前设环境变量：

```bat
set SPRING_DATASOURCE_PASSWORD=你的密码
java -jar gaokao-db-1.0.0.jar
```

8080 被占用：

```bat
java -jar gaokao-db-1.0.0.jar --server.port=8090
```

种子账号（页面顶部"我的方案"页签登录，也可直接用右上角登录入口）：

| 账号 | 密码 | 角色 | 能做什么 |
|---|---|---|---|
| `student` | `Student@123` | 考生 | 档案、生成/编辑/提交/克隆/删除方案、AI 咨询与讲评 |
| `student2` | `Student@123` | 考生 | 同上，空档案空方案 |
| `teacher` | `Teacher@123` | 教师 | 只读查看学生已提交方案与明细 |
| `admin` | `Admin@123` | 管理员 | KPI、账号列表、审计与推荐日志；也可查看方案 |

密码在库里是 PBKDF2-HMAC-SHA256（120,000 次迭代加盐）哈希，不是明文。

## 四、Redis 缓存（中间件，建议先启动）

交付包 `tools/redis/` 里带了 Windows 绿色版 Redis 5.0.14.1，双击 `tools\start_redis.bat` 即在本机 6379 启动（配置文件 `tools/redis/redis-gaokao.conf`，只监听 127.0.0.1，不落盘、上限 256 MB）。启动后 `/api/stats` 与 `/api/reco` 自动走缓存（`gk:stats:*` TTL 10 分钟、`gk:reco:*` TTL 3 分钟），响应时间明显下降。

Redis 没起或中途挂掉时，`RedisConfig` 里的 `CacheErrorHandler` 记 warn 并直接查 MySQL，业务接口不会 500（首次请求等 Lettuce 重连约 3 秒）；`/api/cache` 也不报 500，而是返回 `cache.connected=false`、`degraded=true` 与 `redisError`。缓存命中率、键数量与样本 TTL 在页面"系统状态"或 `/api/cache` 查看（正常时 `cache.connected=true`）。

## 五、可选：DeepSeek 大模型

jar 与源码都不含密钥。配置项为 `gaokao.ai.api-key: ${DEEPSEEK_API_KEY:}`，需要大模型生成时自行设置：

```bat
set DEEPSEEK_API_KEY=sk-你自己的key
java -jar gaokao-db-1.0.0.jar
```

不设置也能用：`/api/ai/rag` 返回知识库检索摘录（`basis=KB_EXTRACT`）、`/api/ai/nl2sql` 用规则生成只读 SQL（`basis=RULE`）、`/api/ai/plan-review` 用规则统计与风险清单讲评（`basis=RULE_KB`）。配置后同一接口改走 DeepSeek（`basis=LLM`），页面与返回体都会标明依据。页面 AI 页签右上角的状态灯会显示 `未配置/模型已配置/模型可用/模型异常`，也可以直接调 `GET /api/ai/status` 看最近一次成功/失败原因。

配了密钥但账户余额不足（DeepSeek 返回 HTTP 402 `Insufficient Balance`）、密钥无效（401）、返回为空或网络超时时，接口不会报 500：后端记一条 warn 日志后自动回退本地规则，`basis` 回到 `RULE_KB / KB_EXTRACT / RULE`，兜底文案会写明真实原因；`/api/ai/status` 的 `lastError` 也会保留最近一次错误。充值或换有效密钥后重启即走 `LLM`。

NL2SQL 使用独立只读账号 `ai_reader`，执行超时 10 秒、最多 60 行，返回 6 步执行轨迹；它不依赖主数据源，也不复用会写库的连接。

## 六、从库 3307（主从复制演示，复制源为独立实例 3308）

应用不需要从库也能跑。要现场演示主从复制，按下面做。

**为什么复制源是 3308 而不是 3306**：3306 是 Windows 服务（MySQL80），安装默认 `my.ini` 带 `binlog-do-db=test`，只记录 `test` 库的变更，改它需要管理员权限重启服务。为不动生产主库，复制演示用同版本独立实例 **3308** 做源（`datadir=_runtime\pitr_data`，`server_id=3`，`binlog_format=ROW` + GTID，无库过滤，含全量 `gaokao_db` 副本），**3307** 为只读从库。生产环境可让管理员运行 `_admin_fix.ps1`（去掉 `binlog-do-db=test`、开 GTID、Buffer Pool 2G）后直接用 3306 当源，脚本逻辑相同。

三条命令（首次会初始化实例、导快照：3308 从 3306 导全量副本约 19 分钟，3307 导快照约 10 分钟；之后每次只是把实例拉起来，几秒钟）：

```bat
python tools\lab\prep_source.py     :: 确保 3308 在跑且有 gaokao_db 全量副本（没有才从 3306 导）
python tools\lab\setup_replica.py   :: 搭 3307：导 3308 快照 -> 建 repl 账号 -> GTID 自动定位复制 -> SET PERSIST 只读
python tools\lab\lab08_repl_probe.py :: 探测：源实例写 lab_repl.sync_probe -> 2 秒后从库读 -> 从库写被 1290 拦截
```

数据目录默认 `D:\ClassE\gaokao-db-delivery\_runtime\`（`pitr_data` / `replica_data`，可用环境变量 `GAOKAO_RUNTIME` 改根目录）。看到 `Replica_IO_Running=Yes`、`Replica_SQL_Running=Yes`、`Seconds_Behind_Source=0`、`Auto_Position=1` 即成功。手工步骤（与脚本等价，便于答辩口述）见 `docs/07_主从复制与只读从库.md`。

## 七、binlog 时间点恢复演练（3308 源 -> 3309 恢复目标）

演练用两个独立实例，不碰 3306 应用主库：**3308** 是演练源（同上，binlog ROW + GTID），**3309** 是恢复目标（`datadir=_runtime\pitr_restore_data`，`server_id=4`，脚本自动初始化拉起）。前置：`prep_source.py` 已让 3308 有 `gaokao_db` 副本。

脚本 `tools/lab/lab02_pitr.py` 自动完成全部步骤：在 3308 建演练库 `pitr_demo`（从 3308 的 `gaokao_db` 复制 `sys_user`、维表、`volunteer_plan`、`volunteer_item` 的 DDL 与真实维表数据）→ 造考生方案 A（30 条明细）→ 全备 → 提交方案 A + 新建方案 B（20 条）→ 记切点 `t_cut` → 误删方案 A 全部明细 → 新建方案 C（15 条）→ 在 3309 做对照实验（不带时间点重放到最新）→ 正式恢复（导全备 + 重放到切点）→ 校验。步骤与判读见 `docs/06_binlog时间点恢复.md`。

```bat
python tools\lab\lab02_pitr.py
```

核心命令只有三句：

```bat
mysqldump -h127.0.0.1 -P3308 -uroot -p123456 --single-transaction --source-data=2 --set-gtid-purged=OFF --databases pitr_demo > pitr_full.sql
mysqlbinlog --start-position=<备份头位点> --stop-datetime="<t_cut>" --database=pitr_demo --skip-gtids <3308的binlog文件> | mysql -h127.0.0.1 -P3309 -uroot -p123456
```

`--stop-datetime` 卡在误删之前，误删事件不会被重放；不加时间点直接重放到最新会把误删也带上（脚本第 7 步有对照实验）。位点与时间点每次运行都会变，以 `tools/lab/out/pitr.txt` 的实测值为准。

## 八、可选：复跑实验与自检

依赖：Python 3 + `pymysql`（页面脚本另需 `playwright` 与 Chromium）。脚本顶部有本机路径与库账号常量，换机器先改。

```bat
python tools\verify_db.py                 :: 结构 + 引用完整性 + 行数核查
python tools\lab\lab01_index_sql.py       :: 索引失效 8 例 + 优化对比 8 组
python tools\lab\prep_source.py           :: 准备 3308 独立源实例（含 gaokao_db 副本，首次约几分钟）
python tools\lab\setup_replica.py         :: 搭建/拉起 3307 GTID 从库（首次导快照，约几分钟）
python tools\lab\lab02_pitr.py            :: binlog 恢复（业务表版，3308 源 -> 3309 恢复，脚本自动拉起实例）
python tools\lab\lab03_txn.py             :: 事务与并发 A–H（3306，自建 lab_txn 库）
python tools\lab\lab04_business_api.py    :: 业务闭环接口回归（服务需在 8080）
python tools\lab\lab05_ui_business.py     :: 业务闭环页面回归（Playwright）
python tools\lab\lab06_ai_api.py          :: AI 三接口回归（服务需在 8080）
python tools\lab\lab07_ai_ui.py           :: AI 三模式与讲评页面回归
python tools\lab\lab08_repl_probe.py      :: 主从同步与只读拦截（3307 需在跑）
python tools\lab\lab10_ai_eval.py         :: AI 效果评测：RAG 30 题 + NL2SQL 20 题 + 20 份体检方案
python tools\lab\lab10_ai_eval.py --reviews :: 再加 20 份方案讲评，结果写 out/ai_eval.json/md
```

输出统一写到 `tools/lab/out/`，页面截图（`ui_plan_*.png`、`ai_ui_*.png`）也在该处。注意 `lab04`、`lab05` 会注册测试账号并创建方案；`lab03` 在 3306 建 `lab_txn`；`lab02` 在 3308 建 `pitr_demo`（会同步到 3307）；`lab08` 在 3308 建 `lab_repl`（同样同步到 3307）。演示前如需干净库，删掉这几个实验库或重导 `gaokao_db.sql`。

## 九、常见问题

- **启动报 `Communications link failure`**：MySQL 没起，或端口不是 3306。可在启动参数里加 `--spring.datasource.url=jdbc:mysql://127.0.0.1:3307/gaokao_db?...` 指到从库试读。
- **启动报 `Access denied for user 'root'`**：密码不对，按第三节设 `SPRING_DATASOURCE_PASSWORD`。
- **页面空白**：F12 看控制台；先确认库已导完、服务日志无异常。
- **第一次推荐查询慢**：Buffer Pool 默认 128M，执行 `mysql -uroot -p123456 < sql\10_tuning.sql`（`SET GLOBAL innodb_buffer_pool_size = 2G` 等）在线调到 2G；重启 MySQL 服务后需重跑一次，或用管理员运行 `_admin_fix.ps1` 写进 `my.ini` 固化。
- **AI 回答显示"知识库摘录"或规则结果**：先看 `/api/ai/status`。`configured=false` 说明没读到 `DEEPSEEK_API_KEY`；`state=ERROR` 看 `lastError`（余额不足、401、超时等）。配密钥或处理后重启即走大模型。
- **NL2SQL 报 `Access denied for user 'ai_reader'`**：没有执行 `sql\16_ai_upgrade.sql`，或 `AI_READONLY_PASSWORD` 与库里账号密码不一致。先执行 16 号脚本，或按环境变量覆盖 `gaokao.ai-readonly.*`。
- **AI 讲评或 RAG 返回 401**：讲评需要登录（Bearer 令牌），RAG 与 NL2SQL 可游客调用；刷新页面重新登录即可。
- **端口冲突**：8080 被占用时加 `--server.port=8090`；3307/3308 被占则停掉旧实例或换端口。
- **导入报 `Duplicate entry`**：多半导了两遍，先 `DROP DATABASE gaokao_db` 再重导。
