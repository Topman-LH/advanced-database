package com.gaokao.db.service;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.gaokao.db.dto.RecommendItem;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.HttpEntity;
import org.springframework.http.HttpHeaders;
import org.springframework.http.MediaType;
import org.springframework.http.client.SimpleClientHttpRequestFactory;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.web.client.ResourceAccessException;
import org.springframework.web.client.RestClientResponseException;
import org.springframework.web.client.RestTemplate;

import java.time.LocalDateTime;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * AI 顾问。先把考生的位次、候选院校整理成上下文，再交给大模型，
 * 避免它凭印象编学校和分数。
 */
@Slf4j
@Service
@RequiredArgsConstructor
public class AiService {

    private final RecommendService recommendService;
    private final KbService kbService;
    private final JdbcTemplate jdbcTemplate;

    @Value("${gaokao.ai.api-key:}")
    private String apiKey;

    @Value("${gaokao.ai.endpoint:https://api.deepseek.com/chat/completions}")
    private String endpoint;

    @Value("${gaokao.ai.model:deepseek-chat}")
    private String model;

    private final ObjectMapper mapper = new ObjectMapper();

    /** 最近一次模型调用的观测信息，供 /api/ai/status 展示，避免“代码有 LLM、演示全兜底” */
    private volatile long lastCallAt;
    private volatile long lastSuccessAt;
    private volatile long lastFailureAt;
    private volatile String lastError;

    public boolean isConfigured() {
        return apiKey != null && !apiKey.trim().isEmpty();
    }

    public String currentModel() {
        return model;
    }

    /** 供调用方在兜底文案里说明真实原因；不包含密钥与请求头 */
    public static String shortError(Throwable e) {
        Throwable t = e;
        while ((t.getMessage() == null || t.getMessage().trim().isEmpty())
                && t.getCause() != null && t.getCause() != t) {
            t = t.getCause();
        }
        String msg = t.getMessage();
        if (msg == null || msg.trim().isEmpty()) {
            msg = t.getClass().getSimpleName();
        }
        msg = msg.replaceAll("\\s+", " ").trim();
        return msg.length() > 220 ? msg.substring(0, 220) + "…" : msg;
    }

    public Map<String, Object> status() {
        boolean configured = isConfigured();
        String state;
        if (!configured) {
            state = "NOT_CONFIGURED";
        } else if (lastSuccessAt > lastFailureAt) {
            state = "OK";
        } else if (lastFailureAt > 0) {
            state = "ERROR";
        } else {
            state = "UNTESTED";
        }
        Map<String, Object> out = new LinkedHashMap<>();
        out.put("configured", configured);
        out.put("state", state);
        out.put("ready", configured);
        out.put("model", model);
        out.put("endpoint", endpoint);
        out.put("lastCallAt", lastCallAt > 0 ? lastCallAt : null);
        out.put("lastSuccessAt", lastSuccessAt > 0 ? lastSuccessAt : null);
        out.put("lastFailureAt", lastFailureAt > 0 ? lastFailureAt : null);
        out.put("lastError", lastError);
        return out;
    }

    private void markSuccess() {
        long now = System.currentTimeMillis();
        lastCallAt = now;
        lastSuccessAt = now;
        lastError = null;
    }

    private void markFailure(String reason) {
        long now = System.currentTimeMillis();
        lastCallAt = now;
        lastFailureAt = now;
        lastError = reason == null || reason.trim().isEmpty() ? "模型调用失败" : reason.trim();
    }

