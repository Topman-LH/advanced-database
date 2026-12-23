package com.gaokao.db.service;

import com.gaokao.db.common.BizException;
import com.gaokao.db.dto.RecommendItem;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.support.GeneratedKeyHolder;
import org.springframework.jdbc.support.KeyHolder;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Isolation;
import org.springframework.transaction.annotation.Transactional;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.sql.PreparedStatement;
import java.sql.Statement;
import java.text.SimpleDateFormat;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Date;
import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.ThreadLocalRandom;

/**
 * 志愿方案：生成、编辑、提交、克隆、删除。
 * 核心事务说明：
 *   - 编辑/提交在 REPEATABLE READ 下执行，先对主表行做带 version 条件的 UPDATE，
 *     既拿行锁串行化同一方案的并发修改，又用 version 做乐观锁，冲突时返回 409；
 *   - 主表与明细表的写入在同一个事务，任一步失败整体回滚，不会出现"有主表没明细"的半截方案。
 */
@Slf4j
@Service
@RequiredArgsConstructor
public class PlanService {

    private final JdbcTemplate jdbcTemplate;
    private final RecommendService recommendService;
    private final ProfileService profileService;

    private static final List<String> TIERS = Arrays.asList("CHONG", "WEN", "BAO");

    /* ---------------- 生成 ---------------- */
    @Transactional(rollbackFor = Exception.class)
    public Map<String, Object> generate(long userId, String title, Integer provinceId, Integer year,
                                        Integer subjectId, BigDecimal score, Integer rankNo, Integer perTier,
                                        String cityPref, String majorPref) {
        if (provinceId == null || year == null || subjectId == null) {
            throw new BizException(400, "省份、年份、科类不能为空");
        }
        if (score == null) {
            throw new BizException(400, "请填写分数");
        }
        if (score.compareTo(BigDecimal.ZERO) < 0 || score.compareTo(new BigDecimal("750")) > 0) {
            throw new BizException(400, "分数需在 0–750 之间");
        }
        Integer useRank = rankNo;
        if (useRank == null || useRank <= 0) {
            useRank = profileService.convertRank(provinceId, year, subjectId, score.intValue());
        }
        if (useRank == null || useRank <= 0) {
            throw new BizException(400, "该省该年没有一分一段数据，请直接填写位次后再生成方案");
        }
        int per = perTier == null || perTier <= 0 ? 6 : Math.min(perTier, 20);
        // 偏好城市 / 偏好专业：优先用本次表单传上来的，没传就读档案里保存的那份
        String useCityPref = cityPref == null ? "" : cityPref.trim();
        String useMajorPref = majorPref == null ? "" : majorPref.trim();
        if (useCityPref.isEmpty() && useMajorPref.isEmpty()) {
            List<Map<String, Object>> prefRows = jdbcTemplate.queryForList(
                    "SELECT city_pref AS cityPref, major_pref AS majorPref FROM user_profile WHERE user_id = ?", userId);
            if (!prefRows.isEmpty()) {
                Object c = prefRows.get(0).get("cityPref");
                Object m = prefRows.get(0).get("majorPref");
                if (c != null) {
                    useCityPref = String.valueOf(c).trim();
                }
                if (m != null) {
                    useMajorPref = String.valueOf(m).trim();
                }
            }
        }
        boolean hasPref = !useCityPref.isEmpty() || !useMajorPref.isEmpty();
        List<RecommendItem> reco = hasPref
                ? recommendService.recommendWithPref(provinceId, year, subjectId,
                        score.intValue(), useRank, per, useCityPref, useMajorPref)
                : recommendService.recommend(provinceId, year, subjectId,
                        score.intValue(), useRank, per);
        if (reco.isEmpty()) {
            throw new BizException(400, "该条件下没有筛到院校，换个年份、位次或放宽偏好再试");
        }
        List<RecommendItem> ordered = new ArrayList<>();
        for (String tier : TIERS) {
            for (RecommendItem it : reco) {
                if (tier.equals(it.getTier())) {
                    ordered.add(it);
                }
            }
        }
        if (ordered.isEmpty()) {
            throw new BizException(400, "推荐结果里没有有效的冲稳保分档");
        }
        if (ordered.size() > 96) {
            ordered = new ArrayList<>(ordered.subList(0, 96));
        }

        String planTitle = title == null || title.trim().isEmpty()
                ? String.format("%d年%s志愿方案", year, subjectName(subjectId))
                : title.trim();
        if (planTitle.length() > 60) {
            planTitle = planTitle.substring(0, 60);
        }
        long planId = insertPlan(userId, planTitle, year, provinceId, subjectId, score,
                useRank, ordered.size(), 1);

        List<Object[]> batch = new ArrayList<>();
        int seq = 1;
        for (RecommendItem it : ordered) {
            batch.add(new Object[]{planId, seq++, it.getTier(), it.getSchoolId(), it.getMajorId(),
                    it.getMinScore(), it.getMinRank(), it.getProbability()});
        }
        jdbcTemplate.batchUpdate(
                "INSERT INTO volunteer_item (plan_id, seq_no, tier, school_id, major_id, "
                        + "ref_min_score, ref_min_rank, probability) VALUES (?, ?, ?, ?, ?, ?, ?, ?)", batch);
        Map<String, Object> out = detail(userId, planId);
        // 把偏好是否真正生效带回去，页面直接展示给考生
        out.put("prefNote", reco.get(0).getPrefNote());
        return out;
    }

