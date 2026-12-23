package com.gaokao.db.service;

import lombok.RequiredArgsConstructor;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.support.GeneratedKeyHolder;
import org.springframework.jdbc.support.KeyHolder;
import org.springframework.stereotype.Service;

import java.sql.PreparedStatement;
import java.sql.Statement;
import java.sql.Timestamp;
import java.time.LocalDateTime;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * RAG 检索增强问答：问题向量化 → 知识库检索 top4 → 拼上下文 → 模型生成（无密钥则摘录式兜底）→ 记录来源。
 */
@Service
@RequiredArgsConstructor
public class RagService {

    private final KbService kbService;
    private final AiService aiService;
    private final JdbcTemplate jdbcTemplate;

    private static final int TOP_K = 4;

    private static final String SYSTEM_PROMPT =
            "你是高考志愿填报知识库助手。只能依据下面给出的知识库片段回答，不要编造片段之外的数字或结论。"
                    + "回答用中文，先给结论，再分两三点说明依据；如果片段不足以回答，直说知识库没有收录。"
                    + "引用片段时在对应句末标注 [1]、[2] 这样的编号，方便核对来源；控制在 280 字以内。\n\n知识库片段：\n";

    public Map<String, Object> ask(String question, Long userId) {
        long t0 = System.currentTimeMillis();
        String q = question == null ? "" : question.trim();
        List<Map<String, Object>> hits = q.isEmpty() ? new ArrayList<>() : kbService.search(q, TOP_K);

        String answer;
        List<Map<String, Object>> sources = new ArrayList<>();
        int tokenIn = 0, tokenOut = 0;
        boolean byLlm = false;
        String fallbackReason = null;

        StringBuilder ids = new StringBuilder();
        StringBuilder ctx = new StringBuilder();
        int idx = 1;
        for (Map<String, Object> h : hits) {
            String content = String.valueOf(h.get("content"));
            if (ids.length() > 0) ids.append(',');
            ids.append(h.get("chunkId"));
            ctx.append('[').append(idx++).append("]《").append(h.get("title")).append("》")
                    .append(content).append('\n');
            Map<String, Object> src = new LinkedHashMap<>();
            src.put("chunkId", h.get("chunkId"));
            src.put("docId", h.get("docId"));
            src.put("title", h.get("title"));
            src.put("category", h.get("category"));
            src.put("score", h.get("score"));
            String snippet = content.length() > 90 ? content.substring(0, 90) + "…" : content;
            src.put("snippet", snippet);
            sources.add(src);
        }

        if (hits.isEmpty()) {
            answer = "知识库里没有检索到相关内容，可以换个问法，或者点左侧“智能推荐”看按位次筛出的院校。";
        } else {
            try {
                Map<String, Object> r = aiService.generate(SYSTEM_PROMPT + ctx.toString(), q);
                answer = String.valueOf(r.get("answer"));
                tokenIn = ((Number) r.getOrDefault("in", 0)).intValue();
                tokenOut = ((Number) r.getOrDefault("out", 0)).intValue();
                byLlm = true;
            } catch (Exception e) {
                fallbackReason = AiService.shortError(e);
                StringBuilder sb = new StringBuilder("知识库检索到 ").append(hits.size()).append(" 条相关内容：\n\n");
                int n = 1;
                for (Map<String, Object> h : hits) {
                    String content = String.valueOf(h.get("content"));
                    if (content.length() > 150) content = content.substring(0, 150) + "…";
                    sb.append(n++).append(". 《").append(h.get("title")).append("》").append(content).append('\n');
                }
                sb.append("\n（大模型调用失败：").append(fallbackReason)
                        .append("；以上为知识库原文摘录。）");
                answer = sb.toString();
            }
        }

        long cost = System.currentTimeMillis() - t0;
        Long recordId = saveRecord(userId, q, answer, "RAG",
                ids.length() > 480 ? ids.substring(0, 480) : ids.toString(),
                byLlm ? "LLM" : "KB_EXTRACT", byLlm ? aiService.currentModel() : null,
                tokenIn, tokenOut, (int) cost);

        Map<String, Object> out = new LinkedHashMap<>();
        out.put("answer", answer);
        out.put("basis", byLlm ? "LLM" : "KB_EXTRACT");
        out.put("fallbackReason", fallbackReason);
        out.put("sources", sources);
        out.put("costMs", cost);
        out.put("tokenIn", tokenIn);
        out.put("tokenOut", tokenOut);
        out.put("recordId", recordId);
        return out;
    }

    private Long saveRecord(Long userId, String question, String answer, String mode, String refChunks,
                            String basis, String model, int tokenIn, int tokenOut, int cost) {
        try {
            KeyHolder kh = new GeneratedKeyHolder();
            jdbcTemplate.update(con -> {
                PreparedStatement ps = con.prepareStatement(
                        "INSERT INTO ai_record (user_id, question, answer, mode, ref_chunks, token_in, token_out, "
                                + "cost_ms, create_time, basis, model) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        Statement.RETURN_GENERATED_KEYS);
                ps.setObject(1, userId);
                ps.setString(2, question.length() > 490 ? question.substring(0, 490) : question);
                ps.setString(3, answer);
                ps.setString(4, mode);
                ps.setString(5, refChunks);
                ps.setInt(6, tokenIn);
                ps.setInt(7, tokenOut);
                ps.setInt(8, cost);
                ps.setTimestamp(9, Timestamp.valueOf(LocalDateTime.now()));
                ps.setString(10, basis);
                ps.setString(11, model);
                return ps;
            }, kh);
            Long id = kh.getKey() == null ? null : kh.getKey().longValue();
            if (id != null) {
                jdbcTemplate.update("INSERT INTO ai_message (record_id, role, content, seq_no) VALUES (?, 'user', ?, 1)",
                        id, question);
                jdbcTemplate.update("INSERT INTO ai_message (record_id, role, content, seq_no) VALUES (?, 'assistant', ?, 2)",
                        id, answer);
            }
            return id;
        } catch (Exception e) {
            return null;
        }
    }
}
