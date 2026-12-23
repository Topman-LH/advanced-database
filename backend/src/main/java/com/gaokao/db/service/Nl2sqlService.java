package com.gaokao.db.service;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.gaokao.db.common.BizException;
import com.gaokao.db.config.ReadonlyJdbc;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.dao.DataAccessException;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.support.GeneratedKeyHolder;
import org.springframework.jdbc.support.KeyHolder;
import org.springframework.stereotype.Service;

import java.math.BigDecimal;
import java.sql.PreparedStatement;
import java.sql.ResultSetMetaData;
import java.sql.Statement;
import java.sql.Timestamp;
import java.time.LocalDateTime;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * NL2SQL Agent：
 *   意图解析 → 生成 SQL（有模型密钥时让模型按 schema 出 JSON，没有或校验不过时走规则模板）
 *   → 只读与危险语句校验 → 用独立只读 MySQL 账号执行 → 结果整理成表格 + 图表配置。
 *
 * 每一步都会写入 trace，返回给前端并落到 ai_record.trace_json，答辩时可以逐步回放。
 */
@Service
public class Nl2sqlService {

    private final JdbcTemplate jdbcTemplate;
    private final AiService aiService;
    private final ReadonlyJdbc safeJdbc;
    private final ObjectMapper mapper = new ObjectMapper();

    @Value("${gaokao.ai-readonly.username:ai_reader}")
    private String readonlyAccount;

    public Nl2sqlService(JdbcTemplate jdbcTemplate, AiService aiService,
                         @Qualifier("aiReadonlyJdbc") ReadonlyJdbc aiReadonlyJdbc) {
        this.jdbcTemplate = jdbcTemplate;
        this.aiService = aiService;
        this.safeJdbc = aiReadonlyJdbc;
    }

    private static final String SCHEMA_PROMPT =
            "你是 MySQL 数据分析助手，库 gaokao_db 的主要表结构：\n"
                    + "dim_school(id,school_name,province_id,city,school_type,nature,level,is_985,is_211,is_double_first)\n"
                    + "dim_province(id,province_name,region)\n"
                    + "dim_major(id,major_name,std_name,category)\n"
                    + "dim_subject(id,subject_name)\n"
                    + "dim_batch(id,batch_name,batch_level)\n"
                    + "dim_score_rank(id,province_id,dt_year,subject_id,score,rank_no,same_score_count)\n"
                    + "fact_major_admission(id,province_id,dt_year,subject_id,batch_id,school_id,major_id,min_score,avg_score,min_rank,admit_count,tuition)\n"
                    + "fact_enrollment_plan(id,province_id,dt_year,subject_id,batch_id,school_id,major_id,plan_count)\n"
                    + "fact_school_admission(id,province_id,dt_year,subject_id,batch_id,school_id,min_score,min_rank,admit_count)\n"
                    + "要求：只写一条只读 SELECT（可带 WITH），不要写分号；年份未明确时默认 dt_year=2025，"
                    + "但问题问“各年/历年/趋势”时不要加年份过滤；没指定条数时默认 LIMIT 10，最多 LIMIT 50。\n"
                    + "列别名统一使用：专业、年份、最低分、最低位次、平均分、录取人数、录取记录数、计划数、"
                    + "省份、院校、院校数、专业数、分数、同分人数、累计位次；chart 的 x/y 必须与列别名完全一致。\n"
                    + "专业分组用 major_id，显示用 COALESCE(m.std_name, m.major_name)；问题出现“各专业”且涉及录取分数时，"
                    + "必须先按专业 GROUP BY，每个专业只返回一行，最低分取 MIN(min_score)、最低位次取 MIN(min_rank)，"
                    + "不要直接返回多条原始录取记录；录取人数=SUM(admit_count)，"
                    + "录取记录数=COUNT(*)，招生计划数=SUM(plan_count)。\n"
                    + "只有问题明确写了省份/科类时才按 province_id/subject_id 过滤，不要因为校名里带省份字样就自动"
                    + "加省份过滤；问“各省/全国”时不加省份过滤。\n"
                    + "只输出一个 JSON 对象，格式："
                    + "{\"sql\":\"...\",\"chart\":{\"type\":\"bar|line|pie|table\",\"x\":\"列别名\",\"y\":\"列别名\"},\"explain\":\"一句话说明查了什么\"}";

