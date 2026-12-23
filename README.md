# 高考志愿数据分析与智能推荐系统（高级数据库课程期末项目）

单机 Java + MySQL 项目：把公开数据集（Gaokao-Compass，2017–2025、30 个省级行政区）灌进 MySQL 8.0.29，在关系库内完成建模、分区、索引、SQL 调优、事务并发、备份恢复与主从复制，上面再跑一个 Spring Boot 2.7 后端和原生 JS + ECharts 前端，支撑"考生—教师—管理员"三类角色的志愿填报业务闭环，并接入 RAG 知识库问答、NL2SQL 数据问答和方案讲评三个 AI 能力。AI 三条链路都有真实依据标识（`basis`）、出错原因、固定评测集；NL2SQL 走独立只读账号并输出 6 步执行轨迹，方案提交前还会先做一次规则体检。

## 业务闭环

| 角色 | 能做什么 |
|---|---|
| 考生 STUDENT | 注册/登录；填写档案（省份、年份、科类、分数、位次、目标城市、偏好专业），位次可按一分一段实时换算；生成"冲/稳/保"三档志愿方案（最多 96 条）；编辑明细（删改、调档位、调顺序）；提交锁定；另存副本；删除草稿；AI 顾问三模式；方案 AI 讲评 |
| 教师 TEACHER | 只读查看已提交方案列表与明细，不能改 |
| 管理员 ADMIN | 全局 KPI（账号、档案、方案、草稿、已提交、明细、审计、推荐日志条数）；账号列表；审计日志与推荐日志最近记录 |

鉴权用无状态令牌：`PBKDF2-HMAC-SHA256`（120,000 次迭代加盐）存密码，`HMAC-SHA256` 签名令牌（7 天有效），请求头 `Authorization: Bearer <token>`；未登录 401，越权 403，资源不存在或非本人 404，状态冲突（已提交再编辑、版本冲突）409。

## 数据规模（实测，非估算）

- 录取明细 `fact_major_admission` 3,731,854 行，招生计划 `fact_enrollment_plan` 4,888,317 行，院校投档 `fact_school_admission` 706,722 行，一分一段 `dim_score_rank` 147,340 行
- 三张事实表合计 9,326,893 行，加上一分一段表共 9,474,233 行。计入其余维度、汇总与业务表后全库 9,614,949 行（另知识库表 463 行）；库占用 2.13 GB（数据 625 MB、索引 1,553 MB）
- 覆盖 30 个省级行政区、2017–2025 共 9 个年度（各省起点不同，见 `docs/02` 第二节）
- 院校 3,251 所（所在地、类型、层次、性质、经纬度已补全），专业 36,885 个（规范名 14,360 个），批次 358 个
- 数据库对象：22 张基表、5 个视图、6 个触发器、2 个函数、2 个存储过程、2 个全文索引（ngram）、16 个 CHECK 约束、12 个外键、391 条字典码值
- 知识库：194 篇文档、269 个片段（填报规则 14、院校档案 140、专业档案 40），每段带 128 维向量

行数是按声明粒度聚合后的值。原始明细有 89 万行业务键重复，处理过程见 `docs/03_数据库核查报告.md`。

## 技术栈与部署形态

- 后端：Spring Boot 2.7.18（JDK 8），Controller → Service → MyBatis-Plus / JdbcTemplate
- 数据库：MySQL 8.0.29（InnoDB，`utf8mb4_0900_ai_ci`）
  - 3306 主库 `gaokao_db`（Windows 服务 MySQL80，应用读写）
  - 3308 独立源实例（`_runtime/pitr_data`，`server_id=3`，binlog ROW + GTID，无库过滤，含全量 `gaokao_db` 副本）：同时作为主从复制源与 PITR 演练源
  - 3307 只读从库（`_runtime/replica_data`，`server_id=2`，从 3308 GTID 自动定位复制，`read_only + super_read_only`，已验证同步与写拦截）
  - 3309 PITR 恢复目标实例（`_runtime/pitr_restore_data`，`server_id=4`，演练库 `pitr_demo`）
- 中间件：Redis 6379（`gk:stats:*` 10 分钟、`gk:reco:*` 3 分钟两套缓存，挂了自动落回 MySQL）
- 前端：静态 `index.html + js/app.js + css/app.css`，图表 ECharts，由 Spring Boot 直接托管
- AI：默认走本地检索/规则兜底；配置环境变量 `DEEPSEEK_API_KEY` 后同一接口切换为大模型生成（`basis=LLM`）；`/api/ai/status` 与页面状态灯会显示当前是否真的走模型，兜底文案会写真实原因

