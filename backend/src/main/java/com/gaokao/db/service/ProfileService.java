package com.gaokao.db.service;

import com.gaokao.db.common.BizException;
import lombok.RequiredArgsConstructor;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;

import java.math.BigDecimal;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/** 考生档案：一人一份，位次留空时按一分一段表换算 */
@Service
@RequiredArgsConstructor
public class ProfileService {

    private final JdbcTemplate jdbcTemplate;

    public Map<String, Object> get(long userId) {
        List<Map<String, Object>> rows = jdbcTemplate.query(
                "SELECT p.id, p.user_id AS userId, p.exam_year AS examYear, p.province_id AS provinceId, "
                        + "p.subject_id AS subjectId, p.score, p.rank_no AS rankNo, "
                        + "p.city_pref AS cityPref, p.major_pref AS majorPref, "
                        + "p.create_time AS createTime, p.update_time AS updateTime, "
                        + "pr.province_name AS provinceName, s.subject_name AS subjectName "
                        + "FROM user_profile p "
                        + "JOIN dim_province pr ON pr.id = p.province_id "
                        + "JOIN dim_subject s ON s.id = p.subject_id "
                        + "WHERE p.user_id = ?", (rs, i) -> {
                    Map<String, Object> m = new LinkedHashMap<>();
                    m.put("id", rs.getLong("id"));
                    m.put("userId", rs.getLong("userId"));
                    m.put("examYear", rs.getInt("examYear"));
                    m.put("provinceId", rs.getInt("provinceId"));
                    m.put("subjectId", rs.getInt("subjectId"));
                    m.put("score", rs.getBigDecimal("score"));
                    m.put("rankNo", rs.getObject("rankNo") == null ? null : rs.getInt("rankNo"));
                    m.put("cityPref", rs.getString("cityPref"));
                    m.put("majorPref", rs.getString("majorPref"));
                    m.put("createTime", rs.getTimestamp("createTime"));
                    m.put("updateTime", rs.getTimestamp("updateTime"));
                    m.put("provinceName", rs.getString("provinceName"));
                    m.put("subjectName", rs.getString("subjectName"));
                    return m;
                }, userId);
        return rows.isEmpty() ? null : rows.get(0);
    }

    public Map<String, Object> save(long userId, Integer examYear, Integer provinceId, Integer subjectId,
                                    BigDecimal score, Integer rankNo, String cityPref, String majorPref) {
        if (examYear == null || examYear < 2017 || examYear > 2035) {
            throw new BizException(400, "考试年份不合法");
        }
        if (provinceId == null || subjectId == null) {
            throw new BizException(400, "请选择省份和科类");
        }
        if (score == null || score.compareTo(BigDecimal.ZERO) < 0 || score.compareTo(new BigDecimal("750")) > 0) {
            throw new BizException(400, "分数需在 0–750 之间");
        }
        Integer cnt = jdbcTemplate.queryForObject(
                "SELECT COUNT(*) FROM dim_province WHERE id = ?", Integer.class, provinceId);
        if (cnt == null || cnt == 0) {
            throw new BizException(400, "省份不存在");
        }
        Integer sc = jdbcTemplate.queryForObject(
                "SELECT COUNT(*) FROM dim_subject WHERE id = ?", Integer.class, subjectId);
        if (sc == null || sc == 0) {
            throw new BizException(400, "科类不存在");
        }
        Integer useRank = rankNo;
        if (useRank == null || useRank <= 0) {
            useRank = convertRank(provinceId, examYear, subjectId, score.intValue());
        }
        if (cityPref != null && cityPref.length() > 120) {
            cityPref = cityPref.substring(0, 120);
        }
        if (majorPref != null && majorPref.length() > 250) {
            majorPref = majorPref.substring(0, 250);
        }
        jdbcTemplate.update(
                "INSERT INTO user_profile (user_id, exam_year, province_id, subject_id, score, rank_no, city_pref, major_pref) "
                        + "VALUES (?, ?, ?, ?, ?, ?, ?, ?) "
                        + "ON DUPLICATE KEY UPDATE exam_year = VALUES(exam_year), province_id = VALUES(province_id), "
                        + "subject_id = VALUES(subject_id), score = VALUES(score), rank_no = VALUES(rank_no), "
                        + "city_pref = VALUES(city_pref), major_pref = VALUES(major_pref)",
                userId, examYear, provinceId, subjectId, score, useRank, cityPref, majorPref);
        return get(userId);
    }

    /**
     * 按一分一段表把分数换成位次：先取同分，同分没有记录就取最近的低分档（位次更靠后，估算偏保守）。
     * 该省该年没有一分一段数据时返回 null。
     */
    public Integer convertRank(Integer provinceId, Integer year, Integer subjectId, Integer score) {
        if (provinceId == null || year == null || subjectId == null || score == null) {
            return null;
        }
        List<Integer> exact = jdbcTemplate.queryForList(
                "SELECT rank_no FROM dim_score_rank WHERE province_id = ? AND dt_year = ? AND subject_id = ? "
                        + "AND score = ? LIMIT 1", Integer.class, provinceId, year, subjectId, score);
        if (!exact.isEmpty()) {
            return exact.get(0);
        }
        List<Integer> lower = jdbcTemplate.queryForList(
                "SELECT rank_no FROM dim_score_rank WHERE province_id = ? AND dt_year = ? AND subject_id = ? "
                        + "AND score <= ? ORDER BY score DESC LIMIT 1", Integer.class, provinceId, year, subjectId, score);
        if (!lower.isEmpty()) {
            return lower.get(0);
        }
        List<Integer> higher = jdbcTemplate.queryForList(
                "SELECT rank_no FROM dim_score_rank WHERE province_id = ? AND dt_year = ? AND subject_id = ? "
                        + "AND score >= ? ORDER BY score ASC LIMIT 1", Integer.class, provinceId, year, subjectId, score);
        return higher.isEmpty() ? null : higher.get(0);
    }
}
