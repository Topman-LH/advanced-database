-- ============================================================
-- 14_ai_kb.sql  AI 加分项：向量知识库 + AI 记录扩展
--   kb_document / kb_chunk：chunk 存内容与 128 维特征哈希向量(JSON)
--   ai_record：user_id 允许为空（未登录也能咨询），加 mode / ref_chunks
-- 可重复执行
-- ============================================================
USE gaokao_db;

CREATE TABLE IF NOT EXISTS kb_document (
  id          BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  title       VARCHAR(128) NOT NULL COMMENT '文档标题',
  category    VARCHAR(32)  NOT NULL COMMENT 'school/major/policy',
  source      VARCHAR(64)  DEFAULT NULL COMMENT '数据来源',
  summary     VARCHAR(255) DEFAULT NULL,
  create_time DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  KEY idx_kb_doc_cat (category)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='知识库文档（RAG 检索的原始文档）';

CREATE TABLE IF NOT EXISTS kb_chunk (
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
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='知识库分块与向量';

-- ai_record 扩展：允许游客咨询；区分咨询/RAG/NL2SQL/方案讲评
ALTER TABLE ai_record
  MODIFY COLUMN user_id BIGINT UNSIGNED NULL COMMENT '提问用户，游客为空',
  ADD COLUMN mode VARCHAR(16) NOT NULL DEFAULT 'CONSULT' COMMENT 'CONSULT/RAG/NL2SQL/PLAN_REVIEW' AFTER answer,
  ADD COLUMN ref_chunks VARCHAR(500) DEFAULT NULL COMMENT 'RAG 命中的 chunk id，逗号分隔' AFTER ref_schools;

SELECT 'kb_document' AS item, COUNT(*) AS cnt FROM kb_document
UNION ALL SELECT 'kb_chunk', COUNT(*) FROM kb_chunk;