架构图 `docs/architecture.png`，ER 图 `docs/er_diagram.png`，可分别用 `python tools/draw_arch.py`、`python tools/draw_er.py` 重绘。

## 目录

```
database/
├── sql/          01 建表、03/04/06 导入、05 分区前扩、07/07b 事实表聚合去重、
│                 08 视图与触发器、09 函数与存储过程、10 运行时参数、11 字典码值、
│                 12 导入后清理、13 业务角色/账号/CHECK 约束、14 AI 知识库表、
│                 15 验收查询、16 AI 只读账号/ai_record 评测字段
├── etl/          build_staging.py 清洗入库；clean_schools.py 院校去重；fill_ods_gaps.py 补分区；
│                 fix_school_dim.py 补院校属性；clean_major_names.py 专业规范名；
│                 fill_major_category.py 补门类
├── backend/      Spring Boot 工程（含 static/ 前端）
├── data/staging/ 中间 TSV（可重建，不进交付包）
├── docs/         设计、基线、核查、索引优化、事务并发、binlog、主从、AI、评分对照、图
└── tools/        核查、截图、基准、build_kb.py 灌知识库；tools/lab/ 为各专项实验脚本与 out/ 原始输出
```

## 文档

| 文档 | 内容 |
|---|---|
| `docs/01_数据库设计与实施方案.md` | 选题、架构、建模约定、22 表清单、分区与归档、主外键取舍、对象清单、索引设计与评分维度对照 |
| `docs/02_数据导入与性能基线.md` | 入库流程、覆盖范围、清洗与聚合、参数调整、查询基线 |
| `docs/03_数据库核查报告.md` | 按声明粒度逐项核查：引用完整性、业务键重复、维度质量、对象补齐、问题与修复记录 |
| `docs/04_索引与SQL优化实验.md` | 索引清单、8 个索引失效场景、8 组优化对比（EXPLAIN + 耗时）、慢查询日志 |
| `docs/05_事务与并发实验.md` | 隔离级别、脏读/不可重复读/幻读、MVCC、间隙锁 1205、死锁 1213、有序加锁、乐观锁 |
| `docs/06_binlog时间点恢复.md` | 业务表（志愿方案/明细）误删恢复：全备 + `mysqlbinlog --stop-datetime` 重放，方案 A 30 条明细 30/30 找回、切点后方案 C 0 混入 |
| `docs/07_主从复制与只读从库.md` | 3307 GTID 从库搭建、状态、同步与只读拦截、应用侧边界 |
| `docs/08_AI加分项.md` | 知识库与向量检索、RAG、NL2SQL Agent 与只读执行/执行轨迹、提交前体检、效果评测与页面回归 |
| `docs/09_评分标准对照表.md` | 按评分标准逐项列出要求、完成情况、证据文件与复跑命令 |
| `docs/10_评分标准说明书.md` | 评分标准的大白话解释版：每条要求对应本项目的什么、证据在哪、现场怎么讲 |
| `docs/11_项目详细介绍与数据库设计说明.md` | 项目总览 + 数据库设计详解：22 表分层清单、关系总览（星型/主从/知识库）、外键索引约束、视图触发器例程、逐表字段附录 |

## 启动

完整步骤见 `RUN.md`（含导入 `gaokao_db.sql`、启动 Redis 与 jar、搭 3308/3307/3309 的说明）。快速版：

```bash
# 1. 建库建表并导入（交付包中的 gaokao_db.sql 已含全部数据与对象）
mysql -uroot -p123456 --default-character-set=utf8mb4 < gaokao_db.sql

# 2. 配置业务账号、CHECK 约束和知识库（如果导入的 sql 已包含则跳过）
mysql -uroot -p123456 gaokao_db < sql/13_business_setup.sql
mysql -uroot -p123456 gaokao_db < sql/14_ai_kb.sql
python tools/build_kb.py

# 2.1 AI 加分项加固（可选）：交付包里的 gaokao_db.sql 已含 ai_record 的 basis/model/trace_json 列、
#     带依据与轨迹的 AI 记录和 ai_reader 账号；仅当换成旧导出包或已有库缺这两项时再执行 16 号补丁
mysql -uroot -p123456 --default-character-set=utf8mb4 < sql/16_ai_upgrade.sql

# 3. 起服务（先双击 tools\start_redis.bat 起 Redis 6379；从库/演练实例见 RUN.md 第六、七节）
java -jar gaokao-db-1.0.0.jar        # 页面 http://localhost:8080/

# 或从源码构建
cd backend && mvn -o clean package -DskipTests && java -jar target/gaokao-db-1.0.0.jar
```

