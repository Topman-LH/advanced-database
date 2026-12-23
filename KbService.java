package com.gaokao.db.service;

import lombok.RequiredArgsConstructor;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;

import java.util.ArrayList;
import java.util.Comparator;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;

/**
 * 知识库检索：余弦相似度 + 查询字符 bigram 覆盖率加权重排。
 * 知识库规模只有几百个 chunk，全量在内存里算一遍只要几毫秒，所以没有引入独立向量库。
 */
@Service
@RequiredArgsConstructor
public class KbService {

    private final JdbcTemplate jdbcTemplate;
    private final EmbeddingService embeddingService;

    /**
     * 混合打分：向量 0.15 + 查询 bigram 覆盖率 0.35 + 标题整串命中 0.35 + 标题 bigram 覆盖 0.15。
     * 纯特征哈希向量容易把模板相似的文档排到一起（比如各所学校的介绍），
     * 所以标题命中（问"贵州大学"就落到贵州大学那篇）权重给得更高。
     */
    private static final double W_VEC = 0.15;
    private static final double W_KW = 0.35;
    private static final double W_TITLE_HIT = 0.35;
    private static final double W_TITLE_COV = 0.15;

    public List<Map<String, Object>> search(String question, int topK) {
        int k = Math.max(1, Math.min(topK, 10));
        double[] qv = embeddingService.embed(question);
        Set<String> qgrams = bigrams(question);
        String qnorm = normalize(question);

        List<Map<String, Object>> rows = jdbcTemplate.queryForList(
                "SELECT c.id AS chunkId, c.doc_id AS docId, c.content, c.embedding, "
                        + "d.title, d.category FROM kb_chunk c JOIN kb_document d ON d.id = c.doc_id");
        List<Map<String, Object>> scored = new ArrayList<>();
        for (Map<String, Object> r : rows) {
            double[] v = embeddingService.fromJson(String.valueOf(r.get("embedding")));
            double cos = embeddingService.cosine(qv, v);
            String title = String.valueOf(r.get("title"));
            String content = String.valueOf(r.get("content"));
            Set<String> cg = bigrams(title + " " + content);
            int hit = 0;
            for (String g : qgrams) {
                if (cg.contains(g)) hit++;
            }
            double cov = qgrams.isEmpty() ? 0 : (double) hit / qgrams.size();

            String tnorm = normalize(title);
            double titleHit = (tnorm.length() >= 2 && qnorm.contains(tnorm)) ? 1.0 : 0.0;
            Set<String> tg = bigrams(title);
            int thit = 0;
            for (String g : tg) {
                if (qgrams.contains(g)) thit++;
            }
            double titleCov = tg.isEmpty() ? 0 : (double) thit / tg.size();

            double score = W_VEC * Math.max(0, cos) + W_KW * cov + W_TITLE_HIT * titleHit + W_TITLE_COV * titleCov;
            Map<String, Object> m = new LinkedHashMap<>();
            m.put("chunkId", r.get("chunkId"));
            m.put("docId", r.get("docId"));
            m.put("title", r.get("title"));
            m.put("category", r.get("category"));
            m.put("content", content);
            m.put("vectorScore", Math.round(cos * 10000.0) / 10000.0);
            m.put("keywordScore", Math.round(cov * 10000.0) / 10000.0);
            m.put("score", Math.round(score * 10000.0) / 10000.0);
            scored.add(m);
        }
        scored.sort(Comparator.comparingDouble((Map<String, Object> m) -> (Double) m.get("score")).reversed());
        return new ArrayList<>(scored.subList(0, Math.min(k, scored.size())));
    }

    private String normalize(String text) {
        if (text == null) {
            return "";
        }
        StringBuilder sb = new StringBuilder();
        String lower = text.toLowerCase();
        for (int i = 0; i < lower.length(); ) {
            int cp = lower.codePointAt(i);
            if (Character.isLetterOrDigit(cp)) {
                sb.appendCodePoint(cp);
            }
            i += Character.charCount(cp);
        }
        return sb.toString();
    }

    private Set<String> bigrams(String text) {
        Set<String> out = new HashSet<>();
        if (text == null) {
            return out;
        }
        StringBuilder sb = new StringBuilder();
        String lower = text.toLowerCase();
        for (int i = 0; i < lower.length(); ) {
            int cp = lower.codePointAt(i);
            if (Character.isLetterOrDigit(cp)) {
                sb.appendCodePoint(cp);
            }
            i += Character.charCount(cp);
        }
        String s = sb.toString();
        for (int i = 0; i + 1 < s.length(); i++) {
            out.add(s.substring(i, i + 2));
        }
        if (s.length() == 1) {
            out.add(s);
        }
        return out;
    }
}
