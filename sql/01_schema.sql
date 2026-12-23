-- =============================================================
-- 高考志愿智能推荐系统 · 数据库建表脚本
-- MySQL 8.0.29 / InnoDB / utf8mb4
-- 表数：20（维度 6、事实 4、业务 8、支撑 2）
-- 说明：事实表按 dt_year 分区，MySQL 分区表不支持外键，
--       因此事实表用应用层 + 导入校验保证引用完整，维度与业务表用物理外键。
-- =============================================================

DROP DATABASE IF EXISTS gaokao_db;
CREATE DATABASE gaokao_db
  DEFAULT CHARACTER SET utf8mb4
  DEFAULT COLLATE utf8mb4_0900_ai_ci;
USE gaokao_db;

SET NAMES utf8mb4;
SET FOREIGN_KEY_CHECKS = 0;

-- -------------------------------------------------------------
-- 一、维度层（6 张）
-- -------------------------------------------------------------

CREATE TABLE dim_province (
  id            INT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '省份ID',
  province_name VARCHAR(32)  NOT NULL COMMENT '省份名称',
  province_code VARCHAR(32)  NOT NULL COMMENT '拼音编码，与源数据目录一致',
  region        VARCHAR(16)  DEFAULT NULL COMMENT '大区',
  PRIMARY KEY (id),
  UNIQUE KEY uk_province_code (province_code),
  UNIQUE KEY uk_province_name (province_name)
) ENGINE=InnoDB COMMENT='省份维度';

CREATE TABLE dim_subject (
  id           INT UNSIGNED NOT NULL AUTO_INCREMENT,
  subject_name VARCHAR(16) NOT NULL COMMENT '物理类/历史类/理科/文科',
  subject_code VARCHAR(16) NOT NULL,
  category     VARCHAR(16) NOT NULL COMMENT 'science/arts',
  PRIMARY KEY (id),
  UNIQUE KEY uk_subject_code (subject_code)
) ENGINE=InnoDB COMMENT='科类维度';

CREATE TABLE dim_batch (
  id         INT UNSIGNED NOT NULL AUTO_INCREMENT,
  batch_name VARCHAR(32) NOT NULL COMMENT '本科批/专科批/提前批',
  batch_code VARCHAR(32) NOT NULL,
  level      TINYINT UNSIGNED DEFAULT NULL COMMENT '1本科 2专科 3提前',
  PRIMARY KEY (id),
  UNIQUE KEY uk_batch_code (batch_code)
) ENGINE=InnoDB COMMENT='批次维度';

CREATE TABLE dim_school (
  id           INT UNSIGNED NOT NULL AUTO_INCREMENT,
  school_name  VARCHAR(128) NOT NULL COMMENT '院校名称',
  province_id  INT UNSIGNED DEFAULT NULL COMMENT '所在地省份',
  city         VARCHAR(32)  DEFAULT NULL COMMENT '所在地级市',
  school_type  VARCHAR(16)  DEFAULT NULL COMMENT '综合/理工/师范/医药',
  nature       VARCHAR(16)  DEFAULT NULL COMMENT '公办/民办',
  level        VARCHAR(16)  DEFAULT NULL COMMENT '本科/专科',
  is_985       TINYINT(1) NOT NULL DEFAULT 0,
  is_211       TINYINT(1) NOT NULL DEFAULT 0,
  is_double_first TINYINT(1) NOT NULL DEFAULT 0,
  intro        VARCHAR(500) DEFAULT NULL,
  create_time  DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  update_time  DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  lng          DECIMAL(10,5) DEFAULT NULL COMMENT '经度，地图打点用',
  lat          DECIMAL(10,5) DEFAULT NULL COMMENT '纬度',
  PRIMARY KEY (id),
  UNIQUE KEY uk_school_name (school_name),
  KEY idx_school_province (province_id),
  KEY idx_tag (is_985, is_211, is_double_first),
  KEY idx_type (school_type),
  KEY idx_nature_level (nature, level),
  KEY idx_geo (lng, lat),
  FULLTEXT KEY idx_school_ft (school_name) WITH PARSER ngram
) ENGINE=InnoDB COMMENT='院校维度';

