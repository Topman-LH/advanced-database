-- =====================================================================
-- 15_acceptance_queries.sql  现场验收 / 答辩核验用 SQL 清单
-- 用法（主库 3306）：mysql -uroot -p123456 --table < sql/15_acceptance_queries.sql
-- 从库 3307 相关语句单独在从库上执行（文件末尾标注）
-- 只读查询，不做任何修改
-- =====================================================================

-- 1. 数据规模：事实表、维度表、汇总、知识库
SELECT 'fact_major_admission'  AS table_name, COUNT(*) AS rows_cnt FROM gaokao_db.fact_major_admission
UNION ALL SELECT 'fact_enrollment_plan',  COUNT(*) FROM gaokao_db.fact_enrollment_plan
UNION ALL SELECT 'fact_school_admission', COUNT(*) FROM gaokao_db.fact_school_admission
UNION ALL SELECT 'dim_score_rank',        COUNT(*) FROM gaokao_db.dim_score_rank
UNION ALL SELECT 'dim_school',            COUNT(*) FROM gaokao_db.dim_school
UNION ALL SELECT 'dim_major',             COUNT(*) FROM gaokao_db.dim_major
UNION ALL SELECT 'dim_batch',             COUNT(*) FROM gaokao_db.dim_batch
UNION ALL SELECT 'stat_school_major',     COUNT(*) FROM gaokao_db.stat_school_major
UNION ALL SELECT 'kb_document',           COUNT(*) FROM gaokao_db.kb_document
UNION ALL SELECT 'kb_chunk',              COUNT(*) FROM gaokao_db.kb_chunk
UNION ALL SELECT 'sys_user',              COUNT(*) FROM gaokao_db.sys_user
UNION ALL SELECT 'volunteer_plan',        COUNT(*) FROM gaokao_db.volunteer_plan
UNION ALL SELECT 'volunteer_item',        COUNT(*) FROM gaokao_db.volunteer_item
UNION ALL SELECT 'ai_record',             COUNT(*) FROM gaokao_db.ai_record
UNION ALL SELECT 'log_audit',             COUNT(*) FROM gaokao_db.log_audit;

-- 2. 覆盖范围：省份数、年份数、事实表合计
SELECT COUNT(DISTINCT province_id) AS provinces,
       MIN(dt_year) AS min_year, MAX(dt_year) AS max_year, COUNT(DISTINCT dt_year) AS years,
       COUNT(*) AS rows_cnt
FROM gaokao_db.fact_major_admission;

-- 3. 数据库对象统计：表 / 视图 / 触发器 / 例程 / 外键 / CHECK / 全文索引 / 分区表
SELECT 'base_tables' AS item, COUNT(*) AS cnt FROM information_schema.tables
 WHERE table_schema = 'gaokao_db' AND table_type = 'BASE TABLE'
UNION ALL SELECT 'views', COUNT(*) FROM information_schema.views WHERE table_schema = 'gaokao_db'
UNION ALL SELECT 'triggers', COUNT(*) FROM information_schema.triggers WHERE trigger_schema = 'gaokao_db'
UNION ALL SELECT 'routines', COUNT(*) FROM information_schema.routines WHERE routine_schema = 'gaokao_db'
UNION ALL SELECT 'foreign_keys', COUNT(*) FROM information_schema.referential_constraints WHERE constraint_schema = 'gaokao_db'
UNION ALL SELECT 'check_constraints', COUNT(*) FROM information_schema.check_constraints WHERE constraint_schema = 'gaokao_db'
UNION ALL SELECT 'fulltext_indexes', COUNT(*) FROM information_schema.statistics
  WHERE table_schema = 'gaokao_db' AND index_type = 'FULLTEXT';

-- 4. 库占用与分区行数
SELECT ROUND(SUM(data_length) / 1048576, 1) AS data_mb,
       ROUND(SUM(index_length) / 1048576, 1) AS index_mb,
       ROUND(SUM(data_length + index_length) / 1048576, 1) AS total_mb
FROM information_schema.tables WHERE table_schema = 'gaokao_db';

SELECT table_name, partition_name, table_rows
FROM information_schema.partitions
WHERE table_schema = 'gaokao_db' AND partition_name IS NOT NULL
ORDER BY table_name, partition_ordinal_position;

-- 5. 约束清单
SELECT constraint_name, table_name, referenced_table_name, delete_rule
FROM information_schema.referential_constraints
WHERE constraint_schema = 'gaokao_db' ORDER BY table_name, constraint_name;

SELECT tc.table_name, cc.constraint_name, cc.check_clause
FROM information_schema.check_constraints cc
JOIN information_schema.table_constraints tc
  ON tc.constraint_schema = cc.constraint_schema AND tc.constraint_name = cc.constraint_name