    private long insertPlan(long userId, String title, int year, int provinceId, int subjectId,
                            BigDecimal score, int rankNo, int itemCount, int status) {
        for (int attempt = 0; attempt < 5; attempt++) {
            String planNo = "PL" + new SimpleDateFormat("yyyyMMddHHmmss").format(new Date())
                    + String.format("%04d", ThreadLocalRandom.current().nextInt(10000));
            KeyHolder kh = new GeneratedKeyHolder();
            try {
                jdbcTemplate.update(con -> {
                    PreparedStatement ps = con.prepareStatement(
                            "INSERT INTO volunteer_plan (user_id, plan_no, title, exam_year, province_id, subject_id, "
                                    + "score, rank_no, item_count, status, version) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0)",
                            Statement.RETURN_GENERATED_KEYS);
                    ps.setLong(1, userId);
                    ps.setString(2, planNo);
                    ps.setString(3, title);
                    ps.setInt(4, year);
                    ps.setInt(5, provinceId);
                    ps.setInt(6, subjectId);
                    ps.setBigDecimal(7, score);
                    ps.setInt(8, rankNo);
                    ps.setInt(9, itemCount);
                    ps.setInt(10, status);
                    return ps;
                }, kh);
                return kh.getKey() == null ? 0 : kh.getKey().longValue();
            } catch (org.springframework.dao.DuplicateKeyException dup) {
                log.warn("方案编号冲突，重试 {}", attempt);
            }
        }
        throw new BizException(500, "方案编号生成失败，请重试");
    }

    /* ---------------- 查询 ---------------- */
    public List<Map<String, Object>> list(long userId) {
        return jdbcTemplate.queryForList(
                "SELECT p.id, p.plan_no AS planNo, p.title, p.exam_year AS examYear, p.province_id AS provinceId, "
                        + "p.subject_id AS subjectId, p.score, p.rank_no AS rankNo, p.item_count AS itemCount, "
                        + "p.status, p.version, p.create_time AS createTime, p.update_time AS updateTime, "
                        + "pr.province_name AS provinceName, s.subject_name AS subjectName "
                        + "FROM volunteer_plan p "
                        + "JOIN dim_province pr ON pr.id = p.province_id "
                        + "JOIN dim_subject s ON s.id = p.subject_id "
                        + "WHERE p.user_id = ? ORDER BY p.id DESC", userId);
    }

    public Map<String, Object> detail(long userId, long planId) {
        List<Map<String, Object>> rows = jdbcTemplate.queryForList(
                "SELECT p.id, p.user_id AS userId, p.plan_no AS planNo, p.title, p.exam_year AS examYear, "
                        + "p.province_id AS provinceId, p.subject_id AS subjectId, p.score, p.rank_no AS rankNo, "
                        + "p.item_count AS itemCount, p.status, p.version, p.create_time AS createTime, "
                        + "p.update_time AS updateTime, pr.province_name AS provinceName, s.subject_name AS subjectName "
                        + "FROM volunteer_plan p "
                        + "JOIN dim_province pr ON pr.id = p.province_id "
                        + "JOIN dim_subject s ON s.id = p.subject_id "
                        + "WHERE p.id = ? AND p.user_id = ?", planId, userId);
        if (rows.isEmpty()) {
            throw new BizException(404, "方案不存在或不属于当前账号");
        }
        Map<String, Object> plan = new LinkedHashMap<>(rows.get(0));
        List<Map<String, Object>> items = jdbcTemplate.queryForList(
                "SELECT i.id, i.seq_no AS seqNo, i.tier, i.school_id AS schoolId, sc.school_name AS schoolName, "
                        + "sc.city, sc.is_985 AS is985, sc.is_211 AS is211, i.major_id AS majorId, "
                        + "COALESCE(m.std_name, m.major_name) AS majorName, "
                        + "i.ref_min_score AS refMinScore, i.ref_min_rank AS refMinRank, i.probability "
                        + "FROM volunteer_item i "
                        + "JOIN dim_school sc ON sc.id = i.school_id "
                        + "JOIN dim_major m ON m.id = i.major_id "
                        + "WHERE i.plan_id = ? ORDER BY i.seq_no", planId);
        plan.put("items", items);
        return plan;
    }