    public Map<String, Object> consult(Integer provinceId, Integer year, Integer subjectId,
                                       Integer rankNo, Integer score, String question, Long userId) {
        long t0 = System.currentTimeMillis();
        List<RecommendItem> cands = recommendService.recommend(
                provinceId, year, subjectId, score, rankNo, 8);

        String provName = provinceName(provinceId);
        String context = buildContext(provName, year, rankNo, score, cands);
        String answer;
        String basis;
        int inTokens = 0;
        int outTokens = 0;

        if (!isConfigured()) {
            answer = "当前未配置大模型密钥，以下按库里的录取数据和知识库检索直接整理。\n\n"
                    + fallback(provinceId, provName, year, subjectId, rankNo, question, cands);
            basis = "RULE_KB";
        } else {
            try {
                Map<String, Object> resp = callModel(question, context, provName);
                answer = (String) resp.get("answer");
                inTokens = (int) resp.getOrDefault("in", 0);
                outTokens = (int) resp.getOrDefault("out", 0);
                basis = "LLM";
            } catch (Exception e) {
                log.warn("调用大模型失败: {}", e.getMessage());
                answer = "大模型接口本次不可用（" + shortError(e) + "），以下由本地规则依据候选数据与知识库整理。\n\n"
                        + fallback(provinceId, provName, year, subjectId, rankNo, question, cands);
                basis = "RULE_KB";
            }
        }

        long cost = System.currentTimeMillis() - t0;
        Map<String, Object> out = new LinkedHashMap<>();
        out.put("answer", answer);
        out.put("basis", basis);
        out.put("costMs", cost);
        out.put("candidates", cands.size());
        out.put("tokenIn", inTokens);
        out.put("tokenOut", outTokens);

        try {
            Long id = saveRecord(userId, question, answer, basis, cands, inTokens, outTokens, (int) cost);
            out.put("recordId", id);
        } catch (Exception e) {
            log.warn("写咨询记录失败", e);
        }
        return out;
    }

    /** 模型不可用时的兜底：问题里的专业 + 推荐候选 + 知识库摘录，拼成一段可直接看的建议 */
    private String fallback(Integer provinceId, String provName, Integer year, Integer subjectId,
                            Integer rankNo, String question, List<RecommendItem> cands) {
        int rank = rankNo != null && rankNo > 0 ? rankNo
                : (cands.isEmpty() || cands.get(0).getQueryRank() == null ? 0 : cands.get(0).getQueryRank());
        StringBuilder sb = new StringBuilder();

        String major = matchMajor(question);
        if (major != null) {
            sb.append("【关于「").append(major).append("」】\n");
            appendMajorSchools(sb, major, provinceId == null ? 24 : provinceId, provName,
                    year, subjectId, rank);
            sb.append("\n");
        }

        if (cands.isEmpty()) {
            sb.append("按你给的位次，在").append(provName).append("没有筛到院校，换一个位次或换年份再试。\n");
        } else {
            long chong = cands.stream().filter(c -> "CHONG".equals(c.getTier())).count();
            long wen = cands.stream().filter(c -> "WEN".equals(c.getTier())).count();
            long bao = cands.stream().filter(c -> "BAO".equals(c.getTier())).count();
            sb.append("【按位次筛出的候选】\n");
            sb.append("在").append(provName).append("筛出 ").append(cands.size())
                    .append(" 条可报记录，摊到三档是冲 ").append(chong)
                    .append(" 条、稳 ").append(wen).append(" 条、保 ").append(bao).append(" 条。\n");
            int top = major == null ? 3 : 2;
            sb.append("冲一冲").append(span(cands, "CHONG")).append("\n");
            appendTop(sb, cands, "CHONG", top);
            sb.append("稳一稳").append(span(cands, "WEN")).append("\n");
            appendTop(sb, cands, "WEN", top);
            sb.append("保一保").append(span(cands, "BAO")).append("\n");
            appendTop(sb, cands, "BAO", top);
        }

        List<Map<String, Object>> kb = kbService.search(question, 3);
        if (!kb.isEmpty()) {
            sb.append("\n【知识库参考】\n");
            for (Map<String, Object> k : kb) {
                sb.append("· ").append(k.get("title")).append("：")
                        .append(brief(String.valueOf(k.get("content")), 150)).append("\n");
            }
        }
        if (!cands.isEmpty()) {
            sb.append("\n填法：按 3:4:3 铺开 12 个志愿位。冲档挑你确实想读的专业，")
                    .append("稳档放中间当主力，保档至少留两个往年位次比你再低三成的学校兜底。");
        }
        return sb.toString();
    }

    /** 问题里如果明确写了某个专业名，返回库里对应的规范专业名 */
    private String matchMajor(String question) {
        if (question == null || question.length() < 2) {
            return null;
        }
        try {
            List<String> names = jdbcTemplate.queryForList(
                    "SELECT DISTINCT std_name FROM dim_major WHERE std_name IS NOT NULL "
                            + "AND CHAR_LENGTH(std_name) >= 2 AND ? LIKE CONCAT('%', std_name, '%') "
                            + "ORDER BY CHAR_LENGTH(std_name) DESC LIMIT 1",
                    String.class, question);
            return names.isEmpty() ? null : names.get(0);
        } catch (Exception e) {
            return null;
        }
    }

