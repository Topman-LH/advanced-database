package com.gaokao.db.controller;

import com.gaokao.db.common.AuthContext;
import com.gaokao.db.common.Result;
import com.gaokao.db.common.SecurityUtil;
import com.gaokao.db.service.AiService;
import lombok.RequiredArgsConstructor;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import javax.servlet.http.HttpServletRequest;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

@RestController
@RequestMapping("/api/ai")
@RequiredArgsConstructor
public class AiController {

    private final AiService aiService;

    /** 当前大模型配置与最近一次调用状态，页面顶部和答辩时用来判断是真模型还是兜底 */
    @GetMapping("/status")
    public Result<Map<String, Object>> status() {
        return Result.ok(aiService.status());
    }

    @PostMapping("/consult")
    public Result<Map<String, Object>> consult(@RequestBody Map<String, Object> body, HttpServletRequest request) {
        String q = str(body.get("question"));
        if (q == null || q.trim().isEmpty()) {
            return Result.fail(400, "请先填写问题");
        }
        Integer rankNo = num(body.get("rankNo"));
        Integer score = num(body.get("score"));
        if (rankNo == null && score == null) {
            return Result.fail(400, "请先填写位次或分数，否则没有上下文");
        }
        Integer provinceId = num(body.get("provinceId"));
        Integer year = num(body.get("year"));
        Integer subjectId = num(body.get("subjectId"));

        long t0 = System.currentTimeMillis();
        SecurityUtil.TokenInfo user = AuthContext.optional(request);
        Map<String, Object> data = aiService.consult(
                provinceId == null ? 24 : provinceId,
                year == null ? 2025 : year,
                subjectId == null ? 1 : subjectId,
                rankNo, score, q.trim(), user == null ? null : user.userId);
        return Result.ok(data).cost(System.currentTimeMillis() - t0);
    }

    /** 最近的咨询记录，用来在页面上回看 */
    @GetMapping("/history")
    public Result<List<Map<String, Object>>> history() {
        return Result.ok(aiService.recent());
    }

    private String str(Object o) {
        return o == null ? null : String.valueOf(o);
    }

    private Integer num(Object o) {
        if (o == null || String.valueOf(o).trim().isEmpty()) return null;
        try {
            return Integer.valueOf(String.valueOf(o).trim());
        } catch (NumberFormatException e) {
            return null;
        }
    }
}