CREATE TABLE dim_major (
  id           INT UNSIGNED NOT NULL AUTO_INCREMENT,
  major_name   VARCHAR(128) NOT NULL COMMENT '专业名原文，含源数据的招生备注',
  std_name     VARCHAR(64)  DEFAULT NULL COMMENT '规范专业名，去掉办学地点/身高/学费等备注后的名字',
  category     VARCHAR(32)  DEFAULT NULL COMMENT '门类，如工学',
  discipline   VARCHAR(64)  DEFAULT NULL COMMENT '专业类',
  duration     TINYINT UNSIGNED DEFAULT 4 COMMENT '学制年数',
  PRIMARY KEY (id),
  UNIQUE KEY uk_major_name (major_name),
  KEY idx_major_category (category),
  KEY idx_major_std (std_name)
) ENGINE=InnoDB COMMENT='专业维度';

CREATE TABLE dim_score_rank (
  id                BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  province_id       INT UNSIGNED NOT NULL,
  dt_year           SMALLINT UNSIGNED NOT NULL,
  subject_id        INT UNSIGNED NOT NULL,
  score             SMALLINT UNSIGNED NOT NULL COMMENT '分数',
  rank_no           INT UNSIGNED NOT NULL COMMENT '累计位次',
  same_score_count  INT UNSIGNED DEFAULT 0 COMMENT '同分人数',
  PRIMARY KEY (id),
  UNIQUE KEY uk_rank (province_id, dt_year, subject_id, score),
  KEY idx_rank_lookup (province_id, dt_year, subject_id, rank_no)
) ENGINE=InnoDB COMMENT='一分一段表';

-- -------------------------------------------------------------
-- 二、事实层（4 张，按年份分区，不用外键）
-- -------------------------------------------------------------

CREATE TABLE fact_enrollment_plan (
  id           BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  dt_year      SMALLINT UNSIGNED NOT NULL,
  province_id  INT UNSIGNED NOT NULL,
  subject_id   INT UNSIGNED NOT NULL,
  batch_id     INT UNSIGNED NOT NULL,
  school_id    INT UNSIGNED NOT NULL,
  major_id     INT UNSIGNED NOT NULL,
  major_group  VARCHAR(64) DEFAULT NULL COMMENT '专业组代码',
  plan_count   INT UNSIGNED DEFAULT 0 COMMENT '计划数',
  tuition      DECIMAL(10,2) DEFAULT NULL,
  remark       VARCHAR(255) DEFAULT NULL,
  create_time  DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id, dt_year),
  KEY idx_plan_query (province_id, dt_year, subject_id, school_id),
  KEY idx_plan_major (major_id, dt_year)
) ENGINE=InnoDB
COMMENT='招生计划事实表'
PARTITION BY RANGE (dt_year) (
  PARTITION p2017 VALUES LESS THAN (2018),
  PARTITION p2018 VALUES LESS THAN (2019),
  PARTITION p2019 VALUES LESS THAN (2020),
  PARTITION p2020 VALUES LESS THAN (2021),
  PARTITION p2021 VALUES LESS THAN (2022),
  PARTITION p2022 VALUES LESS THAN (2023),
  PARTITION p2023 VALUES LESS THAN (2024),
  PARTITION p2024 VALUES LESS THAN (2025),
  PARTITION p2025 VALUES LESS THAN (2026),
  PARTITION pmax  VALUES LESS THAN MAXVALUE
);