    /** 教师/管理员查看学生方案（只读，不暴露手机号） */
    public List<Map<String, Object>> teacherPlans() {
        return jdbcTemplate.queryForList(
                "SELECT p.id, p.plan_no AS planNo, p.title, u.username, u.real_name AS studentName, "
                        + "p.exam_year AS examYear, pr.province_name AS provinceName, s.subject_name AS subjectName, "
                        + "p.score, p.rank_no AS rankNo, p.item_count AS itemCount, p.status, "
                        + "p.create_time AS createTime, p.update_time AS updateTime "
                        + "FROM volunteer_plan p "
                        + "JOIN sys_user u ON u.id = p.user_id "
                        + "JOIN dim_province pr ON pr.id = p.province_id "
                        + "JOIN dim_subject s ON s.id = p.subject_id "
                        + "ORDER BY p.id DESC LIMIT 200");
    }

    /** 教师/管理员看某个方案的明细（同样只读） */
    public Map<String, Object> teacherDetail(long planId) {
        List<Map<String, Object>> rows = jdbcTemplate.queryForList(
                "SELECT p.id, p.plan_no AS planNo, p.title, u.username, u.real_name AS studentName, "
                        + "p.exam_year AS examYear, p.province_id AS provinceId, p.subject_id AS subjectId, "
                        + "p.score, p.rank_no AS rankNo, p.item_count AS itemCount, p.status, p.version, "
                        + "pr.province_name AS provinceName, s.subject_name AS subjectName "
                        + "FROM volunteer_plan p JOIN sys_user u ON u.id = p.user_id "
                        + "JOIN dim_province pr ON pr.id = p.province_id "
                        + "JOIN dim_subject s ON s.id = p.subject_id WHERE p.id = ?", planId);
        if (rows.isEmpty()) {
            throw new BizException(404, "方案不存在");
        }
        Map<String, Object> plan = new LinkedHashMap<>(rows.get(0));
        plan.put("items", jdbcTemplate.queryForList(
                "SELECT i.id, i.seq_no AS seqNo, i.tier, i.school_id AS schoolId, sc.school_name AS schoolName, "
                        + "sc.city, i.major_id AS majorId, COALESCE(m.std_name, m.major_name) AS majorName, "
                        + "i.ref_min_score AS refMinScore, i.ref_min_rank AS refMinRank, i.probability "
                        + "FROM volunteer_item i JOIN dim_school sc ON sc.id = i.school_id "
                        + "JOIN dim_major m ON m.id = i.major_id WHERE i.plan_id = ? ORDER BY i.seq_no", planId));
        return plan;
    }

