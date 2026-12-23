package com.gaokao.db.service;

import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;

import java.math.BigDecimal;

/** 推荐调用日志、审计日志与运营统计查询 */
@Slf4j
@Service
@RequiredArgsConstructor
public class LogService {

    private final JdbcTemplate jdbcTemplate;

    /** 记一条推荐调用；日志写入失败不能影响推荐本身 */
    public void recordRecommend(Long userId, Integer provinceId, Integer subjectId,
                                Integer score, Integer rankNo, int resultCount, long costMs) {
        try {
            jdbcTemplate.update(
                    "INSERT INTO log_recommend (user_id, province_id, subject_id, score, rank_no, "
                            + "result_count, cost_ms, cache_hit) VALUES (?, ?, ?, ?, ?, ?, ?, 0)",
                    userId, provinceId, subjectId,
                    score == null ? null : BigDecimal.valueOf(score), rankNo,
                    resultCount, (int) Math.min(costMs, Integer.MAX_VALUE));
        } catch (Exception e) {
            log.debug("写推荐日志失败: {}", e.getMessage());
        }
    }

    public java.util.List<java.util.Map<String, Object>> recentRecommendLogs(int limit) {
        int n = Math.max(1, Math.min(limit, 200));
        return jdbcTemplate.queryForList(
                "SELECT l.id, l.user_id AS userId, u.username, l.province_id AS provinceId, "
                        + "pr.province_name AS provinceName, l.subject_id AS subjectId, s.subject_name AS subjectName, "
                        + "l.score, l.rank_no AS rankNo, l.result_count AS resultCount, l.cost_ms AS costMs, "
                        + "l.create_time AS createTime "
                        + "FROM log_recommend l "
                        + "LEFT JOIN sys_user u ON u.id = l.user_id "
                        + "LEFT JOIN dim_province pr ON pr.id = l.province_id "
                        + "LEFT JOIN dim_subject s ON s.id = l.subject_id "
                        + "ORDER BY l.id DESC LIMIT ?", n);
    }

    public java.util.List<java.util.Map<String, Object>> recentAuditLogs(int limit) {
        int n = Math.max(1, Math.min(limit, 200));
        return jdbcTemplate.queryForList(
                "SELECT id, table_name AS tableName, action_type AS actionType, record_id AS recordId, "
                        + "LEFT(old_value, 120) AS oldValue, LEFT(new_value, 120) AS newValue, operator, "
                        + "create_time AS createTime FROM log_audit ORDER BY id DESC LIMIT ?", n);
    }
}
