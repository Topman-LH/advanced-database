USE gaokao_db;

-- 1. 批次空值归入「未标注批次」（原库里是手工插的一行，这次补成脚本）
INSERT INTO dim_batch (id, batch_name, batch_code, level)
VALUES (358, '未标注批次', 'B999', NULL)
ON DUPLICATE KEY UPDATE batch_name = VALUES(batch_name);
UPDATE fact_major_admission  SET batch_id = 358 WHERE batch_id = 0;
UPDATE fact_enrollment_plan  SET batch_id = 358 WHERE batch_id = 0;
UPDATE fact_school_admission SET batch_id = 358 WHERE batch_id = 0;

-- 2. 省份大区补齐
UPDATE dim_province SET region = '华北'   WHERE province_name IN ('北京','天津','河北','山西','内蒙古');
UPDATE dim_province SET region = '东北'   WHERE province_name IN ('辽宁','吉林','黑龙江');
UPDATE dim_province SET region = '华东'   WHERE province_name IN ('上海','江苏','浙江','安徽','福建','江西','山东');
UPDATE dim_province SET region = '华中'   WHERE province_name IN ('河南','湖北','湖南');
UPDATE dim_province SET region = '华南'   WHERE province_name IN ('广东','广西','海南');
UPDATE dim_province SET region = '西南'   WHERE province_name IN ('重庆','四川','贵州','云南','西藏');
UPDATE dim_province SET region = '西北'   WHERE province_name IN ('陕西','甘肃','青海','宁夏','新疆');
UPDATE dim_province SET region = '港澳台' WHERE province_name IN ('香港','澳门','台湾');

-- 3. 超范围分数置空（海南 900 分制，id=21，不动）
UPDATE fact_major_admission SET min_score = NULL
WHERE min_score > 750 AND province_id <> 21;

-- 4. 平均分低于最低分的不可信，置空
UPDATE fact_major_admission SET avg_score = NULL
WHERE min_score IS NOT NULL AND avg_score IS NOT NULL AND min_score > avg_score;

-- 5. 计划表里指向已合并院校、已删专业的 2 行，删掉
DELETE FROM fact_enrollment_plan
WHERE school_id NOT IN (SELECT id FROM dim_school)
   OR major_id  NOT IN (SELECT id FROM dim_major);

SELECT 'batch' t, COUNT(*) c FROM dim_batch
UNION ALL SELECT 'province_no_region', COUNT(*) FROM dim_province WHERE region IS NULL
UNION ALL SELECT 'adm', COUNT(*) FROM fact_major_admission
UNION ALL SELECT 'plan', COUNT(*) FROM fact_enrollment_plan
UNION ALL SELECT 'adm_over750', COUNT(*) FROM fact_major_admission WHERE min_score > 750
UNION ALL SELECT 'adm_avg_lt_min', COUNT(*) FROM fact_major_admission WHERE min_score > avg_score;