    /* ---------------- 编辑（乐观锁 + 行锁） ---------------- */
    @Transactional(rollbackFor = Exception.class, isolation = Isolation.REPEATABLE_READ)
    public Map<String, Object> updateItems(long userId, long planId, Integer version, List<Map<String, Object>> items) {
        if (items == null || items.isEmpty()) {
            throw new BizException(400, "方案至少保留 1 条志愿");
        }
        if (items.size() > 96) {
            throw new BizException(400, "方案最多 96 条志愿");
        }
        Map<String, Object> plan = ownedPlan(userId, planId);
        if (((Number) plan.get("status")).intValue() != 1) {
            throw new BizException(409, "已提交或已归档的方案不能再修改");
        }
        if (version == null) {
            throw new BizException(400, "缺少版本号");
        }
        // 先做带 version 条件的更新：既是乐观锁校验，也拿到这一行的排他锁
        int n = jdbcTemplate.update(
                "UPDATE volunteer_plan SET version = version + 1, item_count = ?, update_time = NOW() "
                        + "WHERE id = ? AND user_id = ? AND status = 1 AND version = ?",
                items.size(), planId, userId, version);
        if (n == 0) {
            throw new BizException(409, "方案已被其他窗口修改，请刷新后重试");
        }
        Set<Integer> schoolIds = new HashSet<>();
        Set<Integer> majorIds = new HashSet<>();
        for (Map<String, Object> it : items) {
            schoolIds.add(asInt(it.get("schoolId"), "院校"));
            majorIds.add(asInt(it.get("majorId"), "专业"));
        }
        checkIds("dim_school", "id", schoolIds, "院校");
        checkIds("dim_major", "id", majorIds, "专业");

        jdbcTemplate.update("DELETE FROM volunteer_item WHERE plan_id = ?", planId);
        List<Object[]> batch = new ArrayList<>();
        int seq = 1;
        for (Map<String, Object> it : items) {
            String tier = String.valueOf(it.get("tier") == null ? "" : it.get("tier")).toUpperCase();
            if (!TIERS.contains(tier)) {
                throw new BizException(400, "第 " + seq + " 条的梯度只能是 CHONG / WEN / BAO");
            }
            BigDecimal prob = asDecimal(it.get("probability"));
            if (prob != null) {
                if (prob.compareTo(BigDecimal.ZERO) < 0 || prob.compareTo(new BigDecimal("100")) > 0) {
                    throw new BizException(400, "第 " + seq + " 条的录取概率需在 0–100 之间");
                }
                prob = prob.setScale(2, RoundingMode.HALF_UP);
            }
            BigDecimal refScore = asDecimal(it.get("refMinScore"));
            if (refScore != null && (refScore.compareTo(BigDecimal.ZERO) < 0
                    || refScore.compareTo(new BigDecimal("750")) > 0)) {
                throw new BizException(400, "第 " + seq + " 条的参考分需在 0–750 之间");
            }
            Integer refRank = asNullableInt(it.get("refMinRank"));
            if (refRank != null && refRank <= 0) {
                refRank = null;
            }
            batch.add(new Object[]{planId, seq, tier, asInt(it.get("schoolId"), "院校"),
                    asInt(it.get("majorId"), "专业"), refScore, refRank, prob});
            seq++;
        }
        try {
            jdbcTemplate.batchUpdate(
                    "INSERT INTO volunteer_item (plan_id, seq_no, tier, school_id, major_id, "
                            + "ref_min_score, ref_min_rank, probability) VALUES (?, ?, ?, ?, ?, ?, ?, ?)", batch);
        } catch (org.springframework.dao.DataIntegrityViolationException e) {
            throw new BizException(400, "明细里有不存在的院校或专业");
        }
        return detail(userId, planId);
    }

    /* ---------------- 提交 ---------------- */
    @Transactional(rollbackFor = Exception.class, isolation = Isolation.REPEATABLE_READ)
    public Map<String, Object> submit(long userId, long planId, Integer version) {
        Map<String, Object> plan = ownedPlan(userId, planId);
        int status = ((Number) plan.get("status")).intValue();
        if (status == 2) {
            throw new BizException(409, "方案已经提交过了");
        }
        if (status == 3) {
            throw new BizException(409, "方案已归档，不能再提交");
        }
        int itemCount = ((Number) plan.get("itemCount")).intValue();
        if (itemCount <= 0) {
            throw new BizException(400, "方案里还没有志愿，不能提交");
        }
        int n = jdbcTemplate.update(
                "UPDATE volunteer_plan SET status = 2, version = version + 1, update_time = NOW() "
                        + "WHERE id = ? AND user_id = ? AND status = 1 AND version = ?",
                planId, userId, version == null ? ((Number) plan.get("version")).intValue() : version);
        if (n == 0) {
            throw new BizException(409, "提交时发现方案已被修改，请刷新后重试");
        }
        return detail(userId, planId);
    }

    /* ---------------- 克隆 ---------------- */
    @Transactional(rollbackFor = Exception.class)
    public Map<String, Object> clonePlan(long userId, long planId) {
        Map<String, Object> src = ownedPlan(userId, planId);
        int count = jdbcTemplate.queryForObject(
                "SELECT COUNT(*) FROM volunteer_item WHERE plan_id = ?", Integer.class, planId);
        String title = (src.get("title") == null ? "未命名方案" : String.valueOf(src.get("title"))) + "（副本）";
        if (title.length() > 60) {
            title = title.substring(0, 60);
        }
        long newId = insertPlan(userId, title,
                ((Number) src.get("examYear")).intValue(),
                ((Number) src.get("provinceId")).intValue(),
                ((Number) src.get("subjectId")).intValue(),
                (BigDecimal) src.get("score"),
                ((Number) src.get("rankNo")).intValue(),
                count, 1);
        jdbcTemplate.update(
                "INSERT INTO volunteer_item (plan_id, seq_no, tier, school_id, major_id, "
                        + "ref_min_score, ref_min_rank, probability) "
                        + "SELECT ?, seq_no, tier, school_id, major_id, ref_min_score, ref_min_rank, probability "
                        + "FROM volunteer_item WHERE plan_id = ? ORDER BY seq_no", newId, planId);
        return detail(userId, newId);
    }