种子账号（`sql/13_business_setup.sql` 生成，密码为 PBKDF2 哈希非明文）：

| 账号 | 密码 | 角色 |
|---|---|---|
| `admin` | `Admin@123` | ADMIN |
| `teacher` | `Teacher@123` | TEACHER |
| `student` | `Student@123` | STUDENT |
| `student2` | `Student@123` | STUDENT |

数据库连接、缓存、AI 配置都在 `backend/src/main/resources/application.yml`；本地演示环境的数据库密码默认为 `123456`，可用 `SPRING_DATASOURCE_PASSWORD` 覆盖，大模型密钥只从环境变量 `DEEPSEEK_API_KEY` 读取，源码与 jar 不含大模型密钥。演示账号和默认令牌签名值仅供本地实验使用，部署到共享环境前请更换密码，并通过 JVM 参数 `-Dgaokao.auth.secret` 指定独立的签名密钥。

## 接口

| 路径 | 说明 |
|---|---|
| `POST /api/auth/register` `POST /api/auth/login` `GET /api/auth/me` | 注册、登录（返回令牌与角色）、当前用户 |
| `GET/PUT /api/profile` `GET /api/profile/rank` | 考生档案读/写、按一分一段把分数换算成位次 |
| `GET /api/plans` `POST /api/plans/generate` `GET/PUT /api/plans/{id}` `POST /api/plans/{id}/precheck` `POST /api/plans/{id}/submit` `POST /api/plans/{id}/clone` `DELETE /api/plans/{id}` | 方案列表、生成、详情、编辑（乐观锁 version）、提交前体检、提交、克隆、删除草稿 |
| `GET /api/teacher/plans` `GET /api/teacher/plans/{id}` | 教师只读查看学生方案（ADMIN/TEACHER 可用） |
| `GET /api/admin/overview` `GET /api/admin/users` `GET /api/admin/logs?type=audit\|recommend` | 管理员 KPI、账号列表、日志（仅 ADMIN） |
| `POST /api/ai/consult` `GET /api/ai/history` | 原 AI 咨询与历史记录 |
| `GET /api/ai/status` | AI 当前配置、模型、最近一次成功/失败状态（页面右上角同步显示） |
| `POST /api/ai/rag` | 知识库问答，返回答案、top4 片段来源、依据类型与失败原因（游客可用） |
| `POST /api/ai/nl2sql` | 数据问答 Agent，返回只读 SQL、解释、表格、图表、6 步执行轨迹与只读安全标记 |
| `POST /api/ai/plan-review` | 方案讲评，返回冲稳保分布、平均概率、风险清单/风险码、结构化摘要与讲评文本 |
| `GET /api/reco` | 冲稳保推荐，传 `rankNo` 或 `score`，位次缺失年份自动退到分数区间（Redis 缓存） |
| `GET /api/stats` `GET /api/options` | 省份 × 年份 × 科类的六块聚合与下拉选项 |
| `GET /api/schools` `GET /api/schools/{id}` `GET /api/schools/map` `GET /api/schools/badges` `GET /api/schools/options` | 院校库分页筛选、详情、地图打点、统计徽章、下拉选项 |
| `GET /api/cache` `GET /api/sys/tables` `GET /api/health` | Redis 命中率与样本 TTL、各表行数与占用、健康检查 |

## 核心技术点与证据

| 主题 | 做法 | 报告与原始输出 |
|---|---|---|
| 索引设计与 SQL 优化 | `idx_reco` 最左前缀、`idx_cover` 覆盖索引、`idx_school_ft`/`ft_chunk` ngram 全文索引；8 个失效场景 + 8 组改写对比 + 慢日志 | `docs/04`，`tools/lab/out/lab01.json`、`slowlog.txt` |
| 事务与并发 | 隔离级别 A–H 实测；`PlanService` 用 `@Transactional(REPEATABLE READ)` + `version` 乐观锁，冲突 409 | `docs/05`，`tools/lab/out/txn.txt` |
| 主键外键与约束 | 22 表全主键；12 外键（4 RESTRICT / 8 CASCADE）；16 CHECK；唯一键与 NOT NULL | `docs/01` 4.5、`docs/03` |
| binlog 恢复 | 3308 源 → 3309 恢复目标：演练库 `pitr_demo` 用业务表 `volunteer_plan`/`volunteer_item`（DDL 与真实维表数据取自 `gaokao_db`），误删方案 A 的 30 条志愿明细后 `mysqldump --source-data=2` 全备（4,514,920 字节，位点 `pitr-bin.000001 @ 435596061`）+ `mysqlbinlog --start-position --stop-datetime` 重放到切点，30/30 找回、方案 B 20 条保留、切点后方案 C 15 条 0 混入 | `docs/06`，`tools/lab/out/pitr.txt` |
| 主从复制 | 3308 源 → 3307 从库，GTID 自动定位，IO/SQL 线程 Yes，延迟 0 s，源实例写入 2 s 内同步，从库写入被 1290 拦截 | `docs/07`，`tools/lab/out/repl_probe.txt` |
| Redis 中间件 | `stats` / `reco` 两套缓存，JSON 序列化，异常降级回 MySQL，`/api/cache` 暴露命中率与 TTL | `docs/01` 第十节、`/api/cache` |
| AI 加分项 | RAG 混合检索问答、NL2SQL 只读 Agent（独立账号 + 轨迹）、提交前体检与方案讲评，全部落库 `ai_record` 并带 `basis/model` | `docs/08`，`tools/lab/out/ai_api.txt`、`ai_eval.json`、`ai_eval.md` |

