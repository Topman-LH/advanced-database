-- =============================================================
-- 存储过程与函数：把「事务」和「换算」下沉到数据库层
-- 对应设计文档第七章「事务与并发」的落地点
-- 用法：mysql --default-character-set=utf8mb4 gaokao_db < sql/09_routines.sql
-- =============================================================
USE gaokao_db;

DROP FUNCTION IF EXISTS fn_rank_to_score;
DROP FUNCTION IF EXISTS fn_score_to_rank;
DROP PROCEDURE IF EXISTS sp_save_plan;
DROP PROCEDURE IF EXISTS sp_clone_plan;

DELIMITER $$

-- 位次 → 分数：取「累计位次刚好覆盖该位次」的那一档分数。
-- 一分一段表里分数越低位次越大，所以按 rank_no 升序取第一条 rank_no >= p_rank 的记录。
CREATE FUNCTION fn_rank_to_score(p_province INT, p_year SMALLINT, p_subject INT, p_rank INT)
RETURNS SMALLINT
DETERMINISTIC
READS SQL DATA
BEGIN
  DECLARE v_score SMALLINT DEFAULT NULL;
  SELECT score INTO v_score
  FROM dim_score_rank
  WHERE province_id = p_province AND dt_year = p_year AND subject_id = p_subject
    AND rank_no >= p_rank
  ORDER BY rank_no ASC
  LIMIT 1;
  RETURN v_score;
END$$

-- 分数 → 位次：同分取该分数段的累计位次
CREATE FUNCTION fn_score_to_rank(p_province INT, p_year SMALLINT, p_subject INT, p_score SMALLINT)
RETURNS INT
DETERMINISTIC
READS SQL DATA
BEGIN
  DECLARE v_rank INT DEFAULT NULL;
  SELECT MAX(rank_no) INTO v_rank
  FROM dim_score_rank
  WHERE province_id = p_province AND dt_year = p_year AND subject_id = p_subject
    AND score = p_score;
  RETURN v_rank;
END$$

-- 保存志愿方案：主表 + 明细必须在同一事务里，任一条失败整体回滚。
-- 明细用 JSON 传，例如
--   '[{"seq":1,"tier":"CHONG","school":131,"major":10620,"score":658,"rank":64},{"seq":2,...}]'
-- 返回新建方案的 id；失败时不返回，异常抛给调用方。
CREATE PROCEDURE sp_save_plan(
  IN  p_user_id     BIGINT UNSIGNED,
  IN  p_province_id INT UNSIGNED,
  IN  p_subject_id  INT UNSIGNED,
  IN  p_year        SMALLINT UNSIGNED,
  IN  p_score       DECIMAL(6,2),
  IN  p_rank        INT UNSIGNED,
  IN  p_title       VARCHAR(64),
  IN  p_items       JSON,
  OUT p_plan_id     BIGINT UNSIGNED
)
BEGIN
  DECLARE v_cnt INT DEFAULT 0;

  DECLARE EXIT HANDLER FOR SQLEXCEPTION
  BEGIN
    ROLLBACK;
    RESIGNAL;
  END;

  START TRANSACTION;

  INSERT INTO volunteer_plan (user_id, plan_no, title, exam_year, province_id, subject_id,
                              score, rank_no, item_count, status)
  VALUES (p_user_id,
          CONCAT('PL', DATE_FORMAT(NOW(), '%Y%m%d'), LPAD(FLOOR(RAND() * 100000), 5, '0')),
          p_title, p_year, p_province_id, p_subject_id, p_score, p_rank,
          JSON_LENGTH(p_items), 1);

  SET p_plan_id = LAST_INSERT_ID();

  INSERT INTO volunteer_item (plan_id, seq_no, tier, school_id, major_id,
                              ref_min_score, ref_min_rank, probability)
  SELECT p_plan_id,
         jt.seq_no, jt.tier, jt.school_id, jt.major_id,
         jt.ref_min_score, jt.ref_min_rank, jt.probability
  FROM JSON_TABLE (p_items, '$[*]' COLUMNS (
         seq_no        SMALLINT UNSIGNED PATH '$.seq',
         tier          VARCHAR(8)        PATH '$.tier',
         school_id     INT UNSIGNED      PATH '$.school',
         major_id      INT UNSIGNED      PATH '$.major',
         ref_min_score DECIMAL(6,2)      PATH '$.score',
         ref_min_rank  INT UNSIGNED      PATH '$.rank',
         probability   DECIMAL(5,2)      PATH '$.prob'
       )) jt;

  SELECT COUNT(*) INTO v_cnt FROM volunteer_item WHERE plan_id = p_plan_id;
  IF v_cnt <> JSON_LENGTH(p_items) THEN
    SIGNAL SQLSTATE '45000'
      SET MESSAGE_TEXT = '志愿明细条数与入参不一致，事务回滚';
  END IF;

  UPDATE volunteer_plan SET item_count = v_cnt WHERE id = p_plan_id;

  COMMIT;
END$$

-- 复制方案：验证「读旧方案 + 写新方案」在事务内的一致性
CREATE PROCEDURE sp_clone_plan(IN p_src_plan BIGINT UNSIGNED, IN p_title VARCHAR(64),
                               OUT p_new_plan BIGINT UNSIGNED)
BEGIN
  DECLARE v_user BIGINT UNSIGNED;
  DECLARE v_prov INT UNSIGNED;
  DECLARE v_subj INT UNSIGNED;
  DECLARE v_year SMALLINT UNSIGNED;
  DECLARE v_score DECIMAL(6,2);
  DECLARE v_rank INT UNSIGNED;
  DECLARE v_cnt INT DEFAULT 0;

  DECLARE EXIT HANDLER FOR SQLEXCEPTION
  BEGIN
    ROLLBACK;
    RESIGNAL;
  END;

  START TRANSACTION;

  SELECT user_id, province_id, subject_id, exam_year, score, rank_no
    INTO v_user, v_prov, v_subj, v_year, v_score, v_rank
  FROM volunteer_plan WHERE id = p_src_plan FOR UPDATE;

  INSERT INTO volunteer_plan (user_id, plan_no, title, exam_year, province_id, subject_id,
                              score, rank_no, item_count, status)
  VALUES (v_user, CONCAT('PL', DATE_FORMAT(NOW(), '%Y%m%d'), LPAD(FLOOR(RAND() * 100000), 5, '0')),
          p_title, v_year, v_prov, v_subj, v_score, v_rank, 0, 1);
  SET p_new_plan = LAST_INSERT_ID();

  INSERT INTO volunteer_item (plan_id, seq_no, tier, school_id, major_id,
                              ref_min_score, ref_min_rank, probability)
  SELECT p_new_plan, seq_no, tier, school_id, major_id, ref_min_score, ref_min_rank, probability
  FROM volunteer_item WHERE plan_id = p_src_plan;

  SELECT COUNT(*) INTO v_cnt FROM volunteer_item WHERE plan_id = p_new_plan;
  UPDATE volunteer_plan SET item_count = v_cnt WHERE id = p_new_plan;

  COMMIT;
END$$

DELIMITER ;