CREATE TABLE fact_major_admission (
  id           BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  dt_year      SMALLINT UNSIGNED NOT NULL,
  province_id  INT UNSIGNED NOT NULL,
  subject_id   INT UNSIGNED NOT NULL,
  batch_id     INT UNSIGNED NOT NULL,
  school_id    INT UNSIGNED NOT NULL,
  major_id     INT UNSIGNED NOT NULL,
  major_group  VARCHAR(64) DEFAULT NULL,
  min_score    DECIMAL(6,2) DEFAULT NULL COMMENT '最低分',
  avg_score    DECIMAL(6,2) DEFAULT NULL,
  min_rank     INT UNSIGNED DEFAULT NULL COMMENT '最低位次',
  admit_count  INT UNSIGNED DEFAULT 0 COMMENT '录取人数',
  tuition      DECIMAL(10,2) DEFAULT NULL,
  PRIMARY KEY (id, dt_year),
  KEY idx_reco (province_id, dt_year, subject_id, min_rank),
  KEY idx_school_year (school_id, dt_year, major_id),
  KEY idx_cover (province_id, dt_year, subject_id, school_id, major_id, min_score, min_rank),
  KEY idx_stats_cover (province_id, dt_year, subject_id, min_score, batch_id, major_id, school_id),
  KEY idx_trend (province_id, subject_id, dt_year)
) ENGINE=InnoDB
COMMENT='专业录取分数事实表'
PARTITION BY RANGE (dt_year) (
  PARTITION p2017 VALUES LESS THAN (2018),
  PARTITION p2018 VALUES LESS THAN (2019),
  PARTITION p2019 VALUES LESS THAN (2020),
  PARTITION p2020 VALUES LESS THAN (2021),
  PARTITION p2021 VALUES LESS THAN (2022),
  PARTITION p2022 VALUES LESS THAN (2023),
  PARTITION p2023 VALUES LESS THAN (2024),
  PARTITION p2024 VALUES LESS THAN (2025),
  PARTITION p2025 VALUES LESS THAN (2026),
  PARTITION pmax  VALUES LESS THAN MAXVALUE
);

CREATE TABLE fact_school_admission (
  id           BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  dt_year      SMALLINT UNSIGNED NOT NULL,
  province_id  INT UNSIGNED NOT NULL,
  subject_id   INT UNSIGNED NOT NULL,
  batch_id     INT UNSIGNED NOT NULL,
  school_id    INT UNSIGNED NOT NULL,
  min_score    DECIMAL(6,2) DEFAULT NULL,
  min_rank     INT UNSIGNED DEFAULT NULL,
  admit_count  INT UNSIGNED DEFAULT 0,
  PRIMARY KEY (id, dt_year),
  KEY idx_school_adm (province_id, dt_year, subject_id, school_id)
) ENGINE=InnoDB
COMMENT='院校投档线事实表'
PARTITION BY RANGE (dt_year) (
  PARTITION p2017 VALUES LESS THAN (2018),
  PARTITION p2018 VALUES LESS THAN (2019),
  PARTITION p2019 VALUES LESS THAN (2020),
  PARTITION p2020 VALUES LESS THAN (2021),
  PARTITION p2021 VALUES LESS THAN (2022),
  PARTITION p2022 VALUES LESS THAN (2023),
  PARTITION p2023 VALUES LESS THAN (2024),
  PARTITION p2024 VALUES LESS THAN (2025),
  PARTITION p2025 VALUES LESS THAN (2026),
  PARTITION pmax  VALUES LESS THAN MAXVALUE
);

CREATE TABLE fact_major_admission_archive (
  id           BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  dt_year      SMALLINT UNSIGNED NOT NULL,
  province_id  INT UNSIGNED NOT NULL,
  subject_id   INT UNSIGNED NOT NULL,
  batch_id     INT UNSIGNED NOT NULL,
  school_id    INT UNSIGNED NOT NULL,
  major_id     INT UNSIGNED NOT NULL,
  major_group  VARCHAR(64) DEFAULT NULL,
  min_score    DECIMAL(6,2) DEFAULT NULL,
  avg_score    DECIMAL(6,2) DEFAULT NULL,
  min_rank     INT UNSIGNED DEFAULT NULL,
  admit_count  INT UNSIGNED DEFAULT 0,
  tuition      DECIMAL(10,2) DEFAULT NULL,
  archived_at  DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  KEY idx_archive_query (province_id, dt_year, subject_id, min_rank)
) ENGINE=InnoDB COMMENT='录取分数归档表（2022-2023 历史数据）';

-- -------------------------------------------------------------
-- 三、业务层（8 张）
-- -------------------------------------------------------------

