package com.gaokao.db.service;

import lombok.RequiredArgsConstructor;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.support.GeneratedKeyHolder;
import org.springframework.jdbc.support.KeyHolder;
import org.springframework.stereotype.Service;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.sql.PreparedStatement;
import java.sql.Statement;
import java.sql.Timestamp;
import java.time.LocalDateTime;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * 数据 + 大模型业务落地：对考生已保存的方案做梯度诊断与讲评。
 *
 * 两层用法：
 *   - review：考生手动打开“AI 讲评”，在规则统计基础上结合知识库，由大模型组织语言；
 *   - precheck：提交方案前的确定性体检，不依赖大模型，返回风险清单与是否需要二次确认。
 *
 * 风险结论始终由库里的方案明细算出，模型只负责组织语言，不让它编数字。
 */
@Service
@RequiredArgsConstructor
public class PlanReviewService {

    private final PlanService planService;
    private final KbService kbService;
    private final AiService aiService;
    private final JdbcTemplate jdbcTemplate;

    private static final String RISK_OK = "梯度结构基本平衡，没有发现明显短板";

    private static final String SYSTEM_PROMPT =
            "你是高考志愿规划师。下面给出考生方案的真实明细统计，请只依据这些数据写一段 220 字以内的点评："
                    + "先说梯度结构是否合理，再说保底够不够，最后给两条可执行的调整建议。"
                    + "不要编造没有给出的院校分数或位次，不要用列表堆砌。\n\n";

    /** 规则体检结果：数字、风险项、风险码与提示文案都由这里统一产出 */
    private static class Analysis {
        int n, chong, wen, bao, probCount;
        double avgProb, minProb = 100, maxProb = 0;
        BigDecimal avg = BigDecimal.ZERO;
        final StringBuilder itemLines = new StringBuilder();
        final List<String> risks = new ArrayList<>();
        final List<String> riskCodes = new ArrayList<>();
        String summary = RISK_OK;
    }