    private static class QueryPlan {
        String sql;
        String chartType = "table";
        String x;
        String y;
        String explain;
        String basis = "RULE";
        String model = "rule-engine";
    }

    public Map<String, Object> ask(String question, Long userId) {
        long t0 = System.currentTimeMillis();
        String q = question == null ? "" : question.trim();
        if (q.isEmpty()) {
            throw new BizException(400, "请先输入要查询的问题");
        }

        QueryPlan plan = null;
        String llmError = null;
        long planStart = System.currentTimeMillis();

        if (aiService.isConfigured()) {
            try {
                plan = llmPlan(q);
                validate(plan.sql);
            } catch (Exception e) {
                llmError = AiService.shortError(e);
                plan = null;
            }
        }
        if (plan == null) {
            plan = rulePlan(q);
            validate(plan.sql);
        }
        if (plan.chartType == null) {
            plan.chartType = "table";
        }

        String sourceLabel = "LLM".equals(plan.basis) ? "大模型" : "规则模板";
        long planMs = System.currentTimeMillis() - planStart;
        List<Map<String, Object>> orderedTrace = new ArrayList<>();
        if (llmError != null && "RULE".equals(plan.basis)) {
            orderedTrace.add(step(1, "intent_parse", "意图解析",
                    "大模型路径失败，已切换规则解析：" + plan.explain, "FALLBACK", planMs));
        } else if (!aiService.isConfigured()) {
            orderedTrace.add(step(1, "intent_parse", "意图解析",
                    "未配置大模型，使用规则解析：" + plan.explain, "OK", planMs));
        } else {
            orderedTrace.add(step(1, "intent_parse", "意图解析",
                    sourceLabel + "解析：" + plan.explain, "OK", planMs));
        }
        orderedTrace.add(step(2, "sql_generate", "生成 SQL",
                "来源：" + sourceLabel + "；" + brief(plan.sql, 260), "OK", 0));

        // 再走一遍安全校验，trace 中显式留痕；真正的写保护由只读账号与会话承担
        long guardStart = System.currentTimeMillis();
        validate(plan.sql);
        orderedTrace.add(step(3, "sql_guard", "安全校验",
                "仅允许单条 SELECT/WITH，禁用注释、分号及写操作关键字", "OK",
                System.currentTimeMillis() - guardStart));

        final List<String> columns = new ArrayList<>();
        List<Map<String, Object>> rows;
        long execStart = System.currentTimeMillis();
        try {
            rows = safeJdbc.query(plan.sql, rs -> {
                ResultSetMetaData md = rs.getMetaData();
                int n = md.getColumnCount();
                for (int i = 1; i <= n; i++) {
                    columns.add(md.getColumnLabel(i));
                }
                List<Map<String, Object>> list = new ArrayList<>();
                while (rs.next() && list.size() < 50) {
                    Map<String, Object> row = new LinkedHashMap<>();
                    for (int i = 1; i <= n; i++) {
                        row.put(columns.get(i - 1), normalize(rs.getObject(i)));
                    }
                    list.add(row);
                }
                return list;
            });
        } catch (DataAccessException e) {
            throw new BizException(400, "查询执行失败：" + rootMessage(e));
        }
        long execMs = System.currentTimeMillis() - execStart;
        if (rows == null) {
            rows = new ArrayList<>();
        }
        orderedTrace.add(step(4, "mysql_execute", "只读执行",
                "账号 " + readonlyAccount + " 在 MySQL 执行，返回 " + rows.size() + " 行", "OK", execMs));

        // 图表坐标校验：x/y 不在结果列里就退化
        long chartStart = System.currentTimeMillis();
        if (!"table".equals(plan.chartType)) {
            if (plan.x == null || plan.y == null || !columns.contains(plan.x) || !columns.contains(plan.y)
                    || rows.size() < 2) {
                plan.chartType = "table";
            }
        }
        if ("pie".equals(plan.chartType) && rows.size() > 8) {
            plan.chartType = "bar";
        }
        orderedTrace.add(step(5, "chart_build", "生成图表配置",
                "table".equals(plan.chartType) ? "结果不足两行或列不匹配，退化为表格"
                        : "生成 " + plan.chartType + " 图，x=" + plan.x + "，y=" + plan.y,
                "OK", System.currentTimeMillis() - chartStart));
        orderedTrace.add(step(6, "result_compose", "整理结果",
                "返回中文解释、SQL、列名、数据行与图表配置", "OK", 0));

        long cost = System.currentTimeMillis() - t0;
        Long recordId = saveRecord(userId, q, plan, orderedTrace, (int) cost);

        Map<String, Object> out = new LinkedHashMap<>();
        out.put("question", q);
        out.put("sql", plan.sql);
        out.put("explain", plan.explain);
        out.put("basis", plan.basis);
        out.put("model", plan.model);
        out.put("columns", columns);
        out.put("rows", rows);
        out.put("rowCount", rows.size());
        Map<String, Object> chart = new LinkedHashMap<>();
        chart.put("type", plan.chartType);
        chart.put("x", plan.x);
        chart.put("y", plan.y);
        out.put("chart", chart);
        out.put("trace", orderedTrace);
        out.put("fallbackReason", llmError);
        Map<String, Object> safety = new LinkedHashMap<>();
        safety.put("readonly", true);
        safety.put("account", readonlyAccount);
        safety.put("session", "transaction_read_only=ON");
        safety.put("queryTimeoutSec", 10);
        safety.put("maxRows", 60);
        safety.put("sqlRule", "SELECT/WITH only");
        out.put("safety", safety);
        out.put("costMs", cost);
        out.put("recordId", recordId);
        return out;
    }

