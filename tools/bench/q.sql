SELECT COUNT(*) FROM fact_major_admission;
SELECT school_id, major_id, min_score, min_rank FROM fact_major_admission WHERE province_id=24 AND dt_year=2025 AND subject_id=1 AND min_rank BETWEEN 20000 AND 30000 ORDER BY min_rank LIMIT 30;
SELECT id, school_id FROM fact_major_admission WHERE province_id=24 AND dt_year=2025 AND subject_id=1 ORDER BY id LIMIT 1000000, 20;
SELECT batch_id, COUNT(*) c FROM fact_major_admission WHERE province_id=16 AND dt_year=2024 AND subject_id=1 GROUP BY batch_id ORDER BY c DESC;
SELECT id, school_name FROM dim_school WHERE school_name LIKE '%大学%' LIMIT 10;
SELECT f.school_id, f.major_id, f.min_score, f.min_rank, m.major_name FROM fact_major_admission f JOIN dim_major m ON m.id=f.major_id WHERE f.province_id=24 AND f.dt_year=2025 AND f.subject_id=1 AND f.school_id=100 LIMIT 50;