CREATE TABLE sys_user (
  id            BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  username      VARCHAR(64)  NOT NULL COMMENT '登录账号',
  password_hash VARCHAR(128) NOT NULL COMMENT 'PBKDF2-HMAC-SHA256 哈希，格式 pbkdf2$迭代次数$盐$哈希',
  real_name     VARCHAR(32)  DEFAULT NULL,
  phone         VARCHAR(20)  DEFAULT NULL,
  role          VARCHAR(16)  NOT NULL DEFAULT 'STUDENT' COMMENT 'STUDENT考生/TEACHER教师/ADMIN管理员',
  status        TINYINT NOT NULL DEFAULT 1 COMMENT '1正常 0禁用',
  last_login_at DATETIME DEFAULT NULL,
  create_time   DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  update_time   DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uk_username (username),
  UNIQUE KEY uk_phone (phone),
  CONSTRAINT chk_user_role CHECK (role IN ('STUDENT', 'TEACHER', 'ADMIN')),
  CONSTRAINT chk_user_status CHECK (status IN (0, 1))
) ENGINE=InnoDB COMMENT='用户账号';

CREATE TABLE user_profile (
  id          BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  user_id     BIGINT UNSIGNED NOT NULL,
  exam_year   SMALLINT UNSIGNED NOT NULL DEFAULT 2026,
  province_id INT UNSIGNED NOT NULL,
  subject_id  INT UNSIGNED NOT NULL,
  score       DECIMAL(6,2) NOT NULL,
  rank_no     INT UNSIGNED DEFAULT NULL COMMENT '位次，由一分一段换算',
  city_pref   VARCHAR(128) DEFAULT NULL COMMENT '偏好城市，逗号分隔',
  major_pref  VARCHAR(255) DEFAULT NULL COMMENT '偏好专业关键词',
  create_time DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  update_time DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uk_profile_user (user_id),
  KEY idx_profile_rank (province_id, exam_year, subject_id, rank_no),
  CONSTRAINT fk_profile_user FOREIGN KEY (user_id) REFERENCES sys_user (id) ON DELETE CASCADE,
  CONSTRAINT fk_profile_province FOREIGN KEY (province_id) REFERENCES dim_province (id) ON DELETE RESTRICT,
  CONSTRAINT fk_profile_subject FOREIGN KEY (subject_id) REFERENCES dim_subject (id) ON DELETE RESTRICT,
  CONSTRAINT chk_profile_score CHECK (score BETWEEN 0 AND 750),
  CONSTRAINT chk_profile_rank CHECK (rank_no IS NULL OR rank_no > 0),
  CONSTRAINT chk_profile_year CHECK (exam_year BETWEEN 2017 AND 2035)
) ENGINE=InnoDB COMMENT='考生档案';

CREATE TABLE volunteer_plan (
  id          BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  user_id     BIGINT UNSIGNED NOT NULL,
  plan_no     VARCHAR(32) NOT NULL COMMENT '方案编号 PL20261214xxxx',
  title       VARCHAR(64) DEFAULT NULL,
  exam_year   SMALLINT UNSIGNED NOT NULL,
  province_id INT UNSIGNED NOT NULL,
  subject_id  INT UNSIGNED NOT NULL,
  score       DECIMAL(6,2) NOT NULL,
  rank_no     INT UNSIGNED NOT NULL,
  item_count  INT UNSIGNED NOT NULL DEFAULT 0,
  status      TINYINT NOT NULL DEFAULT 1 COMMENT '1草稿 2已提交 3已归档',
  version     INT UNSIGNED NOT NULL DEFAULT 0 COMMENT '乐观锁版本号',
  create_time DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  update_time DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uk_plan_no (plan_no),
  KEY idx_plan_user (user_id, create_time),
  CONSTRAINT fk_plan_user FOREIGN KEY (user_id) REFERENCES sys_user (id) ON DELETE CASCADE,
  CONSTRAINT chk_plan_status CHECK (status IN (1, 2, 3)),
  CONSTRAINT chk_plan_score CHECK (score BETWEEN 0 AND 750),
  CONSTRAINT chk_plan_rank CHECK (rank_no > 0),
  CONSTRAINT chk_plan_items CHECK (item_count BETWEEN 0 AND 96)
) ENGINE=InnoDB COMMENT='志愿方案主表';

