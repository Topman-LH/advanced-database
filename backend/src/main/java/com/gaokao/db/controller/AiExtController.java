package com.gaokao.db.controller;

import com.gaokao.db.common.AuthContext;
import com.gaokao.db.common.BizException;
import com.gaokao.db.common.Result;
import com.gaokao.db.common.SecurityUtil;
import com.gaokao.db.service.Nl2sqlService;
import com.gaokao.db.service.PlanReviewService;
import com.gaokao.db.service.RagService;
import lombok.RequiredArgsConstructor;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import javax.servlet.http.HttpServletRequest;
import java.util.Map;

/** AI 加分项接口：RAG 知识库问答、NL2SQL 数据问答、方案讲评 */
@RestController
@RequestMapping("/api/ai")
@RequiredArgsConstructor
public class AiExtController {

    private final RagService ragService;
    private final Nl2sqlService nl2sqlService;
    private final PlanReviewService planReviewService;

    @PostMapping("/rag")
    public Result<Map<String, Object>> rag(HttpServletRequest request, @RequestBody Map<String, Object> body) {
        String q = str(body.get("question"));
        if (q == null || q.trim().isEmpty()) {
            throw new BizException(400, "请先输入问题");
        }
        SecurityUtil.TokenInfo user = AuthContext.optional(request);
        long t0 = System.currentTimeMillis();
        Map<String, Object> data = ragService.ask(q, user == null ? null : user.userId);
        return Result.ok(data).cost(System.currentTimeMillis() - t0);
    }

    @PostMapping("/nl2sql")
    public Result<Map<String, Object>> nl2sql(HttpServletRequest request, @RequestBody Map<String, Object> body) {
        String q = str(body.get("question"));
        if (q == null || q.trim().isEmpty()) {
            throw new BizException(400, "请先输入问题");
        }
        SecurityUtil.TokenInfo user = AuthContext.optional(request);
        long t0 = System.currentTimeMillis();
        Map<String, Object> data = nl2sqlService.ask(q, user == null ? null : user.userId);
        return Result.ok(data).cost(System.currentTimeMillis() - t0);
    }

    @PostMapping("/plan-review")
    public Result<Map<String, Object>> planReview(HttpServletRequest request, @RequestBody Map<String, Object> body) {
        SecurityUtil.TokenInfo user = AuthContext.require(request);
        Object pid = body.get("planId");
        if (pid == null) {
            throw new BizException(400, "缺少 planId");
        }
        long planId;
        try {
            planId = Long.parseLong(String.valueOf(pid).trim());
        } catch (NumberFormatException e) {
            throw new BizException(400, "planId 不合法");
        }
        long t0 = System.currentTimeMillis();
        Map<String, Object> data = planReviewService.review(user.userId, planId);
        return Result.ok(data).cost(System.currentTimeMillis() - t0);
    }

    private String str(Object o) {
        return o == null ? null : String.valueOf(o);
    }
}
