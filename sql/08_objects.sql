-- =============================================================
-- 数据库对象补齐：视图、触发器、全文索引
-- 对应设计文档第五章「索引设计」与 4.3「触发器」
-- 用法：mysql --default-character-set=utf8mb4 gaokao_db < sql/08_objects.sql
-- =============================================================
USE gaokao_db;

-- -------------------------------------------------------------
-- 一、视图
-- -------------------------------------------------------------

-- 1. 每所院校在各省最新一年的投档线。院校详情页与地图页要的就是这个，
--    原来每次都在应用层拼「先查最大年份再回查」，做成视图后一条 SQL 出结果。
DROP VIEW IF EXISTS v_school_latest_admission;
CREATE VIEW v_school_latest_admission AS
SELECT f.school_id, f.province_id, f.subject_id, f.dt_year,
       f.min_score, f.min_rank, f.admit_count, b.batch_name
FROM (
  SELECT school_id, province_id, subject_id, dt_year, min_score, min_rank, admit_count, batch_id,
         ROW_NUMBER() OVER (PARTITION BY school_id, province_id, subject_id
                            ORDER BY dt_year DESC) AS rn
  FROM fact_school_admission
) f
JOIN dim_batch b ON b.id = f.batch_id
WHERE f.rn = 1;

-- 2. 推荐候选池。把院校标签、所在地、专业规范名一次拼好，
--    应用层的推荐 SQL 直接按 省/年/科类/位次区间 过滤。
DROP VIEW IF EXISTS v_reco_pool;
CREATE VIEW v_reco_pool AS
SELECT f.province_id, f.dt_year, f.subject_id, f.batch_id,
       f.school_id, s.school_name, s.province_id AS school_province_id, s.city,
       s.school_type, s.level, s.is_985, s.is_211, s.is_double_first,
       f.major_id, m.std_name AS major_name, m.category,
       f.min_score, f.min_rank, f.admit_count
FROM fact_major_admission f
JOIN dim_school s ON s.id = f.school_id
JOIN dim_major  m ON m.id = f.major_id;

-- 3. 专业名清洗结果：原文名 → 规范名，按规范名归并后看有多少变体。
DROP VIEW IF EXISTS v_major_std;
CREATE VIEW v_major_std AS
SELECT std_name,
       COUNT(*)                    AS variant_count,
       COUNT(DISTINCT category)    AS category_count,
       GROUP_CONCAT(DISTINCT category ORDER BY category SEPARATOR '/') AS categories,
       MIN(major_name)             AS sample_raw_name
FROM dim_major
GROUP BY std_name;

-- 4. 数据覆盖矩阵：省 × 年 的计划/录取/投档/位次行数，缺位次占比。
--    哪一年哪一省缺数据，查这一张就够，不用逐个 count。
DROP VIEW IF EXISTS v_province_year_coverage;
CREATE VIEW v_province_year_coverage AS
SELECT p.province_name,
       y.dt_year,
       COALESCE(pl.cnt, 0)                                   AS plan_rows,
       COALESCE(ma.cnt, 0)                                   AS admission_rows,
       COALESCE(sa.cnt, 0)                                   AS school_rows,
       COALESCE(sr.cnt, 0)                                   AS rank_rows,
       ROUND(100 * COALESCE(ma.null_rank, 0) / NULLIF(ma.cnt, 0), 1) AS null_rank_pct
FROM dim_province p
JOIN (SELECT DISTINCT dt_year FROM fact_major_admission) y
LEFT JOIN (SELECT province_id, dt_year, COUNT(*) cnt FROM fact_enrollment_plan GROUP BY province_id, dt_year) pl
       ON pl.province_id = p.id AND pl.dt_year = y.dt_year
LEFT JOIN (SELECT province_id, dt_year, COUNT(*) cnt,
                  SUM(min_rank IS NULL) null_rank
           FROM fact_major_admission GROUP BY province_id, dt_year) ma
       ON ma.province_id = p.id AND ma.dt_year = y.dt_year
LEFT JOIN (SELECT province_id, dt_year, COUNT(*) cnt FROM fact_school_admission GROUP BY province_id, dt_year) sa
       ON sa.province_id = p.id AND sa.dt_year = y.dt_year
LEFT JOIN (SELECT province_id, dt_year, COUNT(*) cnt FROM dim_score_rank GROUP BY province_id, dt_year) sr
       ON sr.province_id = p.id AND sr.dt_year = y.dt_year
WHERE p.id <= 31;

-- 5. 表规模。系统状态页原来在应用层拼 information_schema 查询，改成视图后
--    接口只写 SELECT * FROM v_table_size。
DROP VIEW IF EXISTS v_table_size;
CREATE VIEW v_table_size AS
SELECT table_name,
       table_rows,
       ROUND(data_length / 1048576, 2)  AS data_mb,
       ROUND(index_length / 1048576, 2) AS index_mb,
       ROUND((data_length + index_length) / 1048576, 2) AS total_mb,
       engine, table_collation
FROM information_schema.tables
WHERE table_schema = 'gaokao_db';