    private Map<String, Object> step(int no, String tool, String title, String detail, String status,
                                     long costMs) {
        Map<String, Object> s = new LinkedHashMap<>();
        s.put("step", no);
        s.put("tool", tool);
        s.put("title", title);
        s.put("detail", detail);
        s.put("status", status);
        s.put("costMs", costMs);
        return s;
    }

    private String brief(String s, int max) {
        if (s == null) {
            return "";
        }
        String one = s.replaceAll("\\s+", " ").trim();
        return one.length() > max ? one.substring(0, max) + "…" : one;
    }

    /* ---------------- 模型生成 + 解析 ---------------- */
    private QueryPlan llmPlan(String q) throws Exception {
        Map<String, Object> r = aiService.generate(SCHEMA_PROMPT, q);
        String txt = String.valueOf(r.get("answer"));
        int a = txt.indexOf('{');
        int b = txt.lastIndexOf('}');
        if (a < 0 || b <= a) {
            throw new IllegalArgumentException("模型没有返回 JSON");
        }
        JsonNode root = mapper.readTree(txt.substring(a, b + 1));
        String sql = root.path("sql").asText("").trim();
        if (sql.isEmpty()) {
            throw new IllegalArgumentException("模型没给出 SQL");
        }
        QueryPlan p = new QueryPlan();
        p.sql = sql;
        p.basis = "LLM";
        p.model = aiService.currentModel();
        p.explain = root.path("explain").asText("大模型生成并执行");
        JsonNode ch = root.path("chart");
        p.chartType = ch.path("type").asText("table");
        p.x = ch.path("x").asText(null);
        p.y = ch.path("y").asText(null);
        return p;
    }

    /* ---------------- SQL 安全校验 ---------------- */
    private static final Pattern FORBIDDEN = Pattern.compile(
            "(?i)\\b(INSERT|UPDATE|DELETE|DROP|ALTER|TRUNCATE|CREATE|REPLACE|GRANT|REVOKE|CALL|EXECUTE|"
                    + "PREPARE|LOAD_FILE|OUTFILE|DUMPFILE|SLEEP|BENCHMARK|LOCK|UNLOCK|USE|SET|INTO)\\b");
    private static final Pattern HAS_LIMIT = Pattern.compile("(?i)\\blimit\\s+\\d+");