CREATE TABLE volunteer_item (
  id          BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  plan_id     BIGINT UNSIGNED NOT NULL,
  seq_no      SMALLINT UNSIGNED NOT NULL COMMENT '志愿顺序 1-36',
  tier        VARCHAR(8) NOT NULL COMMENT 'CHONG/WEN/BAO',
  school_id   INT UNSIGNED NOT NULL,
  major_id    INT UNSIGNED NOT NULL,
  ref_min_score DECIMAL(6,2) DEFAULT NULL COMMENT '参考最低分',
  ref_min_rank  INT UNSIGNED DEFAULT NULL COMMENT '参考最低位次',
  probability DECIMAL(5,2) DEFAULT NULL COMMENT '录取概率百分比',
  create_time DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uk_plan_seq (plan_id, seq_no),
  KEY idx_item_school (school_id),
  CONSTRAINT fk_item_plan FOREIGN KEY (plan_id) REFERENCES volunteer_plan (id) ON DELETE CASCADE,
  CONSTRAINT fk_item_school FOREIGN KEY (school_id) REFERENCES dim_school (id) ON DELETE RESTRICT,
  CONSTRAINT fk_item_major FOREIGN KEY (major_id) REFERENCES dim_major (id) ON DELETE RESTRICT,
  CONSTRAINT chk_item_seq CHECK (seq_no BETWEEN 1 AND 96),
  CONSTRAINT chk_item_tier CHECK (tier IN ('CHONG', 'WEN', 'BAO')),
  CONSTRAINT chk_item_prob CHECK (probability IS NULL OR (probability >= 0 AND probability <= 100))
) ENGINE=InnoDB COMMENT='志愿明细';

CREATE TABLE ai_record (
  id            BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  user_id       BIGINT UNSIGNED NULL COMMENT '提问用户，游客为空',
  question      VARCHAR(500) NOT NULL,
  answer        TEXT,
  mode          VARCHAR(16) NOT NULL DEFAULT 'CONSULT' COMMENT 'CONSULT/RAG/NL2SQL/PLAN_REVIEW',
  ref_schools   VARCHAR(500) DEFAULT NULL COMMENT '检索命中的院校ID，逗号分隔',
  ref_chunks    VARCHAR(500) DEFAULT NULL COMMENT 'RAG 命中的 chunk id，逗号分隔',
  token_in      INT UNSIGNED DEFAULT 0,
  token_out     INT UNSIGNED DEFAULT 0,
  cost_ms       INT UNSIGNED DEFAULT 0,
  create_time   DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  KEY idx_ai_user (user_id, create_time),
  CONSTRAINT fk_ai_user FOREIGN KEY (user_id) REFERENCES sys_user (id) ON DELETE CASCADE
) ENGINE=InnoDB COMMENT='AI 咨询记录';

CREATE TABLE ai_message (
  id         BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  record_id  BIGINT UNSIGNED NOT NULL,
  role       VARCHAR(16) NOT NULL COMMENT 'user/assistant',
  content    TEXT NOT NULL,
  token_count INT UNSIGNED DEFAULT 0,
  seq_no     SMALLINT UNSIGNED NOT NULL DEFAULT 1,
  create_time DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  KEY idx_msg_record (record_id, seq_no),
  CONSTRAINT fk_msg_record FOREIGN KEY (record_id) REFERENCES ai_record (id) ON DELETE CASCADE,
  CONSTRAINT chk_msg_role CHECK (role IN ('user', 'assistant'))
) ENGINE=InnoDB COMMENT='AI 对话消息明细';

CREATE TABLE kb_document (
  id          BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  title       VARCHAR(128) NOT NULL COMMENT '文档标题',
  category    VARCHAR(32)  NOT NULL COMMENT 'school/major/policy',
  source      VARCHAR(64)  DEFAULT NULL COMMENT '数据来源',
  summary     VARCHAR(255) DEFAULT NULL,
  create_time DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  KEY idx_kb_doc_cat (category)
) ENGINE=InnoDB COMMENT='知识库文档（RAG 检索的原始文档）';

