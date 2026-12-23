-- ============================================================
-- 16_ai_upgrade.sql  AI 加分项加固（可重复执行）
--   1) 新建只读数据库账号 ai_reader，仅供 NL2SQL Agent 查询
--   2) ai_record 增加 basis / model / trace_json，支撑效果评测与 Agent 轨迹回放
-- 依赖：已导入 gaokao_db（含 ai_record 表）
-- ============================================================
USE gaokao_db;

-- 本地只读账号：只允许 SELECT，JDBC 侧再用 transaction_read_only 二次约束
CREATE USER IF NOT EXISTS 'ai_reader'@'127.0.0.1' IDENTIFIED BY 'AiReadonly@2026';
CREATE USER IF NOT EXISTS 'ai_reader'@'localhost' IDENTIFIED BY 'AiReadonly@2026';
GRANT SELECT ON gaokao_db.* TO 'ai_reader'@'127.0.0.1';
GRANT SELECT ON gaokao_db.* TO 'ai_reader'@'localhost';

-- 按列判断后加列，避免重复执行报 Duplicate column
DROP PROCEDURE IF EXISTS add_ai_column_if_absent;
DELIMITER //
CREATE PROCEDURE add_ai_column_if_absent(IN col_name VARCHAR(64), IN col_ddl VARCHAR(500))
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM information_schema.columns
    WHERE table_schema = DATABASE() AND table_name = 'ai_record' AND column_name = col_name
  ) THEN
    SET @s = CONCAT('ALTER TABLE ai_record ADD COLUMN `', col_name, '` ', col_ddl);
    PREPARE st FROM @s;
    EXECUTE st;
    DEALLOCATE PREPARE st;
  END IF;
END//
DELIMITER ;

CALL add_ai_column_if_absent('basis', "VARCHAR(16) DEFAULT NULL COMMENT 'LLM/KB_EXTRACT/RULE/RULE_KB，回答实际依据'");
CALL add_ai_column_if_absent('model', "VARCHAR(64) DEFAULT NULL COMMENT '产生该回答的模型或规则引擎标识'");
CALL add_ai_column_if_absent('trace_json', "JSON DEFAULT NULL COMMENT 'NL2SQL Agent 工具调用轨迹'");

DROP PROCEDURE IF EXISTS add_ai_column_if_absent;

SELECT 'ai_reader_grants' AS item, COUNT(*) AS cnt
FROM information_schema.schema_privileges
WHERE table_schema = 'gaokao_db' AND privilege_type = 'SELECT'
  AND grantee IN ("'ai_reader'@'127.0.0.1'", "'ai_reader'@'localhost'")
UNION ALL
SELECT 'ai_record_new_columns', COUNT(*)
FROM information_schema.columns
WHERE table_schema = 'gaokao_db' AND table_name = 'ai_record'
  AND column_name IN ('basis', 'model', 'trace_json');