    /** 查某个专业在考生省份/年份/科类下，位次落在各档区间里的院校 */
    private void appendMajorSchools(StringBuilder sb, String major, int provinceId, String provName,
                                    Integer year, Integer subjectId, int rank) {
        if (year == null || subjectId == null || rank <= 0) {
            sb.append("还没定位到位次，专业对应的院校先看下面的知识库摘录。\n");
            return;
        }
        int cLo = (int) Math.round(rank * 0.72);
        int wHi = (int) Math.round(rank * 1.22);
        int bHi = (int) Math.round(rank * 1.60);

        List<Map<String, Object>> chong = majorBand(major, provinceId, year, subjectId, cLo, rank - 1, true);
        List<Map<String, Object>> wen = majorBand(major, provinceId, year, subjectId, rank, wHi, false);
        List<Map<String, Object>> bao = majorBand(major, provinceId, year, subjectId, wHi + 1, bHi, false);

        if (chong.isEmpty() && wen.isEmpty() && bao.isEmpty()) {
            sb.append("在 ").append(provName).append(" ").append(year).append(" 年的录取记录里，")
                    .append(major).append("专业在 ").append(String.format("%,d", rank))
                    .append(" 位附近没有查到院校，下面是知识库里的专业概况。\n");
            return;
        }
        sb.append(provName).append(" ").append(year).append(" 年，按你的位次 ")
                .append(String.format("%,d", rank)).append(" 往上下各留一段，").append(major)
                .append("专业能报的院校：\n");
        appendBand(sb, "冲", chong, cLo, rank - 1);
        appendBand(sb, "稳", wen, rank, wHi);
        appendBand(sb, "保", bao, wHi + 1, bHi);
        sb.append("同专业不同学校分差很大，上面只列了每档位次最近的几所，完整列表可以到“院校浏览”按专业筛。\n");
    }

    private List<Map<String, Object>> majorBand(String major, int provinceId, Integer year, Integer subjectId,
                                                int lo, int hi, boolean desc) {
        if (hi < lo) {
            return new ArrayList<>();
        }
        String order = desc ? " DESC" : " ASC";
        return jdbcTemplate.queryForList(
                "SELECT s.school_name, f.min_score, f.min_rank "
                        + "FROM fact_major_admission f "
                        + "JOIN dim_major m ON m.id = f.major_id "
                        + "JOIN dim_school s ON s.id = f.school_id "
                        + "WHERE f.province_id = ? AND f.dt_year = ? AND f.subject_id = ? "
                        + "AND (m.std_name = ? OR m.major_name = ?) "
                        + "AND f.min_rank BETWEEN ? AND ? "
                        + "ORDER BY f.min_rank" + order + " LIMIT 3",
                provinceId, year, subjectId, major, major, lo, hi);
    }

    private void appendBand(StringBuilder sb, String label, List<Map<String, Object>> rows, int lo, int hi) {
        sb.append(label).append("（位次 ").append(String.format("%,d", Math.max(lo, 1)))
                .append(" – ").append(String.format("%,d", hi)).append("）：");
        if (rows.isEmpty()) {
            sb.append("这一档没有查到该专业的录取记录\n");
            return;
        }
        sb.append("\n");
        for (Map<String, Object> r : rows) {
            sb.append("· ").append(r.get("school_name"))
                    .append("（最低 ").append(r.get("min_score")).append(" 分，位次 ")
                    .append(String.format("%,d", ((Number) r.get("min_rank")).longValue())).append("）\n");
        }
    }

    private String brief(String text, int max) {
        if (text == null) {
            return "";
        }
        String t = text.replaceAll("\\s+", " ").trim();
        return t.length() <= max ? t : t.substring(0, max) + "…";
    }