    void validate(String sql) {
        if (sql == null) {
            throw new BizException(400, "SQL 为空");
        }
        String s = sql.trim();
        if (s.endsWith(";")) {
            s = s.substring(0, s.length() - 1).trim();
        }
        if (s.contains(";") || s.contains("--") || s.contains("/*") || s.contains("#")) {
            throw new BizException(400, "只允许单条只读查询，不能包含注释或多条语句");
        }
        String upper = s.toUpperCase();
        if (!(upper.startsWith("SELECT") || upper.startsWith("WITH"))) {
            throw new BizException(400, "只允许 SELECT 只读查询");
        }
        if (FORBIDDEN.matcher(s).find()) {
            throw new BizException(400, "SQL 包含不允许的关键字，已拦截");
        }
        // 没写 LIMIT 的由执行层 maxRows=60 兜底，这里只做校验
    }

    /* ---------------- 规则模板 ---------------- */
    private QueryPlan rulePlan(String q) {
        List<Map<String, Object>> provs = jdbcTemplate.queryForList("SELECT id, province_name AS name FROM dim_province");
        Map<String, Object> prov = null;
        for (Map<String, Object> p : provs) {
            String name = String.valueOf(p.get("name"));
            if (q.contains(name) && (prov == null || name.length() > String.valueOf(prov.get("name")).length())) {
                prov = p;
            }
        }
        Integer provinceId = prov == null ? null : ((Number) prov.get("id")).intValue();
        String provinceName = prov == null ? null : String.valueOf(prov.get("name"));

        Integer subjectId = resolveSubject(q);
        Integer year = resolveYear(q);
        int limit = resolveLimit(q, 10);
        Map<String, Object> school = resolveSchool(q);

        QueryPlan p = new QueryPlan();
        p.basis = "RULE";
        p.model = "rule-engine";
        String where = where(provinceId, year, subjectId);

        if (q.contains("多少") || q.contains("几所") || q.contains("几个") || q.contains("共")) {
            if (q.contains("专业") && school != null) {
                String nm = str(school.get("school_name")).replace("'", "''");
                p.sql = "SELECT COUNT(DISTINCT a.major_id) AS 专业数 FROM fact_major_admission a "
                        + "JOIN dim_school s ON s.id = a.school_id WHERE s.school_name = '" + nm + "'"
                        + (provinceId != null ? " AND a.province_id = " + provinceId : "")
                        + (year != null ? " AND a.dt_year = " + year : "")
                        + (subjectId != null ? " AND a.subject_id = " + subjectId : "");
                p.explain = "统计 " + str(school.get("school_name")) + " 在给定范围的招生专业数";
            } else if (q.contains("院校") || q.contains("大学")) {
                p.sql = "SELECT COUNT(*) AS 院校数 FROM dim_school";
                p.explain = "统计 dim_school 的院校总数";
            } else if (q.contains("专业")) {
                p.sql = "SELECT COUNT(*) AS 专业数 FROM dim_major";
                p.explain = "统计 dim_major 的专业总数";
            } else {
                p.sql = "SELECT COUNT(*) AS 录取记录数 FROM fact_major_admission" + where;
                p.explain = "统计" + scopeText(provinceName, year, subjectId) + "的录取记录数";
            }
            p.chartType = "table";
            return p;
        }

        if (q.matches(".*(各年|历年|逐年|趋势|每一年).*")) {
            p.sql = "SELECT a.dt_year AS 年份, COUNT(*) AS 录取记录数 FROM fact_major_admission a"
                    + whereFor(provinceId, null, subjectId, "a")
                    + " GROUP BY a.dt_year ORDER BY a.dt_year";
            p.chartType = "line";
            p.x = "年份";
            p.y = "录取记录数";
            p.explain = "按年份统计录取记录数，看历年数据规模变化";
            return p;
        }

        if (q.matches(".*(各省|省份|哪个省|哪些省|省排名).*")) {
            boolean byAdmit = !q.contains("录取记录数")
                    && (q.contains("录取人数") || q.contains("招生人数"));
            if (byAdmit) {
                p.sql = "SELECT pr.province_name AS 省份, SUM(COALESCE(a.admit_count, 0)) AS 录取人数 "
                        + "FROM fact_major_admission a JOIN dim_province pr ON pr.id = a.province_id"
                        + whereFor(provinceId, year, subjectId, "a")
                        + " GROUP BY pr.id, pr.province_name ORDER BY 录取人数 DESC LIMIT " + limit;
                p.chartType = "bar";
                p.x = "省份";
                p.y = "录取人数";
                p.explain = "按省份汇总录取人数并取前 " + limit + " 名";
            } else {
                p.sql = "SELECT pr.province_name AS 省份, COUNT(*) AS 录取记录数 "
                        + "FROM fact_major_admission a JOIN dim_province pr ON pr.id = a.province_id"
                        + whereFor(provinceId, year, subjectId, "a")
                        + " GROUP BY pr.id, pr.province_name ORDER BY 录取记录数 DESC LIMIT " + limit;
                p.chartType = "bar";
                p.x = "省份";
                p.y = "录取记录数";
                p.explain = "按省份汇总录取记录数并取前 " + limit + " 名";
            }
            return p;
        }

        if (q.contains("分数段") || q.contains("一分一段") || q.contains("同分")) {
            String w = " WHERE 1=1";
            if (provinceId != null) w += " AND province_id = " + provinceId;
            if (year != null) w += " AND dt_year = " + year;
            if (subjectId != null) w += " AND subject_id = " + subjectId;
            p.sql = "SELECT score AS 分数, same_score_count AS 同分人数, rank_no AS 累计位次 "
                    + "FROM dim_score_rank" + w + " ORDER BY same_score_count DESC LIMIT " + limit;
            p.chartType = "bar";
            p.x = "分数";
            p.y = "同分人数";
            p.explain = "在一分一段表里找同分人数最多的 " + limit + " 个分数";
            return p;
        }

        if (school != null) {
            String schoolName = str(school.get("school_name")).replace("'", "''");
            p.sql = "SELECT COALESCE(m.std_name, m.major_name) AS 专业, a.dt_year AS 年份, "
                    + "MIN(a.min_score) AS 最低分, MIN(a.min_rank) AS 最低位次 "
                    + "FROM fact_major_admission a "
                    + "JOIN dim_school s ON s.id = a.school_id "
                    + "JOIN dim_major m ON m.id = a.major_id "
                    + "WHERE s.school_name = '" + schoolName + "'"
                    + (provinceId != null ? " AND a.province_id = " + provinceId : "")
                    + (year != null ? " AND a.dt_year = " + year : "")
                    + (subjectId != null ? " AND a.subject_id = " + subjectId : "")
                    + " AND a.min_score IS NOT NULL "
                    + "GROUP BY m.id, COALESCE(m.std_name, m.major_name), a.dt_year "
                    + "ORDER BY a.dt_year DESC, MIN(a.min_score) DESC LIMIT " + limit;
            p.chartType = "bar";
            p.x = "专业";
            p.y = "最低分";
            p.explain = "查 " + str(school.get("school_name")) + " 在各专业的最低分与最低位次";
            return p;
        }

        if (q.contains("计划")) {
            p.sql = "SELECT COALESCE(m.std_name, m.major_name) AS 专业, SUM(COALESCE(p.plan_count, 0)) AS 计划数 "
                    + "FROM fact_enrollment_plan p JOIN dim_major m ON m.id = p.major_id"
                    + whereFor(provinceId, year, subjectId, "p")
                    + " GROUP BY m.id, 专业 ORDER BY 计划数 DESC LIMIT " + limit;
            p.chartType = "bar";
            p.x = "专业";
            p.y = "计划数";
            p.explain = "按专业汇总招生计划数，取前 " + limit + " 名";
            return p;
        }

        if (q.contains("录取人数") || q.contains("招生人数")) {
            p.sql = "SELECT COALESCE(m.std_name, m.major_name) AS 专业, "
                    + "SUM(COALESCE(a.admit_count, 0)) AS 录取人数 "
                    + "FROM fact_major_admission a JOIN dim_major m ON m.id = a.major_id"
                    + whereFor(provinceId, year, subjectId, "a")
                    + " GROUP BY m.id, 专业 ORDER BY 录取人数 DESC LIMIT " + limit;
            p.chartType = "bar";
            p.x = "专业";
            p.y = "录取人数";
            p.explain = "按专业汇总录取人数，取前 " + limit + " 名";
            return p;
        }

        if (q.contains("专业") && q.matches(".*(开设|最多|热度|热门|院校数|排名).*")) {
            p.sql = "SELECT COALESCE(m.std_name, m.major_name) AS 专业, "
                    + "COUNT(DISTINCT a.school_id) AS 院校数, ROUND(AVG(a.min_score), 1) AS 平均最低分 "
                    + "FROM fact_major_admission a JOIN dim_major m ON m.id = a.major_id"
                    + whereFor(provinceId, year, subjectId, "a")
                    + " AND a.min_score IS NOT NULL"
                    + " GROUP BY m.id, 专业 ORDER BY 院校数 DESC LIMIT " + limit;
            p.chartType = "bar";
            p.x = "专业";
            p.y = "院校数";
            p.explain = "按开设院校数统计" + scopeText(provinceName, year, subjectId) + "热门专业前 " + limit;
            return p;
        }

        // 默认：院校门槛榜（最低分越高越难考）
        StringBuilder sb = new StringBuilder();
        sb.append("SELECT s.school_name AS 院校, ROUND(MIN(a.min_score), 1) AS 最低分, MIN(a.min_rank) AS 最低位次 ")
                .append("FROM fact_major_admission a JOIN dim_school s ON s.id = a.school_id")
                .append(whereFor(provinceId, year, subjectId, "a"))
                .append(" AND a.min_score IS NOT NULL GROUP BY s.id, s.school_name ")
                .append("ORDER BY 最低分 DESC LIMIT ").append(limit);
        p.sql = sb.toString();
        p.chartType = "bar";
        p.x = "院校";
        p.y = "最低分";
        p.explain = "按院校最低录取分从高到低排" + scopeText(provinceName, year, subjectId) + "的前 " + limit + " 所";
        return p;
    }