WHERE cc.constraint_schema = 'gaokao_db' ORDER BY tc.table_name, cc.constraint_name;

-- 6. 索引示例
-- 6.1 idx_reco(province_id, dt_year, subject_id, min_rank) 覆盖查询：
--     只取 id 与 min_rank（InnoDB 二级索引末尾自带主键 id、dt_year），Extra 应为 Using index，不回表
EXPLAIN SELECT id, min_rank
FROM gaokao_db.fact_major_admission
WHERE province_id = 24 AND dt_year = 2025 AND subject_id = 1
  AND min_rank BETWEEN 10000 AND 20000
ORDER BY min_rank LIMIT 20;

-- 6.2 多取 school_id / major_id / min_score 时 idx_reco 不再覆盖（实测 Extra=Using index condition，要回表）；
--     这三列在 idx_cover 里，强制走 idx_cover 才是真覆盖（Extra=Using index；但排序需 Using filesort）
EXPLAIN SELECT id, school_id, major_id, min_score, min_rank
FROM gaokao_db.fact_major_admission FORCE INDEX (idx_cover)
WHERE province_id = 24 AND dt_year = 2025 AND subject_id = 1
  AND min_rank BETWEEN 10000 AND 20000
ORDER BY min_rank LIMIT 20;

SHOW INDEX FROM gaokao_db.fact_major_admission;

-- 7. 事务与隔离级别
SELECT @@transaction_isolation AS default_isolation;
SHOW ENGINE INNODB STATUS;

-- 8. binlog 配置与位点（主库）
SELECT @@version AS version, @@server_id AS server_id, @@log_bin AS log_bin,
       @@binlog_format AS binlog_format, @@gtid_mode AS gtid_mode,
       @@enforce_gtid_consistency AS enforce_gtid;
-- 8.0 / 8.2 用 SHOW MASTER STATUS；8.4 起旧语法移除，改叫 SHOW BINARY LOG STATUS（本机 8.0.29 用旧语法）
SHOW MASTER STATUS;
SHOW BINARY LOGS;
-- 不写 IN 时默认列第一个 binlog；要列当前正在写的文件，把上面 File 列的值填进 IN '...'
SHOW BINLOG EVENTS LIMIT 5;

-- 9. 业务闭环数据：角色分布、方案状态、审计日志与触发器记录
SELECT role, COUNT(*) AS users FROM gaokao_db.sys_user GROUP BY role;
SELECT status, COUNT(*) AS plans, SUM(item_count) AS items FROM gaokao_db.volunteer_plan GROUP BY status;
SELECT table_name, action_type, COUNT(*) AS cnt FROM gaokao_db.log_audit GROUP BY table_name, action_type;
SELECT * FROM gaokao_db.log_audit ORDER BY id DESC LIMIT 5;
SELECT mode, COUNT(*) AS records FROM gaokao_db.ai_record GROUP BY mode;

-- 10. 活数据抽样：贵州 2025 物理类某位次段可报院校
SELECT s.school_name, a.major_id, a.min_score, a.min_rank, a.admit_count
FROM gaokao_db.fact_major_admission a
JOIN gaokao_db.dim_school s ON s.id = a.school_id
WHERE a.province_id = 24 AND a.dt_year = 2025 AND a.subject_id = 1
  AND a.min_rank BETWEEN 12000 AND 12050
ORDER BY a.min_rank LIMIT 10;

-- 11. AI 加分项：向量入库、AI 依据字段、NL2SQL 轨迹、只读账号
SELECT 'kb_chunk' AS item, COUNT(*) AS cnt, COUNT(embedding) AS with_vector
FROM gaokao_db.kb_chunk
UNION ALL SELECT 'ai_record', COUNT(*), COUNT(basis) FROM gaokao_db.ai_record
UNION ALL SELECT 'nl2sql_trace', COUNT(*), COUNT(trace_json) FROM gaokao_db.ai_record WHERE mode='NL2SQL';

SELECT mode, basis, COUNT(*) AS cnt
FROM gaokao_db.ai_record GROUP BY mode, basis ORDER BY mode, basis;

SELECT grantee, table_schema, privilege_type
FROM information_schema.schema_privileges
WHERE grantee LIKE '%ai_reader%'
ORDER BY grantee, table_schema, privilege_type;

-- =====================================================================
-- 以下语句在从库 3307 上执行（mysql -h127.0.0.1 -P3307 -uroot -p123456）
-- =====================================================================
-- SHOW REPLICA STATUS;
-- SELECT @@server_id, @@read_only, @@super_read_only, @@gtid_mode, @@log_bin;
-- 写拦截验证（应报 ERROR 1290）：INSERT INTO gaokao_db.sys_dict(dict_type, dict_code, dict_label) VALUES ('t','t','t');
