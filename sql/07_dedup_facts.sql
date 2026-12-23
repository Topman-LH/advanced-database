-- =============================================================
-- 事实表业务键去重：把重复明细聚合成声明的粒度
-- 粒度：省份 × 年份 × 科类 × 批次 × 院校 × 专业 一行
-- 取值规则：
--   min_score  = 组内最小（录取门槛）
--   min_rank   = 最低分那条的位次；同分取位次最靠后的（最宽松）
--   admit_count= 组内求和（含 NULL 按 0）
--   avg_score  = 组内平均，仅当组内有值
--   tuition    = 组内最大值（多数为空，取非空）
-- 用法：mysql --default-character-set=utf8mb4 gaokao_db < sql/07_dedup_facts.sql
-- =============================================================
USE gaokao_db;

DROP TABLE IF EXISTS fact_major_admission_new;
CREATE TABLE fact_major_admission_new LIKE fact_major_admission;
ALTER TABLE fact_major_admission_new
  DROP INDEX idx_reco,
  DROP INDEX idx_school_year,
  DROP INDEX idx_cover,
  DROP INDEX idx_stats_cover,
  DROP INDEX idx_trend;

INSERT INTO fact_major_admission_new
  (dt_year, province_id, subject_id, batch_id, school_id, major_id, major_group,
   min_score, avg_score, min_rank, admit_count, tuition)
SELECT dt_year, province_id, subject_id, batch_id, school_id, major_id, major_group,
       min_score, avg_score_grp, min_rank, admit_cnt, tuition
FROM (
  SELECT f.dt_year, f.province_id, f.subject_id, f.batch_id, f.school_id, f.major_id, f.major_group,
         f.min_score, f.min_rank, f.tuition,
         CASE WHEN f.avg_score IS NULL THEN NULL ELSE f.avg_score END AS avg_score,
         ROW_NUMBER() OVER (
           PARTITION BY f.province_id, f.dt_year, f.subject_id, f.batch_id, f.school_id, f.major_id
           ORDER BY f.min_score IS NULL, f.min_score, f.min_rank DESC, f.id
         ) AS rn,
         SUM(COALESCE(f.admit_count, 0)) OVER (
           PARTITION BY f.province_id, f.dt_year, f.subject_id, f.batch_id, f.school_id, f.major_id
         ) AS admit_cnt,
         ROUND(AVG(f.avg_score) OVER (
           PARTITION BY f.province_id, f.dt_year, f.subject_id, f.batch_id, f.school_id, f.major_id
         ), 2) AS avg_score_grp
  FROM fact_major_admission f
) t
WHERE rn = 1;