    private String where(Integer provinceId, Integer year, Integer subjectId) {
        return whereFor(provinceId, year, subjectId, null);
    }

    private String whereFor(Integer provinceId, Integer year, Integer subjectId, String alias) {
        StringBuilder sb = new StringBuilder(" WHERE 1=1");
        if (provinceId != null) sb.append(" AND ").append(alias == null ? "" : alias + ".").append("province_id = ").append(provinceId);
        if (year != null) sb.append(" AND ").append(alias == null ? "" : alias + ".").append("dt_year = ").append(year);
        if (subjectId != null) sb.append(" AND ").append(alias == null ? "" : alias + ".").append("subject_id = ").append(subjectId);
        return sb.toString();
    }

    private String scopeText(String provinceName, Integer year, Integer subjectId) {
        StringBuilder sb = new StringBuilder();
        sb.append(provinceName == null ? "全国" : provinceName);
        sb.append(year == null ? "各年" : year + "年");
        if (subjectId != null) {
            sb.append("科类#").append(subjectId);
        }
        return sb.toString();
    }

    private Integer resolveSubject(String q) {
        String key = null;
        if (q.contains("物理") || q.contains("理科")) key = "物理";
        else if (q.contains("历史") || q.contains("文科")) key = "历史";
        else if (q.contains("综合")) key = "综合改革";
        if (key == null) return null;
        List<Integer> ids = jdbcTemplate.queryForList(
                "SELECT id FROM dim_subject WHERE subject_name LIKE ? ORDER BY id LIMIT 1", Integer.class, "%" + key + "%");
        return ids.isEmpty() ? null : ids.get(0);
    }

