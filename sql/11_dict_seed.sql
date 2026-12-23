-- 11_dict_seed.sql
-- 目的：把散落在各维度表里的码值登记到 sys_dict，让"字典表统一管理码值"这条设计真正成立。
-- 只登记已经在库里实际出现过的取值，不造码。
-- 可重复执行：uk_dict(dict_type, dict_code) 冲突时更新标签与排序号。

SET NAMES utf8mb4;

-- 1. 批次：dim_batch 全量 355 条，批次编码即 dict_code
INSERT INTO sys_dict (dict_type, dict_code, dict_label, sort_no, status)
SELECT 'batch', b.batch_code, b.batch_name, b.id, 1
FROM dim_batch b
WHERE b.batch_code IS NOT NULL AND b.batch_code <> ''
ON DUPLICATE KEY UPDATE dict_label = VALUES(dict_label), sort_no = VALUES(sort_no), status = 1;

-- 2. 科类：dim_subject 7 条
INSERT INTO sys_dict (dict_type, dict_code, dict_label, sort_no, status)
SELECT 'subject', s.subject_code, s.subject_name, s.id, 1
FROM dim_subject s
ON DUPLICATE KEY UPDATE dict_label = VALUES(dict_label), sort_no = VALUES(sort_no), status = 1;

-- 3. 院校类型：按实际院校数排序，数量多的排前面
INSERT INTO sys_dict (dict_type, dict_code, dict_label, sort_no, status)
SELECT 'school_type', t.school_type, t.school_type,
       ROW_NUMBER() OVER (ORDER BY t.cnt DESC, t.school_type), 1
FROM (SELECT school_type, COUNT(*) cnt FROM dim_school
      WHERE school_type IS NOT NULL AND school_type <> '' GROUP BY school_type) t
ON DUPLICATE KEY UPDATE sort_no = VALUES(sort_no), status = 1;

-- 4. 办学性质
INSERT INTO sys_dict (dict_type, dict_code, dict_label, sort_no, status)
SELECT 'nature', n.nature, n.nature,
       ROW_NUMBER() OVER (ORDER BY n.cnt DESC, n.nature), 1
FROM (SELECT nature, COUNT(*) cnt FROM dim_school
      WHERE nature IS NOT NULL AND nature <> '' GROUP BY nature) n
ON DUPLICATE KEY UPDATE sort_no = VALUES(sort_no), status = 1;

-- 5. 办学层次
INSERT INTO sys_dict (dict_type, dict_code, dict_label, sort_no, status)
SELECT 'level', l.level, l.level,
       ROW_NUMBER() OVER (ORDER BY l.cnt DESC, l.level), 1
FROM (SELECT level, COUNT(*) cnt FROM dim_school
      WHERE level IS NOT NULL AND level <> '' GROUP BY level) l
ON DUPLICATE KEY UPDATE sort_no = VALUES(sort_no), status = 1;

-- 6. 院校标签：985 / 211 / 双一流（码与标签分开，前端筛选用码，展示用标签）
INSERT INTO sys_dict (dict_type, dict_code, dict_label, sort_no, status) VALUES
  ('tag', '985',    '985 工程',      1, 1),
  ('tag', '211',    '211 工程',      2, 1),
  ('tag', 'dfc',    '双一流',        3, 1)
ON DUPLICATE KEY UPDATE dict_label = VALUES(dict_label), sort_no = VALUES(sort_no), status = 1;

-- 7. 志愿梯度档位，与推荐算法 MIN_SPAN 三档对应
INSERT INTO sys_dict (dict_type, dict_code, dict_label, sort_no, status) VALUES
  ('gradient', 'chong', '冲', 1, 1),
  ('gradient', 'wen',   '稳', 2, 1),
  ('gradient', 'bao',   '保', 3, 1)
ON DUPLICATE KEY UPDATE dict_label = VALUES(dict_label), sort_no = VALUES(sort_no), status = 1;

-- 8. 方案状态，与 volunteer_plan.status 取值对应
INSERT INTO sys_dict (dict_type, dict_code, dict_label, sort_no, status) VALUES
  ('plan_status', 'draft',    '草稿',   1, 1),
  ('plan_status', 'saved',    '已保存', 2, 1),
  ('plan_status', 'archived', '已归档', 3, 1)
ON DUPLICATE KEY UPDATE dict_label = VALUES(dict_label), sort_no = VALUES(sort_no), status = 1;

SELECT dict_type, COUNT(*) AS cnt, MIN(dict_label) AS sample
FROM sys_dict GROUP BY dict_type ORDER BY dict_type;
