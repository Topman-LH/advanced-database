-- 数据增量重灌：staging 重新生成后，维表 ID 会整体漂移，
-- 所以维表和事实表要一起清、一起灌，分区结构保持不动（已有 p2017–p2025）。
-- 用法：mysql --local-infile=1 -uroot -p gaokao_db < sql/06_reload_data.sql

SET NAMES utf8mb4;
SET foreign_key_checks = 0;
SET unique_checks = 0;
SET autocommit = 1;

TRUNCATE TABLE fact_major_admission;
TRUNCATE TABLE fact_enrollment_plan;
TRUNCATE TABLE fact_school_admission;
TRUNCATE TABLE fact_major_admission_archive;
TRUNCATE TABLE dim_score_rank;
TRUNCATE TABLE dim_school;
TRUNCATE TABLE dim_major;
TRUNCATE TABLE dim_batch;

TRUNCATE TABLE dim_province;
TRUNCATE TABLE dim_subject;

LOAD DATA LOCAL INFILE 'D:/workbuddy/database/data/staging/dim_province.tsv'
IGNORE INTO TABLE dim_province CHARACTER SET utf8mb4
FIELDS TERMINATED BY '\t' ESCAPED BY '\\'
LINES TERMINATED BY '\r\n' IGNORE 1 LINES
(id, province_name, province_code, region);

LOAD DATA LOCAL INFILE 'D:/workbuddy/database/data/staging/dim_subject.tsv'
IGNORE INTO TABLE dim_subject CHARACTER SET utf8mb4
FIELDS TERMINATED BY '\t' ESCAPED BY '\\'
LINES TERMINATED BY '\r\n' IGNORE 1 LINES
(id, subject_name, subject_code, category);

LOAD DATA LOCAL INFILE 'D:/workbuddy/database/data/staging/dim_batch.tsv'
IGNORE INTO TABLE dim_batch CHARACTER SET utf8mb4
FIELDS TERMINATED BY '\t' ESCAPED BY '\\'
LINES TERMINATED BY '\r\n' IGNORE 1 LINES
(id, batch_name, batch_code, level);

LOAD DATA LOCAL INFILE 'D:/workbuddy/database/data/staging/dim_school.tsv'
IGNORE INTO TABLE dim_school CHARACTER SET utf8mb4
FIELDS TERMINATED BY '\t' ESCAPED BY '\\'
LINES TERMINATED BY '\r\n' IGNORE 1 LINES
(id, school_name, province_id, city, nature, is_985, is_211);

LOAD DATA LOCAL INFILE 'D:/workbuddy/database/data/staging/dim_major.tsv'
IGNORE INTO TABLE dim_major CHARACTER SET utf8mb4
FIELDS TERMINATED BY '\t' ESCAPED BY '\\'
LINES TERMINATED BY '\r\n' IGNORE 1 LINES
(id, major_name, category, discipline, duration);

LOAD DATA LOCAL INFILE 'D:/workbuddy/database/data/staging/dim_score_rank.tsv'
IGNORE INTO TABLE dim_score_rank CHARACTER SET utf8mb4
FIELDS TERMINATED BY '\t' ESCAPED BY '\\'
LINES TERMINATED BY '\r\n' IGNORE 1 LINES
(id, province_id, dt_year, subject_id, score, rank_no, same_score_count);

LOAD DATA LOCAL INFILE 'D:/workbuddy/database/data/staging/fact_major_admission.tsv'
IGNORE INTO TABLE fact_major_admission CHARACTER SET utf8mb4
FIELDS TERMINATED BY '\t' ESCAPED BY '\\'
LINES TERMINATED BY '\r\n' IGNORE 1 LINES
(id, dt_year, province_id, subject_id, batch_id, school_id, major_id, major_group,
 min_score, min_rank, avg_score, admit_count, tuition);

LOAD DATA LOCAL INFILE 'D:/workbuddy/database/data/staging/fact_enrollment_plan.tsv'
IGNORE INTO TABLE fact_enrollment_plan CHARACTER SET utf8mb4
FIELDS TERMINATED BY '\t' ESCAPED BY '\\'
LINES TERMINATED BY '\r\n' IGNORE 1 LINES
(id, dt_year, province_id, subject_id, batch_id, school_id, major_id, major_group,
 plan_count, tuition);

LOAD DATA LOCAL INFILE 'D:/workbuddy/database/data/staging/fact_school_admission.tsv'
IGNORE INTO TABLE fact_school_admission CHARACTER SET utf8mb4
FIELDS TERMINATED BY '\t' ESCAPED BY '\\'
LINES TERMINATED BY '\r\n' IGNORE 1 LINES
(id, dt_year, province_id, subject_id, batch_id, school_id,
 min_score, min_rank, admit_count);

SET unique_checks = 1;
SET foreign_key_checks = 1;

SELECT 'fact_major_admission' AS tbl, COUNT(*) AS rows_cnt FROM fact_major_admission
UNION ALL SELECT 'fact_enrollment_plan', COUNT(*) FROM fact_enrollment_plan
UNION ALL SELECT 'fact_school_admission', COUNT(*) FROM fact_school_admission
UNION ALL SELECT 'dim_school', COUNT(*) FROM dim_school
UNION ALL SELECT 'dim_major', COUNT(*) FROM dim_major
UNION ALL SELECT 'dim_score_rank', COUNT(*) FROM dim_score_rank
UNION ALL SELECT 'dim_batch', COUNT(*) FROM dim_batch;