    /** 拿某一档的位次区间，写成 "16,403 – 19,915" 的样子 */
    private String span(List<RecommendItem> cands, String tier) {
        int min = Integer.MAX_VALUE;
        int max = 0;
        for (RecommendItem c : cands) {
            if (!tier.equals(c.getTier()) || c.getMinRank() == null) {
                continue;
            }
            min = Math.min(min, c.getMinRank());
            max = Math.max(max, c.getMinRank());
        }
        if (max == 0) {
            return "（该档没有记录）";
        }
        return String.format("（位次 %s – %s）", String.format("%,d", min), String.format("%,d", max));
    }

    /** 每档挑前几条，写成一行一条，前端按换行展示 */
    private void appendTop(StringBuilder sb, List<RecommendItem> cands, String tier, int limit) {
        int n = 0;
        for (RecommendItem c : cands) {
            if (!tier.equals(c.getTier())) {
                continue;
            }
            if (n >= limit) {
                break;
            }
            sb.append("· ").append(c.getSchoolName()).append(" · ")
                    .append(c.getMajorName() == null ? "院校投档" : c.getMajorName())
                    .append("，最低位次 ").append(String.format("%,d", c.getMinRank()))
                    .append("，把握约 ").append(c.getProbability()).append("%\n");
            n++;
        }
        if (n == 0) {
            sb.append("· 该档暂时没有合适记录\n");
        }
    }

    private String provinceName(Integer provinceId) {
        try {
            String name = jdbcTemplate.queryForObject(
                    "SELECT province_name FROM dim_province WHERE id = ?", String.class,
                    provinceId == null ? 24 : provinceId);
            return name == null ? "本省" : name;
        } catch (Exception e) {
            return "本省";
        }
    }

    private String buildContext(String provName, Integer year, Integer rankNo,
                                Integer score, List<RecommendItem> cands) {
        StringBuilder sb = new StringBuilder();
        sb.append("考生所在省：").append(provName)
                .append("，招生年份：").append(year == null ? "未指定" : year).append("。\n");
        if (rankNo != null && rankNo > 0) {
            sb.append("考生位次：").append(rankNo).append("\n");
        }
        if (score != null) {
            sb.append("考生分数：").append(score).append("\n");
        }
        sb.append("系统按位次区间筛出的候选（最多 24 条）：\n");
        if (cands.isEmpty()) {
            sb.append("（无候选）\n");
        } else {
            for (RecommendItem c : cands) {
                sb.append("- ").append(c.getTier()).append(" ")
                        .append(c.getSchoolName()).append(" / ").append(c.getMajorName())
                        .append("，最低分 ").append(c.getMinScore())
                        .append("，最低位次 ").append(c.getMinRank())
                        .append("，估算录取概率 ").append(c.getProbability()).append("%\n");
            }
        }
        return sb.toString();
    }

    @SuppressWarnings("unchecked")
    private Map<String, Object> callModel(String question, String context, String provName) {
        return chat("你是高考志愿填报顾问，服务" + provName + "考生。只依据下面给出的候选数据回答，"
                + "不要编造学校、专业、分数或位次。回答用中文，先给结论，再给两三条理由，"
                + "控制在 300 字以内，不要用列表符号堆砌。\n\n" + context,
                question, 0.5, 800);
    }