CREATE TABLE kb_chunk (
  id          BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  doc_id      BIGINT UNSIGNED NOT NULL,
  chunk_no    SMALLINT UNSIGNED NOT NULL DEFAULT 1,
  content     TEXT NOT NULL,
  embedding   TEXT NOT NULL COMMENT '128 维特征哈希向量 JSON，字符 uni/bi-gram 带符号哈希后 L2 归一',
  token_len   SMALLINT UNSIGNED DEFAULT 0,
  create_time DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  KEY idx_chunk_doc (doc_id),
  FULLTEXT KEY ft_chunk (content) WITH PARSER ngram,
  CONSTRAINT fk_chunk_doc FOREIGN KEY (doc_id) REFERENCES kb_document (id) ON DELETE CASCADE
) ENGINE=InnoDB COMMENT='知识库分块与向量';

CREATE TABLE log_recommend (
  id           BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  user_id      BIGINT UNSIGNED DEFAULT NULL,
  province_id  INT UNSIGNED NOT NULL,
  subject_id   INT UNSIGNED NOT NULL,
  score        DECIMAL(6,2) NULL COMMENT '考生分数，按位次查询时为空',
  rank_no      INT UNSIGNED NULL COMMENT '考生位次',
  result_count INT UNSIGNED DEFAULT 0,
  cost_ms      INT UNSIGNED DEFAULT 0,
  cache_hit    TINYINT(1) NOT NULL DEFAULT 0,
  create_time  DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  KEY idx_log_time (create_time),
  KEY idx_log_rank (province_id, subject_id, rank_no),
  CONSTRAINT chk_reco_cnt CHECK (result_count >= 0),
  CONSTRAINT chk_reco_cost CHECK (cost_ms >= 0)
) ENGINE=InnoDB COMMENT='推荐调用日志';

CREATE TABLE log_audit (
  id          BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  table_name  VARCHAR(64) NOT NULL,
  action_type VARCHAR(16) NOT NULL COMMENT 'INSERT/UPDATE/DELETE',
  record_id   BIGINT UNSIGNED NOT NULL,
  old_value   TEXT,
  new_value   TEXT,
  operator    VARCHAR(64) DEFAULT NULL,
  create_time DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  KEY idx_audit_table (table_name, create_time)
) ENGINE=InnoDB COMMENT='审计日志，由触发器写入';

-- -------------------------------------------------------------
-- 四、支撑层（2 张）
-- -------------------------------------------------------------

CREATE TABLE stat_school_major (
  id           BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  school_id    INT UNSIGNED NOT NULL,
  major_id     INT UNSIGNED NOT NULL,
  province_id  INT UNSIGNED NOT NULL,
  dt_year      SMALLINT UNSIGNED NOT NULL,
  admit_count  INT UNSIGNED DEFAULT 0,
  avg_score    DECIMAL(6,2) DEFAULT NULL,
  min_rank     INT UNSIGNED DEFAULT NULL,
  hot_score    DECIMAL(8,2) DEFAULT 0 COMMENT '热度分，由录取人数与位次加权',
  update_time  DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uk_stat (school_id, major_id, province_id, dt_year),
  KEY idx_stat_hot (province_id, dt_year, hot_score),
  CONSTRAINT fk_stat_school FOREIGN KEY (school_id) REFERENCES dim_school (id) ON DELETE CASCADE,
  CONSTRAINT fk_stat_major FOREIGN KEY (major_id) REFERENCES dim_major (id) ON DELETE CASCADE
) ENGINE=InnoDB COMMENT='院校专业热度汇总';

CREATE TABLE sys_dict (
  id         INT UNSIGNED NOT NULL AUTO_INCREMENT,
  dict_type  VARCHAR(32) NOT NULL COMMENT 'batch/subject/tag',
  dict_code  VARCHAR(32) NOT NULL,
  dict_label VARCHAR(64) NOT NULL,
  sort_no    SMALLINT UNSIGNED DEFAULT 0,
  status     TINYINT NOT NULL DEFAULT 1,
  PRIMARY KEY (id),
  UNIQUE KEY uk_dict (dict_type, dict_code),
  CONSTRAINT chk_dict_status CHECK (status IN (0, 1))
) ENGINE=InnoDB COMMENT='字典表';

SET FOREIGN_KEY_CHECKS = 1;