    /* ---------------- 删除（仅草稿） ---------------- */
    @Transactional(rollbackFor = Exception.class)
    public void delete(long userId, long planId) {
        Map<String, Object> plan = ownedPlan(userId, planId);
        if (((Number) plan.get("status")).intValue() != 1) {
            throw new BizException(409, "已提交或已归档的方案不能删除");
        }
        // volunteer_item 外键 ON DELETE CASCADE，明细随主表一起删
        int n = jdbcTemplate.update(
                "DELETE FROM volunteer_plan WHERE id = ? AND user_id = ? AND status = 1", planId, userId);
        if (n == 0) {
            throw new BizException(409, "方案状态已变化，删除失败");
        }
    }

    /* ---------------- 内部工具 ---------------- */
    private Map<String, Object> ownedPlan(long userId, long planId) {
        List<Map<String, Object>> rows = jdbcTemplate.queryForList(
                "SELECT id, title, exam_year AS examYear, province_id AS provinceId, subject_id AS subjectId, "
                        + "score, rank_no AS rankNo, item_count AS itemCount, status, version "
                        + "FROM volunteer_plan WHERE id = ? AND user_id = ?", planId, userId);
        if (rows.isEmpty()) {
            throw new BizException(404, "方案不存在或不属于当前账号");
        }
        return rows.get(0);
    }

    private void checkIds(String table, String col, Set<Integer> ids, String label) {
        if (ids.isEmpty()) {
            return;
        }
        StringBuilder sb = new StringBuilder("SELECT COUNT(*) FROM ").append(table)
                .append(" WHERE ").append(col).append(" IN (");
        List<Object> args = new ArrayList<>();
        int i = 0;
        for (Integer id : ids) {
            sb.append(i++ == 0 ? "?" : ",?");
            args.add(id);
        }
        sb.append(")");
        Integer cnt = jdbcTemplate.queryForObject(sb.toString(), Integer.class, args.toArray());
        if (cnt == null || cnt != ids.size()) {
            throw new BizException(400, "明细里有不存在的" + label);
        }
    }

    private int asInt(Object o, String label) {
        Integer v = asNullableInt(o);
        if (v == null) {
            throw new BizException(400, label + "不能为空");
        }
        return v;
    }

    private Integer asNullableInt(Object o) {
        if (o == null || String.valueOf(o).trim().isEmpty()) {
            return null;
        }
        try {
            return new BigDecimal(String.valueOf(o).trim()).intValue();
        } catch (NumberFormatException e) {
            throw new BizException(400, "数值格式不正确：" + o);
        }
    }

    private BigDecimal asDecimal(Object o) {
        if (o == null || String.valueOf(o).trim().isEmpty()) {
            return null;
        }
        try {
            return new BigDecimal(String.valueOf(o).trim());
        } catch (NumberFormatException e) {
            throw new BizException(400, "数值格式不正确：" + o);
        }
    }

    private String subjectName(int subjectId) {
        List<String> names = jdbcTemplate.queryForList(
                "SELECT subject_name FROM dim_subject WHERE id = ?", String.class, subjectId);
        return names.isEmpty() ? "综合" : names.get(0);
    }

    /** 方案状态统计，给教师/管理员视图用 */
    public Map<String, Object> overview() {
        Map<String, Object> out = new LinkedHashMap<>();
        out.put("users", one("SELECT COUNT(*) FROM sys_user"));
        out.put("profiles", one("SELECT COUNT(*) FROM user_profile"));
        out.put("plans", one("SELECT COUNT(*) FROM volunteer_plan"));
        out.put("drafts", one("SELECT COUNT(*) FROM volunteer_plan WHERE status = 1"));
        out.put("submitted", one("SELECT COUNT(*) FROM volunteer_plan WHERE status = 2"));
        out.put("items", one("SELECT COUNT(*) FROM volunteer_item"));
        out.put("auditLogs", one("SELECT COUNT(*) FROM log_audit"));
        out.put("recommendLogs", one("SELECT COUNT(*) FROM log_recommend"));
        return out;
    }

    private long one(String sql) {
        Long v = jdbcTemplate.queryForObject(sql, Long.class);
        return v == null ? 0 : v;
    }
}