    /**
     * 统一的 OpenAI-compatible chat 调用入口：
     * 有模型时统计最近一次成功/失败，供 /api/ai/status 与兜底文案使用。
     */
    private Map<String, Object> chat(String systemPrompt, String userPrompt,
                                     double temperature, int maxTokens) {
        if (!isConfigured()) {
            throw new IllegalStateException("未配置大模型密钥");
        }
        SimpleClientHttpRequestFactory f = new SimpleClientHttpRequestFactory();
        f.setConnectTimeout(8000);
        f.setReadTimeout(40000);
        RestTemplate rt = new RestTemplate(f);

        List<Map<String, String>> messages = new ArrayList<>();
        Map<String, String> sys = new LinkedHashMap<>();
        sys.put("role", "system");
        sys.put("content", systemPrompt);
        Map<String, String> usr = new LinkedHashMap<>();
        usr.put("role", "user");
        usr.put("content", userPrompt);
        messages.add(sys);
        messages.add(usr);

        Map<String, Object> body = new LinkedHashMap<>();
        body.put("model", model);
        body.put("messages", messages);
        body.put("temperature", temperature);
        body.put("max_tokens", maxTokens);

        HttpHeaders h = new HttpHeaders();
        h.setContentType(MediaType.APPLICATION_JSON);
        h.setBearerAuth(apiKey);

        try {
            String raw = rt.postForObject(endpoint, new HttpEntity<>(body, h), String.class);
            JsonNode root = mapper.readTree(raw);
            String text = root.path("choices").path(0).path("message").path("content").asText("");
            if (text == null || text.trim().isEmpty()) {
                throw new IllegalStateException("模型返回内容为空");
            }
            int in = root.path("usage").path("prompt_tokens").asInt(0);
            int outT = root.path("usage").path("completion_tokens").asInt(0);
            markSuccess();

            Map<String, Object> r = new LinkedHashMap<>();
            r.put("answer", text.trim());
            r.put("in", in);
            r.put("out", outT);
            r.put("model", model);
            return r;
        } catch (RestClientResponseException e) {
            String msg = httpFailure(e);
            markFailure(msg);
            throw new IllegalStateException(msg, e);
        } catch (ResourceAccessException e) {
            String msg = "模型接口连接失败或超时：" + shortError(e);
            markFailure(msg);
            throw new IllegalStateException(msg, e);
        } catch (IllegalStateException e) {
            markFailure(e.getMessage());
            throw e;
        } catch (Exception e) {
            String msg = "模型调用失败：" + shortError(e);
            markFailure(msg);
            throw new IllegalStateException(msg, e);
        }
    }

    private String httpFailure(RestClientResponseException e) {
        String detail = "";
        try {
            JsonNode root = mapper.readTree(e.getResponseBodyAsString());
            detail = root.path("error").path("message").asText("");
            if (detail.isEmpty()) {
                detail = root.path("message").asText("");
            }
        } catch (Exception ignore) {
            detail = e.getResponseBodyAsString();
        }
        detail = detail == null ? "" : detail.replaceAll("\\s+", " ").trim();
        if (detail.length() > 180) {
            detail = detail.substring(0, 180) + "…";
        }
        return "模型接口返回 HTTP " + e.getRawStatusCode() + (detail.isEmpty() ? "" : "：" + detail);
    }

    /**
     * 通用的对话补全入口，供 RAG / NL2SQL / 方案讲评复用。
     * 未配置密钥时抛异常，由调用方走本地规则兜底。
     */
    public Map<String, Object> generate(String systemPrompt, String userPrompt) throws Exception {
        return chat(systemPrompt, userPrompt, 0.2, 700);
    }

    /** 最近 10 条咨询记录，页面用来回看 */
    public java.util.List<Map<String, Object>> recent() {
        return jdbcTemplate.queryForList(
                "SELECT id, question, LEFT(answer, 120) AS answer, mode, cost_ms AS costMs, "
                        + "token_in AS tokenIn, token_out AS tokenOut, create_time AS createTime "
                        + "FROM ai_record ORDER BY id DESC LIMIT 10");
    }

    private Long saveRecord(Long userId, String question, String answer, String basis,
                            List<RecommendItem> cands, int inTokens, int outTokens, int cost) {
        StringBuilder refs = new StringBuilder();
        for (RecommendItem c : cands) {
            if (refs.length() > 0) refs.append(',');
            refs.append(c.getSchoolId());
        }
        String refStr = refs.length() > 450 ? refs.substring(0, 450) : refs.toString();

        jdbcTemplate.update(
                "INSERT INTO ai_record (user_id, question, answer, mode, ref_schools, token_in, token_out, "
                        + "cost_ms, create_time, basis, model) VALUES (?, ?, ?, 'CONSULT', ?, ?, ?, ?, ?, ?, ?)",
                userId, question, answer, refStr, inTokens, outTokens, cost, LocalDateTime.now(),
                basis, "LLM".equals(basis) ? model : null);

        Long id = jdbcTemplate.queryForObject("SELECT LAST_INSERT_ID()", Long.class);
        if (id != null) {
            jdbcTemplate.update("INSERT INTO ai_message (record_id, role, content, seq_no) VALUES (?, 'user', ?, 1)",
                    id, question);
            jdbcTemplate.update("INSERT INTO ai_message (record_id, role, content, seq_no) VALUES (?, 'assistant', ?, 2)",
                    id, answer);
        }
        return id;
    }
}