    private Integer resolveYear(String q) {
        Matcher m = Pattern.compile("(20\\d{2})").matcher(q);
        if (m.find()) {
            int y = Integer.parseInt(m.group(1));
            if (y >= 2017 && y <= 2030) return y;
        }
        return 2025;
    }

    private int resolveLimit(String q, int def) {
        Matcher m = Pattern.compile("(?:前|top\\s*|Top\\s*|TOP\\s*)(\\d+)").matcher(q);
        boolean found = m.find();
        if (!found) {
            m = Pattern.compile("(\\d+)\\s*(?:所|个|名|条|位|行)").matcher(q);
            found = m.find();
        }
        if (found) {
            try {
                return Math.max(1, Math.min(50, Integer.parseInt(m.group(1))));
            } catch (NumberFormatException ignore) {
            }
        }
        return def;
    }

    private Map<String, Object> resolveSchool(String q) {
        List<Map<String, Object>> rows = jdbcTemplate.queryForList("SELECT id, school_name FROM dim_school");
        Map<String, Object> best = null;
        for (Map<String, Object> r : rows) {
            String nm = String.valueOf(r.get("school_name"));
            if (nm.length() >= 4 && q.contains(nm)) {
                if (best == null || nm.length() > String.valueOf(best.get("school_name")).length()) {
                    best = r;
                }
            }
        }
        if (best != null) {
            return best;
        }
        // 简称兜底：4 字以上名称，去掉“大学/学院”后剩余 4 字以上在问题里出现，取唯一命中的最长者
        Map<String, Object> hit = null;
        for (Map<String, Object> r : rows) {
            String nm = String.valueOf(r.get("school_name"));
            String shortName = nm.replaceAll("(大学|学院|职业技术|职业)$", "");
            if (shortName.length() >= 3 && q.contains(shortName)) {
                if (hit != null && !String.valueOf(hit.get("school_name")).equals(nm)) {
                    return null;
                }
                hit = r;
            }
        }
        return hit;
    }