    @SuppressWarnings("unchecked")
    public Map<String, Object> review(long userId, long planId) {
        long t0 = System.currentTimeMillis();
        Map<String, Object> plan = planService.detail(userId, planId);
        List<Map<String, Object>> items = (List<Map<String, Object>>) plan.get("items");
        if (items == null) {
            items = new ArrayList<>();
        }
        Analysis a = analyze(items);

        // 取方案里前两所院校的知识库片段，给模型当补充材料
        List<Map<String, Object>> hits = new ArrayList<>();
        List<String> seen = new ArrayList<>();
        for (Map<String, Object> it : items) {
            String sn = String.valueOf(it.get("schoolName"));
            if (sn.isEmpty() || seen.contains(sn)) {
                continue;
            }
            seen.add(sn);
            List<Map<String, Object>> got = kbService.search(sn + " 录取 专业 位次", 1);
            if (!got.isEmpty()) {
                hits.add(got.get(0));
            }
            if (seen.size() >= 2) {
                break;
            }
        }

        String review;
        boolean byLlm = false;
        int tokenIn = 0, tokenOut = 0;
        String fallbackReason = null;
        try {
            StringBuilder prompt = new StringBuilder();
            prompt.append("方案：").append(plan.get("provinceName")).append(" ").append(plan.get("examYear"))
                    .append(" 年 ").append(plan.get("subjectName")).append("，考生分数 ").append(plan.get("score"))
                    .append("，位次 ").append(plan.get("rankNo")).append("。\n");
            prompt.append("共 ").append(a.n).append(" 条：冲 ").append(a.chong).append(" / 稳 ").append(a.wen)
                    .append(" / 保 ").append(a.bao).append("，平均估算概率 ").append(a.avg).append("%。\n");
            prompt.append("明细：\n").append(a.itemLines);
            if (!a.risks.isEmpty()) {
                prompt.append("规则侧风险提示：").append(String.join("；", a.risks)).append("\n");
            } else {
                prompt.append("规则侧未发现明显结构风险。\n");
            }
            if (!hits.isEmpty()) {
                prompt.append("知识库参考：\n");
                for (Map<String, Object> h : hits) {
                    prompt.append("- ").append(h.get("content")).append("\n");
                }
            }
            Map<String, Object> r = aiService.generate(SYSTEM_PROMPT, prompt.toString());
            review = String.valueOf(r.get("answer"));
            tokenIn = ((Number) r.getOrDefault("in", 0)).intValue();
            tokenOut = ((Number) r.getOrDefault("out", 0)).intValue();
            byLlm = true;
        } catch (Exception e) {
            fallbackReason = AiService.shortError(e);
            StringBuilder sb = new StringBuilder();
            sb.append("这份方案《").append(plan.get("title")).append("》共 ").append(a.n).append(" 条，冲 ")
                    .append(a.chong).append(" / 稳 ").append(a.wen).append(" / 保 ").append(a.bao)
                    .append("，平均估算录取概率 ").append(a.avg).append("%");
            if (a.probCount > 0) {
                sb.append("（最高 ").append(Math.round(a.maxProb)).append("%，最低 ")
                        .append(Math.round(a.minProb)).append("%）");
            }
            sb.append("。\n\n");
            sb.append("梯度判断：").append(a.risks.isEmpty() ? a.summary : a.risks.get(0)).append("。");
            if (a.risks.size() > 1) {
                sb.append("另外，").append(a.risks.get(1)).append("。");
            }
            sb.append("\n\n调整建议：");
            if (a.bao < 2) {
                sb.append("先往最后补 2 条往年位次比你低三成以上、概率 80% 以上的院校；");
            } else {
                sb.append("保底 2–3 条已经够用，可以把空余位置加在稳档，按 3:4:3 铺开；");
            }
            if (a.chong > a.n / 2) {
                sb.append("把概率低于 35% 的冲档削掉一两条，换到稳档。");
            } else {
                sb.append("冲档保留 2–3 条就好，尽量选你确实愿意读的专业，别为了冲而冲。");
            }
            if (!hits.isEmpty()) {
                sb.append("\n\n知识库参考：");
                for (Map<String, Object> h : hits) {
                    String c = String.valueOf(h.get("content"));
                    if (c.length() > 70) {
                        c = c.substring(0, 70) + "…";
                    }
                    sb.append("《").append(h.get("title")).append("》").append(c).append(" ");
                }
            }
            sb.append("\n（大模型调用失败：").append(fallbackReason)
                    .append("；以上由方案统计 + 规则模板 + 知识库检索生成。）");
            review = sb.toString();
        }

        long cost = System.currentTimeMillis() - t0;
        Long recordId = saveRecord(userId, "方案讲评 " + plan.get("planNo"), review, hits,
                byLlm ? "LLM" : "RULE_KB", byLlm ? aiService.currentModel() : null,
                tokenIn, tokenOut, (int) cost);

        Map<String, Object> out = new LinkedHashMap<>();
        out.put("planId", planId);
        out.put("planNo", plan.get("planNo"));
        out.put("title", plan.get("title"));
        out.put("itemCount", a.n);
        out.put("tiers", tiers(a));
        out.put("avgProbability", a.avg);
        out.put("risks", a.risks);
        out.put("riskCodes", a.riskCodes);
        out.put("summary", a.summary);
        out.put("review", review);
        out.put("basis", byLlm ? "LLM" : "RULE_KB");
        out.put("fallbackReason", fallbackReason);
        out.put("costMs", cost);
        out.put("tokenIn", tokenIn);
        out.put("tokenOut", tokenOut);
        out.put("recordId", recordId);
        return out;
    }

    /**
     * 提交前体检：只跑确定性规则，不调模型、不查知识库，保证提交链路不因模型超时而阻塞。
     * 只要存在风险项，就要求前端二次确认。
     */
    @SuppressWarnings("unchecked")
    public Map<String, Object> precheck(long userId, long planId) {
        Map<String, Object> plan = planService.detail(userId, planId);
        List<Map<String, Object>> items = (List<Map<String, Object>>) plan.get("items");
        if (items == null) {
            items = new ArrayList<>();
        }
        Analysis a = analyze(items);

        Map<String, Object> out = new LinkedHashMap<>();
        out.put("planId", planId);
        out.put("planNo", plan.get("planNo"));
        out.put("title", plan.get("title"));
        out.put("itemCount", a.n);
        out.put("tiers", tiers(a));
        out.put("avgProbability", a.avg);
        out.put("risks", a.risks);
        out.put("riskCodes", a.riskCodes);
        out.put("summary", a.summary);
        out.put("requiresConfirm", !a.riskCodes.isEmpty());
        out.put("basis", "RULE");
        return out;
    }