-- -------------------------------------------------------------
-- 二、触发器：志愿方案的增删改写入审计日志
-- 设计文档 4.3 写了「log_audit 不写在业务代码里，由触发器写入」，此前库中一个触发器都没有。
-- -------------------------------------------------------------
DROP TRIGGER IF EXISTS trg_plan_ins;
DROP TRIGGER IF EXISTS trg_plan_upd;
DROP TRIGGER IF EXISTS trg_plan_del;
DROP TRIGGER IF EXISTS trg_item_ins;
DROP TRIGGER IF EXISTS trg_item_upd;
DROP TRIGGER IF EXISTS trg_item_del;

DELIMITER $$

CREATE TRIGGER trg_plan_ins AFTER INSERT ON volunteer_plan
FOR EACH ROW
BEGIN
  INSERT INTO log_audit (table_name, action_type, record_id, new_value, operator)
  VALUES ('volunteer_plan', 'INSERT', NEW.id,
          CONCAT('plan_no=', NEW.plan_no, ';user_id=', NEW.user_id,
                 ';score=', NEW.score, ';rank=', NEW.rank_no, ';items=', NEW.item_count),
          'trigger');
END$$

CREATE TRIGGER trg_plan_upd AFTER UPDATE ON volunteer_plan
FOR EACH ROW
BEGIN
  INSERT INTO log_audit (table_name, action_type, record_id, old_value, new_value, operator)
  VALUES ('volunteer_plan', 'UPDATE', NEW.id,
          CONCAT('status=', OLD.status, ';items=', OLD.item_count, ';ver=', OLD.version),
          CONCAT('status=', NEW.status, ';items=', NEW.item_count, ';ver=', NEW.version),
          'trigger');
END$$

CREATE TRIGGER trg_plan_del AFTER DELETE ON volunteer_plan
FOR EACH ROW
BEGIN
  INSERT INTO log_audit (table_name, action_type, record_id, old_value, operator)
  VALUES ('volunteer_plan', 'DELETE', OLD.id,
          CONCAT('plan_no=', OLD.plan_no, ';user_id=', OLD.user_id), 'trigger');
END$$

CREATE TRIGGER trg_item_ins AFTER INSERT ON volunteer_item
FOR EACH ROW
BEGIN
  INSERT INTO log_audit (table_name, action_type, record_id, new_value, operator)
  VALUES ('volunteer_item', 'INSERT', NEW.id,
          CONCAT('plan=', NEW.plan_id, ';seq=', NEW.seq_no, ';school=', NEW.school_id,
                 ';major=', NEW.major_id, ';tier=', NEW.tier),
          'trigger');
END$$

CREATE TRIGGER trg_item_upd AFTER UPDATE ON volunteer_item
FOR EACH ROW
BEGIN
  INSERT INTO log_audit (table_name, action_type, record_id, old_value, new_value, operator)
  VALUES ('volunteer_item', 'UPDATE', NEW.id,
          CONCAT('seq=', OLD.seq_no, ';school=', OLD.school_id, ';major=', OLD.major_id),
          CONCAT('seq=', NEW.seq_no, ';school=', NEW.school_id, ';major=', NEW.major_id),
          'trigger');
END$$

CREATE TRIGGER trg_item_del AFTER DELETE ON volunteer_item
FOR EACH ROW
BEGIN
  INSERT INTO log_audit (table_name, action_type, record_id, old_value, operator)
  VALUES ('volunteer_item', 'DELETE', OLD.id,
          CONCAT('plan=', OLD.plan_id, ';seq=', OLD.seq_no), 'trigger');
END$$

DELIMITER ;

-- -------------------------------------------------------------
-- 三、索引
-- -------------------------------------------------------------
-- 校名搜索原来只有 LIKE '%大学%'，只能全索引扫描。ngram 全文索引让
-- MATCH ... AGAINST 走倒排，两千多所院校上差异不明显，但套路与百万级一致。
-- 先判断是否已存在，避免重复执行报错。
SET @has_ft = (SELECT COUNT(*) FROM information_schema.statistics
               WHERE table_schema='gaokao_db' AND table_name='dim_school'
                 AND index_name='idx_school_ft');
SET @sql = IF(@has_ft = 0,
  'ALTER TABLE dim_school ADD FULLTEXT INDEX idx_school_ft (school_name) WITH PARSER ngram',
  'SELECT ''idx_school_ft already exists'' AS msg');
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

-- idx_school_tag (is_985,is_211) 被 idx_tag (is_985,is_211,is_double_first) 完整覆盖，属冗余索引，
-- 保留只会拖慢写入、多占空间。
SET @has_dup = (SELECT COUNT(*) FROM information_schema.statistics
                WHERE table_schema='gaokao_db' AND table_name='dim_school'
                  AND index_name='idx_school_tag');
SET @sql = IF(@has_dup > 0, 'ALTER TABLE dim_school DROP INDEX idx_school_tag',
              'SELECT ''idx_school_tag already dropped'' AS msg');
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

-- 专业规范名索引，供按标准专业名聚合与筛选
SET @has_std = (SELECT COUNT(*) FROM information_schema.statistics
                WHERE table_schema='gaokao_db' AND table_name='dim_major'
                  AND index_name='idx_major_std');
SET @sql = IF(@has_std = 0,
  'ALTER TABLE dim_major ADD INDEX idx_major_std (std_name)',
  'SELECT ''idx_major_std already exists'' AS msg');
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;