## 自检与实验脚本

```bash
python tools/verify_db.py              # 结构 + 引用完整性 + 业务键唯一性 + 维度空值 + 规模
python tools/lab/lab01_index_sql.py    # 索引失效 8 例 + 优化对比 8 组
python tools/lab/prep_source.py        # 准备 3308 独立源实例（含 gaokao_db 副本，首次约几分钟）
python tools/lab/setup_replica.py      # 搭建/拉起 3307 GTID 从库（从 3308 导快照）
python tools/lab/lab02_pitr.py         # binlog 时间点恢复（业务表版，3308 源 -> 3309 恢复）
python tools/lab/lab03_txn.py          # 事务与并发 A–H
python tools/lab/lab04_business_api.py # 业务闭环接口回归（25 项断言）
python tools/lab/lab05_ui_business.py  # 业务闭环页面回归（Playwright，含截图）
python tools/lab/lab06_ai_api.py       # AI 三接口回归
python tools/lab/lab07_ai_ui.py        # AI 三模式与讲评页面回归
python tools/lab/lab08_repl_probe.py   # 主从传播与只读拦截探测（3307）
python tools/lab/lab10_ai_eval.py      # AI 效果评测：RAG 30 题 + NL2SQL 20 题 + 20 份体检方案
python tools/lab/lab10_ai_eval.py --reviews  # 再加 20 份方案讲评，输出 ai_eval.json/md
```

各脚本输出写入 `tools/lab/out/`，页面截图也在该目录。当前业务接口回归 25/25 通过，页面回归 JS 异常 0、控制台 error 0。

## 已知边界（如实说明）

- 贵州只有 2022 年之后的数据，源头没有更早年份；山东 2017–2022 没有最低位次，推荐按分数区间分档
- 有 20 个"原始文件存在但整表空壳"的组合（校名或分数整列为空），ETL 直接跳过，见 `docs/02`
- 最低位次整列有 54.9% 为空（西藏、青海 100%，新疆 89%，江西 74%），这些省当年源文件没有位次列
- 63 个"省 × 年"组合的计划表与录取表科类口径对不上，无法按科类关联，见 `docs/03` 5.1
- 院校维表有 405 所办学性质源数据未给，统一标"未标注"，可单独筛选
- 本机已通过 Windows 用户环境变量配置可用的 `DEEPSEEK_API_KEY`，真实 DeepSeek（`deepseek-chat`）下 RAG、NL2SQL、方案讲评三条路径均已跑通，`basis=LLM`；源码和 jar 不含密钥。未配置、余额不足或网络失败时自动回到本地兜底（`basis=KB_EXTRACT / RULE / RULE_KB`），`/api/ai/status` 显示当前是否真的走模型
- `innodb_buffer_pool_size` 当前实例已在线调到 2G（`SHOW VARIABLES` 可验；重启会回落 128M，按 `sql/10_tuning.sql` 重调或用 `_admin_fix.ps1` 固化），部分大表聚合查询仍有数秒波动，NL2SQL 超时设为 10 秒
- 应用目前单数据源读写 3306，从库 3307 已搭通但未做应用层读写路由
- 未做 200 线程 JMeter 压测，并发验证用可控会话与乐观锁冲突覆盖
- 系统状态页行数取 InnoDB 统计估算，与 `count(*)` 有少量误差；`innodb_buffer_pool_size` 为在线调 2G，重启 MySQL 服务后需重跑 `sql/10_tuning.sql`