    private Map<String, Object> tiers(Analysis a) {
        Map<String, Object> tiers = new LinkedHashMap<>();
        tiers.put("CHONG", a.chong);
        tiers.put("WEN", a.wen);
        tiers.put("BAO", a.bao);
        return tiers;
    }

    private Analysis analyze(List<Map<String, Object>> items) {
        Analysis a = new Analysis();
        a.n = items.size();
        double sumProb = 0;
        for (Map<String, Object> it : items) {
            String tier = String.valueOf(it.get("tier"));
            if ("CHONG".equals(tier)) {
                a.chong++;
            } else if ("WEN".equals(tier)) {
                a.wen++;
            } else if ("BAO".equals(tier)) {
                a.bao++;
            }
            Object pv = it.get("probability");
            if (pv != null) {
                double p = ((Number) pv).doubleValue();
                sumProb += p;
                a.probCount++;
                a.minProb = Math.min(a.minProb, p);
                a.maxProb = Math.max(a.maxProb, p);
            }
            a.itemLines.append("  ").append(it.get("seqNo")).append(". [").append(tier).append("] ")
                    .append(it.get("schoolName")).append(" / ").append(it.get("majorName"))
                    .append("，参考最低分 ").append(it.get("refMinScore"))
                    .append("，参考位次 ").append(it.get("refMinRank"))
                    .append("，估算概率 ").append(it.get("probability")).append("%\n");
        }
        a.avgProb = a.probCount == 0 ? 0 : sumProb / a.probCount;
        a.avg = BigDecimal.valueOf(a.avgProb).setScale(1, RoundingMode.HALF_UP);

        if (a.bao == 0) {
            a.riskCodes.add("NO_BAO");
            a.risks.add("没有保底志愿，最后几条一旦失手会直接滑档");
        } else if (a.bao < 2) {
            a.riskCodes.add("BAO_LT2");
            a.risks.add("保底志愿只有 " + a.bao + " 条，建议补到 2–3 条");
        }
        if (a.chong == 0) {
            a.riskCodes.add("NO_CHONG");
            a.risks.add("没有冲档，方案偏保守");
        } else if (a.chong > a.n / 2) {
            a.riskCodes.add("CHONG_OVER_HALF");
            a.risks.add("冲档占了一半以上，整体偏险");
        }
        if (a.wen == 0) {
            a.riskCodes.add("NO_WEN");
            a.risks.add("缺少稳档，中段没有主力");
        }
        if (a.avgProb > 0 && a.avgProb < 45) {
            a.riskCodes.add("LOW_AVG");
            a.risks.add("平均估算概率只有 " + a.avg + "%，需要往下补更稳的院校");
        }
        if (a.n < 6) {
            a.riskCodes.add("FEW_ITEMS");
            a.risks.add("志愿只填了 " + a.n + " 条，留出的机会偏少");
        }
        a.summary = a.risks.isEmpty() ? RISK_OK : String.join("；", a.risks);
        return a;
    }

    private Long saveRecord(long userId, String question, String answer, List<Map<String, Object>> hits,
                            String basis, String model, int tokenIn, int tokenOut, int cost) {
        try {
            StringBuilder ids = new StringBuilder();
            for (Map<String, Object> h : hits) {
                if (ids.length() > 0) {
                    ids.append(',');
                }
                ids.append(h.get("chunkId"));
            }
            KeyHolder kh = new GeneratedKeyHolder();
            jdbcTemplate.update(con -> {
                PreparedStatement ps = con.prepareStatement(
                        "INSERT INTO ai_record (user_id, question, answer, mode, ref_chunks, token_in, token_out, "
                                + "cost_ms, create_time, basis, model) VALUES (?, ?, ?, 'PLAN_REVIEW', ?, ?, ?, ?, ?, ?, ?)",
                        Statement.RETURN_GENERATED_KEYS);
                ps.setLong(1, userId);
                ps.setString(2, question);
                ps.setString(3, answer);
                ps.setString(4, ids.length() > 480 ? ids.substring(0, 480) : ids.toString());
                ps.setInt(5, tokenIn);
                ps.setInt(6, tokenOut);
                ps.setInt(7, cost);
                ps.setTimestamp(8, Timestamp.valueOf(LocalDateTime.now()));
                ps.setString(9, basis);
                ps.setString(10, model);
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
