-- ============================================================
-- 13_business_setup.sql  业务闭环初始化
--   1) 角色扩为三类：STUDENT 考生 / TEACHER 教师 / ADMIN 管理员
--   2) 种子账号（密码 PBKDF2-HMAC-SHA256 加盐存储，非明文）
--   3) CHECK 约束（MySQL 8.0.16+ 真正生效），脚本可重复执行
-- ============================================================
USE gaokao_db;

ALTER TABLE sys_user
  MODIFY COLUMN password_hash VARCHAR(128) NOT NULL COMMENT 'PBKDF2-HMAC-SHA256 哈希，格式 pbkdf2$迭代次数$盐$哈希',
  MODIFY COLUMN role VARCHAR(16) NOT NULL DEFAULT 'STUDENT' COMMENT 'STUDENT考生/TEACHER教师/ADMIN管理员';

-- 密码哈希由 Python hashlib.pbkdf2_hmac('sha256', ...) 生成，与后端 SecurityUtil 算法、迭代次数一致
INSERT IGNORE INTO sys_user (id, username, password_hash, real_name, phone, role, status) VALUES (1, 'admin', 'pbkdf2$120000$vIMGDySDHsTbi1UM+LNufA==$058vO0bhLgB1p9jXPdKZxix75F/C86QdGpqxUiNe6A4=', '系统管理员', '13800000001', 'ADMIN', 1);
INSERT IGNORE INTO sys_user (id, username, password_hash, real_name, phone, role, status) VALUES (2, 'teacher', 'pbkdf2$120000$E+0DIF8sciD6O4iGIbufww==$2k/G5HST1rXdmXLfcYNr9z8RTUz90BX5qtPllRtiMK4=', '王老师', '13800000002', 'TEACHER', 1);
INSERT IGNORE INTO sys_user (id, username, password_hash, real_name, phone, role, status) VALUES (3, 'student', 'pbkdf2$120000$KbIyJLaPnVwluotGn7bbxA==$M7TnQFlGFvSc3TiTCZcDkvxZMHkrHiVFdl5B6OC8oKU=', '李同学', '13800000003', 'STUDENT', 1);
INSERT IGNORE INTO sys_user (id, username, password_hash, real_name, phone, role, status) VALUES (4, 'student2', 'pbkdf2$120000$zCHve5mL2rAATZnbVCErRQ==$5FBzJQ97UnxJVtc3c9TKlqHA/zETUOAzgCNl+A/L8zk=', '张同学', '13800000004', 'STUDENT', 1);

ALTER TABLE sys_user AUTO_INCREMENT = 100;

-- ---------- CHECK 约束（幂等） ----------
DROP PROCEDURE IF EXISTS add_check_if_absent;
DELIMITER //
CREATE PROCEDURE add_check_if_absent(IN tbl VARCHAR(64), IN chk VARCHAR(64), IN expr VARCHAR(500))
BEGIN
  IF NOT EXISTS (SELECT 1 FROM information_schema.table_constraints
                 WHERE constraint_schema = DATABASE() AND table_name = tbl
                   AND constraint_name = chk AND constraint_type = 'CHECK') THEN
    SET @s = CONCAT('ALTER TABLE `', tbl, '` ADD CONSTRAINT `', chk, '` CHECK (', expr, ')');
    PREPARE st FROM @s; EXECUTE st; DEALLOCATE PREPARE st;
  END IF;
END//
DELIMITER ;

CALL add_check_if_absent('sys_user', 'chk_user_role', "role IN ('STUDENT','TEACHER','ADMIN')");
CALL add_check_if_absent('sys_user', 'chk_user_status', 'status IN (0, 1)');
CALL add_check_if_absent('user_profile', 'chk_profile_score', 'score BETWEEN 0 AND 750');
CALL add_check_if_absent('user_profile', 'chk_profile_rank', 'rank_no IS NULL OR rank_no > 0');
CALL add_check_if_absent('user_profile', 'chk_profile_year', 'exam_year BETWEEN 2017 AND 2035');
CALL add_check_if_absent('volunteer_plan', 'chk_plan_status', 'status IN (1, 2, 3)');
CALL add_check_if_absent('volunteer_plan', 'chk_plan_score', 'score BETWEEN 0 AND 750');
CALL add_check_if_absent('volunteer_plan', 'chk_plan_rank', 'rank_no > 0');
CALL add_check_if_absent('volunteer_plan', 'chk_plan_items', 'item_count BETWEEN 0 AND 96');
CALL add_check_if_absent('volunteer_item', 'chk_item_seq', 'seq_no BETWEEN 1 AND 96');
CALL add_check_if_absent('volunteer_item', 'chk_item_tier', "tier IN ('CHONG','WEN','BAO')");
CALL add_check_if_absent('volunteer_item', 'chk_item_prob', 'probability IS NULL OR (probability >= 0 AND probability <= 100)');
CALL add_check_if_absent('log_recommend', 'chk_reco_cnt', 'result_count >= 0');
CALL add_check_if_absent('log_recommend', 'chk_reco_cost', 'cost_ms >= 0');
CALL add_check_if_absent('ai_message', 'chk_msg_role', "role IN ('user','assistant')");
CALL add_check_if_absent('sys_dict', 'chk_dict_status', 'status IN (0, 1)');

DROP PROCEDURE IF EXISTS add_check_if_absent;

-- 推荐日志在按位次查询时没有分数，按分数查询时位次由一分一段换算后写入
ALTER TABLE log_recommend
  MODIFY COLUMN score DECIMAL(6,2) NULL COMMENT '考生分数，按位次查询时为空',
  MODIFY COLUMN rank_no INT UNSIGNED NULL COMMENT '考生位次';

SELECT 'users' AS item, COUNT(*) AS cnt FROM sys_user
UNION ALL SELECT 'checks', COUNT(*) FROM information_schema.table_constraints
  WHERE constraint_schema='gaokao_db' AND constraint_type='CHECK';
