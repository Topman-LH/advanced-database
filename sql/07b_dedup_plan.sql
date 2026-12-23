-- =============================================================
-- 招生计划事实表去重：粒度 省 × 年 × 科类 × 批次 × 院校 × 专业
-- plan_count 求和，tuition / remark 取组内第一条非空
-- 用法：mysql --default-character-set=utf8mb4 gaokao_db < sql/07b_dedup_plan.sql
-- =============================================================
USE gaokao_db;

DROP TABLE IF EXISTS fact_enrollment_plan_new;
CREATE TABLE fact_enrollment_plan_new LIKE fact_enrollment_plan;
ALTER TABLE fact_enrollment_plan_new
  DROP INDEX idx_plan_query,
  DROP INDEX idx_plan_major;

INSERT INTO fact_enrollment_plan_new
  (dt_year, province_id, subject_id, batch_id, school_id, major_id, major_group,
   plan_count, tuition, remark, create_time)
SELECT dt_year, province_id, subject_id, batch_id, school_id, major_id, major_group,
       plan_sum, tuition, remark, create_time
FROM (
  SELECT f.dt_year, f.province_id, f.subject_id, f.batch_id, f.school_id, f.major_id,
         f.major_group, f.tuition, f.remark, f.create_time,
         ROW_NUMBER() OVER (
           PARTITION BY f.province_id, f.dt_year, f.subject_id, f.batch_id, f.school_id, f.major_id
           ORDER BY f.id
         ) AS rn,
         SUM(COALESCE(f.plan_count, 0)) OVER (
           PARTITION BY f.province_id, f.dt_year, f.subject_id, f.batch_id, f.school_id, f.major_id
         ) AS plan_sum
  FROM fact_enrollment_plan f
) t
WHERE rn = 1;