    private String rootMessage(Throwable e) {
        Throwable t = e;
        while (t.getCause() != null && t.getCause() != t) {
            t = t.getCause();
        }
        String msg = t.getMessage();
        if (msg == null) return e.getClass().getSimpleName();
        int idx = msg.indexOf("Unknown column");
        int idx2 = msg.indexOf("You have an error");
        int idx3 = msg.indexOf("Unknown table");
        if (idx2 >= 0) return msg.substring(idx2).split("\n")[0];
        if (idx >= 0) return msg.substring(idx).split("\n")[0];
        if (idx3 >= 0) return msg.substring(idx3).split("\n")[0];
        return msg.length() > 200 ? msg.substring(0, 200) : msg;
    }

    private Object normalize(Object o) {
        if (o instanceof Timestamp) {
            return o.toString();
        }
        if (o instanceof BigDecimal) {
            return o;
        }
        return o;
    }

    private Long saveRecord(Long userId, String question, QueryPlan plan,
                            List<Map<String, Object>> trace, int cost) {
        try {
            final String q = question.length() > 480 ? question.substring(0, 480) : question;
            final String ans = (plan.explain == null ? "" : plan.explain) + "\nSQL: " + plan.sql;
            final String traceJson;
            try {
                traceJson = mapper.writeValueAsString(trace);
            } catch (Exception e) {
                throw new IllegalStateException("trace 序列化失败", e);
            }
            KeyHolder kh = new GeneratedKeyHolder();
            jdbcTemplate.update(con -> {
                PreparedStatement ps = con.prepareStatement(
                        "INSERT INTO ai_record (user_id, question, answer, mode, token_in, token_out, cost_ms, "
                                + "create_time, basis, model, trace_json) "
                                + "VALUES (?, ?, ?, 'NL2SQL', 0, 0, ?, ?, ?, ?, ?)",
                        Statement.RETURN_GENERATED_KEYS);
                ps.setObject(1, userId);
                ps.setString(2, q);
                ps.setString(3, ans.length() > 4000 ? ans.substring(0, 4000) : ans);
                ps.setInt(4, cost);
                ps.setTimestamp(5, Timestamp.valueOf(LocalDateTime.now()));
                ps.setString(6, plan.basis);
                ps.setString(7, plan.model);
                ps.setString(8, traceJson);
                return ps;
            }, kh);
            Long id = kh.getKey() == null ? null : kh.getKey().longValue();
            if (id != null) {
                jdbcTemplate.update("INSERT INTO ai_message (record_id, role, content, seq_no) VALUES (?, 'user', ?, 1)", id, q);
                jdbcTemplate.update("INSERT INTO ai_message (record_id, role, content, seq_no) VALUES (?, 'assistant', ?, 2)",
                        id, ans.length() > 2000 ? ans.substring(0, 2000) : ans);
            }
            return id;
        } catch (Exception e) {
            return null;
        }
    }

    private String str(Object o) {
        return o == null ? null : String.valueOf(o);
    }
}
